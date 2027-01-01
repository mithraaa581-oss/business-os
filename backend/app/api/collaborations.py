from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.background import start as start_work
from app.agents.registry import find_capability
from app.api.agents import TaskDetail, detail, may_see, visible_tasks
from app.api.assistant import SessionOpener, session_opener
from app.api.deps import Db, require
from app.core.permissions import AGENTS_RUN
from app.database.models import AgentTask, Collaboration, User
from app.orchestrator import collaboration as service

router = APIRouter(prefix="/api/collaborations", tags=["Collaborations"])
Runner = Annotated[User, require(AGENTS_RUN)]
Opener = Annotated[SessionOpener, Depends(session_opener)]


class PlannedStep(BaseModel):
    target: str
    agent_key: str
    agent_name: str
    title: str
    why: str
    needs: list[int]


class PlaybookOut(BaseModel):
    key: str
    name: str
    problem: str
    steps: list[PlannedStep]


class StepOut(PlannedStep):
    status: str  # waiting, running, completed, failed or skipped
    note: str | None
    started_at: datetime | None
    finished_at: datetime | None
    task: TaskDetail | None


class Action(BaseModel):
    agent_key: str
    text: str
    needs_approval: bool


class Prepared(BaseModel):
    agent_key: str
    task_id: int
    count: int


class Report(BaseModel):
    """Put together by fixed rules from the finished steps. No figure is added or changed."""

    findings: list[Action]
    actions: list[Action]
    prepared: list[Prepared]
    missing: list[str]


class CollaborationSummary(BaseModel):
    id: int
    name: str
    status: str
    started_at: datetime
    finished_at: datetime | None


class CollaborationOut(CollaborationSummary):
    playbook: str
    problem: str
    steps: list[StepOut]
    report: Report | None  # once it has finished


class Start(BaseModel):
    playbook: str


def planned(step: service.Step | dict) -> dict:
    found = step if isinstance(step, dict) else {
        "target": step.target, "why": step.why, "needs": list(step.needs)}
    agent, capability = find_capability(found["target"])
    return {**{key: found[key] for key in ("target", "why", "needs")}, "agent_key": agent.key,
            "agent_name": agent.info.name, "title": capability.title}


def report(steps: list[StepOut]) -> Report:
    findings, actions, prepared, missing = [], [], [], []
    for step in steps:
        result = step.task and step.task.result
        if step.status != "completed" or not result:
            missing.append(step.title)
            continue
        findings.append(Action(agent_key=step.agent_key, text=result.summary, needs_approval=False))
        actions += [Action(agent_key=step.agent_key, text=r.text, needs_approval=r.needs_approval)
                    for r in result.recommendations[:2]]
        if result.proposals:
            prepared.append(Prepared(agent_key=step.agent_key, task_id=step.task.id,
                                     count=len(result.proposals)))
    return Report(findings=findings, actions=actions, prepared=prepared, missing=missing)


def summary(run: Collaboration) -> dict:
    return {"id": run.id, "name": service.BY_KEY[run.playbook].name, "status": run.status,
            "started_at": run.started_at, "finished_at": run.finished_at}


def describe(db: Session, user: User, run: Collaboration) -> CollaborationOut:
    ids = [step["task_id"] for step in run.steps if step["task_id"]]
    tasks = {t.id: detail(db, user, t) for t in db.scalars(
        visible_tasks(user).where(AgentTask.id.in_(ids))) if may_see(user, t)}
    steps = [StepOut(**planned(s), task=tasks.get(s["task_id"]),
                     **{k: s[k] for k in ("status", "note", "started_at", "finished_at")})
             for s in run.steps]
    return CollaborationOut(
        **summary(run), playbook=run.playbook, problem=service.BY_KEY[run.playbook].problem,
        steps=steps, report=report(steps) if run.finished_at else None)


@router.get("/playbooks")
def playbooks(user: Runner) -> list[PlaybookOut]:
    return [PlaybookOut(key=p.key, name=p.name, problem=p.problem,
                        steps=[PlannedStep(**planned(s)) for s in p.steps])
            for p in service.playbooks_for(user)]


@router.get("")
def list_collaborations(db: Db, user: Runner) -> list[CollaborationSummary]:
    service.close_stale(db, user)
    db.commit()
    return [CollaborationSummary(**summary(run)) for run in db.scalars(
        service.visible(user).order_by(Collaboration.id.desc()).limit(10))]


@router.post("", status_code=202)
def start(body: Start, db: Db, user: Runner, background: BackgroundTasks,
          open_session: Opener) -> CollaborationOut:
    run = service.start(db, user, body.playbook)
    db.commit()
    found = describe(db, user, run)
    start_work(background, service.execute, open_session, run.id)
    return found


@router.get("/{run_id}")
def get_collaboration(run_id: int, db: Db, user: Runner) -> CollaborationOut:
    return describe(db, user, service.find(db, user, run_id))


@router.post("/{run_id}/retry", status_code=202)
def retry(run_id: int, db: Db, user: Runner, background: BackgroundTasks,
          open_session: Opener) -> CollaborationOut:
    run = service.retry(db, user, run_id)
    db.commit()
    found = describe(db, user, run)
    start_work(background, service.execute, open_session, run.id)
    return found
