"""Build data/equipment.json and data/magic_items.json from the pinned chiefpansancolt/clash-of-clans-data commit (MIT).

    python backend/village/tools/build_equipment.py

Reads data/home/hero-equipment/*.json, data/home/army-buildings/blacksmith.json and data/magic-items/**.json over HTTPS from
the pinned commit and keeps only what planning needs: ore cost per level, the Blacksmith level each level needs, the
Blacksmith's ore capacity and highest equipment level per rarity, and each magic item's effect and holding cap.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

REPO = "chiefpansancolt/clash-of-clans-data"
COMMIT = "7afaa0375e5865c04021836a3a4192ffcfea092d"
RAW = f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/"
TREE = f"https://api.github.com/repos/{REPO}/git/trees/{COMMIT}?recursive=1"
OUT = Path(__file__).resolve().parents[1] / "data"


def get(url: str):
    with urllib.request.urlopen(url, timeout=60) as r:  # noqa: S310 - fixed https URL
        return json.loads(r.read())


def main() -> None:
    paths = [t["path"] for t in get(TREE)["tree"] if t["type"] == "blob"]
    equipment = {}
    for p in sorted(x for x in paths if x.startswith("data/home/hero-equipment/") and x.endswith(".json")):
        d = get(RAW + p)
        equipment[d["id"]] = {
            "name": d["name"], "hero": d.get("hero"), "rarity": d["rarity"], "data_id": d.get("dataId"),
            "levels": [{"level": r["level"], "shiny": r.get("upgradeShinyOre", 0), "glowy": r.get("upgradeGlowingOre", 0),
                        "starry": r.get("upgradeStarryOre", 0), "blacksmith": r.get("blacksmithLevelRequired", 0)}
                       for r in d["levels"]],
        }
    smith = get(RAW + "data/home/army-buildings/blacksmith.json")
    blacksmith = {str(r["level"]): {"ore_capacity": r["oreCapacity"], "max_level": r["maxEquipmentLevel"],
                                    "town_hall": r.get("townHallRequired")} for r in smith["levels"]}
    magic = {}
    for p in sorted(x for x in paths if x.startswith("data/magic-items/") and x.endswith(".json")):
        d = get(RAW + p)
        magic[d["id"]] = {"name": d["name"], "type": d.get("itemType"), "effect": d.get("effect", {}),
                          "max_capacity": d.get("maxCapacity")}
    meta = {"source": REPO, "commit": COMMIT, "licence": "MIT"}
    (OUT / "equipment.json").write_text(json.dumps({**meta, "equipment": equipment, "blacksmith": blacksmith}, indent=1, sort_keys=True), encoding="utf-8")
    (OUT / "magic_items.json").write_text(json.dumps({**meta, "items": magic}, indent=1, sort_keys=True), encoding="utf-8")
    print(len(equipment), "equipment,", len(blacksmith), "blacksmith levels,", len(magic), "magic items")


if __name__ == "__main__":
    main()
