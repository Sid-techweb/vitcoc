"""The four stages of the War Room job. Each reads the project, computes one result and stores it only if the inputs it
read are still current. They raise jobs.Transient / Blocked / Stale / Fatal; jobs.py decides what that means."""
from __future__ import annotations

from datetime import datetime, timezone

from pydantic import ValidationError

from . import store
from .army import Army, to_player_state
from .jobs import Blocked, Fatal, Stale, Transient

LABEL = {"detect": "Finding buildings in the screenshot", "map": "Applying your corrections to the enemy map",
         "strategy": "Choosing an attack style from your roster", "plan": "Planning and reviewing the attack"}
PRIORITY_MISSING = ("town_hall", "clan_castle")
FIELD = {"detect": "detection", "map": "map", "strategy": "strategy", "plan": "plan"}


def is_current(p: dict, stage: str) -> bool:
    res = store.current_result(p, FIELD[stage])
    if stage == "map":
        return bool(res) and not res.get("missing")
    return bool(res)


def execute(pid: str, stage: str) -> None:
    {"detect": _detect, "map": _map, "strategy": _strategy, "plan": _plan}[stage](pid)


def _load(pid: str) -> dict:
    p = store.load_project(pid)
    if p is None:
        raise Stale()
    return p


def unavailable_heroes(p: dict) -> dict[str, str]:
    return dict((p.get("war") or {}).get("unavailable_heroes") or {})


# --------------------------------------------------------------------------- stages
def _detect(pid: str) -> None:
    from ..scout.detector import DetectorUnavailable
    from ..scout.service import BadImage, scan

    p = _load(pid)
    expect = store.versions(p, store.DERIVED_FROM["detection"])
    path = store.screenshot_path(pid)
    if path is None:
        raise Fatal("There is no screenshot to read. Upload one first.")
    try:
        result = scan(path.read_bytes())
    except BadImage as exc:
        raise Fatal(f"The screenshot could not be read: {exc}") from exc
    except DetectorUnavailable as exc:
        raise Fatal("The building detector is unavailable, so the buildings were not found automatically. Your upload "
                    "and army are saved: you can mark the buildings by hand, or retry when the detector is back. "
                    f"({exc})") from exc
    if store.commit_result(pid, "detection", result.model_dump(mode="json"), expect) is None:
        raise Stale()


def build_map(p: dict) -> dict:
    """Detection + the player's saved corrections + the enemy Town Hall -> the confirmed map and its battle form."""
    from ..scout.adapters import to_battle_confirmed_map, version_number
    from ..scout.edits import EditError, apply_edits
    from ..scout.schemas import ConfirmRequest, ScoutResult

    det = store.current_result(p, "detection")
    th = p.get("enemy_town_hall")
    saved = p.get("map_edits") or {}
    try:
        confirmed = apply_edits(ConfirmRequest.model_validate({
            "scout": ScoutResult.model_validate(det), "edits": saved.get("edits", []), "enemy_town_hall_level": th,
            "calibration": saved.get("calibration")}))
    except EditError as exc:
        raise Fatal(f"One of your corrections no longer matches the screenshot: {exc}") from exc
    present = {m.building_type.value for m in confirmed.markers}
    ack = set(saved.get("acknowledged_missing", []))
    missing = [t for t in PRIORITY_MISSING if t not in present and t not in ack]
    return {
        "confirmed": confirmed.model_dump(mode="json"),
        "battle_map": to_battle_confirmed_map(confirmed, map_version=version_number(confirmed.map_version)),
        "missing": missing,
        "acknowledged_missing": sorted(ack),
        "warnings": confirmed.warnings,
        "enemy_town_hall": th,
        "edits_applied": [e.model_dump() for e in confirmed.edits_applied],
    }


def _map(pid: str) -> None:
    p = _load(pid)
    if not p.get("enemy_town_hall"):
        raise Blocked(["enemy_town_hall"], "Enter the enemy Town Hall level. The detector only finds where it is, not which level it is.")
    expect = store.versions(p, store.DERIVED_FROM["map"])
    result = build_map(p)
    if store.commit_result(pid, "map", result, expect) is None:
        raise Stale()
    if result["missing"]:
        names = " and ".join(m.replace("_", " ") for m in result["missing"])
        raise Blocked(result["missing"], f"Scout did not find the {names}. Mark it on the screenshot once, or confirm it is not visible, and the plan continues.")


def _strategy(pid: str) -> None:
    from . import strategy

    p = _load(pid)
    if not p.get("army"):
        raise Blocked(["army"], "Choose your army so a strategy can be picked from your own troops.")
    mp = store.current_result(p, "map")
    if not mp:
        raise Stale()
    expect = store.versions(p, store.DERIVED_FROM["strategy"])
    army = Army.model_validate(p["army"]["army"])
    out = strategy.rank(army, mp["battle_map"]["markers"], p.get("enemy_town_hall"), set(unavailable_heroes(p)))
    out["attacker_town_hall"] = army.town_hall
    out["enemy_town_hall"] = p.get("enemy_town_hall")
    out["town_hall_gap"] = (p.get("enemy_town_hall") or 0) - army.town_hall
    if store.commit_result(pid, "strategy", out, expect) is None:
        raise Stale()


def _plan(pid: str) -> None:
    from ..battle import pipeline as battle_pipeline
    from ..battle import ratelimit
    from ..battle.agents import ModelOutputInvalid
    from ..battle.llm import LLMUnavailable, build_default_client
    from ..battle.schemas import Plan, PlanRequest
    from . import strategy

    p = _load(pid)
    if not p.get("army"):
        raise Blocked(["army"], "Choose your army first.")
    mp, strat = store.current_result(p, "map"), store.current_result(p, "strategy")
    if not mp or not strat:
        raise Stale()
    expect = store.versions(p, store.DERIVED_FROM["plan"])
    army = Army.model_validate(p["army"]["army"])
    hint = strategy.hint_for(strat, p.get("strategy_choice"))
    try:
        req = PlanRequest(mode="live", confirmed_map=mp["battle_map"],
                          player=to_player_state(army, unavailable_heroes(p)),
                          plan_version=max(1, sum(expect.values())), strategy_hint=hint)
    except (ValidationError, ValueError) as exc:
        raise Fatal(f"The map and army cannot be planned yet: {exc}") from exc
    # Only the war window or hero availability changed: review the plan we already have instead of replanning it.
    prev = p.get("plan")
    existing = None
    if prev and prev.get("result", {}).get("status") == "approved" and _only_war_changed(prev.get("inputs"), expect):
        try:
            existing = Plan.model_validate(prev["result"]["plan"])
        except ValidationError:
            existing = None
    wait = ratelimit.limiter.check("war-room-job")  # the same quota the Battle routes spend
    if wait:
        raise Transient("The planner's request limit is used up.", wait_s=wait)
    try:
        result = battle_pipeline.run_pipeline(build_default_client(), req, existing_plan=existing)
    except LLMUnavailable as exc:
        raise Transient(f"The planning model is unavailable: {exc}") from exc
    except ModelOutputInvalid as exc:
        raise Transient(f"The planning model returned an unusable plan: {exc}") from exc
    out = result.model_dump(mode="json")
    record = {"enemy_town_hall": p.get("enemy_town_hall"), "result": out, "strategy": hint,
              "map_warnings": mp.get("warnings", []), "reviewed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "unavailable_heroes": unavailable_heroes(p), "inputs": dict(expect)}
    if store.commit_result(pid, "plan", record, expect) is None:
        raise Stale()


def _only_war_changed(old: dict | None, new: dict) -> bool:
    return bool(old) and old.get("war_rev") != new.get("war_rev") and all(
        old.get(k) == v for k, v in new.items() if k != "war_rev")
