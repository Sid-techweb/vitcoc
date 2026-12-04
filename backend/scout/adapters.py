"""Convert Scout output into the teammates' existing contracts (their files stay untouched):

- shared `backend/contracts.py::ScoutResult`  {width, height, markers[{id, building_type, box, confidence}]}
- battle `backend/battle/schemas.py::ConfirmedMap` {image_width, image_height, enemy_town_hall, map_version,
  markers[{id, type, box, level, confidence, uncertain, player_edited}]}
"""
from __future__ import annotations

from typing import Optional

from .schemas import BuildingType, Certainty, ConfirmedMap, ScoutResult

BATTLE_TYPES = {"air_defense", "inferno_tower", "scattershot", "clan_castle", "town_hall"}
LOW_CONFIDENCE = 0.5


def battle_accepts_scale_fields() -> bool:
    """Battle's schema forbids unknown fields; only send range_tiles / tile_px once it declares them."""
    try:
        from backend.battle import schemas as battle
    except ImportError:
        return False
    return "range_tiles" in battle.Marker.model_fields and "tile_px" in battle.ConfirmedMap.model_fields


class NotReadyForBattle(ValueError):
    """The map cannot be handed to planning yet (e.g. enemy Town Hall unknown)."""


def to_shared_scout_result(res: ScoutResult) -> dict:
    """Shape of backend.contracts.ScoutResult. Player-added markers have no confidence -> 1.0."""
    return {
        "width": res.image.width,
        "height": res.image.height,
        "markers": [
            {
                "id": d.id,
                "building_type": d.building_type.value,
                "box": list(d.box),
                "confidence": d.confidence if d.confidence is not None else 1.0,
            }
            for d in res.detections
        ],
    }


def version_number(map_version: str) -> int:
    """Battle uses an int map_version. Derived from our content hash, so every change -> new number."""
    return int(map_version.removeprefix("map-")[:7], 16) + 1


def to_battle_confirmed_map(
    cm: ConfirmedMap, map_version: Optional[int] = None, scale_fields: Optional[bool] = None
) -> dict:
    """Shape of backend.battle.schemas.ConfirmedMap. Pass `map_version` if the frontend keeps its own counter.

    scale_fields (default: auto-detect) adds `range_tiles` per marker (verified range in tiles, null when
    unknown) and map-level `tile_px` (on-screen width of one tile diamond in original-image pixels:
    player-calibrated, else the labelled estimate, else null).
    """
    if scale_fields is None:
        scale_fields = battle_accepts_scale_fields()
    th = cm.enemy_town_hall
    if th.level is None:
        raise NotReadyForBattle("enemy Town Hall level is unknown - the player must enter it before planning")
    markers = []
    for m in cm.markers:
        t = m.building_type.value if m.building_type.value in BATTLE_TYPES else "other"
        unreviewed = m.certainty == Certainty.detected
        markers.append(
            {
                "id": m.id,
                "type": t,
                "box": list(m.box),
                "level": m.level if m.level_confirmed else None,
                "confidence": m.confidence,
                "uncertain": unreviewed and (m.confidence or 0) < LOW_CONFIDENCE
                or m.building_type == BuildingType.unknown,
                "player_edited": m.certainty in (Certainty.user_corrected, Certainty.user_confirmed),
                **({"range_tiles": m.range.tiles if m.range else None} if scale_fields else {}),
            }
        )
    for z in cm.uncertain_zones:
        if z.kind == "possible_traps":
            markers.append(
                {
                    "id": z.id,
                    "type": "trap_zone",
                    "box": list(z.box),
                    "level": None,
                    "confidence": None,
                    "uncertain": True,
                    "player_edited": False,
                    **({"range_tiles": None} if scale_fields else {}),
                }
            )
    out = {
        "image_width": cm.image.width,
        "image_height": cm.image.height,
        "enemy_town_hall": th.level,
        "markers": markers,
        "map_version": map_version if map_version is not None else version_number(cm.map_version),
    }
    if scale_fields:
        out["tile_px"] = cm.calibration.tile_px
        if battle_accepts_field("tile_px_calibrated"):
            out["tile_px_calibrated"] = cm.calibration.calibrated
    return out


def battle_accepts_field(name: str) -> bool:
    try:
        from backend.battle import schemas as battle
    except ImportError:
        return False
    return name in battle.ConfirmedMap.model_fields
