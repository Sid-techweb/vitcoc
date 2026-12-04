"""Tactician and Critic: build evidence, call the shared model, validate with Pydantic."""
from __future__ import annotations

import json
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from . import rules
from .llm import LLMClient, LLMUnavailable
from .prompts import CRITIC_SYSTEM, STRATEGY_ADDENDUM, TACTICIAN_REVISION_ADDENDUM, TACTICIAN_SYSTEM
from .schemas import (
    ConfirmedMap,
    CriticOutput,
    Issue,
    Mode,
    Plan,
    PlayerState,
    Severity,
    TacticianOutput,
)

T = TypeVar("T", bound=BaseModel)


class ModelOutputInvalid(LLMUnavailable):
    """The model answered, but not with a valid object even after one repair attempt."""


def _call_validated(llm: LLMClient, role: str, system: str, user: str, model: type[T]) -> tuple[T, int]:
    """Call the model; on a schema failure retry once with the validation error. Returns (obj, calls)."""
    raw = llm.complete_json(role, system, user)
    try:
        return model.model_validate(raw), 1
    except ValidationError as err:
        repair = (
            user
            + "\n\nYour previous reply failed validation. Fix these errors and return the full JSON again:\n"
            + err.json(include_url=False, include_input=False)[:1500]
        )
    raw2 = llm.complete_json(role, system, repair)
    try:
        return model.model_validate(raw2), 2
    except ValidationError as err:
        raise ModelOutputInvalid(f"{role} output failed schema validation twice: {err.error_count()} errors") from err


def _map_view(cmap: ConfirmedMap) -> dict:
    return {
        "enemy_town_hall": cmap.enemy_town_hall,
        "map_version": cmap.map_version,
        "uncertain_trap_zone_count": sum(1 for m in cmap.markers if m.type.value == "trap_zone"),
        "markers": [
            {
                "id": m.id,
                "type": m.type.value,
                "center": [round(c, 3) for c in m.center],
                "level": m.level,
                "uncertain": m.uncertain,
            }
            for m in cmap.markers
            if m.type.value not in ("other", "trap_zone")  # prompt bloat / always-uncertain; Python still validates refs
        ],
    }


def _player_view(player: PlayerState) -> dict:
    return {
        "attacker_town_hall": player.attacker_town_hall,
        "troop_capacity": player.troop_capacity,
        "spell_capacity": player.spell_capacity,
        "unlocked_troops": player.unlocked_troops,
        "unlocked_spells": player.unlocked_spells,
        "heroes": {k: v.model_dump() for k, v in player.heroes.items()},
        "live_inventory": player.live_inventory.model_dump() if player.live_inventory else None,
        "snapshot_at": player.snapshot_at,
        "is_sample_data": player.is_sample_data,
    }


def _housing_view(player: PlayerState) -> dict:
    return {
        "troops": {n: rules.housing_space("troops", n) for n in player.unlocked_troops},
        "spells": {n: rules.housing_space("spells", n) for n in player.unlocked_spells},
    }


def run_tactician(
    llm: LLMClient,
    mode: Mode,
    cmap: ConfirmedMap,
    player: PlayerState,
    previous_plan: Plan | None = None,
    issues: list[Issue] | None = None,
    strategy_hint: dict[str, str] | None = None,
) -> tuple[Plan, int]:
    payload = {
        "mode": mode,
        "confirmed_map": _map_view(cmap),
        "player": _player_view(player),
        "housing_space": _housing_view(player),
        "python": {"threat_overlaps": rules.threat_overlaps(cmap), "entry_side_exposure": rules.entry_side_exposure(cmap)},
    }
    system = TACTICIAN_SYSTEM
    if strategy_hint:
        payload["strategy_hint"] = {k: str(v)[:300] for k, v in strategy_hint.items()}
        system += STRATEGY_ADDENDUM
    role = "tactician"
    if previous_plan is not None:
        role = "revision"
        system += TACTICIAN_REVISION_ADDENDUM
        payload["previous_plan"] = previous_plan.model_dump(mode="json")
        payload["issues"] = [i.model_dump(mode="json") for i in (issues or [])]
    out, calls = _call_validated(llm, role, system, json.dumps(payload), TacticianOutput)
    return out.plan, calls


def run_critic(
    llm: LLMClient,
    mode: Mode,
    cmap: ConfirmedMap,
    player: PlayerState,
    plan: Plan,
    python_issues: list[Issue],
) -> tuple[CriticOutput, int]:
    t, s = rules.army_housing(plan.army.troops, plan.army.spells)
    payload = {
        "mode": mode,
        "confirmed_map": _map_view(cmap),
        "original_player_inventory": _player_view(player),
        "plan": plan.model_dump(mode="json"),
        "python": {
            "issues": [i.model_dump(mode="json") for i in python_issues],
            "threat_overlaps": rules.threat_overlaps(cmap),
            "entry_side_exposure": rules.entry_side_exposure(cmap),
            "army_housing": {"troops": t, "spells": s},
        },
    }
    out, calls = _call_validated(llm, "critic", CRITIC_SYSTEM, json.dumps(payload), CriticOutput)
    return out, calls


EXPOSURE_WORDS = ("EXPOS", "PATH", "OVERLAP", "FUNNEL", "ENTRY", "THREAT", "UNADDRESSED", "COVER", "RANGE")


def _mentioned_marker_ids(text: str, cmap: ConfirmedMap) -> set[str]:
    return {m.id for m in cmap.markers if m.id in text}


def _python_confirms_exposure(issue: Issue, plan: Plan, cmap: ConfirmedMap) -> bool:
    """True only when Python's own overlap check covers the same step and the same markers."""
    step = next((s for s in plan.steps if s.id == issue.step_id), None)
    if step is None:
        return False
    ids = _mentioned_marker_ids(issue.reason, cmap) | set(step.marker_ids)
    return any(o["a"] in ids and o["b"] in ids for o in rules.threat_overlaps(cmap))


def sanitize_critic_issues(out: CriticOutput, plan: Plan, cmap: ConfirmedMap | None = None) -> list[Issue]:
    """Force source=critic, drop unknown step ids, and demote blockers Python cannot verify.

    - Exposure / pathing / overlap blockers stay blockers only if Python's overlap check flags the same step
      and the same marker ids; otherwise they become warnings (the Critic only sees boxes, no real scale).
    - Anything that rests on an uncertain marker (trap zones, uncertain detections) can only warn.
    """
    valid = {s.id for s in plan.steps}
    cleaned = []
    for i in out.issues:
        sid = i.step_id if i.step_id in valid else None
        reason = i.reason if i.step_id in valid or i.step_id is None else f"{i.reason} (critic named unknown step '{i.step_id}')"
        item = i.model_copy(update={"step_id": sid, "reason": reason, "source": "critic"})
        if cmap is not None and item.severity == Severity.blocker:
            mentioned = _mentioned_marker_ids(item.reason, cmap)
            uncertain = any(cmap.marker(m).uncertain for m in mentioned)
            is_exposure = any(w in item.code.upper() for w in EXPOSURE_WORDS)
            if uncertain:
                item = item.model_copy(update={"severity": Severity.warning, "reason": item.reason + " (warning only: depends on an uncertain marker)"})
            elif is_exposure and not _python_confirms_exposure(item, plan, cmap):
                item = item.model_copy(update={"severity": Severity.warning, "reason": item.reason + " (warning only: not confirmed by Python overlap check)"})
        cleaned.append(item)
    return cleaned
