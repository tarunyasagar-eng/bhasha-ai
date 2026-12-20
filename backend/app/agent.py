"""Any-website mode: one step of a browser task on a page we have no script for, decided by Google Gemini.

The extension sends what is clickable on the page (labels only: never what is typed in boxes) and the user's goal;
Gemini picks the next action. Our own code, not the model, keeps the safety rules: a final pay / book / send button
is never clicked (it is handed to the user), passwords and payment fields are never typed into, and a task stops
after a fixed number of steps.

Free tier note: Google may use what is sent to its unpaid Gemini API to improve its products, so labels are trimmed
and anything that looks like a phone number, email or card number is blanked before it leaves the server.
"""
from __future__ import annotations

import json
import os
import re

import httpx

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
# Measured from our server (20 Dec): 3.5-flash-lite with minimal thinking answers in ~0.7 s; 3.8-flash took 17-22 s,
# too slow for one click at a time. The others are fallbacks when a model is busy or over its free-tier limit.
MODELS = [m.strip() for m in os.getenv("GEMINI_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-helium").split(",")
          if m.strip()]
TIMEOUT = float(os.getenv("GEMINI_TIMEOUT", "12"))
MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", "15"))
MAX_ELEMENTS = 120

# Buttons that commit money or send something: never clicked by the agent, whatever the model says.
FINAL = re.compile(r"\b(pay|payment|place (your )?order|buy now|book( now| tickets?| ride)?|confirm( (order|booking|payment))?|"
                   r"request( (ride|uber|auto|cab))?|send|submit|subscribe|purchase|checkout|proceed to (pay|checkout)|"
                   r"transfer|donate)\b", re.I)
SENSITIVE_FIELD = re.compile(r"pass(word|code)?|otp|cvv|cvc|card|upi|pin\b|account number|ifsc", re.I)

SYSTEM = """You operate a web browser for a person in India who spoke a request, often in a mix of Telugu, Kannada,
Hindi and English. Each turn you get their goal, the current page (URL, title) and a numbered list of the
clickable elements and input boxes on screen, plus what you already did. Choose ONE next action.

Actions:
- "click": click element `id`.
- "type": type `text` into input element `id` (set "submit": true to press Enter after it, e.g. a search box).
- "scroll": scroll down to see more of the page.
- "wait": the page is still loading.
- "final": the task is ready except for the last commit step (pay, place order, book, send, request a ride,
  confirm, submit). Give that button's `id`. The person presses it themselves. Never click such a button.
- "done": the goal is fully reached without any commit step (e.g. a video is playing, a page or list is shown).
- "ask_user": you are stuck, or the person must do something themselves (sign in, enter an OTP, choose an
  address, solve a captcha). Put a short instruction in `say`.

Rules: a button labelled "Play" (not "Pause") means the video or song is paused: click it before saying done.
Never type passwords, OTPs, card or UPI details; ask_user instead. Prefer the site's own search box.
Do not repeat an action that did not change the page; try something else or ask_user. Keep `say` under 15 words,
in plain English. `reason` is a few words for the log."""

SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["click", "type", "scroll", "wait", "final", "done", "ask_user"]},
        "id": {"type": "integer"},
        "text": {"type": "string"},
        "submit": {"type": "boolean"},
        "say": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["action", "reason"],
}


def available() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))


def _redact(text: str) -> str:
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", text or "")
    return re.sub(r"(?<!\w)(\+?\d[\d \-]{7,}\d)(?!\w)", "[number]", text)[:80]


def describe(page: dict) -> str:
    """The page as the model sees it: URL, title, numbered elements (labels only, redacted)."""
    lines = [f"URL: {page.get('url', '')[:200]}", f"Title: {_redact(page.get('title', ''))}", "Elements:"]
    for el in (page.get("elements") or [])[:MAX_ELEMENTS]:
        kind = el.get("kind", "button")
        label = _redact(" ".join(str(el.get(k) or "") for k in ("text", "label", "placeholder")).strip()) or "(no label)"
        lines.append(f"[{el.get('id')}] {kind}: {label}")
    return "\n".join(lines)


def _prompt(goal: str, page: dict, history: list[dict]) -> str:
    done = "\n".join(f"- step {i + 1}: {h.get('action')} {h.get('id', '')} {h.get('text', '')[:40]} ({h.get('reason', '')})"
                     for i, h in enumerate(history[-10:])) or "- nothing yet"
    return f"Goal (the person's words): {goal}\n\nAlready done:\n{done}\n\n{describe(page)}"


def _check(action: dict, page: dict) -> dict:
    """Our rules over the model's choice."""
    by_id = {el.get("id"): el for el in page.get("elements") or []}
    a = action.get("action")
    el = by_id.get(action.get("id"))
    if a in ("click", "type", "final") and el is None:
        return {"action": "ask_user", "say": "I couldn't find that on the page.", "reason": "unknown element"}
    label = " ".join(str(el.get(k) or "") for k in ("text", "label", "placeholder")) if el else ""
    if a == "click" and FINAL.search(label):
        return {**action, "action": "final", "reason": (action.get("reason") or "") + " [final button: handed over]"}
    if a == "type" and (SENSITIVE_FIELD.search(label) or el.get("sensitive")):
        return {"action": "ask_user", "say": "Please fill this in yourself.", "reason": "sensitive field"}
    return action


async def next_step(goal: str, page: dict, history: list[dict]) -> dict:
    """The next action for the page, checked against our rules. Raises RuntimeError when Gemini can't be used."""
    if len(history) >= MAX_STEPS:
        return {"action": "ask_user", "say": "This is taking too many steps. Please finish it here.", "reason": "step limit"}
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set on the server")
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": _prompt(goal, page, history)}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": SCHEMA,
                             "thinkingConfig": {"thinkingLevel": os.getenv("GEMINI_THINKING", "MINIMAL")}},
    }
    last = ""
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        for model in MODELS:
            for b in (body, {**body, "generationConfig": {k: v for k, v in body["generationConfig"].items()
                                                         if k != "thinkingConfig"}}):
                try:
                    r = await client.post(API.format(model=model), headers={"x-goog-api-key": key}, json=b)
                except httpx.HTTPError as e:            # too slow or unreachable: try the next model
                    last = f"{model}: {type(e).__name__}"
                    break
                if r.status_code == 200:
                    return {**_check(_parse(r.json()), page), "model": model}
                last = f"{model}: HTTP {r.status_code} {r.text[:200]}"
                if r.status_code == 400 and "thinking" in r.text.lower():
                    continue                    # this model takes no thinking setting: retry without it
                break                           # 404 (model gone), 429 (free-tier limit) ...: try the next model
    raise RuntimeError(last)


def _parse(resp: dict) -> dict:
    parts = (((resp.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    text = re.sub(r"^```(json)?|```$", "", text.strip()).strip()
    try:
        out = json.loads(text)
    except ValueError:
        return {"action": "ask_user", "say": "I couldn't work out the next step.", "reason": "unreadable answer"}
    return out if isinstance(out, dict) and out.get("action") else {"action": "ask_user", "reason": "empty answer"}
