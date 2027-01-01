"""Signing in by fingerprint, face or device PIN (passkeys).

The device checks the finger and signs a random number. Only its public key is kept here. A passkey
works only at the address where it was made, and the browser enforces that.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from urllib.parse import urlsplit

import webauthn
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, options_to_json
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    PublicKeyCredentialHint,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.api.authentication import SessionOut, describe, open_session, visitor
from app.api.deps import CurrentUser, Db
from app.core.errors import AppError
from app.core.security import LoginThrottle, hash_token
from app.database.models import Passkey, PasskeyChallenge, User
from app.services import audit_service

router = APIRouter(prefix="/api/auth/passkeys", tags=["Authentication"])

LASTS = timedelta(minutes=5)
MOST = 10  # for one person
passkey_throttle = LoginThrottle(limit=60, window_seconds=900)  # tries started, not failures


class NewPasskey(BaseModel):
    credential: dict[str, Any]
    device: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class Devices(BaseModel):
    devices: list[Annotated[str, StringConstraints(max_length=1400)]] = Field(default=[], max_length=MOST)


class Proof(BaseModel):
    credential: dict[str, Any]


class PasskeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device: str
    created_at: datetime
    last_used_at: datetime | None


def site(request: Request) -> str:
    """The address of the page asking. Already checked against the allowed ones, in main.py."""
    origin = request.headers.get("origin", "").rstrip("/")
    if not urlsplit(origin).hostname:
        raise AppError(400, "no_origin", "Open this site in a browser to use a fingerprint.")
    return origin


Site = Annotated[str, Depends(site)]


def owner(user: CurrentUser) -> User:
    if user.organisation.is_demo:
        raise AppError(403, "demo", "The demo shop is temporary. Create your organisation to use a fingerprint.")
    return user


Owner = Annotated[User, Depends(owner)]


def remember(db: Session, challenge: bytes, user: User | None) -> None:
    now = datetime.now(UTC)
    db.execute(delete(PasskeyChallenge).where(PasskeyChallenge.expires_at <= now))
    db.add(PasskeyChallenge(challenge_hash=hash_token(bytes_to_base64url(challenge)),
                            user_id=user.id if user else None, expires_at=now + LASTS))
    db.commit()


def take_challenge(db: Session, credential: dict[str, Any], user: User | None) -> bytes:
    """The number this answers, if we gave it out. Used up at once, so an answer can't be sent twice."""
    try:
        signed = json.loads(base64url_to_bytes(credential["response"]["clientDataJSON"]))["challenge"]
        given = db.scalar(delete(PasskeyChallenge).where(
            PasskeyChallenge.challenge_hash == hash_token(signed),
            PasskeyChallenge.user_id.is_not_distinct_from(user.id if user else None),
            PasskeyChallenge.expires_at > datetime.now(UTC),
        ).returning(PasskeyChallenge.challenge_hash))
        db.commit()
        if given:
            return base64url_to_bytes(signed)
    except (KeyError, TypeError, ValueError, AttributeError):
        pass
    raise AppError(400, "expired", "That took too long. Try again.")


@router.get("")
def list_passkeys(db: Db, user: Owner) -> list[PasskeyOut]:
    return [PasskeyOut.model_validate(key) for key in db.scalars(
        select(Passkey).where(Passkey.user_id == user.id).order_by(Passkey.id))]


@router.post("/new/options")
def new_options(db: Db, user: Owner, origin: Site) -> dict[str, Any]:
    keys = db.scalars(select(Passkey).where(Passkey.user_id == user.id)).all()
    if len(keys) >= MOST:
        raise AppError(409, "too_many", f"You can use {MOST} devices. Remove one first.")
    host = urlsplit(origin).hostname
    options = webauthn.generate_registration_options(
        rp_id=host, rp_name="Business OS", user_id=f"business-os-user-{user.id}".encode(),
        user_name=user.email, user_display_name=user.full_name,
        exclude_credentials=[PublicKeyCredentialDescriptor(id=k.credential_id) for k in keys if k.site == host],
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.DISCOURAGED,  # kept by the device, not saved to an account
            user_verification=UserVerificationRequirement.REQUIRED),
        hints=[PublicKeyCredentialHint.CLIENT_DEVICE],
    )
    remember(db, options.challenge, user)
    return json.loads(options_to_json(options))


@router.post("/new", status_code=201)
def add_passkey(body: NewPasskey, db: Db, user: Owner, origin: Site) -> PasskeyOut:
    challenge = take_challenge(db, body.credential, user)
    host = urlsplit(origin).hostname
    try:
        found = webauthn.verify_registration_response(
            credential=body.credential, expected_challenge=challenge, expected_rp_id=host,
            expected_origin=origin, require_user_verification=True)
    except Exception as exc:  # the library has many kinds, and all mean the same here
        raise AppError(400, "not_confirmed", "That fingerprint couldn't be confirmed. Try again.") from exc
    if db.scalar(select(Passkey.id).where(Passkey.credential_id == found.credential_id)):
        raise AppError(409, "already_added", "This device is already set up.")
    key = Passkey(user_id=user.id, credential_id=found.credential_id, public_key=found.credential_public_key,
                  sign_count=found.sign_count, device=body.device, site=host)
    db.add(key)
    audit_service.record(db, user.organisation_id, "auth.passkey_added",
                         f"{user.full_name} set up fingerprint sign-in on {body.device}", actor=user)
    db.commit()
    return PasskeyOut.model_validate(key)


@router.delete("/{passkey_id}", status_code=204)
def remove_passkey(passkey_id: int, db: Db, user: Owner) -> None:
    key = db.scalar(select(Passkey).where(Passkey.id == passkey_id, Passkey.user_id == user.id))
    if not key:
        raise AppError(404, "not_found", "That device is no longer there.")
    audit_service.record(db, user.organisation_id, "auth.passkey_removed",
                         f"{user.full_name} removed fingerprint sign-in from {key.device}", actor=user)
    db.delete(key)
    db.commit()


@router.post("/sign-in/options")
def sign_in_options(body: Devices, request: Request, db: Db, origin: Site) -> dict[str, Any]:
    key = visitor(request)
    if passkey_throttle.blocked(key):
        raise AppError(429, "too_many_attempts", "Too many tries. Wait 15 minutes, or use your password.")
    passkey_throttle.fail(key)
    # The browser says which devices it remembers, and only those are sent back, whether or not they
    # exist here. So nobody can use this to learn who has an account.
    try:
        known = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(d), transports=[AuthenticatorTransport.INTERNAL])
                 for d in body.devices]
    except ValueError as exc:
        raise AppError(422, "invalid_input", "Sign in with your password.") from exc
    options = webauthn.generate_authentication_options(
        rp_id=urlsplit(origin).hostname, allow_credentials=known,
        user_verification=UserVerificationRequirement.REQUIRED)
    remember(db, options.challenge, None)
    return json.loads(options_to_json(options))


@router.post("/sign-in")
def sign_in(body: Proof, response: Response, db: Db, origin: Site) -> SessionOut:
    challenge = take_challenge(db, body.credential, None)
    refused = AppError(401, "not_recognised", "That fingerprint isn't set up here. Sign in with your password.")
    try:
        credential_id = base64url_to_bytes(body.credential["id"])
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise refused from exc
    key = db.scalar(select(Passkey).where(Passkey.credential_id == credential_id).with_for_update())
    if not key or not key.user.is_active:
        raise refused
    try:
        found = webauthn.verify_authentication_response(
            credential=body.credential, expected_challenge=challenge,
            expected_rp_id=urlsplit(origin).hostname, expected_origin=origin,
            credential_public_key=key.public_key, credential_current_sign_count=key.sign_count,
            require_user_verification=True)
    except Exception as exc:
        raise refused from exc
    key.sign_count, key.last_used_at = found.new_sign_count, func.now()
    open_session(db, key.user, response)
    audit_service.record(db, key.user.organisation_id, "auth.login",
                         f"{key.user.full_name} signed in with a fingerprint or device PIN", actor=key.user)
    db.commit()
    return describe(key.user)
