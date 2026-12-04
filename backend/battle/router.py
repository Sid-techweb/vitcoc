"""FastAPI router for the Battle workflow. Siva registers it:

    from backend.battle.router import router as battle_router
    app.include_router(battle_router)

Errors are explicit: an unavailable model is a 503 with a visible message, never a silent fixture.
"""
from __future__ import annotations

import os
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .agents import ModelOutputInvalid
from .llm import LLMClient, LLMUnavailable, build_default_client
from .pipeline import run_pipeline
from .ratelimit import rate_limited
from .schemas import BattleResponse, PlanRequest, ReviewRequest
from .town_hall_defaults import player_state_for_town_hall
from .village_adapter import PlayerStateIncomplete, VillagePlayer, player_state_from_village

router = APIRouter(prefix="/api/battle", tags=["battle"])


class VillageRequest(BaseModel):
    """Body of /player-from-village. `snapshot` is validated by the adapter, which reports what is missing."""

    model_config = ConfigDict(extra="forbid")
    snapshot: dict
    troop_capacity: int | None = Field(default=None, ge=0, le=1000)
    spell_capacity: int | None = Field(default=None, ge=0, le=100)


def get_llm_factory() -> Callable[[], LLMClient]:
    """Overridable in tests. The client is built inside the handler, after the body validates (422 before 503)."""
    return build_default_client


def _run(factory: Callable[[], LLMClient], req: PlanRequest, plan=None) -> BattleResponse:
    try:
        return run_pipeline(factory(), req, existing_plan=plan)
    except ModelOutputInvalid as exc:
        raise HTTPException(status_code=502, detail={"error": "model_output_invalid", "message": str(exc)}) from exc
    except LLMUnavailable as exc:
        raise HTTPException(status_code=503, detail={"error": "model_unavailable", "message": str(exc)}) from exc


@router.get("/status")
def status() -> dict:
    """Reports configuration state only. Never returns the key."""
    return {
        "fixture_mode": os.environ.get("BATTLE_FIXTURE_MODE") == "1",
        "model_configured": bool(os.environ.get("GROQ_API_KEY") or os.environ.get("LLM_BASE_URL"))
        and bool(os.environ.get("LLM_MODEL")),
        "model": os.environ.get("LLM_MODEL") or None,
        "server": "local" if os.environ.get("LLM_BASE_URL") else "groq",
    }


@router.post("/plan", response_model=BattleResponse, dependencies=[Depends(rate_limited)])
def plan(req: PlanRequest, factory: Callable[[], LLMClient] = Depends(get_llm_factory)) -> BattleResponse:
    """Tactician -> Python checks -> Critic -> at most one revision."""
    return _run(factory, req)


@router.post("/review", response_model=BattleResponse, dependencies=[Depends(rate_limited)])
def review(req: ReviewRequest, factory: Callable[[], LLMClient] = Depends(get_llm_factory)) -> BattleResponse:
    """Re-review an existing plan against changed state (e.g. a hero marked unavailable)."""
    base = PlanRequest(mode=req.mode, confirmed_map=req.confirmed_map, player=req.player, plan_version=req.plan_version)
    return _run(factory, base, plan=req.plan)


@router.post("/player-from-village", response_model=VillagePlayer)
def player_from_village(body: VillageRequest) -> VillagePlayer:
    """Village snapshot -> Battle player state. Body: {snapshot, troop_capacity?, spell_capacity?}.

    A 422 lists exactly what the snapshot lacks (for example no Army Camp), so the screen can ask the player.
    """
    try:
        return player_state_from_village(
            body.snapshot, troop_capacity=body.troop_capacity, spell_capacity=body.spell_capacity
        )
    except PlayerStateIncomplete as exc:
        raise HTTPException(422, {"missing": exc.missing}) from exc
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(422, f"invalid snapshot: {exc}") from exc


@router.get("/player-for-town-hall/{town_hall}", response_model=VillagePlayer)
def player_for_town_hall(town_hall: int) -> VillagePlayer:
    """Default attacker state for a Town Hall (TH1-TH12): the troops, spells, heroes and capacity that Town Hall can
    field, from the pinned game data. An assumption, not a real account; the response notes say so."""
    try:
        return player_state_for_town_hall(town_hall)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
