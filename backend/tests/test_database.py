from datetime import date

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.database.models import AuditLog, Customer, Invoice, JobApplication, JobOpening, Organisation
from app.services import audit_service

DAY = date(2026, 3, 1)


def test_a_record_cannot_link_to_another_organisation(db, add):
    other = Organisation(name="Other", currency="USD", timezone="UTC")
    db.add(other)
    db.flush()
    foreign_customer = add(Customer, name="Theirs", organisation_id=other.id)
    with pytest.raises(IntegrityError):
        add(Invoice, number="1", direction="receivable", customer_id=foreign_customer.id,
            status="issued", issued_on=DAY, due_on=DAY, total=10)


def test_hiring_outcomes_need_a_named_person(add):
    opening = add(JobOpening, title="Clerk", department="HR", status="open")
    with pytest.raises(IntegrityError, match="human_decision"):
        add(JobApplication, job_opening_id=opening.id, candidate_name="C", status="declined",
            applied_on=DAY)


@pytest.mark.parametrize(
    "statement", ["UPDATE audit_logs SET summary = 'x'", "DELETE FROM audit_logs"]
)
def test_audit_log_cannot_be_changed(db, org, statement):
    audit_service.record(db, org.id, "test", "Original")
    db.flush()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text(statement))


def test_deleting_an_organisation_removes_its_audit_log(db, org):
    audit_service.record(db, org.id, "test", "Original")
    db.flush()
    db.execute(delete(Organisation).where(Organisation.id == org.id))
    assert db.scalars(select(AuditLog).where(AuditLog.organisation_id == org.id)).all() == []


def test_activity_pages_do_not_overlap(client, db):
    from tests.test_auth import ACCOUNT

    client.post("/api/auth/register", json=ACCOUNT)
    org_id = client.get("/api/auth/me").json()["organisation"]["id"]
    for i in range(4):
        audit_service.record(db, org_id, "test", f"Entry {i}")
        db.flush()
    first = client.get("/api/activity?limit=3").json()
    second = client.get(f"/api/activity?limit=3&before={first['next_before']}").json()
    assert [e["summary"] for e in first["items"]] == ["Entry 3", "Entry 2", "Entry 1"]
    assert [e["summary"] for e in second["items"]] == ["Entry 0", "Acme was created"]
    assert second["next_before"] is None
