"""API for the Clash AI frontend: projects (screenshots), saved armies, capabilities and workflow steps.

Detect runs the Scout detector on the stored screenshot. Plan runs the Battle pipeline (Tactician -> Python checks ->
Critic -> one revision) on the detected map and the player's own army. Steps without a backend return 501.
"""
from __future__ import annotations

import hashlib
import io
from typing import Literal

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import ValidationError

from ..battle.ratelimit import rate_limited
from ..rules import MAX_TH, MIN_TH, town_hall, valid_th
from . import build, jobs, jobstages, store
from .strategy import STYLES
from .army import Army, ArmyReport, validate, to_player_state
from ..uploads import UploadTooLarge, read_limited

router = APIRouter(prefix="/api", tags=["projects"])

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000
MIN_SIDE, MAX_SIDE = 480, 8192
TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}


# ------------------------------------------------------------------ helpers
def _get(pid: str) -> dict:
    p = store.load_project(pid)
    if p is None:
        raise HTTPException(404, "That project no longer exists.")
    return p


def _normalized_dimensions(width: int, height: int) -> tuple[int, int]:
    """Check both the source and the proposed output before allocating pixel buffers."""
    if width * height > MAX_PIXELS:
        raise HTTPException(413, "This screenshot has too many pixels to process.")
    shortest, longest = sorted((width, height))
    scale = min(max(1.0, MIN_SIDE / shortest), MAX_SIDE / longest)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    if min(size) < MIN_SIDE:
        raise HTTPException(422, "Crop the screenshot to the base. Its aspect ratio is too wide or tall.")
    if size[0] * size[1] > MAX_PIXELS:
        raise HTTPException(413, "The resized screenshot has too many pixels to process.")
    return size


class _ScreenshotBuffer(io.BytesIO):
    """Limit encoded PNG output to the same byte budget as a Scout upload."""

    def write(self, chunk: bytes) -> int:
        if self.tell() + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "The resized screenshot is too large. Crop the image and try again.")
        return super().write(chunk)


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
        source_size = (img.width, img.height)
        size = _normalized_dimensions(*source_size)
        img.load()
        img = ImageOps.exif_transpose(img)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(415, f"{filename} could not be read as a PNG, JPEG or WebP image.") from None
    w, h = img.size
    if img.size != source_size:  # EXIF rotation swapped the axes.
        size = (size[1], size[0])
    if size != img.size:
        w, h = size
        img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
        img = img.resize((w, h), Image.LANCZOS)
        with _ScreenshotBuffer() as buf:
            img.save(buf, "PNG")
            data, ctype = buf.getvalue(), "image/png"
    sha = hashlib.sha256(data).hexdigest()
    return {
        "filename": filename or "screenshot", "content_type": ctype, "width": w, "height": h,
        "bytes": len(data), "sha256": sha, "uploaded_at": store.now(),
    }, TYPES[ctype], data


def _public(p: dict) -> dict:
    shot = p.get("screenshot")
    out = {k: p.get(k) for k in ("id", "kind", "created_at", "updated_at", "army", "town_hall", "enemy_town_hall", "war", "strategy_choice")}
    out["screenshot"] = {**shot, "url": f"/api/projects/{p['id']}/screenshot?v={shot['sha256'][:10]}"} if shot else None
    return out


async def _read_shot(file: UploadFile) -> tuple[dict, str, bytes]:
    try:
        data = await read_limited(file, MAX_BYTES)
    except UploadTooLarge as exc:
        filename = file.filename or "screenshot"
        raise HTTPException(413, f"{filename} is larger than {MAX_BYTES // (1024 * 1024)} MB.") from exc
    return _inspect(data, file.filename or "screenshot")


def _stale(what: str) -> HTTPException:
    return HTTPException(409, f"The project changed while {what} was running, so that result was discarded. Run it again.")


# ------------------------------------------------------------------ capabilities
@router.get("/capabilities")
def capabilities() -> dict:
    return {
        "milestone": "M3",
        "upload": True,
        "army_builder": True,
        "detection": True,
        "corrections": True,
        "analysis": True,
        "strategy": True,
        "attack_plan": True,
        "layout_generation": True,
        "upcoming": {},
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
async def create_project(file: UploadFile = File(...), kind: Literal["attack", "build"] = Form(...),
                         town_hall: int | None = Form(None)) -> dict:
    if town_hall is not None and not valid_th(town_hall):
        raise HTTPException(422, f"Town Hall must be between {MIN_TH} and {MAX_TH}.")
    meta, ext, data = await _read_shot(file)
    p = {"id": store.new_id(), "kind": kind, "created_at": store.now(), "screenshot": meta, "army": None}
    if town_hall is not None:  # Defense: the base's Town Hall. Attack keeps the enemy's Town Hall separate.
        p["enemy_town_hall" if kind == "attack" else "town_hall"] = town_hall
    store.create_project(p, data, ext)
    if kind == "attack":
        jobs.kick(p["id"])  # start finding buildings straight away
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
    _get(pid)
    meta, ext, data = await _read_shot(file)
    p = store.replace_screenshot(pid, data, ext, meta)  # also drops the detection, analysis and plan of the old image
    if p is None:
        raise HTTPException(404, "That project no longer exists.")
    jobs.kick(pid)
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
    _get(pid)
    try:
        army = Army.model_validate(body.get("army"))
    except ValidationError:
        raise HTTPException(422, "The army is not in the expected shape.") from None
    report = validate(army)
    if not report.valid:
        raise HTTPException(422, "The army has errors: " + "; ".join(i.message for i in report.issues if i.severity == "error"))
    p = store.set_army(pid, {"source_id": body.get("source_id"), "attached_at": store.now(), "army": army.model_dump()})
    if p is None:
        raise HTTPException(404, "That project no longer exists.")
    jobs.kick(pid)  # a new army means a new strategy and a new review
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
    expect = store.versions(p, store.DERIVED_FROM["detection"])
    path = store.screenshot_path(pid)
    if path is None:
        raise HTTPException(409, "Upload a screenshot first.")
    try:
        result = scan(path.read_bytes())
    except BadImage as exc:
        raise HTTPException(415, str(exc)) from exc
    except DetectorUnavailable as exc:
        raise HTTPException(503, f"The building detector is unavailable: {exc}") from exc
    saved = store.commit_result(pid, "detection", result.model_dump(mode="json"), expect)
    if saved is None:
        raise _stale("detection")
    return saved["detection"]


@router.get("/projects/{pid}/detect")
def get_detection(pid: str) -> dict:
    detection = store.current_result(_get(pid), "detection")
    if not detection:
        raise HTTPException(404, "No detection has been run yet.")
    return detection


@router.post("/projects/{pid}/plan", dependencies=[Depends(rate_limited)])
def plan(pid: str, body: dict = Body(default={})) -> dict:
    from ..battle.agents import ModelOutputInvalid
    from ..battle.llm import LLMUnavailable, build_default_client
    from ..battle.pipeline import run_pipeline
    from ..battle.schemas import PlanRequest
    from ..scout.adapters import NotReadyForBattle, to_battle_confirmed_map, version_number
    from ..scout.edits import EditError, apply_edits
    from ..scout.schemas import ConfirmRequest, ScoutResult

    p = _get(pid)
    detection = store.current_result(p, "detection")
    if not detection:
        raise HTTPException(409, "Detect the buildings first.")
    if not p.get("army"):
        raise HTTPException(409, "Set your army first.")
    expect = store.versions(p, store.DERIVED_FROM["plan"])  # the inputs this plan is computed from
    th = body.get("enemy_town_hall")
    try:
        scout = ScoutResult.model_validate(detection)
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
    if store.commit_result(pid, "plan", {"enemy_town_hall": th, "result": out}, expect) is None:
        raise _stale("planning")
    return out


@router.get("/projects/{pid}/plan")
def get_plan(pid: str) -> dict:
    plan_record = store.current_result(_get(pid), "plan")
    if not plan_record:
        raise HTTPException(404, "No plan has been generated yet.")
    return plan_record["result"]


@router.put("/projects/{pid}/town-hall")
def set_town_hall(pid: str, body: dict = Body(...)) -> dict:
    """Defense: the Town Hall of the base being analysed and generated. Changing it drops the old analysis and layout."""
    _get(pid)
    th = body.get("town_hall")
    if not valid_th(th):
        raise HTTPException(422, f"Town Hall must be a whole number from {MIN_TH} to {MAX_TH}.")
    p = store.set_town_hall(pid, th)
    if p is None:
        raise HTTPException(404, "That project no longer exists.")
    return _public(p)


LEGACY_BUILD_TH = 7
STYLE_IDS = frozenset(STYLES)


def _build_th(p: dict, body: dict) -> int:
    th = body.get("town_hall", p.get("town_hall"))
    if th is None:
        th = LEGACY_BUILD_TH  # projects saved before the Town Hall picker existed were all Town Hall 7
    if not valid_th(th):
        raise HTTPException(422, f"Town Hall must be a whole number from {MIN_TH} to {MAX_TH}.")
    if th != p.get("town_hall"):
        p = store.set_town_hall(p["id"], th) or p
    return th


@router.post("/projects/{pid}/analysis")
def analyse_base(pid: str, body: dict = Body(default={})) -> dict:
    p = _get(pid)
    th = _build_th(p, body)
    p = _get(pid)
    if not store.current_result(p, "detection"):
        detect(pid)  # runs the detector and stores it; raises 409 if the screenshot changed meanwhile
        p = _get(pid)
    det = store.current_result(p, "detection")
    if not det:
        raise _stale("detection")
    expect = store.versions(p, store.DERIVED_FROM["analysis"])
    pts = build.points_from_detection(det)
    out = build.evaluate(pts, walls_known=False, th=th)
    out["town_hall"] = th
    out["rules_status"] = town_hall(th)["status"]
    out["defence_counts"] = build.compare_counts(th, pts)
    out["town_hall_note"] = (f"Town Hall {th} data is provisional ({town_hall(th)['gaps'][0]})" if out["rules_status"] != "verified" else "")
    out["detections"] = len(det["detections"])
    if store.commit_result(pid, "analysis", out, expect) is None:
        raise _stale("analysis")
    return out


@router.get("/projects/{pid}/analysis")
def get_analysis(pid: str) -> dict:
    analysis = store.current_result(_get(pid), "analysis")
    if not analysis:
        raise HTTPException(404, "No analysis yet.")
    return analysis


@router.post("/projects/{pid}/layout")
def make_layout(pid: str, body: dict = Body(default={})) -> dict:
    p = _get(pid)
    th = _build_th(p, body)
    p = _get(pid)
    expect = store.versions(p, store.DERIVED_FROM["layout"])
    seed = int(body.get("seed") or ((store.current_result(p, "layout") or {}).get("seed", 0) + 1))
    layout = build.generate(th, seed)
    layout["analysis"] = build.evaluate(build.points_from_layout(layout), walls_known=True, walls=layout["report"]["walls"], th=th)
    uploaded = store.current_result(p, "analysis")  # same Town Hall: the analysis is dropped when it changes
    layout["comparison"] = {"town_hall": th, "uploaded": uploaded, "generated": layout["analysis"],
                            "same_town_hall": True if uploaded is None else uploaded.get("town_hall") == th}
    if store.commit_result(pid, "layout", layout, expect) is None:  # reloads, so a newer upload or Town Hall change survives
        raise _stale("layout generation")
    return layout


@router.get("/projects/{pid}/layout")
def get_layout(pid: str) -> dict:
    layout = store.current_result(_get(pid), "layout")
    if not layout:
        raise HTTPException(404, "No layout yet.")
    return layout


# ------------------------------------------------------------------ War Room (Attack): inputs the player supplies
def _attack(pid: str) -> dict:
    p = _get(pid)
    if p.get("kind") != "attack":
        raise HTTPException(409, "This is a Defense project; the War Room steps belong to Attack projects.")
    return p


@router.put("/projects/{pid}/enemy-town-hall")
def set_enemy_town_hall(pid: str, body: dict = Body(...)) -> dict:
    """The ENEMY base's Town Hall, entered by the player (the detector cannot read it). Separate from the player's own."""
    _attack(pid)
    th = body.get("town_hall")
    if not valid_th(th):
        raise HTTPException(422, f"Town Hall must be a whole number from {MIN_TH} to {MAX_TH}.")
    p = store.set_enemy_town_hall(pid, th)
    jobs.kick(pid)
    return _public(p)


@router.put("/projects/{pid}/map")
def save_map_corrections(pid: str, body: dict = Body(...)) -> dict:
    """Save the player's corrections to what Scout found (add a missed Town Hall or Clan Castle, move or delete boxes),
    once, with the project. Optional `acknowledged_missing`: types the player says are not visible."""
    from pydantic import TypeAdapter

    from ..scout.edits import EditError, apply_edits
    from ..scout.schemas import ConfirmRequest, MarkerEdit, ScoutResult

    p = _attack(pid)
    det = store.current_result(p, "detection")
    if not det:
        raise HTTPException(409, "The buildings have not been detected yet.")
    try:
        edits = TypeAdapter(list[MarkerEdit]).validate_python(body.get("edits", []))
    except ValidationError:
        raise HTTPException(422, "A correction is not in the expected shape.") from None
    ack = [t for t in body.get("acknowledged_missing", []) if t in jobstages.PRIORITY_MISSING]
    try:
        apply_edits(ConfirmRequest(scout=ScoutResult.model_validate(det), edits=edits,
                                   enemy_town_hall_level=p.get("enemy_town_hall") or None))  # dry run: refuses a bad edit
    except EditError as exc:
        raise HTTPException(422, str(exc)) from exc
    saved = {"edits": [e.model_dump(mode="json") for e in edits], "acknowledged_missing": ack,
             "calibration": body.get("calibration"), "saved_at": store.now()}
    p = store.set_map_edits(pid, saved)
    jobs.kick(pid)
    return _public(p)


@router.get("/projects/{pid}/map")
def get_map(pid: str) -> dict:
    """The corrected enemy map: markers, ranges, warnings and possible trap zones. Works as soon as the buildings were
    detected, even before the enemy Town Hall is set (then `ready` is false and `missing` says what is needed)."""
    p = _attack(pid)
    det = store.current_result(p, "detection")
    if not det:
        raise HTTPException(404, "The buildings have not been detected yet.")
    saved = p.get("map_edits") or {}
    cur = store.current_result(p, "map")
    if cur:
        return {**cur, "ready": not cur["missing"], "saved_edits": saved}
    from ..scout.core import sanity_warnings  # noqa: F401
    from ..scout.edits import apply_edits
    from ..scout.schemas import ConfirmRequest, ScoutResult

    cm = apply_edits(ConfirmRequest.model_validate({"scout": ScoutResult.model_validate(det), "edits": saved.get("edits", []),
                                                    "enemy_town_hall_level": p.get("enemy_town_hall"),
                                                    "calibration": saved.get("calibration")}))
    present = {m.building_type.value for m in cm.markers}
    ack = set(saved.get("acknowledged_missing", []))
    missing = [t for t in jobstages.PRIORITY_MISSING if t not in present and t not in ack]
    return {"confirmed": cm.model_dump(mode="json"), "battle_map": None, "missing": missing, "ready": False,
            "needs": (["enemy_town_hall"] if not p.get("enemy_town_hall") else []) + missing,
            "warnings": cm.warnings, "saved_edits": saved, "enemy_town_hall": p.get("enemy_town_hall")}


@router.post("/projects/{pid}/detect/manual")
def start_without_detector(pid: str) -> dict:
    """The detector is unavailable or found nothing: start from an empty map the player fills in by hand."""
    from ..scout.core import build_result

    p = _attack(pid)
    shot = p["screenshot"]
    result = build_result([], shot["width"], shot["height"], shot["sha256"], None, mode="model")
    result.warnings.insert(0, "No automatic detection: every marker on this map was placed by the player.")
    expect = store.versions(p, store.DERIVED_FROM["detection"])
    if store.commit_result(pid, "detection", result.model_dump(mode="json"), expect) is None:
        raise _stale("manual start")
    jobs.kick(pid)
    return _public(_get(pid))


@router.put("/projects/{pid}/strategy-choice")
def choose_strategy(pid: str, body: dict = Body(...)) -> dict:
    _attack(pid)
    choice = body.get("strategy")
    if choice is not None and (not isinstance(choice, str) or choice not in STYLE_IDS):
        raise HTTPException(422, "That is not one of the attack styles.")
    p = store.set_strategy_choice(pid, choice)
    jobs.kick(pid)
    return _public(p)


@router.get("/projects/{pid}/strategy")
def get_strategy(pid: str) -> dict:
    strat = store.current_result(_attack(pid), "strategy")
    if not strat:
        raise HTTPException(404, "No strategy yet: it needs the corrected map, the enemy Town Hall and your army.")
    return strat


@router.put("/projects/{pid}/war")
def set_war_facts(pid: str, body: dict = Body(...)) -> dict:
    """Which heroes cannot fight (from the Village Planner or the player). A change re-reviews the existing plan."""
    p = _attack(pid)
    raw = body.get("unavailable_heroes") or {}
    if not isinstance(raw, dict) or len(raw) > 8 or not all(isinstance(k, str) and isinstance(v, str) for k, v in raw.items()):
        raise HTTPException(422, "unavailable_heroes must map hero ids to a reason.")
    known = {h["id"] for h in town_hall(MAX_TH)["heroes"]}
    heroes = {k: v[:200] for k, v in raw.items() if k in known}
    war = {"unavailable_heroes": heroes, "source": str(body.get("source", "player"))[:40], "war_start": body.get("war_start"),
           "war_end": body.get("war_end")}
    if (p.get("war") or {}).get("unavailable_heroes") == heroes:
        return _public(p)  # nothing changed: no new review
    p = store.set_war(pid, war)
    jobs.kick(pid)
    return _public(p)


# ------------------------------------------------------------------ War Room: the job and the current callout
@router.post("/projects/{pid}/run")
def run_war_room(pid: str) -> dict:
    """Start (or reconnect to) the job for this project's current inputs. A second call returns the same job."""
    _attack(pid)
    return jobs.ensure(pid) or {}


@router.get("/projects/{pid}/job")
def get_job(pid: str) -> dict:
    p = _attack(pid)
    job = jobs.resume_if_orphaned(pid)  # a restarted server picks the job back up from the last safe stage
    if job is None:
        job = jobs.ensure(pid) if p.get("screenshot") else None
    return {"job": job, "needs": _needs(_get(pid)), "stages": list(jobs.STAGES)}


def _needs(p: dict) -> list[str]:
    need = []
    if not p.get("enemy_town_hall"):
        need.append("enemy_town_hall")
    if not p.get("army"):
        need.append("army")
    return need


@router.post("/projects/{pid}/job/retry")
def retry_job(pid: str) -> dict:
    _attack(pid)
    return jobs.retry(pid) or jobs.ensure(pid) or {}


@router.put("/projects/{pid}/callout")
def set_current_callout(pid: str, body: dict = Body(...)) -> dict:
    """Remember which raid step the player has reached, so a refresh or restart resumes at the same callout."""
    p = _attack(pid)
    plan_rec = store.current_result(p, "plan")
    if not plan_rec or not plan_rec["result"].get("live_script"):
        raise HTTPException(409, "There is no approved plan with callouts yet.")
    ids = [e["step_id"] for e in plan_rec["result"]["live_script"]["events"]]
    step = body.get("step_id")
    if step is not None and step not in ids:
        raise HTTPException(422, "That step is not in the current plan.")
    done = [s for s in body.get("done", []) if s in ids]
    with store._lock:
        p = store.load_project(pid)
        p["live"] = {"step_id": step, "done": done, "plan_inputs": plan_rec["inputs"], "saved_at": store.now()}
        store.save_project(p)
    return p["live"]


@router.get("/projects/{pid}/callout")
def get_current_callout(pid: str) -> dict:
    p = _attack(pid)
    plan_rec = store.current_result(p, "plan")
    live = p.get("live")
    if not plan_rec or not live or live.get("plan_inputs") != plan_rec.get("inputs"):
        return {"step_id": None, "done": []}  # a new plan starts again at its first callout
    return live
