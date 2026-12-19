import json
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv("DB_PATH") or Path(__file__).resolve().parent.parent / "bhasha_history.db")


def _con():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with _con() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transcript TEXT NOT NULL,
            intent TEXT NOT NULL,
            confidence REAL NOT NULL,
            provider TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        cols = {r["name"] for r in con.execute("PRAGMA table_info(analyses)")}
        for col, typ in [("status", "TEXT"), ("frame_json", "TEXT"), ("session_id", "TEXT")]:
            if col not in cols:
                con.execute(f"ALTER TABLE analyses ADD COLUMN {col} {typ}")
        con.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            status TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""")


def save_analysis(transcript, intent, confidence, provider, status=None, frame=None, session_id=None):
    with _con() as con:
        cur = con.execute(
            "INSERT INTO analyses (transcript, intent, confidence, provider, status, frame_json, session_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (transcript, intent, confidence, provider, status,
             json.dumps(frame, ensure_ascii=False) if frame else None, session_id))
        return cur.lastrowid


def get_history(limit=50):
    with _con() as con:
        rows = con.execute("SELECT id, transcript, intent, confidence, provider, status, created_at "
                           "FROM analyses ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def save_booking(booking: dict):
    with _con() as con:
        con.execute("INSERT OR REPLACE INTO bookings (id, kind, status, payload, created_at) VALUES (?, ?, ?, ?, ?)",
                    (booking["id"], booking["kind"], booking["status"],
                     json.dumps(booking, ensure_ascii=False), booking["created_at"]))


def _row(r):
    return json.loads(r["payload"]) if r else None


def get_booking(booking_id: str):
    with _con() as con:
        return _row(con.execute("SELECT payload FROM bookings WHERE upper(id)=upper(?)", (booking_id,)).fetchone())


def latest_booking(kind: str | None = None, active_only=False, exclude_kinds: tuple = ()):
    q = "SELECT payload FROM bookings"
    cond, args = [], []
    if kind:
        cond.append("kind=?"); args.append(kind)
    for k in exclude_kinds:
        cond.append("kind<>?"); args.append(k)
    if active_only:
        cond.append("status NOT IN ('cancelled','delivered','completed','expired')")
    if cond:
        q += " WHERE " + " AND ".join(cond)
    with _con() as con:
        return _row(con.execute(q + " ORDER BY created_at DESC LIMIT 1", args).fetchone())


def list_bookings(limit=50):
    with _con() as con:
        rows = con.execute("SELECT payload FROM bookings ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [_row(r) for r in rows]
