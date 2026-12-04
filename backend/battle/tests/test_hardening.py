"""Input limits, rate limiting and error hygiene for the Battle API."""
from __future__ import annotations

import copy

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from .. import ratelimit
from ..fixtures_loader import load
from ..llm import GroqClient, LLMUnavailable, ScriptedLLM, _env_timeout
from ..ratelimit import RateLimiter
from ..router import get_llm_factory, router
from ..schemas import MAX_MARKERS, MAX_TEXT, ConfirmedMap, Inventory, PlayerState

# Fake credentials are assembled at runtime so secret scanners never see a key-shaped literal in the source.
FAKE_PREFIX = "gs" + "k_"


def _client(llm=None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    if llm is not None:
        app.dependency_overrides[get_llm_factory] = lambda: (lambda: llm)
    return TestClient(app)


def _body() -> dict:
    return {"mode": "prep", "confirmed_map": load("confirmed_map.json"), "player": load("player_state.json")}


# --------------------------------------------------------------- input limits
def test_too_many_markers_rejected():
    data = load("confirmed_map.json")
    marker = copy.deepcopy(data["markers"][0])
    data["markers"] = [{**marker, "id": f"m{i}"} for i in range(MAX_MARKERS + 1)]
    with pytest.raises(ValidationError):
        ConfirmedMap.model_validate(data)


def test_oversized_text_rejected():
    player = load("player_state.json")
    hero = next(iter(player["heroes"]))
    player["heroes"][hero]["unavailable_reason"] = "x" * (MAX_TEXT + 1)
    with pytest.raises(ValidationError):
        PlayerState.model_validate(player)


def test_absurd_unit_count_rejected():
    with pytest.raises(ValidationError):
        Inventory(troops={"Giant": 10**9})


def test_huge_request_is_422_not_a_model_call():
    llm = ScriptedLLM({})
    body = _body()
    body["confirmed_map"]["markers"] = body["confirmed_map"]["markers"] * 200
    res = _client(llm).post("/api/battle/plan", json=body)
    assert res.status_code == 422
    assert llm.calls == []


def test_village_body_rejects_unknown_fields_and_bad_capacity():
    c = _client()
    assert c.post("/api/battle/player-from-village", json={"snapshot": {}, "extra": 1}).status_code == 422
    assert c.post("/api/battle/player-from-village", json={"snapshot": {}, "troop_capacity": -5}).status_code == 422
    assert c.post("/api/battle/player-from-village", json={"snapshot": "nope"}).status_code == 422


# --------------------------------------------------------------- rate limiting
def test_limiter_allows_then_blocks_then_recovers():
    now = [0.0]
    lim = RateLimiter(2, window_s=60, clock=lambda: now[0])
    assert lim.check("a") == 0 and lim.check("a") == 0
    assert lim.check("a") > 0
    assert lim.check("b") == 0  # other clients are unaffected
    now[0] = 61
    assert lim.check("a") == 0


def test_limiter_disabled_with_zero():
    lim = RateLimiter(0)
    assert all(lim.check("a") == 0 for _ in range(100))


def test_full_limiter_preserves_active_quotas_and_reuses_expired_slots(monkeypatch):
    monkeypatch.setattr(ratelimit, "MAX_TRACKED_CLIENTS", 2)
    now = [0.0]
    lim = RateLimiter(2, window_s=10, clock=lambda: now[0])
    assert lim.check("a") == 0
    now[0] = 1
    assert lim.check("b") == 0
    now[0] = 2
    assert lim.check("a") == 0
    assert lim.check("new") == 9  # b is the first client whose last hit will expire
    assert lim.check("a") == 8
    now[0] = 11
    assert lim.check("new") == 0
    assert lim.check("a") == 0
    assert lim.check("a") == 1  # a's hit at t=2 was retained


def test_plan_route_returns_429_with_retry_after(monkeypatch):
    monkeypatch.setattr(ratelimit, "limiter", RateLimiter(1))
    c = _client(ScriptedLLM({}))
    first = c.post("/api/battle/plan", json=_body())
    assert first.status_code != 429  # no scripted reply, but it was let through
    second = c.post("/api/battle/plan", json=_body())
    assert second.status_code == 429
    assert int(second.headers["Retry-After"]) >= 1
    assert second.json()["detail"]["error"] == "rate_limited"


# --------------------------------------------------------------- error hygiene
def _groq_returning(status: int, payload) -> GroqClient:
    transport = httpx.MockTransport(lambda req: httpx.Response(status, json=payload))
    return GroqClient(api_key=FAKE_PREFIX + "testkey", model="m", transport=transport)


def test_upstream_error_shows_only_message_and_redacts_keys():
    client = _groq_returning(401, {"error": {"message": f"Invalid API Key {FAKE_PREFIX}abcDEF123 for Bearer tok-9"}})
    with pytest.raises(LLMUnavailable) as err:
        client.complete_json("tactician", "s", "u")
    text = str(err.value)
    assert "HTTP 401" in text and FAKE_PREFIX + "abcDEF123" not in text and "tok-9" not in text


def test_upstream_unexpected_body_is_not_echoed():
    client = _groq_returning(500, {"debug": "secret internal stack"})
    with pytest.raises(LLMUnavailable) as err:
        client.complete_json("tactician", "s", "u")
    assert "secret internal stack" not in str(err.value)


def test_bad_timeout_env_falls_back(monkeypatch):
    monkeypatch.setenv("LLM_TIMEOUT_S", "abc")
    assert _env_timeout() == 90.0
    monkeypatch.setenv("LLM_TIMEOUT_S", "99999")
    assert _env_timeout() == 90.0
    monkeypatch.setenv("LLM_TIMEOUT_S", "30")
    assert _env_timeout() == 30.0


def test_status_never_returns_the_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", FAKE_PREFIX + "supersecret")
    monkeypatch.setenv("LLM_MODEL", "m")
    res = _client().get("/api/battle/status")
    assert res.status_code == 200 and FAKE_PREFIX + "supersecret" not in res.text
