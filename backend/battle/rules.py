"""Exact (non-LLM) checks for a battle plan. Everything here is deterministic Python.

The Critic model gets these results as evidence, but approval never depends on the model
overriding a Python blocker.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .schemas import (
    ConfirmedMap,
    Consumption,
    Inventory,
    Issue,
    Marker,
    MarkerType,
    Mode,
    Plan,
    PlayerState,
    Severity,
)

DATA_DIR = Path(__file__).resolve().parent / "data"

THREAT_TYPES = {MarkerType.scattershot, MarkerType.inferno_tower, MarkerType.air_defense}
# Normalized-image distance below which two defenses are treated as covering the same area.
# Heuristic: the image scale is not calibrated, so this is NOT a tile range.
OVERLAP_RADIUS = 0.12


@lru_cache(maxsize=1)
def game_data() -> dict:
    return json.loads((DATA_DIR / "housing.json").read_text())


def housing_space(kind: str, name: str) -> int | None:
    entry = game_data()[kind].get(name)
    return None if entry is None else entry["housing_space"]


def army_housing(troops: dict[str, int], spells: dict[str, int]) -> tuple[int, int]:
    t = sum(housing_space("troops", n) * c for n, c in troops.items() if housing_space("troops", n) is not None)
    s = sum(housing_space("spells", n) * c for n, c in spells.items() if housing_space("spells", n) is not None)
    return t, s


def _issue(code: str, severity: Severity, reason: str, step_id: str | None = None) -> Issue:
    return Issue(code=code, step_id=step_id, severity=severity, reason=reason, source="python")


# ----------------------------------------------------------------------- budgets


def budget_for(plan: Plan, player: PlayerState, mode: Mode) -> Inventory:
    """The inventory steps are allowed to spend.

    prep: the army the plan proposes (that army is validated against capacity/unlocks separately).
    live: the original live inventory the player reported, never the plan's own claim.
    """
    if mode == "live":
        inv = player.live_inventory or Inventory()
        return inv
    return Inventory(
        troops=dict(plan.army.troops),
        spells=dict(plan.army.spells),
        heroes=list(plan.army.heroes),
        abilities=list(plan.army.heroes),  # a deployed hero has exactly one ability use
    )


def remaining_after(budget: Inventory, spent: Consumption, previous: Inventory | None = None) -> Inventory:
    base = previous or budget
    troops = {k: v - spent.troops.get(k, 0) for k, v in base.troops.items()}
    spells = {k: v - spent.spells.get(k, 0) for k, v in base.spells.items()}
    heroes = [h for h in base.heroes if h not in spent.heroes]
    abilities = [a for a in base.abilities if a not in spent.abilities]
    return Inventory(troops=troops, spells=spells, heroes=heroes, abilities=abilities)


# ----------------------------------------------------------------------- checks


def check_army(plan: Plan, player: PlayerState, mode: Mode) -> list[Issue]:
    issues: list[Issue] = []
    army = plan.army

    for name in list(army.troops):
        if housing_space("troops", name) is None:
            issues.append(_issue("UNKNOWN_UNIT", Severity.blocker, f"'{name}' is not a known troop in the pinned game data."))
        elif name not in player.unlocked_troops:
            issues.append(_issue("NOT_UNLOCKED", Severity.blocker, f"'{name}' is not unlocked for this player."))
    for name in list(army.spells):
        if housing_space("spells", name) is None:
            issues.append(_issue("UNKNOWN_UNIT", Severity.blocker, f"'{name}' is not a known spell in the pinned game data."))
        elif name not in player.unlocked_spells:
            issues.append(_issue("NOT_UNLOCKED", Severity.blocker, f"'{name}' is not unlocked for this player."))

    known_t = {k: v for k, v in army.troops.items() if housing_space("troops", k) is not None}
    known_s = {k: v for k, v in army.spells.items() if housing_space("spells", k) is not None}
    t_used, s_used = army_housing(known_t, known_s)
    if t_used > player.troop_capacity:
        issues.append(
            _issue("OVER_TROOP_CAPACITY", Severity.blocker, f"Troops need {t_used} housing space but capacity is {player.troop_capacity}.")
        )
    if s_used > player.spell_capacity:
        issues.append(
            _issue("OVER_SPELL_CAPACITY", Severity.blocker, f"Spells need {s_used} housing space but capacity is {player.spell_capacity}.")
        )

    for hero in army.heroes:
        state = player.heroes.get(hero)
        if state is None:
            issues.append(_issue("HERO_UNKNOWN", Severity.blocker, f"{hero} is not in the player's village state."))
        elif not state.available:
            why = f" ({state.unavailable_reason})" if state.unavailable_reason else ""
            issues.append(_issue("HERO_UNAVAILABLE", Severity.blocker, f"{hero} is marked unavailable{why} but is in the army."))

    if mode == "live":
        inv = player.live_inventory or Inventory()
        for n, c in army.troops.items():
            if c > inv.troops.get(n, 0):
                issues.append(_issue("EXCEEDS_LIVE_INVENTORY", Severity.blocker, f"Army has {c} {n} but the player has {inv.troops.get(n, 0)} left."))
        for n, c in army.spells.items():
            if c > inv.spells.get(n, 0):
                issues.append(_issue("EXCEEDS_LIVE_INVENTORY", Severity.blocker, f"Army has {c} {n} but the player has {inv.spells.get(n, 0)} left."))
    return issues


def check_consumption(plan: Plan, player: PlayerState, mode: Mode) -> list[Issue]:
    """Walk steps in order with a running total; flag the exact step that overspends a unit."""
    issues: list[Issue] = []
    budget = budget_for(plan, player, mode)
    used_t: Counter = Counter()
    used_s: Counter = Counter()
    deployed: set[str] = set()
    ability_used: set[str] = set()

    for step in plan.steps:
        c = step.consumes
        for name, n in c.troops.items():
            used_t[name] += n
            have = budget.troops.get(name, 0)
            if used_t[name] > have:
                issues.append(
                    _issue(
                        "OVERSPEND_TROOP",
                        Severity.blocker,
                        f"Step {step.id} needs {used_t[name]} cumulative {name} but only {have} are available.",
                        step.id,
                    )
                )
        for name, n in c.spells.items():
            used_s[name] += n
            have = budget.spells.get(name, 0)
            if used_s[name] > have:
                issues.append(
                    _issue(
                        "OVERSPEND_SPELL",
                        Severity.blocker,
                        f"Step {step.id} needs {used_s[name]} cumulative {name} but only {have} are available.",
                        step.id,
                    )
                )
        for hero in c.heroes:
            if hero in deployed:
                issues.append(_issue("HERO_DEPLOYED_TWICE", Severity.blocker, f"Step {step.id} deploys {hero} again.", step.id))
            deployed.add(hero)
            if hero not in budget.heroes:
                issues.append(_issue("HERO_NOT_IN_ARMY", Severity.blocker, f"Step {step.id} deploys {hero}, who is not available in this army.", step.id))
        for hero in c.abilities:
            if hero not in deployed:
                issues.append(_issue("ABILITY_BEFORE_DEPLOY", Severity.blocker, f"Step {step.id} uses {hero}'s ability before {hero} is deployed.", step.id))
            if hero in ability_used:
                issues.append(_issue("ABILITY_REUSED", Severity.blocker, f"Step {step.id} uses {hero}'s ability a second time.", step.id))
            ability_used.add(hero)
            if hero not in budget.abilities:
                issues.append(_issue("ABILITY_UNAVAILABLE", Severity.blocker, f"Step {step.id} uses {hero}'s ability, which is not available.", step.id))
    return issues


def check_hero_availability(plan: Plan, player: PlayerState) -> list[Issue]:
    """Per-step hero availability so the affected step is named (the army-level check cannot)."""
    issues: list[Issue] = []
    for step in plan.steps:
        for hero in dict.fromkeys([*step.consumes.heroes, *step.consumes.abilities]):
            state = player.heroes.get(hero)
            if state is not None and not state.available:
                why = f" ({state.unavailable_reason})" if state.unavailable_reason else ""
                issues.append(_issue("HERO_UNAVAILABLE", Severity.blocker, f"Step {step.id} uses {hero}, who is marked unavailable{why}.", step.id))
    return issues


def check_markers(plan: Plan, cmap: ConfirmedMap) -> list[Issue]:
    issues: list[Issue] = []

    def ref(marker_id: str, where: str, step_id: str | None) -> None:
        m = cmap.marker(marker_id)
        if m is None:
            issues.append(_issue("UNKNOWN_MARKER", Severity.blocker, f"{where} references marker '{marker_id}', which is not in the confirmed map.", step_id))
        elif m.uncertain:
            issues.append(
                _issue("UNCERTAIN_MARKER", Severity.warning, f"{where} depends on marker '{marker_id}' ({m.type.value}), which is uncertain. Treat it as unverified.", step_id)
            )

    if plan.entry.marker_id:
        ref(plan.entry.marker_id, "Entry", None)
    for mid in plan.funnel.marker_ids:
        ref(mid, "Funnel", None)
    for step in plan.steps:
        for mid in step.marker_ids:
            ref(mid, f"Step {step.id}", step.id)
    return issues


def _dist(a: Marker, b: Marker) -> float:
    (ax, ay), (bx, by) = a.center, b.center
    return math.hypot(ax - bx, ay - by)


# Scout's tile_px is an estimate (about +/-30%, tends to under-estimate) unless the player calibrated it.
# Blockers need Python confirmation, so an estimated scale uses the conservative lower bound of each range;
# a calibrated scale uses full ranges.
RANGE_LOWER_BOUND = 0.7


def range_factor(cmap: ConfirmedMap) -> float:
    return 1.0 if cmap.tile_px_calibrated else RANGE_LOWER_BOUND


def range_px(m: Marker, cmap: ConfirmedMap) -> float | None:
    """Defense range as a horizontal radius in original-image pixels: range_tiles * tile_px / sqrt(2)."""
    if m.range_tiles is None or cmap.tile_px is None:
        return None
    return m.range_tiles * cmap.tile_px / math.sqrt(2)


def _dist_px(a: Marker, b: Marker, cmap: ConfirmedMap) -> float:
    (ax, ay), (bx, by) = a.center, b.center
    return math.hypot((ax - bx) * cmap.image_width, (ay - by) * cmap.image_height)


def threat_overlaps(cmap: ConfirmedMap, radius: float = OVERLAP_RADIUS) -> list[dict]:
    """Defense pairs whose coverage overlaps.

    With Scout's scale (tile_px + range_tiles on both markers): ranges overlap when the pixel distance is within
    the sum of the lower-bound radii. Otherwise: centers within `radius` of the image size (uncalibrated heuristic).
    """
    threats = [m for m in cmap.markers if m.type in THREAT_TYPES]
    out = []
    for i, a in enumerate(threats):
        for b in threats[i + 1 :]:
            ra, rb = range_px(a, cmap), range_px(b, cmap)
            if ra is not None and rb is not None:
                d = _dist_px(a, b, cmap)
                if d <= range_factor(cmap) * (ra + rb):
                    out.append({"a": a.id, "b": b.id, "types": [a.type.value, b.type.value],
                                "distance_px": round(d, 1), "basis": "range_tiles"})
            else:
                d = _dist(a, b)
                if d <= radius:
                    out.append({"a": a.id, "b": b.id, "types": [a.type.value, b.type.value],
                                "distance": round(d, 3), "basis": "heuristic"})
    return out


def _covers(threat: Marker, point: Marker, cmap: ConfirmedMap, radius: float) -> bool:
    r = range_px(threat, cmap)
    if r is not None:
        return _dist_px(threat, point, cmap) <= range_factor(cmap) * r
    return _dist(threat, point) <= radius


ENTRY_SIDES = ("north", "north_east", "east", "south_east", "south", "south_west", "west", "north_west")
# Ground-entry weights: Scattershots and Inferno Towers hurt most; Air Defenses barely matter for ground armies.
THREAT_WEIGHT = {MarkerType.scattershot: 2.0, MarkerType.inferno_tower: 2.0, MarkerType.air_defense: 0.5}


def _covers_xy(threat: Marker, x: float, y: float, cmap: ConfirmedMap, radius: float) -> bool:
    r = range_px(threat, cmap)
    tx, ty = threat.center
    if r is not None:
        return math.hypot((tx - x) * cmap.image_width, (ty - y) * cmap.image_height) <= range_factor(cmap) * r
    return math.hypot(tx - x, ty - y) <= radius


def entry_side_exposure(cmap: ConfirmedMap, radius: float = OVERLAP_RADIUS) -> dict[str, float]:
    """Weighted count of threats covering each of the 8 entry points around the base's bounding box.

    Lower is clearer. Uses real ranges when Scout's scale is present, else the uncalibrated heuristic radius.
    """
    base = [m for m in cmap.markers if m.type not in (MarkerType.other, MarkerType.trap_zone)]
    if not base:
        return {side: 0.0 for side in ENTRY_SIDES}
    x0 = min(m.box[0] for m in base)
    y0 = min(m.box[1] for m in base)
    x1 = max(m.box[2] for m in base)
    y1 = max(m.box[3] for m in base)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    # Entry points sit slightly inside the bounding box so corners and edge midpoints are comparable.
    ix, iy = 0.12 * (x1 - x0), 0.12 * (y1 - y0)
    x0, x1, y0, y1 = x0 + ix, x1 - ix, y0 + iy, y1 - iy
    pts = {
        "north": (cx, y0), "south": (cx, y1), "west": (x0, cy), "east": (x1, cy),
        "north_west": (x0, y0), "north_east": (x1, y0), "south_west": (x0, y1), "south_east": (x1, y1),
    }
    threats = [m for m in cmap.markers if m.type in THREAT_WEIGHT]
    return {
        side: round(sum(THREAT_WEIGHT[t.type] for t in threats if _covers_xy(t, x, y, cmap, radius)), 2)
        for side, (x, y) in pts.items()
    }


def check_entry_side(plan: Plan, cmap: ConfirmedMap) -> list[Issue]:
    """Warn (never block) when the chosen entry side is much more covered than the clearest side."""
    table = entry_side_exposure(cmap)
    chosen, best = table.get(plan.entry.side), min(table.values())
    if chosen is None or chosen - best < 2.0:
        return []
    clear = ", ".join(s for s, v in table.items() if v == best)
    return [
        _issue(
            "ENTRY_SIDE_NOT_CLEAREST",
            Severity.warning,
            f"Entry side '{plan.entry.side}' is covered by {chosen} threat weight; clearer side(s): {clear} ({best}).",
        )
    ]


def check_entry_threats(plan: Plan, cmap: ConfirmedMap, radius: float = OVERLAP_RADIUS) -> list[Issue]:
    """Warn when the entry anchor lies inside the range of 2+ defenses including an Inferno Tower or Scattershot."""
    anchor = cmap.marker(plan.entry.marker_id) if plan.entry.marker_id else None
    if anchor is None:
        return []
    near = [m for m in cmap.markers if m.id != anchor.id and m.type in THREAT_TYPES and _covers(m, anchor, cmap, radius)]
    heavy = [m for m in near if m.type in (MarkerType.scattershot, MarkerType.inferno_tower)]
    if len(near) >= 2 and heavy:
        names = ", ".join(f"{m.id} ({m.type.value})" for m in near)
        basis = ("range_tiles scale (calibrated)" if cmap.tile_px_calibrated else "range_tiles scale (estimated, about +/-30%)") if cmap.tile_px else "uncalibrated heuristic"
        return [
            _issue(
                "ENTRY_OVERLAPPING_THREATS",
                Severity.warning,
                f"Entry anchor '{anchor.id}' is covered by overlapping defenses: {names}. Basis: {basis}.",
            )
        ]
    return []


def check_unused_units(plan: Plan) -> list[Issue]:
    """Units brought but never consumed by any step. Python decides this, as a warning."""
    used_t: Counter = Counter()
    used_s: Counter = Counter()
    for st in plan.steps:
        used_t.update(st.consumes.troops)
        used_s.update(st.consumes.spells)
    unused = [f"{n} x{c - used_t[n]}" for n, c in plan.army.troops.items() if c > used_t[n]]
    unused += [f"{n} x{c - used_s[n]}" for n, c in plan.army.spells.items() if c > used_s[n]]
    if not unused:
        return []
    return [_issue("UNUSED_UNITS", Severity.warning, "Brought but never used by any step: " + ", ".join(unused) + ".")]


def check_th_levels(cmap: ConfirmedMap, player: PlayerState) -> list[Issue]:
    issues = []
    if cmap.enemy_town_hall > player.attacker_town_hall + 2:
        issues.append(
            _issue(
                "TH_GAP",
                Severity.info,
                f"Enemy is TH{cmap.enemy_town_hall} against an attacker at TH{player.attacker_town_hall}. Expect higher-level defenses.",
            )
        )
    return issues


def run_python_checks(plan: Plan, cmap: ConfirmedMap, player: PlayerState, mode: Mode) -> list[Issue]:
    issues: list[Issue] = []
    issues += check_army(plan, player, mode)
    issues += check_consumption(plan, player, mode)
    issues += check_hero_availability(plan, player)
    issues += check_markers(plan, cmap)
    issues += check_entry_threats(plan, cmap)
    issues += check_entry_side(plan, cmap)
    issues += check_unused_units(plan)
    issues += check_th_levels(cmap, player)
    # De-duplicate identical findings.
    seen, uniq = set(), []
    for i in issues:
        key = (i.code, i.step_id, i.reason)
        if key not in seen:
            seen.add(key)
            uniq.append(i)
    return uniq


def blockers(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.severity == Severity.blocker]
