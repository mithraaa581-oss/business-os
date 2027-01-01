"""Signing in with a 6-digit PIN, in a browser where the person has signed in before.

A PIN is short, so it is never enough by itself: it only works together with a long secret kept in
that browser's cookie, and five wrong tries remove it.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.authentication import SessionOut, describe, open_session
from app.api.deps import Db
from app.api.passkeys import Owner
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import hash_password, hash_token, new_session_token, verify_password
from app.database.models import DevicePin
from app.services import audit_service

router = APIRouter(prefix="/api/auth/pins", tags=["Authentication"])

DEVICE_COOKIE, COOKIE_PATH = "business_os_device", "/api/auth/pins"
KEPT_SECONDS = 365 * 24 * 3600
TRIES = 5
MOST = 10  # for one person

DeviceToken = Annotated[str | None, Cookie(alias=DEVICE_COOKIE)]
Pin = Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


class NewPin(BaseModel):
    pin: Pin
    device: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class PinTry(BaseModel):
    pin: Pin


class PinOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device: str
    created_at: datetime
    last_used_at: datetime | None


class Here(BaseModel):
    name: str | None  # whose PIN this browser has, so the sign-in page can greet them


def too_easy(pin: str) -> bool:
    steps = {(int(b) - int(a)) % 10 for a, b in zip(pin, pin[1:])}
    return steps in ({0}, {1}, {9})  # 111111, 123456 and 654321


def pin_here(db: Session, token: str | None, lock: bool = False) -> DevicePin | None:
    if not token:
        return None
    found = select(DevicePin).where(DevicePin.token_hash == hash_token(token))
    pin = db.scalar(found.with_for_update() if lock else found)
    return pin if pin and pin.user.is_active else None


@router.get("")
def list_pins(db: Db, user: Owner) -> list[PinOut]:
    return [PinOut.model_validate(pin) for pin in db.scalars(
        select(DevicePin).where(DevicePin.user_id == user.id).order_by(DevicePin.id))]


@router.get("/here")
def here(db: Db, token: DeviceToken = None) -> Here:
    pin = pin_here(db, token)
    return Here(name=pin.user.full_name if pin else None)


@router.post("", status_code=201)
def set_pin(body: NewPin, response: Response, db: Db, user: Owner, token: DeviceToken = None) -> PinOut:
    if too_easy(body.pin):
        message = "That PIN is easy to guess. Choose another."
        raise AppError(422, "easy_pin", message, {"pin": message})
    if token:  # one PIN for each browser: a new one takes the place of the last
        db.execute(delete(DevicePin).where(DevicePin.token_hash == hash_token(token)))
    if db.scalar(select(func.count()).select_from(DevicePin).where(DevicePin.user_id == user.id)) >= MOST:
        raise AppError(409, "too_many", f"You can use {MOST} devices. Remove one first.")
    secret = new_session_token()
    pin = DevicePin(user_id=user.id, token_hash=hash_token(secret), pin_hash=hash_password(body.pin), device=body.device)
    db.add(pin)
    audit_service.record(db, user.organisation_id, "auth.pin_set",
                         f"{user.full_name} set a PIN on {body.device}", actor=user)
    db.commit()
    response.set_cookie(DEVICE_COOKIE, secret, max_age=KEPT_SECONDS, httponly=True, samesite="strict",
                        secure=get_settings().is_production, path=COOKIE_PATH)
    return PinOut.model_validate(pin)


@router.delete("/{pin_id}", status_code=204)
def remove_pin(pin_id: int, db: Db, user: Owner) -> None:
    pin = db.scalar(select(DevicePin).where(DevicePin.id == pin_id, DevicePin.user_id == user.id))
    if not pin:
        raise AppError(404, "not_found", "That device is no longer there.")
    audit_service.record(db, user.organisation_id, "auth.pin_removed",
                         f"{user.full_name} removed the PIN from {pin.device}", actor=user)
    db.delete(pin)
    db.commit()


@router.post("/sign-in")
def sign_in(body: PinTry, response: Response, db: Db, token: DeviceToken = None) -> SessionOut:
    pin = pin_here(db, token, lock=True)  # locked, so tries sent together are still counted one by one
    if not pin:
        raise AppError(401, "no_pin", "There is no PIN on this device any more. Sign in with your password.")
    user = pin.user
    if not verify_password(body.pin, pin.pin_hash):
        pin.failures += 1
        left = TRIES - pin.failures
        audit_service.record(db, user.organisation_id, "auth.login_failed", f"Wrong PIN for {user.email}")
        if left <= 0:
            db.delete(pin)
        db.commit()
        if left <= 0:
            raise AppError(401, "no_pin", "Too many wrong tries, so this PIN was removed. Sign in with your password.")
        raise AppError(401, "wrong_pin", f"That PIN isn't right. {left} {'try' if left == 1 else 'tries'} left.")
    pin.failures, pin.last_used_at = 0, func.now()
    open_session(db, user, response)
    audit_service.record(db, user.organisation_id, "auth.login", f"{user.full_name} signed in with a PIN", actor=user)
    db.commit()
    return describe(user)
