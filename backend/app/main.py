import csv
import json
import os
import time
from datetime import datetime
import shutil
import uuid
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # before importing modules that read env at import time

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from app import agent, asr, collect, db, executor, nlu, tts  # noqa: E402
from app.asr import transcribe_audio  # noqa: E402

APP_NAME = os.getenv("APP_NAME", "BHASHA AI 2.0")
BASE = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
DATASET_DIR = BASE.parent / "eval" / "data"
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "20"))
LOW_CONFIDENCE = float(os.getenv("LOW_CONFIDENCE", "0.55"))
ALLOWED = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac", ".aac", ".opus"}

app = FastAPI(title=APP_NAME, version="2.0.0")
app.include_router(collect.router)
app.add_middleware(
    CORSMiddleware,
    # comma-separated; add your hosted frontend URL when deploying
    allow_origins=[o.strip() for o in os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()],
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)

# session_id -> {"intent", "slots", "stage": "needs_info" | "awaiting_confirmation"}
# Stored in SQLite so they survive restarts (see db.SessionStore). A pending turn expires after PENDING_TTL_MIN.
SESSION_LANG = db.SessionStore("lang", ttl_seconds=12 * 3600)        # last language per conversation, for 'Auto'
SESSIONS = db.SessionStore("pending", ttl_seconds=float(os.getenv("PENDING_TTL_MIN", "15")) * 60)


@app.on_event("startup")
def startup():
    db.init_db()
    # Load the understanding model (and local Whisper, if it is the main recogniser) now, so the first
    # spoken request doesn't pay a multi-second loading delay.
    import threading

    def _warm():
        try:
            from app import nlu_local
            if nlu.provider() == "local" and nlu_local.available():
                nlu_local.understand("hello", None, datetime.now())
            if os.getenv("ASR_PROVIDER", "whisper").lower() == "whisper":
                for lang in asr.SUPPORTED:                      # load every language model once, up front
                    asr._load_whisper(asr.model_for(lang))
                asr._load_whisper(os.getenv("WHISPER_LID_MODEL", "small"))
        except Exception as e:  # warm-up is best effort
            print("warm-up skipped:", e)
    if os.getenv("WARMUP", "1") != "0":
        threading.Thread(target=_warm, daemon=True).start()


@app.get("/api")
def root():
    return {"message": "BHASHA AI 2.0 API is running", "team": "VOXNOVA"}


def _asr_status() -> str:
    from app.asr import LANG_NAMES, model_for
    provider = os.getenv("ASR_PROVIDER", "whisper").lower()
    if provider == "sarvam":
        return "sarvam (cloud)"
    names = {l: Path(model_for(l)).name for l in LANG_NAMES}
    tuned = [l for l, n in names.items() if n.startswith("voxnova")]
    return f"VOXNOVA Whisper ({', '.join(f'{l}: {n}' for l, n in names.items())}); fine-tuned: {', '.join(tuned) or 'none'}"


def _nlu_status() -> str:
    from app import nlu_local
    p = nlu.provider()
    if p == "local":
        if not nlu_local.available():
            return "local model NOT FOUND (rules fallback)"
        import json
        cfg = json.loads((nlu_local.model_dir() / "config.json").read_text(encoding="utf-8"))
        base = cfg.get("base_model", "model").split("/")[-1]
        return f"VOXNOVA {base} (local, {cfg.get('onnx_format', 'ONNX').split(' (')[0]})"
    return nlu.MODEL if p == "claude" else "keyword rules"


@app.get("/api/health")
def health():
    return {
        "status": "healthy",
        "asr": _asr_status(),
        "nlu_model": _nlu_status(),
        "ffmpeg_denoise": bool(os.getenv("FFMPEG_PATH") or shutil.which("ffmpeg")),
        "any_website_agent": agent.available(),
        "native_voice": tts.available(),
    }


@app.get("/api/history")
def history():
    return db.get_history()


@app.get("/api/bookings")
def bookings():
    return [executor.refresh_status(b) for b in db.list_bookings()]


@app.get("/api/bookings/{booking_id}")
def booking(booking_id: str):
    b = db.get_booking(booking_id)
    if not b:
        raise HTTPException(404, "Booking not found")
    return executor.refresh_status(b)


# ------------------------------------------------------------- dialog turn

def _combined_confidence(nlu_conf: float, asr: dict | None) -> tuple[float, dict]:
    """ASR certainty scales the NLU confidence. Calibrate with eval/eval.py.

    Whisper gives a decoding confidence (exp of mean token log-prob); Sarvam only gives
    language-ID probability, so that is used as a weaker proxy."""
    asr = asr or {}
    lp = asr.get("asr_confidence", asr.get("language_probability"))
    asr_factor = 0.6 + 0.4 * float(lp) if lp is not None else 1.0
    return round(nlu_conf * asr_factor, 3), {"nlu": round(nlu_conf, 3), "asr_factor": round(asr_factor, 3),
                                             "asr_language_probability": lp}


def _done_reply(intent: str, r: dict) -> str:
    if intent == "BOOK_TRANSIT_TICKET":
        return f"Done! {r['mode'].title()} ticket {r['id']} booked, {r['from']} to {r['to']}, total ₹{r['total_fare']}."
    if intent == "BOOK_RIDE":
        return f"Your {r['vehicle_type']} is booked. {r['driver']} will reach in {r['eta_min']} minutes. Fare about ₹{r['fare_estimate']}."
    if intent == "ORDER_DELIVERY":
        return f"Order {r['id']} placed, total ₹{r['total']}. Arriving in about {r['eta_min']} minutes."
    if intent == "SET_REMINDER":
        return f"Reminder set: {r['text']}."
    if intent == "NAVIGATE":
        return f"Opening directions to {r['to']}."
    if intent in ("SHOP_ONLINE", "BOOK_MOVIE", "SEND_MESSAGE", "PLAY_MEDIA"):
        return "Ready. Tap the button to open it, or use the desktop app to have it done for you."
    if intent == "DEVICE_CONTROL":
        return "Controlling the computer works in the BHASHA desktop app."
    if intent == "CHECK_STATUS":
        if r["status"] == "not_found":
            return r["message"]
        b = r["booking"]
        return f"{b['id']} is {b['status'].replace('_', ' ')}."
    if intent == "CANCEL_BOOKING":
        if r["status"] == "cancelled":
            return f"{r['booking']['id']} has been cancelled."
        if r["status"] == "too_late":
            return f"Sorry, {r['booking']['id']} is already {r['booking']['status']} and can't be cancelled."
        return r.get("message", "Nothing to cancel.")
    return "Done."


def _run(sid: str, intent: str, slots: dict) -> tuple[dict, str]:
    SESSIONS.pop(sid, None)
    result = executor.execute(intent, slots)
    return result, _done_reply(intent, result)


async def handle_turn(sid: str, text: str, asr: dict | None, provider: str) -> dict:
    pending = SESSIONS.get(sid)
    lang_hint = (asr or {}).get("language_code")           # Sarvam's spoken-language guess, e.g. "te-IN"
    frame = await nlu.understand(text, pending, lang_hint)
    conf, breakdown = _combined_confidence(frame["confidence"], asr)
    act, intent = frame["dialog_act"], frame["intent"]
    reply, result, preview = frame["reply"], None, None
    slots = frame["slots"]
    missing: list[str] = []

    if act == "confirm" and pending and pending["stage"] == "awaiting_confirmation":
        intent, slots = pending["intent"], pending["slots"]
        if SESSIONS.pop(sid) is None:          # already confirmed by a tap a moment ago: don't book twice
            status, reply = "nothing_pending", None
        else:
            result, reply = executor.execute(intent, slots), None
            reply = _done_reply(intent, result)
            status = "executed"
    elif act == "deny" and pending:
        SESSIONS.pop(sid, None)
        intent, slots = pending["intent"], pending["slots"]
        status = "cancelled"
        reply = None if frame.get("lang") else "Okay, I won't do that."   # local model: reply in the user's language
    elif act in ("confirm", "deny") and not pending:
        # a yes/no with nothing waiting: already done, expired (PENDING_TTL_MIN), or never asked
        status, reply = "nothing_pending", None
    elif act in ("smalltalk", "unclear") or intent == "UNKNOWN":
        status = "unclear"
    else:
        if pending and act in ("provide_info", "confirm") and intent == pending["intent"]:
            merged = dict(pending["slots"])
            merged.update({k: v for k, v in slots.items() if v not in (None, [], "")})
            slots = merged
        missing = nlu.missing_slots(intent, slots)
        if missing:
            SESSIONS[sid] = {"intent": intent, "slots": slots, "stage": "needs_info", "lang": frame.get("lang")}
            status = "needs_info"
        elif (intent in executor.NEEDS_CONFIRMATION or conf < LOW_CONFIDENCE or frame.get("guessed")
              or frame.get("places_by_sound")):
            SESSIONS[sid] = {"intent": intent, "slots": slots, "stage": "awaiting_confirmation", "lang": frame.get("lang")}
            status, preview = "awaiting_confirmation", executor.summarise(intent, slots)
        else:
            result, reply = _run(sid, intent, slots)
            status = "executed"

    if not reply:  # local model: replies come from templates in the user's language
        from app import nlu_local
        reply = nlu_local.build_reply(frame.get("lang", "en"), "smalltalk" if act == "smalltalk" else status,
                                      missing, preview, guessed=bool(frame.get("guessed")))

    if frame.get("lang"):
        SESSION_LANG[sid] = frame["lang"]
    if status == "executed" and frame.get("lang") and reply:
        from app import nlu_local
        reply = nlu_local.done_prefix(frame["lang"]) + reply      # "అయిపోయింది! Your cab is booked..."
    record_id = db.save_analysis(text, intent, conf, provider, status, frame, sid)
    return {
        "id": record_id, "session_id": sid, "transcript": text, "asr": asr, "provider": provider,
        "intent": intent, "dialog_act": act, "slots": slots, "confidence": conf,
        "confidence_breakdown": breakdown, "status": status, "missing_fields": missing,
        "action_preview": preview, "reply": reply,
        "reply_language": frame.get("reply_language", "en-IN"),
        "english_gloss": frame.get("english_gloss"), "detected_languages": frame.get("detected_languages"),
        "nlu_provider": frame.get("nlu_provider"), "nlu_error": frame.get("nlu_error"),
        "nlu_latency_ms": frame.get("nlu_latency_ms"), "result": result,
    }


async def _save_upload(file: UploadFile) -> Path:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED:
        raise HTTPException(400, f"Unsupported audio format. Use one of: {', '.join(sorted(ALLOWED))}")
    content = await file.read()
    if not content:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File too large. Maximum size is {MAX_UPLOAD_MB} MB.")
    path = UPLOAD_DIR / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(content)
    return path


@app.post("/api/voice")
async def voice(file: UploadFile = File(...), session_id: str = Form("default"), language: str = Form("auto")):
    t0 = time.perf_counter()
    path = await _save_upload(file)
    try:
        try:
            asr = await transcribe_audio(path, language=language, session_lang=SESSION_LANG.get(session_id))
        except RuntimeError as exc:
            raise HTTPException(502, str(exc))
        print(f"voice: audio {asr.get('audio_s')}s, upload {path.stat().st_size // 1024} KB, lang {language}"
              f"->{asr.get('language_code')}, speech-to-text {asr.get('latency_ms')} ms, "
              f"total so far {round((time.perf_counter() - t0) * 1000)} ms", flush=True)
        if not asr["text"]:
            return {"session_id": session_id, "status": "unclear", "transcript": "", "asr": asr,
                    "reply": "I couldn't hear anything clearly. Please try again.", "reply_language": "en-IN"}
        return await handle_turn(session_id, asr["text"], asr, asr["provider"])
    finally:
        path.unlink(missing_ok=True)


class TextIn(BaseModel):
    text: str
    session_id: str = "default"


@app.post("/api/text")
async def text_turn(payload: TextIn):
    if not payload.text.strip():
        raise HTTPException(400, "Please provide text.")
    return await handle_turn(payload.session_id, payload.text.strip(), None, "TEXT_INPUT")


class ConfirmIn(BaseModel):
    session_id: str = "default"
    accept: bool


@app.post("/api/confirm")
def confirm(payload: ConfirmIn):
    pending = SESSIONS.pop(payload.session_id)          # claim it atomically: a tap and a spoken "haan" can't both run
    if not pending or pending["stage"] != "awaiting_confirmation":
        if pending:
            SESSIONS[payload.session_id] = pending          # it was waiting for details, not a yes: put it back
        raise HTTPException(409, "Nothing is waiting for confirmation.")
    if not payload.accept:
        return {"status": "cancelled", "intent": pending["intent"], "reply": "Okay, I won't do that.",
                "reply_language": "en-IN", "result": None}
    result = executor.execute(pending["intent"], pending["slots"])
    reply = _done_reply(pending["intent"], result)
    return {"status": "executed", "intent": pending["intent"], "slots": pending["slots"], "reply": reply,
            "reply_language": "en-IN", "result": result}


class AgentStepIn(BaseModel):
    goal: str
    page: dict
    history: list[dict] = []


@app.post("/api/agent/step")
async def agent_step(payload: AgentStepIn):
    """Any-website mode: the next browser action for a page we have no script for (see app/agent.py)."""
    if not agent.available():
        raise HTTPException(503, "The any-website mode needs GEMINI_API_KEY on the server.")
    if not payload.goal.strip() or not isinstance(payload.page.get("elements"), list):
        raise HTTPException(400, "goal and page.elements are required")
    try:
        return await agent.next_step(payload.goal.strip()[:300], payload.page, payload.history[-20:])
    except RuntimeError as e:
        raise HTTPException(502, f"Gemini did not answer: {str(e)[:200]}")


class SpeakIn(BaseModel):
    text: str
    lang: str = "te"


@app.post("/api/tts")
async def speak(payload: SpeakIn):
    """A reply spoken in Telugu, Kannada or Hindi (WAV), for the desktop app and the website (see app/tts.py)."""
    if payload.lang not in tts.LANGS or not payload.text.strip():
        raise HTTPException(400, "text and lang (te, kn, hi or en) are required")
    if not tts.available():
        raise HTTPException(503, "Spoken replies need GEMINI_API_KEY on the server.")
    try:
        audio = await tts.speech(payload.text, payload.lang)
    except RuntimeError as e:
        raise HTTPException(502, f"No speech: {str(e)[:200]}")
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "public, max-age=86400"})


class SessionIn(BaseModel):
    session_id: str = "default"


@app.post("/api/session/reset")
def reset(payload: SessionIn):
    SESSIONS.pop(payload.session_id, None)
    return {"ok": True}


# ------------------------------------------------------- test-set recorder

@app.get("/api/reminder.ics", include_in_schema=False)
def reminder_ics(text: str, at: str):
    """A calendar file for a reminder, so the phone's own calendar alerts at that time (opened from the result card)."""
    from fastapi.responses import Response
    from app import handoff
    try:
        when = datetime.fromisoformat(at)
    except ValueError:
        raise HTTPException(400, "at must be an ISO date-time")
    body = handoff.ics(text[:200], when, uid=str(abs(hash((text, at)))))
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="reminder.ics"'})


@app.post("/api/dataset")
async def dataset(file: UploadFile = File(...), ref_transcript: str = Form(...), intent: str = Form(...),
                  slots_json: str = Form("{}"), noise: str = Form("noisy"), speaker: str = Form("anon"),
                  language_mix: str = Form("kn-en"), environment: str = Form("")):
    if intent not in nlu.INTENTS:
        raise HTTPException(400, f"intent must be one of {nlu.INTENTS}")
    try:
        json.loads(slots_json or "{}")
    except ValueError:
        raise HTTPException(400, "slots_json must be valid JSON")
    tmp = await _save_upload(file)
    (DATASET_DIR / "audio").mkdir(parents=True, exist_ok=True)
    dest = DATASET_DIR / "audio" / tmp.name
    shutil.move(str(tmp), dest)
    manifest = DATASET_DIR / "manifest.csv"
    new = not manifest.exists()
    with open(manifest, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["audio", "ref_transcript", "intent", "slots_json", "noise", "speaker", "language_mix", "environment"])
        w.writerow([f"audio/{dest.name}", ref_transcript, intent, slots_json or "{}", noise, speaker, language_mix, environment])
    with open(manifest, encoding="utf-8") as fh:
        count = sum(1 for _ in fh) - 1
    return {"saved": f"audio/{dest.name}", "clips_in_manifest": count}


# In production (Docker / Hugging Face Spaces) the backend also serves the built web app, so the site and the
# API share one HTTPS origin: no CORS setup, and phones allow the microphone. Mounted last so /api/* wins.
_DIST = Path(os.getenv("FRONTEND_DIST", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
if _DIST.is_dir():
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    @app.get("/collect", include_in_schema=False)
    def collect_page():                      # the phone recording page is a view of the same web app
        return FileResponse(_DIST / "index.html")

    app.mount("/", StaticFiles(directory=_DIST, html=True), name="web")
