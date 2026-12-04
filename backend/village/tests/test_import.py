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


def test_real_import_refuses_sample_balances():
    from backend.village.importer import sample_resources

    with pytest.raises(ValueError, match="sample village's balances"):
        from_export(ImportRequest(export=export(), resources=sample_resources(), source="export"))
    ok = from_export(ImportRequest(export=export(), resources={"gold": 1, "elixir": 2, "dark_elixir": 3},
                                   source="export"))
    assert ok.snapshot.source == "export" and not ok.snapshot.sample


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
