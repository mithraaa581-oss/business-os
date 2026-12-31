"""Builds the overview from stored records. No AI and no estimates."""

from calendar import monthrange
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.database.models import (
    Complaint,
    ComplianceRequirement,
    Expense,
    InventoryItem,
    Invoice,
    Organisation,
    Payment,
    PurchaseOrder,
    SalesOrder,
    StockMovement,
)
from app.services.alert_service import (
    COMPLAINT_TARGET_DAYS,
    SALES_DAYS,
    Alert,
    add_reviews,
    find_alerts,
    paid_by_invoice,
    sales_change,
)

TREND_MONTHS = 6


class HealthPart(BaseModel):
    key: str
    label: str
    score: int | None  # None when there are no records to measure
    basis: str
    finding: str | None = None  # what the records say, behind the score
    advice: str | None = None  # None when there is nothing to improve
    action: str | None = None  # the "agent.capability" that helps


class Health(BaseModel):
    score: int | None
    parts: list[HealthPart]


class HealthPoint(BaseModel):
    on: date
    score: int
    parts: dict[str, int]


class Fact(BaseModel):
    label: str
    value: Decimal | int
    format: Literal["money", "number"]
    detail: str


class MonthTotals(BaseModel):
    month: date
    sales: Decimal
    expenses: Decimal
    partial: bool


class CategoryChange(BaseModel):
    category: str
    current: Decimal
    previous: Decimal


class ExpenseComparison(BaseModel):
    current_from: date
    current_to: date
    previous_from: date
    previous_to: date
    categories: list[CategoryChange]


class Finance(BaseModel):
    trend: list[MonthTotals]
    expenses: ExpenseComparison


class Dashboard(BaseModel):
    today: date
    generated_at: datetime
    has_records: bool
    health: Health
    briefing: list[Fact]
    alerts: list[Alert]
    finance: Finance | None  # None when the user may not see monetary records


def local_today(organisation: Organisation) -> date:
    return local_date(organisation, datetime.now(UTC))


def local_date(organisation: Organisation, moment: datetime) -> date:
    return moment.astimezone(ZoneInfo(organisation.timezone)).date()


def month_start(day: date, months_back: int = 0) -> date:
    index = day.year * 12 + day.month - 1 - months_back
    return date(index // 12, index % 12 + 1, 1)


def matching_day(day: date, months_back: int) -> date:
    """The same point in an earlier month. The end of a month matches the end of the other."""
    start = month_start(day, months_back)
    last = monthrange(start.year, start.month)[1]
    finished = day.day == monthrange(day.year, day.month)[1]
    return start.replace(day=last if finished else min(day.day, last))


def percent(good: Decimal | int, total: Decimal | int) -> int | None:
    if not total:
        return None
    ratio = Decimal(good) * 100 / Decimal(total)
    return int(ratio.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def count_if(condition):
    return func.coalesce(func.sum(case((condition, 1), else_=0)), 0)


def _counted(bad: int, total: int, one: str, many: str, problem: str) -> str:
    """For example: 3 of 12 stock items are at or below their reorder point."""
    return f"{bad} of {total} {one if total == 1 else many} {'is' if bad == 1 else 'are'} {problem}"


def build_health(db: Session, org_id: int, day: date, include_finance: bool) -> Health:
    """The score as it stood on a day, worked out from the dates on the records.

    Each area is the share of its records that are in order. Nothing is estimated, and no AI is used.
    """
    parts = []

    def part(key, label, good, total, basis, problem, advice, action, noun=("record", "records")):
        score = percent(good, total)
        parts.append(HealthPart(
            key=key, label=label, score=score, basis=basis,
            finding=None if score is None else _counted(total - good, total, *noun, problem),
            advice=advice if score is not None and score < 100 else None,
            action=action if score is not None and score < 100 else None,
        ))

    if include_finance:
        paid = (
            select(Payment.invoice_id, func.sum(Payment.amount).label("paid"))
            .where(Payment.organisation_id == org_id, Payment.paid_on <= day)
            .group_by(Payment.invoice_id).subquery()
        )
        balance = Invoice.total - func.coalesce(paid.c.paid, 0)
        owed, late, invoices, late_invoices = db.execute(
            select(
                func.coalesce(func.sum(balance), 0),
                func.coalesce(func.sum(case((Invoice.due_on < day, balance), else_=0)), 0),
                func.count(), count_if(Invoice.due_on < day),
            )
            .outerjoin(paid, paid.c.invoice_id == Invoice.id)
            .where(
                Invoice.organisation_id == org_id, Invoice.direction == "receivable",
                Invoice.status == "issued", Invoice.issued_on <= day, balance > 0,
            )
        ).one()
        score = percent(owed - late, owed)
        parts.append(HealthPart(
            key="collections", label="Finance", score=score,
            basis="Share of money owed by customers that is not yet overdue",
            finding=None if score is None else _counted(
                late_invoices, invoices, "unpaid customer invoice", "unpaid customer invoices", "overdue"),
            advice="Send reminders for the overdue invoices, oldest first." if late else None,
            action="finance.draft_reminders" if late else None,
        ))
        change = sales_change(db, org_id, day)
        score = min(100, percent(change[0], change[1])) if change else None
        parts.append(HealthPart(
            key="sales", label="Sales", score=score,
            basis=f"Sales in the last {SALES_DAYS} days as a share of the {SALES_DAYS} days before, "
                  "up to 100",
            finding=None if score is None
            else f"Sales are {100 - score}% lower than in the four weeks before" if score < 100
            else "Sales are level or higher than in the four weeks before",
            advice="Contact the customers who are buying less." if score is not None and score < 100
            else None,
            action="sales_marketing.customer_activity" if score is not None and score < 100 else None,
        ))

    stock = (
        select(StockMovement.item_id, func.sum(StockMovement.quantity).label("on_hand"))
        .where(StockMovement.organisation_id == org_id, StockMovement.moved_on <= day)
        .group_by(StockMovement.item_id).subquery()
    )
    items, healthy = db.execute(
        select(
            func.count(),
            count_if(func.coalesce(stock.c.on_hand, 0) > InventoryItem.reorder_point),
        )
        .select_from(InventoryItem)
        .outerjoin(stock, stock.c.item_id == InventoryItem.id)
        .where(InventoryItem.organisation_id == org_id, InventoryItem.is_active)
    ).one()
    part("stock", "Inventory", healthy, items, "Share of active items above their reorder point",
         "at or below the reorder point", "Prepare orders for the items that are running out.",
         "inventory.reorder_plan", ("stock item", "stock items"))

    target = day - timedelta(days=COMPLAINT_TARGET_DAYS)
    unresolved, within = db.execute(
        select(func.count(), count_if(Complaint.opened_on >= target)).where(
            Complaint.organisation_id == org_id, Complaint.opened_on <= day,
            Complaint.resolved_on.is_(None) | (Complaint.resolved_on > day),
        )
    ).one()
    part("complaints", "Customers", within, unresolved,
         f"Share of unresolved complaints within the {COMPLAINT_TARGET_DAYS}-day target",
         f"past the {COMPLAINT_TARGET_DAYS}-day target", "Reply to the longest-waiting customers.",
         "customer_service.draft_replies", ("unresolved complaint", "unresolved complaints"))

    # Deliveries in both directions: from suppliers and to customers.
    buying, buying_on_time = db.execute(
        select(func.count(), count_if(func.coalesce(PurchaseOrder.expected_on, day) >= day)).where(
            PurchaseOrder.organisation_id == org_id,
            PurchaseOrder.status.in_(["ordered", "received"]),
            func.coalesce(PurchaseOrder.ordered_on, day) <= day,
            PurchaseOrder.received_on.is_(None) | (PurchaseOrder.received_on > day),
            (PurchaseOrder.status == "ordered") | PurchaseOrder.received_on.is_not(None),
        )
    ).one()
    selling, selling_on_time = db.execute(
        select(func.count(), count_if(func.coalesce(SalesOrder.promised_on, day) >= day)).where(
            SalesOrder.organisation_id == org_id, SalesOrder.ordered_on <= day,
            (SalesOrder.status.in_(["placed", "shipped"])) | (SalesOrder.delivered_on > day),
        )
    ).one()
    part("deliveries", "Operations", buying_on_time + selling_on_time, buying + selling,
         "Share of open orders, from suppliers and to customers, that are not late",
         "late", "Ask late suppliers for a confirmed date.", "inventory.chase_deliveries",
         ("open order", "open orders"))

    requirements, in_order = db.execute(
        select(
            func.count(),
            count_if((ComplianceRequirement.completed_on <= day) | (ComplianceRequirement.due_on >= day)),
        ).where(ComplianceRequirement.organisation_id == org_id)
    ).one()
    part("compliance", "Compliance", in_order, requirements,
         "Share of configured requirements that are complete or not yet due", "overdue",
         "Complete the overdue requirements and attach their documents.", "compliance.calendar",
         ("requirement", "requirements"))

    scores = [part.score for part in parts if part.score is not None]
    overall = percent(sum(scores), len(scores) * 100) if scores else None
    return Health(score=overall, parts=parts)


def build_health_history(
    db: Session, organisation: Organisation, include_finance: bool, weeks: int = 12,
    today: date | None = None,
) -> list[HealthPoint]:
    """The same calculation for each of the past weeks, from when the records begin."""
    today, org_id = today or local_today(organisation), organisation.id
    starts = [day for day in (
        db.scalar(select(func.min(Invoice.issued_on)).where(Invoice.organisation_id == org_id)),
        db.scalar(select(func.min(SalesOrder.ordered_on)).where(SalesOrder.organisation_id == org_id)),
        db.scalar(select(func.min(StockMovement.moved_on)).where(StockMovement.organisation_id == org_id)),
    ) if day]
    points = []
    for back in range(weeks, -1, -1):
        day = today - timedelta(weeks=back)
        if not starts or day < min(starts):
            continue
        health = build_health(db, org_id, day, include_finance)
        if health.score is not None:
            points.append(HealthPoint(on=day, score=health.score, parts={
                part.key: part.score for part in health.parts if part.score is not None}))
    return points


def build_briefing(db: Session, org_id: int, today: date, include_finance: bool) -> list[Fact]:
    yesterday, next_week = today - timedelta(days=1), today + timedelta(days=7)
    facts = []

    if include_finance:
        count, amount = db.execute(
            select(func.count(), func.coalesce(func.sum(Payment.amount), 0))
            .join(Invoice, Invoice.id == Payment.invoice_id)
            .where(
                Payment.organisation_id == org_id,
                Payment.paid_on.between(yesterday, today),
                Invoice.direction == "receivable",
            )
        ).one()
        facts.append(Fact(
            label="Received since yesterday", value=amount, format="money",
            detail=f"{count} customer payment{'' if count == 1 else 's'}",
        ))
        paid = paid_by_invoice(org_id)
        balance = Invoice.total - func.coalesce(paid.c.paid, 0)
        count, amount = db.execute(
            select(func.count(), func.coalesce(func.sum(balance), 0))
            .select_from(Invoice)
            .outerjoin(paid, paid.c.invoice_id == Invoice.id)
            .where(
                Invoice.organisation_id == org_id,
                Invoice.direction == "payable",
                Invoice.status == "issued",
                Invoice.due_on.between(today, next_week),
                balance > 0,
            )
        ).one()
        facts.append(Fact(
            label="To pay within 7 days", value=amount, format="money",
            detail=f"{count} supplier invoice{'' if count == 1 else 's'}",
        ))

    to_ship, promised_soon = db.execute(
        select(func.count(), count_if(SalesOrder.promised_on <= next_week))
        .where(SalesOrder.organisation_id == org_id, SalesOrder.status == "placed")
    ).one()
    facts.append(Fact(
        label="Orders to ship", value=to_ship, format="number",
        detail=f"{promised_soon} promised within 7 days",
    ))

    unresolved, new = db.execute(
        select(func.count(), count_if(Complaint.opened_on >= yesterday))
        .where(Complaint.organisation_id == org_id, Complaint.status != "resolved")
    ).one()
    facts.append(Fact(
        label="Unresolved complaints", value=unresolved, format="number",
        detail=f"{new} opened since yesterday",
    ))
    return facts


def build_finance(db: Session, org_id: int, today: date) -> Finance:
    first = month_start(today, TREND_MONTHS - 1)

    def monthly(day_column, amount_column, *conditions) -> dict[date, Decimal]:
        month = func.date_trunc("month", day_column)
        rows = db.execute(
            select(month, func.sum(amount_column))
            .where(day_column.between(first, today), *conditions)
            .group_by(month)
        )
        return {when.date(): total for when, total in rows}

    sales = monthly(
        Invoice.issued_on, Invoice.total,
        Invoice.organisation_id == org_id,
        Invoice.direction == "receivable",
        Invoice.status == "issued",
    )
    expenses = monthly(Expense.incurred_on, Expense.amount, Expense.organisation_id == org_id)
    zero = Decimal("0.00")
    trend = [
        MonthTotals(
            month=month,
            sales=sales.get(month, zero),
            expenses=expenses.get(month, zero),
            partial=back == 0,
        )
        for back in range(TREND_MONTHS - 1, -1, -1)
        for month in [month_start(today, back)]
    ]

    # Compare like with like: the same days of the previous month.
    current_from, previous_from = month_start(today), month_start(today, 1)
    previous_to = matching_day(today, 1)

    def total_between(start: date, end: date):
        return func.coalesce(
            func.sum(case((Expense.incurred_on.between(start, end), Expense.amount), else_=0)), 0
        )

    current = total_between(current_from, today)
    previous = total_between(previous_from, previous_to)
    rows = db.execute(
        select(Expense.category, current, previous)
        .where(
            Expense.organisation_id == org_id, Expense.incurred_on.between(previous_from, today)
        )
        .group_by(Expense.category)
        .order_by(current.desc(), Expense.category)
    )
    return Finance(
        trend=trend,
        expenses=ExpenseComparison(
            current_from=current_from,
            current_to=today,
            previous_from=previous_from,
            previous_to=previous_to,
            categories=[
                CategoryChange(category=name, current=now, previous=before)
                for name, now, before in rows
                if now or before
            ],
        ),
    )


def has_records(db: Session, org_id: int) -> bool:
    models = [Invoice, Expense, InventoryItem, PurchaseOrder, SalesOrder, Complaint,
              ComplianceRequirement]
    return any(
        db.scalar(select(select(m.id).where(m.organisation_id == org_id).exists())) for m in models
    )


def build_dashboard(
    db: Session, organisation: Organisation, include_finance: bool, today: date | None = None,
    include_hr: bool = False,
) -> Dashboard:
    today = today or local_today(organisation)
    org_id = organisation.id
    return Dashboard(
        today=today,
        generated_at=datetime.now(ZoneInfo("UTC")),
        has_records=has_records(db, org_id),
        health=build_health(db, org_id, today, include_finance),
        briefing=build_briefing(db, org_id, today, include_finance),
        alerts=add_reviews(db, org_id, find_alerts(
            db, org_id, today, include_finance, include_hr)),
        finance=build_finance(db, org_id, today) if include_finance else None,
    )
