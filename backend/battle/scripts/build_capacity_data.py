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
