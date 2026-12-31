"""Nexora Retail: the invented company behind "Explore demo business".

A homeware retailer that sells to trade customers. Its story is meant to give every agent something
to find: sales have dropped in the last four weeks, two good customers have gone quiet, payments
are late, a supplier is behind on the best seller, and complaints about it are rising.
"""

from datetime import date

from sqlalchemy import select

from app.database.models import Customer, InventoryItem, SalesOrder, SalesOrderLine
from app.seed import DemoBuilder

NEXORA_NAME = "Nexora Retail"
QUIET = 2  # the first customers in the list, who stop ordering
QUIET_DAYS = 50
SLOW_DAYS = 28


class NexoraBuilder(DemoBuilder):
    CUSTOMERS = [
        ("Beacon Offices", "Office"), ("Harlow Interiors", "Design studio"),
        ("Larkfield Hotels", "Hotel"), ("The Gift Room", "Gift shop"), ("Oak & Ivy Homes", "Homeware shop"),
        ("Pinecrest Lettings", "Property"), ("Studio Marlowe", "Design studio"),
        ("Willow Lane Gifts", "Gift shop"), ("Castle Street Homeware", "Homeware shop"),
        ("Seaview Apartments", "Property"), ("Northgate Spa", "Hotel"), ("Fable & Co", "Gift shop"),
    ]
    SUPPLIERS = [("Lumora Lighting", 18), ("Terra Ceramics", 12), ("Softline Textiles", 9),
                 ("Everwood Furniture", 24), ("Purely Scented", 6)]
    # sku, name, supplier index, cost, price, reorder point, reorder quantity, on hand today
    ITEMS = [
        ("LGT-110", "Aura table lamp", 0, "24.00", "46.00", 120, 360, 0),
        ("LGT-115", "Aura floor lamp", 0, "58.00", "104.00", 24, 80, 18),
        ("LGT-120", "String lights 10 m", 0, "6.40", "13.50", 100, 300, 248),
        ("CER-201", "Stoneware mug set of 4", 1, "11.20", "24.00", 90, 280, 82),
        ("CER-204", "Glazed serving bowl", 1, "9.80", "21.50", 60, 180, 154),
        ("CER-209", "Ribbed vase, medium", 1, "8.60", "19.00", 60, 180, 52),
        ("TEX-301", "Washed linen throw", 2, "17.50", "38.00", 80, 240, 192),
        ("TEX-304", "Cotton cushion cover", 2, "5.90", "14.00", 120, 400, 342),
        ("FUR-401", "Oak side table", 3, "72.00", "139.00", 12, 30, 22),
        ("FUR-406", "Wall shelf 80 cm", 3, "18.40", "36.00", 40, 120, 96),
        ("SCN-501", "Cedar scented candle", 4, "4.30", "11.00", 160, 480, 410),
        ("SCN-505", "Reed diffuser 200 ml", 4, "6.10", "15.50", 90, 280, 236),
    ]
    RECEIVED = [
        ("PO-611", 0, 104, 9, [("LGT-110", 180), ("LGT-120", 120)]),
        ("PO-614", 1, 92, 0, [("CER-201", 160), ("CER-204", 100)]),
        ("PO-617", 2, 84, 0, [("TEX-301", 160)]),
        ("PO-620", 4, 70, 1, [("SCN-501", 240)]),
        ("PO-622", 0, 66, 12, [("LGT-110", 160), ("LGT-115", 40)]),
        ("PO-625", 3, 60, 0, [("FUR-406", 80)]),
        ("PO-628", 1, 48, 0, [("CER-209", 120)]),
        ("PO-630", 2, 41, 2, [("TEX-304", 200)]),
        ("PO-633", 4, 30, 0, [("SCN-505", 160)]),
    ]
    OPEN_ORDERS = [
        ("PO-641", 0, "ordered", 32, -14, [("LGT-110", 360)]),
        ("PO-644", 2, "ordered", 5, 4, [("TEX-301", 120)]),
        ("PO-645", 4, "ordered", 2, 4, [("SCN-501", 240)]),
    ]
    BILLS = [
        ("LUM-3308", 0, 54, -24, "3240.00", True), ("TRC-1174", 1, 38, -8, "1986.00", False),
        ("SFT-0921", 2, 22, 8, "2150.00", False), ("PSC-4410", 4, 11, 19, "874.00", False),
        # The first bill again under a new number, after it was paid: a duplicate to catch.
        ("LUM-3308-B", 0, 4, 26, "3240.00", False),
    ]
    LARGEST_LINE = 58
    MONTHLY_EXPENSES = [
        ("Rent", "Administration", 5200, True, "Shop and stockroom rent", 1),
        ("Software", "Administration", 480, True, "Till and online shop subscriptions", 3),
        ("Utilities", "Administration", 690, True, "Electricity and water", 9),
        ("Delivery", "Inventory", 1240, False, "Courier charges, first half", 12),
        ("Delivery", "Inventory", 1180, False, "Courier charges, second half", 24),
        ("Marketing", "Sales", 860, False, "Social media advertising", 15),
        ("Maintenance", "Inventory", 310, False, "Shop upkeep", 18),
    ]
    ONE_OFF_COST = ("Maintenance", "Inventory", "Emergency shopfront repair", "1460.00")
    OPEN_COMPLAINTS = [
        (11, "high", "escalated", "Delivery", "lamp order still not here",
         "Nobody can tell us when the table lamps will arrive. We open in ten days."),
        (8, "normal", "open", "Delivery", "part of the order is missing",
         "Six table lamps were missing from the delivery."),
        (5, "normal", "in_progress", "Billing", "charged twice for one order",
         "The same order appears on two statements."),
        (3, "normal", "open", "Product", "mugs arrived chipped",
         "Two of the mug sets were chipped when we opened the box."),
        (1, "normal", "open", "Delivery", "no reply about a late order",
         "We asked about our lamps on Monday and have had no reply."),
    ]
    NOT_ARRIVED = {"lamp order still not here", "no reply about a late order"}
    RESOLVED_DAYS_AGO = [14, 19, 26, 47, 72, 95, 118]
    STAFF = [
        ("Amara Lindqvist", "Shop manager", "Sales", 2450),
        ("Jonas Petrov", "Stockroom assistant", "Inventory", 1700),
        ("Keiko Tan", "Trade account manager", "Sales", 2250),
        ("Samir Haddad", "Customer support", "Customer service", 1650),
        ("Tessa Bloom", "Bookkeeper", "Finance", 1450),
    ]
    OPENING = ("Stockroom assistant", "Inventory", [
        {"label": "Stockroom experience", "required": True},
        {"label": "Driving licence", "required": True},
        {"label": "Manual-handling training", "required": False},
    ])
    REQUIREMENTS = [
        ("Fire safety inspection record", -6, None, False),
        ("Shop insurance renewal", 8, None, True),
        ("Electrical safety check", 21, None, False),
        ("Yearly supplier review", -28, 31, True),
        ("Staff first-aid training record", 80, None, False),
    ]
    CAMPAIGNS = [
        ("Aura lamp launch", "Social", 75, "900.00", 61000, 2140, 34),
        ("Trade catalogue", "Email", 48, "260.00", 9200, 880, 19),
        ("Hotel outreach", "Search ads", 32, "1150.00", 40500, 690, 4),
    ]
    LEADS = [
        ("Riverbank Hotel Group", "proposal", 18200, -3), ("Copperfield Design", "qualified", 8400, 2),
        ("Maple Yard Offices", "contacted", 5100, -6), ("Quayside Living", "new", 6700, -1),
        ("Lantern House Spa", "won", 9300, None),
    ]

    def growth(self, day: date) -> float:
        return 0.55 if (self.today - day).days < SLOW_DAYS else super().growth(day)

    def customer_for(self, day: date) -> Customer:
        quiet = (self.today - day).days < QUIET_DAYS
        # The quiet ones were good customers, so they are picked more often before that.
        pool = self.customers[QUIET:] if quiet else [*self.customers[:QUIET] * 2, *self.customers[QUIET:]]
        return self.random.choice(pool)

    def complaint_order(self, age: int, subject: str) -> SalesOrder:
        if subject not in self.NOT_ARRIVED:
            return super().complaint_order(age, subject)
        # It was due before they complained, and the record has to agree that it hasn't arrived.
        lamps = set(self.db.scalars(
            select(SalesOrderLine.order_id).join(InventoryItem, InventoryItem.id == SalesOrderLine.item_id)
            .where(SalesOrderLine.organisation_id == self.org.id, InventoryItem.name == "Aura table lamp")))
        due = [o for o in self.orders if o.promised_on < self.ago(age) and o.status == "delivered"]
        order = next((o for o in reversed(due[-20:]) if o.id in lamps), due[-1])
        order.status, order.delivered_on = "shipped", None
        return order

    def attendance(self, position: int, back: int) -> str:
        if position == 1 and back <= 9:
            return "absent" if back % 2 else "present"
        return super().attendance(position, back)
