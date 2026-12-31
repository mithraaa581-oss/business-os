"""Late deliveries: the message to the supplier, its approval, and what it adds up to."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.database.models import (
    AgentTask, Approval, InventoryItem, Invoice, Organisation, Payment, PurchaseOrder, PurchaseOrderLine,
    Supplier, User,
)
from app.services import impact_service
from app.services.alert_service import find_alerts
from tests.test_agents import run, today, user  # noqa: F401  (fixtures)
from tests.test_approvals import URL
from tests.test_assistant import sign_in  # noqa: F401  (fixture)

CHASE = "inventory.chase_deliveries"


@pytest.fixture
def order(add, today):  # noqa: F811
    def _order(number, late, status="ordered"):
        mill = add(Supplier, name=f"Mill {number}", email="orders@mill.example")
        lamp = add(InventoryItem, sku=number, name=f"Lamp {number}", supplier_id=mill.id, unit_cost=2,
                   unit_price=5, reorder_point=1, reorder_quantity=10)
        found = add(PurchaseOrder, number=number, supplier_id=mill.id, status=status,
                    ordered_on=today - timedelta(days=60), expected_on=today - timedelta(days=late))
        add(PurchaseOrderLine, order_id=found.id, item_id=lamp.id, quantity=12, unit_cost=2)
        return found

    return _order


def test_only_late_open_orders_are_chased_oldest_first(run, order):  # noqa: F811
    order("PO-1", 3)
    order("PO-2", 9)
    order("PO-3", 0)
    order("PO-4", 9, "received")
    result = run(CHASE)
    assert [row["number"] for row in result["tables"][0]["rows"]] == ["PO-2", "PO-1"]
    first = result["proposals"][0]
    assert first["kind"] == "delivery_chase" and first["data"]["to"] == "orders@mill.example"
    body = first["data"]["body"]
    assert "PO-2" in body and "9 days late" in body and "12 x Lamp PO-2" in body and "out of stock" in body


def test_nothing_late(run, order):  # noqa: F811
    order("PO-1", 0)
    result = run(CHASE)
    assert result["proposals"] == [] and result["summary"] == "No delivery is late."


@pytest.fixture
def chase(sign_in, db):  # noqa: F811
    """A late order in the demo, and the message about it, waiting for approval."""
    client = sign_in("owner")
    org = db.scalar(select(Organisation).where(Organisation.is_demo))
    late = db.scalar(select(PurchaseOrder).where(
        PurchaseOrder.organisation_id == org.id, PurchaseOrder.status == "ordered"))
    late.expected_on = impact_service.local_date(org, late.created_at) - timedelta(days=8)
    db.commit()
    task = client.post("/api/agents/inventory/tasks", json={"capability": "chase_deliveries", "inputs": {}})
    assert task.status_code in (200, 201), task.text
    approval = client.post(URL, json={"task_id": task.json()["id"], "proposal": 0})
    assert approval.status_code == 201, approval.text
    late = db.get(PurchaseOrder, db.get(Approval, approval.json()["id"]).payload["order_id"])
    return client, approval.json(), late


def test_a_message_goes_through_approval_and_is_counted(chase, db):
    client, approval, late = chase
    assert approval["kind_label"] == "Message about a late delivery" and "firm date" in approval["impact"]
    approved = client.post(f"{URL}/{approval['id']}/decision", json={"approve": True})
    assert approved.json()["status"] == "approved"
    assert client.get("/api/autopilot/impact").json()["deliveries_chased"] == 0  # approved isn't sent
    assert client.post(f"{URL}/{approval['id']}/sent").json()["status"] == "done"
    assert client.get("/api/autopilot/impact").json()["deliveries_chased"] == 1
    assert late.status == "ordered"  # asking changes nothing about the order


def test_it_cannot_be_approved_once_the_order_has_arrived(chase, db):
    client, approval, late = chase
    late.status = "received"
    db.commit()
    assert client.post(f"{URL}/{approval['id']}/decision", json={"approve": True}).status_code == 409


def test_a_late_delivery_warning_leads_to_the_message(db, org, order, today):  # noqa: F811
    order("PO-1", 9)
    warning = next(a for a in find_alerts(db, org.id, today, True) if a.kind == "supplier_delay")
    assert CHASE in str(warning.model_dump())


def test_what_is_at_stake_uses_what_is_owed_today(db, org, add, user, today):  # noqa: F811
    def bill(number, direction, total, paid):
        found = add(Invoice, number=number, direction=direction, status="issued", total=total,
                    issued_on=today - timedelta(days=40), due_on=today - timedelta(days=10),
                    **({"supplier_id": supplier.id} if direction == "payable" else {"customer_id": customer.id}))
        if paid:
            add(Payment, invoice_id=found.id, amount=paid, paid_on=today)
        return found

    from app.database.models import Customer
    supplier, customer = add(Supplier, name="Mill"), add(Customer, name="Cafe")
    bill("A", "receivable", 100, 30)
    double = bill("B", "payable", 80, 0)
    task = add(AgentTask, agent_key="finance", capability="x", requested_by_user_id=user.id, status="completed",
               result={"summary": "x"}, inputs={})

    def approval(kind, payload, status="pending"):
        return Approval(organisation_id=org.id, kind=kind, subject=kind, title="x", payload=payload,
                        status=status, requested_by_user_id=user.id, task_id=task.id)

    items = [approval("payment_reminder", {"invoices": ["A"]}), approval("payment_reminder", {"invoices": ["A"]}),
             approval("supplier_query", {"invoice_id": double.id}), approval("delivery_chase", {}),
             approval("complaint_reply", {}, "rejected")]
    found = {w.label: float(w.value) for w in impact_service.at_stake(db, org, items, True)}
    assert found == {"Overdue money to ask for": 70, "Possible double payment to hold": 80,
                     "Late deliveries to chase": 1}
    assert [w.label for w in impact_service.at_stake(db, org, items, False)] == ["Late deliveries to chase"]


def test_staff_do_not_see_the_impact(sign_in):  # noqa: F811
    assert sign_in("staff").get("/api/autopilot/impact").status_code == 403
