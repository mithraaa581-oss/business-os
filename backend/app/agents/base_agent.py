"""What every agent shares: capabilities, structured results and output checks.

An agent is a class whose capabilities are methods marked with @capability. The task
runner validates the inputs, calls the method, then checks the result before storing it.
No capability calls an AI model, and results say which figures are not plain records.
The Orchestrator is where the AI model chooses which capabilities to run.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.core.agents import AGENTS, AgentInfo
from app.core.errors import AppError
from app.database.models import AgentTask, Organisation, User

Format = Literal["text", "money", "number", "percent", "date"]
Basis = Literal["record", "estimate", "forecast", "recommendation"]
Value = str | Decimal | int | date | None


class Figure(BaseModel):
    label: str
    value: Value
    format: Format = "text"
    basis: Basis = "record"


class Column(BaseModel):
    key: str
    label: str
    format: Format = "text"


class Table(BaseModel):
    title: str
    columns: list[Column]
    rows: list[dict[str, Value]]  # may carry extra keys, such as ids, for other agents
    totals: dict[str, Decimal | int] = {}
    basis: Basis = "record"
    empty: str = "No records match."


class Draft(BaseModel):
    title: str
    body: str


class Recommendation(BaseModel):
    text: str
    needs_approval: bool = False


class Proposal(BaseModel):
    """Something a person can send for approval. See services/approval_service.py."""

    kind: str
    subject: str  # what it is about, so it can't be waiting twice
    title: str
    data: dict[str, Any]


class Result(BaseModel):
    summary: str = Field(min_length=1)
    figures: list[Figure] = []
    tables: list[Table] = []
    drafts: list[Draft] = []
    recommendations: list[Recommendation] = []
    proposals: list[Proposal] = []
    notes: list[str] = []
    sources: dict[str, int] = {}  # what was read, and how many records


class OutputError(Exception):
    """An agent produced a result that contradicts itself."""


class Inputs(BaseModel):
    """Base for capability inputs. `ui` settings on a field drive the form."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FormInputs(Inputs):
    """Inputs whose optional fields may be left empty, which a form sends as empty text."""

    @model_validator(mode="before")
    @classmethod
    def leave_out_blanks(cls, values: Any) -> Any:
        if not isinstance(values, dict):
            return values
        return {name: value for name, value in values.items() if value != "" or (
            name in cls.model_fields and cls.model_fields[name].is_required())}


def bad_input(**fields: str) -> AppError:
    return AppError(422, "invalid_input", "Some fields need attention.", fields)


def ui(**settings: Any) -> dict[str, Any]:
    """Form settings: widget, hint, options, options_from, private (never stored)."""
    return {"ui": settings}


@dataclass(frozen=True)
class Capability:
    key: str
    title: str
    description: str
    method: str
    inputs: type[Inputs]
    permissions: tuple[str, ...]
    asks: tuple[str, ...]  # "agent.capability" it may request from others
    proposes: bool  # can prepare things for approval


def capability(
    title: str,
    description: str,
    *,
    inputs: type[Inputs] = Inputs,
    permissions: tuple[str, ...] = (),
    asks: tuple[str, ...] = (),
    proposes: bool = False,
):
    def mark(method: Callable):
        method.capability = Capability(  # type: ignore[attr-defined]
            key=method.__name__, title=title, description=description, method=method.__name__,
            inputs=inputs, permissions=permissions, asks=asks, proposes=proposes,
        )
        return method

    return mark


@dataclass
class Context:
    """Everything a capability may use while it works on one task."""

    db: Session
    organisation: Organisation
    user: User
    today: date
    task: AgentTask
    ask_agent: Callable[["Context", str], Result | None]
    allowed: frozenset[str]
    asks: tuple[str, ...]
    notes: list[str] = field(default_factory=list)

    @property
    def org_id(self) -> int:
        return self.organisation.id

    def can(self, permission: str) -> bool:
        return permission in self.allowed

    def ask(self, target: str) -> Result | None:
        """Hand a task to another agent. None means it couldn't answer; a note says why."""
        if target not in self.asks:
            raise OutputError(f"{self.task.capability} does not declare that it asks {target}")
        return self.ask_agent(self, target)


class BaseAgent:
    key: ClassVar[str]
    capabilities: ClassVar[dict[str, Capability]]

    def __init_subclass__(cls) -> None:
        cls.capabilities = {
            name: value.capability
            for name, value in vars(cls).items()
            if hasattr(value, "capability")
        }

    @property
    def info(self) -> AgentInfo:
        return next(agent for agent in AGENTS if agent.key == self.key)

    def execute(self, ctx: Context, name: str, inputs: Inputs) -> Result:
        result = getattr(self, self.capabilities[name].method)(ctx, inputs)
        result.notes = [*result.notes, *ctx.notes]
        self.validate_output(result)
        return result

    def validate_output(self, result: Result) -> None:
        """Every column is filled and every stated total equals the sum of its rows."""
        for table in result.tables:
            keys = {column.key for column in table.columns}
            for row in table.rows:
                if missing := keys - row.keys():
                    raise OutputError(f"{table.title}: a row lacks {', '.join(sorted(missing))}")
            for key, stated in table.totals.items():
                actual = sum((row[key] or 0 for row in table.rows), Decimal(0))
                if actual != stated:
                    raise OutputError(f"{table.title}: {key} adds up to {actual}, not {stated}")


def make_table(title: str, columns: list[tuple], rows: list[dict[str, Any]], **options) -> Table:
    """Columns are (key, label) or (key, label, format)."""
    return Table(
        title=title,
        columns=[
            Column(key=c[0], label=c[1], format=c[2] if len(c) > 2 else "text") for c in columns
        ],
        rows=rows,
        **options,
    )


def total(rows: list[dict[str, Any]], key: str) -> Decimal:
    return sum((Decimal(row[key] or 0) for row in rows), Decimal(0))


def share(part: Decimal | int, whole: Decimal | int, places: str = "0.1") -> Decimal | None:
    """Percentage, or None when there is nothing to divide by."""
    if not whole:
        return None
    return (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal(places), ROUND_HALF_UP)


def money(amount: Decimal) -> Decimal:
    return Decimal(amount).quantize(Decimal("0.01"), ROUND_HALF_UP)


def count(number: int, one: str, many: str | None = None) -> str:
    return f"{number:,} {one if number == 1 else many or one + 's'}"
