"""In-game village export (Settings -> More Settings -> Data Export) -> VillageSnapshot.

Export shape (no coordinates): {"tag", "timestamp" (unix s), "buildings"|"units"|"spells"|"siege_machines"|
"heroes": [{"data": <dataId>, "lvl": <level>, "cnt"?: <count>, "timer"?: <seconds left>}], ...}.
`timer` on an entry means it is upgrading right now; `lvl` is the level before that upgrade finishes.

The export has no resource balances, so those are always entered by the player (listed in manual_fields).
Unknown dataIds are reported, never guessed. The player's personal export must not be committed to Git.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from ..rules import MAX_TH, VERIFIED_TH
from . import gamedata
from .schemas import (
    Ore,
    MAX_BUILDERS, MAX_BUILDING_OBJECTS, MAX_ROSTER_ENTRIES, MIN_BUILDERS,
    Builder, BuildingState, HeroState, LabState, Resources, VillageSnapshot,
)

TOWN_HALL_DATA_ID = 1000001  # Town Hall; not in the pinned data files (standard game id)
BUILDERS_HUT = "builders-hut"
LAB = "laboratory"
HERO_HALL = "hero-hall"
SECTIONS = ("buildings", "units", "spells", "siege_machines", "heroes", "pets")  # pets: reported only

# Expansion limits. `cnt` expands into that many building objects, so counts are validated, and their total checked,
# before anything is allocated. Sizing: the pinned game data lists at most 64 buildings in a supported (TH1-18)
# village, the largest single kind is 8, and a village has 1-8 builders. The limits leave about 4x headroom, so
# every real export fits while an export that asks for millions of objects is refused with a 422.
MAX_ENTRY_COUNT = 100  # `cnt` of one entry
MAX_ENTRIES_PER_SECTION = MAX_ROSTER_ENTRIES
MAX_LEVEL = 100
MAX_TIMER_S = 10 * 365 * 24 * 3600


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    export: dict[str, Any]
    resources: Resources = Field(description="from the game screen; the export does not contain balances")
    taken_at: AwareDatetime | None = Field(
        default=None, description="override; default = export timestamp (timezone.utc)")
    source: str = Field(default="export", pattern="^(export|sample)$")
    army_focus: list[str] = Field(default_factory=list, max_length=MAX_ROSTER_ENTRIES)
    builders: int | None = Field(default=None, ge=MIN_BUILDERS, le=MAX_BUILDERS, description="override the Builder's Hut count")
    ore: Ore | None = Field(default=None, description="shiny/glowy/starry ore from the Blacksmith screen; the export has none")
    magic_items: dict[str, int] = Field(default_factory=dict, max_length=64, description="magic item id -> count in the player's inventory")


class ImportResult(BaseModel):
    snapshot: VillageSnapshot
    unmapped: list[dict]
    notes: list[str]


def _by_data_id() -> dict[int, str]:
    return {it["data_id"]: key for key, it in gamedata.load()["items"].items() if it.get("data_id")}


def _count(entry: dict, where: str) -> int:
    """`cnt` of one export entry. Omitted means one; anything else must be an integer from 1 to MAX_ENTRY_COUNT."""
    if "cnt" not in entry:
        return 1
    cnt = entry["cnt"]
    if isinstance(cnt, bool) or not isinstance(cnt, int):
        raise ValueError(f"{where}: 'cnt' must be a whole number, got {cnt!r}")
    if not 1 <= cnt <= MAX_ENTRY_COUNT:
        raise ValueError(f"{where}: 'cnt' must be between 1 and {MAX_ENTRY_COUNT}, got {cnt}")
    return cnt


def _whole(value: Any, name: str, low: int, high: int, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high or value != int(value):
        raise ValueError(f"{where}: '{name}' must be a whole number from {low} to {high}")
    return int(value)


def _validate_export(ex: dict, ids: dict[int, str]) -> None:
    """Check every count, level and timer, and the total expansion, before any object is built."""
    buildings = 0
    huts = 0
    for section in SECTIONS:
        entries = ex.get(section) or []
        if not isinstance(entries, list):
            raise ValueError(f"export section '{section}' must be a list")
        if len(entries) > MAX_ENTRIES_PER_SECTION:
            raise ValueError(f"export section '{section}' has {len(entries)} entries; the limit is {MAX_ENTRIES_PER_SECTION}")
        for n, e in enumerate(entries):
            where = f"{section}[{n}]"
            if not isinstance(e, dict):
                raise ValueError(f"{where} must be an object")
            cnt = _count(e, where)
            if e.get("lvl") is not None:
                _whole(e["lvl"], "lvl", 0, MAX_LEVEL, where)
            if e.get("timer") is not None:
                _whole(e["timer"], "timer", 0, MAX_TIMER_S, where)
            did = e.get("data")
            if did is not None and (isinstance(did, bool) or not isinstance(did, int)):
                raise ValueError(f"{where}: 'data' must be an integer building or unit ID")
            key = ids.get(did)
            if section == "buildings" and e.get("data") == TOWN_HALL_DATA_ID or key is None or section == "heroes":
                continue
            if gamedata.item(key)["kind"] == "research":
                continue
            if key == BUILDERS_HUT:
                huts += cnt
            else:
                buildings += cnt
    if buildings > MAX_BUILDING_OBJECTS:
        raise ValueError(f"export describes {buildings} buildings; the limit is {MAX_BUILDING_OBJECTS}")
    if huts > MAX_BUILDERS:
        raise ValueError(f"export has {huts} Builder's Huts; a village has {MIN_BUILDERS}-{MAX_BUILDERS} builders")


def from_export(req: ImportRequest) -> ImportResult:
    ex = req.export
    ids = _by_data_id()
    _validate_export(ex, ids)
    if req.taken_at is not None:
        taken_at = req.taken_at
    elif isinstance(ex.get("timestamp"), (int, float)) and not isinstance(ex["timestamp"], bool):
        try:
            taken_at = datetime.fromtimestamp(ex["timestamp"], tz=timezone.utc)
        except (OverflowError, OSError, ValueError) as exc:
            raise ValueError("export timestamp is outside the supported date range") from exc
    else:
        raise ValueError("export has no numeric 'timestamp'; send taken_at")
    notes: list[str] = []
    unmapped: list[dict] = []
    town_hall = None
    hero_hall = 0
    lab_level = None
    hut_count = 0
    buildings: list[BuildingState] = []
    busy_builder_jobs: list[tuple[datetime, str]] = []
    lab_busy: tuple[datetime, str] | None = None
    research: dict[str, int] = {}
    heroes: list[HeroState] = []
    counters: dict[str, int] = {}

    for section in SECTIONS:
        for e in ex.get(section, []) or []:
            did, lvl, cnt, timer = e.get("data"), e.get("lvl"), _count(e, section), e.get("timer")
            if section == "buildings" and did == TOWN_HALL_DATA_ID:
                town_hall = lvl
                if timer:
                    busy_builder_jobs.append((taken_at + timedelta(seconds=timer), "town-hall"))
                continue
            key = ids.get(did)
            if key is None or lvl is None:
                unmapped.append({"section": section, "data": did, "lvl": lvl})
                continue
            kind = gamedata.item(key)["kind"]
            if section == "heroes":
                until = taken_at + timedelta(seconds=timer) if timer else None
                heroes.append(HeroState(item=key, level=lvl, upgrading_until=until))
                if until:
                    busy_builder_jobs.append((until, key))
            elif kind == "research":
                research[key] = max(research.get(key, 0), lvl)
                if timer:
                    lab_busy = (taken_at + timedelta(seconds=timer), key)
            else:
                if key == BUILDERS_HUT:
                    hut_count += cnt
                    continue
                if key == LAB:
                    lab_level = lvl
                if key == HERO_HALL:
                    hero_hall = lvl
                for _ in range(cnt):
                    counters[key] = counters.get(key, 0) + 1
                    inst = f"{key}#{counters[key]}"
                    buildings.append(BuildingState(id=inst, item=key, level=lvl))
                    if timer:
                        busy_builder_jobs.append((taken_at + timedelta(seconds=timer), inst))

    equipment: dict[str, int] = {}
    by_eq = {e["data_id"]: k for k, e in gamedata.equipment_data()["equipment"].items() if e.get("data_id")}
    for e in ex.get("equipment", []) or []:
        key = by_eq.get(e.get("data")) if isinstance(e, dict) else None
        lvl = e.get("lvl") if isinstance(e, dict) else None
        if key is None or not isinstance(lvl, int) or isinstance(lvl, bool) or not 1 <= lvl <= MAX_LEVEL:
            unmapped.append({"section": "equipment", "data": e.get("data") if isinstance(e, dict) else None, "lvl": lvl})
        else:
            equipment[key] = lvl
    bad_magic = [k for k in req.magic_items if gamedata.magic_item(k) is None or req.magic_items[k] < 0]
    if bad_magic:
        raise ValueError("unknown magic item id(s): " + ", ".join(sorted(bad_magic)[:5]))
    if town_hall is None:
        raise ValueError("export has no Town Hall entry (data 1000001)")
    if town_hall > MAX_TH:
        raise ValueError(f"Town Hall {town_hall} is outside the supported TH1-{MAX_TH} range")
    if town_hall > VERIFIED_TH:
        notes.append(f"Town Hall {town_hall} is newer than the pinned game data (TH1-{VERIFIED_TH}): upgrade tables are "
                     f"treated as Town Hall {VERIFIED_TH} ones, so some upgrades may be missing.")
    if lab_level is None:
        raise ValueError("export has no Laboratory entry")
    n_builders = req.builders if req.builders is not None else hut_count
    if n_builders == 0:
        raise ValueError("no Builder's Huts in the export; send 'builders'")
    if not MIN_BUILDERS <= n_builders <= MAX_BUILDERS:
        raise ValueError(f"{n_builders} builders is outside the supported {MIN_BUILDERS}-{MAX_BUILDERS} range")
    if len(busy_builder_jobs) > n_builders:
        notes.append(f"{len(busy_builder_jobs)} upgrades in progress but only {n_builders} builders; "
                     "extra ones are assumed to use helpers or boosts")
    busy_builder_jobs.sort()
    builders = []
    for i in range(n_builders):
        until, what = busy_builder_jobs[i] if i < len(busy_builder_jobs) else (None, None)
        builders.append(Builder(id=f"Builder {i + 1}", busy_until=until, busy_with=what))
    if unmapped:
        notes.append(f"{len(unmapped)} export entries are not in the pinned game data and were ignored")
    snap = VillageSnapshot(
        taken_at=taken_at,
        source=req.source,
        sample=req.source == "sample",
        town_hall=town_hall,
        hero_hall=hero_hall,
        resources=req.resources,
        builders=builders,
        lab=LabState(level=lab_level, busy_until=lab_busy[0] if lab_busy else None,
                     busy_with=lab_busy[1] if lab_busy else None),
        buildings=buildings,
        research=research,
        heroes=heroes,
        army_focus=req.army_focus,
        magic_items={k: v for k, v in req.magic_items.items() if v > 0},
        ore=req.ore,
        equipment=equipment,
        manual_fields=["resources"] + (["builders"] if req.builders else []) + (["ore"] if req.ore else [])
        + (["magic_items"] if req.magic_items else []),
    )
    return ImportResult(snapshot=snap, unmapped=unmapped, notes=notes)
