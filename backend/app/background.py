"""Starts work that outlasts a request, such as a question to the AI model."""

import logging
from collections.abc import Callable

from fastapi import BackgroundTasks

from app.core.config import get_settings

log = logging.getLogger("business_os.background")


def start(background: BackgroundTasks, action: Callable, *args) -> None:
    """Runs it after the answer is sent. Vercel may stop a program once it has answered, so there the
    work is finished first, and the page finds it done when it next looks."""
    if not get_settings().vercel:
        background.add_task(action, *args)
        return
    try:
        action(*args)
    except Exception:
        log.exception("background work failed")  # the record stays, and is closed as stale
