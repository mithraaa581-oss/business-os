"""Looks for money about to leave by mistake or by deception. It finds signs; a person decides."""

import re
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from statistics import median
from typing import Annotated

from pydantic import Field
from sqlalchemy import func, select

from app.agents.base_agent import (
    BaseAgent, Context, Draft, Figure, Inputs, Proposal, Recommendation, Result, capability, count,
    make_table, ui,
)
from app.core.permissions import FINANCE_VIEW
from app.database.models import Invoice, PurchaseOrder, Supplier
from app.services.alert_service import DUPLICATE_HISTORY_DAYS, find_duplicate_bills, paid_by_invoice

MAX_DRAFTS = 10
UNUSUAL_MULTIPLE, UNUSUAL_MIN_HISTORY = 2, 3
ORDER_LOOKBACK_DAYS = 180
# Anyone can open an account here, so the whole address has to match.
PUBLIC_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com",
               "icloud.com", "aol.com", "proton.me", "protonmail.com"}

DETAILS = r"(?:bank(?:ing)?|account|payment|remittance|iban|sort code)\s+(?:details?|account|information|number)"
CHANGED = r"(?:new|changed?|changing|updated?|different|revised|switched)"
WARNING_SIGNS = [
    ("High", "Asks you to use new or changed bank details",
     rf"\b{CHANGED}\b[^.\n]{{0,40}}\b{DETAILS}|\b{DETAILS}\b[^.\n]{{0,40}}\b{CHANGED}\b"),
    ("High", "Asks for gift cards, cryptocurrency or a money-transfer service",
     r"\b(?:gift ?cards?|bitcoin|crypto(?:currency)?|usdt|western union|moneygram)\b"),
    ("High", "Asks you to keep it quiet or not to call",
     r"\b(?:do not|don['’]t|please avoid|cannot|can['’]t)\s+(?:call|phone|tell|discuss|mention|talk)\b"
     r"|\bkeep this (?:confidential|private|between us)\b"),
    ("Medium", "Puts you under time pressure",
     r"\b(?:urgent(?:ly)?|immediately|right away|final (?:notice|warning)|within (?:\d+|a few) hours?"
     r"|(?:legal|court) action)\b"),
]


class PaymentRequest(Inputs):
    text: Annotated[str, Field(
        title="Email or invoice text", min_length=10, max_length=20_000,
        json_schema_extra=ui(
            widget="textarea", private=True,
            hint="Paste the whole message, including the sender's address. It is not stored.",
        ),
    )]


def _similar(first: str, second: str) -> bool:
    return SequenceMatcher(None, first, second).ratio() >= 0.8


class RiskAgent(BaseAgent):
    key = "risk"

    @capability("Find duplicate bills", "Finds supplier bills that look like one you already have, "
                "and prepares a question to the supplier.", permissions=(FINANCE_VIEW,),
                proposes=True)
    def duplicate_bills(self, ctx: Context, _: Inputs) -> Result:
        pairs = find_duplicate_bills(ctx.db, ctx.org_id, ctx.today)
        currency = ctx.organisation.currency
        rows, drafts, proposals = [], [], []
        for pair in pairs:
            rows.append({
                "supplier": pair.supplier, "number": pair.later.number, "first": pair.earlier.number,
                "total": pair.later.total, "reason": pair.reason, "paid": pair.later_paid,
                "status": "Not paid yet" if not pair.later_paid else "Payment recorded",
            })
        for pair, row in list(zip(pairs, rows))[:MAX_DRAFTS]:
            request = (
                "Please confirm whether this is a separate charge. We will hold the second invoice "
                "until we hear from you." if not pair.later_paid else
                "We have recorded a payment against both. Please confirm whether this is a separate "
                "charge. If it isn't, please arrange a refund or credit note."
            )
            body = (
                f"Hello,\n\nWe have two invoices from you that look the same:\n\n"
                + "\n".join(
                    f"- {i.number}: {currency} {i.total:,.2f}, issued {i.issued_on:%d %B %Y}"
                    for i in (pair.earlier, pair.later))
                + f"\n\n{request}\n\nKind regards,\n{ctx.user.full_name}\n{ctx.organisation.name}"
            )
            title = f"Ask {pair.supplier} about {pair.later.number}, a possible duplicate"
            drafts.append(Draft(title=title, body=body))
            proposals.append(Proposal(
                kind="supplier_query", subject=f"supplier_query:{pair.later.id}", title=title,
                data={
                    "to": pair.email, "invoice_id": pair.later.id, "body": body,
                    "facts": [["Supplier", pair.supplier],
                              ["Amount in question", f"{currency} {pair.later.total:,.2f}"],
                              ["Looks like", pair.earlier.number], ["Why", pair.reason]],
                },
            ))
        waiting = sum((p.later.total - p.later_paid for p in pairs
                       if p.later_paid < p.later.total), Decimal(0))
        checked = ctx.db.scalar(select(func.count()).select_from(Invoice).where(
            Invoice.organisation_id == ctx.org_id, Invoice.direction == "payable",
            Invoice.status == "issued",
            Invoice.issued_on >= ctx.today - timedelta(days=DUPLICATE_HISTORY_DAYS)))
        return Result(
            summary=(
                f"{count(len(pairs), 'supplier bill looks', 'supplier bills look')} like a duplicate."
                if pairs else "No duplicate supplier bills found." if checked
                else "There are no recent supplier bills to check."
            ),
            figures=[
                Figure(label="Possible duplicates", value=len(pairs), format="number"),
                Figure(label="Not paid yet, worth holding", value=waiting, format="money"),
            ],
            tables=[make_table("Possible duplicates", [
                ("supplier", "Supplier"), ("number", "Bill to check"), ("first", "Looks like"),
                ("total", "Amount", "money"), ("reason", "Why"), ("status", "Status"),
            ], rows)] if rows else [],
            drafts=drafts, proposals=proposals,
            recommendations=[Recommendation(
                text="Hold these bills until the supplier confirms they are separate charges.",
                needs_approval=True,
            )] if pairs else [],
            notes=["A match is a reason to ask, not proof of a mistake or fraud. Bills for the same "
                   "amount a week or more apart are treated as regular orders."],
            sources={"Supplier bills": checked},
        )

    @capability("Check a payment request", "Checks a pasted email or invoice for common signs of "
                "payment fraud, such as changed bank details or a sender you don't know.",
                inputs=PaymentRequest, permissions=(FINANCE_VIEW,))
    def check_request(self, ctx: Context, inputs: PaymentRequest) -> Result:
        text = inputs.text.lower()
        signs = [{"level": level, "sign": sign} for level, sign, pattern in WARNING_SIGNS
                 if re.search(pattern, text)]
        suppliers = ctx.db.scalars(
            select(Supplier).where(Supplier.organisation_id == ctx.org_id).order_by(Supplier.id)
        ).all()
        named = [s for s in suppliers if re.search(rf"(?<!\w){re.escape(s.name.lower())}(?!\w)", text)]
        if not named:
            signs.append({"level": "Medium", "sign": "Names no supplier you have on record"})

        senders = re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)
        for supplier in named:
            known = (supplier.email or "").strip().lower()
            whole = known.rpartition("@")[2] in PUBLIC_MAIL
            used = {s if whole else s.rpartition("@")[2] for s in senders}
            known = known if whole else known.rpartition("@")[2]
            if known and used and known not in used:
                close = any(_similar(known, other) for other in used)
                signs.append({"level": "High", "sign": (
                    f"The email address imitates the one on record for {supplier.name}" if close
                    else f"The email address isn't the one on record for {supplier.name}")})

        # Only bills from a supplier the message names, so a common number can't mislead.
        paid = paid_by_invoice(ctx.org_id)
        for number, total, received in ctx.db.execute(
            select(Invoice.number, Invoice.total, func.coalesce(paid.c.paid, 0))
            .outerjoin(paid, paid.c.invoice_id == Invoice.id)
            .where(Invoice.organisation_id == ctx.org_id, Invoice.direction == "payable",
                   Invoice.status == "issued", Invoice.supplier_id.in_([s.id for s in named]))
            .order_by(Invoice.number)
        ):
            if received >= total and re.search(rf"(?<![\w-]){re.escape(number.lower())}(?![\w-])", text):
                signs.append({"level": "High", "sign": f"Invoice {number} is already paid in full"})

        signs.sort(key=lambda s: s["level"] != "High")
        high = sum(s["level"] == "High" for s in signs)
        contact = (f"Call {named[0].name} on a number you already had, not one from this message."
                   if named else "Confirm who sent this before you do anything else.")
        return Result(
            summary=(
                f"Don't pay yet: {count(high, 'serious warning sign')} found." if high
                else f"Check before you pay: {count(len(signs), 'warning sign')} found." if signs
                else "No common warning signs found. That doesn't prove it is genuine."
            ),
            figures=[
                Figure(label="Serious signs", value=high, format="number"),
                Figure(label="Signs in all", value=len(signs), format="number"),
                Figure(label="Supplier named", value=", ".join(s.name for s in named) or None),
            ],
            tables=[make_table("Warning signs", [("level", "Level"), ("sign", "What was found")],
                               signs)] if signs else [],
            recommendations=[Recommendation(text=contact)] if signs else [],
            notes=["This looks for known patterns in the words, so it can miss a careful fake and "
                   "can flag a genuine message. Always confirm new bank details by phone."],
            sources={"Suppliers": len(suppliers)},
        )

    @capability("Find unusual bills", "Finds recent supplier bills far above that supplier's usual "
                "amount, or with no order on record.", permissions=(FINANCE_VIEW,))
    def unusual_bills(self, ctx: Context, _: Inputs) -> Result:
        bills = ctx.db.execute(
            select(Invoice, Supplier.name).join(Supplier, Supplier.id == Invoice.supplier_id)
            .where(Invoice.organisation_id == ctx.org_id, Invoice.direction == "payable",
                   Invoice.status == "issued")
            .order_by(Invoice.issued_on, Invoice.id)
        ).all()
        ordered = defaultdict(list)
        for supplier_id, day in ctx.db.execute(
            select(PurchaseOrder.supplier_id, PurchaseOrder.ordered_on).where(
                PurchaseOrder.organisation_id == ctx.org_id, PurchaseOrder.ordered_on.is_not(None),
                PurchaseOrder.status.in_(("ordered", "received")))
        ):
            ordered[supplier_id].append(day)
        since = ctx.today - timedelta(days=DUPLICATE_HISTORY_DAYS)
        earlier: dict[int, list[Decimal]] = defaultdict(list)
        rows, checked = [], 0
        for bill, supplier in bills:
            history = earlier[bill.supplier_id]
            typical = median(history) if len(history) >= UNUSUAL_MIN_HISTORY else None
            history.append(bill.total)
            if bill.issued_on < since:
                continue
            checked += 1
            reasons = []
            if typical and bill.total >= typical * UNUSUAL_MULTIPLE:
                reasons.append(f"{bill.total / typical:.1f} times the usual bill")
            if ordered and not any(
                bill.issued_on - timedelta(days=ORDER_LOOKBACK_DAYS) <= day <= bill.issued_on
                for day in ordered[bill.supplier_id]
            ):
                reasons.append("No earlier order on record")
            if reasons:
                rows.append({"supplier": supplier, "number": bill.number, "issued": bill.issued_on,
                             "total": bill.total, "typical": typical, "reason": ". ".join(reasons)})
        rows.reverse()
        return Result(
            summary=(
                f"{count(len(rows), 'supplier bill')} to check." if rows
                else "No supplier bills stand out." if checked
                else "There are no recent supplier bills to check."
            ),
            tables=[make_table("Bills to check", [
                ("supplier", "Supplier"), ("number", "Bill"), ("issued", "Issued", "date"),
                ("total", "Amount", "money"), ("typical", "Usual (median)", "money"),
                ("reason", "Why"),
            ], rows)] if rows else [],
            recommendations=[Recommendation(
                text="Ask whoever placed the order to confirm each bill before it is paid."
            )] if rows else [],
            notes=[f"A usual amount needs at least {UNUSUAL_MIN_HISTORY} earlier bills from the same "
                   "supplier. Orders are only checked if you record purchase orders here."],
            sources={"Supplier bills": checked,
                     "Purchase orders": sum(len(found) for found in ordered.values())},
        )

    @capability("Full risk check", "Runs its own bill checks, then asks Finance, Business "
                "Intelligence and Administration what looks wrong in their records.",
                permissions=(FINANCE_VIEW,),
                asks=("finance.reconcile", "business_intelligence.unusual",
                      "administration.find_duplicates"))
    def risk_check(self, ctx: Context, _: Inputs) -> Result:
        answers = [
            ("Duplicate bills", self.info.name, self.duplicate_bills(ctx, Inputs())),
            ("Unusual bills", self.info.name, self.unusual_bills(ctx, Inputs())),
            ("Payments and invoices that don't agree", "Finance & Payment",
             ctx.ask("finance.reconcile")),
            ("Unusual expenses", "Business Intelligence", ctx.ask("business_intelligence.unusual")),
            ("Duplicate suppliers and customers", "Administration & Operations",
             ctx.ask("administration.find_duplicates")),
        ]
        rows = [
            {"check": check, "agent": agent, "result": answer.summary,
             "found": len(answer.tables[0].rows) if answer.tables else 0}
            for check, agent, answer in answers if answer
        ]
        found = sum(row["found"] for row in rows)
        return Result(
            summary=f"{count(found, 'thing')} to check across {count(len(rows), 'risk check')}."
            if found else f"Nothing stood out in {count(len(rows), 'risk check')}.",
            figures=[Figure(label="Things to check", value=found, format="number")],
            tables=[make_table("Checks", [
                ("check", "Check"), ("agent", "Done by"), ("found", "Found", "number"),
                ("result", "Result"),
            ], rows, totals={"found": found})],
            recommendations=[Recommendation(
                text="Start with duplicate bills: holding one before it is paid costs nothing."
            )] if rows[0]["found"] else [],
        )
