"""Private copies of the demo business, one per visitor.

Each visit gets its own organisation, so visitors can't see or change each other's demo, and demo
records can't reach a real organisation: the database separates them like any other two companies.
"""

import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import hash_password
from app.database.models import Organisation, User
from app.seed_nexora import NEXORA_NAME, NexoraBuilder
from app.services import approval_service, audit_service, workflow_service
from app.services.agent_service import run_task
from app.services.dashboard_service import local_today

KEPT_FOR = timedelta(hours=24)
MAX_VISITS = 60
PEOPLE = [("Alex Carter", "owner"), ("Dana Whitfield", "manager")]
# What the manager asked for before the visitor arrived. Real tasks, not made-up results.
PREPARED = [("inventory", "reorder_plan", 1), ("finance", "draft_reminders", 2),
            ("customer_service", "draft_replies", 1)]


def _visits():
    return (Organisation.is_demo, Organisation.name == NEXORA_NAME)


def create_visit(db: Session) -> User:
    """A fresh copy with today's dates, and its owner. The caller commits."""
    db.execute(delete(Organisation).where(
        *_visits(), Organisation.created_at < datetime.now(UTC) - KEPT_FOR))
    if db.scalar(select(func.count(Organisation.id)).where(*_visits())) >= MAX_VISITS:
        raise AppError(503, "demo_busy", "Many people are using the demo right now. Try again later.")
    organisation = Organisation(name=NEXORA_NAME, currency="USD", timezone="UTC", is_demo=True)
    db.add(organisation)
    db.flush()
    visit = secrets.token_hex(6)
    locked = hash_password(secrets.token_urlsafe(32))  # nobody knows it, so there is no way back in
    owner, manager = (
        User(organisation_id=organisation.id, email=f"{role}-{visit}@nexora.example",
             full_name=name, role_key=role, password_hash=locked) for name, role in PEOPLE)
    db.add_all([owner, manager])
    db.flush()
    NexoraBuilder(db, organisation, local_today(organisation)).build(reviewer=owner)
    audit_service.record(db, organisation.id, "demo.created", "Sample records were loaded")
    db.flush()
    for agent, name, wanted in PREPARED:
        task = run_task(db, manager, agent, name, {})
        for position in range(min(wanted, len((task.result or {}).get("proposals", [])))):
            approval_service.submit(db, manager, task, position)
    template = next(t for t in workflow_service.TEMPLATES if t.key == "stock")
    workflow_service.save(db, owner, workflow_service.Definition(
        **template.model_dump(exclude={"key", "description"})))
    db.flush()
    return owner
