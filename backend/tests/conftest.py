"""Test fixtures. Tests never call Claude, Sarvam or download Whisper: those are faked."""
import os
os.environ["WARMUP"] = "0"   # tests do not need the models preloaded
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    from app import db
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    return db


@pytest.fixture()
def rules_only(monkeypatch):
    """Make NLU deterministic: skip Claude and use the keyword fallback."""
    from app import nlu

    async def fake_understand(text, pending=None, lang_hint=None):
        frame = nlu.rule_fallback(text, pending)
        frame["nlu_latency_ms"] = 0
        return frame

    monkeypatch.setattr(nlu, "understand", fake_understand)


@pytest.fixture()
def client(tmp_db, rules_only):
    from fastapi.testclient import TestClient
    from app import main
    main.SESSIONS.clear()
    with TestClient(main.app) as c:
        yield c
