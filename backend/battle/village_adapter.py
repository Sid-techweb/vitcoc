"""Convert a Village Planner snapshot into Battle's PlayerState (explicit adapter between the two contracts).

Input is the plain dict of `backend.village.schemas.VillageSnapshot` (so this module does not import the Village
code). Rules:
- Only facts in the snapshot count. Suggested upgrades (planner jobs) are never an input, so they can never mark a
  hero unavailable. A hero is unavailable only when the player marked it unavailable (`marked_unavailable`) or the
  snapshot shows an upgrade still running at snapshot time (`upgrading_until` after `taken_at`).
- Troop and spell capacity come from Army Camp / Spell Factory levels in the pinned game data (v0.19.1). If the
  snapshot has none of those buildings, the caller must supply the number; otherwise `PlayerStateIncomplete` lists
  what is missing. Nothing is guessed.
- Unlocked units are the troops/spells present in `research`. Units the pinned housing data does not cover (siege
  machines, pets) are listed in `notes`, not silently dropped.
"""
from __future__ import annotations

import json
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

from .schemas import PlayerState

_BATTLE_DATA = Path(__file__).resolve().parent / "data"
_VILLAGE_DATA = Path(__file__).resolve().parents[1] / "village" / "data" / "upgrades.json"
_SOURCE = {"export": "village_export", "screenshot": "screenshot", "manual": "manual", "sample": "sample"}


class PlayerStateIncomplete(ValueError):
    """The snapshot does not contain enough to build a battle player state."""

    def __init__(self, missing: list[str]):
        self.missing = missing
        super().__init__("cannot build battle player state, missing: " + "; ".join(missing))


class VillagePlayer(BaseModel):
    player: PlayerState
    notes: list[str]  # what was derived, what was ignored, what the player should double-check


@lru_cache(maxsize=1)
def _capacity() -> dict:
    return json.loads((_BATTLE_DATA / "capacity.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _housing() -> dict:
    return json.loads((_BATTLE_DATA / "housing.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _village_items() -> dict:
    return json.loads(_VILLAGE_DATA.read_text(encoding="utf-8"))["items"]


def _sum_capacity(buildings: list[dict], item: str, table: dict[str, int]) -> tuple[int, int]:
    """(total, count) over the snapshot's buildings of one kind; unknown levels count as 0 and are reported."""
    total = count = 0
    for b in buildings:
        if b.get("item") == item:
            count += 1
            total += int(table.get(str(b.get("level")), 0))
    return total, count


def player_state_from_village(
    snapshot: dict, *, troop_capacity: int | None = None, spell_capacity: int | None = None
) -> VillagePlayer:
    th = int(snapshot["town_hall"])
    if not 1 <= th <= 12:
        raise PlayerStateIncomplete([f"Town Hall {th} is outside the supported attacker range TH1-TH12"])
    taken_at = snapshot["taken_at"]
    taken_dt = datetime.fromisoformat(str(taken_at).replace("Z", "+00:00"))
    notes: list[str] = []
    missing: list[str] = []
    cap = _capacity()
    buildings = snapshot.get("buildings", [])

    if troop_capacity is None:
        total, n = _sum_capacity(buildings, "army-camp", cap["army_camp_housing"])
        if n == 0:
            missing.append("troop capacity: the snapshot has no Army Camps; supply troop_capacity")
        else:
            troop_capacity = total
            notes.append(f"Troop capacity {total} from {n} Army Camp(s) in the pinned game data.")
    else:
        notes.append(f"Troop capacity {troop_capacity} supplied by the player.")

    if spell_capacity is None:
        s1, n1 = _sum_capacity(buildings, "spell-factory", cap["spell_factory_capacity"])
        s2, n2 = _sum_capacity(buildings, "dark-spell-factory", cap["dark_spell_factory_capacity"])
        if n1 + n2 == 0:
            missing.append("spell capacity: the snapshot has no Spell Factory; supply spell_capacity")
        else:
            spell_capacity = s1 + s2
            notes.append(f"Spell capacity {spell_capacity} from {n1} Spell Factory and {n2} Dark Spell Factory.")
    else:
        notes.append(f"Spell capacity {spell_capacity} supplied by the player.")

    if missing:
        raise PlayerStateIncomplete(missing)

    housing, items = _housing(), _village_items()
    troops: list[str] = []
    spells: list[str] = []
    ignored: list[str] = []
    for unit_id, level in sorted(snapshot.get("research", {}).items()):
        if int(level) < 1:
            continue
        name = (items.get(unit_id) or {}).get("name")
        if name is None:
            ignored.append(unit_id)
        elif name in housing["troops"]:
            troops.append(name)
        elif name in housing["spells"]:
            spells.append(name)
        else:
            ignored.append(name)
    if ignored:
        notes.append("Not used by Battle (siege machines, pets or unknown): " + ", ".join(sorted(ignored)) + ".")
    if not troops:
        notes.append("No troops found in the snapshot's research list; unlock checks will reject every troop.")

    heroes: dict[str, dict] = {}
    for h in snapshot.get("heroes", []):
        name = (items.get(h["item"]) or {}).get("name")
        if name is None:
            notes.append(f"Hero '{h['item']}' is not in the pinned game data and was skipped.")
            continue
        until = h.get("upgrading_until")
        busy = bool(until) and datetime.fromisoformat(str(until).replace("Z", "+00:00")) > taken_dt
        if h.get("marked_unavailable"):
            heroes[name] = {"available": False, "level": h.get("level"), "unavailable_reason": "player marked unavailable"}
        elif busy:
            heroes[name] = {"available": False, "level": h.get("level"),
                            "unavailable_reason": f"upgrade in progress until {until}"}
        else:
            heroes[name] = {"available": True, "level": h.get("level")}
    if not heroes:
        notes.append("The snapshot lists no heroes; Battle will plan without any.")
    notes.append("Heroes are unavailable only if the player marked them or an upgrade is running in the snapshot; "
                 "suggested upgrades never change availability.")
    if snapshot.get("sample"):
        notes.append("Sample data: this is not a real account.")

    player = PlayerState.model_validate(
        {
            "attacker_town_hall": th,
            "source": _SOURCE.get(snapshot.get("source", "manual"), "manual"),
            "snapshot_at": taken_at if isinstance(taken_at, str) else taken_dt.isoformat(),
            "is_sample_data": bool(snapshot.get("sample", False)),
            "troop_capacity": troop_capacity,
            "spell_capacity": spell_capacity,
            "unlocked_troops": troops,
            "unlocked_spells": spells,
            "heroes": heroes,
        }
    )
    return VillagePlayer(player=player, notes=notes)
