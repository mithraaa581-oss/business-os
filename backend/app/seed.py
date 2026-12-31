"""Create a demo organisation filled with sample records.

    python -m app.seed            create it
    python -m app.seed --reset    delete the demo organisation and create it again

Set DEMO_PASSWORD to choose the password; otherwise a random one is printed.

Every record is marked origin="sample". Dates are relative to today, so the
demo always has something current to show. Real organisations are never touched.
"""

import argparse
import os
import secrets
from datetime import date, timedelta
from decimal import Decimal
from random import Random

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.database.connection import get_engine
from app.database.models import (
    Attendance,
    BusinessDocument,
    Complaint,
    ComplianceDocument,
    ComplianceRequirement,
    Customer,
    Employee,
    Expense,
    InventoryItem,
    Invoice,
    JobApplication,
    JobOpening,
    LeaveRequest,
    MarketingCampaign,
    Organisation,
    Payment,
    PurchaseOrder,
    PurchaseOrderLine,
    SalesLead,
    SalesOrder,
    SalesOrderLine,
    StockMovement,
    Supplier,
    SupportTicket,
    User,
)
from app.services import audit_service
from app.services.dashboard_service import local_today, month_start

DEMO_NAME = "Northfield Café Supply"
DEMO_USERS = [
    ("owner@northfield.example", "Morgan Ellis", "owner"),
    ("manager@northfield.example", "Priya Raman", "manager"),
    ("staff@northfield.example", "Sam Okoro", "staff"),
]

CUSTOMERS = [
    ("Harbour Lane Coffee", "Café"), ("Beacon Bakery", "Bakery"), ("The Copper Kettle", "Café"),
    ("Juniper & Rye", "Restaurant"), ("Millstone Deli", "Deli"), ("Parkside Hotel", "Hotel"),
    ("Fern Street Espresso", "Café"), ("Old Mill Tearooms", "Café"),
    ("Granary Kitchen", "Restaurant"), ("Lakeview Conference Centre", "Hotel"),
]
SUPPLIERS = [("Altura Coffee Importers", 14), ("Greenfold Packaging", 7), ("Dairyvale Foods", 3),
             ("Brightwell Equipment", 21), ("Summit Dry Goods", 5)]

# sku, name, supplier index, cost, price, reorder point, reorder quantity, on hand today
ITEMS = [
    ("COF-101", "House espresso beans 1 kg", 0, "11.40", "18.50", 60, 200, 38),
    ("COF-102", "Decaf espresso beans 1 kg", 0, "12.10", "19.80", 25, 80, 71),
    ("COF-110", "Single-origin filter 1 kg", 0, "13.75", "23.00", 30, 80, 64),
    ("PKG-201", "Compostable cups 12 oz (case)", 1, "31.00", "46.00", 40, 120, 0),
    ("PKG-202", "Cup lids 12 oz (case)", 1, "17.50", "27.00", 40, 120, 96),
    ("PKG-205", "Kraft takeaway bags (case)", 1, "14.20", "22.50", 30, 90, 27),
    ("DAI-301", "Oat milk barista 6 × 1 L", 2, "9.60", "15.20", 80, 240, 212),
    ("DAI-302", "Almond milk barista 6 × 1 L", 2, "10.10", "16.00", 40, 120, 88),
    ("EQP-401", "Milk jug stainless 600 ml", 3, "8.90", "17.00", 15, 40, 33),
    ("EQP-404", "Burr grinder", 3, "189.00", "289.00", 3, 6, 7),
    ("DRY-501", "Demerara sugar sticks (case)", 4, "12.80", "20.50", 25, 80, 59),
    ("DRY-502", "Drinking chocolate 2 kg", 4, "13.30", "21.80", 20, 60, 44),
]

# Deliveries already received: number, supplier index, ordered days ago, days late, lines
RECEIVED = [
    ("PO-296", 0, 96, 0, [("COF-101", 100), ("COF-102", 40)]),
    ("PO-299", 1, 88, 4, [("PKG-202", 60)]),
    ("PO-301", 2, 80, 0, [("DAI-301", 100)]),
    ("PO-304", 4, 74, 0, [("DRY-501", 60)]),
    ("PO-307", 1, 61, 6, [("PKG-205", 60)]),
    ("PO-309", 0, 58, 2, [("COF-110", 60)]),
    ("PO-311", 2, 47, 0, [("DAI-302", 80)]),
    ("PO-313", 1, 40, 0, [("PKG-201", 60)]),
    ("PO-315", 4, 33, 1, [("DRY-502", 40)]),
]

# category, department, monthly amount, recurring, description
MONTHLY_EXPENSES = [
    ("Rent", "Administration", 4200, True, "Warehouse rent", 1),
    ("Software", "Administration", 640, True, "Business software subscriptions", 3),
    ("Utilities", "Administration", 780, True, "Electricity and water", 9),
    ("Freight", "Inventory", 1850, False, "Outbound freight, first half", 12),
    ("Freight", "Inventory", 1720, False, "Outbound freight, second half", 24),
    ("Marketing", "Sales", 950, False, "Online advertising", 15),
    ("Maintenance", "Inventory", 420, False, "Van and equipment upkeep", 18),
]


class DemoBuilder:
    """Builds one sample company. Subclasses tell a different story with other values."""

    CUSTOMERS, SUPPLIERS, ITEMS = CUSTOMERS, SUPPLIERS, ITEMS
    RECEIVED, MONTHLY_EXPENSES = RECEIVED, MONTHLY_EXPENSES
    # number, supplier, status, ordered days ago, expected (days from today), lines
    OPEN_ORDERS = [
        ("PO-318", 1, "ordered", 20, -11, [("PKG-201", 120)]),
        ("PO-321", 2, "ordered", 2, 2, [("DAI-301", 240)]),
        ("PO-322", 4, "ordered", 3, 3, [("DRY-501", 80)]),
    ]
    # number, supplier, issued days ago, due (days from today), total, paid
    BILLS = [
        ("ACI-7781", 0, 62, -32, "2280.00", True), ("GFP-1190", 1, 40, -10, "1704.00", False),
        ("DVF-5520", 2, 24, 4, "2304.00", False), ("SDG-0846", 4, 12, 18, "1024.00", False),
        # The first bill again under a new number, after it was paid: a duplicate to catch.
        ("ACI-7781-R", 0, 3, 27, "2280.00", False),
    ]
    LARGEST_LINE = 26  # units of one item on an order
    ONE_OFF_COST = ("Maintenance", "Inventory", "Emergency cold-store repair", "1890.00")
    # days open, priority, status, category, subject, body
    OPEN_COMPLAINTS = [
        (9, "high", "escalated", "Delivery", "order arrived incomplete",
         "Two cases of cups were missing and we have had no reply."),
        (5, "normal", "in_progress", "Billing", "charged twice for one order",
         "The same order appears on two statements."),
        (1, "normal", "open", "Product", "beans past their best-before date",
         "One bag in the last delivery was out of date."),
    ]
    RESOLVED_DAYS_AGO = [20 + i * 14 for i in range(8)]
    # name, title, department, monthly salary
    STAFF = [
        ("Alex Moreau", "Warehouse lead", "Inventory", 3400),
        ("Chidi Nwosu", "Warehouse associate", "Inventory", 2600),
        ("Hana Sato", "Delivery driver", "Inventory", 2700),
        ("Leo Brandt", "Account manager", "Sales", 3600),
        ("Mina Farah", "Customer support", "Customer service", 2800),
        ("Ruth Adeyemi", "Bookkeeper", "Finance", 3500),
    ]
    OPENING = ("Warehouse associate", "Inventory", [
        {"label": "Forklift certificate", "required": True},
        {"label": "1 year of warehouse experience", "required": True},
        {"label": "Food-handling training", "required": False},
    ])
    # title, due (days from today), completed days ago, has document
    REQUIREMENTS = [
        ("Food storage self-inspection", -4, None, False),
        ("Vehicle insurance renewal", 9, None, True),
        ("Fire equipment check record", 24, None, False),
        ("Quarterly supplier review", -30, 33, True),
        ("Staff safety briefing record", 75, None, False),
    ]
    CAMPAIGNS = [
        ("Autumn blend launch", "Email", 70, "420.00", 18400, 1130, 21),
        ("Compostable range", "Search ads", 45, "1350.00", 52000, 1480, 17),
        ("Hotel outreach", "Social", 30, "780.00", 39500, 610, 5),
    ]
    LEADS = [
        ("Riverside Roasters", "proposal", 14500, -2), ("Quay House Hotel", "qualified", 9800, 1),
        ("Orchard Primary Café", "contacted", 3200, -5), ("Tide & Table", "new", 5400, -1),
        ("Maple Court Dining", "won", 7600, None),
    ]

    def __init__(self, db: Session, org: Organisation, today: date):
        self.db, self.org, self.today = db, org, today
        self.random = Random(20)
        self.left_overdue: set[int] = set()

    def add(self, model, **fields):
        row = model(organisation_id=self.org.id, origin="sample", **fields)
        self.db.add(row)
        return row

    def ago(self, days: int) -> date:
        return self.today - timedelta(days=days)

    def money(self, amount: float) -> Decimal:
        return Decimal(str(round(amount, 2)))

    def build(self, reviewer: User) -> None:
        self.contacts()
        self.stock()
        self.sales()
        self.payables()
        self.expenses()
        self.complaints()
        self.people(reviewer)
        self.compliance()
        self.marketing()

    def contacts(self) -> None:
        self.customers = [
            self.add(Customer, name=name, segment=segment, email=f"accounts{i}@customer.example")
            for i, (name, segment) in enumerate(self.CUSTOMERS, 1)
        ]
        self.suppliers = [
            self.add(Supplier, name=name, lead_time_days=lead, email=f"orders{i}@supplier.example")
            for i, (name, lead) in enumerate(self.SUPPLIERS, 1)
        ]
        self.db.flush()

    def stock(self) -> None:
        self.items = []
        self.on_hand = {}
        for sku, name, supplier, cost, price, point, reorder, on_hand in self.ITEMS:
            item = self.add(
                InventoryItem, sku=sku, name=name, supplier_id=self.suppliers[supplier].id,
                unit_cost=Decimal(cost), unit_price=Decimal(price), reorder_point=point,
                reorder_quantity=reorder,
            )
            self.items.append(item)
            self.on_hand[sku] = on_hand
        self.db.flush()

    def sales(self) -> None:
        """Six months of orders, each invoiced, with stock movements that reconcile."""
        sold = {item.id: 0 for item in self.items}
        self.orders = []
        first = month_start(self.today, 5)
        day, number = first, 2400
        while day <= self.today:
            if day.weekday() < 5:
                for _ in range(self.random.choice([1, 1, 2])):
                    number += 1
                    self.orders.append(self.order(day, number))
            day += timedelta(days=1)
        self.db.flush()
        invoices = [self.bill(o, self.growth(o.ordered_on), sold) for o in self.orders]
        self.db.flush()
        for invoice in invoices:
            self.settle(invoice)
        bought = self.deliveries()
        for item in self.items:
            opening = sold[item.id] + self.on_hand[item.sku] - bought.get(item.sku, 0)
            if opening:
                self.add(StockMovement, item_id=item.id, quantity=opening, reason="opening",
                         moved_on=first - timedelta(days=1))

    def growth(self, day: date) -> float:
        """How large orders are that day, compared with the first month."""
        return 1 + 0.05 * next(5 - back for back in range(6) if day >= month_start(self.today, back))

    def customer_for(self, day: date) -> Customer:
        return self.random.choice(self.customers)

    def attendance(self, position: int, back: int) -> str:
        return "absent" if self.random.random() < 0.04 else "present"

    def deliveries(self) -> dict[str, int]:
        """Past purchase orders with their stock movements. Returns the quantity per SKU."""
        by_sku = {item.sku: item for item in self.items}
        bought = {}
        for number, index, ordered, late, lines in self.RECEIVED:
            supplier = self.suppliers[index]
            expected = ordered - supplier.lead_time_days
            order = self.add(
                PurchaseOrder, number=number, supplier_id=supplier.id, status="received",
                ordered_on=self.ago(ordered), expected_on=self.ago(expected),
                received_on=self.ago(expected - late),
            )
            self.db.flush()
            for sku, quantity in lines:
                bought[sku] = bought.get(sku, 0) + quantity
                self.add(PurchaseOrderLine, order_id=order.id, item_id=by_sku[sku].id,
                         quantity=quantity, unit_cost=by_sku[sku].unit_cost)
                self.add(StockMovement, item_id=by_sku[sku].id, quantity=quantity,
                         reason="purchase", moved_on=order.received_on)
        return bought

    def order(self, day: date, number: int) -> SalesOrder:
        age = (self.today - day).days
        return self.add(
            SalesOrder, number=f"SO-{number}", ordered_on=day,
            customer_id=self.customer_for(day).id,
            promised_on=day + timedelta(days=5),
            status="delivered" if age > 5 else "shipped" if age > 2 else "placed",
            delivered_on=day + timedelta(days=4) if age > 5 else None,
        )

    def bill(self, order: SalesOrder, scale: float, sold: dict[int, int]) -> Invoice:
        day = order.ordered_on
        total = Decimal(0)
        for item in self.random.sample(self.items, 3):
            ceiling = 1 if item.unit_price > 100 else self.LARGEST_LINE
            quantity = max(1, round(self.random.randint(1, ceiling) * scale))
            self.add(SalesOrderLine, order_id=order.id, item_id=item.id, quantity=quantity,
                     unit_price=item.unit_price)
            total += quantity * item.unit_price
            if order.status != "placed":
                sold[item.id] += quantity
                self.add(StockMovement, item_id=item.id, quantity=-quantity, reason="sale",
                         moved_on=day + timedelta(days=2))
        return self.add(
            Invoice, number=order.number.replace("SO", "INV"), direction="receivable",
            customer_id=order.customer_id,
            sales_order_id=order.id, status="issued", issued_on=day,
            due_on=day + timedelta(days=30), total=total,
        )

    def settle(self, invoice: Invoice) -> None:
        """Most customers pay in about four weeks. Three invoices are left overdue."""
        age = (self.today - invoice.issued_on).days
        overdue = {66: Decimal("0"), 44: Decimal("0.4"), 36: Decimal("0")}
        for target, fraction in overdue.items():
            if target <= age <= target + 3 and target not in self.left_overdue:
                self.left_overdue.add(target)
                if fraction:
                    self.pay(invoice, (invoice.total * fraction).quantize(Decimal("0.01")), 30)
                return
        delay = self.random.randint(18, 29)
        if age >= delay:
            self.pay(invoice, invoice.total, delay)

    def pay(self, invoice: Invoice, amount: Decimal, delay: int) -> None:
        self.add(Payment, invoice_id=invoice.id, amount=amount,
                 paid_on=invoice.issued_on + timedelta(days=delay),
                 reference=f"BANK-{invoice.number}")

    def payables(self) -> None:
        by_sku = {item.sku: item for item in self.items}
        for number, supplier, status, ordered, expected, lines in self.OPEN_ORDERS:
            order = self.add(
                PurchaseOrder, number=number, supplier_id=self.suppliers[supplier].id,
                status=status, ordered_on=self.ago(ordered), expected_on=self.ago(-expected),
            )
            self.db.flush()
            for sku, quantity in lines:
                self.add(PurchaseOrderLine, order_id=order.id, item_id=by_sku[sku].id,
                         quantity=quantity, unit_cost=by_sku[sku].unit_cost)
        for number, supplier, issued, due, total, is_paid in self.BILLS:
            invoice = self.add(
                Invoice, number=number, direction="payable", status="issued",
                supplier_id=self.suppliers[supplier].id, issued_on=self.ago(issued),
                due_on=self.ago(-due), total=Decimal(total),
            )
            self.db.flush()
            if is_paid:
                self.pay(invoice, invoice.total, 28)

    def expenses(self) -> None:
        for back in range(5, -1, -1):
            start = month_start(self.today, back)
            for category, department, amount, recurring, description, day in self.MONTHLY_EXPENSES:
                variation = 1 if category == "Rent" else self.random.uniform(0.94, 1.08)
                incurred = start.replace(day=day)
                if incurred <= self.today:
                    self.add(Expense, category=category, department=department,
                             description=description, is_recurring=recurring,
                             amount=self.money(amount * variation), incurred_on=incurred)
        category, department, description, amount = self.ONE_OFF_COST
        self.add(Expense, category=category, department=department, description=description,
                 amount=Decimal(amount), incurred_on=self.ago(6))

    def complaint_order(self, age: int, subject: str) -> SalesOrder:
        return self.orders[-(age + 4)]

    def complaints(self) -> None:
        for i, (age, priority, status, category, subject, body) in enumerate(self.OPEN_COMPLAINTS, 1):
            order = self.complaint_order(age, subject)
            complaint = self.add(
                Complaint, reference=f"CMP-{140 + i}", customer_id=order.customer_id,
                sales_order_id=order.id, category=category, subject=subject, body=body,
                priority=priority, status=status, opened_on=self.ago(age),
            )
            self.db.flush()
            self.add(SupportTicket, reference=f"TKT-{510 + i}", customer_id=order.customer_id,
                     complaint_id=complaint.id, subject=subject.capitalize(), status="open")
        for i, opened in enumerate(self.RESOLVED_DAYS_AGO):
            order = self.orders[i * 5]
            complaint = self.add(
                Complaint, reference=f"CMP-{120 + i}", customer_id=order.customer_id,
                sales_order_id=order.id, category="Delivery", subject="late delivery",
                body="The delivery came after the promised date.", priority="normal",
                status="resolved", opened_on=self.ago(opened),
                resolved_on=self.ago(opened - self.random.randint(1, 4)),
            )
            self.db.flush()
            self.add(SupportTicket, reference=f"TKT-{480 + i}", customer_id=order.customer_id,
                     complaint_id=complaint.id, subject="Late delivery", status="closed",
                     satisfaction=self.random.randint(3, 5))

    def people(self, reviewer: User) -> None:
        employees = [
            self.add(Employee, employee_code=f"E-{i:03}", full_name=name, job_title=title,
                     department=department, monthly_salary=salary, started_on=self.ago(300 + i * 90))
            for i, (name, title, department, salary) in enumerate(self.STAFF, 1)
        ]
        title, department, criteria = self.OPENING
        opening = self.add(JobOpening, title=title, department=department, status="open",
                           criteria=criteria)
        self.db.flush()
        for i in range(1, 4):
            self.add(JobApplication, job_opening_id=opening.id, candidate_name=f"Sample Candidate {i}",
                     status="received", applied_on=self.ago(i * 3))
        for position, employee in enumerate(employees):
            for back in range(1, 29):
                day = self.ago(back)
                if day.weekday() < 5:
                    self.add(Attendance, employee_id=employee.id, work_date=day,
                             status=self.attendance(position, back))
        self.add(LeaveRequest, employee_id=employees[2].id, leave_type="Annual",
                 starts_on=self.ago(-14), ends_on=self.ago(-18), status="pending")
        self.add(LeaveRequest, employee_id=employees[4].id, leave_type="Annual",
                 starts_on=self.ago(40), ends_on=self.ago(37), status="approved",
                 decided_by_user_id=reviewer.id)

    def compliance(self) -> None:
        source = "Sample requirement, configured for this demo. Not a real legal obligation."
        for title, due, completed, has_document in self.REQUIREMENTS:
            requirement = self.add(
                ComplianceRequirement, title=title, source=source, due_on=self.ago(-due),
                completed_on=self.ago(completed) if completed else None,
            )
            if has_document:
                document = self.add(BusinessDocument, title=f"{title} (sample)",
                                    category="Compliance", document_date=self.ago(35))
                self.db.flush()
                self.add(ComplianceDocument, requirement_id=requirement.id,
                         document_id=document.id)

    def marketing(self) -> None:
        for name, channel, start, spend, seen, clicks, leads in self.CAMPAIGNS:
            self.add(MarketingCampaign, name=name, channel=channel, starts_on=self.ago(start),
                     ends_on=self.ago(start - 28), spend=Decimal(spend), impressions=seen,
                     clicks=clicks, leads_generated=leads)
        for name, stage, value, follow_up in self.LEADS:
            self.add(SalesLead, name=name, stage=stage, estimated_value=value, source="Website",
                     follow_up_on=None if follow_up is None else self.ago(follow_up))


def create_demo(db: Session, password: str, today: date | None = None) -> Organisation:
    org = Organisation(name=DEMO_NAME, currency="USD", timezone="UTC", is_demo=True)
    db.add(org)
    db.flush()
    password_hash = hash_password(password)
    users = [
        User(organisation_id=org.id, email=email, full_name=name, role_key=role,
             password_hash=password_hash)
        for email, name, role in DEMO_USERS
    ]
    db.add_all(users)
    db.flush()
    builder = DemoBuilder(db, org, today or local_today(org))
    builder.build(reviewer=users[0])
    audit_service.record(db, org.id, "demo.created", "Sample records were loaded")
    db.flush()
    return org


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the demo organisation.")
    parser.add_argument("--reset", action="store_true", help="delete and recreate the demo")
    args = parser.parse_args()
    with Session(get_engine()) as db:
        mine = (Organisation.is_demo, Organisation.name == DEMO_NAME)
        if db.scalar(select(Organisation.id).where(*mine)):
            if not args.reset:
                raise SystemExit("The demo already exists. Use --reset to recreate it.")
            db.execute(delete(Organisation).where(*mine))
        password = os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(9)
        create_demo(db, password)
        db.commit()
    print(f"Created {DEMO_NAME}. Password for every demo account: {password}")
    for email, _, role in DEMO_USERS:
        print(f"  {role:8} {email}")


if __name__ == "__main__":
    main()
