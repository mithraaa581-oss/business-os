from datetime import timedelta
from decimal import Decimal

from sqlalchemy import case, func, select

from app.agents.base_agent import (
    BaseAgent, Context, Figure, Inputs, Recommendation, Result, capability, count, make_table,
    money, share, total,
)
from app.core.permissions import FINANCE_VIEW
from app.database.models import (
    Customer, InventoryItem, Invoice, MarketingCampaign, SalesLead, SalesOrder, SalesOrderLine,
)

# Fixed planning weights, shown to the user. They are not measured win rates.
STAGE_WEIGHTS = {"new": 10, "contacted": 25, "qualified": 50, "proposal": 75}
TREND_DAYS = 60
QUIET_SHARE = 60  # percent of the earlier amount; at or below this a customer counts as buying less


class SalesMarketingAgent(BaseAgent):
    key = "sales_marketing"

    @capability("Prioritise leads", "Ranks open leads by overdue follow-ups and weighted value, and "
                "shows how each is worked out.", permissions=(FINANCE_VIEW,))
    def prioritise_leads(self, ctx: Context, _: Inputs) -> Result:
        leads = ctx.db.scalars(select(SalesLead).where(
            SalesLead.organisation_id == ctx.org_id, SalesLead.stage.in_(STAGE_WEIGHTS),
        )).all()
        rows = [
            {"lead": lead.name, "stage": lead.stage.capitalize(), "value": lead.estimated_value,
             "weight": STAGE_WEIGHTS[lead.stage],
             "weighted": money((lead.estimated_value or Decimal(0)) * STAGE_WEIGHTS[lead.stage] / 100),
             "follow_up": lead.follow_up_on,
             "late": bool(lead.follow_up_on and lead.follow_up_on < ctx.today)}
            for lead in leads
        ]
        rows.sort(key=lambda r: (not r["late"], -r["weighted"]))
        late = [r for r in rows if r.pop("late")]
        value, weighted = total(rows, "value"), total(rows, "weighted")
        return Result(
            summary=(
                f"{count(len(rows), 'open lead')}, {len(late)} with an overdue follow-up."
                if rows else "There are no open leads."
            ),
            figures=[Figure(label="Pipeline", value=value, format="money", basis="estimate"),
                     Figure(label="Weighted by stage", value=weighted, format="money",
                            basis="estimate")],
            tables=[make_table("Leads in order of priority", [
                ("lead", "Lead"), ("stage", "Stage"), ("follow_up", "Follow up", "date"),
                ("value", "Value", "money"), ("weight", "Weight", "percent"),
                ("weighted", "Weighted value", "money"),
            ], rows, basis="estimate", totals={"value": value, "weighted": weighted})]
            if rows else [],
            recommendations=[Recommendation(text=f"Follow up with {r['lead']} today.")
                             for r in late[:3]],
            notes=["Weights are fixed planning values for each stage, not your measured win rates."]
            if rows else [],
            sources={"Open leads": len(rows)},
        )

    @capability("Campaign performance", "Compares campaigns by clicks, leads and cost per lead.",
                permissions=(FINANCE_VIEW,))
    def campaign_performance(self, ctx: Context, _: Inputs) -> Result:
        campaigns = ctx.db.scalars(select(MarketingCampaign).where(
            MarketingCampaign.organisation_id == ctx.org_id)).all()
        rows = [
            {"campaign": c.name, "channel": c.channel, "spend": c.spend,
             "click_rate": share(c.clicks, c.impressions), "leads": c.leads_generated,
             "cost": money(c.spend / c.leads_generated) if c.leads_generated else None}
            for c in campaigns
        ]
        rows.sort(key=lambda r: (r["cost"] is None, r["cost"] or 0))
        spend, leads = total(rows, "spend"), int(total(rows, "leads"))
        costed = [r for r in rows if r["cost"] is not None]
        return Result(
            summary=(
                "No campaigns are recorded." if not rows
                else f"{costed[0]['campaign']} brings in leads at the lowest cost." if costed
                else "No campaign has produced a lead yet."
            ),
            figures=[Figure(label="Spend", value=spend, format="money"),
                     Figure(label="Leads", value=leads, format="number"),
                     Figure(label="Cost per lead", value=money(spend / leads) if leads else None,
                            format="money")],
            tables=[make_table("Campaigns", [
                ("campaign", "Campaign"), ("channel", "Channel"), ("spend", "Spend", "money"),
                ("click_rate", "Click rate", "percent"), ("leads", "Leads", "number"),
                ("cost", "Cost per lead", "money"),
            ], rows, totals={"spend": spend, "leads": leads})] if rows else [],
            recommendations=[Recommendation(
                text=f"Review {costed[-1]['campaign']} before spending more: each lead cost "
                     f"{costed[-1]['cost'] / costed[0]['cost']:.1f} times as much as with "
                     f"{costed[0]['campaign']}."
            )] if len(costed) > 1 and costed[0]["cost"] and costed[-1]["cost"] > costed[0]["cost"]
            else [],
            notes=["Cost per lead doesn't show whether those leads became customers."]
            if rows else [],
            sources={"Campaigns": len(rows)},
        )

    @capability("Sales trends", f"Compares the last {TREND_DAYS} days of sales with the "
                f"{TREND_DAYS} days before, by customer type and by product.",
                permissions=(FINANCE_VIEW,))
    def sales_trends(self, ctx: Context, _: Inputs) -> Result:
        since = ctx.today - timedelta(days=TREND_DAYS)
        start = since - timedelta(days=TREND_DAYS)

        def periods(day, amount):
            return tuple(
                func.coalesce(func.sum(case((condition, amount), else_=0)), 0)
                for condition in (day > since, day <= since)
            )

        segment = func.coalesce(Customer.segment, "Not set")
        recent, earlier = periods(Invoice.issued_on, Invoice.total)
        segments = ctx.db.execute(
            select(segment, recent, earlier).join(Customer, Customer.id == Invoice.customer_id)
            .where(Invoice.organisation_id == ctx.org_id, Invoice.direction == "receivable",
                   Invoice.status == "issued", Invoice.issued_on > start,
                   Invoice.issued_on <= ctx.today)
            .group_by(segment).order_by(recent.desc(), segment)
        ).all()
        line = SalesOrderLine.quantity * SalesOrderLine.unit_price
        recent, earlier = periods(SalesOrder.ordered_on, line)
        products = ctx.db.execute(
            select(InventoryItem.name, recent, earlier)
            .join(SalesOrderLine, SalesOrderLine.item_id == InventoryItem.id)
            .join(SalesOrder, SalesOrder.id == SalesOrderLine.order_id)
            .where(InventoryItem.organisation_id == ctx.org_id, SalesOrder.status != "cancelled",
                   SalesOrder.ordered_on > start, SalesOrder.ordered_on <= ctx.today)
            .group_by(InventoryItem.id).order_by(recent.desc(), InventoryItem.name)
        ).all()

        def rows_for(key, found):
            return [{key: name, "recent": money(now), "earlier": money(before),
                     "change": share(now - before, before)} for name, now, before in found]

        by_segment, by_product = rows_for("segment", segments), rows_for("product", products)
        now, before = total(by_segment, "recent"), total(by_segment, "earlier")
        columns = [("recent", f"Last {TREND_DAYS} days", "money"),
                   ("earlier", "Before that", "money"), ("change", "Change", "percent")]
        return Result(
            summary=(
                "There are no sales in this period." if not by_segment and not by_product
                else f"Sales {'rose' if now > before else 'fell' if now < before else 'held steady'}"
                     f" compared with the {TREND_DAYS} days before."
            ),
            figures=[Figure(label=f"Invoiced in {TREND_DAYS} days", value=now, format="money"),
                     Figure(label="Change", value=share(now - before, before), format="percent")],
            tables=[
                make_table("By customer type", [("segment", "Type"), *columns], by_segment,
                           totals={"recent": now, "earlier": before}),
                make_table("By product", [("product", "Product"), *columns], by_product),
            ] if by_segment or by_product else [],
            sources={"Customer types": len(by_segment), "Products": len(by_product)},
        )

    @capability("Customers buying less", f"Finds customers whose orders have dropped in the last "
                f"{TREND_DAYS} days, and asks Finance whether they also owe money.",
                permissions=(FINANCE_VIEW,), asks=("finance.overdue_payments",))
    def customer_activity(self, ctx: Context, _: Inputs) -> Result:
        since = ctx.today - timedelta(days=TREND_DAYS)
        recent = Invoice.issued_on > since
        found = ctx.db.execute(
            select(Customer.id, Customer.name, func.coalesce(func.sum(Invoice.total).filter(recent), 0),
                   func.coalesce(func.sum(Invoice.total).filter(~recent), 0), func.max(Invoice.issued_on))
            .join(Invoice, Invoice.customer_id == Customer.id)
            .where(Invoice.organisation_id == ctx.org_id, Invoice.direction == "receivable",
                   Invoice.status == "issued", Invoice.issued_on <= ctx.today,
                   Invoice.issued_on > since - timedelta(days=TREND_DAYS))
            .group_by(Customer.id)
        ).all()
        late = ctx.ask("finance.overdue_payments")
        owed: dict[int, Decimal] = {}
        for row in late.tables[0].rows if late else []:
            owed[row["party_id"]] = owed.get(row["party_id"], Decimal(0)) + Decimal(row["owed"])
        rows = [
            {"party_id": key, "customer": name, "recent": money(now), "earlier": money(before),
             "drop": money(before - now), "change": share(now - before, before), "last": last,
             "owed": owed.get(key, Decimal(0)) if late else None}
            for key, name, now, before, last in found if before and now * 100 <= before * QUIET_SHARE
        ]
        rows.sort(key=lambda r: (-r["drop"], r["customer"]))
        also = [r for r in rows if r["owed"]]
        drop = total(rows, "drop")
        return Result(
            summary=(
                f"{count(len(rows), 'customer')} {'is' if len(rows) == 1 else 'are'} buying much less "
                f"than before" + (f", and {len(also)} of them also {'owes' if len(also) == 1 else 'owe'} "
                                  "overdue money." if also else ".")
                if rows else "No customer is buying much less than before."
            ),
            figures=[Figure(label="Customers buying less", value=len(rows), format="number"),
                     Figure(label="Lower sales to them", value=drop, format="money")],
            tables=[make_table("Biggest drops first", [
                ("customer", "Customer"), ("recent", f"Last {TREND_DAYS} days", "money"),
                ("earlier", "Before that", "money"), ("drop", "Drop", "money"),
                ("change", "Change", "percent"), ("last", "Last invoice", "date"),
                ("owed", "Overdue", "money"),
            ], rows, totals={"drop": drop})] if rows else [],
            recommendations=[Recommendation(
                text=f"Call {r['customer']} before sending another reminder: they owe money and have "
                     "cut their orders." if r["owed"] else f"Ask {r['customer']} why they are ordering less.")
                for r in rows[:3]],
            notes=[f"Counts customers who bought at most {QUIET_SHARE}% of what they bought in the "
                   f"{TREND_DAYS} days before. It shows that they buy less, not why."],
            sources={"Customers compared": len(found)},
        )
