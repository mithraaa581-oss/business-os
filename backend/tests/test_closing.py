"""Finishing what the agents find: recording what happened, and emailing what was approved."""

import smtplib
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.database.models import (
    Approval, AuditLog, BusinessDocument, Complaint, ComplianceRequirement, Customer, Expense, Invoice,
    Organisation, Payment, PurchaseOrder, SupportTicket,
)
from app.services import email_service
from tests.test_approvals import decide, propose, sign_in  # noqa: F401

URL = "/api/approvals"


@pytest.fixture
def owner(sign_in):  # noqa: F811
    return sign_in("owner")


def save(client, target, **inputs):
    agent, name = target.split(".")
    return client.post(f"/api/agents/{agent}/tasks", json={"capability": name, "inputs": inputs})


def problems(response):
    assert response.status_code == 422, response.text
    return response.json()["error"]["fields"]


def titles(client):
    return " | ".join(a["title"] for a in client.get("/api/dashboard").json()["alerts"])


def options(client, agent, name, field):
    found = next(c for c in client.get(f"/api/agents/{agent}").json()["capabilities"] if c["key"] == name)
    return {o["value"]: o["label"] for f in found["fields"] if f["name"] == field for o in f["options"]}


def day(client):
    from datetime import date
    return date.fromisoformat(client.get("/api/dashboard").json()["today"])


def late_invoice(client, db):
    row = client.post("/api/agents/finance/tasks", json={"capability": "overdue_payments"}).json()[
        "result"]["tables"][0]["rows"][0]
    return db.scalar(select(Invoice).where(Invoice.number == row["number"])), Decimal(str(row["owed"]))


def test_a_payment_clears_the_warning(owner, db):
    invoice, owed = late_invoice(owner, db)
    assert invoice.number in titles(owner)
    assert "owes you" in options(owner, "finance", "record_payment", "invoice_id")[str(invoice.id)]
    part = save(owner, "finance.record_payment", invoice_id=str(invoice.id), amount="10", paid_on="", reference="")
    assert part.status_code == 201, part.text
    assert "still owed" in part.json()["result"]["summary"] and invoice.number in titles(owner)
    too_much = save(owner, "finance.record_payment", invoice_id=invoice.id, amount=str(owed))
    assert "still owed" in problems(too_much)["amount"]
    future = save(owner, "finance.record_payment", invoice_id=invoice.id,
                  paid_on=str(day(owner) + timedelta(days=2)))
    assert "paid_on" in problems(future)
    rest = save(owner, "finance.record_payment", invoice_id=invoice.id, amount="")
    assert "paid in full" in rest.json()["result"]["summary"] and invoice.number not in titles(owner)
    assert db.scalar(select(func.sum(Payment.amount)).where(Payment.invoice_id == invoice.id)) == invoice.total
    assert "invoice_id" in problems(save(owner, "finance.record_payment", invoice_id=invoice.id))
    assert str(invoice.id) not in options(owner, "finance", "record_payment", "invoice_id")


def test_add_an_invoice_for_a_new_customer(owner, db):
    due = str(day(owner) + timedelta(days=14))
    good = {"number": "NEW-1", "total": "250.50", "due_on": due, "issued_on": "", "party_id": "",
            "new_name": "Corner Shop", "new_email": "hi@corner.example"}
    assert save(owner, "finance.add_invoice", **good).status_code == 201
    invoice = db.scalar(select(Invoice).where(Invoice.number == "NEW-1"))
    customer = db.get(Customer, invoice.customer_id)
    assert (customer.name, customer.email, invoice.total) == ("Corner Shop", "hi@corner.example", Decimal("250.50"))
    assert (invoice.direction, invoice.origin) == ("receivable", "user_provided")
    for change, field in [
        ({}, "number"), ({"number": "NEW-2"}, "new_name"), ({"number": "NEW-2", "new_name": ""}, "party_id"),
        ({"number": "NEW-2", "party_id": customer.id}, "party_id"), ({"number": "NEW-2", "total": "0"}, "total"),
        ({"number": "NEW-2", "new_name": "", "party_id": 10**8}, "party_id"),
        ({"number": "NEW-2", "due_on": "2020-01-01"}, "due_on"), ({"new_email": "nope"}, "new_email"),
    ]:
        assert field in problems(save(owner, "finance.add_invoice", **{**good, **change})), change


def test_a_repeated_bill_is_pointed_out(owner):
    good = {"total": "99", "due_on": str(day(owner)), "new_name": "Fresh Supplies"}
    first = save(owner, "finance.add_bill", number="B-1", **good).json()["result"]
    supplier = next(k for k, v in options(owner, "finance", "add_bill", "party_id").items() if v == "Fresh Supplies")
    second = save(owner, "finance.add_bill", number="B-2", **{**good, "new_name": "", "party_id": supplier}).json()["result"]
    assert not first["recommendations"] and "B-1" in second["recommendations"][0]["text"]


def test_an_expense_keeps_the_category_on_record(owner, db):
    category = db.scalar(select(Expense.category).limit(1))
    assert save(owner, "finance.add_expense", description="Test", category=category.upper(), amount="5",
                incurred_on="", recurring="no").status_code == 201
    assert db.scalar(select(Expense).where(Expense.description == "Test")).category == category


def test_a_solved_complaint_leaves_the_list(owner, db):
    before = options(owner, "customer_service", "resolve_complaint", "complaint_id")
    chosen = next(iter(before))
    done = save(owner, "customer_service.resolve_complaint", complaint_id=chosen, satisfaction="4")
    assert done.status_code == 201, done.text
    complaint = db.get(Complaint, int(chosen))
    assert complaint.status == "resolved" and complaint.resolved_on
    assert all(t.status == "closed" for t in db.scalars(select(SupportTicket).where(
        SupportTicket.complaint_id == complaint.id)))
    assert chosen not in options(owner, "customer_service", "resolve_complaint", "complaint_id")
    assert "complaint_id" in problems(save(owner, "customer_service.resolve_complaint", complaint_id=chosen))


def test_a_deadline_can_be_added_finished_and_repeated(owner, db):
    today = day(owner)
    assert save(owner, "compliance.add_requirement", title="Renew licence", due_on=str(today - timedelta(days=1)),
                source="Council letter", needs_document="yes").status_code == 201
    assert "Renew licence" in titles(owner)
    first = db.scalar(select(ComplianceRequirement).where(ComplianceRequirement.title == "Renew licence"))
    done = {"requirement_id": first.id, "document": "", "next_due_on": str(today + timedelta(days=365))}
    assert "document" in problems(save(owner, "compliance.complete_requirement", **done))
    assert "next_due_on" in problems(save(owner, "compliance.complete_requirement", **{
        **done, "document": "Licence 12", "next_due_on": str(today)}))
    assert save(owner, "compliance.complete_requirement", **{**done, "document": "Licence 12"}).status_code == 201
    assert "Renew licence" not in titles(owner)
    assert db.scalar(select(BusinessDocument).where(BusinessDocument.title == "Licence 12"))
    dates = db.scalars(select(ComplianceRequirement.due_on).where(ComplianceRequirement.title == "Renew licence",
                                                                 ComplianceRequirement.completed_on.is_(None))).all()
    assert dates == [today + timedelta(days=365)]


def test_staff_cannot_record_money(sign_in):  # noqa: F811
    staff = sign_in("staff")
    for target in ("finance.record_payment", "finance.add_bill", "compliance.add_requirement"):
        assert save(staff, target).status_code == 403


# --- Email -----------------------------------------------------------------


class Mailbox:
    """Stands in for the mail server. Nothing leaves the computer in a test."""

    def __init__(self):
        self.sent, self.fails, self.steps = [], None, []

    def __call__(self, *_args, **_kwargs):
        if isinstance(self.fails, ConnectionRefusedError):
            raise self.fails
        return self

    def starttls(self, context):
        assert context.check_hostname
        self.steps.append("encrypted")

    def login(self, user, password):
        self.steps.append(("signed in", password))
        if isinstance(self.fails, smtplib.SMTPAuthenticationError):
            raise self.fails

    def send_message(self, message):
        if self.fails:
            raise self.fails
        self.sent.append(message)

    def quit(self):
        pass

    close = quit


@pytest.fixture
def mail(monkeypatch):
    box = Mailbox()
    monkeypatch.setattr(smtplib, "SMTP", box)

    def configure(**extra):
        values = {"smtp_host": "mail.test", "smtp_port": 587, "smtp_user": "u", "smtp_password": "ab cd",
                  "email_from": "shop@mail.test", "email_test_to": "", "email_organisations": "",
                  "environment": "development", **extra}
        monkeypatch.setattr(email_service, "Settings", lambda: Settings(**values))
        return box

    return configure


def make_real(db):
    """The demo's records, but as a real organisation with a real-looking address."""
    db.scalar(select(Organisation).where(Organisation.is_demo)).is_demo = False
    db.commit()


def email(client, approval, to=None):
    return client.post(f"{URL}/{approval['id']}/email", json={"to": to})


def test_nothing_is_emailed_before_approval_and_only_once_after(owner, db, mail):
    box = mail()
    make_real(db)
    found = propose(owner, "finance.draft_reminders")
    assert email(owner, found, "a@shop.com").status_code == 409 and not box.sent
    body = decide(owner, found, body="Please pay.").json()["body"]
    done = email(owner, found, "a@shop.com")
    assert done.status_code == 200 and done.json()["status"] == "done"
    message, = box.sent
    assert (message["To"], message.get_content().strip()) == ("a@shop.com", body)
    assert "Invoice" in message["Subject"] and "Remind" not in message["Subject"]
    assert "owner@northfield.example" in message["Reply-To"] and "Northfield" in message["From"]
    assert box.steps == ["encrypted", ("signed in", "abcd")]
    assert email(owner, found, "a@shop.com").status_code == 409 and len(box.sent) == 1
    assert db.scalar(select(AuditLog.summary).where(AuditLog.action == email_service.SENT))


def test_emailing_an_order_counts_as_ordering(owner, db, mail):
    box = mail()
    make_real(db)
    found = propose(owner, "inventory.reorder_plan")
    decide(owner, found)
    assert email(owner, found, "a@supplier.com").status_code == 200
    order = db.scalar(select(PurchaseOrder).order_by(PurchaseOrder.id.desc()))
    assert order.status == "ordered" and order.number in box.sent[0]["Subject"]


def test_a_demo_only_ever_sends_tests(owner, mail):
    mail()
    found = propose(owner, "finance.draft_reminders")
    decide(owner, found)
    assert owner.get(URL).json()[0]["email_mode"] == "off"
    assert email(owner, found, "real@person.com").status_code == 409
    box = mail(email_test_to="me@mail.test")
    assert email(owner, found, "real@person.com").json()["status"] == "done"
    message, = box.sent
    assert message["To"] == "me@mail.test" and message["Subject"].startswith("[Test]")
    assert "real@person.com, who has not received it" in message.get_content()


def test_a_test_does_not_count_as_sent_for_a_real_business(owner, db, mail):
    box = mail(email_test_to="me@mail.test")
    make_real(db)
    found = propose(owner, "inventory.reorder_plan")
    decide(owner, found)
    assert email(owner, found).json()["status"] == "approved" and len(box.sent) == 1
    assert db.scalar(select(PurchaseOrder.status).order_by(PurchaseOrder.id.desc())) == "draft"


def test_a_reminder_is_not_emailed_once_paid(owner, db, mail):
    box = mail()
    make_real(db)
    found = propose(owner, "finance.draft_reminders")
    decide(owner, found)
    for number in db.get(Approval, found["id"]).payload["invoices"]:
        invoice = db.scalar(select(Invoice).where(Invoice.number == number))
        assert save(owner, "finance.record_payment", invoice_id=invoice.id).status_code == 201
    response = email(owner, found, "a@shop.com")
    assert response.status_code == 409 and "has been paid" in response.text and not box.sent


@pytest.mark.parametrize(("fault", "words"), [
    (smtplib.SMTPAuthenticationError(535, b"no"), "refused the sign-in"),
    (ConnectionRefusedError(), "couldn't be reached"),
    (smtplib.SMTPRecipientsRefused({}), "Check the address"),
    (smtplib.SMTPServerDisconnected("gone"), "may or may not"),
    (TimeoutError(), "may or may not"),
])
def test_a_failed_email_is_not_marked_as_sent(owner, db, mail, fault, words):
    mail().fails = fault
    make_real(db)
    found = propose(owner, "finance.draft_reminders")
    decide(owner, found)
    response = email(owner, found, "a@shop.com")
    assert response.status_code == 502 and words in response.json()["error"]["message"]
    assert owner.get(URL).json()[0]["status"] == "approved"


def test_who_may_send(owner, sign_in, db, mail, monkeypatch):  # noqa: F811
    make_real(db)
    org = db.scalar(select(Organisation))
    found = propose(owner, "inventory.reorder_plan")
    decide(owner, found)
    mail(environment="production")
    assert email(owner, found, "a@shop.com").status_code == 409
    mail(environment="production", email_organisations=f"1000000, {org.id}")
    assert "made-up" in email(owner, found, "a@customer.example").json()["error"]["message"]
    assert email(sign_in("staff"), found, "a@shop.com").status_code in (403, 404)
    sign_in("owner")
    monkeypatch.setattr(email_service, "DAILY_LIMIT", 0)
    assert email(owner, found, "a@shop.com").status_code == 429
