"""Describing a problem: BIZIQ plans, agents work, and what they prepare goes to Approvals."""

import json
import time

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.database.models import Approval, AuditLog, PurchaseOrder
from app.orchestrator import solver
from tests.test_assistant import URL, ai, claude, gemini, sign_in, use_settings  # noqa: F401  (fixtures)
from tests.test_autopilot import next_task_id

PROBLEM = "We are running out of coffee and customers are complaining."
REASON = "The espresso beans will run out before a delivery can arrive."


def plan(*agents, helps=True):
    return ("solve__plan", {"records_can_help": helps, "agents": [
        {"agent": agent, "why": "Check what is going on.", "tasks": tasks} for agent, tasks in agents]})


PLAN = plan(("inventory", ["inventory__reorder_plan"]), ("finance", ["finance__cash_flow"]))
STOCK = plan(("inventory", ["inventory__reorder_plan"]))


@pytest.fixture
def owner(sign_in):  # noqa: F811
    return sign_in("owner")


def solve(client):
    response = client.post(URL, json={"question": PROBLEM, "solve": True})
    assert response.status_code == 202, response.text
    return client.get(f"{URL}/{response.json()['id']}").json()


def send(task_id, proposal=0, reason=REASON):
    return ("solve__send_for_approval", {"task_id": task_id, "proposal": proposal, "reason": reason})


def first_id(db):
    """The id of the first task after the look BIZIQ always starts with."""
    return next_task_id(db) + 1


def capabilities(found):
    return [t["capability"] for t in found["tasks"]]


def approvals(db):
    return db.scalar(select(func.count(Approval.id)))


def test_a_problem_becomes_a_plan_and_something_to_approve(ai, owner, db):  # noqa: F811
    task = first_id(db)
    ai.tools(PLAN, ("inventory__reorder_plan", {}))
    ai.tools(send(task))
    ai.text("Finding: Beans are low.\nAction: Approve the order.")
    found = solve(owner)
    assert (found["status"], found["solve"], found["error"]) == ("completed", True, None)
    assert [(p["agent"], p["name"]) for p in found["plan"]] == [
        ("inventory", "Inventory & Supplier"), ("finance", "Finance & Payment")]
    # Chosen agents prepare their part, and the model asking for it again adds no second task.
    assert capabilities(found) == [
        "attention", "reorder_plan", "stock_levels", "chase_deliveries", "cash_flow", "draft_reminders"]
    [action] = found["actions"]
    assert (action["status"], action["reason"], action["already_there"]) == ("pending", REASON, False)
    approval = owner.get("/api/approvals").json()[0]
    assert (approval["id"], approval["suggested_by"]) == (action["approval_id"], "BIZIQ")
    # A person still decides: nothing was ordered.
    assert not db.scalar(select(func.count(PurchaseOrder.id)).where(PurchaseOrder.status == "draft"))
    summaries = db.scalars(select(AuditLog.summary)).all()
    assert any(s.startswith("BIZIQ sent “") for s in summaries)
    assert any("worked on a problem" in s and "sent 1 for approval" in s for s in summaries)
    impact = owner.get("/api/autopilot/impact").json()
    assert (impact["by_autopilot"], impact["problems"]) == (0, 1) and impact["seconds_to_solution"] >= 0
    assert found["worth"] == [{"label": "Stock orders ready", "value": "1", "format": "number"}]


def test_the_same_thing_is_not_sent_twice(ai, owner, db):  # noqa: F811
    for _ in range(2):
        task = first_id(db)
        ai.tools(STOCK)
        ai.tools(send(task), send(task))
        ai.text("Done.")
        found = solve(owner)
        assert len(found["actions"]) == 1
    assert found["actions"][0]["already_there"] is True and approvals(db) == 1


def test_a_recent_rejection_is_respected(claude, owner, db):  # noqa: F811
    task = first_id(db)
    claude.tools(STOCK)
    claude.tools(send(task))
    claude.text("Sent.")
    [action] = solve(owner)["actions"]
    owner.post(f"/api/approvals/{action['approval_id']}/decision",
               json={"approve": False, "note": "We are changing supplier"})
    task, before = first_id(db), len(claude.sent)
    claude.tools(STOCK)
    claude.tools(send(task))
    claude.text("Left it.")
    assert solve(owner)["actions"] == []
    assert "We are changing supplier" in claude.sent[before]["messages"][0]["content"]
    assert "last 7 days" in claude.results()[0][2]


def test_unusable_calls_are_refused(ai, owner, db):  # noqa: F811
    task = first_id(db)
    ai.tools(plan(("magic", [])), plan(), ("solve__plan", {}), ("finance__record_payment", {}), ("inventory__reorder_plan", {}))
    ai.tools(send(task, proposal=99), send(task + 9999), send(task, reason="Short"))
    ai.tools(STOCK)
    ai.tools(send(task, proposal=99), send(task + 9999), send(task, reason="Short"))
    ai.text("Nothing worked.")
    found = solve(owner)
    assert [r[1] for r in ai.results()] == [True] * 3
    assert len(found["plan"]) == 1 and found["actions"] == [] and approvals(db) == 0
    assert capabilities(found) == ["attention", "reorder_plan", "stock_levels", "chase_deliveries"]


def test_leave_is_left_to_people(claude, owner, db):  # noqa: F811
    task = first_id(db)
    claude.tools(plan(("hr", ["hr__leave_requests"])))
    claude.tools(send(task))
    claude.text("Done.")
    solve(owner)
    assert "Leave is for people" in claude.results()[0][2] and approvals(db) == 0


def test_only_so_many_items_are_sent(ai, owner, db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(solver, "MAX_SENT", 0)
    task = first_id(db)
    ai.tools(STOCK)
    ai.tools(send(task))
    ai.text("Done.")
    assert solve(owner)["actions"] == [] and approvals(db) == 0


def test_what_was_sent_is_still_shown_when_the_answer_fails(ai, owner, db):  # noqa: F811
    task = first_id(db)
    ai.tools(STOCK)
    ai.tools(send(task))
    ai.error(400, "broken")
    found = solve(owner)
    assert (found["status"], found["model"], len(found["actions"])) == ("completed", None, 1)
    assert "without its explanation" in found["answer"] and "Inventory & Supplier: " in found["answer"]


def test_a_plain_question_cannot_send_anything(ai, owner, db):  # noqa: F811
    task = next_task_id(db)
    ai.tools(("inventory__reorder_plan", {}))
    ai.tools(send(task), PLAN)
    ai.text("No.")
    found = owner.post(URL, json={"question": PROBLEM}).json()
    found = owner.get(f"{URL}/{found['id']}").json()
    assert "solve__send_for_approval" not in ai.schemas()
    assert [r[1] for r in ai.results()] == [True, True]
    assert found["solve"] is False and found["actions"] == [] and approvals(db) == 0


def test_staff_only_get_what_their_role_allows(claude, sign_in, db):  # noqa: F811
    claude.tools(("finance__draft_reminders", {}))
    claude.text("I can't see that.")
    found = solve(sign_in("staff"))
    assert claude.results()[0][1] is True and capabilities(found) == ["attention"]
    assert json.loads(claude.sent[0]["messages"][0]["content"])["problem"] == PROBLEM


def test_a_model_that_forgets_to_send_is_reminded_once(ai, owner, db):  # noqa: F811
    task = first_id(db)
    ai.tools(PLAN)
    ai.text("First answer.")
    ai.tools(send(task))
    ai.text("Full answer.")
    found = solve(owner)
    assert found["answer"] == "Full answer." and len(found["actions"]) == 1
    ai.tools(PLAN)
    ai.text("First answer.")
    ai.text("None of it helps.")
    assert solve(owner)["actions"] == [] and not ai.replies


def test_the_first_answer_stands_if_the_reminder_fails(ai, owner):  # noqa: F811
    ai.tools(PLAN)
    ai.text("First answer.")
    ai.error(400, "broken")
    found = solve(owner)
    assert (found["status"], found["answer"]) == ("completed", "First answer.")


def test_the_quick_model_goes_first_and_the_main_one_takes_over(gemini, owner):  # noqa: F811
    gemini.error(503, "high demand")
    gemini.text("Finding: Fine.")
    gemini.text("Hello.")
    assert solve(owner)["status"] == "completed"
    owner.post(URL, json={"question": "How are we doing?"})
    quick, main = "gemini-3.5-flash-lite", "gemini-3.8-flash"
    assert [sent["model"] for sent in gemini.sent] == [quick, main, main]


def test_nothing_is_sent_when_the_records_cannot_help(ai, owner, db):  # noqa: F811
    task = first_id(db)
    ai.tools(plan(("inventory", ["inventory__reorder_plan"]), helps=False))
    ai.tools(("inventory__reorder_plan", {}))
    ai.tools(send(task))
    ai.text("The records don't cover the van.")
    found = solve(owner)
    assert ai.results()[0][1] is True and "Not sent" in ai.results()[0][2]
    assert (found["status"], found["actions"], approvals(db)) == ("completed", [], 0) and not ai.replies


@pytest.mark.parametrize("tasks", [[], ["made_up"], ["finance__cash_flow", "sales_marketing__made_up"]])
def test_an_agent_in_the_plan_always_does_something(ai, owner, tasks):  # noqa: F811
    ai.tools(plan(("sales_marketing", tasks)))
    ai.text("Finding: Sales fell.")
    assert capabilities(solve(owner)) == ["attention", "sales_trends"]


def test_the_usual_checks_exist_and_need_no_inputs():
    assert solver.USUAL_CHECK.keys() == solver.REGISTRY.keys()
    assert {f"{agent}__{name}" for agent, name in solver.USUAL_CHECK.items()} <= solver.NO_INPUTS


def test_rules_choose_the_agents_when_the_model_never_answers(ai, owner, db):  # noqa: F811
    ai.error(400, "broken")
    found = solve(owner)  # the problem mentions running out and customers complaining
    assert (found["status"], found["model"], found["actions"]) == ("completed", None, [])
    assert [step["agent"] for step in found["plan"]] == ["inventory", "customer_service"]
    assert capabilities(found) == [
        "attention", "stock_levels", "chase_deliveries", "reorder_plan", "open_complaints", "draft_replies"]
    assert approvals(db) == 0


def test_a_failed_connection_check_does_not_stop_the_agents(ai, owner, db):  # noqa: F811
    ai.model_error = ai.bad_key
    ai.error(400, "broken")
    status = owner.get("/api/assistant/status").json()
    assert (status["state"], status["can_solve"]) == ("error", True)
    assert owner.post(URL, json={"question": "Who owes us money?"}).status_code == 503
    found = solve(owner)
    assert (found["status"], found["model"]) == ("completed", None)
    assert "stock_levels" in capabilities(found) and approvals(db) == 0


def test_a_problem_needs_a_key_and_a_demo_that_may_use_it(claude, sign_in, client, monkeypatch):  # noqa: F811
    body = {"question": "My supplier is late", "solve": True}
    assert client.post("/api/auth/demo").status_code == 201
    monkeypatch.setattr(Settings, "demo_may_use_ai", property(lambda _: False))
    assert client.post(URL, json=body).status_code == 503
    use_settings(monkeypatch, ai_provider="gemini")
    assert sign_in("owner").post(URL, json=body).status_code == 503


def test_rules_do_not_guess(ai, owner):  # noqa: F811
    ai.error(400, "broken")
    response = owner.post(URL, json={"question": "Something feels wrong", "solve": True})
    found = owner.get(f"{URL}/{response.json()['id']}").json()
    assert found["status"] == "failed" and "simple rules" in found["error"]


def test_rules_keep_to_the_role(ai, sign_in):  # noqa: F811
    ai.error(400, "broken")
    response = sign_in("staff").post(URL, json={"question": "Customers owe us money", "solve": True})
    found = sign_in("staff").get(f"{URL}/{response.json()['id']}").json()
    assert [step["agent"] for step in found["plan"]] == ["customer_service"]


def test_a_slow_model_does_not_keep_anyone_waiting(owner, claude, monkeypatch):  # noqa: F811
    monkeypatch.setattr(solver, "MAX_SECONDS", 0.2)
    monkeypatch.setattr(solver.ai_service.Conversation, "ask", lambda *_: time.sleep(1.5))
    start = time.monotonic()
    found = solve(owner)
    assert (found["status"], found["model"]) == ("completed", None) and len(found["plan"]) == 2
    assert time.monotonic() - start < 1.5 + 3 and not claude.sent


def test_a_business_without_records_gets_advice_and_no_invented_work(ai, sign_in, client, db):  # noqa: F811
    assert client.post("/api/auth/register", json={
        "organisation_name": "New", "currency": "USD", "timezone": "UTC", "full_name": "Sam New",
        "email": "sam@example.com", "password": "correct horse battery",
    }).status_code == 201
    ai.tools(plan(("inventory", ["inventory__reorder_plan"])), ("inventory__reorder_plan", {}))
    ai.text("Finding: There are no records yet.\n- Call the supplier.\n- Tell customers.")
    found = solve(client)
    assert (found["status"], found["tasks"], found["actions"], approvals(db)) == ("completed", [], [], 0)
    assert [step["agent"] for step in found["plan"]] == ["inventory"]
    assert [result[1] for result in ai.results()] == [False, True]
    assert ai.schemas().keys() == {"solve__plan"} and "no records" in ai.system()
    assert found["answer"] == "Finding: There are no records yet.\nAction:\n- Call the supplier.\n- Tell customers."


def test_without_records_or_a_model_it_fails_plainly(ai, sign_in, client):  # noqa: F811
    client.post("/api/auth/register", json={
        "organisation_name": "New", "currency": "USD", "timezone": "UTC", "full_name": "Sam New",
        "email": "sam@example.com", "password": "correct horse battery"})
    ai.error(400, "broken")
    found = solve(client)
    assert (found["status"], found["plan"], found["tasks"]) == ("failed", [], []) and found["error"]
