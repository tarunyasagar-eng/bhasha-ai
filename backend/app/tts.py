"""Spoken replies in Telugu, Kannada and Hindi with Google Gemini's speech models.

Windows ships only English voices, so the desktop app asks the server for the audio. Replies are mostly the same
sentences again and again ("Opening Swiggy..."), so each one is kept on disk after the first time and comes back
instantly. Only the reply text is sent to Google (never the user's voice); on Gemini's free tier Google may use it
to improve its products.
Checked on 20 Dec 2026: gemini-3.8-flash-lite-tts answered in about 3 s, and our own speech recogniser transcribed its
Telugu, Kannada and Hindi audio back almost word for word.
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import wave
from pathlib import Path

import httpx

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODELS = [m.strip() for m in os.getenv("GEMINI_TTS_MODELS", "gemini-3.8-flash-lite-tts,gemini-3.8-flash-tts").split(",")
          if m.strip()]
VOICE = os.getenv("GEMINI_TTS_VOICE", "Kore")
LANGS = {"te", "kn", "hi", "en"}
MAX_CHARS = 400
_db = Path(os.getenv("DB_PATH") or Path(__file__).resolve().parent.parent / "bhasha_history.db")
CACHE = Path(os.getenv("TTS_CACHE") or _db.parent / "tts_cache")


def available() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))


def _key(text: str, lang: str) -> str:
    return hashlib.sha256(f"{VOICE}|{lang}|{text}".encode("utf-8")).hexdigest()[:32]


def _wav(pcm: bytes, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


async def speech(text: str, lang: str) -> bytes:
    """WAV audio of `text`. Raises RuntimeError when no model could make it."""
    text = (text or "").strip()[:MAX_CHARS]
    if not text:
        raise ValueError("empty text")
    path = CACHE / f"{_key(text, lang)}.wav"
    if path.exists():
        return path.read_bytes()
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set on the server")
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": VOICE}}}}}
    last = ""
    async with httpx.AsyncClient(timeout=15) as client:
        for model in MODELS:
            try:
                r = await client.post(API.format(model=model), headers={"x-goog-api-key": key}, json=body)
            except httpx.HTTPError as e:
                last = f"{model}: {type(e).__name__}"
                continue
            if r.status_code != 200:
                last = f"{model}: HTTP {r.status_code} {r.text[:150]}"
                continue
            try:
                part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
                pcm = base64.b64decode(part["data"])
            except (KeyError, IndexError, ValueError):
                last = f"{model}: no audio in the answer"
                continue
            mime = part.get("mimeType", "")
            rate = int(mime.split("rate=")[1].split(";")[0]) if "rate=" in mime else 24000
            audio = _wav(pcm, rate)
            try:
                CACHE.mkdir(parents=True, exist_ok=True)
                path.write_bytes(audio)
            except OSError:
                pass                                  # no cache is fine; it is only faster
            return audio
    raise RuntimeError(last or "no speech model answered")
