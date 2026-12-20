"""Any-website helper: our rules over Gemini's choice, what leaves the server, and the request it sends."""
import asyncio
import json

import pytest

from app import agent

PAGE = {"url": "https://shop.example/cart", "title": "Cart", "elements": [
    {"id": 0, "kind": "input (search)", "placeholder": "Search products"},
    {"id": 1, "kind": "button", "text": "Add to cart"},
    {"id": 2, "kind": "button", "text": "Place Order"},
    {"id": 3, "kind": "input (password)", "text": "Password", "sensitive": True},
    {"id": 4, "kind": "input (text)", "placeholder": "Card number"},
    {"id": 5, "kind": "link", "text": "Call us on +91 98765 43210 or help@shop.example"},
]}


def test_final_button_is_never_clicked():
    out = agent._check({"action": "click", "id": 2, "reason": "checkout"}, PAGE)
    assert out["action"] == "final" and out["id"] == 2
    assert agent._check({"action": "click", "id": 1, "reason": "add"}, PAGE)["action"] == "click"


def test_no_typing_into_password_or_card_fields():
    assert agent._check({"action": "type", "id": 3, "text": "x", "reason": ""}, PAGE)["action"] == "ask_user"
    assert agent._check({"action": "type", "id": 4, "text": "4111", "reason": ""}, PAGE)["action"] == "ask_user"
    assert agent._check({"action": "type", "id": 0, "text": "shoes", "reason": ""}, PAGE)["action"] == "type"


def test_unknown_element_is_not_acted_on():
    assert agent._check({"action": "click", "id": 99, "reason": ""}, PAGE)["action"] == "ask_user"


def test_phone_numbers_and_emails_are_blanked_before_sending():
    text = agent.describe(PAGE)
    assert "98765" not in text and "help@shop" not in text and "[number]" in text and "[email]" in text
    assert "[2] button: Place Order" in text


def test_step_limit(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    out = asyncio.run(agent.next_step("goal", PAGE, [{"action": "scroll"}] * agent.MAX_STEPS))
    assert out["action"] == "ask_user"


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, json.dumps(body)

    def json(self):
        return self._body


def _client(responses, seen):
    class C:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, headers=None, json=None):
            seen.append((url, headers, json))
            return responses.pop(0)
    return C


def test_request_shape_and_fallback_to_next_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    seen = []
    answer = {"candidates": [{"content": {"parts": [{"text": json.dumps({"action": "click", "id": 2, "reason": "buy"})}]}}]}
    monkeypatch.setattr(agent.httpx, "AsyncClient", _client([_Resp(429, {"error": "quota"}), _Resp(200, answer)], seen))
    out = asyncio.run(agent.next_step("order shoes", PAGE, []))
    assert out["action"] == "final" and out["model"] == agent.MODELS[1]          # 429 on the first model, then the next
    url, headers, body = seen[0]
    assert url.endswith(f"/models/{agent.MODELS[0]}:generateContent") and headers == {"x-goog-api-key": "test-key"}
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert "order shoes" in body["contents"][0]["parts"][0]["text"]


def test_no_key_means_unavailable(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert not agent.available()
    with pytest.raises(RuntimeError):
        asyncio.run(agent.next_step("x", PAGE, []))


def test_endpoint_says_when_helper_is_off(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    c = TestClient(app)
    assert c.post("/api/agent/step", json={"goal": "x", "page": PAGE}).status_code == 503
    assert c.get("/api/health").json()["any_website_agent"] is False


def test_slow_model_moves_on_to_the_next(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    answer = {"candidates": [{"content": {"parts": [{"text": json.dumps({"action": "scroll", "reason": "more"})}]}}]}

    class Slow:
        def __init__(self): self.calls = 0
    seen = []
    responses = [None, _Resp(200, answer)]

    class C:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, headers=None, json=None):
            seen.append(url)
            r = responses.pop(0)
            if r is None:
                raise agent.httpx.ReadTimeout("slow")
            return r
    monkeypatch.setattr(agent.httpx, "AsyncClient", C)
    out = asyncio.run(agent.next_step("x", PAGE, []))
    assert out["action"] == "scroll" and out["model"] == agent.MODELS[1] and len(seen) == 2


def test_tts_makes_wav_and_caches_it(monkeypatch, tmp_path):
    import base64
    from app import tts
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(tts, "CACHE", tmp_path)
    pcm = b"\x00\x01" * 2400
    answer = {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/l16; rate=24000; channels=1",
                                                                   "data": base64.b64encode(pcm).decode()}}]}}]}
    seen = []
    monkeypatch.setattr(tts.httpx, "AsyncClient", _client([_Resp(200, answer)], seen))
    wav = asyncio.run(tts.speech("రెండు పాల ప్యాకెట్లు", "te"))
    assert wav[:4] == b"RIFF" and len(wav) == 44 + len(pcm)
    assert seen[0][2]["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert asyncio.run(tts.speech("రెండు పాల ప్యాకెట్లు", "te")) == wav and len(seen) == 1     # second time: from the cache


def test_tts_endpoint_checks(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    c = TestClient(app)
    assert c.post("/api/tts", json={"text": "x", "lang": "xx"}).status_code == 400
    assert c.post("/api/tts", json={"text": "x", "lang": "te"}).status_code == 503
