from datetime import UTC, datetime
from typing import Annotated

from fastapi import Cookie, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import AppError
from app.core.security import hash_token
from app.database.connection import get_db
from app.database.models import Role, User, UserSession

SESSION_COOKIE = "business_os_session"
HOME_COOKIE = "business_os_home"  # the visitor's own session, kept while they look at the demo

Db = Annotated[Session, Depends(get_db)]


def session_user(db: Session, token: str | None) -> User | None:
    """Whose live session this token is, if anyone's."""
    return db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(
            UserSession.token_hash == hash_token(token),
            UserSession.expires_at > datetime.now(UTC),
            User.is_active,
        )
        .options(
            joinedload(User.organisation),
            joinedload(User.role).options(selectinload(Role.permissions)),
        )
    ) if token else None


def current_user(
    db: Db, token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None
) -> User:
    user = session_user(db, token)
    if not user:
        raise AppError(401, "not_signed_in", "Sign in to continue.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def can(user: User, permission: str) -> bool:
    return any(p.key == permission for p in user.role.permissions)


def require(permission: str):
    """Dependency that returns the current user if their role holds the permission."""

    def check(user: CurrentUser) -> User:
        if not can(user, permission):
            raise AppError(403, "not_allowed", "Your role doesn't include access to this.")
        return user

    return Depends(check)
