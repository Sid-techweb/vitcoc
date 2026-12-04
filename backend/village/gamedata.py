"""Read-only lookups into the pinned game data (data/upgrades.json)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .schemas import VillageSnapshot

DATA = Path(__file__).resolve().parent / "data" / "upgrades.json"
RESOURCE_FIELD = {"Gold": "gold", "Elixir": "elixir", "Dark Elixir": "dark_elixir"}


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def source() -> str:
    g = load()
    return f"{g['source']}@{g['commit'][:12]}"


def item(item_id: str) -> Optional[dict]:
    return load()["items"].get(item_id)


def level_row(item_id: str, level: int) -> Optional[dict]:
    it = item(item_id)
    if it is None:
        return None
    return next((r for r in it["levels"] if r["level"] == level), None)


def hero_cap(hero_id: str, hero_hall: int) -> int:
    it = item(hero_id)
    caps = (item("hero-hall") or {}).get("hero_caps", {}).get(str(hero_hall)) or {}
    return int(caps.get(it.get("cap_key") or "", 0)) if it else 0


def requirement_error(item_id: str, to_level: int, snap: VillageSnapshot) -> Optional[str]:
    """Why `item_id` cannot be upgraded to `to_level` in this village, or None if allowed."""
    it = item(item_id)
    if it is None:
        return f"'{item_id}' is not in the pinned game data"
    row = level_row(item_id, to_level)
    if row is None:
        return f"{it['name']} has no level {to_level} at TH13 or below"
    if row.get("th") is not None and row["th"] > snap.town_hall:
        return f"{it['name']} {to_level} needs Town Hall {row['th']} (village is TH{snap.town_hall})"
    if it["kind"] == "research" and row.get("lab", 0) > snap.lab.level:
        return f"{it['name']} {to_level} needs Laboratory {row['lab']} (lab is {snap.lab.level})"
    if it["kind"] == "hero":
        if row.get("hero_hall", 99) > snap.hero_hall:
            return f"{it['name']} {to_level} needs Hero Hall {row['hero_hall']} (hall is {snap.hero_hall})"
        cap = hero_cap(item_id, snap.hero_hall)
        if to_level > cap:
            return f"{it['name']} is capped at {cap} by Hero Hall {snap.hero_hall}"
    return None
