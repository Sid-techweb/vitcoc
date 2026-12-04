"""Army validation against the pinned game data for the chosen Town Hall (the server is the source of truth for the Army Builder)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .catalog import MAX_TH, MIN_TH, catalog
from datetime import timezone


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
    workshop: int = 0  # Siege Workshop level (0 = none); old records without it still load
    dark_spell_factory: int | None = None  # None = assume the highest the Town Hall allows (old records)


class Army(BaseModel):
    name: str = "My army"
    town_hall: int = 7
    buildings: ArmyBuildings
    troops: list[Slot] = Field(default_factory=list)
    spells: list[Slot] = Field(default_factory=list)
    sieges: list[Slot] = Field(default_factory=list)
    cc_troops: list[Slot] = Field(default_factory=list)
    cc_spells: list[Slot] = Field(default_factory=list)
    king_level: int | None = None  # legacy Town Hall 7 field, merged into `heroes`
    heroes: dict[str, int] = Field(default_factory=dict)  # hero id -> level

    @model_validator(mode="after")
    def _merge_king(self):
        if self.king_level and "barbarian-king" not in self.heroes:
            self.heroes = {**self.heroes, "barbarian-king": self.king_level}
        return self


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


def _unlock(feature: str) -> int:
    from ..rules import rules

    return rules()["features"][feature]["unlock_th"]


def lab_max(unit: dict, lab: int) -> int:
    return max([0] + [lv["level"] for lv in unit["levels"] if lv["lab"] <= lab])


def capacities(a: Army) -> tuple[int, int]:
    A = catalog(a.town_hall)["army"]
    housing = sum(A["camp_capacity_by_level"].get(str(lv), 0) for lv in a.buildings.camp_levels)
    return housing, A["spell_capacity_by_factory"].get(str(a.buildings.spell_factory), 0)


def _space(slots: list[Slot], units: dict) -> int:
    return sum(s.count * units[s.id]["housing"] for s in slots if s.id in units)


def validate(a: Army) -> ArmyReport:
    issues: list[Issue] = []
    if not MIN_TH <= a.town_hall <= MAX_TH:
        issues.append(Issue(severity="error", code="town_hall", field="town_hall",
                            message=f"Town Hall must be between {MIN_TH} and {MAX_TH}."))
        return ArmyReport(valid=False, issues=issues, totals=Totals(housing_used=0, housing_cap=0, spell_used=0,
                          spell_cap=0, cc_used=0, cc_cap=0, cc_spell_used=0, cc_spell_cap=0))
    TH = catalog(a.town_hall)
    A = TH["army"]
    TROOPS = {t["id"]: t for t in TH["troops"]}
    SPELLS = {s["id"]: s for s in TH["spells"]}
    SIEGES = {s["id"]: s for s in TH["sieges"]}
    HEROES = {h["id"]: h for h in TH["heroes"]}
    tn = f"Town Hall {a.town_hall}"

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
        ("workshop", 0, A["workshop_max"], "Siege Workshop"),
    ):
        if not lo <= getattr(b, key) <= hi:
            err("building_range", f"buildings.{key}", f"{label} level must be between {lo} and {hi} at {tn}.")
    if len(b.camp_levels) != A["camps"]:
        err("camp_count", "buildings.camp_levels", f"{tn} has exactly {A['camps']} Army Camps.")
    elif any(str(lv) not in A["camp_capacity_by_level"] for lv in b.camp_levels):
        err("camp_level", "buildings.camp_levels", f"An Army Camp level is outside the {tn} range.")

    housing_cap, spell_cap = capacities(a) if not any(i.field.startswith("buildings") for i in issues) else (0, 0)

    def check_slots(group: str, slots: list[Slot], units: dict, cap_level, lock) -> None:
        seen: set[str] = set()
        for s in slots:
            f = f"{group}.{s.id}"
            u = units.get(s.id)
            if u is None:
                err("unknown_unit", f, f"'{s.id}' is not available at {tn}.")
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

    dsf_level = A["dark_spell_factory_max"] if b.dark_spell_factory is None else b.dark_spell_factory
    if not 0 <= dsf_level <= A["dark_spell_factory_max"]:
        err("building_range", "buildings.dark_spell_factory",
            f"Dark Spell Factory level must be between 0 and {A['dark_spell_factory_max']} at {tn}.")

    def spell_lock(u):
        if u.get("dark"):
            return f"needs Dark Spell Factory {u['factory_required']}" if dsf_level < u["factory_required"] else None
        return f"needs Spell Factory {u['factory_required']}" if b.spell_factory < u["factory_required"] else None

    def siege_lock(u):
        return f"needs Siege Workshop {u['workshop_required']}" if b.workshop < u["workshop_required"] else None

    check_slots("troops", a.troops, TROOPS, lambda u: lab_max(u, b.laboratory), troop_lock)
    check_slots("spells", a.spells, SPELLS, lambda u: lab_max(u, b.laboratory), spell_lock)
    check_slots("sieges", a.sieges, SIEGES, lambda u: lab_max(u, b.laboratory), siege_lock)
    check_slots("cc_troops", a.cc_troops, TROOPS, lambda u: u["cc_max_level"], lambda u: None)
    check_slots("cc_spells", a.cc_spells, SPELLS, lambda u: lab_max(u, A["cc_lab_cap"]), lambda u: None)
    if a.cc_troops and A["cc_troop_capacity"] == 0:
        err("cc_none", "cc_troops", f"{tn} has no Clan Castle yet (it unlocks at Town Hall {_unlock('clan_castle')}).")
    if a.cc_spells and A["cc_spell_capacity"] == 0:
        err("cc_spells", "cc_spells", f"A {tn} Clan Castle holds no spells.")
    machines = sum(s.count for s in a.sieges)
    if machines > A["siege_capacity"]:
        err("siege_count", "sieges", f"Your Workshop at {tn} holds {A['siege_capacity']} siege machine(s), not {machines}.")
    used = _space(a.troops, TROOPS) + _space(a.sieges, SIEGES)
    sused = _space(a.spells, SPELLS)
    cused = _space(a.cc_troops, TROOPS)
    csused = _space(a.cc_spells, SPELLS)
    if used > housing_cap:
        err("housing", "troops", f"Troops need {used} space but your camps hold {housing_cap}.")
    if sused > spell_cap:
        err("spell_space", "spells", f"Spells need {sused} space but your Spell Factory holds {spell_cap}.")
    if csused > A["cc_spell_capacity"]:
        err("cc_spell_space", "cc_spells", f"Clan Castle spells need {csused} space but it holds {A['cc_spell_capacity']}.")
    if cused > A["cc_troop_capacity"]:
        err("cc_space", "cc_troops", f"Clan Castle troops need {cused} space but it holds {A['cc_troop_capacity']}.")
    for hid, lv in a.heroes.items():
        h = HEROES.get(hid)
        if h is None:
            err("hero_unknown", f"heroes.{hid}", f"'{hid}' is not available at {tn}.")
        elif not 1 <= lv <= h["max_level"]:
            err("hero_level", f"heroes.{hid}", f"{h['name']} level must be between 1 and {h['max_level']}.")
    if TH["status"] != "verified":
        warn("provisional", "town_hall", f"{tn} data is provisional: " + " ".join(TH["gaps"][:1]) + " See the data gaps list.")
    if not a.troops and not any(i.severity == "error" for i in issues):
        warn("no_troops", "troops", "No troops selected yet.")
    elif 0 < used < housing_cap and not any(i.severity == "error" for i in issues):
        warn("unused_space", "troops", f"{housing_cap - used} housing space is unused.")

    return ArmyReport(
        valid=not any(i.severity == "error" for i in issues),
        issues=issues,
        totals=Totals(
            housing_used=used, housing_cap=housing_cap, spell_used=sused, spell_cap=spell_cap,
            cc_used=cused, cc_cap=A["cc_troop_capacity"], cc_spell_used=csused, cc_spell_cap=A["cc_spell_capacity"],
        ),
    )


def to_player_state(a: Army, unavailable: dict[str, str] | None = None) -> dict:
    """The player state the Battle planner expects: exactly this army, in live-inventory form."""
    from datetime import datetime

    TH = catalog(a.town_hall)
    TROOPS = {t["id"]: t for t in TH["troops"]}
    SPELLS = {s["id"]: s for s in TH["spells"]}
    HEROES = {h["id"]: h for h in TH["heroes"]}

    def counts(*groups: list[Slot], units: dict) -> dict[str, int]:
        out: dict[str, int] = {}
        for g in groups:
            for s in g:
                out[units[s.id]["name"]] = out.get(units[s.id]["name"], 0) + s.count
        return out

    troops = counts(a.troops, a.cc_troops, units=TROOPS)
    spells = counts(a.spells, a.cc_spells, units=SPELLS)  # donated spells are real spells in the raid
    unavailable = unavailable or {}  # hero id -> why it cannot fight (Village Planner or the player says so)
    names = [HEROES[h]["name"] for h in a.heroes if h in HEROES and h not in unavailable]
    housing_cap, spell_cap = capacities(a)
    return {
        "attacker_town_hall": a.town_hall,
        "source": "manual",
        "snapshot_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "is_sample_data": False,
        "troop_capacity": housing_cap + TH["army"]["cc_troop_capacity"],
        "spell_capacity": spell_cap + TH["army"]["cc_spell_capacity"],
        "unlocked_troops": sorted(troops),
        "unlocked_spells": sorted(spells),
        "heroes": {HEROES[h]["name"]: ({"available": False, "level": lv, "unavailable_reason": unavailable[h][:200]}
                                       if h in unavailable else {"available": True, "level": lv})
                   for h, lv in a.heroes.items() if h in HEROES},
        "live_inventory": {"troops": troops, "spells": spells, "heroes": names, "abilities": names},
    }
