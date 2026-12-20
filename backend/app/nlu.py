"""Natural-language understanding with Claude (structured JSON output).

One Claude call turns a noisy, code-mixed transcript into a structured frame:
dialog act, intent, slots, self-rated confidence and a short spoken reply in
the user's own language mix. If Claude is unavailable (no credentials, network
down) we fall back to the keyword rules in nlp.py so the demo never dies.
"""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import anthropic

from app import nlp

IST = timezone(timedelta(hours=5, minutes=30))
MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")

INTENTS = ["BOOK_TRANSIT_TICKET", "BOOK_RIDE", "ORDER_DELIVERY", "SET_REMINDER",
           "NAVIGATE", "CHECK_STATUS", "CANCEL_BOOKING", "SHOP_ONLINE", "BOOK_MOVIE", "SEND_MESSAGE", "PLAY_MEDIA",
           "DEVICE_CONTROL", "UNKNOWN"]
DIALOG_ACTS = ["new_request", "provide_info", "confirm", "deny", "smalltalk", "unclear"]

# Slots each intent needs before it can run. Checked in code, not by the model.
REQUIRED_SLOTS = {
    "BOOK_TRANSIT_TICKET": ["from_location", "to_location"],
    "BOOK_RIDE": ["to_location"],      # no pickup said: the user's current location
    "ORDER_DELIVERY": ["items"],
    "SET_REMINDER": ["reminder_text", "reminder_datetime"],
    "NAVIGATE": ["to_location"],
    "CHECK_STATUS": [],
    "CANCEL_BOOKING": [],
    "SHOP_ONLINE": ["items"],
    "BOOK_MOVIE": [],                  # no film named: show what is playing
    "SEND_MESSAGE": ["contact", "message_text"],
    "PLAY_MEDIA": [],
    "DEVICE_CONTROL": [],
    "UNKNOWN": [],
}

_nullable_str = {"type": ["string", "null"]}
SCHEMA = {
    "type": "object",
    "properties": {
        "dialog_act": {"type": "string", "enum": DIALOG_ACTS},
        "intent": {"type": "string", "enum": INTENTS},
        "slots": {
            "type": "object",
            "properties": {
                "from_location": _nullable_str,
                "to_location": _nullable_str,
                "transit_mode": _nullable_str,  # bus | metro | train
                "passengers": {"type": ["integer", "null"]},
                "travel_datetime": _nullable_str,
                "vehicle_type": _nullable_str,  # auto | cab | bike
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"name": {"type": "string"}, "quantity": {"type": "integer"}},
                        "required": ["name", "quantity"],
                        "additionalProperties": False,
                    },
                },
                "delivery_address": _nullable_str,
                "reminder_text": _nullable_str,
                "reminder_datetime": _nullable_str,
                "reference_id": _nullable_str,
            },
            "required": ["from_location", "to_location", "transit_mode", "passengers",
                         "travel_datetime", "vehicle_type", "items", "delivery_address",
                         "reminder_text", "reminder_datetime", "reference_id"],
            "additionalProperties": False,
        },
        "confidence": {"type": "number"},
        "detected_languages": {"type": "array", "items": {"type": "string"}},
        "english_gloss": {"type": "string"},
        "reply": {"type": "string"},
        "reply_language": {"type": "string"},
    },
    "required": ["dialog_act", "intent", "slots", "confidence", "detected_languages",
                 "english_gloss", "reply", "reply_language"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You are the understanding module of a voice assistant for Indian city users
(local transit ticketing, autos/cabs, hyperlocal delivery). Input is an ASR transcript of
spontaneous, code-mixed speech (Kanglish = Kannada+English, Hinglish = Hindi+English,
Tenglish = Telugu+English) recorded in noisy streets. Expect ASR errors, mixed scripts,
romanised Indic words, non-standard spelling and mid-sentence language switches.

Return one JSON frame:
- dialog_act: new_request (a fresh command), provide_info (answers the assistant's last
  question), confirm (yes: "haan", "houdu", "avunu", "ok", "sari", "confirm", "book it"),
  deny (no: "beda", "nahi", "vaddu", "cancel it" said about the pending action),
  smalltalk, unclear (noise / unintelligible).
- intent: what the user wants. For confirm/deny/provide_info keep the pending intent.
  CHECK_STATUS = "where is my order/bus/ride". CANCEL_BOOKING = cancel an existing booking.
- slots: fill only what the user said or what is obvious from context; otherwise null.
  Normalise place names to their common English spelling ("majestic" -> "Majestic",
  "silk board" -> "Silk Board"). Resolve relative times ("naale belige 9 ge", "kal subah",
  "repu") to ISO 8601 local time using the current time given in the message.
  transit_mode is one of bus, metro, train; vehicle_type is one of auto, cab, bike.
  items = food/grocery items with quantities (default 1). For provide_info, return the
  slots from the pending frame merged with the new information.
- confidence: your probability (0-1) that intent AND slots are correct. Be calibrated:
  lower it for garbled transcripts, guessed places, or ambiguous intent.
- detected_languages: e.g. ["kn","en"].
- english_gloss: a short English translation of what the user said.
- reply: one short sentence to speak back, in the user's own language mix and script
  (spell English words in Latin script). If a required slot is missing, ask for it.
  If everything is present, summarise the action and ask for confirmation.
  If unclear, politely ask them to repeat.
- reply_language: BCP-47 code of the reply's main language (kn-IN, hi-IN, te-IN, en-IN).

Required slots per intent: BOOK_TRANSIT_TICKET from_location,to_location;
BOOK_RIDE from_location,to_location; ORDER_DELIVERY items; SET_REMINDER reminder_text,
reminder_datetime; NAVIGATE to_location."""

_client: anthropic.AsyncAnthropic | None = None


def _get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic(max_retries=1, timeout=30.0)
    return _client


def missing_slots(intent: str, slots: dict) -> list[str]:
    return [s for s in REQUIRED_SLOTS.get(intent, []) if not slots.get(s)]


def provider() -> str:
    """NLU_PROVIDER: local (our trained model) | claude | rules | auto (local if trained, else claude if a key
    is set, else rules)."""
    from app import nlu_local
    p = os.getenv("NLU_PROVIDER", "auto").lower()
    if p == "auto":
        return "local" if nlu_local.available() else "claude" if os.getenv("ANTHROPIC_API_KEY") else "rules"
    return p


async def understand(text: str, pending: dict | None = None, lang_hint: str | None = None,
                     now: datetime | None = None) -> dict:
    """Return a frame dict. Never raises: falls back to rules on any model/API failure.
    `now` (default: the current time) anchors "tomorrow", "9 ge" etc.; the evaluation passes the recording time."""
    now = now or datetime.now(IST)
    started = time.perf_counter()
    prov = provider()
    if prov in ("local", "rules"):
        from app import nlu_local
        if prov == "local" and nlu_local.available():
            try:
                frame = nlu_local.understand(text, pending, now, lang_hint)
            except Exception as exc:  # a broken model must never take the assistant down
                frame = rule_fallback(text, pending)
                frame["nlu_error"] = f"{type(exc).__name__}: {exc}"
        else:
            frame = rule_fallback(text, pending)
            if prov == "local":
                frame["nlu_error"] = f"local model not found at {nlu_local.model_dir()}"
        frame["nlu_latency_ms"] = round((time.perf_counter() - started) * 1000)
        return frame
    user_msg = (
        f"Current time (IST): {now.strftime('%Y-%m-%dT%H:%M %A')}\n"
        f"Pending frame waiting on the user: {json.dumps(pending, ensure_ascii=False) if pending else 'none'}\n"
        f"Transcript: {text}"
    )
    try:
        resp = await _get_client().beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
            output_config={"effort": os.getenv("CLAUDE_EFFORT", "low"),
                           "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError("Claude declined the request")
        if resp.stop_reason == "max_tokens":
            raise RuntimeError("Claude output was cut off")
        raw = next(b.text for b in resp.content if b.type == "text")
        frame = json.loads(raw)
        frame["confidence"] = max(0.0, min(1.0, float(frame["confidence"])))
        frame["nlu_provider"] = f"CLAUDE {resp.model}"
    except (anthropic.AnthropicError, RuntimeError, StopIteration, json.JSONDecodeError, KeyError, TypeError) as exc:
        frame = rule_fallback(text, pending)
        frame["nlu_error"] = f"{type(exc).__name__}: {exc}"
    frame["nlu_latency_ms"] = round((time.perf_counter() - started) * 1000)
    return frame


# ---------------------------------------------------------------- fallback

_RULE_TO_INTENT = {
    "BOOK_RIDE": "BOOK_RIDE", "BOOK_TICKET": "BOOK_TRANSIT_TICKET", "ORDER_FOOD": "ORDER_DELIVERY",
    "FIND_LOCATION": "NAVIGATE", "SET_REMINDER": "SET_REMINDER", "CHECK_STATUS": "CHECK_STATUS",
    "UNKNOWN": "UNKNOWN",
}
_YES = {"yes", "haan", "ha", "houdu", "hoon", "avunu", "ok", "okay", "sari", "confirm", "done", "theek"}
_NO = {"no", "nahi", "beda", "vaddu", "illa", "cancel", "venda"}


def rule_fallback(text: str, pending: dict | None) -> dict:
    words = set(text.lower().replace(",", " ").split())
    empty_slots = {k: None for k in SCHEMA["properties"]["slots"]["required"]}
    empty_slots["items"] = []
    base = {"detected_languages": [], "english_gloss": text, "reply_language": "en-IN",
            "nlu_provider": "RULES_FALLBACK"}
    if pending and words & _YES:
        return {**base, "dialog_act": "confirm", "intent": pending["intent"], "slots": pending["slots"],
                "confidence": 0.6, "reply": "Okay, doing it now."}
    if pending and words & _NO:
        return {**base, "dialog_act": "deny", "intent": pending["intent"], "slots": pending["slots"],
                "confidence": 0.6, "reply": "Okay, cancelled."}
    if not pending and len(words) <= 3 and words & (_YES | _NO):
        # a bare "haan"/"no" with nothing waiting: say so instead of "didn't catch that" (same as the local model)
        return {**base, "dialog_act": "confirm" if words & _YES else "deny", "intent": "UNKNOWN",
                "slots": dict(empty_slots), "confidence": 0.6, "reply": None}
    r = nlp.analyse_text(text)
    slots = dict(empty_slots)
    locs = [e["value"] for e in r["entities"] if e["type"] == "LOCATION"]
    if locs:
        slots["from_location"] = locs[0] if len(locs) > 1 else None
        slots["to_location"] = locs[-1]
    intent = _RULE_TO_INTENT.get(r["intent"], "UNKNOWN")
    low = text.lower()
    if any(k in low for k in ("status", "where is", "ellide", "kahan hai", "ekkada")):
        intent = "CHECK_STATUS"
    if intent == "ORDER_DELIVERY":
        for w in ("biryani", "pizza", "dosa", "idli", "milk", "coffee", "tea"):
            if w in low:
                m = re.search(r"(\d+)\s*(?:x\s*)?" + w, low)
                slots["items"].append({"name": w, "quantity": int(m.group(1)) if m else 1})
    miss = missing_slots(intent, slots)
    reply = (f"Please tell me the {miss[0].replace('_', ' ')}." if miss
             else "Sorry, I did not get that. Please say it again." if intent == "UNKNOWN"
             else "Shall I go ahead?")
    return {**base, "dialog_act": "new_request" if intent != "UNKNOWN" else "unclear", "intent": intent,
            "slots": slots, "confidence": min(r["confidence"], 0.6), "reply": reply}
