"""Reading an answer aloud when the device has no voice for its language."""

import pytest
from google.genai import types

from app.api import assistant
from app.core.security import LoginThrottle
from app.services import speech_service
from tests.test_assistant import claude, gemini, sign_in  # noqa: F401  (fixtures)

URL = "/api/assistant/speech"


@pytest.fixture(autouse=True)
def fresh_limit(monkeypatch):
    monkeypatch.setattr(assistant, "voice_throttle", LoginThrottle(limit=2, window_seconds=3600))


def test_the_next_model_takes_over_and_bare_samples_get_a_header(gemini, sign_in, monkeypatch):  # noqa: F811
    asked = []

    def speech(client, model, text):
        asked.append(model)
        if len(asked) == 1:
            raise RuntimeError("limit reached")
        return types.Blob(data=b"\0\0" * 100, mime_type="audio/L16;rate=24000")

    monkeypatch.setattr(speech_service, "_speech", speech)
    found = sign_in("owner").post(URL, json={"text": "வணக்கம்"})
    assert found.status_code == 200 and found.content.startswith(b"RIFF")
    assert asked == list(speech_service.MODELS[:2])


def test_it_says_so_when_no_voice_answers(gemini, sign_in, monkeypatch):  # noqa: F811
    def speech(*_):
        raise RuntimeError("limit reached")

    monkeypatch.setattr(speech_service, "_speech", speech)
    owner = sign_in("owner")
    assert owner.post(URL, json={"text": "नमस्ते"}).status_code == 503
    assert owner.post(URL, json={"text": ""}).status_code == 422
    assert owner.post(URL, json={"text": "x" * 501}).status_code == 422
    owner.post(URL, json={"text": "नमस्ते"})
    assert owner.post(URL, json={"text": "नमस्ते"}).status_code == 429


def test_it_needs_gemini_and_someone_signed_in(claude, sign_in, client):  # noqa: F811
    assert client.post(URL, json={"text": "hello"}).status_code == 401
    assert sign_in("owner").post(URL, json={"text": "hello"}).status_code == 503
