"""Upgrade & Economy Agent: deterministic builder and Laboratory scheduling.

Rules (all in Python, no model):
- Builders and the Laboratory are scheduled independently, each from the moment it is free.
- Only next levels allowed by Town Hall / Laboratory / Hero Hall are candidates.
- Resources are reserved across the whole schedule from the snapshot balance; no future income.
  A job the remaining balance cannot pay for is returned as `waiting`.
- A hero upgrade that would overlap the war window is never proposed.
- Every job is a preview: it changes battle availability only once the player confirms it.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from collections.abc import Iterable

from . import extras, gamedata
from .schemas import Job, Resources, Schedule, VillageSnapshot, WarWindow

KEY_DEFENSES = {"inferno-tower", "x-bow", "eagle-artillery", "air-defense", "scattershot"}
EXCLUDED_BUILDINGS = {"laboratory", "hero-hall"}  # would block research / hero caps; player decides
MAX_JOBS_PER_WORKER = 3


@dataclass
class Candidate:
    item: str
    target: str
    from_level: int
    to_level: int
    kind: str
    priority: int
    reason: str

    @property
    def row(self) -> dict:
        return gamedata.level_row(self.item, self.to_level)


def _priority(snap: VillageSnapshot, item_id: str, kind: str, category: str) -> tuple[int, str]:
    if kind == "research":
        if item_id in snap.army_focus:
            return 50, "used in your attacks"
        return 25, "offence research"
    if kind == "hero":
        return 45, "hero strength for war"
    if item_id == "army-camp":
        return 40, "more troop housing"
    if item_id in KEY_DEFENSES:
        return 35, "key defense"
    if item_id == "clan-castle":
        return 30, "bigger Clan Castle"
    if category == "defenses":
        return 20, "defense"
    return 15, "army building"


def candidates(snap: VillageSnapshot, exclude_targets: Iterable[str] = ()) -> list[Candidate]:
    exclude = set(exclude_targets)
    busy = {b.busy_with for b in snap.builders if b.busy_with} | ({snap.lab.busy_with} if snap.lab.busy_with else set())
    out: list[Candidate] = []

    def add(item_id: str, target: str, level: int) -> None:
        if target in exclude or target in busy or item_id in busy:
            return
        it = gamedata.item(item_id)
        if it is None or gamedata.requirement_error(item_id, level + 1, snap):
            return
        pr, why = _priority(snap, item_id, it["kind"], it["category"])
        out.append(Candidate(item_id, target, level, level + 1, it["kind"], pr, why))

    for b in snap.buildings:
        if b.item not in EXCLUDED_BUILDINGS:
            add(b.item, b.id, b.level)
    for unit, level in snap.research.items():
        add(unit, unit, level)
    for h in snap.heroes:
        if h.upgrading_until is None or h.upgrading_until <= snap.taken_at:
            add(h.item, h.item, h.level)
    out.sort(key=lambda c: (-c.priority, c.row["seconds"], c.target))
    return out


def _overlaps(start: datetime, finish: datetime, war: WarWindow) -> bool:
    return start < war.end and finish > war.start


def plan(
    snap: VillageSnapshot, war: WarWindow, horizon_hours: int = 72, exclude_targets: Iterable[str] = ()
) -> Schedule:
    now = snap.taken_at
    horizon_end = now + timedelta(hours=horizon_hours)
    balance = {"Gold": snap.resources.gold, "Elixir": snap.resources.elixir, "Dark Elixir": snap.resources.dark_elixir}
    pool = candidates(snap, exclude_targets)
    storage = gamedata.storage_capacity(snap)
    used: set[str] = set()
    jobs: list[Job] = []
    waiting_for: set[str] = set()  # worker types that already have a waiting job

    workers: list[tuple[datetime, str, str]] = [
        (max(now, b.busy_until or now), b.id, "builder") for b in snap.builders
    ] + [(max(now, snap.lab.busy_until or now), "Laboratory", "lab")]
    counts = {w[1]: 0 for w in workers}

    while workers:
        workers.sort(key=lambda w: (w[0], w[1]))
        free_at, name, wtype = workers.pop(0)
        if free_at >= horizon_end or counts[name] >= MAX_JOBS_PER_WORKER:
            continue
        chosen: Candidate | None = None
        unaffordable: Candidate | None = None
        for c in pool:
            if c.target in used or gamedata.item(c.item)["worker"] != wtype:
                continue
            row = c.row
            finish = free_at + timedelta(seconds=row["seconds"])
            if c.kind == "hero" and _overlaps(free_at, finish, war):
                continue
            if row["cost"] > storage.get(row["resource"], 10**12):
                continue  # could never be saved up for: skipped, not "waiting for income"
            if balance[row["resource"]] >= row["cost"]:
                chosen = c
                break
            if unaffordable is None:
                unaffordable = c
        if chosen is None:
            if unaffordable is not None and wtype not in waiting_for:
                row = unaffordable.row
                short = row["cost"] - balance[row["resource"]]
                jobs.append(_job(unaffordable, None, None, None, "waiting",
                                 f"{unaffordable.reason}; needs {short:,} more {row['resource']} "
                                 f"(no future income assumed)"))
                used.add(unaffordable.target)
                waiting_for.add(wtype)
            continue
        row = chosen.row
        finish = free_at + timedelta(seconds=row["seconds"])
        balance[row["resource"]] -= row["cost"]
        used.add(chosen.target)
        counts[name] += 1
        when = "now" if free_at == now else f"when {name} is free"
        jobs.append(_job(chosen, name, free_at, finish, "scheduled", f"{chosen.reason}; starts {when}"))
        workers.append((finish, name, wtype))

    jobs.sort(key=lambda j: (j.status != "scheduled", j.start or horizon_end, j.id))
    eq, ore_left, eq_notes = extras.plan_equipment(snap)
    magic, magic_notes = extras.plan_magic(snap, war)
    return Schedule(
        created_at=now,
        jobs=jobs,
        remaining=Resources(gold=balance["Gold"], elixir=balance["Elixir"], dark_elixir=balance["Dark Elixir"]),
        equipment=eq,
        ore_remaining=ore_left,
        magic_items=magic,
        assumptions=eq_notes + magic_notes + [
            "No future income: every job is paid from the snapshot balance.",
            "Laboratory and Hero Hall upgrades are left to the player.",
            "Upgrades that cost more than your storages can hold are skipped.",
            f"Hero upgrades overlapping the war window ({war.start.isoformat()} to {war.end.isoformat()}) "
            "are never proposed.",
            f"Game data: {gamedata.source()}.",
        ] + (["Snapshot is sample data."] if snap.sample or snap.source == "sample" else []),
    )


def _job(c: Candidate, worker, start, finish, status, reason) -> Job:
    row = c.row
    it = gamedata.item(c.item)
    return Job(
        id=f"{c.target}->{c.to_level}",
        name=f"{it['name']} {c.from_level} -> {c.to_level}",
        item=c.item,
        target=c.target,
        from_level=c.from_level,
        to_level=c.to_level,
        kind=c.kind,
        worker=worker,
        resource=row["resource"],
        cost=row["cost"],
        start=start,
        finish=finish,
        status=status,
        priority=c.priority,
        reason=reason,
    )
