"""Hosted Qwen access through GroqCloud (OpenAI-compatible chat completions).

The Tactician and Critic share one model. Key and model id come from server-side environment only:
  GROQ_API_KEY   required for model mode (never logged, never returned to the browser)
  LLM_MODEL      a Qwen model id available to the team's Groq account (e.g. qwen/qwen3.8-27b)
  LLM_TIMEOUT_S  optional, default 90
  LLM_BASE_URL   optional; an OpenAI-compatible server such as local Ollama (http://localhost:11434/v1). When set,
                 GROQ_API_KEY is not used and not sent anywhere.
  LLM_REASONING_EFFORT  optional; passed through as `reasoning_effort` (Qwen3 on Groq accepts "none"/"default")

If the model is unreachable we raise LLMUnavailable. There is no silent fallback to fixtures.
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Protocol

import httpx

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMUnavailable(RuntimeError):
    """The hosted model could not be reached or returned an unusable response."""


class LLMClient(Protocol):
    model: str
    source: str  # "model" | "fixture"

    def complete_json(self, role: str, system: str, user: str) -> dict:
        """Return a parsed JSON object. `role` is 'tactician' | 'critic' | 'revision'."""
        ...


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def _extract_json(text: str) -> dict:
    text = _THINK.sub("", text).strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL).strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise
        obj = json.loads(text[start : end + 1])
    if not isinstance(obj, dict):
        raise ValueError("model returned JSON that is not an object")
    return obj


def _env_timeout(default: float = 90.0) -> float:
    try:
        value = float(os.environ.get("LLM_TIMEOUT_S", default))
    except ValueError:
        return default
    return value if 0 < value <= 300 else default


MAX_RATE_RETRIES = 3
# Explicit caps: Groq reserves max_tokens against the output-tokens-per-minute quota (OTPM).
MAX_TOKENS = {"tactician": 800, "revision": 800, "critic": 300}
_RETRY_IN = re.compile(r"try again in ([0-9.]+)s", re.IGNORECASE)


def _retry_after_s(resp: httpx.Response) -> float:
    """Seconds to wait after a 429: header if present, else the message hint, capped at 30s."""
    try:
        if "retry-after" in resp.headers:
            return min(float(resp.headers["retry-after"]) + 0.5, 30.0)
    except ValueError:
        pass
    m = _RETRY_IN.search(resp.text)
    return min(float(m.group(1)) + 0.5, 30.0) if m else 5.0


def _safe_detail(resp: httpx.Response) -> str:
    """Short upstream error message for the player. Only the provider's `error.message` field, never raw bodies,
    so an unexpected payload (or anything echoing a credential) cannot leak into an API response."""
    try:
        message = str(resp.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return "no details"
    return re.sub(r"(?i)(bearer\s+|gsk_)[A-Za-z0-9._\-]+", "[redacted]", message)[:200]


class GroqClient:
    source = "model"
    rate_limit_wait_s = 0.0
    output_tokens = 0

    def __init__(self, api_key: str | None = None, model: str | None = None, timeout_s: float | None = None,
                 transport: httpx.BaseTransport | None = None):
        # LLM_BASE_URL points at any OpenAI-compatible server (for example local Ollama at http://localhost:11434/v1).
        # Then no Groq key is needed or sent; LLM_API_KEY is used only if that server wants one.
        base = os.environ.get("LLM_BASE_URL", "").strip()
        self._url = base.rstrip("/") + "/chat/completions" if base else GROQ_URL
        self._local = bool(base)
        if api_key is not None:
            self._key = api_key
        else:
            self._key = os.environ.get("LLM_API_KEY", "") if base else os.environ.get("GROQ_API_KEY", "")
        self.model = model or os.environ.get("LLM_MODEL", "")
        self._timeout = timeout_s or _env_timeout()
        self._effort = os.environ.get("LLM_REASONING_EFFORT")
        self._transport = transport
        if not self._key and not self._local:
            raise LLMUnavailable("GROQ_API_KEY is not configured on the server.")
        if not self.model:
            raise LLMUnavailable("LLM_MODEL is not configured on the server.")

    def complete_json(self, role: str, system: str, user: str) -> dict:
        payload: dict = {
            "model": self.model,
            "temperature": 0.2,
            "max_tokens": MAX_TOKENS.get(role, 800),
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if self._effort:
            payload["reasoning_effort"] = self._effort
        resp = None
        for attempt in range(MAX_RATE_RETRIES + 1):
            try:
                with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                    resp = client.post(self._url, json=payload,
                                       headers={"Authorization": f"Bearer {self._key}"} if self._key else {})
            except httpx.HTTPError as exc:
                raise LLMUnavailable(f"GroqCloud request failed: {type(exc).__name__}") from exc
            if resp.status_code != 429 or attempt == MAX_RATE_RETRIES:
                break
            wait = _retry_after_s(resp)
            self.rate_limit_wait_s += wait
            time.sleep(wait)
        if resp.status_code != 200:
            # Do not echo headers or the key; the body of an error response is safe and useful.
            raise LLMUnavailable(f"GroqCloud returned HTTP {resp.status_code}: {_safe_detail(resp)}")
        try:
            body = resp.json()
            self.output_tokens += int((body.get("usage") or {}).get("completion_tokens", 0))
            content = body["choices"][0]["message"]["content"]
            return _extract_json(content)
        except (KeyError, IndexError, ValueError, json.JSONDecodeError) as exc:
            raise LLMUnavailable("GroqCloud returned a response that is not valid JSON.") from exc


class ScriptedLLM:
    """Fixture / test model. Replays queued responses per role. Labeled source='fixture' in the API."""

    source = "fixture"
    model = "fixture"

    def __init__(self, responses: dict[str, list[dict]]):
        self._queues = {k: list(v) for k, v in responses.items()}
        self.calls: list[tuple[str, str, str]] = []

    def complete_json(self, role: str, system: str, user: str) -> dict:
        self.calls.append((role, system, user))
        queue = self._queues.get(role)
        if not queue:
            raise LLMUnavailable(f"No scripted '{role}' response left (fixture mode).")
        return queue.pop(0) if len(queue) > 1 else queue[0]


def build_default_client() -> LLMClient:
    """Fixture mode only when BATTLE_FIXTURE_MODE=1; otherwise the real hosted model (may raise)."""
    if os.environ.get("BATTLE_FIXTURE_MODE") == "1":
        from .fixtures_loader import scripted_llm_from_fixtures

        return scripted_llm_from_fixtures()
    return GroqClient()
