"""What if? Arithmetic on an average month of records. Changes nothing and uses no AI.

Every assumption is returned with the figures, because the results are not predictions.
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.inventory import DEFAULT_LEAD_DAYS, USAGE_DAYS, stock_position
from app.core.errors import AppError
from app.database.models import (
    Complaint, Employee, Expense, InventoryItem, Invoice, Organisation, SalesOrder, SalesOrderLine,
    Supplier,
)
from app.services.dashboard_service import local_today

PERIOD_DAYS, MONTH_DAYS, MIN_DAYS = 90, 30, 14
MAX_SCENARIOS = 3
ZERO = Decimal(0)
PAYROLL = ("payroll", "wage", "salar")

Percent = Annotated[int, Field(ge=-90, le=200)]
Risk = Literal["low", "medium", "high"]


class Scenario(BaseModel):
    """Percentage changes from an average month, and at most one item that can't be supplied."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    demand: Percent = 0
    supplier_prices: Percent = 0
    operating_costs: Percent = 0
    complaints: Percent = 0
    unavailable_item_id: int | None = None


class ItemRisk(BaseModel):
    item: str
    days_now: int | None
    days_then: int | None  # None when nothing would sell
    lead_days: int


class Outcome(BaseModel):
    sales: Decimal
    goods: Decimal
    operating: Decimal
    wages: Decimal | None  # None when the user may not see salaries
    profit: Decimal
    margin: Decimal | None  # percent of sales
    items_at_risk: int
    orders: Decimal
    complaints: Decimal
    complaint_days: Decimal | None  # days of open complaints a month brings


class Advice(BaseModel):
    text: str
    target: str | None = None  # "agent.capability" that prepares it


class ScenarioResult(BaseModel):
    scenario: Scenario
    outcome: Outcome
    risk: Risk
    reasons: list[str]
    advice: list[Advice]
    newly_at_risk: list[ItemRisk]


class ItemOption(BaseModel):
    id: int
    name: str
    share: Decimal  # percent of sales


class Simulation(BaseModel):
    ready: bool  # False when there are too few records to work with
    first_day: date
    last_day: date
    baseline: Outcome | None
    items: list[ItemOption]
    assumptions: list[str]
    results: list[ScenarioResult]


def cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), ROUND_HALF_UP)


def tenth(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.1"), ROUND_HALF_UP)


def factor(change: int) -> Decimal:
    return 1 + Decimal(change) / 100


class Records:
    """An average month, worked out once and reused for every scenario."""

    def __init__(self, db: Session, org: Organisation, today: date, include_wages: bool):
        self.org_id, self.today = org.id, today
        issued = (Invoice.organisation_id == org.id, Invoice.status == "issued")
        sold = (*issued, Invoice.direction == "receivable")
        placed = (SalesOrder.organisation_id == org.id, SalesOrder.status != "cancelled")
        earliest = [day for day in (
            db.scalar(select(func.min(Invoice.issued_on)).where(*sold)),
            db.scalar(select(func.min(SalesOrder.ordered_on)).where(*placed)),
        ) if day]
        history = (today - min(earliest)).days + 1 if earliest else 0
        self.days = min(PERIOD_DAYS, max(history, 1))
        self.first = today - timedelta(days=self.days - 1)
        month = Decimal(MONTH_DAYS) / self.days

        self.items = {
            item: (name, sales * month, goods * month) for item, name, sales, goods in db.execute(
                select(InventoryItem.id, InventoryItem.name,
                       func.sum(SalesOrderLine.quantity * SalesOrderLine.unit_price),
                       func.sum(SalesOrderLine.quantity * InventoryItem.unit_cost))
                .join(SalesOrderLine, SalesOrderLine.item_id == InventoryItem.id)
                .join(SalesOrder, SalesOrder.id == SalesOrderLine.order_id)
                .where(*placed, SalesOrder.ordered_on.between(self.first, today))
                .group_by(InventoryItem.id))
        }
        self.from_orders = bool(self.items)

        def invoiced(direction: str) -> Decimal:
            return db.scalar(select(func.coalesce(func.sum(Invoice.total), 0)).where(
                *issued, Invoice.direction == direction,
                Invoice.issued_on.between(self.first, today))) * month

        self.sales = sum((i[1] for i in self.items.values()), ZERO) or invoiced("receivable")
        self.goods = (sum((i[2] for i in self.items.values()), ZERO) if self.from_orders
                      else invoiced("payable"))
        spend = (Expense.organisation_id == org.id, Expense.incurred_on.between(self.first, today))
        self.operating = db.scalar(
            select(func.coalesce(func.sum(Expense.amount), 0)).where(*spend)) * month
        self.wages_in_expenses = any(
            word in category.lower() for category in db.scalars(
                select(Expense.category).where(*spend).distinct()) for word in PAYROLL)
        self.wages = None
        if include_wages and not self.wages_in_expenses:
            self.wages = db.scalar(select(func.coalesce(func.sum(Employee.monthly_salary), 0)).where(
                Employee.organisation_id == org.id, Employee.started_on <= today,
                Employee.ended_on.is_(None) | (Employee.ended_on >= today)))
        self.orders = db.scalar(select(func.count(SalesOrder.id)).where(
            *placed, SalesOrder.ordered_on.between(self.first, today))) * month
        mine = Complaint.organisation_id == org.id
        self.complaints = db.scalar(select(func.count(Complaint.id)).where(
            mine, Complaint.opened_on.between(self.first, today))) * month
        taken = db.scalar(select(func.avg(Complaint.resolved_on - Complaint.opened_on)).where(
            mine, Complaint.resolved_on.is_not(None)))
        self.days_to_resolve = None if taken is None else Decimal(taken)
        lead = dict(db.execute(select(Supplier.id, Supplier.lead_time_days).where(
            Supplier.organisation_id == org.id)).all())
        self.stock = [{**row, "lead": lead.get(row["supplier_id"]) or DEFAULT_LEAD_DAYS}
                      for row in stock_position(db, org.id, today)]
        self.ready = history >= MIN_DAYS and self.sales > 0

    def cover(self, row: dict, change: Scenario) -> int | None:
        """Days until the item runs out. None when nothing is selling."""
        daily = row["daily"] * factor(change.demand)
        if daily <= 0:
            return None
        if row["item_id"] == change.unavailable_item_id:
            return 0
        return int(max(row["on_hand"], 0) / daily)

    def at_risk(self, change: Scenario) -> dict[int, ItemRisk]:
        """Items that would run out before a new order could arrive."""
        found = {}
        for row in self.stock:
            then = self.cover(row, change)
            if then is not None and then < row["lead"]:
                found[row["item_id"]] = ItemRisk(
                    item=row["item"], days_now=row["cover"], days_then=then, lead_days=row["lead"])
        return found

    def outcome(self, change: Scenario) -> Outcome:
        _, lost_sales, lost_goods = self.items.get(change.unavailable_item_id, ("", ZERO, ZERO))
        demand = factor(change.demand)
        sales = cents((self.sales - lost_sales) * demand)
        goods = cents((self.goods - lost_goods) * demand * factor(change.supplier_prices))
        operating = cents(self.operating * factor(change.operating_costs))
        wages = None if self.wages is None else cents(self.wages)
        profit = sales - goods - operating - (wages or 0)
        complaints = self.complaints * factor(change.complaints)
        return Outcome(
            sales=sales, goods=goods, operating=operating, wages=wages, profit=profit,
            margin=tenth(profit * 100 / sales) if sales else None,
            items_at_risk=len(self.at_risk(change)), orders=tenth(self.orders * demand),
            complaints=tenth(complaints),
            complaint_days=None if self.days_to_resolve is None
            else tenth(complaints * self.days_to_resolve),
        )

    def assumptions(self) -> list[str]:
        return [
            f"The starting point is an average month, from records of the last {self.days} days.",
            "Cost of goods is what was sold at each item's recorded cost today." if self.from_orders
            else "Cost of goods is what suppliers billed, because there are no order lines to use.",
            "Wages are recorded monthly salaries and stay the same. Taxes and benefits aren't included."
            if self.wages is not None
            else "Wages are taken from your recorded expenses." if self.wages_in_expenses
            else "Wages are left out, because your role doesn't include salaries.",
            "Your selling prices stay the same, and customers don't switch to another item.",
            f"Days of stock use the last {USAGE_DAYS} days of sales and leave out orders on the way.",
            "Extra complaints add work. No lost sales are assumed, because your records can't show that.",
        ]


NOTHING = Scenario(name="Now")


def _percent(part: Decimal, whole: Decimal) -> Decimal:
    return tenth(part * 100 / whole)


def _judge(records: Records, base: Outcome, result: Outcome, change: Scenario,
           new: list[ItemRisk]) -> tuple[Risk, list[str]]:
    """Fixed limits, so the same change always gets the same level."""
    levels, reasons = [0], []
    lost = base.profit - result.profit
    if result.profit < 0 <= base.profit:
        levels.append(2)
        reasons.append("The month would end in a loss.")
    elif result.profit < 0 and lost > 0:
        levels.append(2)
        reasons.append("The month already ends in a loss, and it would get bigger.")
    if base.profit > 0 and lost > 0 and result.profit >= 0:
        fall = _percent(lost, base.profit)
        levels.append(2 if fall >= 30 else 1 if fall >= 10 else 0)
        reasons.append(f"Profit would be {fall}% lower.")
    if new:
        levels.append(2 if len(new) >= 3 else 1)
        reasons.append(f"{len(new)} more {'item' if len(new) == 1 else 'items'} would run out before "
                       "a new order could arrive.")
    if change.complaints >= 25 and records.complaints:
        levels.append(1)
        reasons.append(f"Complaints would take {change.complaints}% more work.")
    names: tuple[Risk, Risk, Risk] = ("low", "medium", "high")
    return names[max(levels)], reasons or ["Nothing gets noticeably worse."]


def _advise(records: Records, base: Outcome, result: Outcome, change: Scenario,
            new: list[ItemRisk]) -> list[Advice]:
    advice = []
    if change.unavailable_item_id in records.items:
        name = records.items[change.unavailable_item_id][0]
        advice.append(Advice(text=f"Find a second supplier or a substitute for {name}.",
                             target="inventory.supplier_performance"))
    if new:
        advice.append(Advice(text=f"Order {new[0].item} first: it would last {new[0].days_then} days "
                                  f"and takes {new[0].lead_days} to arrive.",
                             target="inventory.reorder_plan"))
    if change.supplier_prices > 0 and result.sales > 0:
        extra = result.goods - result.goods / factor(change.supplier_prices)
        advice.append(Advice(
            text=f"To cover the higher supplier prices alone, selling prices would need to rise by "
                 f"about {_percent(extra, result.sales)}%. Compare suppliers first.",
            target="inventory.supplier_performance"))
    if change.demand < 0:
        advice.append(Advice(text="Contact customers who are buying less than they used to.",
                             target="sales_marketing.customer_activity"))
        advice.append(Advice(text="Collect what is already owed, to protect cash.",
                             target="finance.draft_reminders"))
    if change.operating_costs > 0:
        advice.append(Advice(text="Review costs that repeat every month.",
                             target="business_intelligence.recurring_costs"))
    if change.complaints > 0:
        advice.append(Advice(text="Answer the open complaints before new ones arrive.",
                             target="customer_service.draft_replies"))
    if result.profit < 0:
        fixed = result.operating + (result.wages or 0)
        kept = result.sales - result.goods
        if kept > 0:
            advice.append(Advice(text=f"To break even, sales would need to be about "
                                      f"{_percent(fixed - kept, kept)}% higher than in this scenario."))
    return advice or [Advice(text="No action is needed. Keep watching the health score.")]


def simulate(db: Session, organisation: Organisation, scenarios: list[Scenario],
             include_wages: bool, today: date | None = None) -> Simulation:
    records = Records(db, organisation, today or local_today(organisation), include_wages)
    items = sorted((ItemOption(id=key, name=name, share=_percent(sales, records.sales))
                    for key, (name, sales, _) in records.items.items() if records.sales),
                   key=lambda item: (-item.share, item.name))
    known = {item.id for item in items}
    if any(s.unavailable_item_id not in known | {None} for s in scenarios):
        raise AppError(404, "not_found", "That item has no recent sales, or doesn't exist.")
    if not records.ready:
        return Simulation(ready=False, first_day=records.first, last_day=records.today, baseline=None,
                          items=[], assumptions=[], results=[])
    base, risky, results = records.outcome(NOTHING), records.at_risk(NOTHING), []
    for scenario in scenarios:
        outcome = records.outcome(scenario)
        new = sorted((risk for key, risk in records.at_risk(scenario).items() if key not in risky),
                     key=lambda risk: (risk.days_then or 0, risk.item))
        risk, reasons = _judge(records, base, outcome, scenario, new)
        results.append(ScenarioResult(
            scenario=scenario, outcome=outcome, risk=risk, reasons=reasons, newly_at_risk=new[:8],
            advice=_advise(records, base, outcome, scenario, new)))
    return Simulation(ready=True, first_day=records.first, last_day=records.today, baseline=base,
                      items=items, assumptions=records.assumptions(), results=results)
