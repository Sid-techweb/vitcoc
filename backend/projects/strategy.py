"""Attack-style selection from the player's OWN roster and the confirmed enemy map. Pure Python, no model.

The styles are families of troops, not fixed unit lists, so any Town Hall's roster maps onto them. A style is only
offered if the roster can field its core units. The score is the share of the army's housing space that the style
uses, adjusted by what the confirmed map shows (counts and spread of air defences, splash defences, Scattershots,
Infernos). It never adds a troop or spell the player did not bring, and every adjustment says why.
"""
from __future__ import annotations

import math
from itertools import combinations

from ..rules import catalog
from .army import Army

# style id -> (name, core unit ids, support unit ids, helpful spell ids, one-sentence idea)
STYLES: dict[str, dict] = {
    "air": {
        "name": "Air attack",
        "core": {"dragon", "baby-dragon", "electro-dragon", "dragon-rider", "balloon", "lava-hound", "minion"},
        "support": {"healer", "valkyrie", "wizard", "witch", "bowler"},
        "spells": {"rage-spell", "freeze-spell", "haste-spell", "lightning-spell", "earthquake-spell", "invisibility-spell"},
        "idea": "Fly over walls and take the Air Defenses first; a Freeze or Rage covers the push.",
    },
    "ground-smash": {
        "name": "Ground smash",
        "core": {"giant", "golem", "pekka", "electro-titan", "yeti", "ice-golem", "meteor-golem", "furnace"},
        "support": {"wizard", "archer", "healer", "wall-breaker", "witch", "valkyrie", "bowler", "headhunter"},
        "spells": {"rage-spell", "healing-spell", "freeze-spell", "jump-spell"},
        "idea": "Tanks soak the defences while Wall Breakers open compartments and support clears behind them.",
    },
    "ground-jump": {
        "name": "Jumpers and miners",
        "core": {"hog-rider", "miner", "root-rider", "thrower"},
        "support": {"wizard", "healer", "valkyrie", "wall-breaker", "druid", "headhunter"},
        "spells": {"healing-spell", "rage-spell", "freeze-spell", "haste-spell", "jump-spell"},
        "idea": "Skip the walls and run straight at the defences; heal through the clusters.",
    },
    "swarm": {
        "name": "Swarm",
        "core": {"barbarian", "archer", "goblin", "wall-breaker", "minion", "bat-spell", "skeleton-spell"},
        "support": {"healer", "wizard", "valkyrie", "giant"},
        "spells": {"rage-spell", "healing-spell", "freeze-spell", "poison-spell"},
        "idea": "Many cheap units spread the defences' fire. Best against bases that are open at the edge.",
    },
}


def _dist_spread(points: list[tuple[float, float]]) -> float:
    pairs = list(combinations(points, 2))
    return sum(math.dist(a, b) for a, b in pairs) / len(pairs) if pairs else 0.0


def _centre(box) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def map_facts(markers: list[dict]) -> dict:
    by: dict[str, list[tuple[float, float]]] = {}
    for m in markers:
        by.setdefault(m["type"], []).append(_centre(m["box"]))
    return {
        "air_defense": len(by.get("air_defense", [])),
        "air_spread": _dist_spread(by.get("air_defense", [])),
        "inferno": len(by.get("inferno_tower", [])),
        "scattershot": len(by.get("scattershot", [])),
        "has_town_hall": bool(by.get("town_hall")),
        "has_clan_castle": bool(by.get("clan_castle")),
    }


def rank(army: Army, markers: list[dict], enemy_th: int | None = None, unavailable_heroes: set[str] | None = None) -> dict:
    """Rank the styles this roster can field against this map. Returns {recommended, options, notes}."""
    th = catalog(army.town_hall)
    names = {u["id"]: u["name"] for u in th["troops"] + th["spells"]}
    housing = {u["id"]: u["housing"] for u in th["troops"]}
    brought: dict[str, int] = {}
    for s in army.troops:
        brought[s.id] = brought.get(s.id, 0) + s.count
    for s in army.cc_troops:
        brought[s.id] = brought.get(s.id, 0) + s.count
    spells = {s.id for s in army.spells} | {s.id for s in army.cc_spells}
    total = sum(n * housing.get(i, 0) for i, n in brought.items()) or 1
    facts = map_facts(markers)
    options = []
    for sid, st in STYLES.items():
        core = {i: n for i, n in brought.items() if i in st["core"]}
        if not core:
            continue
        core_space = sum(n * housing.get(i, 0) for i, n in core.items())
        sup = [i for i in brought if i in st["support"]]
        sp = sorted(spells & st["spells"])
        score = round(100 * core_space / total) + 4 * min(len(sup), 3) + 3 * min(len(sp), 3)
        fits, concerns = [], []
        if sid == "air":
            if facts["air_defense"] >= 4 and facts["air_spread"] < 0.18:
                concerns.append(f"{facts['air_defense']} Air Defenses sit close together; one pass may not clear them.")
                score -= 8
            elif facts["air_defense"] and facts["air_spread"] >= 0.18:
                fits.append("Air Defenses are spread out, so each is a separate target but none covers the others.")
            if facts["scattershot"] or facts["inferno"]:
                concerns.append("Scattershots or Inferno Towers punish a slow air push; plan a Freeze there.")
                score -= 4 * min(facts["scattershot"] + facts["inferno"], 3)
            if "freeze-spell" in spells:
                fits.append("You brought a Freeze Spell for the Inferno or Scattershot.")
        else:
            if facts["scattershot"]:
                concerns.append("Scattershots splash ground swarms; keep the funnel away from them.")
                score -= 3 * min(facts["scattershot"], 3)
            if sid in ("ground-smash", "ground-jump") and "healing-spell" in spells:
                fits.append("Healing Spells keep your tanks alive through splash.")
            if sid == "swarm" and enemy_th and enemy_th > army.town_hall + 2:
                concerns.append("The enemy is much higher level; swarms melt against splash.")
                score -= 10
        if unavailable_heroes:
            concerns.append("Unavailable heroes are left out: " + ", ".join(sorted(unavailable_heroes)) + ".")
        options.append({
            "id": sid, "name": st["name"], "score": max(score, 1), "idea": st["idea"], "fits": fits, "concerns": concerns,
            "uses": sorted({names.get(i, i) for i in list(core) + sup + sp}),
            "core": sorted(names.get(i, i) for i in core),
            "housing_share": round(100 * core_space / total),
        })
    options.sort(key=lambda o: (-o["score"], o["id"]))
    notes = []
    if not options:
        notes.append("None of the usual attack styles fit this roster (no dragons, giants, jumpers or swarm troops). "
                     "The planner will still plan with exactly the units you brought.")
    if not facts["has_town_hall"]:
        notes.append("No Town Hall is marked on the enemy base yet.")
    return {"recommended": options[0]["id"] if options else None, "options": options, "notes": notes,
            "map_facts": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in facts.items()}}


def hint_for(strategy: dict, chosen: str | None) -> dict[str, str] | None:
    sid = chosen or strategy.get("recommended")
    opt = next((o for o in strategy.get("options", []) if o["id"] == sid), None)
    if not opt:
        return None
    return {"id": opt["id"], "name": opt["name"], "idea": opt["idea"], "core_units": ", ".join(opt["core"]),
            "concerns": " ".join(opt["concerns"])[:280]}
