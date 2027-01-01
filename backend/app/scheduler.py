"""Runs due workflows and Autopilot checks, and looks for emailed problems, while the server is on.

Each has its own thread, checked every 20 seconds, so a long AI investigation never delays a workflow.
"""

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session, sessionmaker

from app.database.connection import get_engine
from app.orchestrator import autopilot
from app.services import inbox_service, workflow_service

log = logging.getLogger("business_os.scheduler")
CHECK_SECONDS = 20


JOBS: tuple[tuple[str, Callable[[Session], list[int]], Callable], ...] = (
    ("workflows", workflow_service.claim_due, workflow_service.execute),
    ("autopilot", autopilot.claim_due, autopilot.handle),
    ("inbox", inbox_service.claim_new, inbox_service.handle),
)


def _check(name: str, claim: Callable[[Session], list[int]], execute: Callable) -> None:
    open_session = sessionmaker(get_engine(), expire_on_commit=False)
    try:
        with open_session() as db:
            runs = claim(db)
        for run_id in runs:
            execute(open_session, run_id)
    except Exception:
        log.exception("could not check for due %s", name)  # e.g. the database is restarting


def check_once() -> None:
    """Every job once, side by side. Returns when they have all finished."""
    threads = [threading.Thread(target=_check, args=job, name=job[0]) for job in JOBS]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def _loop(stop: threading.Event, job: tuple) -> None:
    while not stop.wait(CHECK_SECONDS):
        _check(*job)


@contextmanager
def running() -> Iterator[None]:
    stop = threading.Event()
    threads = [threading.Thread(target=_loop, args=(stop, job), name=job[0], daemon=True) for job in JOBS]
    for thread in threads:
        thread.start()
    try:
        yield
    finally:
        stop.set()
        for thread in threads:
            thread.join(timeout=5)
