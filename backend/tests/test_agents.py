"""The agents, the task runner and what each role may see."""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select

from app.agents.base_agent import Inputs, OutputError, Recommendation, Result, make_table
from app.agents.customer_service import classify
from app.agents.finance import add_months
from app.agents.hr import evidence_for
from app.agents.registry import REGISTRY
from app.core.agents import AGENTS
from app.database.models import (
    AgentTask, AgentTaskDependency, AuditLog, Complaint, ComplianceRequirement, Customer, Expense,
    InventoryItem, Invoice, JobApplication, JobOpening, Organisation, Payment, PurchaseOrder,
    PurchaseOrderLine, StockMovement, Supplier, SupportTicket, User,
)
from app.seed import create_demo
from app.services import agent_service
from app.services.dashboard_service import local_today

EXAMPLE_INPUTS = {
    "read_invoice": {"text": "Invoice no: A-1\nTotal: 10.00"},
    "check_request": {"text": "Please pay invoice 7 today"},
    "classify_message": {"message": "My delivery is late"},
}
NEEDS_RECORDS = {"import_records", "log_complaint", "match_resume", "add_item", "update_stock",
                 "record_payment", "add_invoice", "add_bill", "add_expense", "resolve_complaint",
                 "add_requirement", "complete_requirement"}
ALL = [(a.key, c) for a in REGISTRY.values() for c in a.capabilities]


@pytest.fixture
def user(db, org):
    person = User(organisation_id=org.id, email="o@test.example", full_name="Olive Owner",
                  password_hash="x", role_key="owner")
    db.add(person)
    db.flush()
    return person


@pytest.fixture
def today(org):
    return local_today(org)


@pytest.fixture
def run(db, user):
    def _run(target, **inputs):
        task = agent_service.run_task(db, user, *target.split("."), inputs)
        assert task.status == "completed", task.error
        return task.result

    return _run


@pytest.fixture
def demo(client, db):
    create_demo(db, "a-demo-password")
    db.commit()

    def sign_in(role):
        response = client.post("/api/auth/login", json={
            "email": f"{role}@northfield.example", "password": "a-demo-password"})
        assert response.status_code == 200
        return client

    return sign_in


def figures(result):
    return {f["label"]: f["value"] for f in result["figures"]}


def rows(result, table=0):
    return result["tables"][table]["rows"]


# --- Every capability ------------------------------------------------------


def test_registry_matches_the_nine_agents():
    assert list(REGISTRY) == [a.key for a in AGENTS]
    assert len(REGISTRY) == 9


@pytest.mark.parametrize(("agent", "name"), ALL)
def test_works_with_no_records(db, user, agent, name):
    if name in NEEDS_RECORDS:
        pytest.skip("covered by its own test")
    task = agent_service.run_task(db, user, agent, name, EXAMPLE_INPUTS.get(name, {}))
    assert task.status == "completed", task.error


def test_everything_works_on_the_demo(demo):
    client = demo("owner")
    for agent, name in ALL:
        if name not in NEEDS_RECORDS:
            response = client.post(f"/api/agents/{agent}/tasks", json={
                "capability": name, "inputs": EXAMPLE_INPUTS.get(name, {})})
            assert response.status_code == 201, response.text
            assert response.json()["status"] == "completed", (name, response.json()["error"])


# --- Administration --------------------------------------------------------


def test_reads_an_invoice(run, add):
    add(Supplier, name="Dairyvale Foods")
    result = run("administration.read_invoice", text=(
        "Dairyvale Foods\nInvoice Number: DVF-5521\nInvoice date: 3 March 2026\n"
        "Due date: April 2, 2026\nSubtotal: 1,100.00\nTotal due: $1,234.50"))
    assert figures(result) == {
        "Invoice number": "DVF-5521", "Issue date": "2026-03-03", "Due date": "2026-04-02",
        "Total": "1234.50", "Matched to": "Dairyvale Foods",
    }


def test_invoice_text_is_not_stored_and_ambiguous_dates_are_skipped(db, user):
    task = agent_service.run_task(db, user, "administration", "read_invoice",
                                  {"text": "Invoice 77\nDate: 03/04/2026\nSecret phrase"})
    assert "Secret" not in str(task.inputs) + str(task.result)
    assert figures(task.result)["Issue date"] is None


def test_import_is_all_or_nothing(db, run):
    bad = run("administration.import_records", kind="customers",
              csv="name,email\nAcorn,a@x.example\n,b@x.example\nacorn,c@x.example")
    assert [r["line"] for r in rows(bad)] == [3, 4]
    assert db.scalar(select(func.count()).select_from(Customer)) == 0
    good = run("administration.import_records", kind="customers", csv="Name,Email\nAcorn,a@x.example")
    assert good["summary"] == "Imported 1 customer."
    assert db.scalar(select(Customer.origin)) == "user_provided"


def test_import_links_stock_and_invoices(db, run):
    run("administration.import_records", kind="suppliers", csv="name,lead_time_days\nMill,4")
    run("administration.import_records", kind="inventory", csv=(
        "sku,name,unit_cost,unit_price,reorder_point,reorder_quantity,on_hand,supplier\n"
        "A,Flour,2.50,4,10,20,8,mill"))
    run("administration.import_records", kind="invoices", csv=(
        "number,direction,party,issued_on,due_on,total\nX1,payable,Mill,2026-01-01,2026-01-31,50"))
    assert db.scalar(select(StockMovement.quantity)) == 8
    assert db.scalar(select(Invoice.total)) == 50
    unknown = run("administration.import_records", kind="invoices", csv=(
        "number,direction,party,issued_on,due_on,total\nX2,payable,Nope,2026-01-01,2026-01-31,5"))
    assert "no supplier named Nope" in rows(unknown)[0]["problem"]


@pytest.mark.parametrize("text", ["name", "wrong,columns\n1,2", "name\n\n", 'name\n"open', "a\x00b,c"])
def test_import_survives_odd_files(run, text):
    assert run("administration.import_records", kind="customers", csv=text)


def test_import_rejects_bad_numbers(run):
    head = "description,category,amount,incurred_on\n"
    for amount in ("-1", "0", "0.001", "nan", "1e99", "ten"):
        result = run("administration.import_records", kind="expenses",
                     csv=f"{head}Fuel,Travel,{amount},2026-01-01")
        assert result["summary"].startswith("Nothing was imported"), amount


def test_duplicates_and_missing_details(run, add):
    add(Customer, name="The Acorn Ltd", email="a@x.example", phone="020 1")
    add(Customer, name="Acorn", email="A@x.example", phone="0201")
    add(Supplier, name="Mill", email="m@x.example", phone="1", lead_time_days=0)
    found = run("administration.find_duplicates")
    assert [r["reason"] for r in rows(found)] == ["Same name, email, phone"]
    assert run("administration.missing_details")["tables"] == []


# --- Finance ---------------------------------------------------------------


@pytest.fixture
def invoice(add, today):
    customer = add(Customer, name="Acorn")
    supplier = add(Supplier, name="Mill")

    def _invoice(number, total, due_in, direction="receivable", paid=None, **fields):
        party = ({"customer_id": customer.id} if direction == "receivable"
                 else {"supplier_id": supplier.id})
        due = today + timedelta(days=due_in)
        row = add(Invoice, **{
            "number": number, "direction": direction, "status": "issued", "total": Decimal(total),
            "due_on": due, "issued_on": due - timedelta(days=30), **party, **fields})
        if paid:
            add(Payment, invoice_id=row.id, amount=Decimal(paid), paid_on=today)
        return row

    return _invoice


def test_overdue_uses_balance_and_dates(run, invoice):
    invoice("late", "100.10", -31, paid="40.05")
    invoice("due today", "70", 0)
    invoice("paid", "10", -5, paid="10")
    invoice("void", "10", -5, status="void")
    result = run("finance.overdue_payments")
    assert [(r["number"], r["late"], r["owed"]) for r in rows(result)] == [("late", 31, "60.05")]
    assert figures(result)["Owed in total"] == "130.05"
    assert [r["invoices"] for r in rows(result, 1)] == [0, 1, 0]


def test_reminders_are_drafts(run, invoice):
    invoice("L1", "50", -3)
    result = run("finance.draft_reminders")
    assert "L1: USD 50.00" in result["drafts"][0]["body"]
    assert result["recommendations"][0]["needs_approval"]


def test_cash_flow(run, invoice, add, today):
    invoice("in", "100", 5)
    invoice("beyond", "999", 31)
    invoice("overdue", "40", -1)
    invoice("out", "30", -2, direction="payable")
    add(Expense, description="Rent", category="Rent", amount=Decimal("20"), is_recurring=True,
        incurred_on=today - timedelta(days=20))
    result = run("finance.cash_flow", days=30)
    assert figures(result) == {"Expected in": "100.00", "Expected out": "50.00",
                               "Net movement": "50.00", "Overdue, not counted": "40.00"}


def test_months_are_clamped():
    from datetime import date
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)


def test_reconcile(run, invoice, add, today):
    invoice("over", "100", 5, paid="120")
    invoice("void", "10", 5, status="void", paid="10")
    twice = invoice("twice", "50", 5, paid="20")
    add(Payment, invoice_id=twice.id, amount=Decimal("20"), paid_on=today)
    found = {(r["number"], r["difference"]) for r in rows(run("finance.reconcile"))}
    assert found == {("over", "20.00"), ("void", "10.00"), ("twice", "20.00")}


# --- Inventory -------------------------------------------------------------


@pytest.fixture
def item(add, today):
    def _item(sku, on_hand, sold=0, on_order=0, supplier=None, **fields):
        row = add(InventoryItem, **{
            "sku": sku, "name": sku, "unit_cost": Decimal("2.50"), "unit_price": 5,
            "reorder_point": 10, "reorder_quantity": 20,
            "supplier_id": supplier.id if supplier else None, **fields})
        if on_hand + sold:
            add(StockMovement, item_id=row.id, quantity=on_hand + sold, reason="opening",
                moved_on=today - timedelta(days=200))
        if sold:
            add(StockMovement, item_id=row.id, quantity=-sold, reason="sale",
                moved_on=today - timedelta(days=3))
        if on_order:
            order = add(PurchaseOrder, number=f"PO-{sku}", supplier_id=supplier.id,
                        status="ordered", expected_on=today - timedelta(days=2))
            add(PurchaseOrderLine, order_id=order.id, item_id=row.id, quantity=on_order,
                unit_cost=1)
        return row

    return _item


def test_reorder_plan_asks_other_agents(db, user, item, add, invoice):
    mill = db.scalar(select(Supplier))
    mill.lead_time_days = 14
    invoice("P1", "80", -3, direction="payable")
    item("low", 5, sold=112, supplier=mill)  # 2 a day: needs 10 + 28 - 5 = 33, so two packs
    item("covered", 0, on_order=50, supplier=mill)
    item("fine", 11)
    task = agent_service.run_task(db, user, "inventory", "reorder_plan", {})
    assert [(r["item"], r["quantity"], r["cost"]) for r in rows(task.result)] == [
        ("low", "40.000", "100.00")]
    assert any("covered is low but 50 are already on order" in n for n in task.result["notes"])
    assert any("overdue balance with Mill" in r["text"] for r in task.result["recommendations"])
    children = db.scalars(select(AgentTask).where(AgentTask.parent_id == task.id)).all()
    assert {(c.agent_key, c.requested_by_agent, c.status) for c in children} == {
        ("administration", "inventory", "completed"), ("finance", "inventory", "completed")}
    links = db.scalars(select(AgentTaskDependency.depends_on_id).where(
        AgentTaskDependency.task_id == task.id))
    assert set(links) == {c.id for c in children}


def test_reorder_plan_includes_items_that_sell_out_before_a_delivery(run, item, add):
    mill = add(Supplier, name="Mill", lead_time_days=21)
    item("soon", 14, sold=56, supplier=mill)  # above its reorder point, but only 14 days left
    item("later", 30, sold=56, supplier=mill)
    item("on its way", 14, sold=56, on_order=40, supplier=mill)
    result = run("inventory.reorder_plan")
    assert [r["item"] for r in rows(result)] == ["soon"]
    assert [p["title"] for p in result["proposals"]] == ["Order 1 item from Mill"]


def test_stock_forecast(run, item, today):
    item("a", 10, sold=56)  # one a day
    row = rows(run("inventory.demand_forecast", days=30))[0]
    assert (row["forecast"], row["runs_out"]) == ("30", str(today + timedelta(days=10)))


def test_supplier_performance(run, add, today):
    mill = add(Supplier, name="Mill")
    for number, status, expected, received in [
        ("1", "received", 20, 20), ("2", "received", 20, 16), ("3", "ordered", 2, None),
        ("4", "ordered", -5, None),
    ]:
        add(PurchaseOrder, number=number, supplier_id=mill.id, status=status,
            expected_on=today - timedelta(days=expected),
            received_on=None if received is None else today - timedelta(days=received))
    row = rows(run("inventory.supplier_performance"))[0]
    assert (row["orders"], row["late"], row["on_time"], row["average_late"], row["open"]) == (
        3, 2, "33", "3.0", 2)


# --- Customer service, HR and compliance -----------------------------------


@pytest.mark.parametrize(("text", "expected"), [
    ("My delivery still has not arrived", ("Delivery", "normal")),
    ("You charged me twice, I want a refund immediately", ("Billing", "high")),
    ("My order arrived damaged and I want a refund", ("Product", "normal")),
    ("Parcel arrived broken, please help asap", ("Product", "high")),
    ("The illustrated guide was lovely", ("Other", "normal")),
])
def test_classification(text, expected):
    assert classify(text)[:2] == expected


def test_logging_a_complaint(db, run, add):
    customer = add(Customer, name="Acorn")
    first = run("customer_service.log_complaint", customer_id=customer.id, subject="Late delivery",
                message="It never arrived")
    run("customer_service.log_complaint", customer_id=str(customer.id), subject="Again",
        message="Second one")
    assert "CMP-101" in first["summary"]
    assert set(db.scalars(select(Complaint.reference))) == {"CMP-101", "CMP-102"}
    assert db.scalar(select(func.count()).select_from(SupportTicket)) == 2


def test_resume_matching_quotes_evidence_and_decides_nothing(db, run, add, today):
    opening = add(JobOpening, title="Clerk", department="Admin", status="open", criteria=[
        {"label": "Forklift certificate", "required": True},
        {"label": "3 years of warehouse experience", "required": True}])
    add(JobApplication, job_opening_id=opening.id, candidate_name="C", status="received",
        applied_on=today)
    result = run("hr.match_resume", opening_id=opening.id,
                 resume="Certified forklift driver, certificate 2021.\n2 years warehouse experience.")
    assert [(r["found"], bool(r["evidence"])) for r in rows(result)] == [
        ("Mentioned", True), ("Not found", False)]
    assert db.scalar(select(JobApplication.status)) == "received"


def test_years_of_experience():
    assert evidence_for("1 year of warehouse experience", "4 years experience in a warehouse")


def test_hr_cannot_recommend_an_outcome():
    result = Result(summary="x", recommendations=[Recommendation(text="Reject this candidate")])
    with pytest.raises(OutputError):
        REGISTRY["hr"].validate_output(result)


def test_compliance_shows_sources(run, add, today):
    add(ComplianceRequirement, title="Check", source="Policy 4", due_on=today - timedelta(days=1))
    result = run("compliance.calendar")
    assert (rows(result)[0]["source"], rows(result)[0]["document"]) == ("Policy 4", "Missing")
    assert len(rows(run("compliance.missing_documents"))) == 1


# --- Runner ----------------------------------------------------------------


def test_wrong_totals_are_caught():
    table = make_table("T", [("a", "A", "money")], [{"a": Decimal(1)}], totals={"a": Decimal(2)})
    with pytest.raises(OutputError):
        REGISTRY["finance"].validate_output(Result(summary="x", tables=[table]))


def test_a_failed_task_is_recorded_and_undone(db, user, monkeypatch):
    def broken(self, ctx, inputs):
        ctx.db.add(Customer(organisation_id=ctx.org_id, name="Half-written"))
        ctx.db.flush()
        raise RuntimeError("private detail")

    monkeypatch.setattr(type(REGISTRY["finance"]), "reconcile", broken)
    task = agent_service.run_task(db, user, "finance", "reconcile", {})
    assert (task.status, task.result) == ("failed", None)
    assert "private detail" not in task.error
    assert db.scalar(select(func.count()).select_from(Customer)) == 0


def test_a_failed_contributor_does_not_stop_the_task(db, user, monkeypatch):
    def broken(self, ctx, inputs):
        raise RuntimeError

    monkeypatch.setattr(type(REGISTRY["hr"]), "workforce_costs", broken)
    task = agent_service.run_task(db, user, "business_intelligence", "explain_costs", {})
    assert task.status == "completed"
    assert any("Employee & HR couldn't answer" in note for note in task.result["notes"])


# --- API and permissions ---------------------------------------------------


def test_roles(demo):
    client = demo("owner")
    owned = client.post("/api/agents/inventory/tasks", json={"capability": "reorder_plan"}).json()
    assert len(owned["contributions"]) == 2
    assert client.get("/api/activity?limit=1").json()["items"][0]["actor_type"] == "agent"

    client = demo("staff")
    assert client.get(f"/api/tasks/{owned['id']}").status_code == 404
    for agent, name in [("finance", "reconcile"), ("hr", "attendance_summary"),
                        ("administration", "import_records")]:
        response = client.post(f"/api/agents/{agent}/tasks", json={"capability": name})
        assert response.status_code == 403
    plan = client.post("/api/agents/inventory/tasks", json={"capability": "reorder_plan"}).json()
    assert plan["result"]["figures"] == []
    assert "cost" not in plan["result"]["tables"][0]["rows"][0]
    assert [c["agent_key"] for c in plan["contributions"]] == ["administration"]
    assert any("Finance & Payment wasn't consulted" in n for n in plan["result"]["notes"])
    assert {t["requested_by"] for t in client.get("/api/tasks").json()["items"]} == {
        "Sam Okoro", "Inventory & Supplier"}


def test_requests_are_checked(demo):
    client = demo("owner")
    url = "/api/agents/finance/tasks"
    bad = client.post(url, json={"capability": "cash_flow", "inputs": {"days": 1}})
    assert bad.status_code == 422 and "days" in bad.json()["error"]["fields"]
    assert client.post(url, json={"capability": "__init__"}).status_code == 404
    assert client.post("/api/agents/nobody/tasks", json={"capability": "x"}).status_code == 404
    assert client.get("/api/agents/nobody").status_code == 404
    foreign = client.post("/api/agents/customer_service/tasks", json={
        "capability": "log_complaint",
        "inputs": {"customer_id": 999999, "subject": "Hello", "message": "Hello there"}})
    assert "customer_id" in foreign.json()["error"]["fields"]
    assert client.get("/api/tasks").json()["items"] == []


def test_agent_pages_and_paging(demo):
    client = demo("owner")
    agent = client.get("/api/agents/hr").json()
    fields = {f["name"]: f for c in agent["capabilities"] for f in c["fields"]}
    assert fields["opening_id"]["options"][0]["label"] == "Warehouse associate"
    for _ in range(3):
        client.post("/api/agents/finance/tasks", json={"capability": "reconcile"})
    page = client.get("/api/tasks?agent=finance&limit=2").json()
    rest = client.get(f"/api/tasks?agent=finance&before={page['next_before']}").json()
    assert (len(page["items"]), len(rest["items"])) == (2, 1)
    finance = next(a for a in client.get("/api/agents").json() if a["key"] == "finance")
    assert (finance["completed"], finance["works_with"]) == (
        3, ["administration", "inventory", "sales_marketing", "business_intelligence", "risk"])


def test_other_organisations_cannot_see_tasks(client, db, demo):
    from tests.test_auth import ACCOUNT

    task = demo("owner").post("/api/agents/finance/tasks", json={"capability": "reconcile"}).json()
    client.post("/api/auth/logout")
    client.post("/api/auth/register", json=ACCOUNT)
    assert client.get(f"/api/tasks/{task['id']}").status_code == 404
    assert client.get("/api/tasks").json()["items"] == []


def test_an_organisation_with_tasks_can_be_deleted(demo, db):
    demo("owner").post("/api/agents/inventory/tasks", json={"capability": "reorder_plan"})
    db.execute(delete(Organisation).where(Organisation.is_demo))
    assert db.scalar(select(func.count()).select_from(AgentTask)) == 0
    assert db.scalar(select(func.count()).select_from(AuditLog)) == 0
