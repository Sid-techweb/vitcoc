from pathlib import Path
from typing import Literal
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from .battle.router import router as battle_router
from .scout.router import router as scout_router
from .village.router import router as village_router
from .scout import service as scout_service
from .scout.detector import DetectorUnavailable
from .contracts import BattleReview, VillageReview

ROOT = Path(__file__).resolve().parents[1]


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await run_in_threadpool(scout_service.warm_up)
    except DetectorUnavailable as exc:
        # Keep Battle available; Scout still returns its explicit 503 on upload.
        logging.getLogger(__name__).warning("Scout warm-up unavailable: %s", exc)
    yield


app = FastAPI(title="ORION War Room", lifespan=lifespan)
app.include_router(battle_router)
app.include_router(scout_router)
app.include_router(village_router)
Outcome = Literal["approved", "rejected"]


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/examples/battle/{outcome}", response_model=BattleReview)
def battle(outcome: Outcome):
    return BattleReview.model_validate_json((ROOT / "fixtures" / f"battle-{outcome}.json").read_text())


@app.get("/api/examples/village/{outcome}", response_model=VillageReview)
def village(outcome: Outcome):
    return VillageReview.model_validate_json((ROOT / "fixtures" / f"village-{outcome}.json").read_text())


dist = ROOT / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
