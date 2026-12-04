"""Pydantic contracts for the Battle workflow (Tactician, Critic, revision, live callouts).

Owner: Siddharth (backend/battle). Siva registers the router and mirrors these in the frontend.

Conventions
- Boxes are normalized [x_min, y_min, x_max, y_max] in 0..1 relative to the original image.
- Troop / spell / hero names use the exact `name` values of the pinned game data
  (clash-of-clans-data v0.19.1), e.g. "Giant", "Freeze Spell", "Archer Queen".
- Hero deployment and hero ability use are tracked separately in `Consumption`.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..rules import MAX_TH


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Input limits. Request bodies are untrusted and parts of them are forwarded to a paid model, so every free-text
# field, list and dict is bounded. The numbers sit well above anything a real base or army needs.
MAX_MARKERS = 300
MAX_UNITS = 64  # distinct troop / spell / hero names
MAX_STEPS = 40
MAX_COUNT = 1000  # of one troop or spell
MAX_TEXT = 1000  # one free-text field
MAX_NAME = 64  # unit names, ids, source labels


# --------------------------------------------------------------------------- inputs


class MarkerType(str, Enum):
    air_defense = "air_defense"
    inferno_tower = "inferno_tower"
    scattershot = "scattershot"
    clan_castle = "clan_castle"
    town_hall = "town_hall"
    trap_zone = "trap_zone"  # always uncertain
    other = "other"


class Marker(Strict):
    """One entry of the player-confirmed Scout map (added/moved/relabeled/deleted already applied)."""

    id: str = Field(min_length=1, max_length=MAX_NAME)
    type: MarkerType
    box: tuple[float, float, float, float]
    level: int | None = Field(default=None, ge=1)
    confidence: float | None = Field(default=None, ge=0, le=1)
    uncertain: bool = False
    player_edited: bool = False
    range_tiles: float | None = Field(default=None, gt=0)  # verified range in tiles (pinned game data), optional

    @field_validator("box")
    @classmethod
    def _box_ok(cls, v):
        x0, y0, x1, y1 = v
        if not all(0.0 <= c <= 1.0 for c in v):
            raise ValueError("box coordinates must be normalized to 0..1")
        if x0 >= x1 or y0 >= y1:
            raise ValueError("box must satisfy x_min < x_max and y_min < y_max")
        return v

    @model_validator(mode="after")
    def _traps_are_uncertain(self):
        if self.type == MarkerType.trap_zone:
            self.uncertain = True
        return self

    @property
    def center(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.box
        return ((x0 + x1) / 2, (y0 + y1) / 2)


class ConfirmedMap(Strict):
    image_width: int = Field(gt=0, le=20000)
    image_height: int = Field(gt=0, le=20000)
    enemy_town_hall: int = Field(ge=1, le=MAX_TH)
    markers: list[Marker] = Field(max_length=MAX_MARKERS)
    map_version: int = Field(default=1, ge=1)
    tile_px: float | None = Field(default=None, gt=0)  # screen px per tile (estimate or calibration), optional
    tile_px_calibrated: bool = False  # True only after a player calibration; False = estimate (about +/-30%)

    @model_validator(mode="after")
    def _unique_ids(self):
        ids = [m.id for m in self.markers]
        if len(ids) != len(set(ids)):
            raise ValueError("marker ids must be unique")
        return self

    def marker(self, marker_id: str) -> Marker | None:
        return next((m for m in self.markers if m.id == marker_id), None)


class HeroState(Strict):
    available: bool = True
    level: int | None = Field(default=None, ge=1)
    unavailable_reason: str | None = Field(default=None, max_length=MAX_TEXT)


class Inventory(Strict):
    """What the player actually has/brought. Counts, not housing space."""

    troops: dict[str, int] = Field(default_factory=dict, max_length=MAX_UNITS)
    spells: dict[str, int] = Field(default_factory=dict, max_length=MAX_UNITS)
    # Heroes and abilities still usable. A hero is usable once (deploy) and has one ability use.
    heroes: list[str] = Field(default_factory=list, max_length=MAX_UNITS)
    abilities: list[str] = Field(default_factory=list, max_length=MAX_UNITS)

    @field_validator("troops", "spells")
    @classmethod
    def _non_negative(cls, v):
        if any(n < 0 or n > MAX_COUNT for n in v.values()):
            raise ValueError(f"counts must be between 0 and {MAX_COUNT}")
        return v


class PlayerState(Strict):
    attacker_town_hall: int = Field(ge=1, le=MAX_TH)  # the PLAYER's Town Hall (TH1-19); the enemy's is separate
    source: str = Field(max_length=MAX_NAME)  # "village_export" | "screenshot" | "manual" | "sample"
    snapshot_at: str = Field(max_length=40)  # ISO-8601 timestamp, timezone-aware
    is_sample_data: bool = False
    troop_capacity: int = Field(ge=0, le=1000)
    spell_capacity: int = Field(ge=0, le=100)
    unlocked_troops: list[str] = Field(max_length=MAX_UNITS)
    unlocked_spells: list[str] = Field(max_length=MAX_UNITS)
    heroes: dict[str, HeroState] = Field(max_length=MAX_UNITS)
    # Live mode only: what the player brought and still has.
    live_inventory: Inventory | None = None

    @field_validator("snapshot_at")
    @classmethod
    def _tz_aware(cls, v):
        from datetime import datetime

        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("snapshot_at must be timezone-aware")
        return v


Mode = Literal["prep", "live"]


# --------------------------------------------------------------------------- plan


class Consumption(Strict):
    troops: dict[str, int] = Field(default_factory=dict, max_length=MAX_UNITS)
    spells: dict[str, int] = Field(default_factory=dict, max_length=MAX_UNITS)
    heroes: list[str] = Field(default_factory=list, max_length=MAX_UNITS)  # hero deployed in this step
    abilities: list[str] = Field(default_factory=list, max_length=MAX_UNITS)  # hero whose ability is used

    @field_validator("troops", "spells")
    @classmethod
    def _positive(cls, v):
        if any(n <= 0 for n in v.values()):
            raise ValueError("consumed counts must be > 0")
        return v


class Army(Strict):
    troops: dict[str, int] = Field(default_factory=dict, max_length=MAX_UNITS)
    spells: dict[str, int] = Field(default_factory=dict, max_length=MAX_UNITS)
    heroes: list[str] = Field(default_factory=list, max_length=MAX_UNITS)


class Entry(Strict):
    side: Literal["north", "south", "east", "west", "north_east", "north_west", "south_east", "south_west"]
    marker_id: str | None = Field(default=None, max_length=MAX_NAME)  # the marker the entry is anchored to, if any
    description: str = Field(max_length=MAX_TEXT)


class Funnel(Strict):
    description: str = Field(max_length=MAX_TEXT)
    marker_ids: list[str] = Field(default_factory=list, max_length=MAX_MARKERS)


class Step(Strict):
    id: str = Field(pattern=r"^s\d+$")
    trigger: str = Field(min_length=3, max_length=120)  # visible event the player confirms
    callout: str = Field(min_length=3, max_length=140)  # short on-screen instruction
    marker_ids: list[str] = Field(default_factory=list, max_length=MAX_MARKERS)
    consumes: Consumption = Field(default_factory=Consumption)


class Plan(Strict):
    army: Army
    entry: Entry
    funnel: Funnel
    rationale: str = Field(max_length=2 * MAX_TEXT)
    steps: list[Step] = Field(min_length=1, max_length=MAX_STEPS)

    @model_validator(mode="after")
    def _unique_steps(self):
        ids = [s.id for s in self.steps]
        if len(ids) != len(set(ids)):
            raise ValueError("step ids must be unique")
        return self


# --------------------------------------------------------------------------- review


class Severity(str, Enum):
    blocker = "blocker"
    warning = "warning"
    info = "info"


class Issue(Strict):
    code: str
    step_id: str | None = None
    severity: Severity
    reason: str
    source: Literal["python", "critic"] = "python"


class CriticOutput(Strict):
    """What the Critic model must return. The server decides approval; the Critic only reports."""

    verdict: Literal["approve", "revise"]
    issues: list[Issue] = Field(default_factory=list)
    summary: str = ""


class TacticianOutput(Strict):
    plan: Plan


# --------------------------------------------------------------------------- live callouts


class LiveEvent(Strict):
    step_id: str
    label: str  # button text = the step's visible trigger
    callout: str
    marker_ids: list[str]
    consumes: Consumption
    remaining: Inventory  # inventory left after this step, computed in Python
    next_step_id: str | None


class LiveScript(Strict):
    """Precomputed once at approval time. `advance` on it never calls a model."""

    plan_version: int
    label: Literal["Player-triggered"] = "Player-triggered"
    events: list[LiveEvent]


# --------------------------------------------------------------------------- request / response


class PlanRequest(Strict):
    mode: Mode = "prep"
    confirmed_map: ConfirmedMap
    player: PlayerState
    plan_version: int = Field(default=1, ge=1)  # Siva increments on any map/army/hero change
    # The attack style chosen in Python from the player's roster and the confirmed map (see projects/strategy.py).
    strategy_hint: dict[str, str] | None = Field(default=None, max_length=8)


class ReviewRequest(PlanRequest):
    plan: Plan  # an existing plan, e.g. after the player marks a hero unavailable


class Timing(Strict):
    total_ms: float
    tactician_ms: float = 0.0
    critic_ms: float = 0.0
    revision_ms: float = 0.0
    model_calls: int = 0


class Attempt(Strict):
    """One plan version that was checked, with the issues found. Kept for transparency."""

    label: Literal["initial", "revision"]
    plan: Plan
    issues: list[Issue]
    critic_verdict: Literal["approve", "revise"] | None = None
    critic_summary: str = ""


class BattleResponse(Strict):
    plan_version: int
    status: Literal["approved", "blocked"]
    output_source: Literal["model", "fixture"]
    model: str | None = None
    plan: Plan  # the final plan (revised if a revision happened)
    issues: list[Issue]  # issues of the final plan (empty when cleanly approved)
    revision_count: int = Field(ge=0, le=1)
    blocker_reason: str | None = None
    attempts: list[Attempt]
    live_script: LiveScript | None  # None unless approved
    timing: Timing
