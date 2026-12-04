import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.village.importer import ImportRequest, from_export
from backend.village.pipeline import run
from backend.village.schemas import PlanRequest

FIX = Path(__file__).resolve().parents[1] / "fixtures"
RES = {"gold": 5_500_000, "elixir": 9_000_000, "dark_elixir": 120_000}


def export():
    return json.loads((FIX / "export_th12_synthetic.json").read_text(encoding="utf-8"))


def imp(ex=None, **kw):
    return from_export(ImportRequest(export=ex or export(), resources=RES, source="sample", **kw))


def test_export_maps_to_snapshot():
    r = imp()
    s = r.snapshot
    assert (s.town_hall, s.hero_hall, s.lab.level) == (12, 6, 10)
    assert s.taken_at.isoformat() == "2026-12-04T03:30:00+00:00" and s.sample
    assert sum(b.item == "air-defense" for b in s.buildings) == 4
    assert s.research["balloon"] == 7 and {h.item for h in s.heroes} == {"barbarian-king", "archer-queen", "grand-warden"}
    assert [b.busy_with for b in s.builders] == ["clan-castle#1", "x-bow#3"]
    assert all(b.busy_until.isoformat() == "2026-12-04T06:30:00+00:00" for b in s.builders)
    assert r.unmapped == [{"section": "pets", "data": 73000000, "lvl": 5}]
    assert "resources" in s.manual_fields


def test_timers_mark_lab_and_hero_busy():
    ex = export()
    ex["units"][0]["timer"] = 7200                     # balloon researching
    ex["heroes"][1]["timer"] = 86400                   # queen upgrading
    ex["buildings"] = [b for b in ex["buildings"] if b["data"] != 1000014]  # free one builder
    s = imp(ex).snapshot
    assert s.lab.busy_with == "balloon" and (s.lab.busy_until - s.taken_at).total_seconds() == 7200
    queen = next(h for h in s.heroes if h.item == "archer-queen")
    assert (queen.upgrading_until - s.taken_at).total_seconds() == 86400
    assert "archer-queen" in [b.busy_with for b in s.builders]


def test_plan_from_import_matches_sample_rules():
    s = imp(army_focus=["balloon"]).snapshot
    war = json.loads((FIX / "war_window.json").read_text())
    res = run(PlanRequest(snapshot=s, war=war))
    lab = next(j for j in res.proposal.jobs if j.worker == "Laboratory")
    assert res.status == "approved" and lab.start == s.taken_at and lab.item == "balloon"


@pytest.mark.parametrize("change,msg", [
    (lambda e: e["buildings"].__setitem__(0, {"data": 1000001, "lvl": 13}), "outside"),
    (lambda e: e.__setitem__("buildings", [b for b in e["buildings"] if b["data"] != 1000001]), "Town Hall"),
    (lambda e: e.pop("timestamp"), "timestamp"),
])
def test_bad_exports_are_explained(change, msg):
    ex = export()
    change(ex)
    with pytest.raises(ValueError, match=msg):
        imp(ex)


def test_naive_override_rejected():
    with pytest.raises(ValidationError):
        ImportRequest(export=export(), resources=RES, taken_at="2026-12-04T09:00:00")


def test_real_import_accepts_any_balances_including_ones_equal_to_the_sample():
    """Provenance is the explicit `source`, never a guess from the numbers: a player may really own 5.5M/9M/120k."""
    same_as_sample = from_export(ImportRequest(export=export(), resources=RES, source="export"))
    assert same_as_sample.snapshot.source == "export" and not same_as_sample.snapshot.sample
    zeros = from_export(ImportRequest(export=export(), resources={"gold": 0, "elixir": 0, "dark_elixir": 0}, source="export"))
    assert zeros.snapshot.resources.gold == 0 and not zeros.snapshot.sample


def test_sample_is_labelled_only_when_declared():
    assert imp().snapshot.sample and imp().snapshot.source == "sample"


def test_missing_balance_is_rejected_but_zero_is_valid():
    with pytest.raises(ValidationError):
        ImportRequest(export=export(), resources={"gold": 1, "elixir": 2}, source="export")  # dark_elixir missing
    ImportRequest(export=export(), resources={"gold": 0, "elixir": 0, "dark_elixir": 0}, source="export")


def test_real_village_on_sample_war_dates_is_flagged():
    from backend.village.reviewer import review
    from backend.village.planner import plan
    from backend.village.schemas import WarWindow

    s = from_export(ImportRequest(export=export(), resources={"gold": 1, "elixir": 2, "dark_elixir": 3},
                                  source="export")).snapshot
    sample_war = WarWindow.model_validate_json((FIX / "war_window.json").read_text())
    rev = review(s, sample_war, plan(s, sample_war))
    assert any(i.code == "SAMPLE_WAR_WINDOW" and i.severity == "warning" for i in rev.issues)
    own_war = WarWindow(start="2026-12-12T15:00:00+05:30", end="2026-12-13T15:00:00+05:30")
    assert not any(i.code == "SAMPLE_WAR_WINDOW" for i in review(s, own_war, plan(s, own_war)).issues)
    past = WarWindow(start="2026-12-01T15:00:00+05:30", end="2026-12-02T15:00:00+05:30")
    assert any(i.code == "WAR_ALREADY_STARTED" for i in review(s, past, plan(s, past)).issues)


# ------------------------------------------------------------------ bounded expansion
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.village import importer  # noqa: E402
from backend.village.router import router  # noqa: E402



def _ad_id() -> int:
    from backend.village import gamedata

    return gamedata.load()["items"]["air-defense"]["data_id"]


def _hut_id() -> int:
    from backend.village import gamedata

    return gamedata.load()["items"]["builders-hut"]["data_id"]


def with_entry(**entry):
    ex = export()
    ex["buildings"].append({"data": _ad_id(), "lvl": 3, **entry})
    return ex


def test_omitted_cnt_still_means_one():
    ex = export()
    before = sum(b.item == "air-defense" for b in imp(ex).snapshot.buildings)
    ex = with_entry()  # no "cnt"
    assert sum(b.item == "air-defense" for b in imp(ex).snapshot.buildings) == before + 1


@pytest.mark.parametrize("cnt", [0, -1, 1.5, "3", None, True, [], 10**9])
def test_malformed_or_out_of_range_cnt_is_rejected(cnt):
    with pytest.raises(ValueError, match="cnt"):
        imp(with_entry(cnt=cnt))


def test_cnt_limit_edge():
    imp(with_entry(cnt=importer.MAX_ENTRY_COUNT))  # exactly at the limit is fine
    with pytest.raises(ValueError):
        imp(with_entry(cnt=importer.MAX_ENTRY_COUNT + 1))


def test_aggregate_expansion_is_bounded_before_allocating(monkeypatch):
    ex = export()
    ex["buildings"] = [{"data": _ad_id(), "lvl": 1, "cnt": importer.MAX_ENTRY_COUNT} for _ in range(5)]
    ex["buildings"] += [{"data": 1000001, "lvl": 12}, {"data": _hut_id(), "lvl": 1, "cnt": 5}]
    built = []
    real = importer.BuildingState
    monkeypatch.setattr(importer, "BuildingState", lambda **kw: built.append(kw) or real(**kw))
    with pytest.raises(ValueError, match="limit"):
        imp(ex)
    assert built == []  # nothing was allocated


def test_huge_timer_is_a_clean_error_not_a_crash():
    with pytest.raises(ValueError, match="timer"):
        imp(with_entry(timer=10**15))


@pytest.mark.parametrize("huts", [9, 100])
def test_too_many_builders_huts_rejected(huts):
    ex = export()
    ex["buildings"] = [e for e in ex["buildings"] if e["data"] != _hut_id()] + [{"data": _hut_id(), "lvl": 1, "cnt": huts}]
    with pytest.raises(ValueError, match="Builder"):
        imp(ex)


def test_builder_count_range_applies_to_override_and_inferred():
    assert len(imp(builders=8).snapshot.builders) == 8
    with pytest.raises(ValidationError):
        ImportRequest(export=export(), resources=RES, builders=0)
    with pytest.raises(ValidationError):
        ImportRequest(export=export(), resources=RES, builders=9)
    ex = export()
    ex["buildings"] = [e for e in ex["buildings"] if e["data"] != _hut_id()]
    with pytest.raises(ValueError, match="Builder"):
        imp(ex)  # no huts and no override: zero builders


def test_route_returns_422_for_each_rejection():
    app = FastAPI()
    app.include_router(router)
    c = TestClient(app)
    body = lambda ex: {"export": ex, "resources": RES, "source": "export"}  # noqa: E731
    assert c.post("/api/village/import", json=body(export())).status_code == 200
    for bad in (with_entry(cnt=0), with_entry(cnt=10**9), with_entry(cnt="x"), with_entry(timer=10**15)):
        r = c.post("/api/village/import", json=body(bad))
        assert r.status_code == 422, bad
    too_many = export()
    too_many["buildings"] = [{"data": _ad_id(), "lvl": 1, "cnt": importer.MAX_ENTRY_COUNT} for _ in range(5)]
    assert c.post("/api/village/import", json=body(too_many)).status_code == 422
    assert c.post("/api/village/import", json={**body(export()), "builders": 9}).status_code == 422
