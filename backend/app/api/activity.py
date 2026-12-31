from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.deps import Db, require
from app.core.permissions import ACTIVITY_VIEW
from app.database.models import AuditLog, User
from app.services import audit_service

router = APIRouter(prefix="/api/activity", tags=["Activity"])


class ActivityEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_type: str
    actor_name: str
    action: str
    summary: str
    created_at: datetime


class Integrity(BaseModel):
    entries: int
    intact: bool
    first_problem: int | None  # id of the first entry that was changed, or follows a missing one


class ActivityPage(BaseModel):
    items: list[ActivityEntry]
    next_before: int | None


@router.get("")
def list_activity(
    db: Db,
    user: Annotated[User, require(ACTIVITY_VIEW)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    brief: Annotated[bool, Query(description="Leave out sign-ins and each step of a workflow")] = False,
    before: Annotated[int | None, Query(description="next_before from the previous page")] = None,
) -> ActivityPage:
    query = select(AuditLog).where(AuditLog.organisation_id == user.organisation_id)
    if brief:
        query = query.where(AuditLog.action.not_in(["auth.login", "auth.logout"]),
                            ~AuditLog.details.has_key("workflow"))
    if before is not None:
        query = query.where(AuditLog.id < before)
    rows = db.scalars(query.order_by(AuditLog.id.desc()).limit(limit + 1)).all()
    items = [ActivityEntry.model_validate(row) for row in rows[:limit]]
    return ActivityPage(items=items, next_before=items[-1].id if len(rows) > limit else None)


@router.get("/integrity")
def check_integrity(db: Db, user: Annotated[User, require(ACTIVITY_VIEW)]) -> Integrity:
    """Recalculates every entry's hash and compares it with the stored one."""
    entries, broken = audit_service.verify(db, user.organisation_id)
    return Integrity(entries=entries, intact=broken is None, first_problem=broken)
