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


# ------------------------------------------------------------------ conversation state
# Pending turns ("awaiting confirmation", "needs info") and each conversation's language are kept in SQLite, not in
# memory, so a server restart (a redeploy, a sleeping free host waking up) doesn't lose a booking that is waiting for
# "haan". Pending turns expire, so a "yes" said much later can't execute an old order.

class SessionStore:
    """A small dict-like view of one column of the `sessions` table: get / [key] = value / pop / clear."""

    def __init__(self, column: str, ttl_seconds: float):
        assert column in ("pending", "lang")
        self.column, self.ttl = column, ttl_seconds

    @staticmethod
    def _ensure(con):
        con.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, pending TEXT, pending_at REAL, "
                    "lang TEXT, lang_at REAL)")

    def get(self, sid, default=None):
        import time
        with _con() as con:
            self._ensure(con)
            row = con.execute(f"SELECT {self.column} AS v, {self.column}_at AS t FROM sessions WHERE id = ?",
                              (sid,)).fetchone()
        if not row or row["v"] is None or time.time() - (row["t"] or 0) > self.ttl:
            return default
        return json.loads(row["v"])

    def __setitem__(self, sid, value):
        import time
        with _con() as con:
            self._ensure(con)
            con.execute(f"INSERT INTO sessions (id, {self.column}, {self.column}_at) VALUES (?, ?, ?) "
                        f"ON CONFLICT(id) DO UPDATE SET {self.column} = excluded.{self.column}, "
                        f"{self.column}_at = excluded.{self.column}_at",
                        (sid, json.dumps(value, ensure_ascii=False), time.time()))

    def pop(self, sid, default=None):
        """Remove and return the value, atomically: of two requests popping at once (a tap on Confirm and a spoken
        "haan"), only one gets the pending booking, so it can't run twice."""
        import time
        con = sqlite3.connect(DB_PATH, isolation_level=None, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            self._ensure(con)
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(f"SELECT {self.column} AS v, {self.column}_at AS t FROM sessions WHERE id = ?",
                              (sid,)).fetchone()
            con.execute(f"UPDATE sessions SET {self.column} = NULL, {self.column}_at = NULL WHERE id = ?", (sid,))
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()
        if not row or row["v"] is None or time.time() - (row["t"] or 0) > self.ttl:
            return default
        return json.loads(row["v"])

    def clear(self):
        with _con() as con:
            self._ensure(con)
            con.execute(f"UPDATE sessions SET {self.column} = NULL, {self.column}_at = NULL")
