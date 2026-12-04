"""Read-only lookups into the pinned game data (data/upgrades.json)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .schemas import VillageSnapshot

DATA = Path(__file__).resolve().parent / "data" / "upgrades.json"
RESOURCE_FIELD = {"Gold": "gold", "Elixir": "elixir", "Dark Elixir": "dark_elixir"}


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def source() -> str:
    g = load()
    return f"{g['source']}@{g['commit'][:12]}"


def item(item_id: str) -> dict | None:
    return load()["items"].get(item_id)


def level_row(item_id: str, level: int) -> dict | None:
    it = item(item_id)
    if it is None:
        return None
    return next((r for r in it["levels"] if r["level"] == level), None)


STORAGE_ITEM = {"Gold": "gold-storage", "Elixir": "elixir-storage", "Dark Elixir": "dark-elixir-storage"}
TH_STORAGE_KEY = {"Gold": "gold", "Elixir": "elixir", "Dark Elixir": "darkElixir"}


def storage_capacity(snap: VillageSnapshot) -> dict[str, int]:
    """Most of each resource the village can hold: the Town Hall's own share plus every storage building.
    A resource is left out when the snapshot lists no storage of that kind (a hand-made snapshot), so nothing is
    judged against a capacity we do not actually know."""
    from ..rules import VERIFIED_TH, town_hall

    base = town_hall(min(snap.town_hall, VERIFIED_TH))["limits"]["storage"]
    out = {}
    for res, item_id in STORAGE_ITEM.items():
        if not any(b.item == item_id for b in snap.buildings):
            continue
        total = int(base.get(TH_STORAGE_KEY[res], 0))
        for b in snap.buildings:
            if b.item == item_id and (row := level_row(item_id, b.level)):
                total += int(row.get("capacity", 0))
        out[res] = total
    return out


def hero_cap(hero_id: str, hero_hall: int) -> int:
    it = item(hero_id)
    caps = (item("hero-hall") or {}).get("hero_caps", {}).get(str(hero_hall)) or {}
    return int(caps.get(it.get("cap_key") or "", 0)) if it else 0


def requirement_error(item_id: str, to_level: int, snap: VillageSnapshot) -> str | None:
    """Why `item_id` cannot be upgraded to `to_level` in this village, or None if allowed."""
    it = item(item_id)
    if it is None:
        return f"'{item_id}' is not in the pinned game data"
    row = level_row(item_id, to_level)
    if row is None:
        return f"{it['name']} has no level {to_level} in the pinned game data (TH1-18)"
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


# --------------------------------------------------------------- Blacksmith equipment and magic items
@lru_cache(maxsize=1)
def equipment_data() -> dict:
    return json.loads((DATA.parent / "equipment.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def magic_data() -> dict:
    return json.loads((DATA.parent / "magic_items.json").read_text(encoding="utf-8"))["items"]


def equipment(eq_id: str) -> dict | None:
    return equipment_data()["equipment"].get(eq_id)


def equipment_row(eq_id: str, level: int) -> dict | None:
    eq = equipment(eq_id)
    return next((r for r in eq["levels"] if r["level"] == level), None) if eq else None


def blacksmith_level(snap: VillageSnapshot) -> int:
    return max((b.level for b in snap.buildings if b.item == "blacksmith"), default=0)


def blacksmith(snap: VillageSnapshot) -> dict | None:
    """The Blacksmith's ore capacity and highest equipment level per rarity, or None when the village has none."""
    lvl = blacksmith_level(snap)
    return equipment_data()["blacksmith"].get(str(lvl)) if lvl else None


def equipment_error(eq_id: str, to_level: int, snap: VillageSnapshot) -> str | None:
    eq = equipment(eq_id)
    if eq is None:
        return f"'{eq_id}' is not in the pinned equipment data"
    row = equipment_row(eq_id, to_level)
    if row is None:
        return f"{eq['name']} has no level {to_level} in the pinned data"
    smith = blacksmith(snap)
    if smith is None:
        return "the village has no Blacksmith"
    if row["blacksmith"] > blacksmith_level(snap):
        return f"{eq['name']} {to_level} needs Blacksmith {row['blacksmith']} (yours is {blacksmith_level(snap)})"
    cap = smith["max_level"].get(eq["rarity"].lower(), 0)
    if to_level > cap:
        return f"{eq['name']} is capped at level {cap} by Blacksmith {blacksmith_level(snap)}"
    return None


def ore_cost(eq_id: str, level: int) -> dict[str, int]:
    row = equipment_row(eq_id, level) or {}
    return {"shiny": row.get("shiny", 0), "glowy": row.get("glowy", 0), "starry": row.get("starry", 0)}


def ore_over_capacity(snap: VillageSnapshot, cost: dict[str, int]) -> str | None:
    smith = blacksmith(snap)
    if smith is None:
        return None
    cap = smith["ore_capacity"]
    for k, c in (("shiny", "shinyOre"), ("glowy", "glowyOre"), ("starry", "starryOre")):
        if cost[k] > cap[c]:
            return f"needs {cost[k]:,} {k} ore, more than the Blacksmith can hold ({cap[c]:,})"
    return None


def magic_item(item_id: str) -> dict | None:
    return magic_data().get(item_id)
