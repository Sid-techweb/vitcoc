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
from ..rules import MAX_TH, MIN_TH, rules, town_hall, valid_th
from .village_adapter import VillagePlayer


def player_state_for_town_hall(th: int) -> VillagePlayer:
    if not valid_th(th):
        raise ValueError(f"attacker Town Hall must be between {MIN_TH} and {MAX_TH}")
    t = town_hall(th)
    troops = [u["name"] for u in t["troops"]]
    spells = [u["name"] for u in t["spells"]]
    heroes = {h["name"]: {"available": True} for h in t["heroes"]}
    troop_cap = t["army"]["army_housing"]
    spell_cap = max(t["army"]["spell_capacity_by_factory"].values(), default=0)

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
        hero_th = rules()["features"]["heroes"]["unlock_th"]
        notes.append(f"Town Hall {th} has no Hero Hall yet, so no heroes are available (they unlock at Town Hall {hero_th}).")
    if t["status"] != "verified":
        notes.append(f"Town Hall {th} data is provisional: {t['gaps'][0]}")
    return VillagePlayer(player=player, notes=notes)
