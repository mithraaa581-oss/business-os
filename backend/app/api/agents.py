from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel
from pydantic_core import PydanticUndefined
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.base_agent import Capability, Result
from app.agents.registry import REGISTRY, find_capability
from app.api.deps import Db, can, require
from app.core.agents import AgentInfo
from app.core.errors import AppError
from app.core.permissions import ACTIVITY_VIEW, AGENTS_RUN, OVERVIEW_VIEW
from app.database.models import (
    AgentTask, Complaint, ComplianceRequirement, Customer, InventoryItem, Invoice, JobOpening, Supplier, User,
)
from app.services.agent_service import allowed_to, field_settings, run_task
from app.services.alert_service import paid_by_invoice

router = APIRouter(prefix="/api", tags=["Agents"])
Viewer = Annotated[User, require(OVERVIEW_VIEW)]
Runner = Annotated[User, require(AGENTS_RUN)]


class Option(BaseModel):
    value: str
    label: str


class InputField(BaseModel):
    name: str
    label: str
    widget: Literal["text", "number", "date", "select", "textarea", "csv"]
    required: bool
    default: Any = None
    hint: str | None = None
    options: list[Option] = []
    columns: dict[str, dict[str, list[str]]] | None = None


class CapabilityOut(BaseModel):
    key: str
    title: str
    description: str
    allowed: bool
    asks: list[str]  # agent keys
    fields: list[InputField]


class AgentSummary(AgentInfo):
    capability_count: int
    completed: int
    failed: int
    last_run_at: datetime | None
    works_with: list[str]


class AgentDetail(AgentSummary):
    capabilities: list[CapabilityOut]


class TaskSummary(BaseModel):
    id: int
    agent_key: str
    capability: str
    title: str
    status: str
    requested_by: str
    summary: str | None
    created_at: datetime


class TaskDetail(TaskSummary):
    agent_name: str
    inputs: dict[str, Any]
    priority: str
    attempts: int
    duration_ms: int | None
    error: str | None
    result: Result | None
    contributions: list["TaskDetail"]


class TaskPage(BaseModel):
    items: list[TaskSummary]
    next_before: int | None


class RunRequest(BaseModel):
    capability: str
    inputs: dict[str, Any] = {}
    priority: Literal["low", "normal", "high"] = "normal"


def visible_tasks(user: User):
    """Your own tasks, or everyone's for roles that may see activity."""
    query = select(AgentTask).where(AgentTask.organisation_id == user.organisation_id)
    if not can(user, ACTIVITY_VIEW):
        query = query.where(AgentTask.requested_by_user_id == user.id)
    return query


def works_with(key: str) -> list[str]:
    """Agents this one asks, or is asked by."""
    links = [
        (agent.key, target.split(".")[0])
        for agent in REGISTRY.values() for c in agent.capabilities.values() for target in c.asks
    ]
    found = {b for a, b in links if a == key} | {a for a, b in links if b == key}
    return [other for other in REGISTRY if other in found]


def summaries(db: Session, user: User) -> dict[str, AgentSummary]:
    tasks = visible_tasks(user).subquery()
    stats = {
        key: rest for key, *rest in db.execute(
            select(
                tasks.c.agent_key,
                func.count().filter(tasks.c.status == "completed"),
                func.count().filter(tasks.c.status == "failed"),
                func.max(tasks.c.finished_at),
            ).group_by(tasks.c.agent_key)
        )
    }
    return {
        key: AgentSummary(
            **agent.info.model_dump(), capability_count=len(agent.capabilities),
            completed=done, failed=failed, last_run_at=last, works_with=works_with(key),
        )
        for key, agent in REGISTRY.items()
        for done, failed, last in [stats.get(key, (0, 0, None))]
    }


def options_for(db: Session, user: User, source: str) -> list[Option]:
    if source == "customers":
        query = select(Customer.id, Customer.name).where(
            Customer.organisation_id == user.organisation_id).order_by(Customer.name)
    elif source == "suppliers":
        query = select(Supplier.id, Supplier.name).where(
            Supplier.organisation_id == user.organisation_id).order_by(Supplier.name)
    elif source == "items":
        query = select(InventoryItem.id, InventoryItem.name).where(
            InventoryItem.organisation_id == user.organisation_id, InventoryItem.is_active,
        ).order_by(InventoryItem.name)
    elif source == "open_invoices":
        paid = paid_by_invoice(user.organisation_id)
        owed = Invoice.total - func.coalesce(paid.c.paid, 0)
        found = db.execute(
            select(Invoice.id, Invoice.number, Invoice.direction, Customer.name, Supplier.name, owed)
            .outerjoin(paid, paid.c.invoice_id == Invoice.id)
            .outerjoin(Customer, Customer.id == Invoice.customer_id)
            .outerjoin(Supplier, Supplier.id == Invoice.supplier_id)
            .where(Invoice.organisation_id == user.organisation_id, Invoice.status == "issued", owed > 0)
            .order_by(Invoice.direction.desc(), Invoice.due_on, Invoice.number))
        currency = user.organisation.currency
        return [Option(value=str(key), label=(
            f"{number}: {customer} owes you {currency} {left:,.2f}" if direction == "receivable"
            else f"{number}: you owe {supplier} {currency} {left:,.2f}"))
            for key, number, direction, customer, supplier, left in found]
    elif source == "complaints":
        query = select(Complaint.id, Complaint.reference + ": " + Customer.name + ", " + Complaint.subject).join(
            Customer, Customer.id == Complaint.customer_id).where(
            Complaint.organisation_id == user.organisation_id, Complaint.status != "resolved",
        ).order_by(Complaint.opened_on, Complaint.id)
    elif source == "requirements":
        query = select(ComplianceRequirement.id, ComplianceRequirement.title).where(
            ComplianceRequirement.organisation_id == user.organisation_id,
            ComplianceRequirement.completed_on.is_(None)).order_by(ComplianceRequirement.due_on)
    else:
        query = select(JobOpening.id, JobOpening.title).where(
            JobOpening.organisation_id == user.organisation_id, JobOpening.status == "open",
        ).order_by(JobOpening.title)
    return [Option(value=str(key), label=label) for key, label in db.execute(query)]


def describe(db: Session, user: User, capability: Capability) -> CapabilityOut:
    allowed = allowed_to(user).issuperset({*capability.permissions, AGENTS_RUN})
    fields = []
    for name, field in capability.inputs.model_fields.items() if allowed else ():
        ui = field_settings(field)
        source = ui.get("options_from")
        options = options_for(db, user, source) if source else ui.get("options", [])
        fields.append(InputField(
            name=name, label=field.title or name,
            widget=ui.get("widget") or (
                "select" if source or options else "number" if field.annotation is int else "text"
            ),
            required=field.is_required(),
            default=None if field.default is PydanticUndefined else field.default,
            hint=ui.get("hint"), options=options, columns=ui.get("columns"),
        ))
    return CapabilityOut(
        key=capability.key, title=capability.title, description=capability.description,
        allowed=allowed, asks=[target.split(".")[0] for target in capability.asks], fields=fields,
    )


def summarise(task: AgentTask, names: dict[int, str]) -> TaskSummary:
    asker = REGISTRY.get(task.requested_by_agent or "")
    return TaskSummary(
        id=task.id, agent_key=task.agent_key, capability=task.capability,
        title=REGISTRY[task.agent_key].capabilities[task.capability].title, status=task.status,
        requested_by=asker.info.name if asker else names.get(task.requested_by_user_id, "Unknown"),
        summary=(task.result or {}).get("summary") or task.error, created_at=task.created_at,
    )


def user_names(db: Session, tasks: list[AgentTask]) -> dict[int, str]:
    ids = {task.requested_by_user_id for task in tasks}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())


def may_see(user: User, task: AgentTask) -> bool:
    _, capability = find_capability(f"{task.agent_key}.{task.capability}")
    return allowed_to(user).issuperset(capability.permissions)


def detail(db: Session, user: User, task: AgentTask) -> TaskDetail:
    children = db.scalars(visible_tasks(user).where(AgentTask.parent_id == task.id)
                          .order_by(AgentTask.id)).all()
    took = task.finished_at and task.started_at and task.finished_at - task.started_at
    return TaskDetail(
        **summarise(task, user_names(db, [task])).model_dump(),
        agent_name=REGISTRY[task.agent_key].info.name, inputs=task.inputs, priority=task.priority,
        attempts=task.attempts, duration_ms=round(took.total_seconds() * 1000) if took else None,
        error=task.error, result=task.result,
        contributions=[detail(db, user, child) for child in children if may_see(user, child)],
    )


@router.get("/agents")
def list_agents(db: Db, user: Viewer) -> list[AgentSummary]:
    return list(summaries(db, user).values())


@router.get("/agents/{key}")
def get_agent(key: str, db: Db, user: Viewer) -> AgentDetail:
    if key not in REGISTRY:
        raise AppError(404, "not_found", "There is no agent with that name.")
    return AgentDetail(
        **summaries(db, user)[key].model_dump(),
        capabilities=[describe(db, user, c) for c in REGISTRY[key].capabilities.values()],
    )


@router.post("/agents/{key}/tasks", status_code=201)
def create_task(key: str, body: RunRequest, db: Db, user: Runner) -> TaskDetail:
    task = run_task(db, user, key, body.capability, body.inputs, body.priority)
    db.commit()
    return detail(db, user, task)


@router.get("/tasks")
def list_tasks(
    db: Db,
    user: Viewer,
    agent: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before: Annotated[int | None, Query(description="next_before from the previous page")] = None,
) -> TaskPage:
    hidden = [
        (AgentTask.agent_key == a.key) & (AgentTask.capability == c.key)
        for a in REGISTRY.values() for c in a.capabilities.values()
        if not allowed_to(user).issuperset(c.permissions)
    ]
    query = visible_tasks(user).where(*(~condition for condition in hidden))
    if agent:
        query = query.where(AgentTask.agent_key == agent)
    if before is not None:
        query = query.where(AgentTask.id < before)
    rows = db.scalars(query.order_by(AgentTask.id.desc()).limit(limit + 1)).all()
    names = user_names(db, rows)
    items = [summarise(task, names) for task in rows[:limit]]
    return TaskPage(items=items, next_before=items[-1].id if len(rows) > limit else None)


@router.get("/tasks/{task_id}")
def get_task(task_id: int, db: Db, user: Viewer) -> TaskDetail:
    task = db.scalar(visible_tasks(user).where(AgentTask.id == task_id))
    if not task or not may_see(user, task):
        raise AppError(404, "not_found", "That task doesn't exist or isn't yours to see.")
    return detail(db, user, task)
