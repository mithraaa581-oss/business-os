"""Early-warning rules. Every rule is plain arithmetic over stored records."""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from statistics import median
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.agents import DEPARTMENTS
from app.database.models import (
    AlertReview,
    Attendance,
    Complaint,
    ComplianceDocument,
    ComplianceRequirement,
    Customer,
    Employee,
    Expense,
    InventoryItem,
    Invoice,
    Payment,
    PurchaseOrder,
    PurchaseOrderLine,
    StockMovement,
    Supplier,
)

INVOICE_WARNING_DAYS, INVOICE_CRITICAL_DAYS = 7, 30
DELIVERY_CRITICAL_DAYS = 7
COMPLAINT_TARGET_DAYS = 3
DEADLINE_NOTICE_DAYS = 14
DOCUMENT_NOTICE_DAYS = 30
EXPENSE_RECENT_DAYS, EXPENSE_HISTORY_DAYS = 30, 180
EXPENSE_MIN_HISTORY, EXPENSE_MULTIPLE = 4, 2
DUPLICATE_HISTORY_DAYS = 180
SALES_DAYS, SALES_MIN_INVOICES = 28, 8  # four whole weeks, so weekdays always match
SALES_WARNING, SALES_CRITICAL = 20, 35  # percent below the period before
COMPLAINT_DAYS, COMPLAINT_MIN, COMPLAINT_MULTIPLE = 30, 4, 2
ABSENCE_DAYS, ABSENCE_LIMIT = 14, 3
DUPLICATE_AMOUNT_DAYS = 6  # less than a week, so regular weekly bills don't match

Severity = Literal["critical", "warning", "info"]
SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


class Evidence(BaseModel):
    label: str
    value: str | Decimal | int | date
    format: Literal["text", "money", "number", "date"] = "text"


class Review(BaseModel):
    by: str
    at: datetime


class Alert(BaseModel):
    id: str
    kind: str
    severity: Severity
    department: str
    agent_key: str
    title: str
    evidence: list[Evidence]
    next_step: str
    origin: str
    since: date | None = None  # the day the rule was first met
    action: str | None = None  # the "agent.capability" that helps with it
    review: Review | None = None  # set when someone has looked at it, as it is now


def _alert(agent_key: str, kind: str, record_id: int, **fields) -> Alert:
    return Alert(
        id=f"{kind}-{record_id}",
        kind=kind,
        agent_key=agent_key,
        department=DEPARTMENTS[agent_key],
        **fields,
    )


def days(count: int) -> str:
    return f"{count} day" if count == 1 else f"{count} days"


def paid_by_invoice(org_id: int):
    return (
        select(Payment.invoice_id, func.sum(Payment.amount).label("paid"))
        .where(Payment.organisation_id == org_id)
        .group_by(Payment.invoice_id)
        .subquery()
    )


def stock_by_item(org_id: int):
    return (
        select(StockMovement.item_id, func.sum(StockMovement.quantity).label("on_hand"))
        .where(StockMovement.organisation_id == org_id)
        .group_by(StockMovement.item_id)
        .subquery()
    )


def overdue_invoices(db: Session, org_id: int, today: date) -> list[Alert]:
    paid = paid_by_invoice(org_id)
    balance = Invoice.total - func.coalesce(paid.c.paid, 0)
    rows = db.execute(
        select(Invoice, balance, func.coalesce(Customer.name, Supplier.name))
        .outerjoin(paid, paid.c.invoice_id == Invoice.id)
        .outerjoin(Customer, Customer.id == Invoice.customer_id)
        .outerjoin(Supplier, Supplier.id == Invoice.supplier_id)
        .where(
            Invoice.organisation_id == org_id,
            Invoice.status == "issued",
            Invoice.due_on < today,
            balance > 0,
        )
    )
    alerts = []
    for invoice, owed, party in rows:
        late = (today - invoice.due_on).days
        severity: Severity = (
            "critical" if late > INVOICE_CRITICAL_DAYS
            else "warning" if late > INVOICE_WARNING_DAYS
            else "info"
        )
        incoming = invoice.direction == "receivable"
        alerts.append(_alert(
            "finance", "overdue_invoice", invoice.id,
            severity=severity,
            title=(
                f"{party} is {days(late)} late paying {invoice.number}" if incoming
                else f"Payment to {party} is {days(late)} late ({invoice.number})"
            ),
            evidence=[
                Evidence(label="Still owed", value=owed, format="money"),
                Evidence(label="Invoice total", value=invoice.total, format="money"),
                Evidence(label="Due", value=invoice.due_on, format="date"),
            ],
            next_step=(
                f"Contact {party} to agree a payment date." if incoming
                else f"Check the invoice, then schedule the payment to {party}."
            ),
            since=invoice.due_on + timedelta(days=1),
            action="finance.draft_reminders" if incoming else "finance.supplier_balances",
            origin=invoice.origin,
        ))
    return alerts


def _low_since(db: Session, org_id: int, points: dict[int, Decimal]) -> dict[int, date]:
    """The day each of these items last fell to its reorder point."""
    balance: dict[int, Decimal] = {}
    since: dict[int, date] = {}
    for item, day, change in db.execute(
        select(StockMovement.item_id, StockMovement.moved_on, func.sum(StockMovement.quantity))
        .where(StockMovement.organisation_id == org_id, StockMovement.item_id.in_(points))
        .group_by(StockMovement.item_id, StockMovement.moved_on).order_by(StockMovement.moved_on)
    ):
        balance[item] = balance.get(item, Decimal(0)) + change
        if balance[item] > points[item]:
            since.pop(item, None)
        else:
            since.setdefault(item, day)
    return since


def low_stock(db: Session, org_id: int, today: date) -> list[Alert]:
    stock = stock_by_item(org_id)
    on_hand = func.coalesce(stock.c.on_hand, 0)
    incoming = (
        select(
            PurchaseOrderLine.item_id,
            func.sum(PurchaseOrderLine.quantity).label("quantity"),
        )
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.order_id)
        .where(PurchaseOrder.organisation_id == org_id, PurchaseOrder.status == "ordered")
        .group_by(PurchaseOrderLine.item_id)
        .subquery()
    )
    rows = db.execute(
        select(InventoryItem, on_hand, func.coalesce(incoming.c.quantity, 0), Supplier.name)
        .outerjoin(stock, stock.c.item_id == InventoryItem.id)
        .outerjoin(incoming, incoming.c.item_id == InventoryItem.id)
        .outerjoin(Supplier, Supplier.id == InventoryItem.supplier_id)
        .where(
            InventoryItem.organisation_id == org_id,
            InventoryItem.is_active,
            on_hand <= InventoryItem.reorder_point,
        )
    )
    alerts, rows = [], rows.all()
    since = _low_since(db, org_id, {item.id: item.reorder_point for item, *_ in rows})
    for item, quantity, on_order, supplier in rows:
        if on_order > 0:
            step = "An order is already open. Confirm its delivery date with the supplier."
        elif supplier:
            step = f"Prepare an order of {item.reorder_quantity.normalize():f} from {supplier}."
        else:
            step = "Assign a supplier to this item, then prepare an order."
        alerts.append(_alert(
            "inventory", "low_stock", item.id,
            severity="critical" if quantity <= 0 else "warning",
            title=(
                f"{item.name} is out of stock" if quantity <= 0
                else f"{item.name} has reached its reorder point"
            ),
            evidence=[
                Evidence(label="On hand", value=quantity, format="number"),
                Evidence(label="Reorder point", value=item.reorder_point, format="number"),
                Evidence(label="On order", value=on_order, format="number"),
            ],
            next_step=step,
            since=since.get(item.id),
            action="inventory.reorder_plan",
            origin=item.origin,
        ))
    return alerts


def late_deliveries(db: Session, org_id: int, today: date) -> list[Alert]:
    rows = db.execute(
        select(PurchaseOrder, Supplier.name)
        .join(Supplier, Supplier.id == PurchaseOrder.supplier_id)
        .where(
            PurchaseOrder.organisation_id == org_id,
            PurchaseOrder.status == "ordered",
            PurchaseOrder.expected_on < today,
        )
    )
    return [
        _alert(
            "inventory", "supplier_delay", order.id,
            severity="critical" if late > DELIVERY_CRITICAL_DAYS else "warning",
            title=f"{supplier} is {days(late)} late delivering {order.number}",
            evidence=[
                Evidence(label="Ordered", value=order.ordered_on or "Not recorded",
                         format="date" if order.ordered_on else "text"),
                Evidence(label="Expected", value=order.expected_on, format="date"),
            ],
            next_step=f"Ask {supplier} for a confirmed delivery date.",
            since=order.expected_on + timedelta(days=1),
            action="inventory.chase_deliveries",
            origin=order.origin,
        )
        for order, supplier in rows
        for late in [(today - order.expected_on).days]
    ]


def unresolved_complaints(db: Session, org_id: int, today: date) -> list[Alert]:
    rows = db.execute(
        select(Complaint, Customer.name)
        .join(Customer, Customer.id == Complaint.customer_id)
        .where(
            Complaint.organisation_id == org_id,
            Complaint.status != "resolved",
            Complaint.opened_on < today - timedelta(days=COMPLAINT_TARGET_DAYS),
        )
    )
    return [
        _alert(
            "customer_service", "unresolved_complaint", complaint.id,
            severity=(
                "critical" if complaint.priority == "high" or complaint.status == "escalated"
                else "warning"
            ),
            title=f"{customer} has waited {days((today - complaint.opened_on).days)}: "
                  f"{complaint.subject}",
            evidence=[
                Evidence(label="Reference", value=complaint.reference),
                Evidence(label="Priority", value=complaint.priority.capitalize()),
                Evidence(label="Opened", value=complaint.opened_on, format="date"),
                Evidence(label="Target", value=f"{COMPLAINT_TARGET_DAYS} days"),
            ],
            next_step=f"Reply to {customer} with the current status and a resolution date.",
            since=complaint.opened_on + timedelta(days=COMPLAINT_TARGET_DAYS + 1),
            action="customer_service.draft_replies",
            origin=complaint.origin,
        )
        for complaint, customer in rows
    ]


def compliance_gaps(db: Session, org_id: int, today: date) -> list[Alert]:
    has_document = (
        select(ComplianceDocument.id)
        .where(ComplianceDocument.requirement_id == ComplianceRequirement.id)
        .exists()
    )
    rows = db.execute(
        select(ComplianceRequirement, has_document).where(
            ComplianceRequirement.organisation_id == org_id,
            ComplianceRequirement.completed_on.is_(None),
            ComplianceRequirement.due_on <= today + timedelta(days=DOCUMENT_NOTICE_DAYS),
        )
    )
    alerts = []
    for item, on_file in rows:
        left = (item.due_on - today).days
        missing = item.needs_document and not on_file
        if left > DEADLINE_NOTICE_DAYS and not missing:
            continue
        near = left <= DEADLINE_NOTICE_DAYS
        when = (
            f"was due {days(-left)} ago" if left < 0
            else "is due today" if left == 0
            else f"is due in {days(left)}"
        )
        alerts.append(_alert(
            "compliance", "compliance_deadline" if near else "missing_document", item.id,
            severity="critical" if left < 0 else "warning" if missing else "info",
            title=f"{item.title} {when}" if near else f"{item.title} has no document on file",
            evidence=[
                Evidence(label="Due", value=item.due_on, format="date"),
                Evidence(label="Document", value=(
                    "None on file" if missing else "On file" if on_file else "Not required"
                )),
                Evidence(label="Source", value=item.source),
            ],
            next_step=(
                "Attach the document this requirement needs." if missing
                else "Complete the requirement and record the date."
            ),
            since=item.due_on - timedelta(days=DOCUMENT_NOTICE_DAYS if missing else DEADLINE_NOTICE_DAYS),
            action="compliance.missing_documents" if missing else "compliance.calendar",
            origin=item.origin,
        ))
    return alerts


def unusual_expenses(db: Session, org_id: int, today: date) -> list[Alert]:
    """Recent expenses at least twice the median of the same category's earlier entries."""
    recent_from = today - timedelta(days=EXPENSE_RECENT_DAYS)
    expenses = db.scalars(
        select(Expense)
        .where(
            Expense.organisation_id == org_id,
            Expense.incurred_on.between(recent_from - timedelta(days=EXPENSE_HISTORY_DAYS), today),
        )
        .order_by(Expense.incurred_on, Expense.id)
    )
    history: dict[str, list[tuple[date, Decimal]]] = {}
    alerts = []
    for expense in expenses:
        earlier = history.setdefault(expense.category, [])
        window_start = expense.incurred_on - timedelta(days=EXPENSE_HISTORY_DAYS)
        comparable = [amount for day, amount in earlier if day >= window_start]
        earlier.append((expense.incurred_on, expense.amount))
        if expense.incurred_on < recent_from or len(comparable) < EXPENSE_MIN_HISTORY:
            continue
        typical = median(comparable)
        if expense.amount < typical * EXPENSE_MULTIPLE:
            continue
        alerts.append(_alert(
            "business_intelligence", "unusual_expense", expense.id,
            severity="warning",
            title=f"{expense.description} cost {expense.amount / typical:.1f} times "
                  f"the usual {expense.category.lower()} entry",
            evidence=[
                Evidence(label="Amount", value=expense.amount, format="money"),
                Evidence(label="Usual (median)", value=typical, format="money"),
                Evidence(label="Compared with", value=f"{len(comparable)} earlier entries"),
                Evidence(label="Date", value=expense.incurred_on, format="date"),
            ],
            next_step="Check the receipt and confirm the amount was approved.",
            since=expense.incurred_on,
            action="business_intelligence.unusual",
            origin=expense.origin,
        ))
    return alerts


@dataclass(frozen=True)
class DuplicateBill:
    supplier: str
    email: str | None
    earlier: Invoice
    later: Invoice
    earlier_paid: Decimal
    later_paid: Decimal
    same_number: bool

    @property
    def reason(self) -> str:
        if self.same_number:
            return "Same amount and nearly the same number"
        return f"Same amount, issued {days((self.later.issued_on - self.earlier.issued_on).days)} apart"


def _bill_number(number: str) -> str:
    """ACI-7781, aci 7781 and ACI-7781-R are the same bill, as far as a copy goes."""
    plain = re.sub(r"[^a-z0-9]", "", number.lower())
    return re.sub(r"(?<=\d)[a-z]+$", "", plain)


def find_duplicate_bills(db: Session, org_id: int, today: date) -> list[DuplicateBill]:
    """Recent supplier bills matching an earlier one from the same supplier. Newest first."""
    paid = paid_by_invoice(org_id)
    earlier: dict[tuple[int, Decimal], list[tuple[Invoice, Decimal]]] = {}
    found = []
    for bill, received, supplier, email in db.execute(
        select(Invoice, func.coalesce(paid.c.paid, 0), Supplier.name, Supplier.email)
        .join(Supplier, Supplier.id == Invoice.supplier_id)
        .outerjoin(paid, paid.c.invoice_id == Invoice.id)
        .where(
            Invoice.organisation_id == org_id,
            Invoice.direction == "payable",
            Invoice.status == "issued",
            Invoice.issued_on >= today - timedelta(days=DUPLICATE_HISTORY_DAYS),
        )
        .order_by(Invoice.issued_on, Invoice.id)
    ):
        same_amount = earlier.setdefault((bill.supplier_id, bill.total), [])
        matches = [
            (_bill_number(first.number) == _bill_number(bill.number), first, first_paid)
            for first, first_paid in same_amount
        ]
        match = next((m for m in matches if m[0]), None) or next(
            (m for m in reversed(matches)
             if (bill.issued_on - m[1].issued_on).days <= DUPLICATE_AMOUNT_DAYS), None)
        same_amount.append((bill, received))
        if match:
            found.append(DuplicateBill(
                supplier=supplier, email=email, earlier=match[1], later=bill,
                earlier_paid=match[2], later_paid=received, same_number=match[0],
            ))
    return found[::-1]


def duplicate_bills(db: Session, org_id: int, today: date) -> list[Alert]:
    return [
        _alert(
            "risk", "duplicate_bill", pair.later.id,
            severity="critical" if pair.same_number else "warning",
            title=f"{pair.supplier} may have billed you twice: {pair.later.number} looks like "
                  f"{pair.earlier.number}",
            evidence=[
                Evidence(label="Amount", value=pair.later.total, format="money"),
                Evidence(label="Why", value=pair.reason),
                Evidence(label="First bill", value=(
                    "Paid" if pair.earlier_paid >= pair.earlier.total else "Not fully paid")),
                Evidence(label="Due", value=pair.later.due_on, format="date"),
            ],
            next_step=(
                f"Ask {pair.supplier} for a refund or an explanation." if pair.later_paid
                else f"Hold {pair.later.number} until {pair.supplier} confirms it is a separate charge."
            ),
            since=pair.later.issued_on,
            action="risk.duplicate_bills",
            origin=pair.later.origin,
        )
        for pair in find_duplicate_bills(db, org_id, today)
    ]


def sales_change(db: Session, org_id: int, today: date) -> tuple[Decimal, Decimal, int, str] | None:
    """Invoiced in the last four weeks, in the four before, how many invoices, and their origin.

    None when the earlier period has too few invoices for a fair comparison.
    """
    middle = today - timedelta(days=SALES_DAYS)
    recent = Invoice.issued_on > middle
    now, before, earlier, origin = db.execute(
        select(
            func.coalesce(func.sum(Invoice.total).filter(recent), 0),
            func.coalesce(func.sum(Invoice.total).filter(~recent), 0),
            func.count().filter(~recent), func.min(Invoice.origin),
        ).where(
            Invoice.organisation_id == org_id, Invoice.direction == "receivable",
            Invoice.status == "issued", Invoice.issued_on <= today,
            Invoice.issued_on > middle - timedelta(days=SALES_DAYS),
        )
    ).one()
    return (now, before, earlier, origin) if earlier >= SALES_MIN_INVOICES else None


def declining_sales(db: Session, org_id: int, today: date) -> list[Alert]:
    found = sales_change(db, org_id, today)
    if not found:
        return []
    now, before, invoices, origin = found
    fall = (before - now) * 100 / before
    if fall < SALES_WARNING:
        return []
    return [_alert(
        "sales_marketing", "declining_sales", 0,
        severity="critical" if fall >= SALES_CRITICAL else "warning",
        title=f"Sales are {fall:.0f}% lower than in the four weeks before",
        evidence=[
            Evidence(label="Last 28 days", value=now, format="money"),
            Evidence(label="28 days before", value=before, format="money"),
            Evidence(label="Compared with", value=f"{invoices} earlier invoices"),
        ],
        next_step="Find out which customers and products are behind the drop.",
        action="sales_marketing.customer_activity", origin=origin,
    )]


def rising_complaints(db: Session, org_id: int, today: date) -> list[Alert]:
    middle = today - timedelta(days=COMPLAINT_DAYS)
    recent = Complaint.opened_on > middle
    now, before, origin = db.execute(
        select(func.count().filter(recent), func.count().filter(~recent), func.min(Complaint.origin))
        .where(Complaint.organisation_id == org_id, Complaint.opened_on <= today,
               Complaint.opened_on > middle - timedelta(days=COMPLAINT_DAYS))
    ).one()
    if now < COMPLAINT_MIN or now < before * COMPLAINT_MULTIPLE:
        return []
    return [_alert(
        "customer_service", "rising_complaints", 0, severity="warning",
        title=f"Complaints are rising: {now} in 30 days, after {before} in the 30 before",
        evidence=[
            Evidence(label="Last 30 days", value=now, format="number"),
            Evidence(label="30 days before", value=before, format="number"),
        ],
        next_step="Look for a shared cause, such as one supplier or product.",
        action="customer_service.satisfaction_report", origin=origin,
    )]


def attendance_gaps(db: Session, org_id: int, today: date) -> list[Alert]:
    """States the record only. What it means, and what to do, is for a person."""
    rows = db.execute(
        select(Employee, func.count(), func.max(Attendance.work_date))
        .join(Attendance, Attendance.employee_id == Employee.id)
        .where(Employee.organisation_id == org_id, Attendance.status == "absent",
               Attendance.work_date.between(today - timedelta(days=ABSENCE_DAYS - 1), today))
        .group_by(Employee.id).having(func.count() >= ABSENCE_LIMIT)
    )
    return [
        _alert(
            "hr", "attendance", employee.id, severity="info",
            title=f"{employee.full_name} was absent on {count} of the last {ABSENCE_DAYS} days",
            evidence=[Evidence(label="Absences", value=count, format="number"),
                      Evidence(label="Latest", value=latest, format="date"),
                      Evidence(label="Department", value=employee.department)],
            next_step="Check the record, then talk to them if it is right. There may be a good reason.",
            since=latest, action="hr.attendance_summary", origin=employee.origin,
        )
        for employee, count, latest in rows
    ]


OPERATIONAL_RULES = [low_stock, late_deliveries, unresolved_complaints, rising_complaints, compliance_gaps]
FINANCIAL_RULES = [overdue_invoices, unusual_expenses, duplicate_bills, declining_sales]


def find_alerts(
    db: Session, org_id: int, today: date, include_finance: bool, include_hr: bool = False,
) -> list[Alert]:
    rules = [*OPERATIONAL_RULES, *(FINANCIAL_RULES if include_finance else []),
             *([attendance_gaps] if include_hr else [])]
    alerts = [alert for rule in rules for alert in rule(db, org_id, today)]
    return sorted(alerts, key=lambda a: (SEVERITY_ORDER[a.severity], a.department, a.id))


def add_reviews(db: Session, org_id: int, alerts: list[Alert]) -> list[Alert]:
    """Say who has looked at each warning. A review ends when the warning gets more serious."""
    reviews = {r.alert_id: r for r in db.scalars(
        select(AlertReview).where(AlertReview.organisation_id == org_id))}
    for alert in alerts:
        found = reviews.get(alert.id)
        if found and SEVERITY_ORDER[alert.severity] >= SEVERITY_ORDER[found.severity]:
            alert.review = Review(by=found.user.full_name, at=found.created_at)
    return alerts
