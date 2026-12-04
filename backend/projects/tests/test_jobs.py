"""War Room jobs: automatic chain, duplicates, stale inputs, corrections, retries and crash recovery."""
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
from backend.battle.llm import LLMUnavailable, ScriptedLLM
from backend.battle.ratelimit import RateLimiter
from backend.projects import jobs, store
from backend.projects.army import Army, ArmyBuildings, Slot
from backend.projects.router import router as projects_router

FIXTURE = Path(__file__).resolve().parents[2] / "scout" / "fixtures" / "th13_enemy_base.scout.json"
ARMY = Army(
    buildings=ArmyBuildings(barracks=9, dark_barracks=2, spell_factory=3, laboratory=5, camp_levels=[6, 6, 6, 6]),
    troops=[Slot(id="dragon", count=1, level=2)], spells=[Slot(id="rage-spell", count=1, level=2)],
    heroes={"barbarian-king": 10},
).model_dump()


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), "green").save(buf, "PNG")
    return buf.getvalue()


class FakeModel:
    def __init__(self):
        self.calls = 0
        self.reviews = 0
        self.fail_with: list[Exception] = []
        self.during = None

    def __call__(self, llm, req, existing_plan=None):
        self.calls += 1
        self.reviews += existing_plan is not None
        if self.during:
            self.during()
        if self.fail_with:
            raise self.fail_with.pop(0)

        class R:
            def model_dump(self, mode="json"):
                return {"status": "approved", "live_script": {"events": [{"step_id": "s1"}, {"step_id": "s2"}]},
                        "plan": {"army": {}, "entry": {"side": "north", "description": "Enter north."},
                                 "funnel": {"description": "Funnel left."}, "rationale": "Because.",
                                 "steps": [{"id": "s1", "trigger": "Funnel done", "callout": "Drop Dragons"},
                                           {"id": "s2", "trigger": "AD down", "callout": "Rage the push"}]}}

        return R()


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "ROOT", tmp_path)  # every test gets its own empty project store
    monkeypatch.setenv("ORION_JOBS_AUTO", "1")
    monkeypatch.setattr(jobs, "INLINE", True)
    monkeypatch.setattr(jobs, "BACKOFF_S", (0.0, 0.0, 0.0))
    monkeypatch.setattr(ratelimit, "limiter", RateLimiter(1000))
    fake = FakeModel()
    monkeypatch.setattr(battle_pipeline, "run_pipeline", fake)
    monkeypatch.setattr("backend.battle.llm.build_default_client", lambda: ScriptedLLM({}))
    # the real detector is not under test here: serve the recorded detection
    from backend.scout import service

    det = json.loads(FIXTURE.read_text(encoding="utf-8"))
    monkeypatch.setattr(service, "scan", lambda data: __import__("backend.scout.schemas", fromlist=["ScoutResult"]).ScoutResult.model_validate(det))
    app = FastAPI()
    app.include_router(projects_router)
    client = TestClient(app)
    client.fake, client.detection = fake, det
    return client


def new_project(c, **form) -> str:
    return c.post("/api/projects", data={"kind": "attack", **form}, files={"file": ("a.png", png(), "image/png")}).json()["id"]


def job(c, pid) -> dict:
    return c.get(f"/api/projects/{pid}/job").json()["job"]


def test_everything_runs_by_itself_once_the_inputs_exist(env):
    pid = new_project(env)
    assert job(env, pid)["status"] == "waiting_input" and job(env, pid)["missing"] == ["enemy_town_hall"]  # detected, then waits
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    assert job(env, pid)["status"] == "waiting_input"  # still needs the enemy Town Hall
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    j = job(env, pid)
    assert j["status"] == "succeeded" and j["completed"] == ["detect", "map", "strategy", "plan"]
    assert env.fake.calls == 1
    strat = env.get(f"/api/projects/{pid}/strategy").json()
    assert strat["enemy_town_hall"] == 13 and strat["attacker_town_hall"] == 7 and strat["recommended"] == "air"
    plan = env.get(f"/api/projects/{pid}/plan").json()
    assert plan["status"] == "approved"


def test_attacker_and_enemy_town_halls_are_independent(env):
    pid = new_project(env)
    big = {**ARMY, "town_hall": 7}
    env.put(f"/api/projects/{pid}/army", json={"army": big})
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 15})
    s = env.get(f"/api/projects/{pid}/strategy").json()
    assert (s["attacker_town_hall"], s["enemy_town_hall"], s["town_hall_gap"]) == (7, 15, 8)
    assert env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 20}).status_code == 422


def test_duplicate_requests_do_not_start_a_second_job(env, monkeypatch):
    monkeypatch.setattr(jobs, "INLINE", False)
    started = []
    monkeypatch.setattr(jobs, "_submit", lambda pid, jid: started.append(jid))
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    ids = {env.post(f"/api/projects/{pid}/run").json()["id"] for _ in range(5)}
    assert len(ids) == 1  # five clicks, one job
    final = ids.pop()
    assert started.count(final) >= 1 and env.fake.calls == 0


def test_an_old_result_never_overwrites_a_newer_army(env):
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    newer = {**ARMY, "name": "Edited while planning"}
    fired = []

    def edit_midway():
        if not fired:
            fired.append(1)
            env.put(f"/api/projects/{pid}/army", json={"army": newer})

    env.fake.during = edit_midway
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    p = store.load_project(pid)
    assert p["army"]["army"]["name"] == "Edited while planning"
    j = job(env, pid)
    assert j["status"] == "succeeded"
    assert store.current_result(p, "plan")["inputs"]["army_rev"] == p["army_rev"]  # the stored plan is for the NEW army
    assert env.fake.calls == 2  # the stale run was thrown away; the new army was planned once more


def test_missed_town_hall_or_clan_castle_is_corrected_once_and_saved(env):
    det = env.detection
    env.detection["detections"] = [d for d in det["detections"] if d["building_type"] not in ("town_hall", "clan_castle")]
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    j = job(env, pid)
    assert j["status"] == "waiting_input" and set(j["missing"]) == {"town_hall", "clan_castle"}
    assert env.fake.calls == 0  # nothing is planned over a base with no Town Hall
    edits = [{"op": "add", "building_type": "town_hall", "box": [0.45, 0.45, 0.55, 0.55]},
             {"op": "add", "building_type": "clan_castle", "box": [0.3, 0.3, 0.36, 0.36]}]
    assert env.put(f"/api/projects/{pid}/map", json={"edits": edits}).status_code == 200
    assert job(env, pid)["status"] == "succeeded"
    saved = store.load_project(pid)["map_edits"]["edits"]
    assert [e["building_type"] for e in saved] == ["town_hall", "clan_castle"]  # saved with the project
    m = env.get(f"/api/projects/{pid}/map").json()
    assert m["ready"] and not m["missing"]
    kinds = {x["building_type"]: x["certainty"] for x in m["confirmed"]["markers"] if x["id"].startswith("player-")}
    assert kinds == {"town_hall": "user_corrected", "clan_castle": "user_corrected"}  # never presented as detected


def test_the_player_may_say_a_clan_castle_is_not_visible(env):
    env.detection["detections"] = [d for d in env.detection["detections"] if d["building_type"] != "clan_castle"]
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    assert job(env, pid)["missing"] == ["clan_castle"]
    env.put(f"/api/projects/{pid}/map", json={"edits": [], "acknowledged_missing": ["clan_castle"]})
    assert job(env, pid)["status"] == "succeeded"


def test_a_groq_429_is_retried_then_succeeds(env):
    env.fake.fail_with = [LLMUnavailable("GroqCloud returned HTTP 429: rate limit"), LLMUnavailable("GroqCloud returned HTTP 429")]
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    j = job(env, pid)
    assert j["status"] == "succeeded" and env.fake.calls == 3  # two 429s, then the plan


def test_retries_are_bounded_and_the_error_is_recoverable(env):
    env.fake.fail_with = [LLMUnavailable("GroqCloud returned HTTP 429")] * 10
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    j = job(env, pid)
    assert j["status"] == "failed" and j["recoverable"] and env.fake.calls == jobs.MAX_ATTEMPTS
    assert "Your upload, army and corrections are saved" in j["error"]
    # saved work is still readable while the model is down
    assert env.get(f"/api/projects/{pid}/map").json()["ready"] is True
    assert env.get(f"/api/projects/{pid}/strategy").status_code == 200
    # the player retries once the service is back; finished stages are not redone
    env.fake.fail_with = []
    j = env.post(f"/api/projects/{pid}/job/retry").json()
    assert j["status"] == "succeeded" and env.fake.calls == jobs.MAX_ATTEMPTS + 1


def test_the_shared_request_limit_is_waited_out_not_bypassed(env, monkeypatch):
    monkeypatch.setattr(jobs, "MAX_WAIT_S", 0.0)
    monkeypatch.setattr(ratelimit, "limiter", RateLimiter(1))
    ratelimit.limiter.check("war-room-job")  # quota already used
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    assert job(env, pid)["status"] == "failed" and env.fake.calls == 0  # no model call was made past the limit


def test_a_crashed_job_resumes_from_the_last_safe_stage(env, monkeypatch):
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    before = store.load_project(pid)
    det_time, calls = before["detection"]["scan_id"], env.fake.calls
    # the process "dies" mid-plan: the record says running, no worker owns it, the plan was never stored
    with store._lock:
        p = store.load_project(pid)
        p.pop("plan"), p.pop("plan_inputs")
        p["job"].update(status="running", stage="plan", completed=["detect", "map", "strategy"])
        store.save_project(p)
    jobs._inflight.clear()
    scans = []
    from backend.scout import service

    monkeypatch.setattr(service, "scan", lambda data: scans.append(1))
    assert jobs.recover() == 1  # what the server does at startup
    j = job(env, pid)
    assert j["status"] == "succeeded" and j["id"] == before["job"]["id"]  # same job, picked back up
    assert scans == []  # detection was not repeated
    assert env.fake.calls == calls + 1 and store.load_project(pid)["detection"]["scan_id"] == det_time


def test_a_browser_refresh_reconnects_to_the_same_job(env, monkeypatch):
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    first = job(env, pid)
    again = job(env, pid)  # a reload asks again
    assert first["id"] == again["id"]


def test_hero_becoming_unavailable_re_reviews_the_plan_instead_of_replanning(env):
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    assert env.fake.calls == 1 and env.fake.reviews == 0
    r = env.put(f"/api/projects/{pid}/war", json={"unavailable_heroes": {"barbarian-king": "upgrading until 2026-12-08"}})
    assert r.status_code == 200
    assert env.fake.calls == 2 and env.fake.reviews == 1  # the existing plan was reviewed, not rebuilt
    p = store.load_project(pid)
    assert store.current_result(p, "plan")["unavailable_heroes"] == {"barbarian-king": "upgrading until 2026-12-08"}
    # the same availability again is not a change
    env.put(f"/api/projects/{pid}/war", json={"unavailable_heroes": {"barbarian-king": "upgrading until 2026-12-08"}})
    assert env.fake.calls == 2


def test_current_callout_survives_a_refresh_and_resets_with_a_new_plan(env):
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 13})
    assert env.put(f"/api/projects/{pid}/callout", json={"step_id": "s2", "done": ["s1"]}).status_code == 200
    assert env.get(f"/api/projects/{pid}/callout").json() == {**env.get(f"/api/projects/{pid}/callout").json(), "step_id": "s2", "done": ["s1"]}
    assert env.put(f"/api/projects/{pid}/callout", json={"step_id": "nope"}).status_code == 422
    env.put(f"/api/projects/{pid}/army", json={"army": {**ARMY, "name": "Other"}})
    assert env.get(f"/api/projects/{pid}/callout").json() == {"step_id": None, "done": []}


def test_missing_detector_leaves_saved_work_and_a_manual_path(env, monkeypatch):
    from backend.scout import service
    from backend.scout.detector import DetectorUnavailable

    def broken(data):
        raise DetectorUnavailable("weights missing")

    monkeypatch.setattr(service, "scan", broken)
    pid = new_project(env)
    env.put(f"/api/projects/{pid}/army", json={"army": ARMY})
    j = job(env, pid)
    assert j["status"] == "failed" and "detector is unavailable" in j["error"] and j["recoverable"]
    p = store.load_project(pid)
    assert p["army"] and p["screenshot"]  # nothing the player entered was lost
    assert env.post(f"/api/projects/{pid}/detect/manual").status_code == 200
    env.put(f"/api/projects/{pid}/enemy-town-hall", json={"town_hall": 9})
    j = job(env, pid)
    assert j["status"] == "waiting_input" and set(j["missing"]) == {"town_hall", "clan_castle"}  # fill in by hand
