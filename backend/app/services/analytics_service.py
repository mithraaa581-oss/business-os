"""Figures over several months, from stored records only. No AI and no forecasts.

A period is a number of calendar months ending today. It is compared with the same number of
months just before it, up to the matching day, and only when the records go back that far.
"""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.inventory import USAGE_DAYS, stock_position
from app.core.agents import AGENTS
from app.database.models import (
    AgentTask, Collaboration, Complaint, Customer, Expense, InventoryItem, Invoice, Organisation, Payment, PurchaseOrder,
    SalesOrder, SalesOrderLine, StockMovement, Supplier, WorkflowRun,
)
from app.services.alert_service import paid_by_invoice
from app.services.dashboard_service import local_today, matching_day, month_start, percent

ZERO = Decimal("0.00")


class Metric(BaseModel):
    key: str
    label: str
    value: Decimal | int
    previous: Decimal | int | None  # None when there is nothing fair to compare with
    format: Literal["money", "number"]
    better: Literal["up", "down"]


class SalesMonth(BaseModel):
    month: date
    sales: Decimal
    previous: Decimal | None


class ProductSales(BaseModel):
    name: str
    quantity: Decimal
    sales: Decimal
    margin: Decimal  # estimate: uses today's recorded cost


class CustomerSales(BaseModel):
    name: str
    invoices: int
    sales: Decimal


class CashMonth(BaseModel):
    month: date
    money_in: Decimal
    money_out: Decimal


class CategorySpend(BaseModel):
    category: str
    current: Decimal
    previous: Decimal | None


class StockValue(BaseModel):
    on: date
    value: Decimal


class ProfitMonth(BaseModel):
    month: date
    margin: Decimal  # estimate: sales less goods at today's recorded cost
    expenses: Decimal
    profit: Decimal  # before wages and tax


class AgeBand(BaseModel):
    label: str
    invoices: int
    owed: Decimal


class AgentActivity(BaseModel):
    agent_key: str
    name: str
    completed: int
    failed: int


class WorkflowActivity(BaseModel):
    runs: int
    completed: int
    partial: int
    failed: int
    collaborations: int


class Money(BaseModel):
    sales: list[SalesMonth]
    products: list[ProductSales]
    customers: list[CustomerSales]
    cash: list[CashMonth]
    expenses: list[CategorySpend]
    stock_value: list[StockValue]
    profit: list[ProfitMonth]
    owed: list[AgeBand]
    turnover: Decimal | None  # times a year the average stock is sold, at this period's rate


class StockCover(BaseModel):
    item: str
    on_hand: Decimal
    days: int | None  # None when nothing sold recently
    low: bool  # at or below the reorder point


class SupplierRecord(BaseModel):
    name: str
    orders: int
    on_time: int
    percent: int


class ComplaintMonth(BaseModel):
    month: date
    opened: int
    resolved: int


class Analytics(BaseModel):
    months: int
    first_day: date
    today: date
    previous_first_day: date
    previous_last_day: date
    has_records: bool
    metrics: list[Metric]
    money: Money | None  # None when the user may not see monetary records
    stock_cover: list[StockCover]
    usage_days: int
    suppliers: list[SupplierRecord]
    complaints: list[ComplaintMonth]
    days_to_resolve: Decimal | None
    agents: list[AgentActivity]
    workflows: WorkflowActivity


class Builder:
    def __init__(self, db: Session, org_id: int, months: int, today: date):
        self.db, self.org_id, self.months, self.today = db, org_id, months, today
        self.starts = [month_start(today, back) for back in range(months - 1, -1, -1)]
        self.first = self.starts[0]
        self.previous_starts = [month_start(start, months) for start in self.starts]
        self.previous_first = self.previous_starts[0]
        self.previous_last = matching_day(today, months)

    def rows(self, query):
        return self.db.execute(query).all()

    def comparable(self, day, *conditions) -> bool:
        """True when records start no later than the first month compared with."""
        earliest = self.db.scalar(select(func.min(day)).where(*conditions))
        return earliest is not None and month_start(earliest) <= self.previous_first

    def monthly(self, day, amount, *conditions, previous: bool = False) -> dict[date, Decimal]:
        start, end = ((self.previous_first, self.previous_last) if previous
                      else (self.first, self.today))
        month = func.date_trunc("month", day)
        found = self.rows(select(month, amount).where(day.between(start, end), *conditions)
                          .group_by(month))
        return {when.date(): value for when, value in found}

    def compared(self, day, amount, *conditions):
        """Monthly values, and those of the period before or None."""
        before = (self.monthly(day, amount, *conditions, previous=True)
                  if self.comparable(day, *conditions) else None)
        return self.monthly(day, amount, *conditions), before

    # --- Money ---

    def money(self) -> tuple[list[Metric], Money]:
        org = self.org_id
        issued = (Invoice.organisation_id == org, Invoice.direction == "receivable",
                  Invoice.status == "issued")
        sales, sales_before = self.compared(Invoice.issued_on, func.sum(Invoice.total), *issued)
        bills, bills_before = self.compared(Invoice.issued_on, func.count(), *issued)
        spend = (Expense.organisation_id == org,)
        costs, costs_before = self.compared(Expense.incurred_on, func.sum(Expense.amount), *spend)

        def average(amounts, counts):
            number = sum(counts.values())
            return (sum(amounts.values(), ZERO) / number).quantize(ZERO) if number else None

        def metric(key, label, now, before, better):
            return Metric(key=key, label=label, value=sum(now.values(), ZERO), format="money",
                          previous=None if before is None else sum(before.values(), ZERO),
                          better=better)

        metrics = [metric("sales", "Invoiced sales", sales, sales_before, "up"),
                   metric("expenses", "Operating expenses", costs, costs_before, "down")]
        if (typical := average(sales, bills)) is not None:
            metrics.append(Metric(
                key="average_invoice", label="Average invoice", value=typical, format="money",
                previous=average(sales_before, bills_before) if sales_before else None, better="up"))
        profit, sold_cost = self.profit(costs)
        value = self.stock_value()
        typical = sum((v.value for v in value), ZERO) / len(value) if value else ZERO
        days = (self.today - self.first).days + 1
        return metrics, Money(
            profit=profit, owed=self.owed(),
            turnover=round(sold_cost * 365 / days / typical, 1) if typical and sold_cost else None,
            sales=[SalesMonth(month=now, sales=sales.get(now, ZERO),
                              previous=None if sales_before is None else sales_before.get(then, ZERO))
                   for now, then in zip(self.starts, self.previous_starts, strict=True)],
            products=self.products(), customers=self.customers(*issued), cash=self.cash(costs),
            expenses=self.expenses(costs_before is not None), stock_value=value,
        )

    def products(self) -> list[ProductSales]:
        line, item = SalesOrderLine, InventoryItem
        sales = func.sum(line.quantity * line.unit_price)
        return [
            ProductSales(name=name, quantity=quantity, sales=amount.quantize(ZERO),
                         margin=(amount - cost).quantize(ZERO))
            for name, quantity, amount, cost in self.rows(
                select(item.name, func.sum(line.quantity), sales,
                       func.sum(line.quantity * item.unit_cost))
                .join(line, line.item_id == item.id).join(SalesOrder, SalesOrder.id == line.order_id)
                .where(item.organisation_id == self.org_id, SalesOrder.status != "cancelled",
                       SalesOrder.ordered_on.between(self.first, self.today))
                .group_by(item.id).order_by(sales.desc(), item.name))
        ]

    def profit(self, costs: dict[date, Decimal]) -> tuple[list[ProfitMonth], Decimal]:
        """By month, and what the goods sold in the period cost."""
        month, line = func.date_trunc("month", SalesOrder.ordered_on), SalesOrderLine
        rows = {when.date(): (sales, goods) for when, sales, goods in self.rows(
            select(month, func.sum(line.quantity * line.unit_price),
                   func.sum(line.quantity * InventoryItem.unit_cost))
            .join(line, line.order_id == SalesOrder.id)
            .join(InventoryItem, InventoryItem.id == line.item_id)
            .where(SalesOrder.organisation_id == self.org_id, SalesOrder.status != "cancelled",
                   SalesOrder.ordered_on.between(self.first, self.today))
            .group_by(month))}
        found = []
        for start in self.starts if rows else []:
            sales, goods = rows.get(start, (ZERO, ZERO))
            margin, spent = (sales - goods).quantize(ZERO), costs.get(start, ZERO)
            found.append(ProfitMonth(month=start, margin=margin, expenses=spent, profit=margin - spent))
        return found, sum((goods for _, goods in rows.values()), ZERO)

    def owed(self) -> list[AgeBand]:
        """What customers owe today, by how late it is."""
        paid = paid_by_invoice(self.org_id)
        balance = Invoice.total - func.coalesce(paid.c.paid, 0)
        rows = self.rows(select(Invoice.due_on, balance).outerjoin(paid, paid.c.invoice_id == Invoice.id)
                         .where(Invoice.organisation_id == self.org_id, Invoice.direction == "receivable",
                                Invoice.status == "issued", balance > 0))
        late = [((self.today - due).days, amount) for due, amount in rows]
        return [AgeBand(label=label, invoices=len(group), owed=sum(group, ZERO))
                for label, low, high in (("Not due yet", -10**6, 0), ("1 to 30 days late", 1, 30),
                                         ("31 to 60 days late", 31, 60), ("Over 60 days late", 61, 10**6))
                for group in [[amount for days, amount in late if low <= days <= high]]]

    def customers(self, *issued) -> list[CustomerSales]:
        amount = func.sum(Invoice.total)
        return [
            CustomerSales(name=name, invoices=count, sales=total)
            for name, count, total in self.rows(
                select(Customer.name, func.count(), amount)
                .join(Invoice, Invoice.customer_id == Customer.id)
                .where(*issued, Invoice.issued_on.between(self.first, self.today))
                .group_by(Customer.id).order_by(amount.desc(), Customer.name))
        ]

    def cash(self, costs: dict[date, Decimal]) -> list[CashMonth]:
        month = func.date_trunc("month", Payment.paid_on)
        paid = {
            (direction, when.date()): amount for direction, when, amount in self.rows(
                select(Invoice.direction, month, func.sum(Payment.amount))
                .join(Invoice, Invoice.id == Payment.invoice_id)
                .where(Payment.organisation_id == self.org_id,
                       Payment.paid_on.between(self.first, self.today))
                .group_by(Invoice.direction, month))
        }
        return [CashMonth(
            month=start, money_in=paid.get(("receivable", start), ZERO),
            money_out=paid.get(("payable", start), ZERO) + costs.get(start, ZERO),
        ) for start in self.starts]

    def expenses(self, comparable: bool) -> list[CategorySpend]:
        def between(start, end):
            return dict(self.rows(
                select(Expense.category, func.sum(Expense.amount))
                .where(Expense.organisation_id == self.org_id,
                       Expense.incurred_on.between(start, end)).group_by(Expense.category)))

        now = between(self.first, self.today)
        before = between(self.previous_first, self.previous_last) if comparable else {}
        return sorted((
            CategorySpend(category=name, current=now.get(name, ZERO),
                          previous=before.get(name, ZERO) if comparable else None)
            for name in now.keys() | before.keys()
        ), key=lambda row: (-row.current, row.category))

    def stock_value(self) -> list[StockValue]:
        """Active stock at each month end and today, at today's recorded cost."""
        moved = self.rows(
            select(StockMovement.item_id, InventoryItem.unit_cost, StockMovement.moved_on,
                   func.sum(StockMovement.quantity))
            .join(InventoryItem, InventoryItem.id == StockMovement.item_id)
            .where(StockMovement.organisation_id == self.org_id, InventoryItem.is_active,
                   StockMovement.moved_on <= self.today)
            .group_by(StockMovement.item_id, InventoryItem.unit_cost, StockMovement.moved_on)
            .order_by(StockMovement.moved_on))
        if not moved:
            return []
        ends = [self.first - timedelta(days=1),
                *(start - timedelta(days=1) for start in self.starts[1:]), self.today]
        held, costs, found, position = defaultdict(Decimal), {}, [], 0
        for end in ends:
            while position < len(moved) and moved[position].moved_on <= end:
                item, cost, _, quantity = moved[position]
                held[item] += quantity
                costs[item] = cost
                position += 1
            if held:
                found.append(StockValue(on=end, value=sum((
                    (max(quantity, 0) * costs[item]).quantize(ZERO)
                    for item, quantity in held.items()), ZERO)))
        return found

    # --- Everything else ---

    def orders(self) -> Metric:
        now, before = self.compared(
            SalesOrder.ordered_on, func.count(), SalesOrder.organisation_id == self.org_id,
            SalesOrder.status != "cancelled")
        return Metric(key="orders", label="Orders", value=sum(now.values()), format="number",
                      previous=None if before is None else sum(before.values()), better="up")

    def complaints(self) -> tuple[Metric, list[ComplaintMonth], Decimal | None]:
        mine = Complaint.organisation_id == self.org_id
        opened = self.monthly(Complaint.opened_on, func.count(), mine)
        resolved = self.monthly(Complaint.resolved_on, func.count(), mine)
        # Complaints can be rare, so the first order shows how far back the records go.
        comparable = self.comparable(SalesOrder.ordered_on, SalesOrder.organisation_id == self.org_id)
        before = (self.monthly(Complaint.opened_on, func.count(), mine, previous=True)
                  if comparable else None)
        average = self.db.scalar(select(func.avg(Complaint.resolved_on - Complaint.opened_on)).where(
            mine, Complaint.resolved_on.between(self.first, self.today)))
        return (
            Metric(key="complaints", label="Complaints", value=sum(opened.values()), format="number",
                   previous=None if before is None else sum(before.values()), better="down"),
            [ComplaintMonth(month=m, opened=opened.get(m, 0), resolved=resolved.get(m, 0))
             for m in self.starts],
            None if average is None else round(Decimal(average), 1),
        )

    def suppliers(self) -> list[SupplierRecord]:
        """Judged like the Inventory agent: an open order is late once its date has passed."""
        grouped = defaultdict(list)
        for name, expected, received in self.rows(
            select(Supplier.name, PurchaseOrder.expected_on, PurchaseOrder.received_on)
            .join(PurchaseOrder, PurchaseOrder.supplier_id == Supplier.id)
            .where(Supplier.organisation_id == self.org_id,
                   PurchaseOrder.status.in_(["ordered", "received"]),
                   PurchaseOrder.expected_on.between(self.first, self.today))
        ):
            if received or expected < self.today:
                grouped[name].append(received is not None and received <= expected)
        return sorted((
            SupplierRecord(name=name, orders=len(group), on_time=sum(group),
                           percent=percent(sum(group), len(group)))
            for name, group in grouped.items()
        ), key=lambda row: (row.percent, row.name))

    def agents(self) -> list[AgentActivity]:
        done = {key: counts for key, *counts in self.rows(
            select(AgentTask.agent_key, func.count().filter(AgentTask.status == "completed"),
                   func.count().filter(AgentTask.status == "failed"))
            .where(AgentTask.organisation_id == self.org_id,
                   func.date(AgentTask.created_at).between(self.first, self.today + timedelta(days=1)))
            .group_by(AgentTask.agent_key))}
        found = [AgentActivity(agent_key=a.key, name=a.name, completed=done.get(a.key, (0, 0))[0],
                               failed=done.get(a.key, (0, 0))[1]) for a in AGENTS]
        return sorted(found, key=lambda row: (-row.completed, row.name))

    def workflows(self) -> WorkflowActivity:
        runs = self.db.execute(
            select(func.count(), *(func.count().filter(WorkflowRun.status == s)
                                   for s in ("completed", "partial", "failed")))
            .where(WorkflowRun.organisation_id == self.org_id,
                   func.date(WorkflowRun.started_at) >= self.first)).one()
        together = self.db.scalar(select(func.count(Collaboration.id)).where(
            Collaboration.organisation_id == self.org_id,
            func.date(Collaboration.started_at) >= self.first))
        return WorkflowActivity(runs=runs[0], completed=runs[1], partial=runs[2], failed=runs[3],
                                collaborations=together)

    def stock_cover(self) -> list[StockCover]:
        rows = [StockCover(item=r["item"], on_hand=r["on_hand"], days=r["cover"],
                           low=r["on_hand"] <= r["reorder_point"])
                for r in stock_position(self.db, self.org_id, self.today)]
        return sorted(rows, key=lambda row: (row.days is None, row.days or 0, row.item))


def build_analytics(
    db: Session, organisation: Organisation, months: int, include_finance: bool,
    today: date | None = None,
) -> Analytics:
    build = Builder(db, organisation.id, months, today or local_today(organisation))
    metrics, money = build.money() if include_finance else ([], None)
    complaint_metric, complaints, days_to_resolve = build.complaints()
    orders, cover, suppliers = build.orders(), build.stock_cover(), build.suppliers()
    metrics += [orders, complaint_metric]
    return Analytics(
        months=months, first_day=build.first, today=build.today,
        previous_first_day=build.previous_first, previous_last_day=build.previous_last,
        has_records=bool(cover or suppliers or any(m.value for m in metrics)),
        metrics=metrics, money=money, stock_cover=cover, usage_days=USAGE_DAYS,
        suppliers=suppliers, complaints=complaints, days_to_resolve=days_to_resolve,
        agents=build.agents(), workflows=build.workflows(),
    )
