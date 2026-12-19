"""End-to-end dialog tests through the HTTP API (keyword NLU, temp database)."""


def turn(client, text, sid="t"):
    r = client.post("/api/text", json={"text": text, "session_id": sid})
    assert r.status_code == 200, r.text
    return r.json()


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "healthy"
    assert "asr" in body and "nlu_model" in body


def test_missing_slot_then_ask(client):
    r = turn(client, "metro ticket book maadi")
    assert r["intent"] == "BOOK_TRANSIT_TICKET"
    assert r["status"] == "needs_info"
    assert set(r["missing_fields"]) == {"from_location", "to_location"}


def test_money_action_needs_confirmation_then_executes(client):
    r = turn(client, "Majestic to Whitefield metro ticket")
    assert r["status"] == "awaiting_confirmation"
    assert "Majestic" in r["action_preview"] and "Whitefield" in r["action_preview"]
    assert client.get("/api/bookings").json() == []          # nothing booked before "yes"

    r = turn(client, "haan")
    assert r["status"] == "executed"
    ticket = r["result"]
    assert ticket["kind"] == "transit_ticket" and ticket["id"].startswith("TKT-")
    assert ticket["qr_svg"].startswith("<svg")
    assert [b["id"] for b in client.get("/api/bookings").json()] == [ticket["id"]]


def test_deny_cancels_pending(client):
    turn(client, "Hyderabad to Gachibowli cab book")
    r = turn(client, "beda")
    assert r["status"] == "cancelled"
    assert client.get("/api/bookings").json() == []


def test_confirm_endpoint(client):
    turn(client, "order 2 biryani", sid="c")
    r = client.post("/api/confirm", json={"session_id": "c", "accept": True}).json()
    assert r["status"] == "executed"
    order = r["result"]
    assert order["items"][0] == {"name": "biryani", "quantity": 2, "unit_price": 220, "amount": 440}
    assert order["delivery_fee"] == 0 and order["total"] == 440   # free delivery above ₹299


def test_confirm_with_nothing_pending_is_409(client):
    assert client.post("/api/confirm", json={"session_id": "none", "accept": True}).status_code == 409


def test_status_and_cancel_by_voice(client):
    turn(client, "order 1 dosa", sid="s")
    order_id = client.post("/api/confirm", json={"session_id": "s", "accept": True}).json()["result"]["id"]
    r = turn(client, "where is my order status", sid="s2")
    assert r["intent"] == "CHECK_STATUS" and order_id in r["reply"]


def test_history_records_turns(client):
    turn(client, "Majestic to Whitefield metro ticket")
    h = client.get("/api/history").json()
    assert h[0]["intent"] == "BOOK_TRANSIT_TICKET" and h[0]["status"] == "awaiting_confirmation"


def test_upload_validation(client):
    r = client.post("/api/voice", files={"file": ("x.txt", b"hello", "text/plain")})
    assert r.status_code == 400
    r = client.post("/api/voice", files={"file": ("x.wav", b"", "audio/wav")})
    assert r.status_code == 400


def test_dataset_rejects_bad_labels(client):
    files = {"file": ("c.wav", b"RIFF0000WAVE", "audio/wav")}
    r = client.post("/api/dataset", files=files, data={"ref_transcript": "x", "intent": "FLY_TO_MOON"})
    assert r.status_code == 400
    r = client.post("/api/dataset", files=files, data={"ref_transcript": "x", "intent": "NAVIGATE", "slots_json": "{bad"})
    assert r.status_code == 400
