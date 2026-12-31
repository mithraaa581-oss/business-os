import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from pydantic import Field
from sqlalchemy import func, select

from app.agents.base_agent import (
    BaseAgent, Context, Figure, Inputs, Recommendation, Result, capability, count, make_table, ui,
)
from app.core.permissions import FINANCE_VIEW, RECORDS_IMPORT
from app.database.models import (
    Customer, Expense, InventoryItem, Invoice, StockMovement, Supplier,
)

MAX_IMPORT_ROWS = 1000
MAX_FOLLOW_UPS = 12
COMPANY_WORDS = {"ltd", "limited", "inc", "llc", "co", "company", "plc", "the", "and"}

# required columns, optional columns
IMPORT_COLUMNS = {
    "customers": (["name"], ["email", "phone", "segment"]),
    "suppliers": (["name"], ["email", "phone", "lead_time_days"]),
    "inventory": (
        ["sku", "name", "unit_cost", "unit_price", "reorder_point", "reorder_quantity"],
        ["on_hand", "supplier"],
    ),
    "expenses": (["description", "category", "amount", "incurred_on"], ["department", "recurring"]),
    "invoices": (["number", "direction", "party", "issued_on", "due_on", "total"], []),
}


class ReadInvoice(Inputs):
    text: Annotated[str, Field(
        title="Invoice text", min_length=10, max_length=20_000,
        json_schema_extra=ui(widget="textarea", private=True,
                             hint="Paste the text of the invoice. It is read once and not stored."),
    )]


class ImportRecords(Inputs):
    kind: Annotated[Literal["customers", "suppliers", "inventory", "expenses", "invoices"], Field(
        title="What the file contains", json_schema_extra=ui(options=[
            {"value": "customers", "label": "Customers"},
            {"value": "suppliers", "label": "Suppliers"},
            {"value": "inventory", "label": "Stock items"},
            {"value": "expenses", "label": "Expenses"},
            {"value": "invoices", "label": "Invoices"},
        ]),
    )]
    csv: Annotated[str, Field(
        title="CSV file", min_length=3, max_length=500_000,
        json_schema_extra=ui(
            widget="csv", private=True,
            columns={k: {"required": r, "optional": o} for k, (r, o) in IMPORT_COLUMNS.items()},
            hint="Nothing is saved unless every row is valid. Dates look like 2026-01-31.",
        ),
    )]


def name_key(name: str) -> str:
    words = re.findall(r"\w+", name.lower())
    return " ".join(w for w in words if w not in COMPANY_WORDS) or name.lower()


def parse_date(text: str) -> date | None:
    text = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", text.strip().replace(",", ""))
    for pattern in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            pass
    return None


class RowError(ValueError):
    pass


class Row:
    """Typed access to one CSV row; raises RowError with a message for the user."""

    def __init__(self, values: dict[str, str]):
        self.values = values

    def text(self, key: str, limit: int, required: bool = True) -> str | None:
        value = self.values.get(key, "")
        if not value:
            if required:
                raise RowError(f"{key} is empty")
            return None
        if len(value) > limit:
            raise RowError(f"{key} is longer than {limit} characters")
        return value

    def number(self, key: str, default: str | None = None, above_zero: bool = False) -> Decimal:
        raw = self.values.get(key, "") or default
        try:
            value = Decimal(str(raw).replace(",", ""))
        except InvalidOperation:
            value = Decimal("NaN")
        if not value.is_finite() or abs(value) >= 10**11:
            raise RowError(f"{key} is not a number")
        if value < 0 or (above_zero and value < Decimal("0.01")):
            raise RowError(f"{key} must be {'more than zero' if above_zero else 'zero or more'}")
        return value

    def day(self, key: str) -> date:
        try:
            return date.fromisoformat(self.values.get(key, ""))
        except ValueError:
            raise RowError(f"{key} is not a date like 2026-01-31") from None


class AdministrationAgent(BaseAgent):
    key = "administration"

    @capability("Supplier directory", "Lists every supplier with contact details, lead time and "
                "the items they supply.")
    def supplier_directory(self, ctx: Context, _: Inputs) -> Result:
        items = dict(ctx.db.execute(
            select(InventoryItem.supplier_id, func.count())
            .where(InventoryItem.organisation_id == ctx.org_id, InventoryItem.is_active)
            .group_by(InventoryItem.supplier_id)
        ).all())
        suppliers = ctx.db.scalars(
            select(Supplier).where(Supplier.organisation_id == ctx.org_id).order_by(Supplier.name)
        ).all()
        rows = [
            {"id": s.id, "supplier": s.name, "email": s.email, "phone": s.phone,
             "lead_time": s.lead_time_days, "items": items.get(s.id, 0)}
            for s in suppliers
        ]
        return Result(
            summary=f"{count(len(rows), 'supplier')} on record.",
            tables=[make_table("Suppliers", [
                ("supplier", "Supplier"), ("email", "Email"), ("phone", "Phone"),
                ("lead_time", "Lead time (days)", "number"), ("items", "Items supplied", "number"),
            ], rows, empty="No suppliers have been added.")],
            sources={"Suppliers": len(rows), "Stock items": sum(items.values())},
        )

    @capability("Find duplicate records", "Compares customers and suppliers by name, email and "
                "phone to find entries that may be the same business.")
    def find_duplicates(self, ctx: Context, _: Inputs) -> Result:
        rows, read = [], {}
        for label, model in (("Customer", Customer), ("Supplier", Supplier)):
            records = ctx.db.scalars(
                select(model).where(model.organisation_id == ctx.org_id).order_by(model.id)
            ).all()
            read[f"{label}s"] = len(records)
            matches: dict[tuple[int, int], list[str]] = defaultdict(list)
            for reason, key in (
                ("name", lambda r: name_key(r.name)),
                ("email", lambda r: (r.email or "").lower()),
                ("phone", lambda r: re.sub(r"\D", "", r.phone or "")),
            ):
                groups = defaultdict(list)
                for record in records:
                    if value := key(record):
                        groups[value].append(record.id)
                for ids in groups.values():
                    for other in ids[1:]:
                        matches[ids[0], other].append(reason)
            names = {r.id: r.name for r in records}
            rows += [
                {"type": label, "first": names[a], "second": names[b],
                 "reason": "Same " + ", ".join(reasons)}
                for (a, b), reasons in matches.items()
            ]
        return Result(
            summary=(
                f"{count(len(rows), 'possible duplicate')} to check."
                if rows else "No duplicates found among customers and suppliers."
            ),
            tables=[make_table("Possible duplicates", [
                ("type", "Record"), ("first", "First entry"), ("second", "Later entry"),
                ("reason", "Why they match"),
            ], rows)] if rows else [],
            recommendations=[Recommendation(
                text="Compare each pair before merging: branches can share an email or phone."
            )] if rows else [],
            sources=read,
        )

    @capability("Check for missing details", "Finds customers, suppliers and stock items that "
                "lack information other agents rely on.")
    def missing_details(self, ctx: Context, _: Inputs) -> Result:
        checks = [
            ("Customer", Customer, Customer.name, [("email", Customer.email),
                                                   ("phone", Customer.phone)]),
            ("Supplier", Supplier, Supplier.name, [("email", Supplier.email),
                                                   ("phone", Supplier.phone),
                                                   ("lead time", Supplier.lead_time_days)]),
            ("Stock item", InventoryItem, InventoryItem.name,
             [("supplier", InventoryItem.supplier_id)]),
        ]
        rows, read = [], {}
        for label, model, name, fields in checks:
            records = ctx.db.execute(
                select(name, *(column for _, column in fields))
                .where(model.organisation_id == ctx.org_id).order_by(name)
            ).all()
            read[f"{label}s"] = len(records)
            for record in records:
                gaps = [f for (f, _), value in zip(fields, record[1:], strict=True)
                        if value in (None, "")]
                if gaps:
                    rows.append({"type": label, "name": record[0],
                                 "missing": ", ".join(gaps).capitalize()})
        checked = sum(read.values())
        return Result(
            summary=(
                f"{len(rows):,} of {count(checked, 'record')} "
                f"{'has' if len(rows) == 1 else 'have'} missing details." if rows
                else f"All {count(checked, 'record')} checked are complete." if checked
                else "There are no records to check yet."
            ),
            tables=[make_table("Incomplete records", [
                ("type", "Record"), ("name", "Name"), ("missing", "Missing"),
            ], rows)] if rows else [],
            sources=read,
        )

    @capability("Read an invoice", "Pulls the number, dates and total out of invoice text and "
                "checks them against your records.",
                inputs=ReadInvoice, permissions=(FINANCE_VIEW,))
    def read_invoice(self, ctx: Context, inputs: ReadInvoice) -> Result:
        def find(pattern: str) -> str | None:
            match = re.search(pattern, inputs.text, re.IGNORECASE | re.MULTILINE)
            return match[1].strip() if match else None

        day = r"(\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th)? [a-z]+,? \d{4}|[a-z]+ \d{1,2},? \d{4})"
        number = find(
            r"\binvoice\s*(?:number|no\.?|#|id)?\s*[:#]?\s*([a-z0-9]*[-/]?\d[\w/-]*)"
        )
        issued = parse_date(find(rf"\b(?:invoice date|date issued|issued(?: on)?|date)\s*:?\s*{day}")
                            or "")
        due = parse_date(find(rf"\b(?:due(?: date| on)?|payable by)\s*:?\s*{day}") or "")
        amount = find(r"^\W*(?:grand total|total due|amount due|balance due|total)\b"
                      r"[^\d\n]*([\d,]+(?:\.\d{1,2})?)\s*$")
        amount = Decimal(amount.replace(",", "")) if amount and amount.strip(",") else None

        parties = [
            name for model in (Supplier, Customer)
            for name in ctx.db.scalars(
                select(model.name).where(model.organisation_id == ctx.org_id)
            )
            if name.lower() in inputs.text.lower()
        ]
        found = {"Invoice number": number, "Issue date": issued, "Due date": due, "Total": amount}
        missing = [label for label, value in found.items() if value is None]
        problems = []
        if issued and due and due < issued:
            problems.append("The due date is before the issue date.")
        if number and ctx.db.scalar(select(Invoice.id).where(
            Invoice.organisation_id == ctx.org_id, func.lower(Invoice.number) == number.lower(),
        ).limit(1)):
            problems.append(f"Invoice {number} is already on record. This may be a duplicate.")
        if not parties:
            problems.append("No customer or supplier on record is named in the text.")
        return Result(
            summary=(
                "All four fields were found." if not missing
                else f"Not found: {', '.join(missing).lower()}. Check the original."
            ),
            figures=[
                Figure(label="Invoice number", value=number, basis="estimate"),
                Figure(label="Issue date", value=issued, format="date", basis="estimate"),
                Figure(label="Due date", value=due, format="date", basis="estimate"),
                Figure(label="Total", value=amount, format="money", basis="estimate"),
                Figure(label="Matched to", value=", ".join(parties) or None),
            ],
            recommendations=[Recommendation(text=p) for p in problems],
            notes=[
                "Fields are found by their labels, so compare them with the original. Dates "
                "written like 03/04/2026 are skipped because the day and month are ambiguous.",
                "Nothing was saved. Use Import records to add the invoice.",
            ],
        )

    @capability("Import records", "Adds customers, suppliers, stock, expenses or invoices from a "
                "spreadsheet saved as CSV.",
                inputs=ImportRecords, permissions=(RECORDS_IMPORT, FINANCE_VIEW))
    def import_records(self, ctx: Context, inputs: ImportRecords) -> Result:
        required, optional = IMPORT_COLUMNS[inputs.kind]
        reader = csv.DictReader(io.StringIO(inputs.csv.lstrip("\ufeff")))
        headers = [(h or "").strip().lower().replace(" ", "_") for h in reader.fieldnames or []]
        reader.fieldnames = headers
        if absent := [c for c in required if c not in headers]:
            return Result(
                summary=f"Nothing was imported. The file lacks: {', '.join(absent)}.",
                recommendations=[Recommendation(
                    text=f"Use these column names in the first line: {', '.join(required)}. "
                         + (f"Optional: {', '.join(optional)}." if optional else ""),
                )],
            )
        try:
            lines = [
                (reader.line_num, {k: (v or "").strip() for k, v in row.items()
                                   if k and isinstance(v, str | None)})
                for row in reader
            ]
        except csv.Error as error:
            return Result(summary=f"Nothing was imported. The file isn't valid CSV: {error}.")
        lines = [(number, values) for number, values in lines if any(values.values())]
        if not lines:
            return Result(summary="Nothing was imported. The file has headings but no rows.")
        if len(lines) > MAX_IMPORT_ROWS:
            return Result(summary=f"Nothing was imported. The file has {len(lines):,} rows; "
                                  f"the limit is {MAX_IMPORT_ROWS:,}. Split it and try again.")

        build = getattr(self, f"_import_{inputs.kind}")(ctx)
        records, problems = [], []
        for number, values in lines:
            try:
                records.append(build(Row(values)))
            except RowError as error:
                problems.append({"line": number, "problem": str(error)})
        if problems:
            return Result(
                summary=f"Nothing was imported. {count(len(problems), 'row')} of {len(lines):,} "
                        f"{'needs' if len(problems) == 1 else 'need'} fixing.",
                tables=[make_table("Rows to fix", [
                    ("line", "Line", "number"), ("problem", "Problem"),
                ], problems)],
                recommendations=[Recommendation(text="Fix these lines and import the file again.")],
            )
        for model, fields, stock in records:
            record = model(organisation_id=ctx.org_id, **fields)
            ctx.db.add(record)
            if stock:
                ctx.db.flush()
                ctx.db.add(StockMovement(
                    organisation_id=ctx.org_id, item_id=record.id, quantity=stock,
                    reason="opening", moved_on=ctx.today,
                ))
        ctx.db.flush()
        label = "stock items" if inputs.kind == "inventory" else inputs.kind
        return Result(
            summary=f"Imported {count(len(records), label.removesuffix('s'), label)}.",
            notes=["Imported records are marked as entered by your team, not as verified."],
        )

    # Each importer returns a function turning a row into (model, fields, opening stock).

    def _existing(self, ctx: Context, column: Any) -> set[str]:
        return {v.lower() for v in ctx.db.scalars(
            select(column).where(column.class_.organisation_id == ctx.org_id)
        )}

    def _unique(self, seen: set[str], value: str, what: str) -> str:
        if value.lower() in seen:
            raise RowError(f"{what} {value} is already on record or repeated in the file")
        seen.add(value.lower())
        return value

    def _import_customers(self, ctx: Context):
        seen = self._existing(ctx, Customer.name)
        return lambda row: (Customer, {
            "name": self._unique(seen, row.text("name", 160), "Customer"),
            "email": row.text("email", 254, False), "phone": row.text("phone", 40, False),
            "segment": row.text("segment", 60, False),
        }, None)

    def _import_suppliers(self, ctx: Context):
        seen = self._existing(ctx, Supplier.name)

        def build(row: Row):
            lead = row.number("lead_time_days", "0") if row.values.get("lead_time_days") else None
            if lead is not None and (lead != int(lead) or lead > 3650):
                raise RowError("lead_time_days must be a whole number of days")
            return Supplier, {
                "name": self._unique(seen, row.text("name", 160), "Supplier"),
                "email": row.text("email", 254, False), "phone": row.text("phone", 40, False),
                "lead_time_days": None if lead is None else int(lead),
            }, None
        return build

    def _import_inventory(self, ctx: Context):
        seen = self._existing(ctx, InventoryItem.sku)
        suppliers = self._by_name(ctx, Supplier)

        def build(row: Row):
            supplier = row.text("supplier", 160, False)
            return InventoryItem, {
                "sku": self._unique(seen, row.text("sku", 60), "SKU"),
                "name": row.text("name", 160),
                "supplier_id": self._lookup(suppliers, supplier, "supplier") if supplier else None,
                "unit_cost": row.number("unit_cost"), "unit_price": row.number("unit_price"),
                "reorder_point": row.number("reorder_point"),
                "reorder_quantity": row.number("reorder_quantity", above_zero=True),
            }, row.number("on_hand", "0")
        return build

    def _import_expenses(self, ctx: Context):
        def build(row: Row):
            recurring = (row.text("recurring", 5, False) or "no").lower()
            if recurring not in ("yes", "no", "true", "false"):
                raise RowError("recurring must be yes or no")
            day = row.day("incurred_on")
            if day > ctx.today:
                raise RowError("incurred_on is in the future")
            return Expense, {
                "description": row.text("description", 200), "category": row.text("category", 60),
                "department": row.text("department", 60, False),
                "amount": row.number("amount", above_zero=True), "incurred_on": day,
                "is_recurring": recurring in ("yes", "true"),
            }, None
        return build

    def _import_invoices(self, ctx: Context):
        seen = {
            f"{direction}:{number.lower()}" for direction, number in ctx.db.execute(
                select(Invoice.direction, Invoice.number)
                .where(Invoice.organisation_id == ctx.org_id)
            )
        }
        parties = {"receivable": self._by_name(ctx, Customer),
                   "payable": self._by_name(ctx, Supplier)}

        def build(row: Row):
            direction = row.text("direction", 12).lower()
            if direction not in parties:
                raise RowError("direction must be receivable (owed to you) or payable (you owe)")
            number = row.text("number", 40)
            if f"{direction}:{number.lower()}" in seen:
                raise RowError(f"Invoice {number} is already on record or repeated in the file")
            seen.add(f"{direction}:{number.lower()}")
            who = "customer" if direction == "receivable" else "supplier"
            issued, due = row.day("issued_on"), row.day("due_on")
            if due < issued:
                raise RowError("due_on is before issued_on")
            return Invoice, {
                "number": number, "direction": direction, "status": "issued",
                f"{who}_id": self._lookup(parties[direction], row.text("party", 160), who),
                "issued_on": issued, "due_on": due, "total": row.number("total", above_zero=True),
            }, None
        return build

    def _by_name(self, ctx: Context, model: Any) -> dict[str, list[int]]:
        found = defaultdict(list)
        for record_id, name in ctx.db.execute(
            select(model.id, model.name).where(model.organisation_id == ctx.org_id)
        ):
            found[name.lower()].append(record_id)
        return found

    def _lookup(self, found: dict[str, list[int]], name: str, what: str) -> int:
        ids = found.get(name.lower(), [])
        if len(ids) != 1:
            raise RowError(
                f"There is no {what} named {name}. Import {what}s first" if not ids
                else f"More than one {what} is named {name}"
            )
        return ids[0]

    @capability("Follow-up list", "Asks Finance, Customer Service, Sales and Compliance what is open, and "
                "puts it in one list with who should act and by when.", permissions=(FINANCE_VIEW,),
                asks=("finance.overdue_payments", "customer_service.open_complaints",
                      "sales_marketing.customer_activity", "compliance.calendar"))
    def follow_ups(self, ctx: Context, _: Inputs) -> Result:
        """Fixed rules decide the order: today, then two days, then the end of the week."""
        rows: list[dict[str, Any]] = []

        def table(target: str) -> list[dict]:
            answer = ctx.ask(target)
            return answer.tables[0].rows if answer and answer.tables else []

        def add(within: int, task: str, department: str, why: str) -> None:
            rows.append({"task": task, "department": department, "why": why,
                         "by": ctx.today + timedelta(days=within)})

        for row in table("customer_service.open_complaints"):
            if row["age"] > 3:
                urgent = row["priority"] == "High" or row["status"] == "Escalated"
                add(0 if urgent else 2, f"Reply to {row['customer']} about {row['reference']}",
                    "Customer service", f"Open for {row['age']} days: {row['subject']}")
        late = defaultdict(list)
        for row in table("finance.overdue_payments"):
            late[row["party"]].append(row)
        for party, invoices in late.items():
            oldest = max(int(r["late"]) for r in invoices)
            add(0 if oldest > 30 else 2, f"Agree a payment date with {party}", "Finance",
                f"{count(len(invoices), 'invoice')} overdue, the oldest by {oldest} days")
        for row in table("compliance.calendar"):
            if row["due"] and date.fromisoformat(str(row["due"])) < ctx.today:
                add(0, f"Complete “{row['requirement']}”", "Compliance", "Past its due date")
        for row in table("sales_marketing.customer_activity"):
            add(4, f"Contact {row['customer']} about their orders", "Sales",
                f"Buying {abs(Decimal(row['change']))}% less than before")
        rows.sort(key=lambda r: r["by"])
        today = sum(r["by"] == ctx.today for r in rows)
        return Result(
            summary=f"{count(len(rows), 'follow-up')} to do, {today} of them today." if rows
                    else "There is nothing to follow up.",
            figures=[Figure(label="To do today", value=today, format="number"),
                     Figure(label="In all", value=len(rows), format="number")],
            tables=[make_table("In order of urgency", [
                ("by", "By", "date"), ("task", "What to do"), ("department", "Who"), ("why", "Why"),
            ], rows[:MAX_FOLLOW_UPS], basis="recommendation")] if rows else [],
            notes=["The dates are suggestions from fixed rules. Nobody has been told yet.",
                   *([f"Only the {MAX_FOLLOW_UPS} most urgent are listed."]
                     if len(rows) > MAX_FOLLOW_UPS else [])] if rows else [],
            sources={"Follow-ups": len(rows)},
        )
