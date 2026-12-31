from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import Db, require
from app.core.permissions import OVERVIEW_VIEW
from app.database.models import (
    AgentTask, Approval, Autopilot, Customer, InventoryItem, Invoice, Supplier, User,
)

router = APIRouter(prefix="/api/guide", tags=["Guide"])


class Progress(BaseModel):
    """What the organisation has already done, so the Guide can tick it off."""

    suppliers: bool
    stock: bool
    customers: bool
    invoices: bool
    task: bool
    approval: bool
    autopilot: bool


@router.get("")
def get_progress(db: Db, user: Annotated[User, require(OVERVIEW_VIEW)]) -> Progress:
    def some(model, *conditions) -> bool:
        return db.scalar(select(select(model.organisation_id).where(
            model.organisation_id == user.organisation_id, *conditions).exists()))

    return Progress(
        suppliers=some(Supplier), stock=some(InventoryItem), customers=some(Customer),
        invoices=some(Invoice), task=some(AgentTask, AgentTask.status == "completed"),
        approval=some(Approval, Approval.decided_at.is_not(None)),
        autopilot=some(Autopilot, Autopilot.is_active),
    )
