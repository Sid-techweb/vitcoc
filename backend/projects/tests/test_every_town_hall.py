"""One rules + layout + army check per Town Hall, 1 to 19, all driven by the shared rules file."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.main import app
from backend.projects import build
from backend.projects.army import Army, ArmyBuildings, Slot, validate
from backend.rules import MAX_TH, MIN_TH, VERIFIED_TH, catalog, locked_features, rules, town_hall, wall_budget

client = TestClient(app)
ALL = list(range(MIN_TH, MAX_TH + 1))


def _png() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (64, 64), (30, 90, 40)).save(b, "PNG")
    return b.getvalue()


def test_range_and_provisional_label():
    assert (MIN_TH, MAX_TH, VERIFIED_TH) == (1, 19, 18)
    assert town_hall(18)["status"] == "verified"
    assert town_hall(19)["status"] != "verified"  # secondary sources only: never presented as verified


@pytest.mark.parametrize("th", ALL)
def test_layout_is_valid_for_every_town_hall(th):
    lay = build.generate(th, seed=3)
    rep = lay["report"]
    assert rep["valid"], (th, rep["issues"])
    assert lay["town_hall"] == th
    assert rep["walls"] <= rep["wall_cap"] == wall_budget(th)
    # bounds and overlaps are re-checked independently of the generator's own report
    taken = set()
    for b in lay["buildings"]:
        assert b["x"] >= 0 and b["y"] >= 0 and b["x"] + b["w"] <= lay["grid"] and b["y"] + b["h"] <= lay["grid"]
        cells = {(b["x"] + i, b["y"] + j) for i in range(b["w"]) for j in range(b["h"])}
        assert not cells & taken, (th, b["id"])
        taken |= cells
    for x, y in lay["walls"]:
        assert (x, y) not in taken and 0 <= x < lay["grid"] and 0 <= y < lay["grid"]
        taken.add((x, y))
    assert build.check(th, lay["buildings"], lay["walls"])["valid"]


@pytest.mark.parametrize("th", ALL)
def test_building_counts_match_the_rules(th):
    lay = build.generate(th, seed=1)
    want = {b["id"]: b["count"] for b in town_hall(th)["buildings"] if b["group"] != "wall"}
    for bid, n in want.items():
        assert lay["report"]["counts"].get(bid, 0) == n, (th, bid)


@pytest.mark.parametrize("th", ALL)
def test_catalog_matches_town_hall_and_features_unlock(th):
    c = catalog(th)
    assert c["town_hall"] == th
    lf = {f["id"] for f in locked_features(th)}
    feats = rules()["features"]
    for fid, f in feats.items():
        assert (fid in lf) == (th < f["unlock_th"]), (th, fid)
    if th < 7:
        assert c["heroes"] == []


@pytest.mark.parametrize("th", ALL)
def test_empty_army_at_every_town_hall_is_valid_and_overfilling_is_not(th):
    a = town_hall(th)["army"]
    b = ArmyBuildings(barracks=a["barracks_max"], dark_barracks=a["dark_barracks_max"], spell_factory=a["spell_factory_max"],
                      laboratory=a["laboratory_max"], workshop=a.get("workshop_max", 0),
                      camp_levels=[max(map(int, a["camp_capacity_by_level"]))] * a["camps"])
    assert validate(Army(town_hall=th, buildings=b)).valid
    first = next(t for t in catalog(th)["troops"] if t["housing"] == 1) if any(t["housing"] == 1 for t in catalog(th)["troops"]) else catalog(th)["troops"][0]
    too_many = Army(town_hall=th, buildings=b, troops=[Slot(id=first["id"], count=500, level=1)])
    assert not validate(too_many).valid


def test_defense_request_at_th15_is_generated_validated_and_compared_at_th15():
    pid = client.post("/api/projects", data={"kind": "build"}, files={"file": ("a.png", _png(), "image/png")}).json()["id"]
    assert client.put(f"/api/projects/{pid}/town-hall", json={"town_hall": 15}).status_code == 200
    r = client.post(f"/api/projects/{pid}/layout", json={})
    assert r.status_code == 200, r.text
    lay = r.json()
    assert lay["town_hall"] == 15 and lay["report"]["valid"] and lay["report"]["walls"] <= lay["report"]["wall_cap"]
    assert lay["comparison"]["town_hall"] == 15 and lay["comparison"]["same_town_hall"] is True
    assert client.get(f"/api/projects/{pid}/layout").json()["town_hall"] == 15
    assert client.put(f"/api/projects/{pid}/town-hall", json={"town_hall": 20}).status_code == 422
    assert client.put(f"/api/projects/{pid}/town-hall", json={"town_hall": 0}).status_code == 422
