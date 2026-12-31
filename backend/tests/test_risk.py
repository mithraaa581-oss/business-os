"""The Risk & Fraud agent: duplicate bills, payment requests and unusual bills."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.database.models import Invoice, Payment, PurchaseOrder, Supplier
from app.services.alert_service import find_alerts
from tests.test_agents import demo, figures, rows, run, today, user  # noqa: F401


@pytest.fixture
def supplier(add):
    return add(Supplier, name="Altura Coffee", email="orders@altura.example")


@pytest.fixture
def bill(add, supplier, today):  # noqa: F811
    def _bill(number, issued, total="100.00", paid=None, status="issued", owner=supplier):
        found = add(Invoice, number=number, direction="payable", supplier_id=owner.id,
                    status=status, issued_on=today - timedelta(days=issued),
                    due_on=today + timedelta(days=20), total=Decimal(total))
        if paid:
            add(Payment, invoice_id=found.id, amount=Decimal(paid), paid_on=today)
        return found

    return _bill


@pytest.mark.parametrize(("first", "second", "gap", "expected"), [
    ("ACI-77", "aci 77-R", 60, "critical"),  # the same number, however far apart
    ("ACI-77", "ACI-78", 6, "warning"),
    ("ACI-77", "ACI-78", 7, None),  # a regular weekly bill
])
def test_duplicate_rule(db, org, bill, today, first, second, gap, expected):  # noqa: F811
    bill(first, gap + 1)
    later = bill(second, 1)
    found = [a for a in find_alerts(db, org.id, today, True) if a.kind == "duplicate_bill"]
    assert [(a.id, a.severity) for a in found] == (
        [(f"duplicate_bill-{later.id}", expected)] if expected else [])
    assert not find_alerts(db, org.id, today, False)


def test_not_duplicates(run, add, bill):  # noqa: F811
    bill("A-1", 3)
    bill("A-1B", 2, total="100.01")
    bill("A-1C", 2, status="void")
    bill("A-1D", 2, owner=add(Supplier, name="Birch"))
    assert run("risk.duplicate_bills")["proposals"] == []


def test_only_the_unpaid_part_is_worth_holding(run, bill):  # noqa: F811
    bill("A-1", 9, paid="100.00")
    bill("A-1R", 5, paid="30.00")
    bill("B-1", 9, total="50.00")
    bill("B-1R", 5, total="50.00")
    result = run("risk.duplicate_bills")
    assert figures(result) == {"Possible duplicates": 2, "Not paid yet, worth holding": "120.00"}
    texts = [p["data"]["body"] for p in result["proposals"]]
    assert sum("refund" in t for t in texts) == 1 and sum("hold the second" in t for t in texts) == 1


def check(run, text):  # noqa: F811
    result = run("risk.check_request", text=text)
    return [r["sign"] for r in rows(result)] if result["tables"] else []


def test_a_fraudulent_request(run, bill):  # noqa: F811
    bill("ACI-77", 40, paid="100.00")
    signs = check(run, (
        "From: billing@a1tura.example\nAltura Coffee here. Our bank details have changed. Pay "
        "ACI-77 to the new account within 24 hours. Please do not call the office."))
    assert len(signs) == 5
    assert "The email address imitates the one on record for Altura Coffee" in signs
    assert "Invoice ACI-77 is already paid in full" in signs


def test_an_ordinary_request_is_not_called_safe(run, bill):  # noqa: F811
    bill("ACI-78", 4)
    text = ("From: orders@altura.example\nAltura Coffee invoice ACI-78 is attached. "
            "Our bank details are unchanged. Call us with any questions.")
    assert check(run, text) == []
    assert "doesn't prove" in run("risk.check_request", text=text)["summary"]


def test_a_public_mailbox_has_to_match_exactly(run, add):  # noqa: F811
    add(Supplier, name="Birch", email="birch.wood@gmail.com")
    assert check(run, "From birch.wood@gmail.com: Birch invoice attached") == []
    assert check(run, "From stranger99@gmail.com: Birch invoice attached") == [
        "The email address isn't the one on record for Birch"]


def test_the_message_is_not_stored(db, user):  # noqa: F811
    from app.services import agent_service
    task = agent_service.run_task(db, user, "risk", "check_request",
                                  {"text": "Secret phrase, pay urgently"})
    assert "Secret" not in str(task.inputs) + str(task.result)


def test_unusual_bills(run, add, bill, supplier, today):  # noqa: F811
    for number, issued, total in [("1", 90, "100"), ("2", 60, "110"), ("3", 30, "90")]:
        bill(number, issued, total)
    bill("4", 3, "200")
    bill("5", 2, "199.99")
    add(PurchaseOrder, number="PO-1", supplier_id=supplier.id, status="received",
        ordered_on=today - timedelta(days=95))
    bill("6", 1, "10", owner=add(Supplier, name="Unknown Ltd"))
    found = rows(run("risk.unusual_bills"))
    assert [(r["number"], r["reason"]) for r in found] == [
        ("6", "No earlier order on record"), ("4", "2.0 times the usual bill")]


def test_the_demo_duplicate_goes_through_approval(demo):  # noqa: F811
    client = demo("owner")
    task = client.post("/api/agents/risk/tasks", json={
        "capability": "duplicate_bills", "inputs": {}}).json()
    assert [r["number"] for r in rows(task["result"])] == ["ACI-7781-R"]
    sent = client.post("/api/approvals", json={"task_id": task["id"], "proposal": 0})
    assert sent.status_code == 201, sent.text
    url = f"/api/approvals/{sent.json()['id']}"
    assert client.post(f"{url}/decision", json={"approve": True}).json()["status"] == "approved"
    assert client.post(f"{url}/sent").json()["status"] == "done"


def test_the_full_check_asks_other_agents(demo):  # noqa: F811
    task = demo("owner").post("/api/agents/risk/tasks", json={
        "capability": "risk_check", "inputs": {}}).json()
    assert len({r["agent"] for r in rows(task["result"])}) == 4


def test_staff_cannot_use_it(demo):  # noqa: F811
    response = demo("staff").post("/api/agents/risk/tasks", json={
        "capability": "duplicate_bills", "inputs": {}})
    assert response.status_code == 403
