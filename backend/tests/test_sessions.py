"""Pending turns live in SQLite: they survive restarts, expire, and can only be confirmed once."""
import threading
import time

from app import db, main


def turn(client, text, sid="p"):
    r = client.post("/api/text", json={"text": text, "session_id": sid})
    assert r.status_code == 200, r.text
    return r.json()


def test_store_behaves_like_a_dict(tmp_db):
    s = db.SessionStore("pending", ttl_seconds=60)
    assert s.get("a") is None and s.pop("a") is None
    s["a"] = {"intent": "BOOK_RIDE", "slots": {"to_location": "Koti"}, "stage": "needs_info"}
    assert s.get("a")["slots"]["to_location"] == "Koti"
    assert s.pop("a")["intent"] == "BOOK_RIDE" and s.get("a") is None


def test_pending_and_language_are_separate(tmp_db):
    pending, lang = db.SessionStore("pending", 60), db.SessionStore("lang", 60)
    pending["a"], lang["a"] = {"stage": "needs_info"}, "te"
    pending.pop("a")
    assert lang.get("a") == "te"              # finishing a booking keeps the conversation's language


def test_pending_survives_a_restart(tmp_db):
    db.SessionStore("pending", 60)["a"] = {"intent": "ORDER_DELIVERY", "stage": "awaiting_confirmation"}
    fresh = db.SessionStore("pending", 60)    # a new process: nothing in memory, same database
    assert fresh.get("a")["intent"] == "ORDER_DELIVERY"


def test_pending_expires(tmp_db):
    s = db.SessionStore("pending", ttl_seconds=0.2)
    s["a"] = {"stage": "awaiting_confirmation"}
    time.sleep(0.3)
    assert s.get("a") is None and s.pop("a") is None


def test_only_one_of_two_simultaneous_claims_wins(tmp_db):
    s = db.SessionStore("pending", 60)
    s["a"] = {"stage": "awaiting_confirmation"}
    got, start = [], threading.Barrier(8)

    def claim():
        start.wait()
        got.append(s.pop("a"))

    threads = [threading.Thread(target=claim) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(1 for g in got if g) == 1


def test_confirmation_after_restart_executes_once(client):
    assert turn(client, "Majestic to Whitefield metro ticket")["status"] == "awaiting_confirmation"
    main.SESSIONS = db.SessionStore("pending", ttl_seconds=900)   # what a restarted server starts with
    r = turn(client, "haan")
    assert r["status"] == "executed" and r["result"]["kind"] == "transit_ticket"
    again = turn(client, "haan")                                  # a second yes must not book again
    assert again["status"] == "nothing_pending" and again["result"] is None
    assert len(client.get("/api/bookings").json()) == 1


def test_tap_then_voice_books_once(client):
    turn(client, "Majestic to Whitefield metro ticket", sid="q")
    assert client.post("/api/confirm", json={"session_id": "q", "accept": True}).json()["status"] == "executed"
    assert turn(client, "haan", sid="q")["status"] == "nothing_pending"
    assert len(client.get("/api/bookings").json()) == 1


def test_confirm_endpoint_keeps_a_turn_that_still_needs_details(client):
    assert turn(client, "metro ticket book maadi", sid="r")["status"] == "needs_info"
    assert client.post("/api/confirm", json={"session_id": "r", "accept": True}).status_code == 409
    assert main.SESSIONS.get("r")["stage"] == "needs_info"       # not lost by the failed confirm


def test_expired_booking_is_not_executed(client, monkeypatch):
    monkeypatch.setattr(main, "SESSIONS", db.SessionStore("pending", ttl_seconds=0.2))
    turn(client, "Majestic to Whitefield metro ticket", sid="e")
    time.sleep(0.3)
    assert turn(client, "haan", sid="e")["status"] == "nothing_pending"
    assert client.get("/api/bookings").json() == []
