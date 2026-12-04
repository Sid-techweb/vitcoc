"""Build backend/rules/rules.json (the one source of game rules for Town Hall 1-19) from a pinned data checkout.

    git clone https://github.com/chiefpansancolt/clash-of-clans-data <dir> && git -C <dir> checkout <DATA_COMMIT>
    python backend/rules/tools/build_rules.py <dir>

Source (MIT): chiefpansancolt/clash-of-clans-data v0.19.1, data/home/**. It covers Town Hall 1-18.
Town Hall 19 (released 2026-11-16) is NOT in any machine-readable source we could verify, so TH19 is emitted as
`status: "provisional"`: the TH18 rules plus only the changes that several independent guides agree on
(PROVISIONAL_TH19 below), with everything else listed under `gaps`. Nothing is guessed silently.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

DATA_REPO = "chiefpansancolt/clash-of-clans-data"
DATA_VERSION = "0.19.1"
DATA_COMMIT = "7afaa0375e5865c04021836a3a4192ffcfea092d"
RULES_VERSION = "2026-12-05.1"
MIN_TH, VERIFIED_TH, MAX_TH = 1, 18, 19

OUT = Path(__file__).resolve().parents[1] / "rules.json"
FRONT_OUT = Path(__file__).resolve().parents[3] / "frontend" / "src" / "data" / "rules.json"
ASSETS = Path(__file__).resolve().parents[3] / "frontend" / "public" / "game-assets"

# Changes for TH19 that independent secondary sources agree on (no machine-readable data exists yet).
PROVISIONAL_TH19 = {
    "source": "secondary guides, 2026-11 (sportsdunia, clashma, cocwiki, theclick); NOT Supercell data",
    "building_counts": {"air-defense": 5, "spring-trap": 10},
    "walls": 350,
    "hero_caps": {"barbarian-king": 115, "archer-queen": 115, "minion-prince": 100, "grand-warden": 90,
                  "royal-champion": 60, "dragon-duke": 30},
    "gaps": [
        "Spiky Tower and Firecracker Tower (new defenses, 2 each) are not placed: footprints and levels unverified.",
        "Town Hall 19 building levels beyond Town Hall 18 (Air Defense 17, X-Bow 14 ...) are not in the level tables.",
        "Troop, spell and siege level caps for Town Hall 19 (Heroic Spell unlock, new levels) are not in the tables.",
        "Guardian Shrine and Town Hall defender troops are not modelled.",
    ],
}

HERO_KEYS = {"barbarian-king": "barbarianKing", "archer-queen": "archerQueen", "grand-warden": "grandWarden",
             "royal-champion": "royalChampion", "minion-prince": "minionPrince", "dragon-duke": "dragonDuke"}
GROUPS = {  # folder -> group label used by the base generator
    "defenses": "defence", "army-buildings": "army", "resource-buildings": "resource", "traps": "trap",
}
SKIP = {"crafting-station", "hero-banner", "helper-hut"}  # not placed on the base grid in this model


def load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def size(s: str) -> list[int]:
    w, h = re.match(r"(\d+)x(\d+)", s).groups()
    return [int(w), int(h)]


def th_levels(levels: list[dict], th: int, key: str = "townHallRequired") -> list[dict]:
    return [r for r in levels if r.get(key, 0) <= th]


def count_at(item: dict, th: int) -> int:
    rows = {r["townHallLevel"]: r["count"] for r in item.get("availablePerTownHall", [])}
    n = rows.get(th, 0)
    if not any(r.get("townHallRequired", 0) <= th for r in item["levels"]):
        return 0
    return int(n)


def sprite(group_dir: str, bid: str, level: int) -> str | None:
    for lv in range(level, 0, -1):
        if (ASSETS / "building" / bid / f"{lv}.png").is_file():
            return f"/game-assets/building/{bid}/{lv}.png"
    return None


def build(root: Path) -> dict:
    home = root / "data" / "home"
    folder = lambda n: sorted((home / n).glob("*.json"))  # noqa: E731

    # ---- buildings (defences, army, resource, traps, town hall, walls)
    items: dict[str, dict] = {}
    for fld, grp in GROUPS.items():
        for f in folder(fld):
            d = load(f)
            if d["id"] in SKIP or "size" not in d or "availablePerTownHall" not in d:
                continue
            items[d["id"]] = {**d, "_group": grp}
    th_file = load(home / "town-hall" / "town-hall.json")
    items["town-hall"] = {**th_file, "_group": "core", "availablePerTownHall": [{"townHallLevel": i, "count": 1} for i in range(1, 19)]}
    wall = load(home / "walls" / "wall.json")
    items["wall"] = {**wall, "_group": "wall"}
    hall = items["hero-hall"]

    heroes_src = {f.stem: load(f) for f in folder("heroes")}
    troops_src = {f.stem: load(f) for f in folder("troops")}
    spells_src = {f.stem: load(f) for f in folder("spells")}
    siege_src = {f.stem: load(f) for f in folder("siege-machines")}

    def max_level(item: dict, th: int) -> int:
        return max([0] + [r["level"] for r in item["levels"] if r.get("townHallRequired", 0) <= th])

    def building_th_for_level(item: dict) -> dict[str, int]:
        return {str(r["level"]): r.get("townHallRequired", 1) for r in item["levels"]}

    prereq = {bid: building_th_for_level(it) for bid, it in items.items() if bid not in ("town-hall",)}
    prereq["town-hall"] = {str(r["level"]): r["level"] for r in th_file["levels"]}

    def unit_block(src: dict, kind: str, th: int, cc_lab_cap: int = 0) -> list[dict]:
        out = []
        for uid, u in src.items():
            rows = [r for r in u["levels"] if r.get("townHallRequired", 99) <= th]
            if not rows:
                continue
            levels = [{"level": r["level"], "lab": r.get("laboratoryRequired", 0), "th": r["townHallRequired"]} for r in rows]
            base = {"id": uid, "name": u["name"], "housing": u["housingSpace"], "levels": levels,
                    "max_level": levels[-1]["level"], "unlock_th": min(r["townHallRequired"] for r in u["levels"]),
                    "icon": f"/game-assets/{'troop' if kind != 'spell' else 'spell'}/{uid}.png"}
            if kind == "troop":
                dark = u["troopType"] == "dark"
                # Donated troops follow the Clan Castle's lab cap, not the attacker's own lab, so use every level of the unit.
                cc_levels = [r["level"] for r in u["levels"] if r.get("laboratoryRequired", 0) <= cc_lab_cap]
                base.update(dark=dark, barracks_required=u.get("barrackLevelRequired", 1), cc_max_level=max(cc_levels or [1]))
            elif kind == "spell":
                base.update(dark=u["spellType"] == "dark", factory_required=u.get("spellFactoryLevelRequired", 1))
            else:
                base.update(workshop_required=u.get("workshopLevelRequired", 1), siege=True)
            out.append(base)
        return sorted(out, key=lambda x: x["name"])

    def hero_block(th: int) -> list[dict]:
        lvl = max_level(hall, th)
        row = next((r for r in hall["levels"] if r["level"] == lvl), None)
        out = []
        for hid, key in HERO_KEYS.items():
            h = heroes_src.get(hid)
            cap = (row or {}).get("heroLevelCaps", {}).get(key, 0)
            if not h or not cap:
                continue
            first_hall = next(r["level"] for r in hall["levels"] if r["heroLevelCaps"].get(key, 0) > 0)
            out.append({"id": hid, "name": h["name"], "max_level": int(cap), "icon": f"/game-assets/hero/{hid}.png",
                        "hero_hall_required": first_hall,
                        "unlock_th": next(r["townHallRequired"] for r in hall["levels"] if r["level"] == first_hall)})
        return out

    sf, dsf, cc, lab, wk, bs = (items[k] for k in ("spell-factory", "dark-spell-factory", "clan-castle", "laboratory", "workshop", "blacksmith"))

    def army_block(th: int) -> dict:
        camps = count_at(items["army-camp"], th)
        camp_levels = {str(r["level"]): r["housingSpace"] for r in th_levels(items["army-camp"]["levels"], th)}
        sf_levels = {str(r["level"]): r["spellStorageCapacity"] for r in th_levels(sf["levels"], th)} if count_at(sf, th) else {}
        dsf_cap = max([r["spellStorageCapacity"] for r in th_levels(dsf["levels"], th)] or [0]) if count_at(dsf, th) else 0
        cc_rows = th_levels(cc["levels"], th)
        cc_top = cc_rows[-1] if cc_rows else None
        hall_lvl = max_level(hall, th)
        hall_row = next((r for r in hall["levels"] if r["level"] == hall_lvl), None)
        return {
            "camps": camps,
            "camp_capacity_by_level": camp_levels,
            "army_housing": camps * max(camp_levels.values(), default=0),
            "barracks_max": max(1, max_level(items["barracks"], th)),
            "dark_barracks_max": max_level(items["dark-barracks"], th) if count_at(items["dark-barracks"], th) else 0,
            "laboratory_max": max_level(lab, th) if count_at(lab, th) else 0,
            "spell_factory_max": max(map(int, sf_levels), default=0),
            "dark_spell_factory_max": max_level(dsf, th) if count_at(dsf, th) else 0,
            "spell_capacity_by_factory": {lv: c + dsf_cap for lv, c in sf_levels.items()},
            "workshop_max": max_level(wk, th) if count_at(wk, th) else 0,
            "siege_capacity": max([r["siegeMachineCapacity"] for r in th_levels(wk["levels"], th)] or [0]) if count_at(wk, th) else 0,
            "cc_level_max": cc_top["level"] if cc_top else 0,
            "cc_troop_capacity": cc_top["troopCapacity"] if cc_top else 0,
            "cc_spell_capacity": cc_top["spellCapacity"] if cc_top else 0,
            "cc_siege_capacity": cc_top["siegeMachineCapacity"] if cc_top else 0,
            "cc_lab_cap": cc_top["labLevelCap"] if cc_top else 0,
            "hero_hall_max": hall_lvl,
            "hero_slots": hall_row["heroSlots"] if hall_row else 0,
            "blacksmith_max": max_level(bs, th) if count_at(bs, th) else 0,
        }

    def buildings_block(th: int) -> list[dict]:
        out = []
        for bid, it in items.items():
            n = count_at(it, th)
            if not n:
                continue
            lvl = th if bid == "town-hall" else max_level(it, th)
            out.append({"id": bid, "name": it["name"], "group": it["_group"], "footprint": size(it["size"]),
                        "count": n, "max_level": lvl, "sprite": sprite(it["_group"], bid, lvl),
                        "unlock_th": min(r.get("townHallRequired", 1) for r in it["levels"]) if bid != "town-hall" else 1})
        order = {"core": 0, "defence": 1, "army": 2, "resource": 3, "trap": 4, "wall": 5}
        return sorted(out, key=lambda b: (order[b["group"]], b["id"]))

    th_rows = {r["level"]: r for r in th_file["levels"]}
    town_halls: dict[str, dict] = {}
    for th in range(MIN_TH, VERIFIED_TH + 1):
        wl = max_level(items["wall"], th)
        town_halls[str(th)] = {
            "town_hall": th, "status": "verified",
            "army": army_block(th),
            "troops": unit_block(troops_src, "troop", th, army_block(th)["cc_lab_cap"]), "spells": unit_block(spells_src, "spell", th),
            "sieges": unit_block(siege_src, "siege", th), "heroes": hero_block(th),
            "buildings": buildings_block(th),
            "walls": {"count": count_at(items["wall"], th), "max_level": wl},
            "limits": {"max_buildings": th_rows[th]["maxBuildings"], "max_traps": th_rows[th]["maxTraps"],
                       "storage": th_rows[th]["storageCapacity"]},
            "gaps": [],
        }
    # ---- Town Hall 19: provisional
    p = json.loads(json.dumps(town_halls["18"]))
    p.update(town_hall=19, status="provisional", gaps=PROVISIONAL_TH19["gaps"], provisional_source=PROVISIONAL_TH19["source"])
    for b in p["buildings"]:
        if b["id"] in PROVISIONAL_TH19["building_counts"]:
            b["count"] = PROVISIONAL_TH19["building_counts"][b["id"]]
    p["walls"]["count"] = PROVISIONAL_TH19["walls"]
    for b in p["buildings"]:
        if b["id"] == "wall":
            b["count"] = PROVISIONAL_TH19["walls"]
    for h in p["heroes"]:
        h["max_level"] = PROVISIONAL_TH19["hero_caps"].get(h["id"], h["max_level"])
    town_halls["19"] = p

    # ---- features: what unlocks them (so a locked screen can say "unlocks at Town Hall N")
    def first_th(pred) -> int:
        return next(t for t in range(1, MAX_TH + 1) if pred(town_halls[str(t)]))

    features = {
        "army_camps": {"name": "Army Camps", "unlock_th": 1},
        "laboratory": {"name": "Laboratory (troop and spell research)", "unlock_th": first_th(lambda t: t["army"]["laboratory_max"] > 0)},
        "spell_factory": {"name": "Spell Factory", "unlock_th": first_th(lambda t: t["army"]["spell_factory_max"] > 0)},
        "dark_barracks": {"name": "Dark Barracks and dark troops", "unlock_th": first_th(lambda t: t["army"]["dark_barracks_max"] > 0)},
        "clan_castle": {"name": "Clan Castle", "unlock_th": first_th(lambda t: t["army"]["cc_level_max"] > 0)},
        "heroes": {"name": "Hero Hall and heroes", "unlock_th": first_th(lambda t: bool(t["heroes"]))},
        "siege_workshop": {"name": "Workshop and siege machines", "unlock_th": first_th(lambda t: t["army"]["workshop_max"] > 0)},
        "blacksmith": {"name": "Blacksmith and hero equipment", "unlock_th": first_th(lambda t: t["army"]["blacksmith_max"] > 0)},
        "walls": {"name": "Walls", "unlock_th": first_th(lambda t: t["walls"]["count"] > 0)},
    }
    # ---- what each Town Hall newly unlocks (units, heroes, buildings)
    for th in range(MIN_TH, MAX_TH + 1):
        t = town_halls[str(th)]
        t["unlocks"] = {
            "troops": [u["name"] for u in t["troops"] if u["unlock_th"] == th],
            "spells": [u["name"] for u in t["spells"] if u["unlock_th"] == th],
            "sieges": [u["name"] for u in t["sieges"] if u["unlock_th"] == th],
            "heroes": [h["name"] for h in t["heroes"] if h["unlock_th"] == th],
            "buildings": [b["name"] for b in t["buildings"] if b["unlock_th"] == th],
            "features": [k for k, f in features.items() if f["unlock_th"] == th],
        }
    return {
        "schema": 1, "rules_version": RULES_VERSION, "min_th": MIN_TH, "max_th": MAX_TH, "verified_th": VERIFIED_TH,
        "sources": [{"repo": DATA_REPO, "version": DATA_VERSION, "commit": DATA_COMMIT, "licence": "MIT",
                     "covers": f"Town Hall {MIN_TH}-{VERIFIED_TH}", "released": "2026-11-05"},
                    {"name": "Town Hall 19 secondary guides", "covers": "Town Hall 19 (provisional only)", "verified": False}],
        "grid": {"size": 44, "buildable_lo": 2, "buildable_hi": 42},
        "features": features,
        "prerequisites": prereq,  # building id -> level -> Town Hall required
        "town_halls": town_halls,
    }


def main(argv: list[str]) -> None:
    root = Path(argv[1])
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != DATA_COMMIT:
        sys.exit(f"Data checkout is at {head or 'unknown'}, expected the pinned commit {DATA_COMMIT}.")
    data = build(root)
    text = json.dumps(data, separators=(",", ":"), sort_keys=True)
    OUT.write_text(text, encoding="utf-8")
    FRONT_OUT.parent.mkdir(parents=True, exist_ok=True)
    FRONT_OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT} ({len(text) // 1024} KB) and {FRONT_OUT}")


if __name__ == "__main__":
    main(sys.argv)
