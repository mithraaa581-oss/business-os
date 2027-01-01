from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.background import start as start_work
from app.api.agents import InputField, describe, may_see, visible_tasks
from app.api.assistant import SessionOpener, session_opener
from app.api.deps import Db, require
from app.core.errors import AppError
from app.core.permissions import AGENTS_RUN
from app.database.models import AgentTask, User, Workflow, WorkflowRun
from app.orchestrator import planner
from app.services import ai_service
from app.services import workflow_service as service
from app.services.workflow_service import Definition, Schedule, Template

router = APIRouter(prefix="/api/workflows", tags=["Workflows"])
Runner = Annotated[User, require(AGENTS_RUN)]


class StepOption(BaseModel):
    target: str
    agent_key: str
    title: str
    description: str
    proposes: bool
    fields: list[InputField]


class Options(BaseModel):
    steps: list[StepOption]
    templates: list[Template]


class StepOut(BaseModel):
    target: str
    agent_key: str
    title: str
    inputs: dict[str, Any]
    send_for_approval: bool


class RunStep(StepOut):
    status: str  # waiting, running, completed, failed or skipped
    task_id: int | None  # only when this person may open it
    summary: str | None
    note: str | None
    sent: int


class RunOut(BaseModel):
    id: int
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    steps: list[RunStep]


class WorkflowOut(BaseModel):
    id: int
    name: str
    owner: str
    steps: list[StepOut]
    schedule: Schedule | None
    is_active: bool
    next_run_at: datetime | None
    can_edit: bool
    can_stop: bool
    last_run: RunOut | None


class WorkflowDetail(WorkflowOut):
    runs: list[RunOut]


class Active(BaseModel):
    active: bool


def step_out(step: dict[str, Any]) -> dict[str, Any]:
    return {**step, "agent_key": step["target"].split(".")[0],
            "title": service.step_title(step["target"])}


def describe_runs(db: Session, user: User, runs: list[WorkflowRun]) -> list[RunOut]:
    ids = {s["task_id"] for run in runs for s in run.steps if s["task_id"]}
    tasks = {t.id: t for t in db.scalars(visible_tasks(user).where(AgentTask.id.in_(ids)))
             if may_see(user, t)}

    def step(found: dict[str, Any]) -> RunStep:
        task = tasks.get(found["task_id"])
        hidden = found["task_id"] and not task
        return RunStep(**{
            **step_out(found), "task_id": task.id if task else None,
            "summary": (task.result or {}).get("summary") if task
            else "Your role doesn't include this result." if hidden else None,
        })

    return [RunOut(id=r.id, trigger=r.trigger, status=r.status, started_at=r.started_at,
                   finished_at=r.finished_at, steps=[step(s) for s in r.steps]) for r in runs]


def describe_all(db: Session, user: User, workflows: list[Workflow]) -> list[WorkflowOut]:
    latest = db.scalars(
        select(WorkflowRun).where(WorkflowRun.workflow_id.in_([w.id for w in workflows]))
        .distinct(WorkflowRun.workflow_id)
        .order_by(WorkflowRun.workflow_id, WorkflowRun.id.desc())).all()
    last = dict(zip([r.workflow_id for r in latest], describe_runs(db, user, latest), strict=True))
    return [WorkflowOut(
        id=w.id, name=w.name, owner=w.owner.full_name, steps=[StepOut(**step_out(s)) for s in w.steps],
        schedule=w.schedule, is_active=w.is_active, next_run_at=w.next_run_at,
        can_edit=service.may_edit(user, w), can_stop=service.may_stop(user, w),
        last_run=last.get(w.id),
    ) for w in workflows]


def describe_one(db: Session, user: User, workflow: Workflow) -> WorkflowDetail:
    runs = db.scalars(select(WorkflowRun).where(WorkflowRun.workflow_id == workflow.id)
                      .order_by(WorkflowRun.id.desc()).limit(20)).all()
    return WorkflowDetail(**describe_all(db, user, [workflow])[0].model_dump(),
                          runs=describe_runs(db, user, runs))


@router.get("/options")
def options(db: Db, user: Runner) -> Options:
    """The steps and ready-made workflows this person's role allows."""
    return Options(
        steps=[StepOption(
            target=f"{agent}.{c.key}", agent_key=agent, title=c.title, description=c.description,
            proposes=c.proposes, fields=describe(db, user, c).fields,
        ) for agent, c in service.usable_steps(user)],
        templates=service.templates_for(user),
    )


class Goal(BaseModel):
    goal: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)]


@router.post("/plan")
def plan(body: Goal, db: Db, user: Runner) -> planner.Proposed:
    """A workflow for the person to review and change. Nothing is saved or run."""
    connection = ai_service.status_for(user.organisation)
    if connection.state != "connected":
        raise AppError(503, "ai_unavailable", connection.message)
    db.commit()  # so no transaction waits on the model
    return planner.propose(user, body.goal)


@router.get("")
def list_workflows(db: Db, user: Runner) -> list[WorkflowOut]:
    return describe_all(db, user, db.scalars(service.visible(user).order_by(Workflow.id)).all())


@router.post("", status_code=201)
def create(body: Definition, db: Db, user: Runner) -> WorkflowDetail:
    workflow = service.save(db, user, body)
    db.commit()
    return describe_one(db, user, workflow)


@router.get("/{workflow_id}")
def get_workflow(workflow_id: int, db: Db, user: Runner) -> WorkflowDetail:
    service.close_stale(db)
    db.commit()
    return describe_one(db, user, service.find(db, user, workflow_id))


@router.put("/{workflow_id}")
def change(workflow_id: int, body: Definition, db: Db, user: Runner) -> WorkflowDetail:
    workflow = service.save(db, user, body, workflow_id)
    db.commit()
    return describe_one(db, user, workflow)


@router.post("/{workflow_id}/active")
def set_active(workflow_id: int, body: Active, db: Db, user: Runner) -> WorkflowDetail:
    workflow = service.set_active(db, user, workflow_id, body.active)
    db.commit()
    return describe_one(db, user, workflow)


@router.delete("/{workflow_id}", status_code=204)
def delete(workflow_id: int, db: Db, user: Runner) -> None:
    service.delete(db, user, workflow_id)
    db.commit()


@router.post("/{workflow_id}/run", status_code=202)
def run(
    workflow_id: int, db: Db, user: Runner, background: BackgroundTasks,
    open_session: Annotated[SessionOpener, Depends(session_opener)],
) -> WorkflowDetail:
    started = service.start(db, user, workflow_id)
    db.commit()
    found = describe_one(db, user, service.find(db, user, workflow_id))
    start_work(background, service.execute, open_session, started.id)
    return found
