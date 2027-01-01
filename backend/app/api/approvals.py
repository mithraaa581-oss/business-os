from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, EmailStr, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.agents import may_see, visible_tasks
from app.api.assistant import SessionOpener, session_opener
from app.api.deps import Db, can, require
from app.background import start as start_work
from app.core.errors import AppError
from app.core.permissions import AGENTS_RUN, FINANCE_VIEW, OVERVIEW_VIEW
from app.database.models import AgentTask, Approval, User
from app.services import approval_service, email_service, inbox_service
from app.services.approval_service import KINDS, OPEN

router = APIRouter(prefix="/api/approvals", tags=["Approvals"])
Viewer = Annotated[User, require(OVERVIEW_VIEW)]


class Line(BaseModel):
    item: str
    quantity: Decimal
    cost: Decimal | None


class ApprovalOut(BaseModel):
    id: int
    kind: str
    kind_label: str
    task_id: int  # the agent's result it came from
    capability: str
    impact: str  # what approving leads to, from the records in it
    subject: str
    title: str
    status: str
    agent_key: str
    requested_by: str
    created_at: datetime
    decided_by: str | None
    decided_at: datetime | None
    note: str | None
    reason: str | None  # set when Autopilot or BIZIQ asked
    suggested_by: str | None  # which of the two
    can_decide: bool
    facts: list[tuple[str, str]]  # pairs, because stored objects lose their order
    to: str | None
    body: str | None
    lines: list[Line]
    total: Decimal | None
    email_mode: Literal["off", "test", "live"]
    email_test_to: str | None  # where a test goes, for people who may send it


class Outgoing(BaseModel):
    to: EmailStr | None = None  # blank: the address on record


class Submission(BaseModel):
    task_id: int
    proposal: int


class Decision(BaseModel):
    approve: bool
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)] | None = None


def describe(db: Session, user: User, approvals: list[Approval]) -> list[ApprovalOut]:
    ids = {i for a in approvals for i in (a.requested_by_user_id, a.decided_by_user_id) if i}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())
    agents = {task: (agent, name, run) for task, agent, name, run in db.execute(
        select(AgentTask.id, AgentTask.agent_key, AgentTask.capability, AgentTask.autopilot_run_id).where(
            AgentTask.id.in_({a.task_id for a in approvals})))}
    found, how = [], email_service.emailing(user.organisation)
    for a in approvals:
        lines, priced = [], can(user, FINANCE_VIEW)
        if a.kind == "purchase_order":
            lines = [Line(
                item=line["item"], quantity=line["quantity"],
                cost=round(Decimal(line["quantity"]) * line["unit_cost"], 2) if priced else None,
            ) for line in approval_service.order_lines(db, a)]
        total = sum((line.cost for line in lines), Decimal(0)) if lines and priced else None
        found.append(ApprovalOut(
            task_id=a.task_id, capability=agents[a.task_id][1],
            impact=approval_service.impact(a, user.organisation.currency, len(lines), total),
            id=a.id, kind=a.kind, kind_label=KINDS[a.kind].label, subject=a.subject, title=a.title,
            status=a.status, agent_key=agents[a.task_id][0], requested_by=names[a.requested_by_user_id],
            created_at=a.created_at, decided_by=names.get(a.decided_by_user_id),
            decided_at=a.decided_at, note=a.note, reason=a.reason,
            suggested_by=None if a.reason is None else "Autopilot" if agents[a.task_id][2] else "BIZIQ",
            can_decide=approval_service.may_decide(user, a),
            facts=[*a.payload["facts"],
                   *([("Order number", a.payload["number"])] if "number" in a.payload else [])],
            to=a.payload.get("to"), body=a.payload.get("body"), lines=lines,
            total=total, email_mode=how.mode,
            email_test_to=how.test_to if approval_service.may_decide(user, a) else None,
        ))
    return found


@router.get("")
def list_approvals(db: Db, user: Viewer) -> list[ApprovalOut]:
    """Everything still open, then the 30 latest finished ones."""
    query = approval_service.visible(user)
    still_open = db.scalars(query.where(Approval.status.in_(OPEN)).order_by(Approval.id)).all()
    closed = db.scalars(query.where(Approval.status.not_in(OPEN))
                        .order_by(Approval.decided_at.desc(), Approval.id.desc()).limit(30)).all()
    return describe(db, user, [*still_open, *closed])


@router.post("", status_code=201)
def submit(
    body: Submission, db: Db, user: Annotated[User, require(AGENTS_RUN)],
) -> ApprovalOut:
    task = db.scalar(visible_tasks(user).where(AgentTask.id == body.task_id))
    if not task or not may_see(user, task):
        raise AppError(404, "not_found", "That task doesn't exist or isn't yours to see.")
    approval = approval_service.submit(db, user, task, body.proposal)
    db.commit()
    return describe(db, user, [approval])[0]


@router.post("/{approval_id}/decision")
def decide(
    approval_id: int, body: Decision, db: Db, user: Viewer, background: BackgroundTasks,
    open_session: Annotated[SessionOpener, Depends(session_opener)],
) -> ApprovalOut:
    approval = approval_service.decide(db, user, approval_id, body.approve, body.note, body.body)
    db.commit()
    found, emailed = describe(db, user, [approval])[0], inbox_service.about(db, approval)
    db.commit()
    for request_id in emailed:  # an emailed problem is answered after its last decision
        start_work(background, inbox_service.finish, open_session, request_id)
    return found


@router.post("/{approval_id}/sent")
def mark_sent(approval_id: int, db: Db, user: Viewer) -> ApprovalOut:
    approval = approval_service.mark_sent(db, user, approval_id)
    db.commit()
    return describe(db, user, [approval])[0]


@router.post("/{approval_id}/email")
def send_email(approval_id: int, body: Outgoing, db: Db, user: Viewer) -> ApprovalOut:
    approval = approval_service.send_email(db, user, approval_id, body.to)
    db.commit()
    return describe(db, user, [approval])[0]
