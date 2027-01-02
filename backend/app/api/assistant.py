from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from pydantic import Base64Bytes, BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.background import start as start_work
from app.agents.registry import REGISTRY
from app.api.agents import TaskDetail, detail, may_see
from app.api.authentication import HomeToken, own_business
from app.api.deps import Db, can, require
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.permissions import AGENTS_RUN, FINANCE_VIEW
from app.core.security import LoginThrottle
from app.database.connection import get_engine
from app.database.models import AgentTask, Approval, AssistantRequest, User
from app.orchestrator import coordinator, document, photo, solver
from app.orchestrator.language import Language
from app.services import ai_service, approval_service, inbox_service, speech_service
from app.services.impact_service import Worth, at_stake

router = APIRouter(prefix="/api/assistant", tags=["Assistant"])
Asker = Annotated[User, require(AGENTS_RUN)]
SessionOpener = Callable[[], AbstractContextManager[Session]]


def session_opener() -> SessionOpener:
    return sessionmaker(get_engine(), expire_on_commit=False)


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=2000)]
    follows_id: int | None = None  # one of your own answered questions
    solve: bool = False  # a problem: BIZIQ also sends what agents prepare to Approvals
    language: Language = "en"  # the one chosen for the page


class PhotoIn(BaseModel):
    kind: Literal["image/jpeg", "image/png"]
    data: Annotated[Base64Bytes, Field(max_length=4_000_000)]


class WriteFrom(BaseModel):
    address: EmailStr


class MailCheck(BaseModel):
    refused: bool  # the mailbox turned down the password, so no email can be read


class DocumentIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=document.MAX_TEXT)]


class PhotoText(BaseModel):
    text: str


class SpeechIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=speech_service.MAX_TEXT)]


voice_throttle = LoginThrottle(limit=40, window_seconds=3600)
photo_throttle = LoginThrottle(limit=30, window_seconds=3600)  # photos and PDFs read, not failures


class RequestSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    question: str
    solve: bool
    status: str
    created_at: datetime


class PlannedAgent(BaseModel):
    agent: str
    name: str
    why: str


class Action(BaseModel):
    approval_id: int
    title: str
    reason: str
    already_there: bool  # it was on the Approvals page before BIZIQ looked
    status: str  # as it is now
    body: str | None = None  # the message itself, for people who may decide
    can_decide: bool = False


class RequestDetail(RequestSummary):
    answer: str | None
    error: str | None
    model: str | None
    plan: list[PlannedAgent] = []
    actions: list[Action] = []
    worth: list[Worth] = []
    tasks: list[TaskDetail] = []
    reply: str | None = None  # for an emailed problem: working, waiting, sent or failed
    earlier: list[RequestSummary] = []  # the questions it follows up, oldest first


def describe(db: Session, user: User, request: AssistantRequest) -> RequestDetail:
    found = RequestDetail.model_validate(
        {**RequestSummary.model_validate(request).model_dump(), "answer": request.answer,
         "error": request.error, "model": request.model})
    found.tasks = [detail(db, user, t) for t in coordinator.tasks_of(db, request) if may_see(user, t)]
    found.plan = [PlannedAgent(**step, name=REGISTRY[step["agent"]].info.name)
                  for step in request.plan if step["agent"] in REGISTRY]
    approvals = db.scalars(select(Approval).where(
        Approval.organisation_id == user.organisation_id,
        Approval.id.in_([action["approval_id"] for action in request.actions]))).all()
    shown = {}
    for approval in approvals:
        mine = approval_service.may_decide(user, approval)
        shown[approval.id] = {"status": approval.status, "can_decide": mine,
                              "body": approval.payload.get("body") if mine else None}
    found.worth = at_stake(db, user.organisation, approvals, can(user, FINANCE_VIEW))
    found.actions = [Action(**action, **shown[action["approval_id"]])
                     for action in request.actions if action["approval_id"] in shown]
    found.reply = inbox_service.reply_state(db, request) if request.solve else None
    found.earlier = [RequestSummary.model_validate(r) for r in coordinator.earlier(db, request)]
    return found


@router.get("/status")
def get_status(user: Asker) -> ai_service.AiStatus:
    return ai_service.status_for(user.organisation)


@router.get("/email")
def get_email(db: Db, user: Asker) -> inbox_service.Address | None:
    """Where you can email a problem, or nothing if that isn't set up for you."""
    return inbox_service.address_for(db, user)


@router.put("/email")
def write_from(body: WriteFrom, db: Db, user: Asker, home_token: HomeToken = None) -> inbox_service.Address | None:
    """Says which address this person will email from, so a plain email opens their page."""
    inbox_service.write_from(db, user, body.address, own_business(db, home_token))
    db.commit()
    return inbox_service.address_for(db, user)


@router.post("/email/check")
def check_email(
    db: Db, user: Asker, open_session: Annotated[SessionOpener, Depends(session_opener)],
) -> MailCheck:
    """Looks for new emailed problems and answers them, on a host that can't do so by itself."""
    if get_settings().vercel and inbox_service.address_for(db, user):
        db.commit()  # so this doesn't hold a transaction while the agents work
        inbox_service.look_now(open_session)
    return MailCheck(refused=inbox_service.is_refused(get_settings()))


@router.post("/photo")
def read_photo(body: PhotoIn, user: Asker) -> PhotoText:
    """What a photo shows, in words the person checks before sending them. Nothing is stored."""
    allow_reading(user)
    return PhotoText(text=photo.read(body.data, body.kind))


@router.post("/document")
def read_document(body: DocumentIn, user: Asker) -> PhotoText:
    """What matters in a PDF, from its text, which the browser took out. Nothing is stored."""
    allow_reading(user)
    return PhotoText(text=document.read(body.text))


@router.post("/speech")
def read_aloud(body: SpeechIn, user: Asker) -> Response:
    """The text as sound, for a device without a voice in that language. Nothing is stored."""
    connection = ai_service.status_for(user.organisation)
    if not connection.can_solve or connection.provider != "Gemini":  # only the company the page names
        raise speech_service.unavailable()
    if voice_throttle.blocked(str(user.id)):
        raise AppError(429, "too_much_speech", "That's a lot of listening in one hour. You can read the answer instead.")
    voice_throttle.fail(str(user.id))
    return Response(speech_service.speak(body.text), media_type="application/octet-stream",
                    headers={"Cache-Control": "no-store"})


def allow_reading(user: User) -> None:
    """Photos and documents share one limit, as both use the AI quota."""
    connection = ai_service.status_for(user.organisation)
    if not connection.can_solve:
        raise AppError(503, "ai_unavailable", connection.message)
    if photo_throttle.blocked(str(user.id)):
        raise AppError(429, "too_many_photos", "That's a lot of photos and PDFs in one hour. Type the problem, or try later.")
    photo_throttle.fail(str(user.id))


@router.post("/requests", status_code=202)
def ask(
    body: Question, db: Db, user: Asker, background: BackgroundTasks,
    open_session: Annotated[SessionOpener, Depends(session_opener)],
) -> RequestDetail:
    connection = ai_service.status_for(user.organisation)
    if not (connection.can_solve if body.solve else connection.state == "connected"):
        raise AppError(503, "ai_unavailable", connection.message)
    coordinator.close_stale(db, user)
    db.flush()
    if db.scalar(select(AssistantRequest.id).where(
        AssistantRequest.organisation_id == user.organisation_id,
        AssistantRequest.user_id == user.id, AssistantRequest.status == "running",
    )):
        raise AppError(409, "already_running", "Wait for your last question to finish first.")
    if body.follows_id is not None and not db.scalar(select(AssistantRequest.id).where(
        AssistantRequest.organisation_id == user.organisation_id,
        AssistantRequest.user_id == user.id, AssistantRequest.id == body.follows_id,
        AssistantRequest.status == "completed",
    )):
        raise AppError(404, "not_found", "The question you are following up is no longer there.")
    request = AssistantRequest(
        organisation_id=user.organisation_id, user_id=user.id, question=body.question,
        follows_id=body.follows_id, solve=body.solve, plan=[], actions=[],
        status="running", input_tokens=0, output_tokens=0,
    )
    db.add(request)
    db.commit()
    found = describe(db, user, request)
    start_work(background, coordinator.handle, open_session, request.id,
               solver.answer if body.solve else None, body.language)
    return found


@router.get("/requests")
def list_requests(db: Db, user: Asker) -> list[RequestSummary]:
    """Your own latest questions. Nobody else can see them."""
    coordinator.close_stale(db, user)
    db.commit()
    rows = db.scalars(select(AssistantRequest).where(
        AssistantRequest.organisation_id == user.organisation_id,
        AssistantRequest.user_id == user.id,
    ).order_by(AssistantRequest.id.desc()).limit(20))
    return [RequestSummary.model_validate(row) for row in rows]


@router.delete("/requests", status_code=204)
def clear_requests(db: Db, user: Asker) -> None:
    """Delete your own questions and answers, except one still being worked on.

    The agents' tasks stay, because approvals and the agents' own history rely on them.
    """
    mine = (AssistantRequest.organisation_id == user.organisation_id,
            AssistantRequest.user_id == user.id, AssistantRequest.status != "running")
    db.execute(update(AgentTask).where(
        AgentTask.organisation_id == user.organisation_id,
        AgentTask.request_id.in_(select(AssistantRequest.id).where(*mine)),
    ).values(request_id=None).execution_options(synchronize_session=False))
    db.execute(update(AssistantRequest).where(  # so a running follow-up isn't deleted with them
        AssistantRequest.organisation_id == user.organisation_id,
        AssistantRequest.user_id == user.id, AssistantRequest.status == "running",
    ).values(follows_id=None).execution_options(synchronize_session=False))
    db.execute(delete(AssistantRequest).where(*mine).execution_options(synchronize_session=False))
    db.commit()


@router.get("/requests/{request_id}")
def get_request(request_id: int, db: Db, user: Asker) -> RequestDetail:
    request = db.scalar(select(AssistantRequest).where(
        AssistantRequest.organisation_id == user.organisation_id,
        AssistantRequest.user_id == user.id, AssistantRequest.id == request_id,
    ))
    if not request:
        raise AppError(404, "not_found", "That question doesn't exist or isn't yours to see.")
    return describe(db, user, request)


@router.post("/requests/{request_id}/reply")
def send_reply(
    request_id: int, db: Db, user: Asker, open_session: Annotated[SessionOpener, Depends(session_opener)],
) -> RequestDetail:
    """Sends the reply to an emailed problem without waiting for the decisions."""
    get_request(request_id, db, user)  # only your own
    db.commit()
    inbox_service.finish(open_session, request_id, now=True)
    db.expire_all()
    return get_request(request_id, db, user)
