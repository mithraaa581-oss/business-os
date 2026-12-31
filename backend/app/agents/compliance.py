from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import func, select

from app.agents.base_agent import (
    BaseAgent, Context, Inputs, OutputError, Recommendation, Result, capability, count, make_table,
    FormInputs, bad_input, ui,
)
from app.core.permissions import RECORDS_IMPORT
from app.database.models import BusinessDocument, ComplianceDocument, ComplianceRequirement

SOURCE_NOTE = ("Only requirements your organisation has configured are shown, each with its source. "
               "This is not legal advice.")


class CalendarInputs(Inputs):
    days: Annotated[int, Field(
        title="Days ahead", ge=7, le=365, json_schema_extra=ui(hint="Between 7 and 365"),
    )] = 90


class NewRequirement(Inputs):
    title: Annotated[str, Field(title="What has to be done", min_length=1, max_length=200, json_schema_extra=ui(
        hint="For example, Renew the food safety certificate"))]
    due_on: Annotated[date, Field(title="Due date", json_schema_extra=ui(widget="date"))]
    source: Annotated[str, Field(title="Where this rule comes from", min_length=1, max_length=300,
                                 json_schema_extra=ui(hint="For example, a letter from the council or your insurer"))]
    needs_document: Annotated[Literal["yes", "no"], Field(
        title="Do you need a document to prove it?", json_schema_extra=ui(
            options=[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]))] = "yes"


class DoneInputs(FormInputs):
    requirement_id: Annotated[int, Field(title="Requirement", json_schema_extra=ui(options_from="requirements"))]
    document: Annotated[str | None, Field(
        title="Which document proves it?", max_length=200, json_schema_extra=ui(
            hint="Its name or number, and where you keep it. The file itself isn’t uploaded"))] = None
    next_due_on: Annotated[date | None, Field(
        title="Due again on (optional)", json_schema_extra=ui(
            widget="date", hint="Adds the next one, for things that repeat"))] = None


class ComplianceAgent(BaseAgent):
    key = "compliance"

    def validate_output(self, result: Result) -> None:
        super().validate_output(result)
        # Guard rail: a requirement is never shown without where it came from.
        for table in result.tables:
            for row in table.rows:
                if "requirement" in row and not row.get("source"):
                    raise OutputError(f"{table.title}: a requirement has no source")

    def _open(self, ctx: Context) -> list[dict]:
        documents = (
            select(func.count()).select_from(ComplianceDocument)
            .where(ComplianceDocument.requirement_id == ComplianceRequirement.id)
            .scalar_subquery()
        )
        return [
            {"requirement": r.title, "due": r.due_on, "left": (r.due_on - ctx.today).days,
             "document": "On file" if on_file else "Missing" if r.needs_document
             else "Not required", "source": r.source}
            for r, on_file in ctx.db.execute(
                select(ComplianceRequirement, documents)
                .where(ComplianceRequirement.organisation_id == ctx.org_id,
                       ComplianceRequirement.completed_on.is_(None))
                .order_by(ComplianceRequirement.due_on)
            )
        ]

    @capability("Compliance calendar", "Lists overdue and upcoming requirements, whether the "
                "document is on file, and the source of each.", inputs=CalendarInputs)
    def calendar(self, ctx: Context, inputs: CalendarInputs) -> Result:
        end = ctx.today + timedelta(days=inputs.days)
        found = self._open(ctx)
        rows = [r for r in found if r["due"] <= end]
        late = [r for r in rows if r["left"] < 0]
        return Result(
            summary=(
                f"{len(late)} overdue and {len(rows) - len(late)} due in the next "
                f"{inputs.days} days." if rows
                else f"Nothing is due in the next {inputs.days} days."
            ),
            tables=[make_table("Requirements", [
                ("requirement", "Requirement"), ("due", "Due", "date"),
                ("left", "Days left", "number"), ("document", "Document"), ("source", "Source"),
            ], rows)] if rows else [],
            recommendations=[Recommendation(text=f"Complete {r['requirement']} first.")
                             for r in late[:1]],
            notes=[SOURCE_NOTE], sources={"Open requirements": len(found)},
        )

    @capability("Missing documents", "Finds open requirements that need a document and have none "
                "on file.")
    def missing_documents(self, ctx: Context, _: Inputs) -> Result:
        found = self._open(ctx)
        rows = [r for r in found if r["document"] == "Missing"]
        on_file = ctx.db.scalar(select(func.count()).select_from(BusinessDocument).where(
            BusinessDocument.organisation_id == ctx.org_id))
        return Result(
            summary=(
                f"{count(len(rows), 'requirement')} "
                f"{'has' if len(rows) == 1 else 'have'} no document on file." if rows
                else "Every open requirement has the document it needs." if found
                else "No open requirements are configured."
            ),
            tables=[make_table("No document on file", [
                ("requirement", "Requirement"), ("due", "Due", "date"),
                ("left", "Days left", "number"), ("source", "Source"),
            ], rows)] if rows else [],
            notes=[SOURCE_NOTE],
            sources={"Open requirements": len(found), "Documents": on_file},
        )

    @capability("Add a deadline", "Records something you must do by a date, so you are warned in time.",
                inputs=NewRequirement, permissions=(RECORDS_IMPORT,))
    def add_requirement(self, ctx: Context, inputs: NewRequirement) -> Result:
        ctx.db.add(ComplianceRequirement(
            organisation_id=ctx.org_id, title=inputs.title, due_on=inputs.due_on, source=inputs.source,
            needs_document=inputs.needs_document == "yes"))
        ctx.db.flush()
        return Result(summary=f"Added {inputs.title}, due {inputs.due_on:%d %B %Y}.")

    @capability("Mark a deadline as done", "Closes a requirement, notes the document that proves it, and can "
                "add the next one.", inputs=DoneInputs, permissions=(RECORDS_IMPORT,))
    def complete_requirement(self, ctx: Context, inputs: DoneInputs) -> Result:
        found = ctx.db.scalar(select(ComplianceRequirement).where(
            ComplianceRequirement.organisation_id == ctx.org_id,
            ComplianceRequirement.id == inputs.requirement_id,
            ComplianceRequirement.completed_on.is_(None)).with_for_update())
        if not found:
            raise bad_input(requirement_id="Choose an open requirement from the list.")
        if inputs.next_due_on and inputs.next_due_on <= max(ctx.today, found.due_on):
            raise bad_input(next_due_on="Choose a date after this one was due, and after today.")
        on_file = ctx.db.scalar(select(ComplianceDocument.id).where(
            ComplianceDocument.organisation_id == ctx.org_id,
            ComplianceDocument.requirement_id == found.id).limit(1))
        if found.needs_document and not on_file and not inputs.document:
            raise bad_input(document="This one needs a document. Say which one, and where it is kept.")
        if inputs.document:
            document = BusinessDocument(organisation_id=ctx.org_id, title=inputs.document,
                                        category="Compliance", document_date=ctx.today)
            ctx.db.add(document)
            ctx.db.flush()
            ctx.db.add(ComplianceDocument(organisation_id=ctx.org_id, requirement_id=found.id,
                                          document_id=document.id))
        found.completed_on = ctx.today
        if inputs.next_due_on:
            ctx.db.add(ComplianceRequirement(
                organisation_id=ctx.org_id, title=found.title, source=found.source,
                needs_document=found.needs_document, due_on=inputs.next_due_on))
        ctx.db.flush()
        return Result(
            summary=f"{found.title} is done." + (
                f" The next one is due {inputs.next_due_on:%d %B %Y}." if inputs.next_due_on else ""),
            notes=["This records what you entered. Nobody has checked the document."],
        )
