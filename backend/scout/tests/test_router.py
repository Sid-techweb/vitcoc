import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.scout import detector as det_mod
from backend.scout.router import router


@pytest.fixture
def client(monkeypatch, fake_detector):
    monkeypatch.setattr(det_mod.Detector, "get", classmethod(lambda cls: fake_detector))
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_scan_then_confirm_roundtrip(client, png_bytes):
    r = client.post("/api/scout/scan", files={"image": ("base.png", png_bytes, "image/png")})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["image"]["width"] == 1000 and len(res["detections"]) == 7
    r2 = client.post("/api/scout/confirm", json={"scout": res, "edits": [{"op": "delete", "id": "cannon-1"}]})
    assert r2.status_code == 200, r2.text
    assert "cannon-1" not in {m["id"] for m in r2.json()["markers"]}


def test_scan_with_calibration_form_field(client, png_bytes):
    cal = json.dumps({"calibrated": True, "tile_px": 28.28, "method": "two_click"})
    r = client.post("/api/scout/scan", files={"image": ("b.png", png_bytes, "image/png")}, data={"calibration": cal})
    ad = next(d for d in r.json()["detections"] if d["building_type"] == "air_defense")
    assert ad["range"]["radius_norm_x"] is not None


def test_bad_upload_and_bad_edit(client, png_bytes):
    assert client.post("/api/scout/scan", files={"image": ("x.png", b"nope", "image/png")}).status_code == 415
    res = client.post("/api/scout/scan", files={"image": ("b.png", png_bytes, "image/png")}).json()
    r = client.post("/api/scout/confirm", json={"scout": res, "edits": [{"op": "delete", "id": "ghost-1"}]})
    assert r.status_code == 409


def test_detector_unavailable_is_visible_503(monkeypatch, png_bytes):
    def boom(cls):
        raise det_mod.DetectorUnavailable("weights missing")

    monkeypatch.setattr(det_mod.Detector, "get", classmethod(boom))
    app = FastAPI()
    app.include_router(router)
    r = TestClient(app).post("/api/scout/scan", files={"image": ("b.png", png_bytes, "image/png")})
    assert r.status_code == 503 and "weights missing" in r.json()["detail"]
