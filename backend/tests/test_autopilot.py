"""Autopilot: what starts an investigation, what it may decide, and what it can never do."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.database.models import (
    AgentTask, Approval, Autopilot, AutopilotRun, Invoice, Payment, PurchaseOrder, User,
)
from app.orchestrator import autopilot
from app.services import ai_service
from tests.test_assistant import ai, claude, sign_in  # noqa: F401  (fixtures)

URL = "/api/autopilot"
REASON = "The espresso beans will run out before a delivery can arrive."


@pytest.fixture
def owner(sign_in):  # noqa: F811
    return sign_in("owner")


def alerts(db):
    user = db.scalar(select(User).where(User.email == "owner@northfield.example"))
    return autopilot.current_alerts(db, user)


def stock_alert(db):
    return next(a.id for a in alerts(db) if a.kind == "low_stock")


def next_task_id(db):
    """reorder_plan is the first task; the tasks it hands out get later ids."""
    return db.scalar(select(func.nextval(func.pg_get_serial_sequence("agent_tasks", "id")))) + 1


def send(task_id, alert_id, proposal=0, reason=REASON):
    return ("autopilot__send_for_approval", {
        "task_id": task_id, "proposal": proposal, "alert_ids": [alert_id], "reason": reason})


def record(alert_id, outcome="needs_person"):
    return ("autopilot__record_decision", {
        "alert_ids": [alert_id], "outcome": outcome, "reason": REASON, "next_step": "Call them."})


def run_now(client):
    response = client.post(f"{URL}/runs")
    assert response.status_code == 202, response.text
    return client.get(URL).json()["runs"][0]


def turn(client, on):
    response = client.post(f"{URL}/active", json={"active": on})
    assert response.status_code == 200, response.text
    return response.json()


def settings(db):
    return db.scalar(select(Autopilot))


def make_due(db):
    settings(db).next_check_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()


def test_investigates_and_sends_an_order_with_its_reason(ai, owner, db):  # noqa: F811
    alert, task = stock_alert(db), next_task_id(db)
    ai.tools(("inventory__reorder_plan", {}))
    ai.tools(send(task, alert), record(alerts(db)[0].id))
    ai.text("I prepared an order.")
    run = run_now(owner)
    assert (run["status"], run["summary"], run["error"]) == ("completed", "I prepared an order.", None)
    assert [t["capability"] for t in run["tasks"]] == ["reorder_plan"]
    assert [d["outcome"] for d in run["decisions"]] == ["sent", "needs_person"]
    assert run["decisions"][0]["approval_status"] == "pending"
    approval = owner.get("/api/approvals").json()[0]
    assert approval["reason"] == REASON and approval["status"] == "pending"
    # A person still decides: nothing was ordered.
    assert not db.scalar(select(func.count(PurchaseOrder.id)).where(PurchaseOrder.status == "draft"))


def test_model_sees_numbered_proposals_and_warnings(claude, owner, db):  # noqa: F811
    task = next_task_id(db)
    claude.tools(("inventory__reorder_plan", {}))
    claude.text("Done.")
    run_now(owner)
    result = json.loads(claude.results()[0][2])
    assert result["task_id"] == task and result["proposals"][0]["proposal"] == 0
    assert "Dear" not in json.dumps(result["proposals"]) and "body" not in result["proposals"][0]
    marked = {t["name"] for t in claude.sent[0]["tools"] if "Prepares items" in t["description"]}
    assert marked == {"risk__duplicate_bills", "inventory__reorder_plan", "finance__draft_reminders",
                      "inventory__chase_deliveries", "customer_service__draft_replies"}
    opening = json.loads(claude.sent[0]["messages"][0]["content"])
    assert {w["id"] for w in opening["warnings"]} <= {a.id for a in alerts(db)}


def test_unusable_decisions_are_refused(ai, owner, db):  # noqa: F811
    alert, task = stock_alert(db), next_task_id(db)
    ai.tools(("inventory__reorder_plan", {}))
    ai.tools(send(task, "low_stock-0"), send(task, alert, proposal=99), send(task + 9999, alert),
             send(task, alert, reason="Short"), record(alert, outcome="approve_it"))
    ai.text("Nothing worked.")
    run = run_now(owner)
    assert [r[1] for r in ai.results()] == [True] * 5
    assert run["decisions"] == [] and db.scalar(select(func.count(Approval.id))) == 0


def test_leave_is_left_to_people(claude, owner, db):  # noqa: F811
    task = next_task_id(db)
    claude.tools(("hr__leave_requests", {}))
    claude.tools(send(task, stock_alert(db)))
    claude.text("Done.")
    run_now(owner)
    assert "Leave is for people" in claude.results()[0][2]
    assert db.scalar(select(func.count(Approval.id))) == 0


def test_a_rejection_is_remembered_and_not_repeated(claude, owner, db):  # noqa: F811
    alert, task = stock_alert(db), next_task_id(db)
    claude.tools(("inventory__reorder_plan", {}))
    claude.tools(send(task, alert))
    claude.text("Sent.")
    run_now(owner)
    approval = owner.get("/api/approvals").json()[0]
    owner.post(f"/api/approvals/{approval['id']}/decision",
               json={"approve": False, "note": "We are changing supplier"})
    task, before = next_task_id(db), len(claude.sent)
    claude.tools(("inventory__reorder_plan", {}))
    claude.tools(send(task, alert))
    claude.text("Left it.")
    run_now(owner)
    assert "We are changing supplier" in claude.sent[before]["messages"][0]["content"]
    assert "last 7 days" in claude.results()[0][2]
    assert db.scalar(select(func.count(Approval.id))) == 1


def test_watches_and_only_reacts_to_something_new(claude, owner, db):  # noqa: F811
    assert turn(owner, True)["is_active"]
    first = autopilot.claim_due(db)
    assert len(first) == 1 and autopilot.claim_due(db) == []
    run = db.get(AutopilotRun, first[0])
    assert run.trigger == "watch" and len(run.alerts) == autopilot.MAX_ALERTS
    run.status, run.summary, run.finished_at = "completed", "Done.", datetime.now(UTC)
    # Whatever didn't fit comes next, and then there is nothing new.
    seen = settings(db)
    seen.seen = {a.id: a.severity for a in alerts(db)}
    make_due(db)
    assert autopilot.claim_due(db) == []
    # More serious than before, so worth another look.
    worst = next(a.id for a in alerts(db) if a.severity == "critical")
    seen.seen = {**seen.seen, worst: "warning"}
    make_due(db)
    again = autopilot.claim_due(db)
    assert [a["id"] for a in db.get(AutopilotRun, again[0]).alerts] == [worst]


def test_daily_limit(claude, owner, db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(autopilot, "MAX_DAILY", 0)
    turn(owner, True)
    assert autopilot.claim_due(db) == [] and settings(db).seen == {}


def test_no_run_while_the_ai_is_unreachable(claude, owner, db, monkeypatch):  # noqa: F811
    turn(owner, True)
    claude.model_error = claude.bad_key
    monkeypatch.setattr(ai_service, "_cached", None)
    assert autopilot.claim_due(db) == [] and settings(db).seen == {}
    assert owner.post(f"{URL}/runs").status_code == 503


def test_turning_it_off_stops_a_run_from_deciding(claude, owner, db):  # noqa: F811
    from contextlib import nullcontext

    turn(owner, True)
    [run_id] = autopilot.claim_due(db)
    turn(owner, False)
    claude.tools(record(db.get(AutopilotRun, run_id).alerts[0]["id"]))
    autopilot.handle(lambda: nullcontext(db), run_id)
    run = db.get(AutopilotRun, run_id)
    assert run.status == "failed" and "turned off" in run.error and run.decisions == []


def test_a_failed_run_looks_again_later(claude, owner, db):  # noqa: F811
    from contextlib import nullcontext

    turn(owner, True)
    [run_id] = autopilot.claim_due(db)
    assert settings(db).seen
    claude.error(429, "slow down")
    autopilot.handle(lambda: nullcontext(db), run_id)
    assert db.get(AutopilotRun, run_id).status == "failed" and settings(db).seen == {}


def test_turns_itself_off_when_its_owner_leaves(claude, owner, db):  # noqa: F811
    turn(owner, True)
    db.scalar(select(User).where(User.email == "owner@northfield.example")).is_active = False
    db.commit()
    assert autopilot.claim_due(db) == [] and not settings(db).is_active


def test_one_run_at_a_time(claude, owner, db):  # noqa: F811
    turn(owner, True)
    [run_id] = autopilot.claim_due(db)
    assert owner.post(f"{URL}/runs").status_code == 409
    db.get(AutopilotRun, run_id).started_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    assert owner.get(URL).json()["runs"][0]["status"] == "failed"


def test_staff_cannot_use_it(claude, sign_in):  # noqa: F811
    client = sign_in("staff")
    assert client.get(URL).status_code == 403
    assert client.post(f"{URL}/runs").status_code == 403
    assert client.post(f"{URL}/active", json={"active": True}).status_code == 403


def test_impact_counts_only_what_records_show(claude, owner, db):  # noqa: F811
    empty = owner.get(URL).json()["impact"]
    assert empty["prepared"] == 0 and empty["minutes_to_ready"] is None
    task = owner.post("/api/agents/finance/tasks",
                      json={"capability": "draft_reminders", "inputs": {}}).json()
    approval = owner.post("/api/approvals", json={"task_id": task["id"], "proposal": 0}).json()
    link = f"/api/approvals/{approval['id']}"
    owner.post(f"{link}/decision", json={"approve": True})
    assert owner.get(URL).json()["impact"]["money"]["chased"] == "0"  # approved, but not sent
    owner.post(f"{link}/sent")
    numbers = db.get(Approval, approval["id"]).payload["invoices"]
    invoices = db.scalars(select(Invoice).where(Invoice.number.in_(numbers))).all()
    owed = {i.id: i.total - (db.scalar(select(func.sum(Payment.amount)).where(
        Payment.invoice_id == i.id)) or 0) for i in invoices}
    first = invoices[0]
    db.add(Payment(organisation_id=first.organisation_id, invoice_id=first.id, origin="sample",
                   amount=owed[first.id], paid_on=datetime.now(UTC).date()))
    db.commit()
    impact = owner.get(URL).json()["impact"]
    assert float(impact["money"]["chased"]) == float(sum(owed.values()))
    assert float(impact["money"]["collected"]) == float(owed[first.id])
    assert (impact["reminders_sent"], impact["accepted"], impact["by_autopilot"]) == (1, 1, 0)
    assert db.scalar(select(func.count(AgentTask.id))) == 1
