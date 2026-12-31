"""Approvals: agents propose, a person decides, and only then do the records change."""

from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.agents.registry import REGISTRY
from app.database.models import (
    Approval, AuditLog, Complaint, Invoice, InventoryItem, LeaveRequest, Payment, PurchaseOrder,
    PurchaseOrderLine, User,
)
from app.seed import create_demo

URL = "/api/approvals"


@pytest.fixture
def sign_in(client, db):
    create_demo(db, "a-demo-password")
    db.commit()

    def _sign_in(role):
        assert client.post("/api/auth/login", json={
            "email": f"{role}@northfield.example", "password": "a-demo-password",
        }).status_code == 200
        return client

    return _sign_in


def run(client, target):
    agent, name = target.split(".")
    response = client.post(f"/api/agents/{agent}/tasks", json={"capability": name})
    assert response.status_code == 201, response.text
    return response.json()


def propose(client, target, position=0):
    task = run(client, target)
    response = client.post(URL, json={"task_id": task["id"], "proposal": position})
    assert response.status_code == 201, response.text
    return response.json()


def decide(client, approval, approve=True, **extra):
    return client.post(f"{URL}/{approval['id']}/decision", json={"approve": approve, **extra})


def test_a_purchase_order_goes_from_proposal_to_ordered(sign_in, db):
    client = sign_in("owner")
    before = db.scalar(select(func.count(PurchaseOrder.id)))
    found = propose(client, "inventory.reorder_plan")
    assert found["status"] == "pending" and found["can_decide"]
    assert Decimal(found["total"]) == sum(Decimal(line["cost"]) for line in found["lines"])
    assert db.scalar(select(func.count(PurchaseOrder.id))) == before  # nothing until approved

    approved = decide(client, found).json()
    order = db.scalar(select(PurchaseOrder).order_by(PurchaseOrder.id.desc()))
    lines = db.scalars(select(PurchaseOrderLine).where(PurchaseOrderLine.order_id == order.id)).all()
    assert (approved["status"], order.status, order.ordered_on) == ("approved", "draft", None)
    assert sum(line.quantity * line.unit_cost for line in lines) == Decimal(found["total"])
    assert order.number in approved["body"] and "[order number]" not in approved["body"]

    sent = client.post(f"{URL}/{found['id']}/sent").json()
    assert (sent["status"], order.status) == ("done", "ordered")
    assert order.expected_on > order.ordered_on
    assert client.post(f"{URL}/{found['id']}/sent").status_code == 409
    # The next plan counts what is now on order.
    subjects = [p["subject"] for p in run(client, "inventory.reorder_plan")["result"]["proposals"]]
    assert found["subject"] not in subjects
    assert set(db.scalars(select(AuditLog.action).where(AuditLog.action.like("approval.%")))) == {
        "approval.requested", "approval.approved", "approval.sent"}


def test_an_approved_order_can_be_cancelled_before_it_is_sent(sign_in, db):
    client = sign_in("owner")
    found = propose(client, "inventory.reorder_plan")
    decide(client, found)
    assert decide(client, found).status_code == 409
    assert decide(client, found, approve=False).json()["status"] == "rejected"
    assert db.scalar(select(PurchaseOrder.status).order_by(PurchaseOrder.id.desc())) == "cancelled"


def test_an_order_for_a_retired_item_is_stopped(sign_in, db):
    client = sign_in("owner")
    found = propose(client, "inventory.reorder_plan")
    for item in db.scalars(select(InventoryItem)):
        item.is_active = False
    db.commit()
    before = db.scalar(select(func.count(PurchaseOrder.id)))
    assert decide(client, found).status_code == 409
    assert db.scalar(select(func.count(PurchaseOrder.id))) == before


def test_the_same_thing_cannot_wait_twice(sign_in):
    client = sign_in("owner")
    found = propose(client, "inventory.reorder_plan")
    task = run(client, "inventory.reorder_plan")
    again = client.post(URL, json={"task_id": task["id"], "proposal": 0})
    assert again.status_code == 409
    decide(client, found, approve=False, note="Too early")
    assert client.post(URL, json={"task_id": task["id"], "proposal": 0}).status_code == 201


def test_a_reminder_can_be_edited_and_is_stopped_once_paid(sign_in, db):
    client = sign_in("owner")
    first = propose(client, "finance.draft_reminders", 0)
    second = propose(client, "finance.draft_reminders", 1)
    assert "@" in first["to"]
    assert decide(client, first, body="Please pay.").json()["body"] == "Please pay."
    invoices = db.scalar(select(Approval.payload).where(Approval.id == second["id"]))["invoices"]
    invoice = db.scalar(select(Invoice).where(Invoice.number == invoices[0]))
    db.add(Payment(organisation_id=invoice.organisation_id, invoice_id=invoice.id,
                   amount=invoice.total, paid_on=invoice.due_on))
    db.commit()
    response = decide(client, second)
    assert response.status_code == 409 and "has been paid" in response.json()["error"]["message"]


def test_a_reply_moves_the_complaint_on_only_when_sent(sign_in, db):
    client = sign_in("owner")
    task = run(client, "customer_service.draft_replies")
    position = next(
        i for i, p in enumerate(task["result"]["proposals"])
        if db.get(Complaint, p["data"]["complaint_id"]).status == "open")
    found = client.post(URL, json={"task_id": task["id"], "proposal": position}).json()
    complaint = db.get(Complaint, task["result"]["proposals"][position]["data"]["complaint_id"])
    decide(client, found)
    assert complaint.status == "open"
    client.post(f"{URL}/{found['id']}/sent")
    assert complaint.status == "in_progress"


@pytest.mark.parametrize(("approve", "leave", "status"), [
    (True, "approved", "done"), (False, "declined", "rejected")])
def test_leave_is_decided_by_a_named_person(sign_in, db, approve, leave, status):
    client = sign_in("manager")
    found = propose(client, "hr.leave_requests")
    assert [label for label, _ in found["facts"]][3:5] == ["From", "To"]
    assert decide(client, found, approve=approve).json()["status"] == status
    request = db.get(LeaveRequest, db.get(Approval, found["id"]).payload["leave_id"])
    manager = db.scalar(select(User.id).where(User.email == "manager@northfield.example"))
    assert (request.status, request.decided_by_user_id) == (leave, manager)


def test_staff_can_ask_but_not_decide_or_see_costs(sign_in):
    owners = propose(sign_in("owner"), "finance.draft_reminders")
    client = sign_in("staff")
    found = propose(client, "inventory.reorder_plan")
    assert not found["can_decide"] and found["total"] is None
    assert all(line["cost"] is None for line in found["lines"])
    assert [a["id"] for a in client.get(URL).json()] == [found["id"]]
    assert decide(client, found).status_code == 403
    assert decide(client, owners).status_code == 404
    assert client.post(f"{URL}/{found['id']}/sent").status_code == 403
    listed = sign_in("manager").get(URL).json()
    assert {a["id"] for a in listed} == {owners["id"], found["id"]}


def test_proposals_come_from_the_stored_result(sign_in):
    client = sign_in("owner")
    task = run(client, "inventory.stock_levels")
    assert client.post(URL, json={"task_id": task["id"], "proposal": 0}).status_code == 404
    task = run(client, "inventory.reorder_plan")
    for position in (-1, 99):
        assert client.post(URL, json={"task_id": task["id"], "proposal": position}).status_code == 404
    assert client.post(URL, json={"task_id": 10**9, "proposal": 0}).status_code == 404


def test_other_organisations_are_out_of_reach(sign_in, client, db):
    found = propose(sign_in("owner"), "inventory.reorder_plan")
    assert client.post("/api/auth/register", json={
        "organisation_name": "Other", "currency": "USD", "timezone": "UTC", "full_name": "Other",
        "email": "other@x.example", "password": "a-long-password-1"}).status_code < 300
    assert client.get(URL).json() == []
    assert decide(client, found).status_code == 404


def test_attention_lists_the_same_items_as_the_overview(sign_in, db):
    client = sign_in("owner")
    propose(client, "inventory.reorder_plan")
    result = run(client, "business_intelligence.attention")["result"]
    shown = client.get("/api/dashboard").json()["alerts"]
    assert [r["finding"] for r in result["tables"][0]["rows"]] == [a["title"] for a in shown]
    figures = {f["label"]: f["value"] for f in result["figures"]}
    assert figures["Waiting for approval"] == 1
    staff = run(sign_in("staff"), "business_intelligence.attention")["result"]
    assert "Waiting for approval" not in {f["label"] for f in staff["figures"]}
    assert not any("late paying" in r["finding"] for r in staff["tables"][0]["rows"])


def test_every_kind_agents_propose_can_be_decided(sign_in):
    from app.services.approval_service import KINDS

    client, seen = sign_in("owner"), set()
    for agent in REGISTRY.values():
        for name, item in agent.capabilities.items():
            if all(not f.is_required() for f in item.inputs.model_fields.values()):
                result = run(client, f"{agent.key}.{name}")["result"]
                seen |= {p["kind"] for p in result["proposals"]}
    assert seen == set(KINDS)
