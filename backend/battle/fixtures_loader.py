"""Fixture mode: replay recorded plans so the UI works without a model. Always labeled source='fixture'."""
from __future__ import annotations

import json
from pathlib import Path

from .llm import ScriptedLLM

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load(name: str):
    return json.loads((FIXTURES / name).read_text())


def scripted_llm_from_fixtures() -> ScriptedLLM:
    """Tactician returns the Queen plan; revision returns the Queen-free plan; Critic approves legal plans."""
    return ScriptedLLM(
        {
            "tactician": [{"plan": load("plan_queen.json")}],
            "revision": [{"plan": load("plan_no_queen.json")}],
            "critic": [load("critic_ok.json")],
        }
    )
