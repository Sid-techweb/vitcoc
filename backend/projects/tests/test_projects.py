import io
import os
import tempfile

import pytest

os.environ["ORION_DATA_DIR"] = tempfile.mkdtemp()

from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from backend.projects.army import Army, ArmyBuildings, Slot, validate
from backend.projects.router import Image as project_image, _inspect, router

client = TestClient(FastAPI())
client.app.include_router(router)

B = ArmyBuildings(barracks=9, dark_barracks=2, spell_factory=3, laboratory=5, camp_levels=[6, 6, 6, 6])


def png(w=800, h=600) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "green").save(buf, "PNG")
    return buf.getvalue()


def test_army_over_capacity_is_an_error():
    r = validate(Army(buildings=B, troops=[Slot(id="dragon", count=11, level=2)]))
    assert not r.valid and r.issues[0].field == "troops"


def test_army_respects_lab_and_barracks():
    r = validate(Army(buildings=B.model_copy(update={"laboratory": 1}), troops=[Slot(id="dragon", count=1, level=2)]))
    assert any(i.code == "level_cap" for i in r.issues)


def test_upload_and_roundtrip():
    r = client.post("/api/projects", data={"kind": "attack"}, files={"file": ("a.png", png(), "image/png")})
    assert r.status_code == 201
    p = r.json()
    assert client.get(p["screenshot"]["url"]).status_code == 200
    assert client.get(f"/api/projects/{p['id']}").json()["id"] == p["id"]
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204
    assert client.get(f"/api/projects/{p['id']}").status_code == 404


def test_small_image_is_enlarged():
    r = client.post("/api/projects", data={"kind": "attack"}, files={"file": ("a.png", png(666, 375), "image/png")})
    assert r.status_code == 201
    shot = r.json()["screenshot"]
    assert min(shot["width"], shot["height"]) == 480 and shot["width"] == round(666 * 480 / 375)


def test_pixel_limit_is_checked_before_image_decode(monkeypatch):
    class OversizedImage:
        format = "PNG"
        width = 8_000
        height = 6_000

        def load(self):
            pytest.fail("oversized image should be rejected before decoding")

    monkeypatch.setattr(project_image, "open", lambda _: OversizedImage())
    with pytest.raises(HTTPException) as exc_info:
        _inspect(b"header", "large.png")
    assert exc_info.value.status_code == 413


def test_unbuilt_steps_return_501():
    p = client.post("/api/projects", data={"kind": "build"}, files={"file": ("a.png", png(), "image/png")}).json()
    r = client.post(f"/api/projects/{p['id']}/strategy")
    assert r.status_code == 501 and r.json()["milestone"]


def test_other_town_halls_have_their_own_catalog():
    from backend.projects.catalog import catalog

    c = catalog(10)
    assert any(t["id"] == "pekka" for t in c["troops"]) and not any(t["id"] == "pekka" for t in catalog(7)["troops"])
    a = Army(town_hall=10, buildings=ArmyBuildings(barracks=12, dark_barracks=7, spell_factory=5, laboratory=8, camp_levels=[8] * 4),
             troops=[Slot(id="pekka", count=3, level=3)], heroes={"archer-queen": 20})
    assert validate(a).valid
    assert not validate(a.model_copy(update={"town_hall": 7})).valid
