"""Army validation against the pinned TH7 data (the server is the source of truth for the Army Builder)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

TH7 = json.loads((Path(__file__).resolve().parent / "data" / "th7.json").read_text(encoding="utf-8"))
A = TH7["army"]
TROOPS = {t["id"]: t for t in TH7["troops"]}
SPELLS = {s["id"]: s for s in TH7["spells"]}
KING = TH7["heroes"][0]


class Slot(BaseModel):
    id: str
    count: int
    level: int


class ArmyBuildings(BaseModel):
    barracks: int
    dark_barracks: int
    spell_factory: int
    laboratory: int
    camp_levels: list[int]


class Army(BaseModel):
    name: str = "My army"
    buildings: ArmyBuildings
    troops: list[Slot] = Field(default_factory=list)
    spells: list[Slot] = Field(default_factory=list)
    cc_troops: list[Slot] = Field(default_factory=list)
    cc_spells: list[Slot] = Field(default_factory=list)
    king_level: int | None = None


class Issue(BaseModel):
    severity: Literal["error", "warning"]
    code: str
    field: str
    message: str


class Totals(BaseModel):
    housing_used: int
    housing_cap: int
    spell_used: int
    spell_cap: int
    cc_used: int
    cc_cap: int
    cc_spell_used: int
    cc_spell_cap: int


class ArmyReport(BaseModel):
    valid: bool
    issues: list[Issue]
    totals: Totals


def lab_max(unit: dict, lab: int) -> int:
    return max([0] + [lv["level"] for lv in unit["levels"] if lv["lab"] <= lab])


def capacities(a: Army) -> tuple[int, int]:
    housing = sum(A["camp_capacity_by_level"].get(str(lv), 0) for lv in a.buildings.camp_levels)
    return housing, A["spell_capacity_by_factory"].get(str(a.buildings.spell_factory), 0)


def _space(slots: list[Slot], units: dict) -> int:
    return sum(s.count * units[s.id]["housing"] for s in slots if s.id in units)


def validate(a: Army) -> ArmyReport:
    issues: list[Issue] = []

    def err(code: str, field: str, msg: str) -> None:
        issues.append(Issue(severity="error", code=code, field=field, message=msg))

    def warn(code: str, field: str, msg: str) -> None:
        issues.append(Issue(severity="warning", code=code, field=field, message=msg))

    b = a.buildings
    if not a.name.strip():
        err("name_required", "name", "Give the army a name.")
    elif len(a.name) > 40:
        err("name_long", "name", "The name can be at most 40 characters.")
    for key, lo, hi, label in (
        ("barracks", 1, A["barracks_max"], "Barracks"),
        ("dark_barracks", 0, A["dark_barracks_max"], "Dark Barracks"),
        ("spell_factory", 0, A["spell_factory_max"], "Spell Factory"),
        ("laboratory", 0, A["laboratory_max"], "Laboratory"),
    ):
        if not lo <= getattr(b, key) <= hi:
            err("building_range", f"buildings.{key}", f"{label} level must be between {lo} and {hi} at Town Hall 7.")
    if len(b.camp_levels) != A["camps"]:
        err("camp_count", "buildings.camp_levels", f"Town Hall 7 has exactly {A['camps']} Army Camps.")
    elif any(str(lv) not in A["camp_capacity_by_level"] for lv in b.camp_levels):
        err("camp_level", "buildings.camp_levels", "An Army Camp level is outside the Town Hall 7 range.")

    housing_cap, spell_cap = capacities(a) if not any(i.field.startswith("buildings") for i in issues) else (0, 0)

    def check_slots(group: str, slots: list[Slot], units: dict, cap_level, lock) -> None:
        seen: set[str] = set()
        for s in slots:
            f = f"{group}.{s.id}"
            u = units.get(s.id)
            if u is None:
                err("unknown_unit", f, f"'{s.id}' is not available at Town Hall 7.")
                continue
            if s.id in seen:
                err("duplicate", f, f"{u['name']} is listed twice.")
            seen.add(s.id)
            if s.count < 1:
                err("count", f, f"{u['name']} needs a count of at least 1.")
            if not 1 <= s.level <= u["max_level"]:
                err("level_range", f, f"{u['name']} level must be between 1 and {u['max_level']}.")
            elif s.level > cap_level(u):
                err("level_cap", f, f"{u['name']} level {s.level} is above what you can have (max {cap_level(u)}).")
            reason = lock(u)
            if reason:
                err("locked", f, f"{u['name']}: {reason}.")

    def troop_lock(u):
        if u["dark"]:
            return f"needs Dark Barracks {u['barracks_required']}" if b.dark_barracks < u["barracks_required"] else None
        return f"needs Barracks {u['barracks_required']}" if b.barracks < u["barracks_required"] else None

    def spell_lock(u):
        return f"needs Spell Factory {u['factory_required']}" if b.spell_factory < u["factory_required"] else None

    check_slots("troops", a.troops, TROOPS, lambda u: lab_max(u, b.laboratory), troop_lock)
    check_slots("spells", a.spells, SPELLS, lambda u: lab_max(u, b.laboratory), spell_lock)
    check_slots("cc_troops", a.cc_troops, TROOPS, lambda u: min(u["cc_max_level"], A["cc_lab_cap"]), lambda u: None)

    if a.cc_spells:
        err("cc_spells", "cc_spells", "A Town Hall 7 Clan Castle holds no spells.")
    used = _space(a.troops, TROOPS)
    sused = _space(a.spells, SPELLS)
    cused = _space(a.cc_troops, TROOPS)
    if used > housing_cap:
        err("housing", "troops", f"Troops need {used} space but your camps hold {housing_cap}.")
    if sused > spell_cap:
        err("spell_space", "spells", f"Spells need {sused} space but your Spell Factory holds {spell_cap}.")
    if cused > A["cc_troop_capacity"]:
        err("cc_space", "cc_troops", f"Clan Castle troops need {cused} space but it holds {A['cc_troop_capacity']}.")
    if a.king_level is not None and not 1 <= a.king_level <= KING["max_level"]:
        err("king_level", "king_level", f"Barbarian King level must be between 1 and {KING['max_level']}.")
    if not a.troops and not any(i.severity == "error" for i in issues):
        warn("no_troops", "troops", "No troops selected yet.")
    elif 0 < used < housing_cap and not any(i.severity == "error" for i in issues):
        warn("unused_space", "troops", f"{housing_cap - used} housing space is unused.")

    return ArmyReport(
        valid=not any(i.severity == "error" for i in issues),
        issues=issues,
        totals=Totals(
            housing_used=used, housing_cap=housing_cap, spell_used=sused, spell_cap=spell_cap,
            cc_used=cused, cc_cap=A["cc_troop_capacity"], cc_spell_used=0, cc_spell_cap=A["cc_spell_capacity"],
        ),
    )


def to_player_state(a: Army) -> dict:
    """The player state the Battle planner expects: exactly this army, in live-inventory form."""
    from datetime import datetime, timezone

    def counts(*groups: list[Slot], units: dict) -> dict[str, int]:
        out: dict[str, int] = {}
        for g in groups:
            for s in g:
                out[units[s.id]["name"]] = out.get(units[s.id]["name"], 0) + s.count
        return out

    troops = counts(a.troops, a.cc_troops, units=TROOPS)
    spells = counts(a.spells, units=SPELLS)
    heroes = [KING["name"]] if a.king_level else []
    housing_cap, spell_cap = capacities(a)
    return {
        "attacker_town_hall": 7,
        "source": "manual",
        "snapshot_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "is_sample_data": False,
        "troop_capacity": housing_cap + A["cc_troop_capacity"],
        "spell_capacity": spell_cap,
        "unlocked_troops": sorted(troops),
        "unlocked_spells": sorted(spells),
        "heroes": {KING["name"]: {"available": True, "level": a.king_level}} if a.king_level else {},
        "live_inventory": {"troops": troops, "spells": spells, "heroes": heroes, "abilities": heroes},
    }
