"""End-to-end test of the live server: send the recorded test clips to /api/voice exactly as the web app does,
clean and with real DEMAND noise mixed in, and score the returned action.

    backend\\venv\\Scripts\\python eval\\live_voice_test.py --server https://150-230-136-206.sslip.io

Yes / no / answer clips are sent after a setup turn in the same session (as in real use). The setup for "yes" is a
directions request whose place was matched by sound, so confirming it books nothing in the demo history.
"""
from __future__ import annotations

import argparse
import io
import json
import random
import sys
import time
import uuid
import wave
from collections import defaultdict
from pathlib import Path

import numpy as np
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tune_asr as T  # noqa: E402  (clip loading, noise mixing, slot scoring)

SETUP = {"AFFIRM": "Erbal ge hogakke route heli", "DENY": "charminar se kukatpally cab book karo",
         "INFORM": "bus ticket beku"}
ACT = {"AFFIRM": "confirm", "DENY": "deny", "INFORM": "provide_info"}


def wav_bytes(x: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="https://150-230-136-206.sslip.io")
    ap.add_argument("--clips", default=str(Path(__file__).parent / "data" / "collected"))
    ap.add_argument("--conditions", default="clean auto,clean lang,TBUS 5dB,STRAFFIC 5dB,PSTATION 5dB")
    ap.add_argument("--out", default="live_voice_results.json")
    a = ap.parse_args()
    clips = T.load_clips(Path(a.clips))
    rng = random.Random(11)
    rows, agg = [], defaultdict(lambda: defaultdict(float))
    for cond in a.conditions.split(","):
        for c in clips:
            lang = T.LANG.get(c["language_mix"], "en")
            audio = c["wav"]
            if not cond.startswith("clean"):
                env, _, db = cond.partition(" ")
                audio = T.mix(audio, T.demand(env, len(audio), rng), float(db.replace("dB", "")))
            sid = f"evaltest-{uuid.uuid4().hex[:8]}"
            want = c["intent"]
            if want in SETUP:
                requests.post(f"{a.server}/api/text", json={"text": SETUP[want], "session_id": sid}, timeout=60)
            t0 = time.time()
            r = requests.post(f"{a.server}/api/voice", timeout=120,
                              files={"file": ("clip.wav", wav_bytes(audio), "audio/wav")},
                              data={"session_id": sid, "language": "auto" if cond == "clean auto" else lang}).json()
            secs = time.time() - t0
            got_lang = ((r.get("asr") or {}).get("language_code") or "")[:2]
            good = r.get("intent") == want or (want in ACT and r.get("dialog_act") == ACT[want])
            h, t = T.slots_ok(json.loads(c.get("slots_json") or "{}"), r.get("slots") or {})
            s = agg[cond]
            s["n"] += 1; s["ok"] += good; s["sh"] += h; s["st"] += t; s["secs"] += secs
            s["lang_ok"] += got_lang == lang
            s["asked"] += r.get("status") in ("awaiting_confirmation", "needs_info") and not good
            rows.append({"cond": cond, "card": c["card_id"], "want": want, "intent": r.get("intent"),
                         "act": r.get("dialog_act"), "status": r.get("status"), "transcript": r.get("transcript"),
                         "lang": got_lang, "slots": r.get("slots"), "secs": round(secs, 2), "reply": r.get("reply")})
            requests.post(f"{a.server}/api/session/reset", json={"session_id": sid}, timeout=30)
        s = agg[cond]
        print(f"{cond:14} right request {s['ok'] / s['n']:4.0%}  details {s['sh'] / max(s['st'], 1):4.0%}  "
              f"language {s['lang_ok'] / s['n']:4.0%}  wrong-but-asked-first {int(s['asked'])}  "
              f"{s['secs'] / s['n']:.1f} s/request", flush=True)
    Path(a.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
