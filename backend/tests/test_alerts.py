from datetime import timedelta
from decimal import Decimal

import pytest

from app.database.models import (
    BusinessDocument,
    Complaint,
    ComplianceDocument,
    ComplianceRequirement,
    Customer,
    Expense,
    InventoryItem,
    Invoice,
    Organisation,
    Payment,
    PurchaseOrder,
    StockMovement,
    Supplier,
)
from app.services.alert_service import find_alerts
from tests.conftest import TODAY


def ago(days):
    return TODAY - timedelta(days=days)


@pytest.fixture
def alerts(db, org):
    return lambda finance=True: find_alerts(db, org.id, TODAY, finance)


@pytest.fixture
def customer(add):
    return add(Customer, name="Acorn")


@pytest.fixture
def invoice(add, customer):
    def _invoice(due_days_ago, number="INV-1", total="100.00", status="issued"):
        return add(Invoice, number=number, direction="receivable", customer_id=customer.id,
                   status=status, issued_on=ago(90), due_on=ago(due_days_ago),
                   total=Decimal(total))

    return _invoice


@pytest.mark.parametrize(
    ("late", "severity"),
    [(0, None), (1, "info"), (7, "info"), (8, "warning"), (30, "warning"), (31, "critical")],
)
def test_overdue_severity_boundaries(alerts, invoice, late, severity):
    invoice(late)
    assert [a.severity for a in alerts()] == ([severity] if severity else [])


def test_overdue_uses_the_unpaid_balance(add, alerts, invoice):
    partly = invoice(10, "INV-1")
    add(Payment, invoice_id=partly.id, amount=Decimal("60.10"), paid_on=ago(5))
    paid = invoice(10, "INV-2")
    add(Payment, invoice_id=paid.id, amount=Decimal("40.00"), paid_on=ago(5))
    add(Payment, invoice_id=paid.id, amount=Decimal("60.00"), paid_on=ago(4))
    invoice(10, "INV-3", status="void")
    found = alerts()
    assert [a.id for a in found] == [f"overdue_invoice-{partly.id}"]
    assert found[0].evidence[0].value == Decimal("39.90")


def test_monetary_alerts_are_hidden_without_finance_access(alerts, invoice):
    invoice(10)
    assert alerts(finance=False) == []


@pytest.mark.parametrize(
    ("on_hand", "severity"), [(11, None), (10, "warning"), (0, "critical")]
)
def test_low_stock_from_movements(add, alerts, on_hand, severity):
    item = add(InventoryItem, sku="A", name="Cups", unit_cost=1, unit_price=2, reorder_point=10,
               reorder_quantity=50)
    add(StockMovement, item_id=item.id, quantity=20, reason="opening", moved_on=ago(9))
    add(StockMovement, item_id=item.id, quantity=on_hand - 20, reason="sale", moved_on=ago(1))
    assert [a.severity for a in alerts()] == ([severity] if severity else [])


def test_late_delivery(add, alerts):
    supplier = add(Supplier, name="Birch")
    for number, status, expected in [("1", "ordered", 8), ("2", "ordered", 0), ("3", "received", 9)]:
        add(PurchaseOrder, number=number, supplier_id=supplier.id, status=status,
            ordered_on=ago(20), expected_on=ago(expected))
    assert [(a.severity, a.title) for a in alerts()] == [
        ("critical", "Birch is 8 days late delivering 1")
    ]


def test_complaints_past_target(add, alerts, customer):
    for ref, age, priority, status in [
        ("A", 3, "high", "open"), ("B", 4, "normal", "open"), ("C", 4, "high", "open"),
        ("D", 9, "high", "resolved"),
    ]:
        add(Complaint, reference=ref, customer_id=customer.id, category="Delivery", subject="Late",
            body="Late", priority=priority, status=status, opened_on=ago(age),
            resolved_on=TODAY if status == "resolved" else None)
    found = alerts()
    assert [(a.evidence[0].value, a.severity) for a in found if a.kind == "unresolved_complaint"] == [
        ("C", "critical"), ("B", "warning"),
    ]
    # Four in a month after none is a rise too.
    assert [a.severity for a in found if a.kind != "unresolved_complaint"] == ["warning"]


def test_compliance_deadlines_and_missing_documents(add, alerts):
    def requirement(title, due_in, **fields):
        return add(ComplianceRequirement, title=title, source="Policy 4", due_on=ago(-due_in),
                   **fields)

    requirement("Overdue", -1)
    requirement("Missing", 30)
    requirement("Far away", 31)
    requirement("Done", -5, completed_on=ago(6))
    on_file = requirement("On file", 14)
    document = add(BusinessDocument, title="Proof", category="Compliance")
    add(ComplianceDocument, requirement_id=on_file.id, document_id=document.id)
    assert [(a.kind, a.severity, a.title) for a in alerts()] == [
        ("compliance_deadline", "critical", "Overdue was due 1 day ago"),
        ("missing_document", "warning", "Missing has no document on file"),
        ("compliance_deadline", "info", "On file is due in 14 days"),
    ]


def test_unusual_expense_needs_history_and_twice_the_median(add, alerts):
    def expense(category, amount, age):
        add(Expense, description="Repair", category=category, amount=Decimal(amount),
            incurred_on=ago(age))

    for age in (120, 90, 60, 40):
        expense("Upkeep", "100", age)
        expense("Fuel", "100", age)
    expense("Upkeep", "200", 2)
    expense("Fuel", "199.99", 2)
    expense("Legal", "9000", 2)
    found = alerts()
    assert len(found) == 1
    assert found[0].evidence[0].value == Decimal("200.00")
    assert found[0].evidence[1].value == Decimal("100.00")


def test_other_organisations_are_never_included(db, alerts, add):
    other = Organisation(name="Other", currency="USD", timezone="UTC")
    db.add(other)
    db.flush()
    add(InventoryItem, organisation_id=other.id, sku="A", name="Cups", unit_cost=1, unit_price=2,
        reorder_point=10, reorder_quantity=50)
    assert alerts() == []
