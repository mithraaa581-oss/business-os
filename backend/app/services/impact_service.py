"""What agents' work has led to, counted from records. Nothing here is estimated."""

from decimal import Decimal
from statistics import median
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    AgentTask, Approval, AssistantRequest, AutopilotRun, Invoice, Organisation, Payment, PurchaseOrderLine,
)
from app.services.alert_service import paid_by_invoice
from app.services.dashboard_service import local_date


class Money(BaseModel):
    chased: Decimal  # unpaid when the reminder was approved
    collected: Decimal  # of that, paid since. The reminder may not be the reason
    ordered: Decimal
    questioned: Decimal  # supplier bills that looked like duplicates, once someone asked about them


class Impact(BaseModel):
    warnings: int  # looked into by Autopilot, counted once each
    prepared: int
    by_autopilot: int
    accepted: int
    rejected: int
    orders_sent: int
    reminders_sent: int
    replies_sent: int
    deliveries_chased: int
    problems: int  # described by a person and worked on to the end
    seconds_to_solution: float | None  # median, from typing the problem to the finished answer
    minutes_to_ready: float | None  # median, from Autopilot starting to an item awaiting approval
    money: Money | None  # None when the user may not see monetary records


def build_impact(db: Session, organisation: Organisation, include_finance: bool) -> Impact:
    org_id = organisation.id
    approvals = db.scalars(select(Approval).where(Approval.organisation_id == org_id)).all()
    looked_into = db.scalars(select(AutopilotRun.alerts).where(
        AutopilotRun.organisation_id == org_id, AutopilotRun.status == "completed"))
    waits = [
        (created - started).total_seconds() / 60 for created, started in db.execute(
            select(Approval.created_at, AutopilotRun.started_at)
            .join(AgentTask, AgentTask.id == Approval.task_id)
            .join(AutopilotRun, AutopilotRun.id == AgentTask.autopilot_run_id)
            .where(Approval.organisation_id == org_id, Approval.reason.is_not(None)))
    ]
    solved = [(end - start).total_seconds() for start, end in db.execute(
        select(AssistantRequest.created_at, AssistantRequest.finished_at).where(
            AssistantRequest.organisation_id == org_id, AssistantRequest.solve,
            AssistantRequest.status == "completed"))]
    done = [a for a in approvals if a.status == "done"]

    def sent(kind: str) -> list[Approval]:
        return [a for a in done if a.kind == kind]

    return Impact(
        warnings=len({alert["id"] for alerts in looked_into for alert in alerts}),
        prepared=len(approvals), by_autopilot=len(waits),
        accepted=sum(a.status in ("approved", "done") for a in approvals),
        rejected=sum(a.status == "rejected" for a in approvals),
        orders_sent=len(sent("purchase_order")), reminders_sent=len(sent("payment_reminder")),
        replies_sent=len(sent("complaint_reply")), deliveries_chased=len(sent("delivery_chase")),
        problems=len(solved), seconds_to_solution=round(max(0.0, median(solved)), 1) if solved else None,
        minutes_to_ready=round(max(0.0, median(waits)), 1) if waits else None,
        money=_money(db, organisation, sent("payment_reminder"), sent("purchase_order"),
                     sent("supplier_query"))
        if include_finance else None,
    )


def _money(
    db: Session, organisation: Organisation, reminders: list[Approval], orders: list[Approval],
    queries: list[Approval],
) -> Money:
    # An invoice reminded about twice counts once, from the first reminder.
    since: dict[str, object] = {}
    for approval in sorted(reminders, key=lambda a: a.decided_at):
        for number in approval.payload["invoices"]:
            since.setdefault(number, local_date(organisation, approval.decided_at))
    chased = collected = Decimal(0)
    invoices = db.execute(select(Invoice.id, Invoice.number, Invoice.total).where(
        Invoice.organisation_id == organisation.id, Invoice.direction == "receivable",
        Invoice.status == "issued", Invoice.number.in_(since))).all()
    payments = db.execute(select(Payment.invoice_id, Payment.paid_on, Payment.amount).where(
        Payment.organisation_id == organisation.id,
        Payment.invoice_id.in_([invoice.id for invoice in invoices]))).all()
    for invoice in invoices:
        paid = [p for p in payments if p.invoice_id == invoice.id]
        owed = invoice.total - sum(
            (p.amount for p in paid if p.paid_on < since[invoice.number]), Decimal(0))
        chased += max(owed, Decimal(0))
        collected += min(max(owed, Decimal(0)), sum(
            (p.amount for p in paid if p.paid_on >= since[invoice.number]), Decimal(0)))
    ordered = db.scalar(select(func.coalesce(func.sum(
        PurchaseOrderLine.quantity * PurchaseOrderLine.unit_cost), 0)).where(
        PurchaseOrderLine.organisation_id == organisation.id,
        PurchaseOrderLine.order_id.in_([a.payload["order_id"] for a in orders])))
    questioned = db.scalar(select(func.coalesce(func.sum(Invoice.total), 0)).where(
        Invoice.organisation_id == organisation.id,
        Invoice.id.in_({a.payload["invoice_id"] for a in queries})))
    return Money(chased=chased, collected=collected, ordered=round(Decimal(ordered), 2),
                 questioned=questioned)


class Worth(BaseModel):
    label: str
    value: Decimal
    format: Literal["money", "number"]


def at_stake(
    db: Session, organisation: Organisation, approvals: list[Approval], include_finance: bool,
) -> list[Worth]:
    """What the items prepared for one problem are about, from today's records. Not a promised result."""
    def of(kind: str) -> list[Approval]:
        return [a for a in approvals if a.kind == kind and a.status != "rejected"]

    found = []
    if include_finance:
        paid = paid_by_invoice(organisation.id)
        owed = select(func.coalesce(func.sum(func.greatest(
            Invoice.total - func.coalesce(paid.c.paid, 0), 0)), 0)).outerjoin(
            paid, paid.c.invoice_id == Invoice.id).where(
            Invoice.organisation_id == organisation.id, Invoice.status == "issued")
        numbers = {number for a in of("payment_reminder") for number in a.payload["invoices"]}
        bills = {a.payload["invoice_id"] for a in of("supplier_query")}
        found = [
            Worth(label="Overdue money to ask for", format="money", value=db.scalar(
                owed.where(Invoice.direction == "receivable", Invoice.number.in_(numbers)))),
            Worth(label="Possible double payment to hold", format="money", value=db.scalar(
                owed.where(Invoice.direction == "payable", Invoice.id.in_(bills)))),
        ]
    found += [
        Worth(label="Late deliveries to chase", format="number", value=len(of("delivery_chase"))),
        Worth(label="Customers to answer", format="number", value=len(of("complaint_reply"))),
        Worth(label="Stock orders ready", format="number", value=len(of("purchase_order"))),
    ]
    return [worth for worth in found if worth.value]
