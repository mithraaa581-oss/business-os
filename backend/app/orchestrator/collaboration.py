"""Collaborations: several agents work through one business problem, in an order set by what each needs.

No AI is used. Every step is a real agent task under the permissions of the person who started it,
and the page shows what is stored here, so a status can't say more than what happened.
"""

import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.registry import find_capability
from app.core.errors import AppError
from app.core.permissions import AGENTS_RUN
from app.database.models import Collaboration, User
from app.services import audit_service
from app.services.agent_service import allowed_to, run_task

log = logging.getLogger("business_os.collaboration")
STALE_AFTER = timedelta(minutes=15)
SessionOpener = Callable[[], AbstractContextManager[Session]]


@dataclass(frozen=True)
class Step:
    target: str
    why: str
    needs: tuple[int, ...] = ()  # positions of the steps that have to finish first


@dataclass(frozen=True)
class Playbook:
    key: str
    name: str
    problem: str
    steps: tuple[Step, ...]


PLAYBOOKS = [
    Playbook("cash", "Late payments and falling sales",
             "Customers are paying late and sales are down. Who is behind it, and what do we do first?", (
        Step("finance.overdue_payments", "Find out who owes money and how late it is."),
        Step("sales_marketing.sales_trends", "Measure how far sales have moved, and in which products."),
        Step("sales_marketing.customer_activity", "See which customers buy less, and whether they also owe.", (0, 1)),
        Step("finance.draft_reminders", "Prepare a reminder for each customer who is late.", (0,)),
        Step("customer_service.draft_replies", "Prepare replies, so nobody is chased while a complaint is ignored.", (2,)),
        Step("administration.follow_ups", "Put everything into one list, most urgent first.", (2, 3, 4)),
    )),
    Playbook("stock", "Empty shelves and late suppliers",
             "Items are running out while deliveries are late. What do we order, and can we afford it?", (
        Step("inventory.stock_levels", "Find what has run out or soon will."),
        Step("inventory.supplier_performance", "Check which suppliers deliver on time."),
        Step("inventory.reorder_plan", "Work out what to order, how much and from whom.", (0, 1)),
        Step("finance.cash_flow", "Check that there is cash for the orders.", (2,)),
        Step("customer_service.open_complaints", "See which customers are already affected.", (0,)),
        Step("administration.follow_ups", "Put everything into one list, most urgent first.", (3, 4)),
    )),
    Playbook("risk", "Money leaving the business",
             "Are we paying for something twice, or more than we should?", (
        Step("risk.duplicate_bills", "Look for bills that were charged twice."),
        Step("business_intelligence.unusual", "Look for expenses far above the usual amount."),
        Step("finance.reconcile", "Compare payments with invoices and orders."),
        Step("compliance.missing_documents", "Check that the paperwork is on file."),
        Step("business_intelligence.explain_costs", "Explain what is driving costs this month.", (1, 2)),
        Step("risk.risk_check", "Bring the findings together into one check.", (0, 1, 2)),
    )),
]
BY_KEY = {playbook.key: playbook for playbook in PLAYBOOKS}
# Fail at startup, not mid-run, if a step names an unknown task or needs a later step.
for _playbook in PLAYBOOKS:
    for _position, _step in enumerate(_playbook.steps):
        find_capability(_step.target)
        assert all(need < _position for need in _step.needs)


def playbooks_for(user: User) -> list[Playbook]:
    allowed = allowed_to(user)
    return [p for p in PLAYBOOKS
            if all(allowed.issuperset(find_capability(s.target)[1].permissions) for s in p.steps)]


def visible(user: User):
    return select(Collaboration).where(
        Collaboration.organisation_id == user.organisation_id, Collaboration.user_id == user.id)


def find(db: Session, user: User, run_id: int) -> Collaboration:
    run = db.scalar(visible(user).where(Collaboration.id == run_id))
    if not run:
        raise AppError(404, "not_found", "That collaboration doesn't exist or isn't yours to see.")
    return run


def close_stale(db: Session, user: User) -> None:
    db.execute(update(Collaboration).where(
        Collaboration.organisation_id == user.organisation_id, Collaboration.status == "running",
        Collaboration.started_at < datetime.now(UTC) - STALE_AFTER,
    ).values(status="failed", finished_at=datetime.now(UTC)))


BLANK = {"status": "waiting", "task_id": None, "note": None, "started_at": None, "finished_at": None}


def _busy() -> AppError:
    return AppError(409, "already_running", "Your last collaboration is still running.")


def start(db: Session, user: User, key: str) -> Collaboration:
    close_stale(db, user)
    playbook = next((p for p in playbooks_for(user) if p.key == key), None)
    if not playbook:
        raise AppError(404, "not_found", "That isn't available, or your role doesn't include it.")
    run = Collaboration(
        organisation_id=user.organisation_id, user_id=user.id, playbook=key, status="running",
        steps=[{"target": s.target, "why": s.why, "needs": list(s.needs), **BLANK}
               for s in playbook.steps],
        started_at=datetime.now(UTC),
    )
    try:
        with db.begin_nested():
            db.add(run)
            db.flush()
    except IntegrityError:
        raise _busy() from None
    audit_service.record(db, user.organisation_id, "collaboration.started",
                         f"{user.full_name} asked {len({s.target.split('.')[0] for s in playbook.steps})} "
                         f"agents to look into “{playbook.name}”", actor=user,
                         details={"collaboration_id": run.id})
    return run


def retry(db: Session, user: User, run_id: int) -> Collaboration:
    """Run again only the steps that didn't finish. Finished ones keep their result."""
    close_stale(db, user)
    run = db.scalar(visible(user).where(Collaboration.id == run_id).with_for_update())
    if not run:
        raise AppError(404, "not_found", "That collaboration doesn't exist or isn't yours to see.")
    if run.status not in ("partial", "failed"):
        raise AppError(409, "nothing_to_retry", "There is nothing left to run again.")
    try:
        with db.begin_nested():
            run.steps = [s if s["status"] == "completed" else {**s, **BLANK} for s in run.steps]
            run.status, run.started_at, run.finished_at = "running", datetime.now(UTC), None
            db.flush()
    except IntegrityError:
        raise _busy() from None
    return run


def execute(open_session: SessionOpener, run_id: int) -> None:
    """Runs in the background. Each change is saved at once, so the page shows real progress."""
    try:
        with open_session() as db:
            steps = db.get_one(Collaboration, run_id).steps
        done = {i for i, step in enumerate(steps) if step["status"] == "completed"}
        for position, step in enumerate(steps):
            if position in done:
                continue
            now = datetime.now(UTC).isoformat()
            if missing := [i for i in step["needs"] if i not in done]:
                titles = ", ".join(find_capability(steps[i]["target"])[1].title for i in missing)
                change = {"status": "skipped", "note": f"It needs {titles}, which didn't finish."}
            else:
                _save(open_session, run_id, position, {"status": "running", "started_at": now})
                try:
                    with open_session() as db:
                        change = _do_step(db, run_id, step["target"])
                        db.commit()
                except Exception:
                    log.exception("collaboration %s, step %s failed", run_id, position + 1)
                    change = {"status": "failed", "note": "Something went wrong. Nothing was changed."}
            if change["status"] == "completed":
                done.add(position)
            _save(open_session, run_id, position,
                  {**change, "finished_at": datetime.now(UTC).isoformat()})
        _finish(open_session, run_id)
    except Exception:
        log.exception("collaboration %s stopped", run_id)  # close_stale tidies up


def _save(open_session: SessionOpener, run_id: int, position: int, change: dict[str, Any]) -> None:
    with open_session() as db:
        run = db.get_one(Collaboration, run_id, with_for_update=True)
        run.steps = [{**s, **change} if i == position else s for i, s in enumerate(run.steps)]
        db.commit()


def _do_step(db: Session, run_id: int, target: str) -> dict[str, Any]:
    user = db.get_one(Collaboration, run_id).user
    if not user.is_active or AGENTS_RUN not in allowed_to(user):
        return {"status": "skipped", "note": f"{user.full_name} can no longer run agent tasks."}
    try:
        task = run_task(db, user, *target.split("."), {})
    except AppError as exc:
        return {"status": "skipped", "note": exc.message}
    if task.status != "completed":
        return {"status": "failed", "task_id": task.id, "note": task.error}
    return {"status": "completed", "task_id": task.id}


def _finish(open_session: SessionOpener, run_id: int) -> None:
    with open_session() as db:
        run = db.get_one(Collaboration, run_id, with_for_update=True)
        done = sum(step["status"] == "completed" for step in run.steps)
        run.status = "completed" if done == len(run.steps) else "partial" if done else "failed"
        run.finished_at = datetime.now(UTC)
        audit_service.record(
            db, run.organisation_id, f"collaboration.{run.status}",
            f"Agents finished {done} of {len(run.steps)} steps of “{BY_KEY[run.playbook].name}”",
            agent_name="BIZIQ", details={"collaboration_id": run.id})
        db.commit()
