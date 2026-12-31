"""Runs agent tasks and records what happened, including tasks agents give each other."""

import logging
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.agents.base_agent import BaseAgent, Capability, Context, Inputs, Result
from app.agents.registry import find_capability
from app.core.errors import AppError
from app.database.models import AgentTask, AgentTaskDependency, User
from app.services import audit_service
from app.services.dashboard_service import local_today

log = logging.getLogger("business_os.agents")

MAX_ATTEMPTS = 2
MAX_DEPTH = 4


def allowed_to(user: User) -> frozenset[str]:
    return frozenset(permission.key for permission in user.role.permissions)


def field_settings(field: Any) -> dict[str, Any]:
    return (field.json_schema_extra or {}).get("ui", {})


def stored_inputs(inputs: Inputs) -> dict[str, Any]:
    """Pasted text can hold personal data, so private fields keep only their length."""
    values = inputs.model_dump(mode="json")
    for name, field in type(inputs).model_fields.items():
        if field_settings(field).get("private"):
            values[name] = f"{len(values[name]):,} characters, not stored"
    return values


def parse_inputs(capability: Capability, raw: dict[str, Any]) -> Inputs:
    try:
        return capability.inputs.model_validate(raw)
    except ValidationError as exc:
        fields = {str(e["loc"][0]) if e["loc"] else "inputs": e["msg"] for e in exc.errors()}
        raise AppError(422, "invalid_input", "Some fields need attention.", fields) from None


def run_task(
    db: Session, user: User, agent_key: str, name: str, raw: dict[str, Any],
    priority: str = "normal", workflow: str | None = None,
) -> AgentTask:
    """Run a task a person asked for. The caller commits."""
    try:
        agent, capability = find_capability(f"{agent_key}.{name}")
    except KeyError:
        raise AppError(404, "not_found", "That agent doesn't do this.") from None
    if not allowed_to(user).issuperset(capability.permissions):
        raise AppError(403, "not_allowed", "Your role doesn't include access to this.")
    task, _ = _run(db, user, agent, capability, parse_inputs(capability, raw), priority)
    outcome = "completed" if task.status == "completed" else "could not complete"
    audit_service.record(
        db, user.organisation_id, f"agent.{task.status}",
        f"{agent.info.name} {outcome} “{capability.title}” for {user.full_name}",
        agent_name=agent.info.name, details={"task_id": task.id, **({"workflow": workflow} if workflow else {})},
    )
    return task


def _run(
    db: Session, user: User, agent: BaseAgent, capability: Capability, inputs: Inputs,
    priority: str, parent: AgentTask | None = None, depth: int = 1,
) -> tuple[AgentTask, Result | None]:
    task = AgentTask(
        organisation_id=user.organisation_id, requested_by_user_id=user.id,
        parent_id=parent.id if parent else None,
        requested_by_agent=parent.agent_key if parent else None,
        agent_key=agent.key, capability=capability.key, inputs=stored_inputs(inputs),
        priority=priority, status="running", attempts=0, started_at=datetime.now(UTC),
    )
    db.add(task)
    db.flush()
    if parent:
        db.add(AgentTaskDependency(
            organisation_id=user.organisation_id, task_id=parent.id, depends_on_id=task.id
        ))

    def ask(ctx: Context, target: str) -> Result | None:
        other, wanted = find_capability(target)
        if not ctx.allowed.issuperset(wanted.permissions):
            ctx.notes.append(
                f"{other.info.name} wasn't consulted, because your role doesn't include its figures."
            )
            return None
        if depth >= MAX_DEPTH:
            raise RuntimeError("Agents are asking each other in a loop")
        _, answer = _run(db, user, other, wanted, wanted.inputs(), priority, task, depth + 1)
        if answer is None:
            ctx.notes.append(f"{other.info.name} couldn't answer, so its figures are missing.")
        return answer

    result = None
    while result is None:
        task.attempts += 1
        try:
            # Whatever a failed attempt wrote, including tasks it handed out, is undone.
            with db.begin_nested():
                ctx = Context(
                    db=db, organisation=user.organisation, user=user,
                    today=local_today(user.organisation), task=task, ask_agent=ask,
                    allowed=allowed_to(user), asks=capability.asks,
                )
                result = agent.execute(ctx, capability.key, inputs)
                db.flush()
        except AppError:
            db.delete(task)  # The person's input needs correcting; there is nothing to record.
            db.flush()
            raise
        except OperationalError as exc:
            if exc.connection_invalidated:
                raise
            if task.attempts >= MAX_ATTEMPTS:  # e.g. a deadlock, worth one more try
                log.exception("task %s failed", task.id)
                break
        except Exception:
            log.exception("task %s (%s.%s) failed", task.id, agent.key, capability.key)
            break

    task.finished_at = datetime.now(UTC)
    if result is None:
        task.status = "failed"
        task.error = "Something went wrong while working on this. Nothing was changed."
    else:
        task.status, task.result = "completed", result.model_dump(mode="json")
    db.flush()
    return task, result
