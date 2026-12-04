"""Chief Reviewer: re-derives every constraint from the ORIGINAL snapshot and the pinned game data.

It never trusts the proposer's numbers: costs, durations, levels, worker availability and the resource
ledger are all recomputed here. Blocking issues withhold approval.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from . import gamedata
from .schemas import Issue, Review, Schedule, VillageSnapshot, WarWindow

CHECKS = [
    "known item and level sequence from the snapshot",
    "Town Hall / Laboratory / Hero Hall prerequisites",
    "cost and duration recomputed from pinned game data",
    "worker exists, is free and has no overlapping jobs",
    "target not already upgrading or upgraded twice",
    "resource ledger from the snapshot balance (no income): no double spending",
    "hero upgrades do not overlap the war window",
    "equipment: owned, Blacksmith level and cap, ore cost recomputed, ore ledger from the entered balance",
    "magic items: held in the player's inventory, right target, used before the war starts",
]


def _is_sample_war(war: WarWindow) -> bool:
    fixtures = Path(__file__).resolve().parent / "fixtures"
    for name in ("war_window", "war_window_earlier"):
        w = WarWindow.model_validate_json((fixtures / f"{name}.json").read_text(encoding="utf-8"))
        if w.start == war.start and w.end == war.end:
            return True
    return False


def current_level(snap: VillageSnapshot, target: str, item_id: str) -> int | None:
    b = next((b for b in snap.buildings if b.id == target), None)
    if b is not None:
        return b.level if b.item == item_id else None
    h = next((h for h in snap.heroes if h.item == target), None)
    if h is not None:
        return h.level if h.item == item_id else None
    if target == item_id and item_id in snap.research:
        return snap.research[item_id]
    return None


def _review_equipment(snap, schedule, block, warn) -> None:
    bal = None if snap.ore is None else {"shiny": snap.ore.shiny, "glowy": snap.ore.glowy, "starry": snap.ore.starry}
    seen: set[str] = set()
    for u in schedule.equipment:
        owned = snap.equipment.get(u.equipment)
        if owned is None:
            block(u.id, "EQUIPMENT_NOT_OWNED", f"{u.equipment} is not in the player's equipment")
            continue
        if u.equipment in seen:
            block(u.id, "DUPLICATE_EQUIPMENT", f"{u.equipment} is upgraded twice")
        seen.add(u.equipment)
        if u.from_level != owned or u.to_level != owned + 1:
            block(u.id, "EQUIPMENT_LEVEL_SEQUENCE", f"{u.equipment} is level {owned}; next is {owned + 1}, not "
                                                    f"{u.from_level}->{u.to_level}")
            continue
        if (err := gamedata.equipment_error(u.equipment, u.to_level, snap)) is not None:
            block(u.id, "EQUIPMENT_PREREQUISITE", err)
            continue
        cost = gamedata.ore_cost(u.equipment, u.to_level)
        if (u.shiny, u.glowy, u.starry) != (cost["shiny"], cost["glowy"], cost["starry"]):
            block(u.id, "ORE_COST_MISMATCH", f"game data says {cost}, schedule says "
                                             f"{ {'shiny': u.shiny, 'glowy': u.glowy, 'starry': u.starry} }")
        if (over := gamedata.ore_over_capacity(snap, cost)) is not None:
            block(u.id, "ORE_EXCEEDS_CAPACITY", over)
        if bal is None:
            block(u.id, "ORE_UNKNOWN", "no ore balance was entered, so this upgrade cannot be paid for")
            continue
        for k, v in cost.items():
            bal[k] -= v
        if any(v < 0 for v in bal.values()):
            block(u.id, "DOUBLE_SPEND_ORE", f"{u.name} needs ore the entered balance no longer has "
                                            f"({', '.join(f'{k} {v:,}' for k, v in bal.items() if v < 0)} short)")
            for k, v in cost.items():
                bal[k] += v  # report each shortfall once
    if bal is not None and schedule.equipment and schedule.ore_remaining is not None:
        rep = {"shiny": schedule.ore_remaining.shiny, "glowy": schedule.ore_remaining.glowy,
               "starry": schedule.ore_remaining.starry}
        if all(v >= 0 for v in bal.values()) and rep != bal:
            warn("schedule", "ORE_LEDGER_MISMATCH", f"schedule reports {rep} ore left; recomputed {bal}")


def _review_magic(snap, war, schedule, block, warn) -> None:
    used: dict[str, int] = {}
    heroes = {h.item: h for h in snap.heroes}
    for m in schedule.magic_items:
        data = gamedata.magic_item(m.item)
        if data is None:
            block(m.id, "UNKNOWN_MAGIC_ITEM", f"'{m.item}' is not in the pinned magic item data")
            continue
        used[m.item] = used.get(m.item, 0) + 1
        if used[m.item] > snap.magic_items.get(m.item, 0):
            block(m.id, "MAGIC_ITEM_NOT_OWNED", f"{data['name']}: the schedule uses {used[m.item]} but the inventory "
                                                f"holds {snap.magic_items.get(m.item, 0)}")
        h = heroes.get(m.target)
        if h is None or data.get("effect", {}).get("appliesTo") not in ("heroes-and-pets", "any"):
            block(m.id, "MAGIC_ITEM_TARGET", f"{data['name']} cannot be used on {m.target}")
            continue
        if m.use_by < snap.taken_at or m.use_by >= war.start:
            block(m.id, "MAGIC_ITEM_TIMING", f"{data['name']} must be used after the snapshot and before the war starts "
                                             f"({war.start.isoformat()})")
        kind = data["effect"].get("type")
        if kind == "instant-complete" and not (h.upgrading_until and h.upgrading_until > snap.taken_at):
            block(m.id, "MAGIC_ITEM_NOTHING_TO_FINISH", f"{m.target} has no upgrade running for the {data['name']} to finish")
        if kind == "instant-upgrade" and (err := gamedata.requirement_error(m.target, h.level + 1, snap)):
            block(m.id, "MAGIC_ITEM_PREREQUISITE", err)
    for k, n in snap.magic_items.items():
        d = gamedata.magic_item(k)
        if d and d.get("max_capacity") and n > d["max_capacity"]:
            warn("snapshot", "MAGIC_ITEM_OVER_CAP", f"{d['name']}: {n} is more than the game lets you hold ({d['max_capacity']})")


def review(snap: VillageSnapshot, war: WarWindow, schedule: Schedule) -> Review:
    issues: list[Issue] = []

    def block(job_id, code, reason):
        issues.append(Issue(job_id=job_id, code=code, reason=reason, severity="blocking"))

    def warn(job_id, code, reason):
        issues.append(Issue(job_id=job_id, code=code, reason=reason, severity="warning"))

    builders = {b.id: b for b in snap.builders}
    busy_targets = {b.busy_with for b in snap.builders if b.busy_with}
    if snap.lab.busy_with:
        busy_targets.add(snap.lab.busy_with)
    seen_targets: dict[str, str] = {}
    scheduled = [j for j in schedule.jobs if j.status == "scheduled"]

    for j in schedule.jobs:
        it = gamedata.item(j.item)
        if it is None:
            block(j.id, "UNKNOWN_ITEM", f"'{j.item}' is not in the pinned game data")
            continue
        # level sequence from the original snapshot
        lvl = current_level(snap, j.target, j.item)
        if lvl is None:
            block(j.id, "UNKNOWN_TARGET", f"{j.target} is not in the snapshot (not owned or not unlocked)")
        elif j.from_level != lvl or j.to_level != lvl + 1:
            block(j.id, "LEVEL_SEQUENCE", f"snapshot has {j.target} at level {lvl}; next level is {lvl + 1}, "
                                          f"not {j.from_level}->{j.to_level}")
        if j.target in seen_targets:
            block(j.id, "DUPLICATE_TARGET", f"{j.target} is already upgraded by {seen_targets[j.target]}")
        seen_targets[j.target] = j.id
        if j.target in busy_targets or j.item in busy_targets:
            block(j.id, "TARGET_BUSY", f"{j.target} is already being upgraded in the snapshot")
        if (err := gamedata.requirement_error(j.item, j.to_level, snap)) is not None:
            block(j.id, "MISSING_PREREQUISITE", err)
            continue
        row = gamedata.level_row(j.item, j.to_level)
        if j.cost != row["cost"] or j.resource != row["resource"]:
            block(j.id, "COST_MISMATCH", f"game data says {row['cost']:,} {row['resource']}, "
                                         f"schedule says {j.cost:,} {j.resource}")
        if j.status != "scheduled":
            continue
        if j.finish - j.start != timedelta(seconds=row["seconds"]):
            block(j.id, "TIME_MISMATCH", f"duration should be {timedelta(seconds=row['seconds'])}, "
                                         f"schedule says {j.finish - j.start}")
        if j.start < snap.taken_at:
            block(j.id, "START_IN_PAST", f"starts before the snapshot ({snap.taken_at.isoformat()})")
        # worker
        if it["worker"] == "lab":
            if j.worker != "Laboratory":
                block(j.id, "WRONG_WORKER", "research must run in the Laboratory")
            elif snap.lab.busy_until and j.start < snap.lab.busy_until:
                block(j.id, "WORKER_BUSY", f"Laboratory is busy until {snap.lab.busy_until.isoformat()}")
        else:
            b = builders.get(j.worker or "")
            if b is None:
                block(j.id, "WRONG_WORKER", f"'{j.worker}' is not one of the village's builders")
            elif b.busy_until and j.start < b.busy_until:
                block(j.id, "WORKER_BUSY", f"{b.id} is busy until {b.busy_until.isoformat()}")
        # hero vs war
        if j.kind == "hero" and j.start < war.end and j.finish > war.start:
            block(j.id, "HERO_WAR_CONFLICT", f"{it['name']} would be upgrading during the war "
                                             f"({war.start.isoformat()} to {war.end.isoformat()})")

    # overlapping jobs on one worker
    by_worker: dict[str, list] = {}
    for j in scheduled:
        by_worker.setdefault(j.worker, []).append(j)
    for worker, js in by_worker.items():
        js.sort(key=lambda j: j.start)
        for a, b in zip(js, js[1:], strict=False):
            if b.start < a.finish:
                block(b.id, "WORKER_OVERLAP", f"{worker} is still on {a.id} until {a.finish.isoformat()}")

    # ledger: pay at start, in start order, from the snapshot balance only
    balance = {"Gold": snap.resources.gold, "Elixir": snap.resources.elixir, "Dark Elixir": snap.resources.dark_elixir}
    spent_by: dict[str, list[str]] = {k: [] for k in balance}
    for j in sorted(scheduled, key=lambda j: (j.start, j.id)):
        row = gamedata.level_row(j.item, j.to_level)
        if row is None:
            continue
        balance[row["resource"]] -= row["cost"]
        if balance[row["resource"]] < 0:
            preceding = spent_by[row["resource"]]
            earlier = ", ".join(job_id[:128] for job_id in preceding[-3:]) or "nothing else"
            if len(preceding) > 3:
                earlier += f" and {len(preceding) - 3} other jobs"
            block(j.id, "DOUBLE_SPEND", f"needs {row['cost']:,} {row['resource']} but only "
                                        f"{balance[row['resource']] + row['cost']:,} is left after {earlier}")
        spent_by[row["resource"]].append(j.id)
    reported = {"Gold": schedule.remaining.gold, "Elixir": schedule.remaining.elixir,
                "Dark Elixir": schedule.remaining.dark_elixir}
    for r, v in balance.items():
        if v >= 0 and reported[r] != v:
            warn("schedule", "LEDGER_MISMATCH", f"schedule reports {reported[r]:,} {r} left; recomputed {v:,}")

    storage = gamedata.storage_capacity(snap)
    for res, cap in storage.items():
        if cap and snap.resources.get(res) > cap:
            warn("snapshot", "BALANCE_OVER_STORAGE", f"the {res} balance {snap.resources.get(res):,} is more than your "
                 f"storages can hold ({cap:,}); check the number you entered")
    for j in scheduled:
        row = gamedata.level_row(j.item, j.to_level)
        if row and row["cost"] > storage.get(row["resource"], 10**12):
            block(j.id, "COST_EXCEEDS_STORAGE", f"costs {row['cost']:,} {row['resource']}, more than your storages "
                                                f"can hold ({storage[row['resource']]:,})")

    # heroes already upgrading (confirmed) during war
    for h in snap.heroes:
        if h.upgrading_until and h.upgrading_until > war.start:
            warn(h.item, "HERO_UNAVAILABLE", f"{h.item} is already upgrading until {h.upgrading_until.isoformat()}"
                                              " and will miss the war")
    if snap.sample or snap.source == "sample":
        warn("snapshot", "SAMPLE_DATA", "this plan uses labelled sample data, not a real village")
    elif _is_sample_war(war):
        warn("war", "SAMPLE_WAR_WINDOW", "a real village is planned against the sample war dates; "
                                         "enter your actual war start and end")
    if war.start <= snap.taken_at:
        warn("war", "WAR_ALREADY_STARTED", f"the war window starts at {war.start.isoformat()}, before the "
                                           f"snapshot ({snap.taken_at.isoformat()}); hero checks may be meaningless")

    _review_equipment(snap, schedule, block, warn)
    _review_magic(snap, war, schedule, block, warn)

    status = "rejected" if any(i.severity == "blocking" for i in issues) else "approved"
    return Review(status=status, issues=issues, checks=CHECKS)
