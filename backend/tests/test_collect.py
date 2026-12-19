"""Scenario cards and the phone test-set recorder (/api/collect)."""
import io
import json
import math
import shutil
import struct
import wave
from collections import Counter
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import collect, scenarios
from app.main import app

NOW = datetime(2026, 12, 19, 22, 15, tzinfo=scenarios.IST)


def tone(seconds=1.5) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 8))) for i in range(int(16000 * seconds))))
    return buf.getvalue()


def test_cards_cover_every_language_and_action():
    assert len(scenarios.CARDS) == len(scenarios.BY_ID)          # ids are unique
    by_lang = Counter(c["lang"] for c in scenarios.CARDS)
    assert set(by_lang) == {"kn", "te", "hi"} and len(set(by_lang.values())) == 1
    intents = {c["intent"] for c in scenarios.CARDS}
    assert {"BOOK_TRANSIT_TICKET", "BOOK_RIDE", "ORDER_DELIVERY", "SET_REMINDER", "NAVIGATE", "CHECK_STATUS",
            "CANCEL_BOOKING", "AFFIRM", "DENY", "INFORM", "SMALLTALK", "UNKNOWN"} <= intents


def test_cards_are_stable():
    # the same id must always mean the same scenario, or old recordings would get wrong labels
    assert scenarios._cards_for("kn") == scenarios._cards_for("kn")


def test_resolve_dates_from_recording_time():
    gold = scenarios.resolve({"travel_datetime": {"day": "tomorrow", "time": "09:00"}, "passengers": "2",
                              "items": "2 masala dosa, 1 filter coffee", "to_location": " Whitefield "}, NOW)
    assert gold == {"travel_datetime": "2026-12-20T09:00+05:30", "passengers": 2, "to_location": "Whitefield",
                    "items": [{"name": "masala dosa", "quantity": 2}, {"name": "filter coffee", "quantity": 1}]}
    assert scenarios.resolve({"travel_datetime": {"day": "now"}}, NOW) == {"travel_datetime": "2026-12-19T22:15+05:30"}
    assert scenarios.resolve({"to_location": "", "items": []}, NOW) == {}      # cleared boxes = not said


def test_public_card_has_editable_items_text():
    card = next(c for c in scenarios.CARDS if "items" in c["spec"])
    assert isinstance(scenarios.public(card)["spec"]["items"], str)
    assert scenarios.resolve(scenarios.public(card)["spec"], NOW)["items"] == card["spec"]["items"]


@pytest.fixture
def rec(tmp_path, monkeypatch):
    monkeypatch.setenv("COLLECT_CODE", "Team-Code")
    monkeypatch.delenv("TESTSET_REPO", raising=False)
    monkeypatch.setattr(collect, "DIR", tmp_path)
    for c in (collect._counts, collect._by_speaker, collect._speakers):
        c.clear()
    monkeypatch.setattr(collect, "_seconds", [0.0])
    monkeypatch.setattr(collect, "_seeded", False)
    with TestClient(app) as c:
        yield c, tmp_path


H = {"X-Collect-Code": "team-code"}   # codes are not case sensitive


def form(**kw):
    base = {"card_id": "te-01", "speaker": "Ravi K", "transcript": "Begumpet nunchi metro ticket", "noise": "noisy",
            "place": "Bus stop / metro", "consent": "true"}
    return {**base, **kw}


def test_recording_is_off_without_a_code(monkeypatch):
    monkeypatch.delenv("COLLECT_CODE", raising=False)
    with TestClient(app) as c:
        assert c.get("/api/collect/status", headers=H).status_code == 403


def test_wrong_code_is_refused(rec):
    c, _ = rec
    assert c.get("/api/collect/status", headers={"X-Collect-Code": "nope"}).status_code == 401
    assert c.get("/api/collect/status").status_code == 401


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_clip_is_saved_with_labels(rec):
    c, d = rec
    r = c.post("/api/collect/clip", headers=H, data=form(), files={"file": ("clip.wav", tone(), "audio/wav")})
    assert r.status_code == 200, r.text
    label = json.loads(next((d / "labels").glob("*.json")).read_text(encoding="utf-8"))
    assert label["intent"] == scenarios.BY_ID["te-01"]["intent"] and label["speaker"] == "ravi_k"
    assert label["language_mix"] == "te-en" and label["labels_edited"] is False
    assert (d / label["audio"]).exists() and 1.4 < label["duration_s"] < 1.6
    assert c.get("/api/collect/status", headers=H).json()["clips"] == 1
    # the same speaker gets a different card next
    assert c.get("/api/collect/next", headers=H, params={"langs": "te", "speaker": "Ravi K"}).json()["id"] != "te-01"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_edited_labels_are_used(rec):
    c, d = rec
    spec = {"from_location": "Begumpet", "to_location": "Koti", "transit_mode": "bus"}
    r = c.post("/api/collect/clip", headers=H, data=form(spec_json=json.dumps(spec)),
               files={"file": ("clip.wav", tone(), "audio/wav")})
    assert r.status_code == 200, r.text
    label = json.loads(next((d / "labels").glob("*.json")).read_text(encoding="utf-8"))
    assert json.loads(label["slots_json"]) == spec and label["labels_edited"] is True


@pytest.mark.parametrize("override,status", [({"consent": "false"}, 400), ({"card_id": "xx-99"}, 400),
                                             ({"transcript": "  "}, 400), ({"noise": "loud"}, 400)])
def test_bad_clips_are_refused(rec, override, status):
    c, _ = rec
    r = c.post("/api/collect/clip", headers=H, data=form(**override), files={"file": ("clip.wav", tone(), "audio/wav")})
    assert r.status_code == status


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_too_short_or_garbage_audio_is_refused(rec):
    c, _ = rec
    assert c.post("/api/collect/clip", headers=H, data=form(), files={"file": ("a.wav", tone(0.3), "audio/wav")}).status_code == 400
    assert c.post("/api/collect/clip", headers=H, data=form(), files={"file": ("a.webm", b"not audio", "audio/webm")}).status_code == 400
