"""Army catalog per Town Hall (1-12), in the same shape as data/th7.json so the frontend and validator share it.

Town Hall 7 uses the pinned th7.json as is (it also holds Clan Castle and Barracks unlock detail). Other levels are
built from the pinned game data (village/data/upgrades.json, battle/data/capacity.json and housing.json): which
troops, spells and heroes exist, their levels per Laboratory level, camp and spell capacity. Two things are NOT
modelled for other Town Halls because the pinned data does not hold them: Clan Castle troop capacity (set to 0) and
per-troop Barracks unlock levels (a troop is unlocked by the Town Hall alone).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
BATTLE = HERE.parent / "battle" / "data"
MIN_TH, MAX_TH = 1, 12


@lru_cache(maxsize=1)
def _th7() -> dict:
    return json.loads((HERE / "data" / "th7.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _raw():
    items = json.loads((HERE.parent / "village" / "data" / "upgrades.json").read_text(encoding="utf-8"))["items"]
    return items, json.loads((BATTLE / "capacity.json").read_text()), json.loads((BATTLE / "housing.json").read_text())


def _max_level(item: dict, th: int) -> int:
    return max([0] + [r["level"] for r in item["levels"] if r.get("th", 99) <= th])


@lru_cache(maxsize=None)
def catalog(th: int) -> dict:
    if not MIN_TH <= th <= MAX_TH:
        raise ValueError(f"Town Hall must be between {MIN_TH} and {MAX_TH}")
    if th == 7:
        return _th7()
    items, cap, housing = _raw()
    known = {t["id"]: t for t in _th7()["troops"]}
    sknown = {s["id"]: s for s in _th7()["spells"]}

    camp_levels = {lv: h for lv, h in cap["army_camp_housing"].items() if cap["army_camp_th"][lv] <= th}
    camps = int(cap["army_camp_count"][str(th)])
    sf_count = int(cap["spell_factory_count"][str(th)])
    sf_levels = {lv: c for lv, c in cap["spell_factory_capacity"].items() if cap["spell_factory_th"].get(lv, 99) <= th} if sf_count else {}
    dsf_cap = max([c for lv, c in cap["dark_spell_factory_capacity"].items() if cap["dark_spell_factory_th"].get(lv, 99) <= th] or [0]) \
        if int(cap["dark_spell_factory_count"][str(th)]) else 0
    spell_by_factory = {lv: c + dsf_cap for lv, c in sf_levels.items()}

    troops, spells = [], []
    for iid, it in items.items():
        if it.get("category") not in ("troops", "spells") or not it["levels"] or it["levels"][0].get("th", 99) > th:
            continue
        hs = housing["troops" if it["category"] == "troops" else "spells"].get(it["name"])
        if not hs:
            continue
        rows = [r for r in it["levels"] if r.get("th", 99) <= th]
        levels = [{"level": r["level"], "lab": r.get("lab", 0)} for r in rows]
        base = {"id": iid, "name": it["name"], "housing": hs["housing_space"], "levels": levels,
                "max_level": levels[-1]["level"], "icon": f"/game-assets/{'troop' if it['category'] == 'troops' else 'spell'}/{iid}.png"}
        if it["category"] == "troops":
            k = known.get(iid)
            troops.append({**base, "dark": k["dark"] if k else it["levels"][0].get("resource") == "Dark Elixir",
                           "barracks_required": k["barracks_required"] if k else 0, "cc_max_level": base["max_level"]})
        else:
            s = sknown.get(iid)
            spells.append({**base, "factory_required": s["factory_required"] if s else 0})

    hall = items["hero-hall"]
    hall_level = max([0] + [r["level"] for r in hall["levels"] if r.get("th", 99) <= th])
    heroes = []
    caps = hall["hero_caps"].get(str(hall_level), {}) if hall_level else {}
    for iid, it in items.items():
        if it.get("category") == "heroes" and caps.get(it.get("cap_key") or "", 0) > 0:
            heroes.append({"id": iid, "name": it["name"], "icon": f"/game-assets/hero/{iid}.png", "max_level": int(caps[it["cap_key"]])})

    def bmax(key: str) -> int:
        return _max_level(items[key], th) if int(items[key]["count_per_th"].get(str(th), 0)) else 0

    return {
        "town_hall": th,
        "army_housing": sum(camp_levels[max(camp_levels, key=int)] for _ in range(camps)) if camp_levels else 0,
        "army": {
            "camps": camps,
            "camp_capacity_by_level": camp_levels,
            "barracks_max": max(1, bmax("barracks")),
            "dark_barracks_max": bmax("dark-barracks"),
            "laboratory_max": bmax("laboratory"),
            "spell_factory_max": max(map(int, sf_levels), default=0),
            "spell_capacity_by_factory": spell_by_factory,
            "cc_troop_capacity": 0,
            "cc_spell_capacity": 0,
            "cc_lab_cap": 0,
        },
        "troops": sorted(troops, key=lambda t: t["name"]),
        "spells": sorted(spells, key=lambda s: s["name"]),
        "heroes": heroes,
    }
