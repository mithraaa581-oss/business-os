"""Gemini, through Google's SDK and its Interactions API."""

import base64
import logging
import time
from typing import Any

from google import genai
from google.genai import types

from app.core.config import Settings
from app.services.ai_types import (
    CHECK_SECONDS, AiError, Photo, Reply, Tool, ToolCall, ToolResult,
)

log = logging.getLogger("business_os.ai")

name, company = "Gemini", "Google"

REQUEST_SECONDS = 35.0
FIRST_TRY_SECONDS = 15.0  # shorter while there is a backup to turn to
BUSY_SECONDS = 600.0  # how long to go straight to the backup after the first model fails
_busy_until = 0.0


class NoKeyError(Exception):
    pass


def model() -> str:
    return Settings().gemini_model


def _http(seconds: float, attempts: int) -> types.HttpOptions:
    return types.HttpOptions(timeout=int(seconds * 1000),
                             retry_options=types.HttpRetryOptions(attempts=attempts))


def _client(seconds: float = REQUEST_SECONDS, attempts: int = 1) -> genai.Client:
    key = Settings().gemini_api_key
    value = key.get_secret_value().strip() if key else ""
    if not value:
        raise NoKeyError
    return genai.Client(api_key=value, http_options=_http(seconds, attempts))


def check() -> None:
    client = _client(CHECK_SECONDS, attempts=1)  # named, because the SDK closes unused clients
    client.models.get(model=model())


def _backup_may_help(exc: Exception) -> bool:
    """Overloads and slow answers, and usage limits, which Google counts for each model."""
    status = getattr(exc, "status_code", None)
    return isinstance(status, int) and (status == 429 or status >= 500) \
        or "Timeout" in type(exc).__name__


def explain(exc: Exception) -> tuple[Any, str]:
    if isinstance(exc, NoKeyError):
        return "not_configured", "No Gemini API key is set. Add GEMINI_API_KEY to backend/.env."
    # The SDK has two unrelated error families, so go by what they both carry.
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    text = str(exc)
    # Google answers a bad key with 400, not 401.
    if status == 401 or "API_KEY_INVALID" in text or "reported as leaked" in text:
        return "error", "Google rejected the API key. Check GEMINI_API_KEY in backend/.env."
    if status == 402 or "billing" in text.lower() and status in (400, 403):
        return "error", "Google needs billing or credit on this key's project. Check it in " \
                        "Google AI Studio."
    if status == 403:
        return "error", "This API key isn't allowed to use the chosen Gemini model."
    if status == 404:
        return "error", "The Gemini model wasn't found. Check GEMINI_MODEL in backend/.env."
    if status == 429:
        return "error", "Gemini's usage limit has been reached. Wait a minute and try again. " \
                        "If it keeps happening, the daily limit is used up."
    if isinstance(status, int) and status >= 500:
        return "error", "Gemini is temporarily unavailable. Try again shortly."
    if isinstance(status, int):
        return "error", "Gemini couldn't process the request. The server log has the details."
    kind = type(exc).__name__
    if "Timeout" in kind:
        return "error", "Gemini took too long to answer. Try again."
    if "Connect" in kind:
        return "error", "Gemini can't be reached. Check the server's internet connection."
    return "error", "The connection to Gemini isn't working. The server log has the details."


class GeminiChat:
    def __init__(self, system: str, tools: list[Tool], quick: bool = False):
        self._model, self._system = model(), system
        self._backup = Settings().gemini_backup_model
        self._quick = quick and bool(self._backup)
        if self._quick:  # the lighter model first, and the main one if it can't answer
            self._model, self._backup = self._backup, self._model
        # A short overload is common, so the quick model gets a second go before the main one.
        self._client = _client(FIRST_TRY_SECONDS if self._backup else REQUEST_SECONDS,
                               attempts=2 if self._quick else 1)
        if self._backup and not self._quick and time.monotonic() < _busy_until:
            self._use_backup()
        self._tools = [{"type": "function", "name": t.name, "description": t.description,
                        "parameters": t.schema} for t in tools]
        self._steps: list[Any] = []

    def ask(self, question: str, photo: Photo | None = None) -> Reply:
        content = [{"type": "text", "text": question}]
        if photo:
            content.insert(0, {"type": "image", "mime_type": photo.kind,
                               "data": base64.b64encode(photo.data).decode()})
        self._steps.append({"type": "user_input", "content": content})
        return self._send(may_call=True)

    def give(self, results: list[ToolResult], may_call: bool) -> Reply:
        self._steps += [{"type": "function_result", "name": r.call.name, "call_id": r.call.id,
                         "result": r.content, "is_error": r.failed} for r in results]
        return self._send(may_call)

    def _use_backup(self) -> None:
        client = _client(FIRST_TRY_SECONDS) if self._quick else _client(attempts=2)
        self._client, self._model, self._backup = client, self._backup, ""

    def _send(self, may_call: bool) -> Reply:
        global _busy_until
        try:
            response = self._create(may_call)
        except Exception as exc:
            if not self._backup or not _backup_may_help(exc):
                raise
            log.warning("%s is overloaded or at its limit (%s), using %s",
                        self._model, type(exc).__name__, self._backup)
            if not self._quick:
                _busy_until = time.monotonic() + BUSY_SECONDS
            self._use_backup()
            response = self._create(may_call)
        return self._read(response)

    def _create(self, may_call: bool) -> Any:
        return self._client.interactions.create(
            model=self._model,
            system_instruction=self._system,
            input=self._steps,
            **({"tools": self._tools} if self._tools else {}),
            generation_config={
                "thinking_level": "low" if self._quick else "medium",
                **({"tool_choice": "auto" if may_call else "none"} if self._tools else {}),
                "max_output_tokens": 32_000,  # includes thinking
            },
            store=False,  # the conversation is kept here and not in Google's history
        )

    def _read(self, response: Any) -> Reply:
        if response.status == "incomplete":
            raise AiError("The answer was too long to finish. Ask something narrower.")
        if response.status not in ("completed", "requires_action"):
            log.error("Gemini ended with status %s", response.status)
            raise AiError("Gemini stopped before answering. Try rewording the question.")
        steps = response.steps or []
        # Every step goes back unchanged, thoughts included, or the next request is rejected.
        self._steps += [step.model_dump() for step in steps]
        usage = response.usage
        return Reply(
            text=(response.output_text or "").strip(),
            model=str(response.model or self._model),
            input_tokens=(usage.total_input_tokens or 0) if usage else 0,
            output_tokens=((usage.total_output_tokens or 0) + (usage.total_thought_tokens or 0))
            if usage else 0,
            calls=[ToolCall(s.id, s.name, dict(s.arguments or {})) for s in steps
                   if s.type == "function_call"],
        )


chat = GeminiChat
