"""Tests for AI interpretation. The Claude client is faked, so no key or network is needed."""

import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

import interpret
import main


def fake_response(text, stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    """Ignore any real keys from .env so tests are deterministic."""
    for name in ("AI_PROVIDER", "GEMINI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def use_fake_claude(monkeypatch, result=None, error=None):
    """Replace the Claude client with a fake that returns `result` or raises `error`."""
    calls = []

    async def create(**kwargs):
        calls.append(kwargs)
        if error:
            raise error
        return result

    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    monkeypatch.setattr(interpret, "get_client", lambda: fake)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    return calls


def gemini_response(text, finish="STOP", block_reason=None):
    part = SimpleNamespace(text=text, thought=None)
    candidate = SimpleNamespace(finish_reason=SimpleNamespace(name=finish),
                                content=SimpleNamespace(parts=[part]))
    return SimpleNamespace(prompt_feedback=SimpleNamespace(block_reason=block_reason),
                           candidates=[] if block_reason else [candidate])


def use_fake_gemini(monkeypatch, result=None, error=None):
    calls = []

    async def generate_content(**kwargs):
        calls.append(kwargs)
        if error:
            raise error
        return result

    fake = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    monkeypatch.setattr(interpret, "get_gemini_client", lambda: fake)
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    return calls


@pytest.fixture
def client():
    return TestClient(main.app)


DESCRIPTION = "I like black, casual and breathable clothes."
HOT = {"temperature": 29, "feels_like": 31, "precipitation_probability": 0, "wind_speed": 10, "condition": "Clear sky"}
COLD_RAIN = {"temperature": 6, "feels_like": 3, "precipitation_probability": 90, "wind_speed": 20, "condition": "Rain"}


def test_ai_result_is_validated_and_returned(client, monkeypatch):
    payload = {"search_query": "Black, casual linen!  OUTFIT",
               "summary": "It's 31°C in Tel Aviv, so wear breathable black linen."}
    calls = use_fake_claude(monkeypatch, fake_response(json.dumps(payload)))

    res = client.post("/api/interpret", json={"description": DESCRIPTION, "city": "Tel Aviv", "weather": HOT})

    assert res.status_code == 200
    body = res.json()
    assert body == {"search_query": "black casual linen outfit",
                    "summary": payload["summary"], "source": "ai", "provider": "anthropic"}
    # The request asks for structured JSON and passes the city and full weather details.
    request = calls[0]
    assert request["output_config"]["format"]["type"] == "json_schema"
    user_text = request["messages"][0]["content"]
    assert "Tel Aviv" in user_text and '"feels_like": 31' in user_text and DESCRIPTION in user_text


def test_ai_query_without_clothing_word_gets_outfit(client, monkeypatch):
    use_fake_claude(monkeypatch, fake_response(json.dumps({"search_query": "orange", "summary": "Orange."})))
    body = client.post("/api/interpret", json={"description": "orange"}).json()
    assert body["search_query"] == "orange outfit"


@pytest.mark.parametrize("bad_text", [
    "not json at all",
    json.dumps({"search_query": "x"}),                       # missing summary
    json.dumps({"search_query": "!!!", "summary": "ok"}),    # empty after cleaning
    json.dumps({"search_query": "a b", "summary": "   "}),   # blank summary
])
def test_malformed_ai_output_falls_back(client, monkeypatch, bad_text):
    use_fake_claude(monkeypatch, fake_response(bad_text))
    body = client.post("/api/interpret", json={"description": DESCRIPTION}).json()
    assert body["source"] == "fallback"
    assert body["search_query"] == "black casual breathable outfit"


def test_refusal_falls_back(client, monkeypatch):
    use_fake_claude(monkeypatch, fake_response("", stop_reason="refusal"))
    body = client.post("/api/interpret", json={"description": DESCRIPTION}).json()
    assert body["source"] == "fallback" and "refusal" in body["notice"]


def test_api_error_falls_back(client, monkeypatch):
    err = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    use_fake_claude(monkeypatch, error=err)
    body = client.post("/api/interpret", json={"description": DESCRIPTION}).json()
    assert body["source"] == "fallback" and "reach" in body["notice"]


def test_missing_key_falls_back(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "your_anthropic_api_key_here")  # placeholder counts as unset
    body = client.post("/api/interpret", json={"description": "orange", "weather": HOT}).json()
    assert body["source"] == "fallback"
    assert body["search_query"] == "orange summer outfit"


@pytest.mark.parametrize("weather, garment", [
    (HOT, "summer"),
    (COLD_RAIN, "raincoat"),
    ({"feels_like": -4, "precipitation_probability": 80}, "winter coat"),  # snow/rain below 0: still a winter coat
    ({"feels_like": 5}, "coat"),
    ({"feels_like": 13}, "jacket"),
    ({"feels_like": 13, "wind_speed": 40}, "windbreaker"),
    ({"feels_like": 20}, "light layers"),
    ({"temperature": 20}, "light layers"),  # falls back to temperature when feels-like is missing
    (None, ""),
])
def test_weather_garment_rules(weather, garment):
    assert interpret.weather_garments(weather)[0] == garment


def test_fallback_combines_style_and_weather(client):
    body = client.post("/api/interpret", json={"description": "Black, business!", "weather": COLD_RAIN}).json()
    assert body["source"] == "fallback"
    assert body["search_query"] == "black business raincoat"
    assert "rain" in body["summary"]


def test_empty_description_rejected(client):
    assert client.post("/api/interpret", json={"description": "   "}).status_code == 400
    assert client.post("/api/interpret", json={}).status_code == 422
    assert client.post("/api/interpret", json={"description": "x" * 501}).status_code == 422


# ---------- Gemini ----------

GOOD = json.dumps({"search_query": "black waterproof raincoat outfit", "summary": "Rainy and 3°C: a black raincoat."})


def test_gemini_used_when_its_key_is_set(client, monkeypatch):
    calls = use_fake_gemini(monkeypatch, gemini_response(GOOD))
    body = client.post("/api/interpret", json={"description": "black", "city": "Tokyo", "weather": COLD_RAIN}).json()
    assert body == {"search_query": "black waterproof raincoat outfit", "summary": "Rainy and 3°C: a black raincoat.",
                    "source": "ai", "provider": "gemini"}
    config = calls[0]["config"]
    assert config.response_mime_type == "application/json" and config.response_json_schema == interpret.RESULT_SCHEMA
    assert "Tokyo" in calls[0]["contents"]


def test_gemini_preferred_over_claude_when_both_set(client, monkeypatch):
    use_fake_claude(monkeypatch, error=AssertionError("Claude should not be called"))
    use_fake_gemini(monkeypatch, gemini_response(GOOD))
    assert client.post("/api/interpret", json={"description": "cyberpunk"}).json()["provider"] == "gemini"


def test_ai_provider_setting_overrides(client, monkeypatch):
    use_fake_gemini(monkeypatch, error=AssertionError("Gemini should not be called"))
    use_fake_claude(monkeypatch, fake_response(GOOD))
    monkeypatch.setenv("AI_PROVIDER", "anthropic")
    assert client.post("/api/interpret", json={"description": "cyberpunk"}).json()["provider"] == "anthropic"


@pytest.mark.parametrize("response, notice", [
    (gemini_response("not json"), "unexpected"),
    (gemini_response(GOOD, finish="MAX_TOKENS"), "MAX_TOKENS"),
    (gemini_response(GOOD, finish="SAFETY"), "SAFETY"),
    (gemini_response("", block_reason="SAFETY"), "declined"),
])
def test_gemini_bad_responses_fall_back(client, monkeypatch, response, notice):
    use_fake_gemini(monkeypatch, response)
    body = client.post("/api/interpret", json={"description": DESCRIPTION}).json()
    assert body["source"] == "fallback" and notice in body["notice"]


@pytest.mark.parametrize("code, notice", [(429, "rate limit"), (500, "error 500")])
def test_gemini_api_errors_fall_back(client, monkeypatch, code, notice):
    err = interpret.genai_errors.APIError(code, {"error": {"code": code, "message": "x", "status": "X"}})
    use_fake_gemini(monkeypatch, error=err)
    body = client.post("/api/interpret", json={"description": DESCRIPTION}).json()
    assert body["source"] == "fallback" and notice in body["notice"]


def test_gemini_network_error_falls_back(client, monkeypatch):
    use_fake_gemini(monkeypatch, error=httpx2.ConnectError("down"))
    body = client.post("/api/interpret", json={"description": DESCRIPTION}).json()
    assert body["source"] == "fallback" and "reach" in body["notice"]
