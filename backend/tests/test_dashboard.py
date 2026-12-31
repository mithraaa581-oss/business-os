from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.database.models import (
    Customer,
    Expense,
    InventoryItem,
    Invoice,
    Organisation,
    StockMovement,
)
from app.seed import DEMO_USERS, ITEMS, create_demo
from app.services.dashboard_service import build_dashboard, month_start, percent
from tests.conftest import TODAY


def test_month_start_crosses_years():
    assert month_start(date(2026, 1, 31), 2) == date(2025, 11, 1)


@pytest.mark.parametrize(
    ("good", "total", "expected"), [(1, 3, 33), (1, 200, 1), (0, 5, 0), (0, 0, None)]
)
def test_percent(good, total, expected):
    assert percent(good, total) == expected


def test_trend_totals(db, org, add):
    customer = add(Customer, name="Acorn")
    for number, issued, total, status in [
        ("1", date(2026, 3, 1), "10.10", "issued"), ("2", TODAY, "20.20", "issued"),
        ("3", date(2026, 2, 28), "5.00", "issued"), ("4", TODAY, "999", "draft"),
        ("5", date(2025, 9, 30), "999", "issued"),
    ]:
        add(Invoice, number=number, direction="receivable", customer_id=customer.id,
            status=status, issued_on=issued, due_on=issued, total=Decimal(total))
    trend = build_dashboard(db, org, True, TODAY).finance.trend
    assert [m.month for m in trend] == [month_start(TODAY, i) for i in range(5, -1, -1)]
    assert [m.sales for m in trend[-2:]] == [Decimal("5.00"), Decimal("30.30")]
    assert sum(m.sales for m in trend[:-2]) == 0
    assert trend[-1].partial


@pytest.mark.parametrize(
    ("today", "previous_to"),
    [
        (date(2026, 3, 16), date(2026, 2, 16)),
        (date(2026, 3, 30), date(2026, 2, 28)),
        # A finished short month is compared with the whole of the longer one before it.
        (date(2026, 2, 28), date(2026, 1, 31)),
    ],
)
def test_expenses_compare_the_same_days(db, org, add, today, previous_to):
    add(Expense, description="A", category="Fuel", amount=Decimal("40"), incurred_on=today)
    add(Expense, description="B", category="Fuel", amount=Decimal("25"), incurred_on=previous_to)
    comparison = build_dashboard(db, org, True, today).finance.expenses
    assert comparison.previous_to == previous_to
    assert [(c.current, c.previous) for c in comparison.categories] == [
        (Decimal("40.00"), Decimal("25.00"))
    ]


def test_health_averages_only_measured_parts(db, org, add):
    for sku, quantity in [("A", 50), ("B", 5)]:
        item = add(InventoryItem, sku=sku, name=sku, unit_cost=1, unit_price=2, reorder_point=10,
                   reorder_quantity=5)
        add(StockMovement, item_id=item.id, quantity=quantity, reason="opening", moved_on=TODAY)
    health = build_dashboard(db, org, True, TODAY).health
    assert {p.key: p.score for p in health.parts if p.score is not None} == {"stock": 50}
    assert health.score == 50


@pytest.mark.parametrize("today", [date(2026, 3, 1), date(2026, 3, 31), date(2027, 1, 4)])
def test_demo_data_works_on_any_date(db, today):
    demo = create_demo(db, "a-demo-password", today)
    stock = dict(
        db.execute(
            select(InventoryItem.sku, func.sum(StockMovement.quantity))
            .join(StockMovement, StockMovement.item_id == InventoryItem.id)
            .where(InventoryItem.organisation_id == demo.id)
            .group_by(InventoryItem.sku)
        ).all()
    )
    assert stock == {item[0]: item[7] for item in ITEMS}
    openings = db.scalars(select(StockMovement.quantity).where(
        StockMovement.organisation_id == demo.id, StockMovement.reason == "opening"))
    assert min(openings) > 0
    alerts = build_dashboard(db, demo, True, today).alerts
    assert {a.kind for a in alerts} == {
        "overdue_invoice", "low_stock", "supplier_delay", "unresolved_complaint",
        "compliance_deadline", "missing_document", "unusual_expense",
        "duplicate_bill", "rising_complaints",
    }
    assert {a.origin for a in alerts} == {"sample"}


def test_demo_users_can_sign_in(client, db):
    create_demo(db, "a-demo-password")
    db.commit()
    assert db.scalar(select(Organisation.is_demo))
    for email, name, _ in DEMO_USERS:
        response = client.post(
            "/api/auth/login", json={"email": email, "password": "a-demo-password"}
        )
        assert response.json()["full_name"] == name
        assert client.get("/api/dashboard").status_code == 200
