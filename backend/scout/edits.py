"""Apply player corrections to a ScoutResult and produce the ConfirmedMap for planning."""
from __future__ import annotations

import hashlib
import json

from .core import estimate_scale, range_for, sanity_warnings, scale_warning, uncertain_zones
from .schemas import (
    PRIORITY_TYPES,
    AddMarker,
    BuildingType,
    Calibration,
    Certainty,
    ConfirmedMap,
    ConfirmMarker,
    ConfirmRequest,
    DeleteMarker,
    Detection,
    EditRecord,
    EnemyTownHall,
    MoveMarker,
    RelabelMarker,
    SetLevel,
)


class EditError(ValueError):
    """An edit refers to a marker that does not exist (or no longer exists)."""


def _map_version(payload: dict) -> str:
    blob = json.dumps(payload, sort_keys=True, default=str).encode()
    return "map-" + hashlib.sha256(blob).hexdigest()[:12]


def apply_edits(req: ConfirmRequest) -> ConfirmedMap:
    scout = req.scout
    calibration = req.calibration or scout.calibration
    w, h = scout.image.width, scout.image.height
    markers: dict[str, Detection] = {d.id: d.model_copy(deep=True) for d in scout.detections}
    records: list[EditRecord] = []

    def get(mid: str) -> Detection:
        if mid not in markers:
            raise EditError(f"marker '{mid}' does not exist (deleted or never detected)")
        return markers[mid]

    for e in req.edits:
        if isinstance(e, AddMarker):
            n = 1
            while f"player-{e.building_type.value}-{n}" in markers:
                n += 1
            mid = f"player-{e.building_type.value}-{n}"
            markers[mid] = Detection(
                id=mid,
                building_type=e.building_type,
                box=e.box,
                confidence=None,
                origin="player",
                certainty=Certainty.user_corrected,
                priority=e.building_type in PRIORITY_TYPES,
                level=e.level,
                level_confirmed=e.level is not None,
            )
            records.append(EditRecord(op="add", id=mid, detail=f"added {e.building_type.value}"))
        elif isinstance(e, MoveMarker):
            m = get(e.id)
            records.append(EditRecord(op="move", id=e.id, detail=f"{list(m.box)} -> {list(e.box)}"))
            m.box = e.box
            m.certainty = Certainty.user_corrected
        elif isinstance(e, RelabelMarker):
            m = get(e.id)
            records.append(EditRecord(op="relabel", id=e.id, detail=f"{m.building_type.value} -> {e.building_type.value}"))
            m.building_type = e.building_type
            m.priority = e.building_type in PRIORITY_TYPES
            m.certainty = Certainty.user_corrected
            m.level, m.level_confirmed = None, False  # old level belonged to the old type
        elif isinstance(e, DeleteMarker):
            get(e.id)
            del markers[e.id]
            records.append(EditRecord(op="delete", id=e.id, detail="removed"))
        elif isinstance(e, SetLevel):
            m = get(e.id)
            records.append(EditRecord(op="set_level", id=e.id, detail=f"{m.level} -> {e.level}"))
            m.level, m.level_confirmed = e.level, True
            if m.certainty == Certainty.detected:
                m.certainty = Certainty.user_confirmed
        elif isinstance(e, ConfirmMarker):
            m = get(e.id)
            if m.certainty == Certainty.detected:
                m.certainty = Certainty.user_confirmed
            records.append(EditRecord(op="confirm", id=e.id, detail="kept as detected"))

    final = sorted(markers.values(), key=lambda d: d.id)
    if not calibration.calibrated:  # player moved/added boxes -> re-estimate (or drop) the scale
        calibration = estimate_scale(final, w) or Calibration()
    for m in final:
        m.range = range_for(m.building_type, calibration, w, h)

    th = scout.enemy_town_hall.model_copy()
    if th.marker_id is not None and th.marker_id not in markers:
        th.marker_id = None
    if th.marker_id is None:
        th_markers = [m for m in final if m.building_type == BuildingType.town_hall]
        th.marker_id = th_markers[0].id if th_markers else None
    if req.enemy_town_hall_level is not None:
        th = EnemyTownHall(
            level=req.enemy_town_hall_level, marker_id=th.marker_id, confirmed=True, hint="Entered by the player."
        )

    payload = {
        "scan_id": scout.scan_id,
        "th": th.model_dump(),
        "cal": calibration.model_dump(),
        "markers": [m.model_dump(exclude={"range"}) for m in final],
    }
    warnings = sanity_warnings(final, th)
    if (sw := scale_warning(calibration)) is not None:
        warnings.append(sw)
    return ConfirmedMap(
        scan_id=scout.scan_id,
        map_version=_map_version(payload),
        image=scout.image,
        enemy_town_hall=th,
        calibration=calibration,
        markers=final,
        uncertain_zones=uncertain_zones(final),
        edits_applied=records,
        warnings=warnings,
    )
