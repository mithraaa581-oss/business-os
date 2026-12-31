import re
from collections import defaultdict
from decimal import Decimal
from typing import Annotated, Any

from pydantic import Field
from sqlalchemy import func, select

from app.agents.base_agent import (
    BaseAgent, Context, Draft, Figure, Inputs, Proposal, Recommendation, Result, capability, count,
    FormInputs, bad_input, make_table, ui,
)
from app.agents.inventory import round_to
from app.core.errors import AppError
from app.database.models import Complaint, Customer, SalesOrder, SupportTicket
from app.services.alert_service import COMPLAINT_TARGET_DAYS, days

MAX_REPLIES = 10


class SolvedInputs(FormInputs):
    complaint_id: Annotated[int, Field(title="Complaint", json_schema_extra=ui(options_from="complaints"))]
    satisfaction: Annotated[int | None, Field(
        title="How happy were they? (optional)", ge=1, le=5, json_schema_extra=ui(
            widget="select", hint="Only if the customer told you", options=[
                {"value": str(n), "label": label} for n, label in enumerate(
                    ("1, very unhappy", "2", "3", "4", "5, very happy"), start=1)]))] = None


# Matched as whole words or word beginnings, so "deliver" covers "delivery" and "delivered".
# When topics tie, the first one listed wins: what is wrong matters more than how it came.
CATEGORY_WORDS = {
    "Product": ["broken", "damaged", "faulty", "expired", "best-before", "quality", "stale",
                "wrong item", "leak", "mould"],
    "Billing": ["invoice", "charge", "refund", "payment", "paid", "price", "statement", "bill"],
    "Service": ["rude", "no reply", "ignored", "phone", "support", "unhelpful"],
    "Delivery": ["deliver", "late", "arriv", "missing", "shipment", "courier", "waiting",
                 "incomplete", "tracking"],
}
URGENT_WORDS = ["urgent", "immediately", "asap", "right away", "unsafe", "allerg", "ill", "sick", "injur", "legal",
                "solicitor", "lawyer", "cancel", "third time", "again", "still no", "unacceptable"]


class Message(Inputs):
    message: Annotated[str, Field(
        title="Customer's message", min_length=5, max_length=5000,
        json_schema_extra=ui(widget="textarea", private=True, hint="Read once and not stored."),
    )]


class NewComplaint(Inputs):
    customer_id: Annotated[int, Field(
        title="Customer", json_schema_extra=ui(options_from="customers"),
    )]
    subject: Annotated[str, Field(title="Subject", min_length=3, max_length=200)]
    message: Annotated[str, Field(
        title="What happened", min_length=5, max_length=5000,
        json_schema_extra=ui(widget="textarea", private=True,
                             hint="Stored with the complaint. Mention the order number if there is one."),
    )]


def matches(text: str, words: list[str]) -> list[str]:
    # Very short words must match exactly: "ill" should not match "illustrated".
    return [w for w in words
            if re.search(rf"\b{re.escape(w)}" + (r"\b" if len(w) < 5 else ""), text, re.IGNORECASE)]


def classify(text: str) -> tuple[str, str, list[str]]:
    """Category, priority and the words that decided them."""
    found = {category: matches(text, words) for category, words in CATEGORY_WORDS.items()}
    category = max(found, key=lambda c: len(found[c]))
    urgent = matches(text, URGENT_WORDS)
    if not found[category]:
        return "Other", "high" if urgent else "normal", urgent
    return category, "high" if urgent else "normal", [*found[category], *urgent]


def mentioned_order(ctx: Context, text: str) -> tuple[SalesOrder, str] | None:
    tokens = {t.upper() for t in re.findall(r"[A-Za-z0-9]+(?:[-/][A-Za-z0-9]+)+|\d{3,}", text)}
    if not tokens:
        return None
    return ctx.db.execute(
        select(SalesOrder, Customer.name).join(Customer, Customer.id == SalesOrder.customer_id)
        .where(SalesOrder.organisation_id == ctx.org_id, func.upper(SalesOrder.number).in_(tokens))
        .order_by(SalesOrder.id).limit(1)
    ).first()


def order_state(order: SalesOrder) -> str:
    """A paragraph for a letter, from the order record."""
    text = f"Our records show order {order.number} as {order.status}"
    if order.status == "delivered" and order.delivered_on:
        text += f" on {order.delivered_on:%d %B %Y}"
    elif order.status in ("placed", "shipped") and order.promised_on:
        text += f", with delivery promised by {order.promised_on:%d %B %Y}"
    return f"{text}.\n\n"


class CustomerServiceAgent(BaseAgent):
    key = "customer_service"

    @capability("Classify a message", "Sorts a customer's message by topic and urgency, finds the "
                "order it mentions and drafts a reply.", inputs=Message)
    def classify_message(self, ctx: Context, inputs: Message) -> Result:
        category, priority, words = classify(inputs.message)
        match = mentioned_order(ctx, inputs.message)
        figures = [
            Figure(label="Topic", value=category, basis="estimate"),
            Figure(label="Priority", value=priority.capitalize(), basis="estimate"),
            Figure(label="Words that decided it", value=", ".join(words) or "None", basis="estimate"),
        ]
        status = ""
        if match:
            order, customer = match
            figures += [
                Figure(label="Order", value=order.number), Figure(label="Customer", value=customer),
                Figure(label="Order status", value=order.status.capitalize()),
                Figure(label="Promised", value=order.promised_on, format="date"),
            ]
            status = order_state(order)
        ask = "" if match else "Please send us your order number so we can look into this.\n\n"
        return Result(
            summary=f"{category} message, {priority} priority."
                    + (" The order it mentions is on record." if match else ""),
            figures=figures,
            drafts=[Draft(title="Reply", body=(
                "Hello,\n\nThank you for telling us about this, and we're sorry for the trouble.\n\n"
                f"{status}{ask}We will come back to you within {COMPLAINT_TARGET_DAYS} days with "
                f"an answer.\n\nKind regards,\n{ctx.user.full_name}\n{ctx.organisation.name}"
            ))],
            recommendations=[Recommendation(
                text="Read the draft against the message before sending it.", needs_approval=True,
            )],
            notes=["Topic and priority come from word matching, so check them. Nothing was sent or "
                   "saved; use Log a complaint to keep a record."],
        )

    @capability("Log a complaint", "Records a complaint with its topic and priority, and opens a "
                "support ticket for it.", inputs=NewComplaint)
    def log_complaint(self, ctx: Context, inputs: NewComplaint) -> Result:
        customer = ctx.db.scalar(select(Customer).where(
            Customer.organisation_id == ctx.org_id, Customer.id == inputs.customer_id,
        ))
        if not customer:
            raise AppError(422, "invalid_input", "Some fields need attention.",
                           {"customer_id": "Choose a customer from the list"})
        category, priority, _ = classify(f"{inputs.subject} {inputs.message}")
        match = mentioned_order(ctx, f"{inputs.subject} {inputs.message}")
        order = match[0] if match and match[0].customer_id == customer.id else None
        complaint = Complaint(
            organisation_id=ctx.org_id, reference=self._next(ctx, Complaint, "CMP"),
            customer_id=customer.id, sales_order_id=order.id if order else None,
            category=category, subject=inputs.subject, body=inputs.message, priority=priority,
            status="open", opened_on=ctx.today,
        )
        ctx.db.add(complaint)
        ctx.db.flush()
        ticket = SupportTicket(
            organisation_id=ctx.org_id, reference=self._next(ctx, SupportTicket, "TKT"),
            customer_id=customer.id, complaint_id=complaint.id, subject=inputs.subject,
            status="open",
        )
        ctx.db.add(ticket)
        ctx.db.flush()
        return Result(
            summary=f"Complaint {complaint.reference} is open for {customer.name}, with ticket "
                    f"{ticket.reference}.",
            figures=[
                Figure(label="Topic", value=category, basis="estimate"),
                Figure(label="Priority", value=priority.capitalize(), basis="estimate"),
                Figure(label="Linked order", value=order.number if order else "None"),
            ],
            notes=["Topic and priority come from word matching."],
        )

    def _next(self, ctx: Context, model: Any, prefix: str) -> str:
        numbers = [
            int(ref.rsplit("-", 1)[1])
            for ref in ctx.db.scalars(
                select(model.reference).where(model.organisation_id == ctx.org_id,
                                              model.reference.regexp_match(rf"^{prefix}-\d{{1,9}}$"))
            )
        ]
        return f"{prefix}-{max(numbers, default=100) + 1}"

    @capability("Open complaints", "Lists unresolved complaints, most urgent first, with the "
                "state of the order behind each one.")
    def open_complaints(self, ctx: Context, _: Inputs) -> Result:
        found = ctx.db.execute(
            select(Complaint, Customer.name, SalesOrder.number, SalesOrder.status)
            .join(Customer, Customer.id == Complaint.customer_id)
            .outerjoin(SalesOrder, SalesOrder.id == Complaint.sales_order_id)
            .where(Complaint.organisation_id == ctx.org_id, Complaint.status != "resolved")
        ).all()
        rank = {"high": 0, "normal": 1, "low": 2}
        rows = [
            {"reference": c.reference, "customer": customer, "subject": c.subject,
             "priority": c.priority.capitalize(), "status": c.status.replace("_", " ").capitalize(),
             "age": (ctx.today - c.opened_on).days,
             "order": f"{order}, {state}" if order else None,
             "rank": (0 if c.status == "escalated" else 1) * 3 + rank[c.priority]}
            for c, customer, order, state in found
        ]
        rows.sort(key=lambda r: (r["rank"], -r["age"]))
        late = sum(r["age"] > COMPLAINT_TARGET_DAYS for r in rows)
        return Result(
            summary=(
                f"{count(len(rows), 'complaint')} open, {late} past the "
                f"{COMPLAINT_TARGET_DAYS}-day target." if rows else "No complaints are open."
            ),
            tables=[make_table("Open complaints", [
                ("reference", "Reference"), ("customer", "Customer"), ("subject", "Subject"),
                ("priority", "Priority"), ("status", "Status"), ("age", "Days open", "number"),
                ("order", "Order"),
            ], rows)] if rows else [],
            recommendations=[Recommendation(
                text=f"Reply to {rows[0]['customer']} about {rows[0]['reference']} first."
            )] if rows else [],
            sources={"Open complaints": len(rows)},
        )

    @capability("Draft replies to complaints", "Writes a reply for each complaint that hasn't been "
                "answered, with the state of the order. You review and send them yourself.",
                proposes=True)
    def draft_replies(self, ctx: Context, _: Inputs) -> Result:
        found = ctx.db.execute(
            select(Complaint, Customer, SalesOrder)
            .join(Customer, Customer.id == Complaint.customer_id)
            .outerjoin(SalesOrder, SalesOrder.id == Complaint.sales_order_id)
            .where(Complaint.organisation_id == ctx.org_id,
                   Complaint.status.in_(["open", "escalated"]))
            .order_by(Complaint.status != "escalated", Complaint.opened_on, Complaint.id)
        ).all()
        drafts, proposals = [], []
        for complaint, customer, order in found[:MAX_REPLIES]:
            age = (ctx.today - complaint.opened_on).days
            sorry = " and we're sorry this has taken longer than it should" \
                if age > COMPLAINT_TARGET_DAYS else ""
            body = (
                f"Hello,\n\nThank you for contacting us about “{complaint.subject}” (our reference "
                f"{complaint.reference}). We are looking into it{sorry}.\n\n"
                f"{order_state(order) if order else ''}We will write again as soon as we have an "
                f"answer.\n\nKind regards,\n{ctx.user.full_name}\n{ctx.organisation.name}"
            )
            drafts.append(Draft(title=f"{customer.name}, {complaint.reference}", body=body))
            proposals.append(Proposal(
                kind="complaint_reply", subject=f"complaint_reply:{complaint.id}",
                title=f"Reply to {customer.name} about {complaint.reference}",
                data={"complaint_id": complaint.id, "to": customer.email, "body": body, "facts": [
                    ["Customer", customer.name], ["Complaint", complaint.subject],
                    ["Priority", complaint.priority.capitalize()], ["Open for", days(age)]]},
            ))
        return Result(
            summary=f"Drafted {count(len(drafts), 'reply', 'replies')}. None has been sent." if drafts
                    else "No complaints are waiting for a first reply.",
            drafts=drafts, proposals=proposals,
            recommendations=[Recommendation(
                text="Add what you will do to put it right before you send a reply.",
                needs_approval=True,
            )] if drafts else [],
            notes=["Replies are for complaints that are open or escalated, not those already in "
                   "progress. They promise no refund or date.",
                   *([f"Only the first {MAX_REPLIES} are included."]
                     if len(found) > MAX_REPLIES else [])],
            sources={"Complaints without a reply": len(found)},
        )

    @capability("Satisfaction report", "Summarises customer ratings and how long complaints take "
                "to resolve, by topic.")
    def satisfaction_report(self, ctx: Context, _: Inputs) -> Result:
        ratings = ctx.db.scalars(select(SupportTicket.satisfaction).where(
            SupportTicket.organisation_id == ctx.org_id, SupportTicket.satisfaction.is_not(None),
        )).all()
        grouped = defaultdict(list)
        for c in ctx.db.scalars(select(Complaint).where(Complaint.organisation_id == ctx.org_id)):
            grouped[c.category].append(c)
        rows = []
        for category, group in sorted(grouped.items(), key=lambda g: -len(g[1])):
            taken = [(c.resolved_on - c.opened_on).days for c in group if c.resolved_on]
            rows.append({
                "category": category, "complaints": len(group), "resolved": len(taken),
                "days": round_to(Decimal(sum(taken)) / len(taken), "0.1") if taken else None,
            })
        return Result(
            summary=(
                f"Based on {count(len(ratings), 'rating')} and "
                f"{count(sum(map(len, grouped.values())), 'complaint')}."
                if rows or ratings else "There are no ratings or complaints yet."
            ),
            figures=[Figure(
                label="Average rating out of 5", format="number",
                value=round_to(Decimal(sum(ratings)) / len(ratings), "0.1") if ratings else None,
            )],
            tables=[make_table("Complaints by topic", [
                ("category", "Topic"), ("complaints", "Complaints", "number"),
                ("resolved", "Resolved", "number"), ("days", "Average days to resolve", "number"),
            ], rows)] if rows else [],
            sources={"Rated tickets": len(ratings), "Complaints": sum(map(len, grouped.values()))},
        )

    @capability("Mark a complaint as solved", "Closes a complaint and its ticket once the customer has what "
                "they need, so it stops showing as a warning.", inputs=SolvedInputs)
    def resolve_complaint(self, ctx: Context, inputs: SolvedInputs) -> Result:
        complaint = ctx.db.scalar(select(Complaint).where(
            Complaint.organisation_id == ctx.org_id, Complaint.id == inputs.complaint_id,
            Complaint.status != "resolved").with_for_update())
        if not complaint:
            raise bad_input(complaint_id="Choose an open complaint from the list.")
        complaint.status, complaint.resolved_on = "resolved", ctx.today
        for ticket in ctx.db.scalars(select(SupportTicket).where(
                SupportTicket.organisation_id == ctx.org_id, SupportTicket.complaint_id == complaint.id)):
            ticket.status = "closed"
            ticket.satisfaction = inputs.satisfaction or ticket.satisfaction
        ctx.db.flush()
        return Result(summary=f"{complaint.reference} is solved, after "
                              f"{days((ctx.today - complaint.opened_on).days)}.")
