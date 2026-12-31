"""Chooses the AI provider, checks its connection and reports faults in plain words."""

import logging
import time
from collections.abc import Callable
from typing import Literal, TypeVar

from pydantic import BaseModel

from app.core.config import Settings
from app.database.models import Organisation
from app.services import ai_claude, ai_gemini
from app.services.ai_types import AiError, Chat, Photo, Provider, Reply, Tool, ToolResult

log = logging.getLogger("business_os.ai")

T = TypeVar("T")

PROVIDERS: dict[str, Provider] = {"claude": ai_claude, "gemini": ai_gemini}


class AiStatus(BaseModel):
    state: Literal["connected", "not_configured", "error"]
    provider: str
    company: str
    model: str
    message: str
    can_solve: bool = False  # a described problem may start: if the model fails, rules take over


def provider() -> Provider:
    """AI_PROVIDER decides. If it is blank, Gemini is used when only its key is set."""
    # Settings are read afresh, so a key added to backend/.env works without a restart.
    settings = Settings()
    if settings.ai_provider:
        return PROVIDERS[settings.ai_provider]

    def filled(key) -> bool:
        return bool(key and key.get_secret_value().strip())

    only_gemini = filled(settings.gemini_api_key) and not filled(settings.anthropic_api_key)
    return PROVIDERS["gemini" if only_gemini else "claude"]


_cached: tuple[float, AiStatus] | None = None


def status() -> AiStatus:
    """Checks the connection with a free request. Success is remembered for five minutes."""
    global _cached
    current = provider()
    about = {"provider": current.name, "company": current.company, "model": current.model()}
    if _cached and _cached[0] > time.monotonic() and about.items() <= _cached[1].model_dump().items():
        return _cached[1]
    try:
        current.check()
    except Exception as exc:
        state, message = current.explain(exc)
        if state == "not_configured" and not Settings().ai_provider:
            message = "No AI key is set. Add GEMINI_API_KEY or ANTHROPIC_API_KEY to backend/.env."
        log.warning("AI check: %s (%s: %s)", message, type(exc).__name__, exc)
        found, seconds = AiStatus(
            state=state, message=message, can_solve=state == "error", **about), 5
    else:
        found, seconds = AiStatus(
            state="connected", message=f"{current.name} is connected.", can_solve=True, **about), 300
    _cached = (time.monotonic() + seconds, found)
    return found


def status_for(organisation: Organisation) -> AiStatus:
    """The connection as this organisation may use it. Demo visitors can be kept off the key."""
    if organisation.is_demo and not Settings().demo_may_use_ai:
        current = provider()
        return AiStatus(state="error", provider=current.name, company=current.company,
                        model=current.model(),
                        message="AI is switched off in this demo. Everything else works without it.")
    return status()


class Conversation:
    """A chat with the current provider whose faults all arrive as AiError."""

    def __init__(self, system: str, tools: list[Tool], quick: bool = False):
        self._provider = provider()
        self._chat: Chat = self._guard(lambda: self._provider.chat(system, tools, quick))

    def ask(self, question: str, photo: Photo | None = None) -> Reply:
        return self._guard(lambda: self._chat.ask(question, photo))

    def give(self, results: list[ToolResult], may_call: bool) -> Reply:
        return self._guard(lambda: self._chat.give(results, may_call))

    def _guard(self, action: Callable[[], T]) -> T:
        global _cached
        try:
            return action()
        except AiError:
            raise
        except Exception as exc:
            log.exception("AI request failed")
            _cached = None
            raise AiError(self._provider.explain(exc)[1]) from exc
