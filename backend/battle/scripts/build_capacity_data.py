"""Build backend/battle/data/capacity.json (army housing and spell storage) from the pinned game data.

Source: https://github.com/chiefpansancolt/clash-of-clans-data, tag v0.19.1 (same pin as housing.json).
Extracted: Army Camp housing space per level, Spell Factory and Dark Spell Factory spell storage per level.

Run:  python backend/battle/scripts/build_capacity_data.py
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

TAG = "v0.19.1"
RAW = f"https://raw.githubusercontent.com/chiefpansancolt/clash-of-clans-data/{TAG}/data/home/army-buildings"
OUT = Path(__file__).resolve().parents[1] / "data" / "capacity.json"


def fetch(name: str) -> dict:
    with urllib.request.urlopen(f"{RAW}/{name}.json", timeout=30) as r:
        return json.load(r)


API = f"https://api.github.com/repos/chiefpansancolt/clash-of-clans-data/git/trees/{TAG}?recursive=1"


def fetch_url(url: str):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def unlock_town_halls() -> dict[str, dict[str, int]]:
    """Town Hall at which each troop / spell becomes available (townHallRequired of its level 1)."""
    paths = [t["path"] for t in fetch_url(API)["tree"] if t["path"].startswith(("data/home/troops/", "data/home/spells/"))]
    out: dict[str, dict[str, int]] = {"troops": {}, "spells": {}}
    for p in sorted(paths):
        d = fetch_url(f"https://raw.githubusercontent.com/chiefpansancolt/clash-of-clans-data/{TAG}/{p}")
        if not d.get("levels") or "townHallRequired" not in d["levels"][0]:
            continue
        kind = {"troop": "troops", "spell": "spells"}.get(d.get("category"))
        if kind:
            out[kind][d["name"]] = d["levels"][0]["townHallRequired"]
    return out


def main() -> None:
    camp = fetch("army-camp")
    sf = fetch("spell-factory")
    dsf = fetch("dark-spell-factory")
    OUT.write_text(
        json.dumps(
            {
                "source": "chiefpansancolt/clash-of-clans-data",
                "version": TAG,
                "army_camp_housing": {str(r["level"]): r["housingSpace"] for r in camp["levels"]},
                "spell_factory_capacity": {str(r["level"]): r["spellStorageCapacity"] for r in sf["levels"]},
                "dark_spell_factory_capacity": {str(r["level"]): r["spellStorageCapacity"] for r in dsf["levels"]},
                # Town Hall needed for each building level, and how many of each building a Town Hall may have.
                "army_camp_th": {str(r["level"]): r["townHallRequired"] for r in camp["levels"]},
                "spell_factory_th": {str(r["level"]): r["townHallRequired"] for r in sf["levels"]},
                "dark_spell_factory_th": {str(r["level"]): r["townHallRequired"] for r in dsf["levels"]},
                "unlock_town_hall": unlock_town_halls(),
                "army_camp_count": {str(r["townHallLevel"]): r["count"] for r in camp["availablePerTownHall"]},
                "spell_factory_count": {str(r["townHallLevel"]): r["count"] for r in sf["availablePerTownHall"]},
                "dark_spell_factory_count": {str(r["townHallLevel"]): r["count"] for r in dsf["availablePerTownHall"]},
            },
            indent=1,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    print("wrote", OUT)


if __name__ == "__main__":
    main()
