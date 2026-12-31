from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database.models import AuditLog, User


def record(
    db: Session,
    organisation_id: int,
    action: str,
    summary: str,
    actor: User | None = None,
    details: dict[str, Any] | None = None,
    agent_name: str | None = None,
) -> None:
    """Add an audit entry to the caller's transaction, so both commit or neither does."""
    db.add(
        AuditLog(
            organisation_id=organisation_id,
            actor_type="agent" if agent_name else "user" if actor else "system",
            actor_name=agent_name or (actor.full_name if actor else "System"),
            action=action,
            summary=summary,
            details=details or {},
        )
    )


def verify(db: Session, organisation_id: int) -> tuple[int, int | None]:
    """How many entries there are, and the id of the first that doesn't fit the chain.

    This finds entries that were edited, or removed from the middle. Removing the newest ones, or
    rewriting the whole chain with full control of the database, can't be seen from inside it.
    """
    entries, broken = db.execute(text("""
        SELECT count(*), min(id) FILTER (WHERE entry_hash <> audit_entry_hash(previous, entry))
        FROM (SELECT log AS entry, log.id, log.entry_hash,
                     lag(log.entry_hash) OVER (ORDER BY log.id) AS previous
              FROM audit_logs log WHERE log.organisation_id = :organisation_id) chain
    """), {"organisation_id": organisation_id}).one()
    return entries, broken
