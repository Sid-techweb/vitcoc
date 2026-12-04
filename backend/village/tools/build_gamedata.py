"""Build backend/village/data/upgrades.json from a pinned chiefpansancolt/clash-of-clans-data commit.

    python backend/village/tools/build_gamedata.py <dir of downloaded files named <folder>_<id>.json>

Source (MIT): https://github.com/chiefpansancolt/clash-of-clans-data at DATA_COMMIT, data/home/<folder>/<id>.json
Only regular levels are kept (supercharge rows restart at level 1 and are dropped). Times are seconds.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

DATA_REPO = "chiefpansancolt/clash-of-clans-data"
DATA_COMMIT = "7afaa0375e5865c04021836a3a4192ffcfea092d"
KIND = {
    "defenses": "building", "army-buildings": "building", "resource-buildings": "building",
    "troops": "research", "spells": "research", "siege-machines": "research", "heroes": "hero",
}
HERO_KEYS = {"barbarian-king": "barbarianKing", "archer-queen": "archerQueen",
             "grand-warden": "grandWarden", "royal-champion": "royalChampion",
             "minion-prince": "minionPrince", "dragon-duke": "dragonDuke"}
MAX_TH = 18  # every Town Hall the pinned data covers (TH19 is not in the data; see backend/rules)
MAX_HERO_HALL = 12


def seconds(t: dict | None) -> int:
    if not t:
        return 0
    return ((t.get("days", 0) * 24 + t.get("hours", 0)) * 60 + t.get("minutes", 0)) * 60 + t.get("seconds", 0)


def regular_levels(levels: list[dict]) -> list[dict]:
    out, last = [], 0
    for row in levels:
        if row["level"] <= last:
            break
        out.append(row)
        last = row["level"]
    return out


def convert(folder: str, d: dict) -> dict:
    kind = KIND[folder]
    rows = []
    for r in regular_levels(d["levels"]):
        if kind == "building":
            cost, res, t = r.get("buildCost", 0), r.get("buildCostResource"), r.get("buildTime")
        elif kind == "research":
            cost, res, t = r.get("researchCost", 0), r.get("researchCostResource"), r.get("researchTime")
        else:
            cost, res, t = r.get("upgradeCost", 0), r.get("upgradeCostResource"), r.get("upgradeTime")
        th = r.get("townHallRequired")
        if th is not None and th > MAX_TH:
            continue
        row = {"level": r["level"], "cost": cost, "resource": res, "seconds": seconds(t)}
        if r.get("capacity") is not None:  # resource storages: what one building of this level holds
            row["capacity"] = r["capacity"]
        if th is not None:
            row["th"] = th
        if r.get("laboratoryRequired") is not None:
            row["lab"] = r["laboratoryRequired"]
        if r.get("heroHallLevelRequired") is not None:
            row["hero_hall"] = r["heroHallLevelRequired"]
        if kind == "hero" and row["hero_hall"] > MAX_HERO_HALL:
            continue
        rows.append(row)
    item = {"name": d["name"], "kind": kind, "category": folder, "data_id": d.get("dataId"),
            "worker": "lab" if kind == "research" else "builder", "levels": rows}
    if d.get("availablePerTownHall"):
        item["count_per_th"] = {str(x["townHallLevel"]): x["count"] for x in d["availablePerTownHall"]
                                if x["townHallLevel"] <= MAX_TH}
    if d["id"] == "hero-hall":
        item["hero_caps"] = {str(r["level"]): r.get("heroLevelCaps") for r in d["levels"] if r["level"] <= MAX_HERO_HALL}
    if kind == "hero":
        item["cap_key"] = HERO_KEYS.get(d["id"])
    return item


def main(src: Path, dst: Path) -> None:
    items = {}
    for f in sorted(src.glob("*.json")):
        folder, _, _ = f.stem.partition("_")
        if folder not in KIND:
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if not d.get("levels"):
            continue
        items[d["id"]] = convert(folder, d)
    out = {"source": f"https://github.com/{DATA_REPO}", "licence": "MIT", "commit": DATA_COMMIT,
           "notes": "Regular levels only, TH<=18. seconds = build/research/upgrade time.", "items": items}
    dst.write_text(json.dumps(out, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(__file__).resolve().parents[1] / "data" / "upgrades.json")
