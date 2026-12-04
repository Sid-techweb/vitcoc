from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .battle.router import router as battle_router
from .scout.router import router as scout_router
from .contracts import BattleReview, VillageReview

ROOT = Path(__file__).resolve().parents[1]
app = FastAPI(title="ORION War Room")
app.include_router(battle_router)
app.include_router(scout_router)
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
