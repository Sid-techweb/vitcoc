"""API for the Clash AI frontend: projects (screenshots), saved armies, capabilities and workflow steps.

Detect runs the Scout detector on the stored screenshot. Plan runs the Battle pipeline (Tactician -> Python checks ->
Critic -> one revision) on the detected map and the player's own army. Steps without a backend return 501.
"""
from __future__ import annotations

import hashlib
import io
from typing import Literal

from fastapi import APIRouter, Body, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import ValidationError

from . import build, store
from .army import Army, ArmyReport, validate, to_player_state
from ..uploads import UploadTooLarge, read_limited

router = APIRouter(prefix="/api", tags=["projects"])

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000
MIN_SIDE, MAX_SIDE = 480, 8192
TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
STEP_MILESTONES = {"strategy": "M4"}


# ------------------------------------------------------------------ helpers
def _get(pid: str) -> dict:
    p = store.load_project(pid)
    if p is None:
        raise HTTPException(404, "That project no longer exists.")
    return p


def _inspect(data: bytes, filename: str) -> tuple[dict, str, bytes]:
    if not data:
        raise HTTPException(400, "This file is empty.")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"{filename} is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    try:
        img = Image.open(io.BytesIO(data))
        fmt = (img.format or "").upper()
        ctype = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}.get(fmt)
        if ctype is None:
            raise HTTPException(415, f"{filename} is not a PNG, JPEG or WebP image.")
        if img.width * img.height > MAX_PIXELS:
            raise HTTPException(413, f"{filename} has too many pixels to process.")
        img.load()
        img = ImageOps.exif_transpose(img)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(415, f"{filename} could not be read as a PNG, JPEG or WebP image.") from None
    w, h = img.size
    scale = 1.0
    if min(w, h) < MIN_SIDE:
        scale = MIN_SIDE / min(w, h)  # small screenshots are enlarged to the minimum size
    elif max(w, h) > MAX_SIDE:
        scale = MAX_SIDE / max(w, h)  # huge ones are shrunk
    if scale != 1.0:
        img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
        w, h = max(1, round(w * scale)), max(1, round(h * scale))
        img = img.resize((w, h), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        data, ctype = buf.getvalue(), "image/png"
    sha = hashlib.sha256(data).hexdigest()
    return {
        "filename": filename or "screenshot", "content_type": ctype, "width": w, "height": h,
        "bytes": len(data), "sha256": sha, "uploaded_at": store.now(),
    }, TYPES[ctype], data


def _public(p: dict) -> dict:
    shot = p.get("screenshot")
    out = {k: p.get(k) for k in ("id", "kind", "created_at", "updated_at", "army")}
    out["screenshot"] = {**shot, "url": f"/api/projects/{p['id']}/screenshot?v={shot['sha256'][:10]}"} if shot else None
    return out


async def _store_shot(p: dict, file: UploadFile) -> None:
    try:
        data = await read_limited(file, MAX_BYTES)
    except UploadTooLarge as exc:
        filename = file.filename or "screenshot"
        raise HTTPException(413, f"{filename} is larger than {MAX_BYTES // (1024 * 1024)} MB.") from exc
    meta, ext, data = _inspect(data, file.filename or "screenshot")
    store.write_screenshot(p["id"], data, ext)
    p["screenshot"] = meta
    p.pop("detection", None)  # a new image invalidates earlier detections and plans
    p.pop("plan", None)
    store.save_project(p)


# ------------------------------------------------------------------ capabilities
@router.get("/capabilities")
def capabilities() -> dict:
    return {
        "milestone": "M3",
        "upload": True,
        "army_builder": True,
        "detection": True,
        "corrections": False,
        "analysis": True,
        "strategy": False,
        "attack_plan": True,
        "layout_generation": True,
        "upcoming": {"corrections": "M4", **STEP_MILESTONES},
        "limits": {"max_bytes": MAX_BYTES, "min_side": MIN_SIDE, "max_side": MAX_SIDE, "types": list(TYPES)},
    }


@router.get("/catalog/{town_hall}")
def army_catalog(town_hall: int) -> dict:
    """Troops, spells, heroes and army-building limits for one Town Hall (1-12)."""
    from .catalog import catalog

    try:
        return catalog(town_hall)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# ------------------------------------------------------------------ projects
@router.post("/projects", status_code=201)
async def create_project(file: UploadFile = File(...), kind: Literal["attack", "build"] = Form(...)) -> dict:
    p = {"id": store.new_id(), "kind": kind, "created_at": store.now(), "screenshot": None, "army": None}
    await _store_shot(p, file)
    return _public(p)


@router.get("/projects/{pid}")
def get_project(pid: str) -> dict:
    return _public(_get(pid))


@router.delete("/projects/{pid}", status_code=204)
def delete_project(pid: str) -> Response:
    if not store.delete_project(pid):
        raise HTTPException(404, "That project no longer exists.")
    return Response(status_code=204)


@router.put("/projects/{pid}/screenshot")
async def replace_screenshot(pid: str, file: UploadFile = File(...)) -> dict:
    p = _get(pid)
    await _store_shot(p, file)
    return _public(p)


@router.get("/projects/{pid}/screenshot")
def get_screenshot(pid: str):
    path = store.screenshot_path(pid)
    p = store.load_project(pid)
    if path is None or p is None or not p.get("screenshot"):
        raise HTTPException(404, "No screenshot stored.")
    return FileResponse(path, media_type=p["screenshot"]["content_type"], headers={"Cache-Control": "private, max-age=3600"})


@router.put("/projects/{pid}/army")
def attach_army(pid: str, body: dict = Body(...)) -> dict:
    p = _get(pid)
    try:
        army = Army.model_validate(body.get("army"))
    except ValidationError:
        raise HTTPException(422, "The army is not in the expected shape.") from None
    report = validate(army)
    if not report.valid:
        raise HTTPException(422, "The army has errors: " + "; ".join(i.message for i in report.issues if i.severity == "error"))
    p["army"] = {"source_id": body.get("source_id"), "attached_at": store.now(), "army": army.model_dump()}
    p.pop("plan", None)
    store.save_project(p)
    return _public(p)


# ------------------------------------------------------------------ armies
def _saved(a: dict) -> dict:
    return a


@router.post("/armies/validate", response_model=ArmyReport)
def validate_army(army: Army) -> ArmyReport:
    return validate(army)


@router.get("/armies")
def list_armies() -> list[dict]:
    return sorted(store.list_armies(), key=lambda a: a["updated_at"], reverse=True)


def _valid_army(army: Army) -> Army:
    report = validate(army)
    if not report.valid:
        raise HTTPException(422, "The army has errors: " + "; ".join(i.message for i in report.issues if i.severity == "error"))
    return army


@router.post("/armies", status_code=201)
def create_army(army: Army) -> dict:
    _valid_army(army)
    items = store.list_armies()
    item = {"id": store.new_id(), "created_at": store.now(), "updated_at": store.now(), "army": army.model_dump()}
    store.save_armies(items + [item])
    return item


def _find(items: list[dict], aid: str) -> dict:
    found = next((a for a in items if a["id"] == aid), None)
    if found is None:
        raise HTTPException(404, "That saved army no longer exists.")
    return found


@router.put("/armies/{aid}")
def update_army(aid: str, army: Army) -> dict:
    _valid_army(army)
    items = store.list_armies()
    item = _find(items, aid)
    item["army"], item["updated_at"] = army.model_dump(), store.now()
    store.save_armies(items)
    return item


@router.post("/armies/{aid}/duplicate", status_code=201)
def duplicate_army(aid: str) -> dict:
    items = store.list_armies()
    src = _find(items, aid)
    army = {**src["army"], "name": (src["army"]["name"] + " copy")[:40]}
    item = {"id": store.new_id(), "created_at": store.now(), "updated_at": store.now(), "army": army}
    store.save_armies(items + [item])
    return item


@router.delete("/armies/{aid}", status_code=204)
def delete_army(aid: str) -> Response:
    items = store.list_armies()
    _find(items, aid)
    store.save_armies([a for a in items if a["id"] != aid])
    return Response(status_code=204)


# ------------------------------------------------------------------ workflow steps
@router.post("/projects/{pid}/detect")
def detect(pid: str) -> dict:
    from ..scout.detector import DetectorUnavailable
    from ..scout.service import BadImage, scan

    p = _get(pid)
    path = store.screenshot_path(pid)
    if path is None:
        raise HTTPException(409, "Upload a screenshot first.")
    try:
        result = scan(path.read_bytes())
    except BadImage as exc:
        raise HTTPException(415, str(exc)) from exc
    except DetectorUnavailable as exc:
        raise HTTPException(503, f"The building detector is unavailable: {exc}") from exc
    p["detection"] = result.model_dump(mode="json")
    p.pop("plan", None)
    store.save_project(p)
    return p["detection"]


@router.get("/projects/{pid}/detect")
def get_detection(pid: str) -> dict:
    p = _get(pid)
    if not p.get("detection"):
        raise HTTPException(404, "No detection has been run yet.")
    return p["detection"]


@router.post("/projects/{pid}/plan")
def plan(pid: str, body: dict = Body(default={})) -> dict:
    from ..battle.agents import ModelOutputInvalid
    from ..battle.llm import LLMUnavailable, build_default_client
    from ..battle.pipeline import run_pipeline
    from ..battle.schemas import PlanRequest
    from ..scout.adapters import NotReadyForBattle, to_battle_confirmed_map, version_number
    from ..scout.edits import EditError, apply_edits
    from ..scout.schemas import ConfirmRequest, ScoutResult

    p = _get(pid)
    if not p.get("detection"):
        raise HTTPException(409, "Detect the buildings first.")
    if not p.get("army"):
        raise HTTPException(409, "Set your army first.")
    th = body.get("enemy_town_hall")
    try:
        scout = ScoutResult.model_validate(p["detection"])
        confirmed = apply_edits(ConfirmRequest(scout=scout, enemy_town_hall_level=th))
        battle_map = to_battle_confirmed_map(confirmed, map_version=version_number(confirmed.map_version))
        req = PlanRequest(mode="live", confirmed_map=battle_map, player=to_player_state(Army.model_validate(p["army"]["army"])),
                          plan_version=int(body.get("plan_version") or 1))
    except NotReadyForBattle as exc:
        raise HTTPException(422, str(exc)) from exc
    except (EditError, ValidationError, ValueError) as exc:
        raise HTTPException(422, f"The detected base cannot be planned yet: {exc}") from exc
    try:
        result = run_pipeline(build_default_client(), req)
    except ModelOutputInvalid as exc:
        raise HTTPException(502, f"The planner returned an unusable plan: {exc}") from exc
    except LLMUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    out = result.model_dump(mode="json")
    p["plan"] = {"enemy_town_hall": th, "result": out}
    store.save_project(p)
    return out


@router.get("/projects/{pid}/plan")
def get_plan(pid: str) -> dict:
    p = _get(pid)
    if not p.get("plan"):
        raise HTTPException(404, "No plan has been generated yet.")
    return p["plan"]["result"]


def _detection_for(p: dict) -> dict:
    """Detection for the stored screenshot, running the detector if it has not run yet."""
    if p.get("detection"):
        return p["detection"]
    return detect(p["id"])


@router.post("/projects/{pid}/analysis")
def analyse_base(pid: str, body: dict = Body(default={})) -> dict:
    p = _get(pid)
    det = _detection_for(p)
    p = _get(pid)
    th = body.get("town_hall")
    out = build.evaluate(build.points_from_detection(det), walls_known=False)
    out["town_hall"] = th
    out["town_hall_note"] = (
        f"This is a Town Hall {th} base, but Clash AI only holds Town Hall 7 data, so the comparison below measures "
        "positions only and the generated base is a Town Hall 7 base." if th and th != 7 else "")
    out["detections"] = len(det["detections"])
    p["analysis"] = out
    store.save_project(p)
    return out


@router.get("/projects/{pid}/analysis")
def get_analysis(pid: str) -> dict:
    p = _get(pid)
    if not p.get("analysis"):
        raise HTTPException(404, "No analysis yet.")
    return p["analysis"]


@router.post("/projects/{pid}/layout")
def make_layout(pid: str, body: dict = Body(default={})) -> dict:
    p = _get(pid)
    seed = int(body.get("seed") or (p.get("layout", {}).get("seed", 0) + 1))
    layout = build.generate(seed)
    layout["analysis"] = build.evaluate(build.points_from_layout(layout), walls_known=True, walls=layout["report"]["walls"])
    p["layout"] = layout
    store.save_project(p)
    return layout


@router.get("/projects/{pid}/layout")
def get_layout(pid: str) -> dict:
    p = _get(pid)
    if not p.get("layout"):
        raise HTTPException(404, "No layout yet.")
    return p["layout"]


@router.post("/projects/{pid}/{step}")
def not_implemented(pid: str, step: Literal["strategy"]):
    _get(pid)
    return JSONResponse(status_code=501, content={
        "detail": f"The {step} step is not built yet.", "milestone": STEP_MILESTONES[step]})
