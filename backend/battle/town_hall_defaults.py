"""Default attacker state for a Town Hall level, built only from the pinned game data (v0.19.1).

Used when the player has no village import: pick your Town Hall and Battle plans with what that Town Hall can
actually field. Everything here is an ASSUMPTION about a typical village, never a real account:
- troops and spells: every unit whose level-1 `townHallRequired` (pinned repo) is at or below the Town Hall;
- heroes: those the Hero Hall level available at that Town Hall allows (no Hero Hall before TH7);
- capacity: the number of Army Camps / Spell Factories allowed at that Town Hall, at the highest level that Town
  Hall allows (so a village that has not upgraded its camps will have less).
Siege machines and pets are not planned by Battle and are left out.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .schemas import PlayerState
from .village_adapter import VillagePlayer, _capacity, _housing, _village_items


def _best_level(th_by_level: dict[str, int], th: int) -> int | None:
    ok = [int(lv) for lv, req in th_by_level.items() if req <= th]
    return max(ok) if ok else None


def _building_total(count: dict[str, int], th_by_level: dict[str, int], per_level: dict[str, int], th: int) -> int:
    level = _best_level(th_by_level, th)
    return int(count.get(str(th), 0)) * int(per_level[str(level)]) if level else 0


def player_state_for_town_hall(th: int) -> VillagePlayer:
    if not 1 <= th <= 12:
        raise ValueError("attacker Town Hall must be between 1 and 12")
    cap, housing, items = _capacity(), _housing(), _village_items()

    unlock = cap["unlock_town_hall"]
    troops = [n for n, req in unlock["troops"].items() if req <= th and n in housing["troops"]]
    spells = [n for n, req in unlock["spells"].items() if req <= th and n in housing["spells"]]

    hall = items["hero-hall"]
    hall_level = max((lv["level"] for lv in hall["levels"] if lv.get("th", 99) <= th), default=0)
    heroes = {}
    for it in items.values():
        if it.get("kind") == "hero" and it["levels"] and it["levels"][0].get("hero_hall", 99) <= hall_level:
            heroes[it["name"]] = {"available": True}

    troop_cap = _building_total(cap["army_camp_count"], cap["army_camp_th"], cap["army_camp_housing"], th)
    spell_cap = (_building_total(cap["spell_factory_count"], cap["spell_factory_th"], cap["spell_factory_capacity"], th)
                 + _building_total(cap["dark_spell_factory_count"], cap["dark_spell_factory_th"],
                                   cap["dark_spell_factory_capacity"], th))

    player = PlayerState.model_validate({
        "attacker_town_hall": th,
        "source": "manual",
        "snapshot_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "is_sample_data": False,
        "troop_capacity": troop_cap,
        "spell_capacity": spell_cap,
        "unlocked_troops": sorted(troops),
        "unlocked_spells": sorted(spells),
        "heroes": heroes,
    })
    notes = [
        f"Assumed from Town Hall {th} using the pinned game data, not from your real account.",
        f"Troop capacity {troop_cap} and spell capacity {spell_cap} assume Army Camps and Spell Factories at the "
        f"highest level Town Hall {th} allows; edit them if your village is behind.",
        "Hero levels are not assumed. Mark a hero unavailable if it is upgrading or missing.",
    ]
    if not heroes:
        notes.append(f"Town Hall {th} has no Hero Hall yet, so no heroes are available.")
    return VillagePlayer(player=player, notes=notes)
