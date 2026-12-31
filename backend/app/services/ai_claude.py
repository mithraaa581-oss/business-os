"""Claude, through Anthropic's SDK."""

import base64
from typing import Any

import anthropic

from app.core.config import Settings
from app.services.ai_types import (
    CHECK_SECONDS, AiError, Photo, Reply, Tool, ToolCall, ToolResult,
)

name, company = "Claude", "Anthropic"

REQUEST_SECONDS = 180.0
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# How the SDK reports, with a plain TypeError, that it found nothing to sign in with.
NO_CREDENTIALS = "Could not resolve authentication method"


def model() -> str:
    return Settings().claude_model


def _client() -> anthropic.Anthropic:
    key = Settings().anthropic_api_key
    # Without a key, the SDK looks for environment variables or an `ant auth login` sign-in.
    return anthropic.Anthropic(
        api_key=(key.get_secret_value().strip() if key else "") or None, timeout=REQUEST_SECONDS)


def check() -> None:
    _client().with_options(timeout=CHECK_SECONDS, max_retries=0).models.retrieve(model())


def explain(exc: Exception) -> tuple[Any, str]:
    if isinstance(exc, anthropic.AuthenticationError):
        return "error", "Claude rejected the API key. Check ANTHROPIC_API_KEY in backend/.env."
    if isinstance(exc, anthropic.PermissionDeniedError):
        return "error", "This API key isn't allowed to use the chosen Claude model."
    if isinstance(exc, anthropic.NotFoundError):
        return "error", "The Claude model wasn't found. Check CLAUDE_MODEL in backend/.env."
    if isinstance(exc, anthropic.RateLimitError):
        return "error", "Claude's usage limit has been reached. Wait a minute and try again."
    if isinstance(exc, anthropic.APIStatusError):
        if "credit balance" in str(exc).lower():
            return "error", "The Anthropic account has no credit. Add some under Billing in the " \
                            "Claude Console."
        if exc.status_code >= 500:
            return "error", "Claude is temporarily unavailable. Try again shortly."
        return "error", "Claude couldn't process the request. The server log has the details."
    if isinstance(exc, anthropic.APITimeoutError):
        return "error", "Claude took too long to answer. Try again."
    if isinstance(exc, anthropic.APIConnectionError):
        return "error", "Claude can't be reached. Check the server's internet connection."
    if isinstance(exc, anthropic.CredentialsError):
        return "error", "The saved Claude sign-in can't be used. Sign in again, or add " \
                        "ANTHROPIC_API_KEY to backend/.env."
    if isinstance(exc, TypeError) and NO_CREDENTIALS in str(exc):
        return "not_configured", "No Claude API key is set. Add ANTHROPIC_API_KEY to backend/.env."
    return "error", "The connection to Claude isn't working. The server log has the details."


class ClaudeChat:
    def __init__(self, system: str, tools: list[Tool], quick: bool = False):
        self._client, self._model, self._system = _client(), model(), system
        self._tools = [{"name": t.name, "description": t.description, "input_schema": t.schema}
                       for t in tools]
        self._messages: list[Any] = []

    def ask(self, question: str, photo: Photo | None = None) -> Reply:
        self._messages.append({"role": "user", "content": question if not photo else [
            {"type": "image", "source": {"type": "base64", "media_type": photo.kind,
                                         "data": base64.b64encode(photo.data).decode()}},
            {"type": "text", "text": question}]})
        return self._send(may_call=True)

    def give(self, results: list[ToolResult], may_call: bool) -> Reply:
        self._messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": r.call.id, "content": r.content,
             "is_error": r.failed} for r in results]})
        return self._send(may_call)

    def _send(self, may_call: bool) -> Reply:
        response = self._client.beta.messages.create(
            model=self._model,
            max_tokens=16_000,
            system=self._system,
            messages=self._messages,
            **({"tools": self._tools, "tool_choice": {"type": "auto" if may_call else "none"}}
               if self._tools else {}),
            output_config={"effort": "medium"},
            cache_control={"type": "ephemeral"},
            # If a safety check declines a request, a suitable model answers instead.
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        if response.stop_reason == "refusal":
            raise AiError("Claude declined to answer this question. Try rewording it.")
        if response.stop_reason == "max_tokens":
            raise AiError("The answer was too long to finish. Ask something narrower.")
        self._messages.append({"role": "assistant", "content": response.content})
        usage = response.usage
        return Reply(
            text="\n\n".join(b.text.strip() for b in response.content if b.type == "text").strip(),
            model=response.model,
            input_tokens=usage.input_tokens + (usage.cache_read_input_tokens or 0)
            + (usage.cache_creation_input_tokens or 0),
            output_tokens=usage.output_tokens,
            calls=[ToolCall(b.id, b.name, dict(b.input)) for b in response.content
                   if b.type == "tool_use"] if response.stop_reason == "tool_use" else [],
        )


chat = ClaudeChat
