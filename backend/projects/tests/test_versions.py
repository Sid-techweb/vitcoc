"""Shared Battle rate limit on project planning, and stale-result protection after project edits."""
from __future__ import annotations

import io
import json
import os
import tempfile
from pathlib import Path

os.environ.setdefault("ORION_DATA_DIR", tempfile.mkdtemp())

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from backend.battle import pipeline as battle_pipeline
from backend.battle import ratelimit
from backend.battle.llm import ScriptedLLM
from backend.battle.ratelimit import RateLimiter
from backend.battle.router import get_llm_factory
from backend.battle.router import router as battle_router
from backend.projects import store
from backend.projects.army import Army, ArmyBuildings, Slot
from backend.projects.router import router as projects_router

FIXTURE = Path(__file__).resolve().parents[2] / "scout" / "fixtures" / "th13_enemy_base.scout.json"
ARMY = Army(
    buildings=ArmyBuildings(barracks=9, dark_barracks=2, spell_factory=3, laboratory=5, camp_levels=[6, 6, 6, 6]),
    troops=[Slot(id="dragon", count=1, level=2)],
).model_dump()


def png(color="green") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), color).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def app_client(monkeypatch):
    app = FastAPI()
    app.include_router(battle_router)
    app.include_router(projects_router)
    app.dependency_overrides[get_llm_factory] = lambda: (lambda: ScriptedLLM({}))
    monkeypatch.setattr(ratelimit, "limiter", RateLimiter(100))
    return TestClient(app)


class FakePipeline:
    """Stands in for the Tactician/Critic pipeline: counts model runs and can run a hook mid-job."""

    def __init__(self):
        self.calls = 0
        self.during = None  # called while the "model" is working

    def __call__(self, llm, req, existing_plan=None):
        self.calls += 1
        if self.during:
            self.during()

        class Result:
            def model_dump(self, mode="json"):
                return {"status": "approved", "marker": "fake-model-plan"}

        return Result()


@pytest.fixture
def fake_model(monkeypatch):
    fake = FakePipeline()
    monkeypatch.setattr(battle_pipeline, "run_pipeline", fake)
    monkeypatch.setattr("backend.battle.llm.build_default_client", lambda: ScriptedLLM({}))
    return fake


def ready_project(client: TestClient) -> str:
    """A project with a screenshot, a (recorded) detection and an army, ready for planning."""
    pid = client.post("/api/projects", data={"kind": "attack"}, files={"file": ("a.png", png(), "image/png")}).json()["id"]
    detection = json.loads(FIXTURE.read_text(encoding="utf-8"))
    p = store.load_project(pid)
    assert store.commit_result(pid, "detection", detection, store.versions(p, ("shot_rev",)))
    assert client.put(f"/api/projects/{pid}/army", json={"army": ARMY}).status_code == 200
    return pid


# ------------------------------------------------------------------ 1. shared rate limit
def test_project_plan_shares_the_battle_quota(app_client, fake_model, monkeypatch):
    monkeypatch.setattr(ratelimit, "limiter", RateLimiter(2))
    pid = ready_project(app_client)
    # one request on each route uses up the shared quota of 2 ...
    assert app_client.post("/api/battle/plan", json={}).status_code == 422  # rejected by validation, still counted
    assert app_client.post(f"/api/projects/{pid}/plan", json={}).status_code == 200
    assert fake_model.calls == 1
    # ... so the third request, on either route, is refused before any model call
    over = app_client.post(f"/api/projects/{pid}/plan", json={})
    assert over.status_code == 429
    assert int(over.headers["Retry-After"]) >= 1
    assert over.json()["detail"]["error"] == "rate_limited"
    assert fake_model.calls == 1
    assert app_client.post("/api/battle/plan", json={}).status_code == 429


def test_over_limit_project_plan_makes_no_model_call(app_client, fake_model, monkeypatch):
    pid = ready_project(app_client)
    monkeypatch.setattr(ratelimit, "limiter", RateLimiter(1))
    assert app_client.post(f"/api/projects/{pid}/plan", json={}).status_code == 200
    assert app_client.post(f"/api/projects/{pid}/plan", json={}).status_code == 429
    assert fake_model.calls == 1


# ------------------------------------------------------------------ 3. stale results
def test_plan_job_finished_after_army_edit_is_discarded(app_client, fake_model):
    pid = ready_project(app_client)
    newer = {**ARMY, "name": "Edited while planning"}
    fake_model.during = lambda: app_client.put(f"/api/projects/{pid}/army", json={"army": newer})
    res = app_client.post(f"/api/projects/{pid}/plan", json={})
    assert res.status_code == 409  # the old job finished after the edit
    p = store.load_project(pid)
    assert p["army"]["army"]["name"] == "Edited while planning"  # the newer input survived
    assert "plan" not in p
    assert app_client.get(f"/api/projects/{pid}/plan").status_code == 404  # the stale plan is not retrievable


def test_plan_job_finished_after_screenshot_replacement_is_discarded(app_client, fake_model):
    pid = ready_project(app_client)

    def replace():
        r = app_client.put(f"/api/projects/{pid}/screenshot", files={"file": ("b.png", png("red"), "image/png")})
        assert r.status_code == 200

    fake_model.during = replace
    assert app_client.post(f"/api/projects/{pid}/plan", json={}).status_code == 409
    p = store.load_project(pid)
    assert p["shot_rev"] == 2 and p["screenshot"]["filename"] == "b.png"
    assert app_client.get(f"/api/projects/{pid}/plan").status_code == 404
    assert app_client.get(f"/api/projects/{pid}/detect").status_code == 404


def test_replacing_screenshot_invalidates_detection_analysis_and_plan(app_client, fake_model):
    pid = ready_project(app_client)
    assert app_client.post(f"/api/projects/{pid}/plan", json={}).status_code == 200
    assert app_client.post(f"/api/projects/{pid}/analysis", json={}).status_code == 200
    assert app_client.get(f"/api/projects/{pid}/plan").status_code == 200
    app_client.put(f"/api/projects/{pid}/screenshot", files={"file": ("b.png", png("blue"), "image/png")})
    for step in ("detect", "analysis", "plan"):
        assert app_client.get(f"/api/projects/{pid}/{step}").status_code == 404, step
    assert app_client.get(f"/api/projects/{pid}").json()["army"] is not None  # the army is not derived from the image


def test_new_detection_invalidates_analysis_and_plan(app_client, fake_model):
    pid = ready_project(app_client)
    app_client.post(f"/api/projects/{pid}/plan", json={})
    app_client.post(f"/api/projects/{pid}/analysis", json={})
    p = store.load_project(pid)
    detection = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert store.commit_result(pid, "detection", detection, store.versions(p, ("shot_rev",)))
    assert app_client.get(f"/api/projects/{pid}/plan").status_code == 404
    assert app_client.get(f"/api/projects/{pid}/analysis").status_code == 404
    assert app_client.get(f"/api/projects/{pid}/detect").status_code == 200  # the new detection is current


def test_detect_job_started_before_replacement_cannot_overwrite_newer_upload(app_client, monkeypatch):
    pid = ready_project(app_client)
    from backend.scout import service

    def slow_scan(data, calibration=None, detector=None):
        # the screenshot is replaced while the old detection job is still running
        app_client.put(f"/api/projects/{pid}/screenshot", files={"file": ("new.png", png("red"), "image/png")})
        return service.ScoutResult.model_validate_json(FIXTURE.read_text(encoding="utf-8"))

    monkeypatch.setattr(service, "scan", slow_scan)
    assert app_client.post(f"/api/projects/{pid}/detect").status_code == 409
    p = store.load_project(pid)
    assert p["screenshot"]["filename"] == "new.png"  # the newer upload survived the old job
    assert "detection" not in p


def test_commit_result_touches_only_its_field():
    pid = store.new_id()
    store.create_project({"id": pid, "kind": "attack", "created_at": store.now(), "screenshot": {"filename": "x"}, "army": None},
                         b"x", ".png")
    p = store.load_project(pid)
    store.set_army(pid, {"army": {"name": "newer"}})  # a newer edit lands first
    assert store.commit_result(pid, "plan", {"result": 1}, store.versions(p)) is None  # stale: army_rev moved
    assert store.load_project(pid)["army"]["army"]["name"] == "newer"
    assert store.commit_result(pid, "layout", {"seed": 1}) is not None  # inputs-free results always commit
    assert store.load_project(pid)["army"]["army"]["name"] == "newer"
