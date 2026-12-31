"""Proposals agents prepare, and what happens in the records when a person approves one.

Approving contacts nobody. An approved order or message is made ready, and it goes out only when a
person chooses to email it, or says they have sent it themselves.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.permissions import APPROVALS_DECIDE, FINANCE_VIEW, HR_VIEW
from app.database.models import (
    AgentTask, Approval, Complaint, InventoryItem, Invoice, LeaveRequest, PurchaseOrder,
    PurchaseOrderLine, Supplier, User,
)
from app.services import audit_service, email_service
from app.services.agent_service import allowed_to
from app.services.alert_service import paid_by_invoice
from app.services.dashboard_service import local_today

OPEN = ("pending", "approved")


def _conflict(message: str) -> AppError:
    return AppError(409, "out_of_date", message)


# --- Purchase orders -------------------------------------------------------


def order_lines(db: Session, approval: Approval) -> list[dict[str, Any]]:
    """The proposed lines at today's recorded cost."""
    wanted = {line["item_id"]: line["quantity"] for line in approval.payload["lines"]}
    items = db.scalars(select(InventoryItem).where(
        InventoryItem.organisation_id == approval.organisation_id,
        InventoryItem.id.in_(wanted), InventoryItem.is_active,
    ).order_by(InventoryItem.name))
    return [{"item_id": i.id, "item": i.name, "quantity": wanted[i.id], "unit_cost": i.unit_cost}
            for i in items]


def _approve_order(db: Session, user: User, approval: Approval) -> None:
    data = approval.payload
    supplier = db.scalar(select(Supplier).where(
        Supplier.organisation_id == approval.organisation_id, Supplier.id == data["supplier_id"]))
    lines = order_lines(db, approval)
    if not supplier or len(lines) != len(data["lines"]):
        raise _conflict("The supplier or an item is no longer active. Reject this and run the "
                        "reorder plan again.")
    numbers = [
        int(number[3:]) for number in db.scalars(select(PurchaseOrder.number).where(
            PurchaseOrder.organisation_id == approval.organisation_id))
        if re.fullmatch(r"PO-\d{1,9}", number)
    ]
    order = PurchaseOrder(
        organisation_id=approval.organisation_id, supplier_id=supplier.id, status="draft",
        number=f"PO-{max(numbers, default=100) + 1}",
    )
    db.add(order)
    db.flush()
    db.add_all(PurchaseOrderLine(
        organisation_id=approval.organisation_id, order_id=order.id, item_id=line["item_id"],
        quantity=line["quantity"], unit_cost=line["unit_cost"]) for line in lines)
    approval.payload = {**data, "order_id": order.id, "number": order.number,
                        "body": data["body"].replace("[order number]", order.number)}


def _order(db: Session, approval: Approval) -> PurchaseOrder:
    return db.scalar(select(PurchaseOrder).where(
        PurchaseOrder.organisation_id == approval.organisation_id,
        PurchaseOrder.id == approval.payload["order_id"]))


def _send_order(db: Session, user: User, approval: Approval) -> None:
    order, today = _order(db, approval), local_today(user.organisation)
    order.status, order.ordered_on = "ordered", today
    order.expected_on = today + timedelta(days=approval.payload["lead_time"])


def _drop_order(db: Session, user: User, approval: Approval) -> None:
    if approval.status == "approved":
        _order(db, approval).status = "cancelled"


# --- Messages --------------------------------------------------------------


def _approve_reminder(db: Session, user: User, approval: Approval) -> None:
    paid = paid_by_invoice(approval.organisation_id)
    still_owed = set(db.scalars(
        select(Invoice.number).outerjoin(paid, paid.c.invoice_id == Invoice.id).where(
            Invoice.organisation_id == approval.organisation_id,
            Invoice.direction == "receivable", Invoice.status == "issued",
            Invoice.total > func.coalesce(paid.c.paid, 0))))
    if settled := [n for n in approval.payload["invoices"] if n not in still_owed]:
        raise _conflict(f"{', '.join(settled)} has been paid or cancelled since this was written. "
                        "Reject this and draft the reminders again.")


def _complaint(db: Session, approval: Approval) -> Complaint:
    return db.scalar(select(Complaint).where(
        Complaint.organisation_id == approval.organisation_id,
        Complaint.id == approval.payload["complaint_id"]).with_for_update())


def _approve_reply(db: Session, user: User, approval: Approval) -> None:
    if _complaint(db, approval).status == "resolved":
        raise _conflict("This complaint has been resolved since the reply was written. Reject this.")


def _send_reply(db: Session, user: User, approval: Approval) -> None:
    complaint = _complaint(db, approval)
    if complaint.status == "open":
        complaint.status = "in_progress"


def _approve_query(db: Session, user: User, approval: Approval) -> None:
    status = db.scalar(select(Invoice.status).where(
        Invoice.organisation_id == approval.organisation_id,
        Invoice.id == approval.payload["invoice_id"]))
    if status != "issued":
        raise _conflict("This bill has been cancelled since the question was written. Reject this.")


def _approve_chase(db: Session, user: User, approval: Approval) -> None:
    if _order(db, approval).status != "ordered":
        raise _conflict("This order has arrived or been cancelled since the message was written. Reject this.")


# --- Leave -----------------------------------------------------------------


def _decide_leave(status: str) -> Callable[[Session, User, Approval], None]:
    def decide(db: Session, user: User, approval: Approval) -> None:
        leave = db.scalar(select(LeaveRequest).where(
            LeaveRequest.organisation_id == approval.organisation_id,
            LeaveRequest.id == approval.payload["leave_id"]).with_for_update())
        if leave.status == "pending":
            leave.status, leave.decided_by_user_id = status, user.id
        elif status == "approved":
            raise _conflict("This request was already decided elsewhere. Reject this to clear it.")

    return decide


def _nothing(db: Session, user: User, approval: Approval) -> None:
    pass


@dataclass(frozen=True)
class Kind:
    label: str
    permission: str | None  # needed, with approvals.decide, to see and decide other people's
    approve: Callable[[Session, User, Approval], None]
    reject: Callable[[Session, User, Approval], None] = _nothing
    send: Callable[[Session, User, Approval], None] | None = None  # None: approving finishes it
    recheck: Callable[[Session, User, Approval], None] = _nothing  # is it still true when it goes out?


KINDS = {
    "purchase_order": Kind("Purchase order", FINANCE_VIEW, _approve_order, _drop_order, _send_order),
    "payment_reminder": Kind("Payment reminder", FINANCE_VIEW, _approve_reminder, send=_nothing,
                             recheck=_approve_reminder),
    "complaint_reply": Kind("Reply to a complaint", None, _approve_reply, send=_send_reply,
                            recheck=_approve_reply),
    "supplier_query": Kind("Question to a supplier", FINANCE_VIEW, _approve_query, send=_nothing,
                           recheck=_approve_query),
    "delivery_chase": Kind("Message about a late delivery", None, _approve_chase, send=_nothing,
                           recheck=_approve_chase),
    "leave_request": Kind(
        "Leave request", HR_VIEW, _decide_leave("approved"), _decide_leave("declined")),
}


def impact(approval: Approval, currency: str, items: int, total: Decimal | None) -> str:
    """What approving leads to. Uses only figures already in the request, and promises nothing."""
    facts = dict(approval.payload["facts"])
    if approval.kind == "purchase_order":
        cost = f"Commits {currency} {total:,.2f} at recorded cost" if total is not None else "Commits money"
        return f"{cost} and restocks {items} {'item' if items == 1 else 'items'} once delivered."
    if approval.kind == "payment_reminder":
        return f"Asks for {facts.get('Still owed', 'the overdue amount')}. When it is paid is up to the customer."
    if approval.kind == "complaint_reply":
        return "The customer gets a first answer, and the complaint moves to in progress once it is sent."
    if approval.kind == "supplier_query":
        return "Asks the supplier to explain before anything is paid. No payment is made or stopped."
    if approval.kind == "delivery_chase":
        return "Asks the supplier for a firm date, so you can tell customers when to expect their order."
    return "The days off are recorded for the employee."


def may_decide(user: User, approval: Approval) -> bool:
    needed = {APPROVALS_DECIDE, KINDS[approval.kind].permission} - {None}
    return allowed_to(user).issuperset(needed)


def visible(user: User):
    """Your own requests, and the ones you may decide."""
    allowed = allowed_to(user)
    condition = Approval.requested_by_user_id == user.id
    if APPROVALS_DECIDE in allowed:
        condition |= Approval.kind.in_(
            [key for key, kind in KINDS.items() if not kind.permission or kind.permission in allowed])
    return select(Approval).where(Approval.organisation_id == user.organisation_id, condition)


def submit(
    db: Session, user: User, task: AgentTask, position: int, workflow: str | None = None,
    reason: str | None = None, suggested_by: str | None = None,
) -> Approval:
    """The proposal always comes from the stored result, never from the browser.

    A reason means Autopilot or BIZIQ is asking (suggested_by), and is shown to whoever decides.
    """
    proposals = (task.result or {}).get("proposals", [])
    if not 0 <= position < len(proposals):
        raise AppError(404, "not_found", "That result has nothing to approve there.")
    found = proposals[position]
    approval = Approval(
        organisation_id=user.organisation_id, requested_by_user_id=user.id, task_id=task.id,
        kind=found["kind"], subject=found["subject"], title=found["title"], payload=found["data"],
        status="pending", reason=reason,
    )
    sender = suggested_by if suggested_by else f"Workflow “{workflow}”" if workflow else None
    try:
        with db.begin_nested():
            db.add(approval)
            db.flush()
    except IntegrityError:
        raise AppError(409, "already_waiting", "This is already on the Approvals page.") from None
    audit_service.record(db, user.organisation_id, "approval.requested",
                         f"{sender or user.full_name} sent "
                         f"“{approval.title}” for approval", actor=None if sender else user,
                         details={"approval_id": approval.id,
                                  **({"workflow": workflow} if workflow else {})})
    return approval


def _open(db: Session, user: User, approval_id: int) -> Approval:
    approval = db.scalar(visible(user).where(Approval.id == approval_id).with_for_update())
    if not approval:
        raise AppError(404, "not_found", "That request doesn't exist or isn't yours to see.")
    if not may_decide(user, approval):
        raise AppError(403, "not_allowed", "Your role doesn't include deciding this.")
    return approval


def decide(
    db: Session, user: User, approval_id: int, approve: bool, note: str | None, body: str | None,
) -> Approval:
    approval = _open(db, user, approval_id)
    kind = KINDS[approval.kind]
    # An approved item that hasn't been sent can still be cancelled.
    if approval.status not in (("pending",) if approve else OPEN):
        raise _conflict("Someone has already decided this.")
    cancelled = approval.status == "approved"
    if approve:
        if body and "body" in approval.payload:
            approval.payload = {**approval.payload, "body": body}
        kind.approve(db, user, approval)
        approval.status = "approved" if kind.send else "done"
    else:
        kind.reject(db, user, approval)
        approval.status = "rejected"
    approval.decided_by_user_id, approval.decided_at = user.id, datetime.now(UTC)
    approval.note = note or None
    word = "approved" if approve else "cancelled" if cancelled else "rejected"
    audit_service.record(db, user.organisation_id, f"approval.{word}",
                         f"{user.full_name} {word} “{approval.title}”", actor=user,
                         details={"approval_id": approval.id})
    db.flush()
    return approval


def mark_sent(db: Session, user: User, approval_id: int) -> Approval:
    approval = _open(db, user, approval_id)
    if approval.status != "approved":
        raise _conflict("Only something approved and not yet sent can be marked as sent.")
    KINDS[approval.kind].send(db, user, approval)
    approval.status = "done"
    audit_service.record(db, user.organisation_id, "approval.sent",
                         f"{user.full_name} marked “{approval.title}” as sent", actor=user,
                         details={"approval_id": approval.id})
    db.flush()
    return approval


def email_subject(approval: Approval, organisation: str) -> str:
    """What the customer or supplier sees, so it never carries our internal title."""
    if approval.kind == "purchase_order":
        return f"Purchase order {approval.payload['number']} from {organisation}"
    if approval.kind == "payment_reminder":
        numbers = approval.payload["invoices"]
        return f"Invoice {numbers[0]} from {organisation}" if len(numbers) == 1 \
            else f"{len(numbers)} invoices from {organisation}"
    if approval.kind == "supplier_query":
        return f"Question about a bill, from {organisation}"
    if approval.kind == "delivery_chase":
        return f"Late delivery of order {approval.payload['number']} for {organisation}"
    return f"Your message to {organisation}"


def send_email(db: Session, user: User, approval_id: int, to: str | None) -> Approval:
    """Email it now. The row stays locked meanwhile, so two clicks can't send it twice."""
    approval = _open(db, user, approval_id)
    kind, organisation = KINDS[approval.kind], user.organisation
    if approval.status != "approved" or not kind.send:
        raise _conflict("Only something approved and not yet sent can be emailed.")
    to = to or approval.payload.get("to")
    if not to:
        raise AppError(422, "invalid_input", "There is no email address on record. Enter one.")
    kind.recheck(db, user, approval)
    how = email_service.send(db, organisation, user, to, email_subject(approval, organisation.name),
                             approval.payload["body"])
    test = how.mode == "test"
    # A real customer hasn't heard from us after a test, so a real record doesn't move on.
    if not test or organisation.is_demo:
        approval.payload = {**approval.payload, "to": to}
        kind.send(db, user, approval)
        approval.status = "done"
    summary = f"{user.full_name} emailed “{approval.title}” to {to}" if not test else \
        f"{user.full_name} sent a test of “{approval.title}” to the test address"
    audit_service.record(db, user.organisation_id, email_service.TESTED if test else email_service.SENT,
                         summary, actor=user, details={"approval_id": approval.id})
    db.flush()
    return approval
