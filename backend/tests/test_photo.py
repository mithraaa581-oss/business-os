"""Photos: read into words by the AI model, checked by a person, and never stored."""

import base64
import json

import pytest
from sqlalchemy import func, select

from app.api import assistant
from app.core.security import LoginThrottle
from app.database.models import AssistantRequest
from tests.test_assistant import ai, claude, gemini, sign_in, use_settings  # noqa: F401  (fixtures)

URL = "/api/assistant/photo"
JPEG = b"\xff\xd8\xff" + b"a photo"


def body(data=JPEG, kind="image/jpeg"):
    return {"kind": kind, "data": base64.b64encode(data).decode()}


@pytest.fixture(autouse=True)
def fresh_throttle(monkeypatch):
    monkeypatch.setattr(assistant, "photo_throttle", LoginThrottle(limit=2, window_seconds=3600))


def test_a_photo_becomes_words_and_starts_nothing(ai, sign_in, db):  # noqa: F811
    ai.text("The box from Lumora Lighting arrived crushed.")
    found = sign_in("owner").post(URL, json=body())
    assert (found.status_code, found.json()) == (200, {"text": "The box from Lumora Lighting arrived crushed."})
    sent = json.dumps(ai.sent[0])
    assert base64.b64encode(JPEG).decode() in sent and "image/jpeg" in sent
    assert not ai.sent[0].get("tools") and "tool_choice" not in sent
    assert db.scalar(select(func.count(AssistantRequest.id))) == 0


def test_an_unclear_photo_is_said_to_be_unclear(ai, sign_in):  # noqa: F811
    ai.text("UNCLEAR.")
    response = sign_in("owner").post(URL, json=body())
    assert response.status_code == 422 and "closer" in response.json()["error"]["message"]


def test_other_files_are_not_sent_to_the_model(ai, sign_in):  # noqa: F811
    client = sign_in("owner")
    assert client.post(URL, json=body(b"<script>")).status_code == 422
    assert client.post(URL, json=body(kind="image/svg+xml")).status_code == 422
    assert client.post(URL, json=body(JPEG + b"x" * 4_000_000)).status_code == 422
    assert ai.sent == []


def test_a_failure_says_to_type_instead(ai, sign_in):  # noqa: F811
    ai.error(400, "broken")
    response = sign_in("owner").post(URL, json=body())
    assert response.status_code == 503 and "type the problem" in response.json()["error"]["message"]


def test_photos_need_sign_in_a_key_and_have_a_limit(claude, client, sign_in, monkeypatch):  # noqa: F811
    assert client.post(URL, json=body()).status_code == 401
    owner = sign_in("owner")
    for _ in range(2):
        claude.text("An empty shelf.")
        assert owner.post(URL, json=body()).status_code == 200
    assert owner.post(URL, json=body()).status_code == 429
    use_settings(monkeypatch)
    monkeypatch.setattr(assistant.ai_service, "status_for", lambda _: assistant.ai_service.AiStatus(
        state="not_configured", provider="Claude", company="Anthropic", model="m", message="No key"))
    assert owner.post(URL, json=body()).status_code == 503


def test_the_text_of_a_pdf_becomes_words_and_starts_nothing(ai, sign_in, db):  # noqa: F811
    ai.text("A bill from Lumora Lighting for $3,240, due 9 January.")
    owner = sign_in("owner")
    found = owner.post("/api/assistant/document", json={"text": "INVOICE LUM-3308 Lumora Lighting total 3240"})
    assert (found.status_code, found.json()["text"][:6]) == (200, "A bill")
    assert "LUM-3308" in json.dumps(ai.sent[0]) and not ai.sent[0].get("tools")
    assert db.scalar(select(func.count(AssistantRequest.id))) == 0
    for text in ("short", "x" * 60_001):
        assert owner.post("/api/assistant/document", json={"text": text}).status_code == 422
    ai.text("UNCLEAR")
    assert owner.post("/api/assistant/document", json={"text": "nothing useful in here at all"}).status_code == 422
    assert owner.post("/api/assistant/document", json={"text": "one more than the limit allows"}).status_code == 429
