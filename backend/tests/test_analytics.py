"""Analytics: figures agree with the overview and the agents, and comparisons are fair."""

from datetime import date
from decimal import Decimal

import pytest

from app.database.models import (
    Complaint, Customer, Expense, InventoryItem, Invoice, Payment, PurchaseOrder, SalesOrder,
    SalesOrderLine, StockMovement, Supplier,
)
from app.seed import create_demo
from app.services.analytics_service import build_analytics
from app.services.dashboard_service import build_dashboard, matching_day
from tests.conftest import TODAY  # 16 March 2026


@pytest.fixture
def bill(add):
    customer = add(Customer, name="Acorn")

    def _bill(day, total, number=None, status="issued", **fields):
        return add(Invoice, **{
            "number": number or f"{day}-{total}", "direction": "receivable",
            "customer_id": customer.id, "status": status, "issued_on": day, "due_on": day,
            "total": Decimal(total), **fields})

    return _bill


def metric(found, key):
    return next(m for m in found.metrics if m.key == key)


@pytest.mark.parametrize(("day", "back", "expected"), [
    (date(2026, 3, 16), 3, date(2025, 12, 16)), (date(2026, 3, 30), 1, date(2026, 2, 28)),
    (date(2026, 2, 28), 12, date(2025, 2, 28)), (date(2026, 2, 28), 2, date(2025, 12, 31)),
])
def test_matching_day(day, back, expected):
    assert matching_day(day, back) == expected


def test_sales_compare_the_same_days_of_the_period_before(db, org, bill):
    bill(date(2025, 10, 5), "100")
    bill(date(2025, 12, 16), "50")
    bill(date(2025, 12, 17), "999")  # after the matching day, so in neither period
    bill(date(2026, 1, 1), "200")
    bill(TODAY, "100")
    bill(TODAY, "777", status="draft")
    found = build_analytics(db, org, 3, True, TODAY)
    assert (found.previous_first_day, found.previous_last_day) == (date(2025, 10, 1), date(2025, 12, 16))
    assert [(m.sales, m.previous) for m in found.money.sales] == [(200, 100), (0, 0), (100, 50)]
    assert (metric(found, "sales").value, metric(found, "sales").previous) == (300, 150)
    assert (metric(found, "average_invoice").value, metric(found, "average_invoice").previous) == (150, 75)


def test_no_comparison_when_records_do_not_go_back_far_enough(db, org, bill):
    bill(date(2025, 11, 1), "100")  # one month short
    bill(TODAY, "100")
    found = build_analytics(db, org, 3, True, TODAY)
    assert metric(found, "sales").previous is None
    assert {m.previous for m in found.money.sales} == {None}


def test_cash_counts_payments_when_they_happen(db, org, add, bill):
    supplier = add(Supplier, name="S")
    sale = bill(date(2025, 9, 1), "500")
    purchase = bill(date(2026, 1, 1), "80", direction="payable", customer_id=None,
                    supplier_id=supplier.id)
    add(Payment, invoice_id=sale.id, amount=Decimal("300"), paid_on=date(2026, 2, 2))
    add(Payment, invoice_id=purchase.id, amount=Decimal("80"), paid_on=date(2026, 2, 3))
    add(Expense, description="Fuel", category="Fuel", amount=Decimal("20"), incurred_on=date(2026, 2, 4))
    cash = build_analytics(db, org, 3, True, TODAY).money.cash
    assert [(m.money_in, m.money_out) for m in cash] == [(0, 0), (300, 100), (0, 0)]


def test_products_and_stock_value(db, org, add):
    customer = add(Customer, name="Acorn")
    item = add(InventoryItem, sku="A", name="Cup", unit_cost=2, unit_price=5, reorder_point=10,
               reorder_quantity=5)
    for number, status in (("1", "delivered"), ("2", "cancelled")):
        order = add(SalesOrder, number=number, customer_id=customer.id, status=status, ordered_on=TODAY)
        add(SalesOrderLine, order_id=order.id, item_id=item.id, quantity=4, unit_price=5)
    for day, quantity, reason in ((date(2026, 1, 10), 30, "opening"), (date(2026, 2, 28), -10, "sale"),
                                  (TODAY, -25, "sale")):
        add(StockMovement, item_id=item.id, quantity=quantity, reason=reason, moved_on=day)
    found = build_analytics(db, org, 3, True, TODAY)
    [product] = found.money.products
    assert (product.quantity, product.sales, product.margin) == (4, 20, 12)
    # Nothing is claimed for before the first record, and stock is never worth less than nothing.
    assert [(p.on, p.value) for p in found.money.stock_value] == [
        (date(2026, 1, 31), 60), (date(2026, 2, 28), 40), (TODAY, 0)]
    assert found.stock_cover[0].low and found.stock_cover[0].days == 0


def test_suppliers_and_complaints(db, org, add):
    supplier, customer = add(Supplier, name="S"), add(Customer, name="C")
    for number, status, expected, received in (
        ("1", "received", date(2026, 2, 1), date(2026, 2, 1)), ("2", "received", date(2026, 2, 1), date(2026, 2, 3)),
        ("3", "ordered", date(2026, 3, 1), None), ("4", "ordered", TODAY, None),
        ("5", "received", date(2025, 11, 1), date(2025, 11, 9)),
    ):
        add(PurchaseOrder, number=number, supplier_id=supplier.id, status=status, expected_on=expected,
            received_on=received)
    for reference, opened, resolved in (("1", date(2025, 12, 30), date(2026, 1, 2)), ("2", TODAY, None)):
        add(Complaint, reference=reference, customer_id=customer.id, category="Delivery", subject="s",
            body="b", priority="normal", status="resolved" if resolved else "open", opened_on=opened,
            resolved_on=resolved)
    found = build_analytics(db, org, 3, False, TODAY)
    assert [(s.orders, s.on_time, s.percent) for s in found.suppliers] == [(3, 1, 33)]
    assert [(m.opened, m.resolved) for m in found.complaints] == [(0, 1), (0, 0), (1, 0)]
    assert found.days_to_resolve == 3 and found.money is None


@pytest.mark.parametrize("today", [date(2026, 3, 1), date(2026, 3, 31), date(2027, 1, 4)])
def test_the_figures_agree_with_the_overview_and_each_other(db, today):
    demo = create_demo(db, "a-demo-password", today)
    found = build_analytics(db, demo, 6, True, today)
    trend = build_dashboard(db, demo, True, today).finance.trend
    assert [m.sales for m in found.money.sales] == [m.sales for m in trend]
    assert metric(found, "expenses").value == sum(m.expenses for m in trend) == sum(
        c.current for c in found.money.expenses)
    assert metric(found, "sales").value == sum(c.sales for c in found.money.customers) == sum(
        p.sales for p in found.money.products)
    assert metric(found, "sales").previous is None


def test_stock_value_agrees_with_the_agent_and_staff_see_no_money(client, db):
    create_demo(db, "a-demo-password")
    db.commit()

    def sign_in(role):
        assert client.post("/api/auth/login", json={
            "email": f"{role}@northfield.example", "password": "a-demo-password"}).status_code == 200

    sign_in("owner")
    task = client.post("/api/agents/inventory/tasks", json={"capability": "stock_value"}).json()
    found = client.get("/api/analytics?months=3").json()
    assert Decimal(found["money"]["stock_value"][-1]["value"]) == Decimal(
        task["result"]["figures"][0]["value"])
    assert metric(build_analytics(db, _org(db), 3, True), "sales").previous
    sign_in("staff")
    staff = client.get("/api/analytics").json()
    assert staff["money"] is None and {m["format"] for m in staff["metrics"]} == {"number"}
    assert client.get("/api/analytics?months=5").status_code == 422
    client.cookies.clear()
    assert client.get("/api/analytics").status_code == 401


def test_a_new_business_has_nothing_to_show(db, org):
    found = build_analytics(db, org, 12, True, TODAY)
    assert not found.has_records and found.money.stock_value == [] and found.days_to_resolve is None


def _org(db):
    from sqlalchemy import select

    from app.database.models import Organisation
    return db.scalar(select(Organisation))
