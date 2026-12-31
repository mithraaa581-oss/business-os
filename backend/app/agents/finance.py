from collections import defaultdict
from datetime import date, timedelta
from calendar import monthrange
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import EmailStr, Field
from sqlalchemy import func, select

from app.agents.base_agent import (
    BaseAgent, Context, Draft, Figure, Inputs, Proposal, Recommendation, Result, capability, count,
    FormInputs, bad_input, make_table, money, share, total, ui,
)
from app.core.permissions import FINANCE_VIEW, RECORDS_IMPORT
from app.database.models import (
    Customer, Expense, Invoice, Payment, SalesOrderLine, Supplier,
)
from app.services.alert_service import days, paid_by_invoice
from app.services.dashboard_service import build_finance, month_start

AGE_BANDS = [(1, 30, "1 to 30 days"), (31, 60, "31 to 60 days"), (61, None, "Over 60 days")]
MAX_DRAFTS = 10


class CashFlowInputs(Inputs):
    days: Annotated[int, Field(
        title="Days ahead", ge=7, le=90, json_schema_extra=ui(hint="Between 7 and 90"),
    )] = 30


Amount = Annotated[Decimal, Field(gt=0, lt=10**10, decimal_places=2)]
TODAY = "Leave empty for today"


class PaymentInputs(FormInputs):
    invoice_id: Annotated[int, Field(title="Invoice or bill", json_schema_extra=ui(
        options_from="open_invoices", hint="Only the ones with something left to pay are listed"))]
    amount: Annotated[Amount | None, Field(title="Amount paid", json_schema_extra=ui(
        widget="number", hint="Leave empty if all of it was paid"))] = None
    paid_on: Annotated[date | None, Field(title="Date paid", json_schema_extra=ui(widget="date", hint=TODAY))] = None
    reference: Annotated[str | None, Field(title="Reference (optional)", max_length=80, json_schema_extra=ui(
        hint="For example, the bank reference"))] = None


class DocumentInputs(FormInputs):
    """What a customer invoice and a supplier bill share."""

    number: Annotated[str, Field(title="Number", min_length=1, max_length=40, json_schema_extra=ui(
        hint="As written on it"))]
    total: Annotated[Amount, Field(title="Total", json_schema_extra=ui(widget="number"))]
    due_on: Annotated[date, Field(title="Due date", json_schema_extra=ui(widget="date"))]
    issued_on: Annotated[date | None, Field(title="Date on it", json_schema_extra=ui(widget="date", hint=TODAY))] = None


class InvoiceInputs(DocumentInputs):
    party_id: Annotated[int | None, Field(title="Customer", json_schema_extra=ui(
        options_from="customers", hint="Or leave empty and name a new one below"))] = None
    new_name: Annotated[str | None, Field(title="New customer’s name", max_length=160)] = None
    new_email: Annotated[EmailStr | None, Field(title="New customer’s email", json_schema_extra=ui(
        hint="Needed to email reminders"))] = None


class BillInputs(DocumentInputs):
    party_id: Annotated[int | None, Field(title="Supplier", json_schema_extra=ui(
        options_from="suppliers", hint="Or leave empty and name a new one below"))] = None
    new_name: Annotated[str | None, Field(title="New supplier’s name", max_length=160)] = None
    new_email: Annotated[EmailStr | None, Field(title="New supplier’s email", json_schema_extra=ui(
        hint="Needed to email orders"))] = None


class ExpenseInputs(FormInputs):
    description: Annotated[str, Field(title="What it was for", min_length=1, max_length=200)]
    category: Annotated[str, Field(title="Category", min_length=1, max_length=60, json_schema_extra=ui(
        hint="For example Rent, Delivery or Utilities. Use the same words each time"))]
    amount: Annotated[Amount, Field(title="Amount", json_schema_extra=ui(widget="number"))]
    incurred_on: Annotated[date | None, Field(title="Date", json_schema_extra=ui(widget="date", hint=TODAY))] = None
    recurring: Annotated[Literal["no", "yes"], Field(title="Does it repeat every month?", json_schema_extra=ui(
        options=[{"value": "no", "label": "No"}, {"value": "yes", "label": "Yes"}]))] = "no"


def open_invoices(ctx: Context, direction: str) -> list[dict]:
    """Issued invoices with a balance, oldest due date first."""
    party = Customer if direction == "receivable" else Supplier
    party_id = Invoice.customer_id if direction == "receivable" else Invoice.supplier_id
    paid = paid_by_invoice(ctx.org_id)
    balance = Invoice.total - func.coalesce(paid.c.paid, 0)
    rows = ctx.db.execute(
        select(Invoice.number, party.id, party.name, party.email, Invoice.total, balance,
               Invoice.due_on)
        .join(party, party.id == party_id)
        .outerjoin(paid, paid.c.invoice_id == Invoice.id)
        .where(
            Invoice.organisation_id == ctx.org_id, Invoice.direction == direction,
            Invoice.status == "issued", balance > 0,
        )
        .order_by(Invoice.due_on, Invoice.number)
    )
    return [
        {"number": number, "party_id": party_id, "party": name, "email": email, "total": amount, "owed": owed,
         "due": due, "late": max(0, (ctx.today - due).days)}
        for number, party_id, name, email, amount, owed, due in rows
    ]


def add_months(day: date, months: int) -> date:
    first = month_start(day, -months)
    return first.replace(day=min(day.day, monthrange(first.year, first.month)[1]))


class FinanceAgent(BaseAgent):
    key = "finance"

    @capability("Overdue payments", "Shows who owes you money past its due date, how late it is "
                "and how much is still unpaid.", permissions=(FINANCE_VIEW,))
    def overdue_payments(self, ctx: Context, _: Inputs) -> Result:
        owed = open_invoices(ctx, "receivable")
        late = [row for row in owed if row["late"]]
        bands = [
            {"band": label, "invoices": len(rows), "owed": total(rows, "owed")}
            for low, high, label in AGE_BANDS
            for rows in [[r for r in late if r["late"] >= low and (not high or r["late"] <= high)]]
        ]
        amount = total(late, "owed")
        return Result(
            summary=(
                f"{count(len(late), 'customer invoice is', 'customer invoices are')} overdue."
                if late else "No customer invoices are overdue."
            ),
            figures=[
                Figure(label="Overdue", value=amount, format="money"),
                Figure(label="Owed in total", value=total(owed, "owed"), format="money"),
                Figure(label="Overdue share", value=share(amount, total(owed, "owed")),
                       format="percent"),
            ],
            tables=[
                make_table("Overdue invoices", [
                    ("party", "Customer"), ("number", "Invoice"), ("due", "Due", "date"),
                    ("late", "Days late", "number"), ("total", "Invoiced", "money"),
                    ("owed", "Still owed", "money"),
                ], late, totals={"owed": amount}, empty="Nothing is overdue."),
                make_table("By age", [
                    ("band", "Days late"), ("invoices", "Invoices", "number"),
                    ("owed", "Still owed", "money"),
                ], bands, totals={"owed": amount}),
            ],
            recommendations=[Recommendation(
                text=f"Start with {late[0]['party']}, whose invoice {late[0]['number']} is "
                     f"{days(late[0]['late'])} late."
            )] if late else [],
            sources={"Open customer invoices": len(owed)},
        )

    @capability("Draft payment reminders", "Writes a reminder for each customer with overdue "
                "invoices. You review and send them yourself.", permissions=(FINANCE_VIEW,),
                proposes=True)
    def draft_reminders(self, ctx: Context, _: Inputs) -> Result:
        customers = defaultdict(list)
        for row in open_invoices(ctx, "receivable"):
            if row["late"]:
                customers[row["party_id"]].append(row)
        # Longest overdue first, because open_invoices is ordered by due date.
        groups = list(customers.values())
        currency = ctx.organisation.currency
        drafts = []
        for rows in groups[:MAX_DRAFTS]:
            lines = "\n".join(
                f"- {r['number']}: {currency} {r['owed']:,.2f}, due {r['due']:%d %B %Y}"
                for r in rows
            )
            several = len(rows) > 1
            drafts.append(Draft(
                title=f"{rows[0]['party']}: {count(len(rows), 'overdue invoice')}",
                body=(
                    f"Hello,\n\nOur records show {'these invoices are' if several else 'this invoice is'} "
                    f"past the due date:\n\n{lines}\n\n"
                    f"Total outstanding: {currency} {total(rows, 'owed'):,.2f}\n\n"
                    "Please let us know when we can expect payment. If you have already paid, send "
                    "us the date and reference so we can update our records.\n\n"
                    f"Kind regards,\n{ctx.user.full_name}\n{ctx.organisation.name}"
                ),
            ))
        return Result(
            summary=(
                f"Drafted {count(len(drafts), 'reminder')}. None has been sent."
                if drafts else "No reminders are needed: nothing is overdue."
            ),
            drafts=drafts,
            proposals=[Proposal(
                kind="payment_reminder", subject=f"payment_reminder:{rows[0]['party_id']}",
                title=f"Remind {rows[0]['party']} about {count(len(rows), 'overdue invoice')}",
                data={
                    "to": rows[0]["email"], "invoices": [r["number"] for r in rows],
                    "facts": [["Customer", rows[0]["party"]],
                              ["Still owed", f"{currency} {total(rows, 'owed'):,.2f}"],
                              ["Longest overdue", days(rows[0]["late"])]],
                    "body": draft.body,
                },
            ) for rows, draft in zip(groups, drafts)],
            recommendations=[Recommendation(
                text="Check each draft against recent bank activity before you send it.",
                needs_approval=True,
            )] if drafts else [],
            notes=[f"Only the {MAX_DRAFTS} longest-overdue customers are included."]
            if len(groups) > MAX_DRAFTS else [],
            sources={"Customers with overdue invoices": len(groups)},
        )

    @capability("Cash-flow forecast", "Projects money in and out over the coming weeks from open "
                "invoices and recurring expenses.",
                inputs=CashFlowInputs, permissions=(FINANCE_VIEW,))
    def cash_flow(self, ctx: Context, inputs: CashFlowInputs) -> Result:
        end = ctx.today + timedelta(days=inputs.days)
        incoming, outgoing = open_invoices(ctx, "receivable"), open_invoices(ctx, "payable")
        overdue_in = total([r for r in incoming if r["due"] < ctx.today], "owed")
        events = [(r["due"], r["owed"], Decimal(0)) for r in incoming if ctx.today <= r["due"] <= end]
        # Overdue supplier invoices are assumed to be paid straight away.
        events += [(max(r["due"], ctx.today), Decimal(0), r["owed"])
                   for r in outgoing if r["due"] <= end]

        latest: dict[str, Expense] = {}
        for expense in ctx.db.scalars(
            select(Expense).where(
                Expense.organisation_id == ctx.org_id, Expense.is_recurring,
                Expense.incurred_on.between(ctx.today - timedelta(days=45), ctx.today),
            ).order_by(Expense.incurred_on)
        ):
            latest[expense.description] = expense
        for expense in latest.values():
            for months in range(1, 5):
                due = add_months(expense.incurred_on, months)
                if ctx.today < due <= end:
                    events.append((due, Decimal(0), expense.amount))

        weeks = []
        start = ctx.today
        while start <= end:
            stop = min(start + timedelta(days=6), end)
            inside = [e for e in events if start <= e[0] <= stop]
            money_in = sum((e[1] for e in inside), Decimal(0))
            money_out = sum((e[2] for e in inside), Decimal(0))
            weeks.append({"from": start, "in": money_in, "out": money_out,
                          "net": money_in - money_out})
            start = stop + timedelta(days=1)
        net = total(weeks, "net")
        return Result(
            summary=f"{'More money is due in than out' if net > 0 else 'More money is due out than in' if net < 0 else 'Money due in and out is equal'} "
                    f"over the next {inputs.days} days.",
            figures=[
                Figure(label="Expected in", value=total(weeks, "in"), format="money",
                       basis="forecast"),
                Figure(label="Expected out", value=total(weeks, "out"), format="money",
                       basis="forecast"),
                Figure(label="Net movement", value=net, format="money", basis="forecast"),
                Figure(label="Overdue, not counted", value=overdue_in, format="money"),
            ],
            tables=[make_table("Week by week", [
                ("from", "Week from", "date"), ("in", "In", "money"), ("out", "Out", "money"),
                ("net", "Net", "money"),
            ], weeks, basis="forecast",
                totals={key: total(weeks, key) for key in ("in", "out", "net")})],
            notes=[
                "Assumes invoices are paid on their due dates and each recurring expense repeats "
                "monthly at its last amount.",
                "Salaries, new sales and your bank balance are not included.",
            ],
            sources={"Open customer invoices": len(incoming),
                     "Open supplier invoices": len(outgoing), "Recurring expenses": len(latest)},
        )

    @capability("Reconcile records", "Looks for overpayments, repeated payments, payments on "
                "cancelled invoices and invoices that differ from their orders.",
                permissions=(FINANCE_VIEW,))
    def reconcile(self, ctx: Context, _: Inputs) -> Result:
        paid = paid_by_invoice(ctx.org_id)
        invoices = ctx.db.execute(
            select(Invoice.number, Invoice.total, Invoice.status, func.coalesce(paid.c.paid, 0),
                   Invoice.sales_order_id)
            .outerjoin(paid, paid.c.invoice_id == Invoice.id)
            .where(Invoice.organisation_id == ctx.org_id).order_by(Invoice.number)
        ).all()
        order_totals = dict(ctx.db.execute(
            select(SalesOrderLine.order_id,
                   func.sum(SalesOrderLine.quantity * SalesOrderLine.unit_price))
            .where(SalesOrderLine.organisation_id == ctx.org_id)
            .group_by(SalesOrderLine.order_id)
        ).all())
        rows = []
        for number, amount, status, received, order_id in invoices:
            if status == "issued" and received > amount:
                rows.append({"number": number, "problem": "Paid more than invoiced",
                             "expected": amount, "found": received})
            if status != "issued" and received:
                rows.append({"number": number, "problem": f"Payment on a {status} invoice",
                             "expected": Decimal(0), "found": received})
            if status == "issued" and order_id in order_totals:
                ordered = money(order_totals[order_id])
                if ordered != amount:
                    rows.append({"number": number, "problem": "Differs from its order",
                                 "expected": ordered, "found": amount})
        repeated = ctx.db.execute(
            select(Invoice.number, Payment.amount, func.count())
            .join(Invoice, Invoice.id == Payment.invoice_id)
            .where(Payment.organisation_id == ctx.org_id)
            .group_by(Invoice.number, Payment.invoice_id, Payment.amount, Payment.paid_on)
            .having(func.count() > 1)
        )
        rows += [
            {"number": number, "problem": "Same payment recorded more than once",
             "expected": amount, "found": amount * times}
            for number, amount, times in repeated
        ]
        for row in rows:
            row["difference"] = row["found"] - row["expected"]
        payments = ctx.db.scalar(
            select(func.count()).select_from(Payment).where(Payment.organisation_id == ctx.org_id)
        )
        return Result(
            summary=(
                f"{count(len(rows), 'discrepancy', 'discrepancies')} found." if rows
                else "No discrepancies found." if invoices else "There are no invoices to check yet."
            ),
            tables=[make_table("Discrepancies", [
                ("number", "Invoice"), ("problem", "Problem"), ("expected", "Expected", "money"),
                ("found", "Found", "money"), ("difference", "Difference", "money"),
            ], rows)] if rows else [],
            recommendations=[Recommendation(
                text="Check these against the bank statement before correcting any record."
            )] if rows else [],
            sources={"Invoices": len(invoices), "Payments": payments},
        )

    @capability("Expense summary", "Compares this month's expenses with the same days of last "
                "month, by category.", permissions=(FINANCE_VIEW,))
    def expense_summary(self, ctx: Context, _: Inputs) -> Result:
        comparison = build_finance(ctx.db, ctx.org_id, ctx.today).expenses
        rows = [
            {"category": c.category, "current": c.current, "previous": c.previous,
             "change": c.current - c.previous}
            for c in comparison.categories
        ]
        current, previous = total(rows, "current"), total(rows, "previous")
        change = current - previous
        entries = ctx.db.scalar(
            select(func.count()).select_from(Expense).where(
                Expense.organisation_id == ctx.org_id,
                Expense.incurred_on.between(comparison.previous_from, ctx.today),
            )
        )
        direction = "up" if change > 0 else "down"
        return Result(
            summary=(
                "No expenses are recorded for this month or last." if not rows
                else "Expenses match the same days of last month." if not change
                else f"Expenses are {direction} on the same days of last month."
            ),
            figures=[
                Figure(label="This month so far", value=current, format="money"),
                Figure(label="Same days last month", value=previous, format="money"),
                Figure(label="Change", value=change, format="money"),
                Figure(label="Change in percent", value=share(change, previous), format="percent"),
            ],
            tables=[make_table("By category", [
                ("category", "Category"), ("current", "This month", "money"),
                ("previous", "Last month", "money"), ("change", "Change", "money"),
            ], rows, empty="No expenses in this period.",
                totals={"current": current, "previous": previous, "change": change})],
            notes=["Stock purchases are supplier invoices, so they are not included."],
            sources={"Expenses": entries},
        )

    @capability("Supplier balances", "Shows what you owe each supplier and how much of it is "
                "overdue.", permissions=(FINANCE_VIEW,))
    def supplier_balances(self, ctx: Context, _: Inputs) -> Result:
        invoices = open_invoices(ctx, "payable")
        grouped = defaultdict(list)
        for row in invoices:
            grouped[row["party_id"]].append(row)
        rows = sorted((
            {"id": supplier_id, "supplier": group[0]["party"], "invoices": len(group),
             "owed": total(group, "owed"),
             "overdue": total([r for r in group if r["late"]], "owed"), "next_due": group[0]["due"]}
            for supplier_id, group in grouped.items()
        ), key=lambda r: (-r["overdue"], -r["owed"]))
        owed, overdue = total(rows, "owed"), total(rows, "overdue")
        return Result(
            summary=(
                f"You owe {count(len(rows), 'supplier')}." if rows
                else "No supplier invoices are waiting to be paid."
            ),
            figures=[Figure(label="Owed", value=owed, format="money"),
                     Figure(label="Overdue", value=overdue, format="money")],
            tables=[make_table("Balances", [
                ("supplier", "Supplier"), ("invoices", "Open invoices", "number"),
                ("next_due", "Oldest due date", "date"), ("overdue", "Overdue", "money"),
                ("owed", "Owed", "money"),
            ], rows, totals={"owed": owed, "overdue": overdue}, empty="Nothing is owed.")],
            sources={"Open supplier invoices": len(invoices)},
        )

    @capability("Record a payment", "Records money a customer paid you, or you paid a supplier, in full or "
                "in part. The warning clears once nothing is owed.",
                inputs=PaymentInputs, permissions=(RECORDS_IMPORT, FINANCE_VIEW))
    def record_payment(self, ctx: Context, inputs: PaymentInputs) -> Result:
        # Locked, so two people recording one payment can't both count it.
        invoice = ctx.db.scalar(select(Invoice).where(
            Invoice.organisation_id == ctx.org_id, Invoice.id == inputs.invoice_id,
            Invoice.status == "issued").with_for_update())
        if not invoice:
            raise bad_input(invoice_id="Choose an invoice from the list.")
        owed = invoice.total - ctx.db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.organisation_id == ctx.org_id, Payment.invoice_id == invoice.id))
        currency, day = ctx.organisation.currency, inputs.paid_on or ctx.today
        if owed <= 0:
            raise bad_input(invoice_id="This is already paid in full.")
        amount = inputs.amount or owed
        if amount > owed:
            raise bad_input(amount=f"Only {currency} {owed:,.2f} is still owed.")
        if day > ctx.today:
            raise bad_input(paid_on="This date is in the future.")
        ctx.db.add(Payment(organisation_id=ctx.org_id, invoice_id=invoice.id, amount=amount,
                           paid_on=day, reference=inputs.reference))
        ctx.db.flush()
        left, incoming = owed - amount, invoice.direction == "receivable"
        return Result(
            summary=f"Recorded {currency} {amount:,.2f} {'received for' if incoming else 'paid on'} "
                    f"{invoice.number}. " + (f"{currency} {left:,.2f} is still owed." if left
                                             else "It is now paid in full."),
            figures=[Figure(label="This payment", value=amount, format="money"),
                     Figure(label="Still owed", value=left, format="money")],
            notes=["This only keeps the record. No money was moved."],
        )

    @capability("Add a customer invoice", "Records an invoice you sent, so late payment is noticed and "
                "chased. For many, use Import records in Administration.",
                inputs=InvoiceInputs, permissions=(RECORDS_IMPORT, FINANCE_VIEW))
    def add_invoice(self, ctx: Context, inputs: InvoiceInputs) -> Result:
        return self._add_document(ctx, inputs, "receivable", Customer, "customer")

    @capability("Add a supplier bill", "Records a bill you received, so it is paid on time and checked for "
                "being charged twice.",
                inputs=BillInputs, permissions=(RECORDS_IMPORT, FINANCE_VIEW))
    def add_bill(self, ctx: Context, inputs: BillInputs) -> Result:
        return self._add_document(ctx, inputs, "payable", Supplier, "supplier")

    def _add_document(
        self, ctx: Context, inputs: InvoiceInputs | BillInputs, direction: str,
        model: type[Customer] | type[Supplier], who: str,
    ) -> Result:
        issued = inputs.issued_on or ctx.today
        if issued > ctx.today:
            raise bad_input(issued_on="This date is in the future.")
        if inputs.due_on < issued:
            raise bad_input(due_on="This is before the date on it.")
        if ctx.db.scalar(select(Invoice.id).where(
                Invoice.organisation_id == ctx.org_id, Invoice.direction == direction,
                func.lower(Invoice.number) == inputs.number.lower())):
            raise bad_input(number="This number is already on record.")
        mine = model.organisation_id == ctx.org_id
        if bool(inputs.party_id) == bool(inputs.new_name):
            raise bad_input(party_id=f"Choose a {who}, or name a new one below, but not both.")
        if inputs.new_name:
            if ctx.db.scalar(select(model.id).where(mine, func.lower(model.name) == inputs.new_name.lower())):
                raise bad_input(new_name=f"This {who} is already on record. Choose them from the list.")
            party = model(organisation_id=ctx.org_id, name=inputs.new_name, email=inputs.new_email)
            ctx.db.add(party)
            ctx.db.flush()
        else:
            party = ctx.db.scalar(select(model).where(mine, model.id == inputs.party_id))
            if not party:
                raise bad_input(party_id=f"Choose a {who} from the list.")
        link = {f"{who}_id": party.id}
        same = direction == "payable" and ctx.db.scalar(select(Invoice.number).where(
            Invoice.organisation_id == ctx.org_id, Invoice.direction == direction,
            Invoice.supplier_id == party.id, Invoice.total == inputs.total, Invoice.status == "issued",
            Invoice.issued_on >= issued - timedelta(days=60)).limit(1))
        ctx.db.add(Invoice(organisation_id=ctx.org_id, number=inputs.number, direction=direction,
                           status="issued", issued_on=issued, due_on=inputs.due_on, total=inputs.total, **link))
        ctx.db.flush()
        what = "invoice" if direction == "receivable" else "bill"
        return Result(
            summary=f"Added {what} {inputs.number} for {party.name}: {ctx.organisation.currency} "
                    f"{inputs.total:,.2f}, due {inputs.due_on:%d %B %Y}.",
            recommendations=[Recommendation(
                text=f"{party.name} also charged this amount on {same}. Check you aren't being billed twice "
                     "before you pay.")] if same else [],
            notes=[f"{party.name} has no email address on record."] if not party.email else [],
        )

    @capability("Add an expense", "Records a running cost such as rent, fuel or software. Stock you buy to "
                "sell goes in as a supplier bill.",
                inputs=ExpenseInputs, permissions=(RECORDS_IMPORT, FINANCE_VIEW))
    def add_expense(self, ctx: Context, inputs: ExpenseInputs) -> Result:
        day = inputs.incurred_on or ctx.today
        if day > ctx.today:
            raise bad_input(incurred_on="This date is in the future.")
        # Reuse the spelling on record, so "rent" and "Rent" don't become two categories.
        category = ctx.db.scalar(select(Expense.category).where(
            Expense.organisation_id == ctx.org_id,
            func.lower(Expense.category) == inputs.category.lower()).limit(1)) or inputs.category
        ctx.db.add(Expense(organisation_id=ctx.org_id, description=inputs.description, category=category,
                           amount=inputs.amount, incurred_on=day, is_recurring=inputs.recurring == "yes"))
        ctx.db.flush()
        return Result(summary=f"Added {ctx.organisation.currency} {inputs.amount:,.2f} for "
                              f"{inputs.description}, under {category}.")
