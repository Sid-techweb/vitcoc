import pytest

pytest.importorskip("httpx")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.village.router import router  # noqa: E402


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_plan_then_war_moves_earlier(client):
    sample = client.get("/api/village/sample").json()
    r = client.post("/api/village/plan", json={"snapshot": sample["snapshot"], "war": sample["war"]})
    assert r.status_code == 200, r.text
    first = r.json()
    assert first["status"] == "approved"
    r2 = client.post("/api/village/plan", json={"snapshot": sample["snapshot"], "war": sample["war_earlier"],
                                                "previous": first["schedule"]})
    moved = r2.json()
    assert any(i["code"] == "HERO_WAR_CONFLICT" for i in moved["review"]["issues"])
    assert moved["status"] == "approved" and moved["revision"] is not None


def test_shared_shape_and_review_route(client):
    sample = client.get("/api/village/sample").json()
    shared = client.post("/api/village/plan/shared", json={"snapshot": sample["snapshot"], "war": sample["war"]})
    assert shared.status_code == 200 and shared.json()["source"] == "live"
    plan = client.post("/api/village/plan", json={"snapshot": sample["snapshot"], "war": sample["war"]}).json()
    rev = client.post("/api/village/review", json={"snapshot": sample["snapshot"], "war": sample["war_earlier"],
                                                  "schedule": plan["schedule"]})
    assert rev.status_code == 200 and rev.json()["status"] == "rejected"


def test_naive_timestamp_rejected(client):
    sample = client.get("/api/village/sample").json()
    war = {"start": "2026-12-10T18:00:00", "end": "2026-12-11T18:00:00"}
    assert client.post("/api/village/plan", json={"snapshot": sample["snapshot"], "war": war}).status_code == 422


def test_direct_plan_enforces_imported_village_builder_limit(client):
    sample = client.get("/api/village/sample").json()
    sample["snapshot"]["builders"] = [{"id": f"Builder {i}"} for i in range(1, 10)]
    body = {"snapshot": sample["snapshot"], "war": sample["war"]}
    assert client.post("/api/village/plan", json=body).status_code == 422


def test_previous_and_review_share_job_limit(client):
    from backend.village.schemas import MAX_SCHEDULE_JOBS

    sample = client.get("/api/village/sample").json()
    body = {"snapshot": sample["snapshot"], "war": sample["war"]}
    schedule = client.post("/api/village/plan", json=body).json()["schedule"]
    schedule["jobs"] = [schedule["jobs"][0]] * (MAX_SCHEDULE_JOBS + 1)
    assert client.post("/api/village/plan", json={**body, "previous": schedule}).status_code == 422
    assert client.post("/api/village/review", json={**body, "schedule": schedule}).status_code == 422


def test_invalid_item_id_is_a_validation_error(client):
    sample = client.get("/api/village/sample").json()
    sample["export"]["buildings"][0]["data"] = {}
    response = client.post("/api/village/import", json={
        "export": sample["export"], "resources": sample["snapshot"]["resources"],
    })
    assert response.status_code == 422
    assert "buildings[0]" in response.json()["detail"]


def test_import_route(client):
    sample = client.get("/api/village/sample").json()
    res = {"gold": 5500000, "elixir": 9000000, "dark_elixir": 120000}
    r = client.post("/api/village/import", json={"export": sample["export"], "resources": res, "source": "sample"})
    assert r.status_code == 200, r.text
    snap = r.json()["snapshot"]
    assert snap["town_hall"] == 12 and r.json()["unmapped"]
    plan = client.post("/api/village/plan", json={"snapshot": snap, "war": sample["war"]})
    assert plan.json()["status"] == "approved"
    bad = dict(sample["export"], buildings=[])
    assert client.post("/api/village/import", json={"export": bad, "resources": res}).status_code == 422
