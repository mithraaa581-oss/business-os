from datetime import UTC, datetime, timedelta
from typing import Annotated
from zoneinfo import available_timezones

from fastapi import APIRouter, Cookie, Request, Response
from pydantic import BaseModel, EmailStr, Field, StringConstraints, field_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import HOME_COOKIE, SESSION_COOKIE, CurrentUser, Db, session_user
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import (
    hash_password,
    hash_token,
    LoginThrottle,
    login_throttle,
    new_session_token,
    verify_password,
)
from app.database.models import Organisation, User, UserSession
from app.services import audit_service, demo_service

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

demo_throttle = LoginThrottle(limit=20, window_seconds=3600)  # demos started, not failures

Token = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]
HomeToken = Annotated[str | None, Cookie(alias=HOME_COOKIE)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class RegisterRequest(BaseModel):
    organisation_name: Name
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    timezone: str
    full_name: Name
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str) -> str:
        if value not in available_timezones():
            raise ValueError("Unknown time zone")
        return value


class OrganisationOut(BaseModel):
    id: int
    name: str
    currency: str
    timezone: str
    is_demo: bool


class SessionOut(BaseModel):
    full_name: str
    email: str
    role: str
    permissions: list[str]
    organisation: OrganisationOut
    home: str | None = None  # in the demo: the business the visitor can go back to


def describe(user: User, home: User | None = None) -> SessionOut:
    org = user.organisation
    return SessionOut(
        full_name=user.full_name,
        email=user.email,
        role=user.role.name,
        permissions=sorted(p.key for p in user.role.permissions),
        organisation=OrganisationOut(
            id=org.id, name=org.name, currency=org.currency, timezone=org.timezone,
            is_demo=org.is_demo,
        ),
        home=home.organisation.name if home else None,
    )


def set_cookie(response: Response, name: str, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        name, token, max_age=settings.session_hours * 3600,
        httponly=True, samesite="lax", secure=settings.is_production, path="/api",
    )


def own_business(db: Db, token: str | None) -> User | None:
    """The person behind this session, unless it is a demo one."""
    user = session_user(db, token)
    return user if user and not user.organisation.is_demo else None


def open_session(db: Db, user: User, response: Response) -> None:
    now = datetime.now(UTC)
    lifetime = timedelta(hours=get_settings().session_hours)
    db.execute(
        delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now)
    )
    token = new_session_token()
    db.add(UserSession(token_hash=hash_token(token), user_id=user.id, expires_at=now + lifetime))
    set_cookie(response, SESSION_COOKIE, token)
    response.delete_cookie(HOME_COOKIE, path="/api")


def visitor(request: Request) -> str:
    """Who is asking, for the limits on tries. Behind a host, every connection comes from the host."""
    header = get_settings().client_ip_header
    return (header and request.headers.get(header)) or (request.client.host if request.client else "")


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: Db) -> SessionOut:
    email = body.email.strip().lower()
    key = f"{visitor(request)}|{email}"
    if login_throttle.blocked(key):
        raise AppError(
            429, "too_many_attempts", "Too many failed sign-ins. Try again in 15 minutes."
        )
    user = db.scalar(select(User).where(User.email == email))
    valid = verify_password(body.password, user.password_hash if user else None)
    if not (user and valid and user.is_active):
        login_throttle.fail(key)
        if user:
            audit_service.record(
                db, user.organisation_id, "auth.login_failed", f"Failed sign-in for {email}"
            )
            db.commit()
        raise AppError(401, "wrong_credentials", "That email and password don't match.")
    login_throttle.clear(key)
    open_session(db, user, response)
    audit_service.record(
        db, user.organisation_id, "auth.login", f"{user.full_name} signed in", actor=user
    )
    db.commit()
    return describe(user)


@router.post("/demo", status_code=201)
def explore_demo(
    request: Request, response: Response, db: Db, token: Token = None, home_token: HomeToken = None
) -> SessionOut:
    """Sign in to a private copy of the demo business. Nothing in it is shared or real.

    Someone already signed in keeps their own session aside, to go back to."""
    if not get_settings().demo_enabled:
        raise AppError(404, "demo_off", "The demo business isn't available here.")
    key = f"demo|{visitor(request)}"
    if demo_throttle.blocked(key):
        raise AppError(429, "too_many_demos", "Too many demos were started from here. Try again later.")
    demo_throttle.fail(key)
    kept = next((t for t in (token, home_token) if own_business(db, t)), None)
    user = demo_service.create_visit(db)
    open_session(db, user, response)
    if kept:
        set_cookie(response, HOME_COOKIE, kept)
    audit_service.record(db, user.organisation_id, "auth.login",
                         f"{user.full_name} opened the demo business", actor=user)
    db.commit()
    return describe(user, own_business(db, kept))


@router.post("/demo/leave")
def leave_demo(
    user: CurrentUser, response: Response, db: Db, token: Token = None, home_token: HomeToken = None
) -> SessionOut:
    """Go back from the demo to the visitor's own business, if they came from one."""
    home = own_business(db, home_token)
    if not (home and user.organisation.is_demo):
        raise AppError(409, "no_way_back", "Sign out, then sign in to your business again.")
    db.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))
    db.commit()
    set_cookie(response, SESSION_COOKIE, home_token)
    response.delete_cookie(HOME_COOKIE, path="/api")
    return describe(home)


@router.post("/register", status_code=201)
def register(body: RegisterRequest, response: Response, db: Db) -> SessionOut:
    """Create an organisation and its owner."""
    organisation = Organisation(
        name=body.organisation_name, currency=body.currency, timezone=body.timezone
    )
    db.add(organisation)
    db.flush()
    user = User(
        organisation_id=organisation.id,
        email=body.email.lower(),
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role_key="owner",
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        message = "You already have an account with this email. Choose Sign in below."
        raise AppError(409, "email_taken", message, {"email": message}) from exc
    open_session(db, user, response)
    audit_service.record(
        db, organisation.id, "organisation.created", f"{organisation.name} was created", actor=user
    )
    db.commit()
    return describe(user)


@router.post("/logout", status_code=204)
def logout(
    response: Response, db: Db, token: Token = None, home_token: HomeToken = None
) -> None:
    hashes = [hash_token(t) for t in (token, home_token) if t]
    if hashes:
        db.execute(delete(UserSession).where(UserSession.token_hash.in_(hashes)))
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/api")
    response.delete_cookie(HOME_COOKIE, path="/api")


@router.get("/me")
def me(user: CurrentUser, db: Db, home_token: HomeToken = None) -> SessionOut:
    return describe(user, own_business(db, home_token) if user.organisation.is_demo else None)
