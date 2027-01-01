"""Lets an outside clock start due work, on hosts where nothing runs between visits."""

import hmac
from typing import Annotated

from fastapi import APIRouter, Header

from app import scheduler
from app.core.config import get_settings
from app.core.errors import AppError

router = APIRouter(prefix="/api/schedule", tags=["System"])


@router.post("/check", status_code=204)
def check(authorization: Annotated[str, Header()] = "") -> None:
    """Runs due workflows and Autopilot checks, and looks for emailed problems, once."""
    secret = get_settings().cron_secret
    expected = f"Bearer {secret.get_secret_value()}" if secret and secret.get_secret_value() else ""
    if not expected or not hmac.compare_digest(authorization.encode(), expected.encode()):
        raise AppError(401, "not_allowed", "This address is for the site's own clock.")
    scheduler.check_once()
