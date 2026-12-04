"""FastAPI routes for the Village Planner. Siva registers this router in the app:

    from backend.village.router import router as village_router
    app.include_router(village_router)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter

from .pipeline import run, to_shared_review
from .reviewer import review
from .schemas import PlanRequest, PlanResult, Review, ReviewRequest, Schedule

router = APIRouter(prefix="/api/village", tags=["village"])
FIXTURES = Path(__file__).resolve().parent / "fixtures"


class PlanBody(PlanRequest):
    previous: Optional[Schedule] = None  # re-check an existing schedule (e.g. war date moved)


@router.post("/plan", response_model=PlanResult)
def plan_route(body: PlanBody) -> PlanResult:
    return run(PlanRequest(**body.model_dump(exclude={"previous"})), previous=body.previous)


@router.post("/plan/shared")
def plan_shared_route(body: PlanBody) -> dict:
    """Same as /plan, returned in backend.contracts.VillageReview shape."""
    return to_shared_review(plan_route(body))


@router.post("/review", response_model=Review)
def review_route(req: ReviewRequest) -> Review:
    return review(req.snapshot, req.war, req.schedule)


@router.get("/sample")
def sample_route() -> dict:
    """Labelled sample TH12 village + war windows for screen development."""
    load = lambda n: json.loads((FIXTURES / f"{n}.json").read_text(encoding="utf-8"))  # noqa: E731
    return {"snapshot": load("snapshot_th12_sample"), "war": load("war_window"),
            "war_earlier": load("war_window_earlier")}
