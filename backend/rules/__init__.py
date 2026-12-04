"""The one versioned source of game rules for Town Hall 1-19 (see tools/build_rules.py and rules.json).

Everything that needs a Town Hall fact (army validation, the base generator, the Battle player state, the
Village Planner limits and the frontend selectors) reads it from here, so they cannot disagree.
`frontend/src/data/rules.json` is a byte-identical copy that a test checks.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

RULES_FILE = Path(__file__).with_name("rules.json")


@lru_cache(maxsize=1)
def rules() -> dict:
    return json.loads(RULES_FILE.read_text(encoding="utf-8"))


MIN_TH: int = rules()["min_th"]
MAX_TH: int = rules()["max_th"]
VERIFIED_TH: int = rules()["verified_th"]
RULES_VERSION: str = rules()["rules_version"]


def valid_th(th: object) -> bool:
    return isinstance(th, int) and not isinstance(th, bool) and MIN_TH <= th <= MAX_TH


def town_hall(th: int) -> dict:
    if not valid_th(th):
        raise ValueError(f"Town Hall must be between {MIN_TH} and {MAX_TH}")
    return rules()["town_halls"][str(th)]


def status(th: int) -> str:
    return town_hall(th)["status"]


def catalog(th: int) -> dict:
    """The Town Hall block in the shape the Army Builder API serves (top-level army_housing kept for old clients)."""
    t = town_hall(th)
    return {**t, "army_housing": t["army"]["army_housing"], "rules_version": RULES_VERSION,
            "features": rules()["features"], "sources": rules()["sources"]}


def wall_budget(th: int) -> int:
    return town_hall(th)["walls"]["count"]


def buildings(th: int) -> list[dict]:
    return town_hall(th)["buildings"]


def locked_features(th: int) -> list[dict]:
    """Features not yet available at this Town Hall and the Town Hall that unlocks each."""
    return [{"id": k, "name": f["name"], "unlock_th": f["unlock_th"]} for k, f in rules()["features"].items()
            if f["unlock_th"] > th]
