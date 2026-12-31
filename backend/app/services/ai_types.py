"""What the Orchestrator and the AI providers exchange, whichever provider is in use."""

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

CHECK_SECONDS = 10.0


class AiError(Exception):
    """Carries a message that is safe and useful to show the user."""


@dataclass(frozen=True)
class Photo:
    data: bytes
    kind: str  # its media type, such as image/jpeg


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    inputs: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    call: ToolCall
    content: str
    failed: bool = False


@dataclass(frozen=True)
class Reply:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    calls: list[ToolCall] = field(default_factory=list)


class Chat(Protocol):
    """One conversation. Unfinished or declined replies raise AiError."""

    def ask(self, question: str, photo: Photo | None = None) -> Reply: ...

    def give(self, results: list[ToolResult], may_call: bool) -> Reply: ...


class Provider(Protocol):
    name: str
    company: str

    def model(self) -> str: ...

    def check(self) -> None:
        """Raises if the key or model can't be used. Must cost nothing."""

    def chat(self, system: str, tools: list[Tool], quick: bool = False) -> Chat:
        """quick: someone is watching, so prefer speed where the provider offers a choice."""

    def explain(self, exc: Exception) -> tuple[Literal["not_configured", "error"], str]: ...
