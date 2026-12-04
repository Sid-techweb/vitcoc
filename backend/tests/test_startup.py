from fastapi.testclient import TestClient

from backend.main import app
from backend.scout import service
from backend.scout.detector import DetectorUnavailable


def test_startup_warms_scout_once(monkeypatch):
    calls = []
    monkeypatch.setattr(service, "warm_up", lambda: calls.append("loaded"))
    with TestClient(app) as client:
        assert calls == ["loaded"]
        assert client.get("/api/health").status_code == 200
        assert calls == ["loaded"]


def test_missing_detector_keeps_battle_available_and_logs(monkeypatch, caplog):
    def unavailable():
        raise DetectorUnavailable("weights missing")

    monkeypatch.setattr(service, "warm_up", unavailable)
    with TestClient(app) as client:
        assert client.get("/api/battle/status").status_code == 200
    assert "Scout warm-up unavailable: weights missing" in caplog.text


def test_all_agent_routers_are_registered():
    assert {"/api/battle/plan", "/api/village/plan", "/api/scout/scan"} <= set(app.openapi()["paths"])
