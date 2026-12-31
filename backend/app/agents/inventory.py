from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.agents.base_agent import (
    BaseAgent, Context, Draft, Figure, Inputs, Proposal, Recommendation, Result, capability, count, make_table,
    money, share, total, ui,
)
from app.core.errors import AppError
from app.core.permissions import FINANCE_VIEW, RECORDS_IMPORT
from app.database.models import (
    InventoryItem, PurchaseOrder, PurchaseOrderLine, StockMovement, Supplier,
)
from app.services.alert_service import days, stock_by_item

USAGE_DAYS = 56
DEFAULT_LEAD_DAYS = 14
MAX_CHASES = 10


class ForecastInputs(Inputs):
    days: Annotated[int, Field(
        title="Days ahead", ge=7, le=90, json_schema_extra=ui(hint="Between 7 and 90"),
    )] = 30


Amount = Annotated[Decimal, Field(ge=0, lt=10**9, decimal_places=2)]
Units = Annotated[Decimal, Field(ge=0, lt=10**9, decimal_places=3)]


class NewItem(Inputs):
    name: Annotated[str, Field(title="Item name", min_length=1, max_length=160,
                               json_schema_extra=ui(hint="For example, House espresso beans 1 kg"))]
    sku: Annotated[str, Field(title="Item code (SKU)", min_length=1, max_length=60, json_schema_extra=ui(
        hint="Any short code that no other item has, such as COF-101"))]
    on_hand: Annotated[Units, Field(title="How many you have now", json_schema_extra=ui(widget="number"))]
    unit_cost: Annotated[Amount, Field(title="What one costs you", json_schema_extra=ui(widget="number"))]
    unit_price: Annotated[Amount, Field(title="What you sell one for", json_schema_extra=ui(widget="number"))]
    reorder_point: Annotated[Units, Field(title="Warn me when stock falls to", json_schema_extra=ui(
        widget="number", hint="Usually what you sell while waiting for a delivery, plus a little extra"))]
    reorder_quantity: Annotated[Decimal, Field(
        title="How many to order at a time", gt=0, lt=10**9, decimal_places=3,
        json_schema_extra=ui(widget="number"))]
    supplier_id: Annotated[int | None, Field(title="Supplier (optional)", json_schema_extra=ui(
        options_from="suppliers", hint="Needed before an agent can prepare an order"))] = None

    @field_validator("supplier_id", mode="before")
    @classmethod
    def blank(cls, value: Any) -> Any:
        return None if value == "" else value


class StockChange(Inputs):
    item_id: Annotated[int, Field(title="Item", json_schema_extra=ui(options_from="items"))]
    change: Annotated[Literal["received", "sold", "returned", "counted"], Field(
        title="What happened", json_schema_extra=ui(options=[
            {"value": "received", "label": "A delivery arrived"},
            {"value": "sold", "label": "Sold or used"},
            {"value": "returned", "label": "A customer returned it"},
            {"value": "counted", "label": "I counted the shelf"},
        ]))]
    quantity: Annotated[Units, Field(title="How many", json_schema_extra=ui(
        widget="number", hint="If you counted, enter the total you found"))]


def round_to(value: Decimal, places: str = "1") -> Decimal:
    return value.quantize(Decimal(places), ROUND_HALF_UP)


def stock_position(db: Session, org_id: int, today: date) -> list[dict]:
    """Every active item with stock, open orders and recent daily sales."""
    stock = stock_by_item(org_id)
    since = today - timedelta(days=USAGE_DAYS)

    def sold(start, end):
        return func.coalesce(func.sum(case(
            (StockMovement.moved_on.between(start, end), -StockMovement.quantity), else_=0
        )), 0)

    usage = (
        select(
            StockMovement.item_id,
            sold(since + timedelta(days=1), today).label("recent"),
            sold(since - timedelta(days=USAGE_DAYS - 1), since).label("earlier"),
        )
        .where(StockMovement.organisation_id == org_id, StockMovement.reason == "sale")
        .group_by(StockMovement.item_id).subquery()
    )
    incoming = (
        select(PurchaseOrderLine.item_id, func.sum(PurchaseOrderLine.quantity).label("quantity"))
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.order_id)
        .where(PurchaseOrder.organisation_id == org_id, PurchaseOrder.status == "ordered")
        .group_by(PurchaseOrderLine.item_id).subquery()
    )
    rows = db.execute(
        select(
            InventoryItem, Supplier.name, func.coalesce(stock.c.on_hand, 0),
            func.coalesce(incoming.c.quantity, 0), func.coalesce(usage.c.recent, 0),
            func.coalesce(usage.c.earlier, 0),
        )
        .outerjoin(Supplier, Supplier.id == InventoryItem.supplier_id)
        .outerjoin(stock, stock.c.item_id == InventoryItem.id)
        .outerjoin(incoming, incoming.c.item_id == InventoryItem.id)
        .outerjoin(usage, usage.c.item_id == InventoryItem.id)
        .where(InventoryItem.organisation_id == org_id, InventoryItem.is_active)
        .order_by(InventoryItem.name)
    )
    return [
        {
            "item_id": item.id, "sku": item.sku, "item": item.name, "supplier_id": item.supplier_id,
            "supplier": supplier, "on_hand": on_hand, "on_order": on_order,
            "reorder_point": item.reorder_point, "reorder_quantity": item.reorder_quantity,
            "unit_cost": item.unit_cost, "recent": recent, "earlier": earlier,
            "daily": Decimal(recent) / USAGE_DAYS,
            "cover": int(max(on_hand, 0) * USAGE_DAYS / recent) if recent > 0 else None,
            "cover_with_orders": max(on_hand + on_order, 0) * USAGE_DAYS / recent
            if recent > 0 else None,
        }
        for item, supplier, on_hand, on_order, recent, earlier in rows
    ]


class InventoryAgent(BaseAgent):
    key = "inventory"

    @capability("Add a stock item", "Adds one item with its price, how many you have and when to "
                "warn you. For many items, use Import records in Administration.",
                inputs=NewItem, permissions=(RECORDS_IMPORT, FINANCE_VIEW))
    def add_item(self, ctx: Context, inputs: NewItem) -> Result:
        if ctx.db.scalar(select(InventoryItem.id).where(
                InventoryItem.organisation_id == ctx.org_id,
                func.lower(InventoryItem.sku) == inputs.sku.lower())):
            raise AppError(422, "invalid_input", "Some fields need attention.",
                           {"sku": "Another item already has this code."})
        if inputs.supplier_id and not ctx.db.scalar(select(Supplier.id).where(
                Supplier.organisation_id == ctx.org_id, Supplier.id == inputs.supplier_id)):
            raise AppError(422, "invalid_input", "Some fields need attention.",
                           {"supplier_id": "Choose a supplier from the list."})
        item = InventoryItem(organisation_id=ctx.org_id, **inputs.model_dump(exclude={"on_hand"}))
        ctx.db.add(item)
        ctx.db.flush()
        if inputs.on_hand:
            self._move(ctx, item, inputs.on_hand, "opening")
        low = inputs.on_hand <= inputs.reorder_point
        return Result(
            summary=f"Added {item.name} with {inputs.on_hand.normalize():f} in stock.",
            recommendations=[Recommendation(text="It is already at its warning level. Run the reorder "
                                                 "plan to prepare an order.")] if low else [],
            notes=[] if inputs.supplier_id else [
                "It has no supplier, so an order can't be prepared for it yet."],
        )

    @capability("Update stock", "Records a delivery, a sale, a return or a count, so stock levels, "
                "warnings and forecasts stay right.", inputs=StockChange, permissions=(RECORDS_IMPORT,))
    def update_stock(self, ctx: Context, inputs: StockChange) -> Result:
        # Locked, so two people updating one item can't both work from the old number.
        item = ctx.db.scalar(select(InventoryItem).where(
            InventoryItem.organisation_id == ctx.org_id, InventoryItem.id == inputs.item_id,
            InventoryItem.is_active).with_for_update())
        if not item:
            raise AppError(422, "invalid_input", "Some fields need attention.",
                           {"item_id": "Choose an item from the list."})
        before = ctx.db.scalar(select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
            StockMovement.organisation_id == ctx.org_id, StockMovement.item_id == item.id))
        counted = inputs.change == "counted"
        if not counted and not inputs.quantity:
            raise AppError(422, "invalid_input", "Some fields need attention.",
                           {"quantity": "Enter more than zero."})
        if inputs.change == "sold" and inputs.quantity > before:
            raise AppError(422, "invalid_input", "Some fields need attention.", {
                "quantity": f"Only {max(before, Decimal(0)).normalize():f} are on record. If that's "
                            "wrong, record a count first."})
        moved = (inputs.quantity - before if counted
                 else -inputs.quantity if inputs.change == "sold" else inputs.quantity)
        if moved:
            self._move(ctx, item, moved, {"received": "purchase", "sold": "sale",
                                          "returned": "return", "counted": "adjustment"}[inputs.change])
        after = before + moved
        low = after <= item.reorder_point
        return Result(
            summary=f"{item.name}: {after.normalize():f} in stock, "
                    + (f"was {before.normalize():f}." if moved else "the same as on record."),
            figures=[Figure(label="Before", value=before, format="number"),
                     Figure(label="Now", value=after, format="number"),
                     Figure(label="Warning level", value=item.reorder_point, format="number")],
            recommendations=[Recommendation(text="This is at or below its warning level. Run the "
                                                 "reorder plan to see what to order.")] if low else [],
            notes=self._close_order(ctx, item, inputs.quantity) if inputs.change == "received" else [],
        )

    def _move(self, ctx: Context, item: InventoryItem, quantity: Decimal, reason: str) -> None:
        ctx.db.add(StockMovement(organisation_id=ctx.org_id, item_id=item.id, quantity=quantity,
                                 reason=reason, moved_on=ctx.today))
        ctx.db.flush()

    def _close_order(self, ctx: Context, item: InventoryItem, quantity: Decimal) -> list[str]:
        """A delivery that matches a whole open order finishes it, so it isn't counted twice."""
        orders = ctx.db.scalars(select(PurchaseOrder).where(
            PurchaseOrder.organisation_id == ctx.org_id, PurchaseOrder.status == "ordered",
            PurchaseOrder.id.in_(select(PurchaseOrderLine.order_id).where(
                PurchaseOrderLine.organisation_id == ctx.org_id,
                PurchaseOrderLine.item_id == item.id)),
        ).order_by(PurchaseOrder.ordered_on, PurchaseOrder.id).with_for_update()).all()
        for order in orders:
            lines = ctx.db.execute(select(PurchaseOrderLine.item_id, PurchaseOrderLine.quantity).where(
                PurchaseOrderLine.organisation_id == ctx.org_id,
                PurchaseOrderLine.order_id == order.id)).all()
            if [tuple(line) for line in lines] == [(item.id, quantity)]:
                order.status, order.received_on = "received", ctx.today
                return [f"This matches order {order.number}, so it is now marked as received."]
        if orders:
            return [f"Order {orders[0].number} still shows as on the way, because this delivery "
                    "doesn't match all of it."]
        return []

    @capability("Stock levels", "Shows stock on hand, open orders and how many days each item will "
                "last at the recent rate of sale.")
    def stock_levels(self, ctx: Context, _: Inputs) -> Result:
        rows = stock_position(ctx.db, ctx.org_id, ctx.today)
        for row in rows:
            row["state"] = (
                "Out of stock" if row["on_hand"] <= 0
                else "Reorder" if row["on_hand"] <= row["reorder_point"] else "In stock"
            )
        rows.sort(key=lambda r: (r["on_hand"] > 0, r["on_hand"] > r["reorder_point"],
                                 r["cover"] if r["cover"] is not None else 10**6))
        low = sum(r["state"] != "In stock" for r in rows)
        out = sum(r["state"] == "Out of stock" for r in rows)
        return Result(
            summary=(
                f"{low} of {count(len(rows), 'item')} "
                f"{'is' if low == 1 else 'are'} at or below the reorder point." if rows
                else "No stock items have been added yet."
            ),
            figures=[
                Figure(label="Active items", value=len(rows), format="number"),
                Figure(label="At or below reorder point", value=low, format="number"),
                Figure(label="Out of stock", value=out, format="number"),
            ],
            tables=[make_table("Items", [
                ("item", "Item"), ("state", "Status"), ("on_hand", "On hand", "number"),
                ("reorder_point", "Reorder point", "number"), ("on_order", "On order", "number"),
                ("cover", "Days left", "number"),
            ], rows, empty="Import stock items to see them here.")],
            notes=[f"Days left is an estimate from sales in the last {USAGE_DAYS} days. It is blank "
                   "for items with no recent sales."],
            sources={"Stock items": len(rows)},
        )

    @capability("Demand forecast", "Projects how much of each item will sell, and when it will run "
                "out, from recent sales.", inputs=ForecastInputs)
    def demand_forecast(self, ctx: Context, inputs: ForecastInputs) -> Result:
        rows = [
            {
                "item": row["item"], "sold": row["recent"], "earlier": row["earlier"],
                "forecast": round_to(row["daily"] * inputs.days), "on_hand": row["on_hand"],
                "runs_out": ctx.today + timedelta(days=row["cover"])
                if row["cover"] is not None and row["cover"] <= 365 else None,
                "trend": share(row["recent"] - row["earlier"], row["earlier"], "1"),
            }
            for row in stock_position(ctx.db, ctx.org_id, ctx.today) if row["recent"] > 0
        ]
        rows.sort(key=lambda r: (r["runs_out"] is None, r["runs_out"] or ctx.today))
        short = [r for r in rows if r["forecast"] > r["on_hand"]]
        return Result(
            summary=(
                f"{len(short)} of {count(len(rows), 'item')} won't last "
                f"{inputs.days} days without new stock." if rows
                else "There are no recent sales to forecast from."
            ),
            tables=[make_table(f"Next {inputs.days} days", [
                ("item", "Item"), ("sold", f"Sold in {USAGE_DAYS} days", "number"),
                ("trend", "Trend", "percent"), ("forecast", "Forecast demand", "number"),
                ("on_hand", "On hand", "number"), ("runs_out", "Runs out", "date"),
            ], rows, basis="forecast")] if rows else [],
            notes=[
                f"Assumes sales continue at the average rate of the last {USAGE_DAYS} days. Trend "
                f"compares that with the {USAGE_DAYS} days before. Seasons, promotions and open "
                "orders are not considered.",
            ] if rows else [],
            sources={"Items with recent sales": len(rows)},
        )

    @capability("Supplier performance", "Measures how often each supplier delivers on time, from "
                "your purchase orders.")
    def supplier_performance(self, ctx: Context, _: Inputs) -> Result:
        orders = ctx.db.execute(
            select(Supplier.name, PurchaseOrder)
            .join(PurchaseOrder, PurchaseOrder.supplier_id == Supplier.id)
            .where(Supplier.organisation_id == ctx.org_id,
                   PurchaseOrder.status.in_(["ordered", "received"]))
            .order_by(Supplier.name)
        ).all()
        grouped = defaultdict(list)
        for name, order in orders:
            grouped[name].append(order)
        rows = []
        for name, group in grouped.items():
            # An order can be judged once it has arrived or its expected date has passed.
            judged = [(o.received_on or ctx.today, o.expected_on) for o in group
                      if o.expected_on and (o.received_on or o.expected_on < ctx.today)]
            late = [(done - expected).days for done, expected in judged if done > expected]
            rows.append({
                "supplier": name, "orders": len(judged), "late": len(late),
                "on_time": share(len(judged) - len(late), len(judged), "1"),
                "average_late": round_to(Decimal(sum(late)) / len(late), "0.1") if late else None,
                "open": sum(o.status == "ordered" for o in group),
            })
        rows.sort(key=lambda r: (r["on_time"] is None, r["on_time"] or 0, r["supplier"]))
        worst = next((r for r in rows if r["late"]), None)
        return Result(
            summary=(
                "There are no purchase orders to measure yet." if not rows
                else f"{worst['supplier']} is late most often: {worst['late']} of "
                     f"{count(worst['orders'], 'order')}." if worst
                else "No supplier has delivered late."
            ),
            tables=[make_table("Suppliers", [
                ("supplier", "Supplier"), ("orders", "Orders measured", "number"),
                ("on_time", "On time", "percent"), ("average_late", "Average days late", "number"),
                ("open", "Still open", "number"),
            ], rows)] if rows else [],
            notes=["An open order counts as late once its expected date passes. Suppliers with only "
                   "a few orders can't be compared reliably."] if rows else [],
            sources={"Purchase orders": len(orders)},
        )

    @capability("Chase late deliveries", "Finds orders past their expected date and writes to each supplier "
                "for a confirmed delivery date. You review and send them yourself.", proposes=True)
    def chase_deliveries(self, ctx: Context, _: Inputs) -> Result:
        late = ctx.db.execute(
            select(PurchaseOrder, Supplier)
            .join(Supplier, Supplier.id == PurchaseOrder.supplier_id)
            .where(PurchaseOrder.organisation_id == ctx.org_id, PurchaseOrder.status == "ordered",
                   PurchaseOrder.expected_on < ctx.today)
            .order_by(PurchaseOrder.expected_on, PurchaseOrder.id)
        ).all()
        lines = defaultdict(list)
        for line, name in ctx.db.execute(
            select(PurchaseOrderLine, InventoryItem.name)
            .join(InventoryItem, InventoryItem.id == PurchaseOrderLine.item_id)
            .where(PurchaseOrderLine.organisation_id == ctx.org_id,
                   PurchaseOrderLine.order_id.in_([order.id for order, _ in late]))
            .order_by(InventoryItem.name)
        ):
            lines[line.order_id].append(f"{line.quantity.normalize():f} x {name}")
        out = {row["item"] for row in stock_position(ctx.db, ctx.org_id, ctx.today) if row["on_hand"] <= 0}
        rows, drafts, proposals = [], [], []
        for order, supplier in late:
            overdue = (ctx.today - order.expected_on).days
            wanted = lines[order.id]
            empty = [item for item in wanted if item.split(" x ", 1)[1] in out]
            rows.append({"supplier": supplier.name, "number": order.number, "expected": order.expected_on,
                         "late": overdue, "items": ", ".join(wanted) or "Not recorded",
                         "empty": ", ".join(i.split(" x ", 1)[1] for i in empty) or "None"})
            if len(proposals) == MAX_CHASES:
                continue
            body = (
                f"Hello,\n\nOur order {order.number} was due on {order.expected_on:%d %B %Y} and is now "
                f"{days(overdue)} late.\n\n"
                + ("Still to arrive:\n" + "\n".join(f"- {item}" for item in wanted) + "\n\n" if wanted else "")
                + "Please confirm:\n- the date it will be delivered\n"
                  "- whether you can send part of it sooner\n\n"
                + ("Some of these items are now out of stock here, so a firm date matters to us.\n\n"
                   if empty else "")
                + f"Kind regards,\n{ctx.user.full_name}\n{ctx.organisation.name}")
            title = f"Ask {supplier.name} when {order.number} will arrive"
            drafts.append(Draft(title=title, body=body))
            proposals.append(Proposal(
                kind="delivery_chase", subject=f"delivery_chase:{order.id}", title=title,
                data={"to": supplier.email, "order_id": order.id, "number": order.number, "body": body,
                      "facts": [["Supplier", supplier.name], ["Days late", str(overdue)],
                                ["Expected", f"{order.expected_on:%d %B %Y}"],
                                ["Out of stock now", rows[-1]["empty"]]]}))
        return Result(
            summary=(
                "No delivery is late." if not late
                else f"{count(len(late), 'delivery is', 'deliveries are')} late. "
                     + ("A message about each is ready." if len(late) <= MAX_CHASES
                        else f"Messages for the {MAX_CHASES} longest overdue are ready.")
            ),
            tables=[make_table("Late deliveries", [
                ("supplier", "Supplier"), ("number", "Order"), ("expected", "Expected", "date"),
                ("late", "Days late", "number"), ("items", "Still to arrive"), ("empty", "Out of stock now"),
            ], rows)] if rows else [],
            drafts=drafts, proposals=proposals,
            notes=["Nothing has been sent. If a delivery did arrive, record it under Update stock instead."]
            if rows else [],
            sources={"Late orders": len(late)},
        )

    @capability("Stock value", "Values stock on hand and open purchase orders at cost, by "
                "supplier.", permissions=(FINANCE_VIEW,))
    def stock_value(self, ctx: Context, _: Inputs) -> Result:
        grouped: dict[str, list] = defaultdict(list)
        items = stock_position(ctx.db, ctx.org_id, ctx.today)
        for row in items:
            grouped[row["supplier"] or "No supplier"].append(row)
        rows = sorted((
            {"supplier": name, "items": len(group),
             "value": sum((money(max(r["on_hand"], 0) * r["unit_cost"]) for r in group),
                          Decimal(0)),
             "ordered": sum((money(r["on_order"] * r["unit_cost"]) for r in group), Decimal(0))}
            for name, group in grouped.items()
        ), key=lambda r: -r["value"])
        value, ordered = total(rows, "value"), total(rows, "ordered")
        return Result(
            summary=f"Stock value covers {count(len(items), 'item')} from "
                    f"{count(len(rows), 'supplier')}." if rows
                    else "No stock items have been added yet.",
            figures=[Figure(label="Stock at cost", value=value, format="money"),
                     Figure(label="On order at cost", value=ordered, format="money")],
            tables=[make_table("By supplier", [
                ("supplier", "Supplier"), ("items", "Items", "number"),
                ("value", "Stock at cost", "money"), ("ordered", "On order", "money"),
            ], rows, totals={"value": value, "ordered": ordered})] if rows else [],
            sources={"Stock items": len(items)},
        )

    @capability(
        "Reorder plan", "Works out what to order, how much and from whom. Asks Administration for "
        "lead times and Finance for supplier balances.",
        asks=("administration.supplier_directory", "finance.supplier_balances"), proposes=True,
    )
    def reorder_plan(self, ctx: Context, _: Inputs) -> Result:
        items = stock_position(ctx.db, ctx.org_id, ctx.today)
        directory = ctx.ask("administration.supplier_directory") if items else None
        suppliers = {r["id"]: r for r in directory.tables[0].rows} if directory else {}
        for row in items:
            lead = suppliers.get(row["supplier_id"], {}).get("lead_time")
            row["assumed"], row["lead"] = lead is None, DEFAULT_LEAD_DAYS if lead is None else lead
        # Due at the reorder point, or sooner when it would sell out before a delivery arrives.
        due = [r for r in items if r["on_hand"] + r["on_order"] <= r["reorder_point"]
               or r["cover_with_orders"] is not None and r["cover_with_orders"] < r["lead"]]
        listed = {r["item_id"] for r in due}
        covered = [r for r in items
                   if r["on_hand"] <= r["reorder_point"] and r["item_id"] not in listed]
        waiting = [
            f"{r['item']} is low but {r['on_order'].normalize():f} are already on order, so it is "
            "left out." for r in covered
        ]
        if not due:
            return Result(
                summary="Nothing needs ordering." if items else "No stock items have been added yet.",
                notes=waiting, sources={"Stock items": len(items)},
            )

        balances = ctx.ask("finance.supplier_balances")
        owed = {r["id"]: r for r in balances.tables[0].rows} if balances else {}
        show_cost = ctx.can(FINANCE_VIEW)

        rows, assumed = [], any(r["assumed"] for r in due)
        for row in due:
            lead = row["lead"]
            # Enough to stay above the reorder point after the delivery wait, in full packs.
            need = row["reorder_point"] + row["daily"] * lead - row["on_hand"] - row["on_order"]
            packs = max(Decimal(1), (need / row["reorder_quantity"]).to_integral_value(ROUND_CEILING))
            quantity = packs * row["reorder_quantity"]
            line = {
                "item": row["item"], "supplier": row["supplier"], "on_hand": row["on_hand"],
                "days_left": row["cover"], "lead_time": lead, "quantity": quantity,
                "supplier_id": row["supplier_id"], "item_id": row["item_id"],
            }
            if show_cost:
                line["cost"] = money(quantity * row["unit_cost"])
            rows.append(line)
        rows.sort(key=lambda r: (r["days_left"] is None, r["days_left"] or 0))

        advice = [Recommendation(
            text=f"Order {r['quantity'].normalize():f} × {r['item']}"
                 + (f" from {r['supplier']}." if r["supplier"] else ". Assign a supplier first."),
            needs_approval=True,
        ) for r in rows]
        for supplier_id in {r["supplier_id"] for r in rows if r["supplier_id"] in owed}:
            if owed[supplier_id]["overdue"]:
                name = owed[supplier_id]["supplier"]
                advice.append(Recommendation(
                    text=f"Settle the overdue balance with {name} first; it could delay the order."
                ))
        urgent = [r for r in rows if r["days_left"] is not None and r["days_left"] < r["lead_time"]]
        columns = [
            ("item", "Item"), ("supplier", "Supplier"), ("on_hand", "On hand", "number"),
            ("days_left", "Days left", "number"), ("lead_time", "Lead time (days)", "number"),
            ("quantity", "Order", "number"),
        ]
        cost = total(rows, "cost") if show_cost else None
        return Result(
            summary=f"{count(len(rows), 'item')} to order."
                    + (f" {len(urgent)} will run out before a delivery can arrive." if urgent else ""),
            figures=[Figure(label="Cost of this order", value=cost, format="money", basis="estimate")]
            if show_cost else [],
            tables=[make_table(
                "Proposed order", [*columns, ("cost", "Cost", "money")] if show_cost else columns,
                rows, basis="recommendation", totals={"cost": cost} if show_cost else {},
            )],
            recommendations=advice,
            proposals=self._orders(ctx, rows, suppliers),
            notes=[
                "No order has been placed. Items are listed at their reorder point, or sooner if they "
                "would sell out before a delivery. Quantities keep stock above that point after the "
                f"lead time, at the average sales of the last {USAGE_DAYS} days, in multiples of "
                "the item's reorder quantity.",
                *([f"Where no lead time is recorded, {days(DEFAULT_LEAD_DAYS)} is assumed."]
                  if assumed else []),
                *waiting,
            ],
            sources={"Stock items": len(items)},
        )

    def _orders(self, ctx: Context, rows: list[dict], suppliers: dict[int, dict]) -> list[Proposal]:
        """One purchase order for each supplier. Items without a supplier can't be ordered."""
        grouped = defaultdict(list)
        for row in rows:
            if row["supplier_id"]:
                grouped[row["supplier_id"]].append(row)
        orders = []
        for supplier_id, lines in grouped.items():
            name = lines[0]["supplier"]
            wanted = "\n".join(f"- {r['quantity'].normalize():f} x {r['item']}" for r in lines)
            orders.append(Proposal(
                kind="purchase_order", subject=f"purchase_order:{supplier_id}",
                title=f"Order {count(len(lines), 'item')} from {name}",
                data={
                    "supplier_id": supplier_id, "lead_time": lines[0]["lead_time"],
                    "to": suppliers.get(supplier_id, {}).get("email"),
                    "lines": [{"item_id": r["item_id"], "quantity": f"{r['quantity'].normalize():f}"}
                              for r in lines],
                    "facts": [["Supplier", name], ["Delivery takes", days(lines[0]["lead_time"])]],
                    "body": f"Hello,\n\nPlease supply the following on order [order number]:\n\n"
                            f"{wanted}\n\nPlease confirm the price and the delivery date.\n\n"
                            f"Kind regards,\n{ctx.user.full_name}\n{ctx.organisation.name}",
                },
            ))
        return orders
