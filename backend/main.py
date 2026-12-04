from pathlib import Path
from typing import Literal
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from .battle.router import router as battle_router
from .scout.router import router as scout_router
from .village.router import router as village_router
from .projects.router import router as projects_router
from .projects import jobs as job_runner
from .scout import service as scout_service
from .scout.detector import DetectorUnavailable
from .contracts import BattleReview, VillageReview
from .security import SecurityMiddleware

ROOT = Path(__file__).resolve().parents[1]


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await run_in_threadpool(scout_service.warm_up)
    except DetectorUnavailable as exc:
        # Keep Battle available; Scout still returns its explicit 503 on upload.
        logging.getLogger(__name__).warning("Scout warm-up unavailable: %s", exc)
    try:  # War Room jobs that were running when the last process died continue from their last safe stage
        resumed = await run_in_threadpool(job_runner.recover)
        if resumed:
            logging.getLogger(__name__).info("Resumed %d War Room job(s)", resumed)
    except Exception:  # noqa: BLE001 - recovery must never stop the server from starting
        logging.getLogger(__name__).exception("Could not resume War Room jobs")
    yield


app = FastAPI(title="ORION War Room", lifespan=lifespan)
app.add_middleware(SecurityMiddleware)
app.include_router(battle_router)
app.include_router(scout_router)
app.include_router(village_router)
app.include_router(projects_router)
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
    from fastapi import HTTPException
    from fastapi.responses import FileResponse

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        """Serve built files; any other non-API path is a frontend route (/attack/<id>/army ...), so send index.html."""
        if path.startswith("api/"):
            raise HTTPException(404)
        target = (dist / path).resolve()
        if path and target.is_file() and dist.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(dist / "index.html")
