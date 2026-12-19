"""Phone recording of the evaluation test set (the page at /collect).

Team members open /collect on their phones, enter the team code, and record scenario cards. Each clip is saved
as 16 kHz mono WAV plus a JSON label file; one file per clip, so nothing is ever overwritten.

Storage: COLLECT_DIR (default eval/data/collected). If TESTSET_REPO and HF_TOKEN are set (on the hosted Space),
the folder is also pushed to that private Hugging Face dataset every few minutes, so clips survive restarts.
Download it on the laptop with `python eval/fetch_testset.py`.

Collection is off unless COLLECT_CODE is set: a code the team shares, so strangers can't add clips.
"""
from __future__ import annotations

import hmac
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile

from app import scenarios

router = APIRouter(prefix="/api/collect", tags=["test-set collection"])

BASE = Path(__file__).resolve().parents[1]
DIR = Path(os.getenv("COLLECT_DIR") or BASE.parent / "eval" / "data" / "collected")
NOISE = ("clean", "noisy", "very_noisy")
CONSENT_VERSION = "2026-12-19"
_lock = threading.Lock()
_counts: Counter = Counter()          # (card_id) -> clips
_by_speaker: Counter = Counter()      # (card_id, speaker) -> clips
_speakers: Counter = Counter()        # speaker -> clips
_seconds = [0.0]
_scheduler = None
_seeded = False
NAME = re.compile(r"^(?P<card>[a-z]{2}-\d{2})__(?P<spk>[a-z0-9_]+)__(?P<ts>\d+)__(?P<ms>\d+)ms\.json$")


def _code() -> str:
    return os.getenv("COLLECT_CODE", "")


def _check(code: str | None):
    want = _code()
    if not want:
        raise HTTPException(403, "Recording is switched off on this server (no COLLECT_CODE set).")
    if not code or not hmac.compare_digest(code.strip().lower(), want.strip().lower()):
        raise HTTPException(401, "Wrong team code.")


def _remote() -> tuple[str, str] | None:
    repo, token = os.getenv("TESTSET_REPO", ""), os.getenv("HF_TOKEN", "")
    return (repo, token) if repo and token else None


def _count(name: str):
    m = NAME.match(name)
    if not m:
        return
    _counts[m["card"]] += 1
    _by_speaker[(m["card"], m["spk"])] += 1
    _speakers[m["spk"]] += 1
    _seconds[0] += int(m["ms"]) / 1000


def _seed():
    """Count clips already stored (locally, and in the private dataset after a restart) once."""
    global _seeded, _scheduler
    with _lock:
        if _seeded:
            return
        _seeded = True
        names = {p.name for p in (DIR / "labels").glob("*.json")} if (DIR / "labels").is_dir() else set()
        remote = _remote()
        if remote:
            try:
                from huggingface_hub import CommitScheduler, HfApi
                api = HfApi(token=remote[1])
                api.create_repo(remote[0], repo_type="dataset", private=True, exist_ok=True)
                names |= {f.split("/")[-1] for f in api.list_repo_files(remote[0], repo_type="dataset")
                          if f.startswith("labels/")}
                DIR.mkdir(parents=True, exist_ok=True)
                _scheduler = CommitScheduler(repo_id=remote[0], repo_type="dataset", folder_path=DIR, every=3,
                                             private=True, token=remote[1], squash_history=False)
            except Exception as exc:  # recording still works locally; the status shows it is not persistent
                print("test-set sync disabled:", type(exc).__name__, exc)
        for n in names:
            _count(n)


def _speaker_id(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (name or "").strip().lower()).strip("_")[:24]
    if not s:
        raise HTTPException(400, "Enter a speaker nickname.")
    return s


def _ffmpeg() -> str:
    exe = os.getenv("FFMPEG_PATH") or shutil.which("ffmpeg")
    if not exe:
        raise HTTPException(500, "ffmpeg is not installed on the server.")
    return exe


@router.get("/status")
def status(x_collect_code: str | None = Header(None)):
    _check(x_collect_code)
    _seed()
    return {"clips": sum(_counts.values()), "minutes": round(_seconds[0] / 60, 1), "speakers": len(_speakers),
            "persistent": _scheduler is not None or not os.getenv("SPACE_ID"),
            "by_language": {l: sum(v for k, v in _counts.items() if k.startswith(l)) for l in scenarios.LANG_LABEL},
            "cards": len(scenarios.CARDS)}


@router.get("/next")
def next_card(langs: str = "kn,te,hi", speaker: str = "", skip: str = "", x_collect_code: str | None = Header(None)):
    """The least-recorded card in the speaker's languages that this speaker hasn't recorded yet."""
    _check(x_collect_code)
    _seed()
    spk = _speaker_id(speaker)
    wanted = [l for l in langs.split(",") if l in scenarios.LANG_LABEL] or list(scenarios.LANG_LABEL)
    skipped = set(skip.split(","))
    pool = [c for c in scenarios.CARDS if c["lang"] in wanted and c["id"] not in skipped]
    fresh = [c for c in pool if not _by_speaker[(c["id"], spk)]] or pool
    if not fresh:
        raise HTTPException(404, "No cards left.")
    low = min(_counts[c["id"]] for c in fresh)
    card = random.choice([c for c in fresh if _counts[c["id"]] == low])
    return {**scenarios.public(card), "your_clips": _speakers[spk], "times_recorded": low}


@router.post("/clip")
async def save_clip(file: UploadFile = File(...), card_id: str = Form(...), speaker: str = Form(...),
                    transcript: str = Form(...), noise: str = Form("noisy"), place: str = Form(""),
                    spec_json: str = Form(""), gender: str = Form(""), age: str = Form(""), home_lang: str = Form(""),
                    consent: bool = Form(False), x_collect_code: str | None = Header(None)):
    _check(x_collect_code)
    _seed()
    if not consent:
        raise HTTPException(400, "The speaker has to agree to the recording first.")
    card = scenarios.BY_ID.get(card_id)
    if not card:
        raise HTTPException(400, "Unknown card.")
    if not transcript.strip():
        raise HTTPException(400, "Type what you said.")
    if noise not in NOISE:
        raise HTTPException(400, f"noise must be one of {NOISE}")
    spk = _speaker_id(speaker)
    try:
        spec = json.loads(spec_json) if spec_json.strip() else card["spec"]
    except ValueError:
        raise HTTPException(400, "Labels are not valid.")
    edited = bool(spec_json.strip()) and spec != scenarios.public(card)["spec"]

    raw = await file.read()
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(413, "Recording too large (keep it under 20 seconds).")
    with tempfile.TemporaryDirectory() as tmp:
        src, wav = Path(tmp) / "in", Path(tmp) / "out.wav"
        src.write_bytes(raw)
        r = subprocess.run([_ffmpeg(), "-v", "error", "-y", "-i", str(src), "-ac", "1", "-ar", "16000",
                            "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or not wav.exists():
            raise HTTPException(400, "Couldn't read that recording. Try again.")
        seconds = (wav.stat().st_size - 44) / 32000
        if seconds < 0.8:
            raise HTTPException(400, "That recording is too short.")
        if seconds > 25:
            raise HTTPException(400, "Keep each request under 20 seconds.")
        now = datetime.now(scenarios.IST)
        stem = f"{card_id}__{spk}__{int(time.time() * 1000)}__{round(seconds * 1000)}ms"
        label = {
            "audio": f"audio/{stem}.wav", "ref_transcript": transcript.strip(), "intent": card["intent"],
            "slots_json": json.dumps(scenarios.resolve(spec, now), ensure_ascii=False),
            "noise": noise, "speaker": spk, "language_mix": f"{card['lang']}-en", "environment": place.strip()[:40],
            "card_id": card_id, "labels_edited": edited, "recorded_at": now.isoformat(timespec="seconds"),
            "duration_s": round(seconds, 2), "gender": gender[:12], "age": age[:12], "home_language": home_lang[:20],
            "consent": CONSENT_VERSION,
        }
        lock = _scheduler.lock if _scheduler else _lock
        with lock:
            (DIR / "audio").mkdir(parents=True, exist_ok=True)
            (DIR / "labels").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(wav, DIR / "audio" / f"{stem}.wav")
            (DIR / "labels" / f"{stem}.json").write_text(json.dumps(label, ensure_ascii=False, indent=1), encoding="utf-8")
    with _lock:
        _count(f"{stem}.json")
    return {"saved": stem, "seconds": round(seconds, 1), "your_clips": _speakers[spk],
            "total_clips": sum(_counts.values()), "total_minutes": round(_seconds[0] / 60, 1)}
