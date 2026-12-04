"""FastAPI routes for the Scout. Siva registers this router in the app:

    from backend.scout.router import router as scout_router
    app.include_router(scout_router)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import ValidationError

from .adapters import NotReadyForBattle, to_battle_confirmed_map
from .edits import EditError, apply_edits
from .schemas import Calibration, ConfirmedMap, ConfirmRequest, ScoutResult
from .service import MAX_BYTES, BadImage, scan
from ..uploads import UploadTooLarge, read_limited

router = APIRouter(prefix="/api/scout", tags=["scout"])
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@router.post("/scan", response_model=ScoutResult)
async def scan_route(
    image: UploadFile = File(...),
    calibration: Optional[str] = Form(default=None, description="optional Calibration JSON"),
) -> ScoutResult:
    from .detector import DetectorUnavailable

    cal = None
    if calibration:
        try:
            cal = Calibration.model_validate(json.loads(calibration))
        except (ValueError, ValidationError) as exc:
            raise HTTPException(422, f"invalid calibration: {exc}") from exc
    try:
        data = await read_limited(image, MAX_BYTES)
    except UploadTooLarge as exc:
        raise HTTPException(413, f"image is larger than {MAX_BYTES // (1024 * 1024)} MB") from exc
    try:
        return scan(data, calibration=cal)
    except BadImage as exc:
        raise HTTPException(415, str(exc)) from exc
    except DetectorUnavailable as exc:
        raise HTTPException(503, f"Scout detector unavailable: {exc}") from exc


@router.post("/confirm", response_model=ConfirmedMap)
def confirm_route(req: ConfirmRequest) -> ConfirmedMap:
    try:
        return apply_edits(req)
    except EditError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/confirm/battle")
def confirm_for_battle_route(req: ConfirmRequest, map_version: Optional[int] = None) -> dict:
    """Same as /confirm, returned in backend.battle ConfirmedMap shape (ready for /api/battle)."""
    try:
        return to_battle_confirmed_map(apply_edits(req), map_version=map_version)
    except EditError as exc:
        raise HTTPException(409, str(exc)) from exc
    except NotReadyForBattle as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/fixture", response_model=ScoutResult)
def fixture_route() -> ScoutResult:
    """Recorded real detector output for screen development (mode='fixture')."""
    path = FIXTURES / "th13_enemy_base.scout.json"
    if not path.is_file():
        raise HTTPException(404, "fixture not recorded yet")
    res = ScoutResult.model_validate_json(path.read_text(encoding="utf-8"))
    return res.model_copy(update={"mode": "fixture"})
