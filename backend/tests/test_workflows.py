"""Workflows: steps in order, on request or on time, always within the owner's permissions."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.agents.registry import REGISTRY, find_capability
from app.api.assistant import session_opener
from app.database.models import (
    AgentTask, Approval, AuditLog, Organisation, PurchaseOrder, Role, User, Workflow, WorkflowRun,
)
from app.main import app
from app.seed import create_demo
from app.services import workflow_service as service
from app.services.workflow_service import TEMPLATES, Schedule, next_run

URL = "/api/workflows"
STOCK = {"name": "Stock", "steps": [
    {"target": "inventory.stock_levels"},
    {"target": "inventory.reorder_plan", "send_for_approval": True},
]}


@pytest.fixture
def sign_in(client, db):
    create_demo(db, "a-demo-password")
    db.commit()
    app.dependency_overrides[session_opener] = lambda: lambda: nullcontext(db)

    def _sign_in(role):
        assert client.post("/api/auth/login", json={
            "email": f"{role}@northfield.example", "password": "a-demo-password",
        }).status_code == 200
        return client

    return _sign_in


def create(client, body=STOCK):
    response = client.post(URL, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def run(client, workflow):
    response = client.post(f"{URL}/{workflow['id']}/run")
    assert response.status_code == 202, response.text
    return client.get(f"{URL}/{workflow['id']}").json()["runs"][0]


# --- When it runs ----------------------------------------------------------


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.mark.parametrize(("schedule", "zone", "after", "expected"), [
    # 28 December 2026 is a Monday.
    ({"weekdays": [0], "at": "08:00"}, "UTC", "2026-12-28T07:59", "2026-12-28T08:00"),
    ({"weekdays": [0], "at": "08:00"}, "UTC", "2026-12-28T08:00", "2027-01-04T08:00"),
    ({"weekdays": [1, 4], "at": "09:00"}, "UTC", "2026-12-29T10:00", "2027-01-01T09:00"),
    ({"monthday": 1, "at": "08:00"}, "UTC", "2026-12-28T00:00", "2027-01-01T08:00"),
    ({"monthday": 31, "at": "08:00"}, "UTC", "2027-02-01T00:00", "2027-02-28T08:00"),
    # The clock on the wall decides, in winter and in summer.
    ({"weekdays": [0], "at": "08:00"}, "America/New_York", "2026-12-28T00:00", "2026-12-28T13:00"),
    ({"weekdays": [0], "at": "08:00"}, "America/New_York", "2026-07-06T00:00", "2026-07-06T12:00"),
    # It is already Tuesday in Tokyo.
    ({"weekdays": [1], "at": "06:00"}, "Asia/Tokyo", "2026-12-28T16:00", "2026-12-28T21:00"),
])
def test_next_run(schedule, zone, after, expected):
    assert next_run(Schedule(**schedule), zone, at(after)) == at(expected)


@pytest.mark.parametrize("schedule", [
    {"at": "08:00"}, {"weekdays": [], "at": "08:00"}, {"weekdays": [0], "monthday": 1, "at": "08:00"},
    {"weekdays": [7], "at": "08:00"}, {"monthday": 0, "at": "08:00"}, {"weekdays": [0], "at": "25:00"},
    {"weekdays": [0]},
])
def test_a_schedule_that_makes_no_sense_is_refused(sign_in, schedule):
    assert sign_in("owner").post(URL, json={**STOCK, "schedule": schedule}).status_code == 422


# --- Running ---------------------------------------------------------------


def test_steps_run_in_order_and_proposals_wait_for_a_person(sign_in, db):
    client = sign_in("owner")
    orders = db.scalar(select(func.count(PurchaseOrder.id)))
    done = run(client, create(client))
    assert (done["status"], done["trigger"]) == ("completed", "person")
    assert [s["status"] for s in done["steps"]] == ["completed", "completed"]
    assert done["steps"][0]["task_id"] < done["steps"][1]["task_id"]
    assert done["steps"][0]["summary"] and done["steps"][0]["sent"] == 0
    waiting = client.get("/api/approvals").json()
    assert done["steps"][1]["sent"] == len(waiting) > 0
    assert {a["status"] for a in waiting} == {"pending"}
    assert db.scalar(select(func.count(PurchaseOrder.id))) == orders
    assert db.scalar(select(AuditLog).where(AuditLog.action == "workflow.completed"))
    full, brief = (
        [e["action"] for e in client.get(f"/api/activity?brief={brief}").json()["items"]]
        for brief in ("false", "true"))
    assert brief == ["workflow.completed", "workflow.created", "demo.created"]
    assert {"auth.login", "agent.completed", "approval.requested"} <= set(full)


def test_running_again_does_not_ask_twice(sign_in):
    client = sign_in("owner")
    workflow = create(client)
    sent = run(client, workflow)["steps"][1]["sent"]
    again = run(client, workflow)["steps"][1]
    assert again["sent"] == 0 and f"{sent} already waiting" in again["note"]
    for approval in client.get("/api/approvals").json():
        client.post(f"/api/approvals/{approval['id']}/decision", json={"approve": False})
    after = run(client, workflow)["steps"][1]
    assert after["sent"] == 0 and f"{sent} left out" in after["note"]


def test_a_decision_from_long_ago_does_not_count(sign_in, db):
    client = sign_in("owner")
    workflow = create(client)
    sent = run(client, workflow)["steps"][1]["sent"]
    for approval in client.get("/api/approvals").json():
        client.post(f"/api/approvals/{approval['id']}/decision", json={"approve": False})
    for approval in db.scalars(select(Approval)):
        approval.decided_at -= timedelta(days=8)
    db.commit()
    assert run(client, workflow)["steps"][1]["sent"] == sent


def test_one_failing_step_does_not_stop_the_rest(sign_in, monkeypatch):
    client = sign_in("owner")
    workflow = create(client)

    def broken(*_):
        raise RuntimeError("broken")

    monkeypatch.setattr(type(REGISTRY["inventory"]), "stock_levels", broken)
    done = run(client, workflow)
    assert done["status"] == "partial"
    assert [s["status"] for s in done["steps"]] == ["failed", "completed"]


def test_permissions_are_checked_again_on_every_run(sign_in, db):
    client = sign_in("manager")
    workflow = create(client, {"name": "Money", "steps": [
        {"target": "finance.overdue_payments"}, {"target": "inventory.stock_levels"}]})
    user = db.scalar(select(User).where(User.email == "manager@northfield.example"))
    user.role = db.get_one(Role, "staff")
    db.commit()
    done = run(client, workflow)
    assert [s["status"] for s in done["steps"]] == ["skipped", "completed"]
    assert db.scalar(select(func.count(AgentTask.id))) == 1


def test_a_person_who_has_left_no_longer_runs_anything(sign_in, db):
    client = sign_in("owner")
    workflow = db.get_one(Workflow, create(client)["id"])
    run_id = service.start(db, workflow.owner, workflow.id).id
    workflow.owner.is_active = False
    db.commit()
    service.execute(lambda: nullcontext(db), run_id)
    assert db.get_one(WorkflowRun, run_id).status == "failed"
    assert db.scalar(select(func.count(AgentTask.id))) == 0


# --- The clock -------------------------------------------------------------


def make_due(db, workflow, ago=timedelta(days=9)):
    row = db.get_one(Workflow, workflow["id"])
    row.next_run_at = datetime.now(UTC) - ago
    db.commit()
    return row


def test_a_due_workflow_runs_once_however_long_the_server_was_off(sign_in, db):
    client = sign_in("owner")
    workflow = create(client, {**STOCK, "schedule": {"weekdays": [0, 1, 2, 3, 4, 5, 6], "at": "08:00"}})
    assert service.claim_due(db) == []
    row = make_due(db, workflow)
    [run_id] = service.claim_due(db)
    assert row.next_run_at > datetime.now(UTC)
    assert service.claim_due(db) == []
    service.execute(lambda: nullcontext(db), run_id)
    latest = client.get(f"{URL}/{workflow['id']}").json()["last_run"]
    assert (latest["trigger"], latest["status"]) == ("schedule", "completed")


def test_a_paused_workflow_waits(sign_in, db):
    client = sign_in("owner")
    workflow = create(client, {**STOCK, "schedule": {"weekdays": [0], "at": "08:00"}})
    paused = client.post(f"{URL}/{workflow['id']}/active", json={"active": False}).json()
    assert paused["next_run_at"] is None and not paused["is_active"]
    make_due(db, workflow)
    assert service.claim_due(db) == []
    assert client.post(f"{URL}/{workflow['id']}/active", json={"active": True}).json()["next_run_at"]


def test_it_never_runs_twice_at_once_and_recovers_from_a_restart(sign_in, db):
    client = sign_in("owner")
    workflow = create(client, {**STOCK, "schedule": {"weekdays": [0], "at": "08:00"}})
    row = db.get_one(Workflow, workflow["id"])
    stuck = service.start(db, row.owner, row.id)
    db.commit()
    assert client.post(f"{URL}/{row.id}/run").status_code == 409
    make_due(db, workflow)
    assert service.claim_due(db) == []
    stuck.started_at -= timedelta(minutes=20)
    db.commit()
    assert run(client, workflow)["status"] == "completed"
    db.refresh(stuck)
    assert stuck.status == "failed"


# --- Making and changing ---------------------------------------------------


def test_every_ready_made_workflow_can_be_created_and_run(sign_in):
    client = sign_in("owner")
    offered = client.get(f"{URL}/options").json()["templates"]
    assert [t["key"] for t in offered] == [t.key for t in TEMPLATES]
    for template in offered:
        body = {k: template[k] for k in ("name", "steps", "schedule")}
        assert run(client, create(client, body))["status"] == "completed", template["key"]


def test_only_steps_that_need_nobody_are_offered(sign_in):
    offered = {s["target"]: s for s in sign_in("owner").get(f"{URL}/options").json()["steps"]}
    assert len(offered) == 37
    assert not offered.keys() & {"administration.import_records", "customer_service.log_complaint",
                                 "hr.match_resume"}
    assert offered["inventory.reorder_plan"]["proposes"]
    assert not offered["inventory.stock_levels"]["proposes"]


def test_agents_say_truthfully_which_tasks_prepare_things(sign_in):
    client = sign_in("owner")
    for step in client.get(f"{URL}/options").json()["steps"]:
        agent, name = step["target"].split(".")
        task = client.post(f"/api/agents/{agent}/tasks", json={"capability": name}).json()
        assert step["proposes"] or not task["result"]["proposals"], step["target"]


def test_staff_get_only_what_their_role_allows(sign_in):
    client = sign_in("staff")
    options = client.get(f"{URL}/options").json()
    assert all(not {"finance.view", "hr.view"} & set(find_capability(s["target"])[1].permissions)
               for s in options["steps"])
    assert client.post(URL, json={"name": "x", "steps": [
        {"target": "finance.overdue_payments"}]}).status_code == 403


@pytest.mark.parametrize("body", [
    {"name": " ", "steps": STOCK["steps"]}, {"name": "x", "steps": []},
    {"name": "x", "steps": STOCK["steps"] * 6}, {"name": "x", "steps": [{"target": "finance.pay"}]},
    {"name": "x", "steps": [{"target": "administration.import_records"}]},
])
def test_unusable_workflows_are_refused(sign_in, body):
    assert sign_in("owner").post(URL, json=body).status_code == 422


def test_a_bad_input_names_its_step(sign_in):
    response = sign_in("owner").post(URL, json={"name": "x", "steps": [
        {"target": "inventory.stock_levels"},
        {"target": "finance.cash_flow", "inputs": {"days": 100000}}]})
    assert response.status_code == 422
    assert list(response.json()["error"]["fields"]) == ["steps.1.days"]


def test_asking_for_approval_is_ignored_where_nothing_is_prepared(sign_in):
    found = create(sign_in("owner"), {"name": "x", "steps": [
        {"target": "inventory.stock_levels", "send_for_approval": True}]})
    assert not found["steps"][0]["send_for_approval"]


def test_a_manager_can_stop_but_not_change_the_owners_workflow(sign_in):
    client = sign_in("owner")
    url = f"{URL}/{create(client)['id']}"
    sign_in("manager")
    seen = client.get(url).json()
    assert seen["can_stop"] and not seen["can_edit"]
    assert client.put(url, json=STOCK).status_code == 403
    assert client.post(f"{url}/run").status_code == 403
    assert client.post(f"{url}/active", json={"active": False}).status_code == 200
    assert client.post(f"{url}/active", json={"active": True}).status_code == 403
    sign_in("staff")
    assert client.get(url).status_code == 404 and client.get(URL).json() == []
    sign_in("manager")
    assert client.delete(url).status_code == 204 and client.get(url).status_code == 404


def test_editing_replaces_the_steps_and_schedule(sign_in, db):
    client = sign_in("owner")
    workflow = create(client)
    changed = client.put(f"{URL}/{workflow['id']}", json={
        "name": "Leads", "steps": [{"target": "sales_marketing.prioritise_leads"}],
        "schedule": {"monthday": 1, "at": "08:00"}}).json()
    assert changed["name"] == "Leads" and changed["next_run_at"]
    assert [s["title"] for s in changed["steps"]] == ["Prioritise leads"]
    assert db.scalar(select(func.count(Workflow.id))) == 1


def test_other_organisations_see_nothing(sign_in, client, db):
    workflow = create(sign_in("owner"))
    client.cookies.clear()
    assert client.get(URL).status_code == 401
    assert client.post("/api/auth/register", json={
        "organisation_name": "Other", "currency": "USD", "timezone": "UTC", "full_name": "Ann Other",
        "email": "ann@other.example", "password": "a-long-password-1"}).status_code == 201
    assert client.get(URL).json() == []
    for method, path in (("get", ""), ("delete", ""), ("post", "/run")):
        assert getattr(client, method)(f"{URL}/{workflow['id']}{path}").status_code == 404
    assert db.scalar(select(func.count(Organisation.id))) == 2
