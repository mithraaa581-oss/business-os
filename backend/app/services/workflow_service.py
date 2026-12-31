"""Workflows: agent tasks in a fixed order, run on request or on a schedule.

A workflow runs with the permissions of the person who made it, checked again on every run. It can
send what agents prepare to the Approvals page, but a person still decides each one.
"""

import logging
from calendar import monthrange
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.agents.base_agent import Capability
from app.agents.registry import REGISTRY, find_capability
from app.core.errors import AppError
from app.core.permissions import ACTIVITY_VIEW, AGENTS_RUN, APPROVALS_DECIDE
from app.database.models import AgentTask, Approval, User, Workflow, WorkflowRun
from app.services import approval_service, audit_service
from app.services.agent_service import allowed_to, parse_inputs, run_task

log = logging.getLogger("business_os.workflows")

MAX_WORKFLOWS = 50
REPEAT_AFTER = timedelta(days=7)  # so a daily workflow doesn't ask again about what was just decided
STALE_AFTER = timedelta(minutes=15)
SessionOpener = Callable[[], AbstractContextManager[Session]]


class Schedule(BaseModel):
    """Either chosen weekdays (0 is Monday) or one day of the month, at a local time."""

    model_config = ConfigDict(extra="forbid")

    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = []
    monthday: Annotated[int, Field(ge=1, le=31)] | None = None  # past the end means the last day
    at: Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]

    @model_validator(mode="after")
    def one_kind(self) -> "Schedule":
        if bool(self.weekdays) == (self.monthday is not None):
            raise ValueError("Choose at least one day.")
        self.weekdays = sorted(set(self.weekdays))
        return self


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: str  # agent.capability
    inputs: dict[str, Any] = {}
    send_for_approval: bool = False


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    steps: Annotated[list[Step], Field(min_length=1, max_length=10)]
    schedule: Schedule | None = None


class Template(Definition):
    key: str
    description: str


def _step(target: str, approve: bool = False, **inputs: Any) -> Step:
    return Step(target=target, inputs=inputs, send_for_approval=approve)


TEMPLATES = [
    Template(
        key="stock", name="Weekly stock and ordering",
        description="Finds what will run out, prepares supplier orders and checks the cash for them.",
        steps=[_step("inventory.stock_levels"), _step("inventory.reorder_plan", approve=True),
               _step("inventory.supplier_performance"), _step("finance.cash_flow", days=30)],
        schedule=Schedule(weekdays=[0], at="08:00"),
    ),
    Template(
        key="payments", name="Chase late payments",
        description="Lists overdue invoices and prepares a reminder for each customer.",
        steps=[_step("finance.overdue_payments"), _step("finance.draft_reminders", approve=True)],
        schedule=Schedule(weekdays=[1, 4], at="09:00"),
    ),
    Template(
        key="customers", name="Answer complaints",
        description="Reviews open complaints and prepares a reply to each one.",
        steps=[_step("customer_service.open_complaints"),
               _step("customer_service.draft_replies", approve=True),
               _step("customer_service.satisfaction_report")],
        schedule=Schedule(weekdays=[0, 1, 2, 3, 4], at="09:30"),
    ),
    Template(
        key="morning", name="Morning check",
        description="What needs attention across the business, plus deadlines and leave to decide.",
        steps=[_step("business_intelligence.attention"), _step("compliance.calendar", days=30),
               _step("hr.leave_requests", approve=True)],
        schedule=Schedule(weekdays=[0, 1, 2, 3, 4], at="07:30"),
    ),
    Template(
        key="risk", name="Weekly risk check",
        description="Looks for bills charged twice, unusual costs and records that don't agree.",
        steps=[_step("risk.duplicate_bills", approve=True), _step("risk.risk_check")],
        schedule=Schedule(weekdays=[4], at="10:00"),
    ),
    Template(
        key="month", name="Month-end review",
        description="Reconciles the books, explains cost changes and scores the business.",
        steps=[_step("finance.reconcile"), _step("finance.expense_summary"),
               _step("business_intelligence.unusual"), _step("sales_marketing.sales_trends"),
               _step("business_intelligence.health_report")],
        schedule=Schedule(monthday=1, at="08:00"),
    ),
]


def runs_alone(capability: Capability) -> bool:
    """A step can't stop to ask for a file or some text."""
    return not any(field.is_required() for field in capability.inputs.model_fields.values())


def may_use(user: User, capability: Capability) -> bool:
    return runs_alone(capability) and allowed_to(user).issuperset(capability.permissions)


def templates_for(user: User) -> list[Template]:
    return [t for t in TEMPLATES if all(may_use(user, find_capability(s.target)[1]) for s in t.steps)]


def next_run(schedule: Schedule, timezone: str, after: datetime) -> datetime:
    """The first matching local time later than `after`, in UTC."""
    zone = ZoneInfo(timezone)
    day, at = after.astimezone(zone).date(), time.fromisoformat(schedule.at)
    for _ in range(63):
        last = monthrange(day.year, day.month)[1]
        if schedule.monthday is None:
            matches = day.weekday() in schedule.weekdays
        else:
            matches = day.day == min(schedule.monthday, last)
        found = datetime.combine(day, at, zone).astimezone(UTC)
        if matches and found > after:
            return found
        day += timedelta(days=1)
    raise ValueError("The schedule never matches")


def _reschedule(workflow: Workflow, timezone: str) -> None:
    workflow.next_run_at = (
        next_run(Schedule.model_validate(workflow.schedule), timezone, datetime.now(UTC))
        if workflow.schedule and workflow.is_active else None
    )


# --- Making and changing workflows -----------------------------------------


def visible(user: User):
    """Your own workflows, or everyone's for roles that may see activity."""
    query = select(Workflow).where(Workflow.organisation_id == user.organisation_id)
    if ACTIVITY_VIEW not in allowed_to(user):
        query = query.where(Workflow.owner_user_id == user.id)
    return query


def may_edit(user: User, workflow: Workflow) -> bool:
    """Only the owner, because the steps run with the owner's permissions."""
    return workflow.owner_user_id == user.id


def may_stop(user: User, workflow: Workflow) -> bool:
    return may_edit(user, workflow) or APPROVALS_DECIDE in allowed_to(user)


def find(db: Session, user: User, workflow_id: int, lock: bool = False) -> Workflow:
    query = visible(user).where(Workflow.id == workflow_id)
    workflow = db.scalar(query.with_for_update() if lock else query)
    if not workflow:
        raise AppError(404, "not_found", "That workflow doesn't exist or isn't yours to see.")
    return workflow


def _find_mine(db: Session, user: User, workflow_id: int) -> Workflow:
    workflow = find(db, user, workflow_id, lock=True)
    if not may_edit(user, workflow):
        raise AppError(403, "not_allowed", "Only the person who made this workflow can do that.")
    return workflow


def checked_steps(user: User, steps: list[Step]) -> list[dict[str, Any]]:
    checked, problems = [], {}
    for i, step in enumerate(steps):
        try:
            _, capability = find_capability(step.target)
        except KeyError:
            raise AppError(422, "invalid_input", "One of the steps isn't something an agent does.") from None
        if not runs_alone(capability):
            raise AppError(422, "invalid_input",
                           f"“{capability.title}” needs a person to fill it in, so it can't be a step.")
        if not may_use(user, capability):
            raise AppError(403, "not_allowed", f"Your role doesn't include “{capability.title}”.")
        try:
            inputs = parse_inputs(capability, step.inputs).model_dump(mode="json")
        except AppError as exc:
            problems |= {f"steps.{i}.{name}": message for name, message in exc.fields.items()}
            continue
        checked.append({"target": step.target, "inputs": inputs,
                        "send_for_approval": step.send_for_approval and capability.proposes})
    if problems:
        raise AppError(422, "invalid_input", "Some fields need attention.", problems)
    return checked


def save(db: Session, user: User, body: Definition, workflow_id: int | None = None) -> Workflow:
    steps = checked_steps(user, body.steps)
    if workflow_id is None:
        existing = db.scalar(select(func.count(Workflow.id)).where(
            Workflow.organisation_id == user.organisation_id))
        if existing >= MAX_WORKFLOWS:
            raise AppError(409, "too_many", f"You can have up to {MAX_WORKFLOWS} workflows. Delete one first.")
        workflow = Workflow(
            organisation_id=user.organisation_id, owner_user_id=user.id, is_active=True)
        db.add(workflow)
    else:
        workflow = _find_mine(db, user, workflow_id)
    workflow.name, workflow.steps = body.name, steps
    workflow.schedule = body.schedule.model_dump() if body.schedule else None
    if not body.schedule:
        workflow.is_active = True  # nothing left to pause
    _reschedule(workflow, user.organisation.timezone)
    db.flush()
    word = "created" if workflow_id is None else "changed"
    _audit(db, user, workflow, word)
    return workflow


def set_active(db: Session, user: User, workflow_id: int, active: bool) -> Workflow:
    workflow = find(db, user, workflow_id, lock=True)
    if active and not may_edit(user, workflow):
        raise AppError(403, "not_allowed", "Only the person who made this workflow can turn it on.")
    if not may_stop(user, workflow):
        raise AppError(403, "not_allowed", "Your role doesn't include pausing this workflow.")
    if workflow.is_active != active:
        workflow.is_active = active
        _reschedule(workflow, user.organisation.timezone)
        _audit(db, user, workflow, "resumed" if active else "paused")
    db.flush()
    return workflow


def delete(db: Session, user: User, workflow_id: int) -> None:
    workflow = find(db, user, workflow_id, lock=True)
    if not may_stop(user, workflow):
        raise AppError(403, "not_allowed", "Your role doesn't include deleting this workflow.")
    _audit(db, user, workflow, "deleted")
    db.delete(workflow)
    db.flush()


def _audit(db: Session, user: User, workflow: Workflow, word: str) -> None:
    audit_service.record(db, workflow.organisation_id, f"workflow.{word}",
                         f"{user.full_name} {word} the workflow “{workflow.name}”", actor=user,
                         details={"workflow_id": workflow.id})


# --- Running ---------------------------------------------------------------


def close_stale(db: Session) -> None:
    """A run cut off by a restart would otherwise block its workflow for good."""
    db.execute(update(WorkflowRun).where(
        WorkflowRun.status == "running",
        WorkflowRun.started_at < datetime.now(UTC) - STALE_AFTER,
    ).values(status="failed", finished_at=datetime.now(UTC)))


def _begin(db: Session, workflow: Workflow, trigger: str) -> WorkflowRun | None:
    """Expects the workflow row to be locked. None means it is already running."""
    if db.scalar(select(WorkflowRun.id).where(
            WorkflowRun.workflow_id == workflow.id, WorkflowRun.status == "running")):
        return None
    run = WorkflowRun(
        organisation_id=workflow.organisation_id, workflow_id=workflow.id, trigger=trigger,
        status="running", started_at=datetime.now(UTC),
        steps=[{**step, "status": "waiting", "task_id": None, "note": None, "sent": 0}
               for step in workflow.steps],
    )
    db.add(run)
    db.flush()
    return run


def start(db: Session, user: User, workflow_id: int) -> WorkflowRun:
    close_stale(db)
    run = _begin(db, _find_mine(db, user, workflow_id), "person")
    if run is None:
        raise AppError(409, "already_running", "This workflow is already running.")
    return run


def claim_due(db: Session) -> list[int]:
    """Start a run for every workflow that is due. Safe with several server processes."""
    close_stale(db)
    due = db.scalars(select(Workflow).where(
        Workflow.is_active, Workflow.next_run_at <= datetime.now(UTC),
    ).order_by(Workflow.next_run_at).limit(20).with_for_update(skip_locked=True)).all()
    runs = []
    for workflow in due:
        # However many times were missed while the server was off, it runs once.
        _reschedule(workflow, workflow.organisation.timezone)
        runs.append(_begin(db, workflow, "schedule"))
    db.commit()
    return [run.id for run in runs if run]


def execute(open_session: SessionOpener, run_id: int) -> None:
    """Run every step in order. One that fails or isn't allowed doesn't stop the rest."""
    try:
        with open_session() as db:
            count = len(db.get_one(WorkflowRun, run_id).steps)
        for position in range(count):
            _update(open_session, run_id, position, {"status": "running"})
            try:
                with open_session() as db:
                    change = _do_step(db, run_id, position)
                    db.commit()
            except Exception:
                log.exception("workflow run %s, step %s failed", run_id, position + 1)
                change = {"status": "failed", "note": "Something went wrong. Nothing was changed."}
            _update(open_session, run_id, position, change)
        _finish(open_session, run_id)
    except Exception:
        # Usually the workflow was deleted while running. Otherwise close_stale tidies up.
        log.exception("workflow run %s stopped", run_id)


def _update(open_session: SessionOpener, run_id: int, position: int, change: dict[str, Any]) -> None:
    with open_session() as db:
        run = db.get_one(WorkflowRun, run_id)
        run.steps = [{**s, **change} if i == position else s for i, s in enumerate(run.steps)]
        db.commit()


def _do_step(db: Session, run_id: int, position: int) -> dict[str, Any]:
    run = db.get_one(WorkflowRun, run_id)
    workflow = db.get_one(Workflow, run.workflow_id)
    user, step = workflow.owner, run.steps[position]
    if not user.is_active or AGENTS_RUN not in allowed_to(user):
        return {"status": "skipped", "note": f"{user.full_name} can no longer run agent tasks."}
    agent, name = step["target"].split(".")
    try:
        task = run_task(db, user, agent, name, step["inputs"], workflow=workflow.name)
    except AppError as exc:
        return {"status": "skipped", "note": exc.message}
    if task.status != "completed":
        return {"status": "failed", "task_id": task.id, "note": task.error}
    sent, note = _send_proposals(db, user, task, workflow.name) if step["send_for_approval"] else (0, None)
    return {"status": "completed", "task_id": task.id, "sent": sent, "note": note}


def _send_proposals(
    db: Session, user: User, task: AgentTask, workflow_name: str,
) -> tuple[int, str | None]:
    proposals = task.result.get("proposals", [])
    recent = set(db.scalars(select(Approval.subject).where(
        Approval.organisation_id == user.organisation_id,
        Approval.subject.in_([p["subject"] for p in proposals]),
        Approval.decided_at > datetime.now(UTC) - REPEAT_AFTER,
    )))
    sent = waiting = decided = 0
    for position, proposal in enumerate(proposals):
        try:
            if proposal["subject"] not in recent:
                approval_service.submit(db, user, task, position, workflow=workflow_name)
                sent += 1
                continue
        except AppError:
            waiting += 1
            continue
        decided += 1
    notes = []
    if waiting:
        notes.append(f"{waiting} already waiting on the Approvals page.")
    if decided:
        notes.append(f"{decided} left out because someone decided on the same thing in the last "
                     f"{REPEAT_AFTER.days} days.")
    return sent, " ".join(notes) or None


def _finish(open_session: SessionOpener, run_id: int) -> None:
    with open_session() as db:
        run = db.get_one(WorkflowRun, run_id)
        done = sum(step["status"] == "completed" for step in run.steps)
        sent = sum(step["sent"] for step in run.steps)
        run.status = "completed" if done == len(run.steps) else "partial" if done else "failed"
        run.finished_at = datetime.now(UTC)
        name = db.get_one(Workflow, run.workflow_id).name
        audit_service.record(
            db, run.organisation_id, f"workflow.{run.status}",
            f"Workflow “{name}” finished {done} of {len(run.steps)} steps"
            + (f" and sent {sent} for approval" if sent else ""),
            details={"workflow_id": run.workflow_id, "run_id": run.id},
        )
        db.commit()


def step_title(target: str) -> str:
    """Workflows outlive code, so a step may name something an agent no longer does."""
    try:
        return find_capability(target)[1].title
    except KeyError:
        return "A task this agent no longer does"


def usable_steps(user: User) -> list[tuple[str, Capability]]:
    return [(agent.key, c) for agent in REGISTRY.values() for c in agent.capabilities.values()
            if may_use(user, c)]
