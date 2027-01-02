"""Reads an answer aloud, for a device without a voice in that language. Nothing is stored."""

import io
import logging
import re
import wave

from google import genai
from google.genai import types

from app.core.config import Settings
from app.core.errors import AppError

log = logging.getLogger("business_os.speech")

# Google counts the free limit of each model separately, so the next one takes over.
MODELS = ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview")
VOICE = "Kore"
SECONDS = 20  # for each model
MAX_TEXT = 500  # about half a minute, which stays under what Vercel can send back


def unavailable() -> AppError:
    return AppError(503, "voice_unavailable", "The voice isn't available right now. You can read the answer instead.")


def _speech(client: genai.Client, model: str, text: str) -> types.Blob:
    response = client.models.generate_content(
        model=model, contents=text,
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE)))))
    sound = response.candidates[0].content.parts[0].inline_data
    if not sound or not sound.data:
        raise ValueError("no sound")
    return sound


def as_wav(sound: types.Blob) -> bytes:
    """Some models send bare samples, which a browser can't play without a header."""
    if sound.data.startswith(b"RIFF"):
        return sound.data
    rate = re.search(r"rate=(\d+)", sound.mime_type or "")
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(int(rate[1]) if rate else 24_000)
        out.writeframes(sound.data)
    return file.getvalue()


def speak(text: str) -> bytes:
    secret = Settings().gemini_api_key
    key = secret.get_secret_value().strip() if secret else ""
    if not key:
        raise unavailable()
    client = genai.Client(api_key=key, http_options=types.HttpOptions(
        api_version="v1beta", timeout=SECONDS * 1000, retry_options=types.HttpRetryOptions(attempts=1)))
    for model in MODELS:
        try:
            return as_wav(_speech(client, model, text))
        except Exception as exc:  # the SDK has several unrelated error families
            log.warning("%s couldn't speak: %s", model, type(exc).__name__)
    raise unavailable()
