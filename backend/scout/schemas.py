"""Scout request/response contracts (Pydantic v2).

These are Scout-local until Siva publishes the shared schemas; field names are kept
plain so they can be moved into the shared module without changes.
"""
from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal, Optional

from pydantic import AfterValidator, BaseModel, Field, model_validator


class BuildingType(str, Enum):
    air_defense = "air_defense"
    air_sweeper = "air_sweeper"
    bomb_tower = "bomb_tower"
    cannon = "cannon"
    clan_castle = "clan_castle"
    eagle_artillery = "eagle_artillery"
    inferno_tower = "inferno_tower"
    mortar = "mortar"
    scattershot = "scattershot"
    town_hall = "town_hall"
    wizard_tower = "wizard_tower"
    x_bow = "x_bow"
    barbarian_king_altar = "barbarian_king_altar"
    archer_queen_altar = "archer_queen_altar"
    grand_warden_altar = "grand_warden_altar"
    royal_champion_altar = "royal_champion_altar"
    unknown = "unknown"


# The four types the Battle Tactician cares about first.
PRIORITY_TYPES = frozenset(
    {BuildingType.air_defense, BuildingType.inferno_tower, BuildingType.scattershot, BuildingType.clan_castle}
)


class Certainty(str, Enum):
    detected = "detected"            # from the detector, not yet reviewed
    user_confirmed = "user_confirmed"  # player kept it as-is
    user_corrected = "user_corrected"  # player added, moved or relabelled it
    uncertain = "uncertain"          # cannot be seen in a screenshot (traps, CC troops)


Box = tuple[float, float, float, float]


def _check_box(v: Box) -> Box:
    x0, y0, x1, y1 = v
    for c in v:
        if not 0.0 <= c <= 1.0:
            raise ValueError("box coordinates must be within [0, 1]")
    if not (x0 < x1 and y0 < y1):
        raise ValueError("box must satisfy x_min < x_max and y_min < y_max")
    return (round(x0, 5), round(y0, 5), round(x1, 5), round(y1, 5))


NormBox = Annotated[Box, AfterValidator(_check_box)]


class RangeInfo(BaseModel):
    """Verified range in tiles (from pinned game data). radius_norm only when calibrated."""

    tiles: float
    min_tiles: Optional[float] = None
    mode: str = "normal"
    radius_norm_x: Optional[float] = None  # radius as a fraction of image width
    radius_norm_y: Optional[float] = None  # radius as a fraction of image height
    source: str


class Detection(BaseModel):
    id: str
    building_type: BuildingType
    box: NormBox = Field(description="[x_min, y_min, x_max, y_max], normalized 0-1 to the original image")
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    raw_label: Optional[str] = None
    origin: Literal["detector", "player"] = "detector"
    certainty: Certainty = Certainty.detected
    priority: bool = False
    level: Optional[int] = Field(default=None, ge=1)
    level_confirmed: bool = False
    range: Optional[RangeInfo] = None


class UncertainZone(BaseModel):
    id: str
    kind: Literal["possible_traps", "clan_castle_troops"]
    box: NormBox
    near_marker_id: Optional[str] = None
    reason: str
    certainty: Literal[Certainty.uncertain] = Certainty.uncertain


class Calibration(BaseModel):
    """Image scale. Ranges are drawn only when calibrated is True."""

    calibrated: bool = False
    tile_px: Optional[float] = Field(
        default=None, gt=0, description="on-screen width of one tile diamond, original-image pixels"
    )
    tile_height_px: Optional[float] = Field(
        default=None, gt=0, description="on-screen height of one tile diamond; omitted = same as width"
    )
    method: Optional[str] = None
    estimated: bool = Field(
        default=False,
        description="tile_px is an automatic estimate from building sizes (calibrated stays False)",
    )
    spread: Optional[float] = Field(
        default=None, ge=0, description="relative spread (MAD / median) of the per-building estimates"
    )

    @model_validator(mode="after")
    def _consistent(self) -> "Calibration":
        if self.calibrated and self.tile_px is None:
            raise ValueError("calibrated=True requires tile_px")
        return self


class ImageInfo(BaseModel):
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    sha256: str


class EnemyTownHall(BaseModel):
    level: Optional[int] = Field(default=None, ge=1, le=17)
    marker_id: Optional[str] = None
    confirmed: bool = False
    hint: Optional[str] = None


class ModelInfo(BaseModel):
    name: str
    revision: Optional[str] = None
    conf_threshold: float
    iou_threshold: float
    input_size: int
    latency_ms: Optional[float] = None


class ScoutResult(BaseModel):
    scan_id: str
    mode: Literal["model", "fixture"]
    image: ImageInfo
    detections: list[Detection]
    uncertain_zones: list[UncertainZone]
    enemy_town_hall: EnemyTownHall
    calibration: Calibration
    model: Optional[ModelInfo] = None
    warnings: list[str] = []
    credits: list[str] = []


# ---- player corrections -----------------------------------------------------------


class AddMarker(BaseModel):
    op: Literal["add"]
    building_type: BuildingType
    box: NormBox
    level: Optional[int] = Field(default=None, ge=1)


class MoveMarker(BaseModel):
    op: Literal["move"]
    id: str
    box: NormBox


class RelabelMarker(BaseModel):
    op: Literal["relabel"]
    id: str
    building_type: BuildingType


class DeleteMarker(BaseModel):
    op: Literal["delete"]
    id: str


class SetLevel(BaseModel):
    op: Literal["set_level"]
    id: str
    level: int = Field(ge=1)


class ConfirmMarker(BaseModel):
    op: Literal["confirm"]
    id: str


MarkerEdit = Annotated[
    AddMarker | MoveMarker | RelabelMarker | DeleteMarker | SetLevel | ConfirmMarker,
    Field(discriminator="op"),
]


class ConfirmRequest(BaseModel):
    scout: ScoutResult
    edits: list[MarkerEdit] = Field(default_factory=list)
    enemy_town_hall_level: Optional[int] = Field(default=None, ge=1, le=17)
    calibration: Optional[Calibration] = None


class EditRecord(BaseModel):
    op: str
    id: str
    detail: str


class ConfirmedMap(BaseModel):
    """What the Battle Tactician and Critic receive."""

    scan_id: str
    map_version: str  # content hash: any marker change yields a new version
    image: ImageInfo
    enemy_town_hall: EnemyTownHall
    calibration: Calibration
    markers: list[Detection]
    uncertain_zones: list[UncertainZone]
    edits_applied: list[EditRecord]
    warnings: list[str] = []
