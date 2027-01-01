from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.background import start as start_work
from app.api.agents import TaskSummary, may_see, summarise, user_names
from app.api.assistant import SessionOpener, session_opener
from app.api.deps import Db, can, require
from app.core.errors import AppError
from app.core.permissions import AGENTS_RUN, FINANCE_VIEW
from app.database.models import AgentTask, Approval, Autopilot, AutopilotRun, User
from app.orchestrator import autopilot
from app.services import ai_service
from app.services.agent_service import allowed_to
from app.services.impact_service import Impact, build_impact

router = APIRouter(prefix="/api/autopilot", tags=["Autopilot"])


def pilot(user: Annotated[User, require(AGENTS_RUN)]) -> User:
    if not autopilot.may_use(user):
        raise AppError(403, "not_allowed", "Only an owner or manager can use Autopilot.")
    return user


Pilot = Annotated[User, Depends(pilot)]


class Decision(BaseModel):
    alert_ids: list[str]
    outcome: str  # sent, needs_person or watch
    reason: str
    next_step: str | None
    title: str | None
    approval_status: str | None


class RunOut(BaseModel):
    id: int
    trigger: str
    status: str
    alerts: list[dict[str, Any]]
    decisions: list[Decision]
    summary: str | None
    error: str | None
    model: str | None
    started_by: str
    started_at: datetime
    finished_at: datetime | None
    tasks: list[TaskSummary]


class AutopilotOut(BaseModel):
    is_active: bool
    owner: str | None
    next_check_at: datetime | None
    check_minutes: int
    daily_limit: int
    runs: list[RunOut]
    impact: Impact


class Active(BaseModel):
    active: bool


def describe(db: Session, user: User) -> AutopilotOut:
    settings = db.get(Autopilot, user.organisation_id)
    # A run may quote anything its user could see, so it needs at least the same permissions.
    runs = [run for run in db.scalars(
        select(AutopilotRun).where(AutopilotRun.organisation_id == user.organisation_id)
        .order_by(AutopilotRun.id.desc()).limit(10))
        if allowed_to(user).issuperset(allowed_to(run.user))]
    tasks = db.scalars(select(AgentTask).where(
        AgentTask.organisation_id == user.organisation_id,
        AgentTask.autopilot_run_id.in_([run.id for run in runs])).order_by(AgentTask.id)).all()
    names = user_names(db, tasks)
    status = dict(db.execute(select(Approval.id, Approval.status).where(
        Approval.organisation_id == user.organisation_id,
        Approval.id.in_([d["approval_id"] for run in runs for d in run.decisions if d["approval_id"]]),
    )).all())
    return AutopilotOut(
        is_active=bool(settings and settings.is_active),
        owner=settings.owner.full_name if settings and settings.is_active else None,
        next_check_at=settings.next_check_at if settings else None,
        check_minutes=int(autopilot.CHECK_EVERY.total_seconds() // 60),
        daily_limit=autopilot.MAX_DAILY,
        runs=[RunOut(
            id=run.id, trigger=run.trigger, status=run.status, alerts=run.alerts,
            decisions=[Decision(**d, approval_status=status.get(d["approval_id"]))
                       for d in run.decisions],
            summary=run.summary, error=run.error, model=run.model, started_by=run.user.full_name,
            started_at=run.started_at, finished_at=run.finished_at,
            tasks=[summarise(t, names) for t in tasks
                   if t.autopilot_run_id == run.id and may_see(user, t)],
        ) for run in runs],
        impact=build_impact(db, user.organisation, can(user, FINANCE_VIEW)),
    )


@router.get("/impact")
def get_impact(db: Db, user: Pilot) -> Impact:
    return build_impact(db, user.organisation, can(user, FINANCE_VIEW))


@router.get("")
def get_autopilot(db: Db, user: Pilot) -> AutopilotOut:
    autopilot.close_stale(db, user.organisation_id)
    db.commit()
    return describe(db, user)


def _need_ai() -> None:
    connection = ai_service.status()
    if connection.state != "connected":
        raise AppError(503, "ai_unavailable", connection.message)


@router.post("/active")
def set_active(body: Active, db: Db, user: Pilot) -> AutopilotOut:
    if body.active:
        _need_ai()
    autopilot.set_active(db, user, body.active)
    db.commit()
    return describe(db, user)


@router.post("/runs", status_code=202)
def run_now(
    db: Db, user: Pilot, background: BackgroundTasks,
    open_session: Annotated[SessionOpener, Depends(session_opener)],
) -> AutopilotOut:
    _need_ai()
    run = autopilot.start(db, user)
    db.commit()
    found = describe(db, user)
    start_work(background, autopilot.handle, open_session, run.id)
    return found
