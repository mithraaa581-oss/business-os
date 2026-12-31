from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.agents.base_agent import (
    BaseAgent, Context, Figure, Inputs, Recommendation, Result, capability, count, make_table,
    money, share, total,
)
from app.core.permissions import APPROVALS_DECIDE, FINANCE_VIEW, HR_VIEW
from app.database.models import Approval, Expense
from app.services.alert_service import find_alerts, unusual_expenses
from app.services.dashboard_service import build_health

WAITING = "Waiting for approval"  # the Orchestrator checks answers against this figure


class BusinessIntelligenceAgent(BaseAgent):
    key = "business_intelligence"

    @capability("What needs attention", "Lists everything overdue, low, late, unusual or waiting "
                "for a decision across all departments, most serious first.")
    def attention(self, ctx: Context, _: Inputs) -> Result:
        alerts = find_alerts(ctx.db, ctx.org_id, ctx.today, ctx.can(FINANCE_VIEW), ctx.can(HR_VIEW))
        rows = [{"level": a.severity.capitalize(), "department": a.department, "finding": a.title,
                 "next": a.next_step} for a in alerts]
        critical = sum(a.severity == "critical" for a in alerts)
        waiting = ctx.db.scalar(select(func.count()).select_from(Approval).where(
            Approval.organisation_id == ctx.org_id, Approval.status == "pending")) \
            if ctx.can(APPROVALS_DECIDE) else None
        figures = [Figure(label="Critical", value=critical, format="number"),
                   Figure(label="Everything to review", value=len(rows), format="number")]
        if waiting is not None:
            figures.append(Figure(label=WAITING, value=waiting, format="number"))
        return Result(
            summary=(
                f"{count(critical, 'critical item')} to deal with first, "
                f"{count(len(rows), 'item')} in all." if rows else "Nothing needs attention right now."
            ),
            figures=figures,
            tables=[make_table("Most serious first", [
                ("level", "Level"), ("department", "Department"), ("finding", "Finding"),
                ("next", "Next step"),
            ], rows)] if rows else [],
            notes=[] if ctx.can(FINANCE_VIEW) else [
                "Overdue invoices and unusual expenses are left out, because your role doesn't "
                "include financial figures."],
            sources={"Findings": len(rows)},
        )

    @capability(
        "Explain cost changes", "Finds what is driving costs this month. Asks Finance, HR and "
        "Inventory for their figures and combines them.", permissions=(FINANCE_VIEW,),
        asks=("finance.expense_summary", "hr.workforce_costs", "inventory.stock_value"),
    )
    def explain_costs(self, ctx: Context, _: Inputs) -> Result:
        expenses = ctx.ask("finance.expense_summary")
        workforce = ctx.ask("hr.workforce_costs")
        stock = ctx.ask("inventory.stock_value")

        figures, tables, advice = [], [], []
        summary = "Finance couldn't supply expenses, so there is nothing to explain."
        if expenses:
            totals = expenses.tables[0].totals
            current, previous, change = totals["current"], totals["previous"], totals["change"]
            drivers = sorted((dict(r) for r in expenses.tables[0].rows if r["change"]),
                             key=lambda r: -abs(r["change"]))
            unusual = {
                alert.title: next(e.value for e in alert.evidence if e.label == "Amount")
                for alert in unusual_expenses(ctx.db, ctx.org_id, ctx.today)
                if next(e.value for e in alert.evidence if e.label == "Date")
                >= ctx.today.replace(day=1)
            }
            figures += [
                Figure(label="Expenses this month", value=current, format="money"),
                Figure(label="Change from last month", value=change, format="money"),
            ]
            rising = [r for r in drivers if r["change"] > 0]
            if change > 0 and rising:
                summary = f"Expenses are up, mostly because of {rising[0]['category'].lower()}."
            elif change < 0:
                summary = "Expenses are down on the same days of last month."
            elif current or previous:
                summary = "Expenses match the same days of last month."
            else:
                summary = "No expenses are recorded for this month or last."
            if drivers:
                tables.append(make_table("What changed", [
                    ("category", "Category"), ("previous", "Last month", "money"),
                    ("current", "This month", "money"), ("change", "Change", "money"),
                ], drivers, totals={"change": change}))
            if unusual:
                amount = sum(unusual.values(), Decimal(0))
                figures.append(Figure(label="Unusual one-off entries", value=amount, format="money"))
                advice += [Recommendation(text=f"Check this entry: {title}.") for title in unusual]
        if workforce:
            figures.append(workforce.figures[0])
        if stock:
            figures.append(stock.figures[1])
        return Result(
            summary=summary, figures=figures, tables=tables, recommendations=advice,
            notes=["Compares the same days of each month. Salaries and stock are shown for context "
                   "and are not part of the expense change."],
            sources={"Agents consulted": sum(r is not None for r in (expenses, workforce, stock))},
        )

    @capability("Recurring costs", "Lists costs that repeat each month and what they add up to in a "
                "year.", permissions=(FINANCE_VIEW,))
    def recurring_costs(self, ctx: Context, _: Inputs) -> Result:
        grouped = defaultdict(list)
        entries = ctx.db.scalars(
            select(Expense).where(
                Expense.organisation_id == ctx.org_id, Expense.is_recurring,
                Expense.incurred_on.between(ctx.today - timedelta(days=365), ctx.today),
            ).order_by(Expense.incurred_on)
        ).all()
        for expense in entries:
            grouped[expense.description].append(expense)
        rows = sorted((
            {"cost": name, "category": group[-1].category, "latest": group[-1].amount,
             "first": group[0].amount, "change": share(group[-1].amount - group[0].amount,
                                                       group[0].amount),
             "yearly": group[-1].amount * 12}
            for name, group in grouped.items()
        ), key=lambda r: -r["yearly"])
        yearly = total(rows, "yearly")
        return Result(
            summary=f"{count(len(rows), 'recurring cost')} found." if rows
                    else "No recurring costs are recorded.",
            figures=[Figure(label="Per year at the latest amounts", value=yearly, format="money",
                            basis="estimate")],
            tables=[make_table("Recurring costs", [
                ("cost", "Cost"), ("category", "Category"), ("first", "First amount", "money"),
                ("latest", "Latest amount", "money"), ("change", "Change", "percent"),
                ("yearly", "Per year", "money"),
            ], rows, basis="estimate", totals={"yearly": yearly})] if rows else [],
            notes=["The yearly figure is the latest amount times twelve."] if rows else [],
            sources={"Recurring expenses": len(entries)},
        )

    @capability("Unusual expenses", "Finds recent expenses at least twice the usual amount for "
                "their category.", permissions=(FINANCE_VIEW,))
    def unusual(self, ctx: Context, _: Inputs) -> Result:
        rows = []
        for alert in unusual_expenses(ctx.db, ctx.org_id, ctx.today):
            values = {e.label: e.value for e in alert.evidence}
            rows.append({"finding": alert.title, "date": values["Date"],
                         "usual": money(values["Usual (median)"]), "amount": values["Amount"]})
        checked = ctx.db.scalar(select(func.count()).select_from(Expense).where(
            Expense.organisation_id == ctx.org_id,
            Expense.incurred_on.between(ctx.today - timedelta(days=30), ctx.today)))
        return Result(
            summary=f"{count(len(rows), 'expense')} to check." if rows
                    else "No unusual expenses in the last 30 days.",
            tables=[make_table("Unusual expenses", [
                ("finding", "Finding"), ("date", "Date", "date"), ("usual", "Usual", "money"),
                ("amount", "Amount", "money"),
            ], rows)] if rows else [],
            recommendations=[Recommendation(
                text="Check the receipts and confirm who approved these amounts."
            )] if rows else [],
            notes=["Categories with fewer than four earlier entries can't be judged and are "
                   "skipped."],
            sources={"Expenses in 30 days": checked},
        )

    @capability("Business health report", "Shows how the health score is worked out and which area "
                "is weakest.")
    def health_report(self, ctx: Context, _: Inputs) -> Result:
        health = build_health(ctx.db, ctx.org_id, ctx.today, ctx.can(FINANCE_VIEW))
        rows = [{"area": p.label, "score": p.score, "finding": p.finding, "basis": p.basis}
                for p in health.parts]
        measured = sorted((r for r in rows if r["score"] is not None), key=lambda r: r["score"])
        rows = [*measured, *(r for r in rows if r["score"] is None)]
        return Result(
            summary=(
                f"{measured[0]['area']} is the weakest area." if measured and
                measured[0]["score"] < 100 else "Every measured area is in order." if measured
                else "There are no records to measure yet."
            ),
            figures=[Figure(label="Health score out of 100", value=health.score, format="number")],
            tables=[make_table("How it is worked out", [
                ("area", "Area"), ("score", "Score", "percent"),
                ("finding", "What the records say"), ("basis", "What it measures"),
            ], rows)],
            recommendations=[Recommendation(text=p.advice) for p in sorted(
                (p for p in health.parts if p.advice), key=lambda p: p.score)[:3]],
            notes=["The score is the plain average of the measured areas."],
        )
