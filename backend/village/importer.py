"""In-game village export (Settings -> More Settings -> Data Export) -> VillageSnapshot.

Export shape (no coordinates): {"tag", "timestamp" (unix s), "buildings"|"units"|"spells"|"siege_machines"|
"heroes": [{"data": <dataId>, "lvl": <level>, "cnt"?: <count>, "timer"?: <seconds left>}], ...}.
`timer` on an entry means it is upgrading right now; `lvl` is the level before that upgrade finishes.

The export has no resource balances, so those are always entered by the player (listed in manual_fields).
Unknown dataIds are reported, never guessed. The player's personal export must not be committed to Git.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from . import gamedata
from .schemas import Builder, BuildingState, HeroState, LabState, Resources, VillageSnapshot

TOWN_HALL_DATA_ID = 1000001  # Town Hall; not in the pinned data files (standard game id)
BUILDERS_HUT = "builders-hut"
LAB = "laboratory"
HERO_HALL = "hero-hall"
SECTIONS = ("buildings", "units", "spells", "siege_machines", "heroes", "pets")  # pets: reported only


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    export: dict[str, Any]
    resources: Resources = Field(description="from the game screen; the export does not contain balances")
    taken_at: Optional[AwareDatetime] = Field(
        default=None, description="override; default = export timestamp (UTC)")
    source: str = Field(default="export", pattern="^(export|sample)$")
    army_focus: list[str] = Field(default_factory=list)
    builders: Optional[int] = Field(default=None, ge=1, le=8, description="override the Builder's Hut count")


class ImportResult(BaseModel):
    snapshot: VillageSnapshot
    unmapped: list[dict]
    notes: list[str]


def _by_data_id() -> dict[int, str]:
    return {it["data_id"]: key for key, it in gamedata.load()["items"].items() if it.get("data_id")}


def sample_resources() -> dict:
    path = Path(__file__).resolve().parent / "fixtures" / "snapshot_th12_sample.json"
    return json.loads(path.read_text(encoding="utf-8"))["resources"]


def from_export(req: ImportRequest) -> ImportResult:
    ex = req.export
    if req.source == "export" and req.resources.model_dump() == sample_resources():
        raise ValueError("these are the sample village's balances; enter your own current Gold, Elixir "
                         "and Dark Elixir before importing a real village")
    ids = _by_data_id()
    if req.taken_at is not None:
        taken_at = req.taken_at
    elif isinstance(ex.get("timestamp"), (int, float)):
        taken_at = datetime.fromtimestamp(ex["timestamp"], tz=timezone.utc)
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
    lab_busy: Optional[tuple[datetime, str]] = None
    research: dict[str, int] = {}
    heroes: list[HeroState] = []
    counters: dict[str, int] = {}

    for section in SECTIONS:
        for e in ex.get(section, []) or []:
            did, lvl, cnt, timer = e.get("data"), e.get("lvl"), int(e.get("cnt", 1) or 1), e.get("timer")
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

    if town_hall is None:
        raise ValueError("export has no Town Hall entry (data 1000001)")
    if town_hall > 12:
        raise ValueError(f"Town Hall {town_hall} is outside the supported TH1-12 range")
    if lab_level is None:
        raise ValueError("export has no Laboratory entry")
    n_builders = req.builders or hut_count
    if n_builders == 0:
        raise ValueError("no Builder's Huts in the export; send 'builders'")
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
        manual_fields=["resources"] + (["builders"] if req.builders else []),
    )
    return ImportResult(snapshot=snap, unmapped=unmapped, notes=notes)
