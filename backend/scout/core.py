"""Pure Scout logic (no torch): class mapping, normalisation, stable IDs, ranges,
uncertain zones and sanity warnings. The detector only supplies raw pixel boxes."""
from __future__ import annotations

import hashlib
import json
import math
import statistics
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from collections.abc import Iterable

from .schemas import (
    PRIORITY_TYPES,
    BuildingType,
    Calibration,
    Certainty,
    Detection,
    EnemyTownHall,
    ImageInfo,
    ModelInfo,
    RangeInfo,
    ScoutResult,
    UncertainZone,
)

DATA_DIR = Path(__file__).resolve().parent / "data"

# keremberke/yolov5m-clash-of-clans class names -> canonical types.
DETECTOR_CLASS_MAP: dict[str, BuildingType] = {
    "ad": BuildingType.air_defense,
    "airsweeper": BuildingType.air_sweeper,
    "bombtower": BuildingType.bomb_tower,
    "canon": BuildingType.cannon,
    "clancastle": BuildingType.clan_castle,
    "eagle": BuildingType.eagle_artillery,
    "inferno": BuildingType.inferno_tower,
    "kingpad": BuildingType.barbarian_king_altar,
    "mortar": BuildingType.mortar,
    "queenpad": BuildingType.archer_queen_altar,
    "rcpad": BuildingType.royal_champion_altar,
    "scattershot": BuildingType.scattershot,
    "th13": BuildingType.town_hall,
    "wardenpad": BuildingType.grand_warden_altar,
    "wizztower": BuildingType.wizard_tower,
    "xbow": BuildingType.x_bow,
}

# canonical type -> id in the pinned game-data range table
GAMEDATA_ID: dict[BuildingType, str] = {
    BuildingType.air_defense: "air-defense",
    BuildingType.air_sweeper: "air-sweeper",
    BuildingType.bomb_tower: "bomb-tower",
    BuildingType.cannon: "cannon",
    BuildingType.eagle_artillery: "eagle-artillery",
    BuildingType.inferno_tower: "inferno-tower",
    BuildingType.mortar: "mortar",
    BuildingType.scattershot: "scattershot",
    BuildingType.wizard_tower: "wizard-tower",
    BuildingType.x_bow: "x-bow",
}

TRAP_ZONE_TYPES = PRIORITY_TYPES | {BuildingType.town_hall, BuildingType.eagle_artillery}

# Footprint edge in tiles (pinned data "size" field; TH and CC are not in the defense files).
EXTRA_FOOTPRINT = {BuildingType.town_hall: 4, BuildingType.clan_castle: 3}
MIN_SCALE_SAMPLES = 5
MAX_SCALE_SPREAD = 0.25

CREDITS = [
    "Detector: keremberke/yolov5m-clash-of-clans (Hugging Face), trained on the "
    "'Clash of Clans' dataset by Find This Base on Roboflow Universe (CC BY 4.0).",
    "Ranges and per-Town-Hall counts: chiefpansancolt/clash-of-clans-data (MIT), pinned commit.",
    "This material is unofficial and is not endorsed by Supercell. For more information see "
    "Supercell's Fan Content Policy: www.supercell.com/fan-content-policy.",
]


@dataclass(frozen=True)
class RawDetection:
    """One detector output in original-image pixels."""

    label: str
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: float


@lru_cache(maxsize=1)
def load_gamedata() -> dict:
    return json.loads((DATA_DIR / "defense_ranges.json").read_text(encoding="utf-8"))


def gamedata_source() -> str:
    g = load_gamedata()
    return f"{g['source']}@{g['commit'][:12]}"


def normalise_box(raw: RawDetection, width: int, height: int) -> tuple[float, float, float, float] | None:
    x0 = min(max(raw.x0 / width, 0.0), 1.0)
    y0 = min(max(raw.y0 / height, 0.0), 1.0)
    x1 = min(max(raw.x1 / width, 0.0), 1.0)
    y1 = min(max(raw.y1 / height, 0.0), 1.0)
    if x1 - x0 < 1e-4 or y1 - y0 < 1e-4:
        return None
    return (x0, y0, x1, y1)


def _centre(box: tuple[float, float, float, float]) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def assign_ids(items: list[tuple[BuildingType, tuple[float, float, float, float]]]) -> list[str]:
    """Deterministic IDs: per type, numbered top-to-bottom then left-to-right
    (centre quantised to 1% so tiny jitter does not reorder). Same image -> same IDs."""
    order = sorted(
        range(len(items)),
        key=lambda i: (items[i][0].value, round(_centre(items[i][1])[1], 2), round(_centre(items[i][1])[0], 2)),
    )
    ids = [""] * len(items)
    counters: dict[BuildingType, int] = {}
    for i in order:
        t = items[i][0]
        counters[t] = counters.get(t, 0) + 1
        ids[i] = f"{t.value}-{counters[t]}"
    return ids


def range_for(
    building_type: BuildingType, calibration: Calibration, width: int, height: int
) -> RangeInfo | None:
    """Verified range in tiles from pinned data. Normalised radii only when calibrated.

    Calibration: tile_px = on-screen width of one tile diamond (corner to corner);
    tile_height_px = its height. A ground circle of R tiles then projects to an ellipse
    with horizontal radius R * tile_px / sqrt(2) and vertical radius scaled by height/width.
    """
    gid = GAMEDATA_ID.get(building_type)
    if gid is None:
        return None
    d = load_gamedata()["defenses"][gid]
    mode = "normal"
    m = d["modes"][mode]
    info = RangeInfo(tiles=m["range"], min_tiles=m.get("minRange"), mode=mode, source=gamedata_source())
    if calibration.calibrated and calibration.tile_px:
        squash = (calibration.tile_height_px / calibration.tile_px) if calibration.tile_height_px else 1.0
        px = m["range"] * calibration.tile_px / math.sqrt(2)
        info.radius_norm_x = round(px / width, 5)
        info.radius_norm_y = round(px * squash / height, 5)
    return info


def _expand(box, factor: float) -> tuple[float, float, float, float]:
    cx, cy = _centre(box)
    hw = (box[2] - box[0]) * factor / 2
    hh = (box[3] - box[1]) * factor / 2
    return (max(cx - hw, 0.0), max(cy - hh, 0.0), min(cx + hw, 1.0), min(cy + hh, 1.0))


def uncertain_zones(markers: Iterable[Detection]) -> list[UncertainZone]:
    """Traps and CC troops are never visible in a scout screenshot. We flag the area
    around high-value targets as *possible* trap zones; this is a heuristic, not a detection."""
    zones: list[UncertainZone] = []
    for m in markers:
        if m.building_type == BuildingType.clan_castle:
            zones.append(
                UncertainZone(
                    id=f"zone-cc-{m.id}",
                    kind="clan_castle_troops",
                    box=_expand(m.box, 3.0),
                    near_marker_id=m.id,
                    reason="Clan Castle troops are unknown until lured; lure radius not verified.",
                )
            )
        if m.building_type in TRAP_ZONE_TYPES:
            zones.append(
                UncertainZone(
                    id=f"zone-traps-{m.id}",
                    kind="possible_traps",
                    box=_expand(m.box, 2.5),
                    near_marker_id=m.id,
                    reason="Traps are hidden; area around a key target is a common trap spot (heuristic).",
                )
            )
    return zones


def sanity_warnings(markers: list[Detection], th: EnemyTownHall) -> list[str]:
    warnings: list[str] = []
    counts: dict[BuildingType, int] = {}
    for m in markers:
        counts[m.building_type] = counts.get(m.building_type, 0) + 1
    for t in sorted(PRIORITY_TYPES, key=lambda t: t.value):
        if counts.get(t, 0) == 0:
            warnings.append(f"No {t.value} detected - check the screenshot and add it if visible.")
    if not th.confirmed:
        warnings.append("Enemy Town Hall level not confirmed by the player.")
    if th.level is not None:
        gd = load_gamedata()["defenses"]
        for t, gid in GAMEDATA_ID.items():
            allowed = gd[gid]["count_per_th"].get(str(th.level), 0)
            n = counts.get(t, 0)
            if n > allowed:
                warnings.append(f"{n} {t.value} marked but TH{th.level} allows {allowed} - check for false positives.")
            elif t in PRIORITY_TYPES and 0 < n < allowed:
                warnings.append(f"{n}/{allowed} {t.value} marked for TH{th.level} - some may be hidden or missed.")
    for m in markers:
        if m.level is not None and th.level is not None and m.building_type in GAMEDATA_ID:
            mx = load_gamedata()["defenses"][GAMEDATA_ID[m.building_type]]["max_level_per_th"].get(str(th.level))
            if mx is not None and m.level > mx:
                warnings.append(f"{m.id} level {m.level} exceeds TH{th.level} max {mx}.")
    if not any(m.level_confirmed for m in markers):
        warnings.append("Defense levels are not visible to the detector; levels are unconfirmed.")
    return warnings


def footprint_tiles(t: BuildingType) -> int | None:
    if t in EXTRA_FOOTPRINT:
        return EXTRA_FOOTPRINT[t]
    gid = GAMEDATA_ID.get(t)
    return int(load_gamedata()["defenses"][gid]["size"].split("x")[0]) if gid else None


def estimate_scale(markers: Iterable[Detection], width: int) -> Calibration | None:
    """Approximate on-screen tile width = median(box width px / footprint tiles).

    Measured on 13 real TH13 scans: per-image spread (MAD/median) 9-14%. Boxes hug the drawn
    building, not the full footprint, so the absolute value is approximate. Never sets calibrated=True.
    """
    vals = []
    for m in markers:
        n = footprint_tiles(m.building_type)
        if n and m.certainty != Certainty.uncertain:
            vals.append((m.box[2] - m.box[0]) * width / n)
    if len(vals) < MIN_SCALE_SAMPLES:
        return None
    med = statistics.median(vals)
    spread = statistics.median(abs(v - med) for v in vals) / med
    if spread > MAX_SCALE_SPREAD:
        return None
    return Calibration(
        calibrated=False, tile_px=round(med, 2), method="auto_footprint_estimate", estimated=True,
        spread=round(spread, 3),
    )


def scale_warning(cal: Calibration) -> str | None:
    if cal.calibrated:
        return None
    if cal.estimated and cal.tile_px:
        return (f"Scale estimated from building sizes (~{cal.tile_px:.0f} px per tile, spread "
                f"{(cal.spread or 0):.0%}); calibrate to draw ranges.")
    return "Image scale not calibrated - ranges shown in tiles only, not drawn."


def build_result(
    raws: list[RawDetection],
    width: int,
    height: int,
    image_sha256: str,
    model: ModelInfo | None,
    mode: str = "model",
    calibration: Calibration | None = None,
) -> ScoutResult:
    calibration = calibration or Calibration()
    kept: list[tuple[BuildingType, tuple, RawDetection]] = []
    warnings: list[str] = []
    for r in raws:
        box = normalise_box(r, width, height)
        if box is None:
            continue
        t = DETECTOR_CLASS_MAP.get(r.label, BuildingType.unknown)
        if t is BuildingType.unknown:
            warnings.append(f"Unmapped detector class '{r.label}' kept as unknown.")
        kept.append((t, box, r))
    ids = assign_ids([(t, b) for t, b, _ in kept])
    dets = [
        Detection(
            id=i,
            building_type=t,
            box=b,
            confidence=round(r.confidence, 4),
            raw_label=r.label,
            priority=t in PRIORITY_TYPES,
            range=range_for(t, calibration, width, height),
        )
        for i, (t, b, r) in zip(ids, kept, strict=True)
    ]
    dets.sort(key=lambda d: d.id)
    th_dets = sorted((d for d in dets if d.building_type == BuildingType.town_hall), key=lambda d: -(d.confidence or 0))
    th = EnemyTownHall()
    if th_dets:
        # The detector has ONE Town Hall class ("th13") for every level, so a box tells us where the Town Hall is,
        # never which level. The level stays unknown until the player enters it.
        th = EnemyTownHall(
            level=None,
            marker_id=th_dets[0].id,
            confirmed=False,
            hint=(f"A Town Hall was found (detector class 'th13', conf {th_dets[0].confidence:.2f}), but that class "
                  "looks the same at every level. Enter the enemy Town Hall level."),
        )
        if len(th_dets) > 1:
            warnings.append(f"{len(th_dets)} Town Halls detected - delete the false ones.")
    else:
        warnings.append("No Town Hall detected - player must enter the enemy Town Hall level.")
    if not calibration.calibrated and not calibration.estimated:
        calibration = estimate_scale(dets, width) or calibration
    if (w := scale_warning(calibration)) is not None:
        warnings.append(w)
    warnings += sanity_warnings(dets, th)
    scan_id = "scan-" + hashlib.sha256(
        (image_sha256 + (model.name if model else "") + (model.revision or "" if model else "")).encode()
    ).hexdigest()[:12]
    return ScoutResult(
        scan_id=scan_id,
        mode=mode,
        image=ImageInfo(width=width, height=height, sha256=image_sha256),
        detections=dets,
        uncertain_zones=uncertain_zones(dets),
        enemy_town_hall=th,
        calibration=calibration,
        model=model,
        warnings=warnings,
        credits=CREDITS,
    )
