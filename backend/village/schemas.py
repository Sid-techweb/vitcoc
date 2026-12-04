"""Village Planner contracts (Pydantic v2). All timestamps must carry a timezone."""
from __future__ import annotations

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from ..rules import MAX_TH

Resource = Literal["Gold", "Elixir", "Dark Elixir"]

# Shared bounds for imported villages and snapshots supplied directly to the planner.
MIN_BUILDERS, MAX_BUILDERS = 1, 8
MAX_BUILDING_OBJECTS = 250
MAX_ROSTER_ENTRIES = 500
# The planner schedules up to three jobs per worker (including the Lab); allow room for manual plans.
MAX_SCHEDULE_JOBS = 128


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Resources(Strict):
    gold: int = Field(ge=0)
    elixir: int = Field(ge=0)
    dark_elixir: int = Field(ge=0)

    def get(self, r: Resource) -> int:
        return {"Gold": self.gold, "Elixir": self.elixir, "Dark Elixir": self.dark_elixir}[r]


class BuildingState(Strict):
    id: str = Field(min_length=1, description="instance id, e.g. 'air-defense#1'")
    item: str = Field(description="game-data id, e.g. 'air-defense'")
    level: int = Field(ge=1)


class HeroState(Strict):
    item: str = Field(description="'barbarian-king' | 'archer-queen' | 'grand-warden' | 'royal-champion'")
    level: int = Field(ge=1)
    upgrading_until: AwareDatetime | None = None  # confirmed in-progress upgrade
    marked_unavailable: bool = False  # the player says this hero cannot be used


class Ore(Strict):
    """Hero equipment ore the player holds (Blacksmith upgrades are paid in ore, not Gold or Elixir)."""

    shiny: int = Field(ge=0, le=10_000_000)
    glowy: int = Field(ge=0, le=10_000_000)
    starry: int = Field(ge=0, le=10_000_000)


class Builder(Strict):
    id: str = Field(description="e.g. 'Builder 1'")
    busy_until: AwareDatetime | None = None
    busy_with: str | None = None


class LabState(Strict):
    level: int = Field(ge=1)
    busy_until: AwareDatetime | None = None
    busy_with: str | None = None


class WarWindow(Strict):
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def _order(self):
        if self.end <= self.start:
            raise ValueError("war end must follow war start")
        return self


class VillageSnapshot(Strict):
    """Player state at one moment. `source` says where it came from; sample data is labelled."""

    taken_at: AwareDatetime
    source: Literal["export", "screenshot", "manual", "sample"]
    sample: bool = False
    town_hall: int = Field(ge=1, le=MAX_TH)
    hero_hall: int = Field(default=0, ge=0, le=12)
    resources: Resources
    builders: list[Builder] = Field(min_length=MIN_BUILDERS, max_length=MAX_BUILDERS)
    lab: LabState
    buildings: list[BuildingState] = Field(default_factory=list, max_length=MAX_BUILDING_OBJECTS)
    research: dict[str, int] = Field(default_factory=dict, max_length=MAX_ROSTER_ENTRIES, description="unit/spell/siege id -> level")
    heroes: list[HeroState] = Field(default_factory=list, max_length=MAX_ROSTER_ENTRIES)
    army_focus: list[str] = Field(default_factory=list, max_length=MAX_ROSTER_ENTRIES, description="unit/spell ids the player attacks with")
    magic_items: dict[str, int] = Field(default_factory=dict, max_length=64, description="magic item id -> how many the player holds")
    ore: Ore | None = Field(default=None, description="ore balances the player entered; None = unknown, so no equipment is planned")
    equipment: dict[str, int] = Field(default_factory=dict, max_length=MAX_ROSTER_ENTRIES, description="equipment id -> level the player owns")
    manual_fields: list[str] = Field(default_factory=list, description="fields the player typed in by hand")

    @model_validator(mode="after")
    def _unique(self):
        for name, ids in (("builder", [b.id for b in self.builders]), ("building", [b.id for b in self.buildings]),
                          ("hero", [h.item for h in self.heroes])):
            if len(ids) != len(set(ids)):
                raise ValueError(f"duplicate {name} ids")
        return self


JobStatus = Literal["scheduled", "waiting"]


class Job(Strict):
    id: str
    name: str
    item: str
    target: str = Field(description="building instance id, unit id or hero id being upgraded")
    from_level: int = Field(ge=0)
    to_level: int = Field(ge=1)
    kind: Literal["building", "research", "hero"]
    worker: str | None = Field(description="'Builder N' or 'Laboratory'; None while waiting")
    resource: Resource
    cost: int = Field(ge=0)
    start: AwareDatetime | None = None
    finish: AwareDatetime | None = None
    status: JobStatus
    priority: int
    reason: str
    preview: bool = Field(default=True, description="a suggestion; does not change battle availability")

    @model_validator(mode="after")
    def _times(self):
        if self.status == "scheduled":
            if self.start is None or self.finish is None or self.worker is None:
                raise ValueError("scheduled jobs need worker, start and finish")
            if self.finish <= self.start:
                raise ValueError("finish must follow start")
        return self


class EquipmentUpgrade(Strict):
    """An instant Blacksmith upgrade, paid in ore. It uses no builder and never takes a hero out of the war."""

    id: str
    equipment: str
    name: str
    hero: str | None = None
    from_level: int = Field(ge=1)
    to_level: int = Field(ge=2)
    shiny: int = Field(ge=0)
    glowy: int = Field(ge=0)
    starry: int = Field(ge=0)
    reason: str


class MagicItemUse(Strict):
    """A suggestion to spend a magic item the player really holds. Only the player can do it in the game."""

    id: str
    item: str
    name: str
    target: str = Field(description="hero id the item is used on")
    use_by: AwareDatetime
    effect: str
    reason: str


class Schedule(Strict):
    created_at: AwareDatetime
    jobs: list[Job] = Field(max_length=MAX_SCHEDULE_JOBS)
    remaining: Resources = Field(description="balance left after every scheduled job (no income assumed)")
    assumptions: list[str] = Field(default_factory=list)
    equipment: list[EquipmentUpgrade] = Field(default_factory=list, max_length=64)
    ore_remaining: Ore | None = None
    magic_items: list[MagicItemUse] = Field(default_factory=list, max_length=16)


class Issue(Strict):
    job_id: str
    code: str
    reason: str
    severity: Literal["blocking", "warning"]


class HeroAvailability(Strict):
    item: str
    available_for_war: bool
    reason: str


class PlanRequest(Strict):
    snapshot: VillageSnapshot
    war: WarWindow
    horizon_hours: int = Field(default=72, ge=1, le=24 * 30)
    confirmed_job_ids: list[str] = Field(default_factory=list, description="jobs the player has started")


class ReviewRequest(Strict):
    snapshot: VillageSnapshot
    war: WarWindow
    schedule: Schedule
    confirmed_job_ids: list[str] = Field(default_factory=list)


class Review(Strict):
    status: Literal["approved", "rejected"]
    issues: list[Issue]
    checks: list[str]

    @model_validator(mode="after")
    def _status(self):
        blocked = any(i.severity == "blocking" for i in self.issues)
        if blocked != (self.status == "rejected"):
            raise ValueError("status must match blocking issues")
        return self


class PlanResult(Strict):
    mode: Literal["live", "fixture"] = "live"
    status: Literal["approved", "rejected"]
    schedule: Schedule | None = Field(description="approved schedule; None when rejected")
    proposal: Schedule
    review: Review
    revision: Schedule | None = None
    revision_review: Review | None = None
    hero_availability: list[HeroAvailability]
    timings_ms: dict[str, float] = Field(default_factory=dict)
