from datetime import timedelta

import pytest
from pydantic import ValidationError

from backend.village import gamedata
from backend.village.pipeline import hero_availability, run, to_shared_review
from backend.village.planner import plan
from backend.village.reviewer import review
from backend.village.schemas import Job, PlanRequest, Resources, Schedule, VillageSnapshot


def codes(rev, severity="blocking"):
    return {(i.code, i.job_id) for i in rev.issues if i.severity == severity}


def make_job(snap, item, target, to_level, worker, start, kind=None):
    row = gamedata.level_row(item, to_level)
    it = gamedata.item(item)
    return Job(id=f"{target}->{to_level}", name=f"{it['name']} {to_level - 1} -> {to_level}", item=item,
               target=target, from_level=to_level - 1, to_level=to_level, kind=kind or it["kind"], worker=worker,
               resource=row["resource"], cost=row["cost"], start=start,
               finish=start + timedelta(seconds=row["seconds"]), status="scheduled", priority=0, reason="test")


# ---- first deliverable ----------------------------------------------------------------


def test_idle_lab_starts_eligible_research_now(snap, war):
    s = plan(snap, war)
    lab = [j for j in s.jobs if j.worker == "Laboratory"]
    assert lab and lab[0].start == snap.taken_at and lab[0].status == "scheduled"
    assert lab[0].item in snap.army_focus
    row = gamedata.level_row(lab[0].item, lab[0].to_level)
    assert row["lab"] <= snap.lab.level and row["th"] <= snap.town_hall


def test_two_busy_builders_get_jobs_when_free_in_three_hours(snap, war):
    s = plan(snap, war)
    free = snap.taken_at + timedelta(hours=3)
    for b in ("Builder 1", "Builder 2"):
        first = min((j for j in s.jobs if j.worker == b), key=lambda j: j.start)
        assert first.start == free
    assert review(snap, war, s).status == "approved"


def test_reviewer_catches_queen_upgrade_when_war_moves_earlier(snap, war, war_earlier):
    original = run(PlanRequest(snapshot=snap, war=war))
    assert original.status == "approved"
    queen = next(j for j in original.schedule.jobs if j.item == "archer-queen")
    moved = run(PlanRequest(snapshot=snap, war=war_earlier), previous=original.schedule)
    assert ("HERO_WAR_CONFLICT", queen.id) in codes(moved.review)
    assert moved.revision is not None and moved.revision_review.status == "approved"
    assert moved.status == "approved"
    assert all(not (j.kind == "hero" and j.status == "scheduled" and j.start < war_earlier.end
                    and j.finish > war_earlier.start) for j in moved.schedule.jobs)


def test_double_spending_is_caught(snap, war):
    t0 = snap.taken_at
    t3 = t0 + timedelta(hours=3)
    lab = make_job(snap, "balloon", "balloon", 8, "Laboratory", t0)                 # 5.0M Elixir
    camp = make_job(snap, "army-camp", "army-camp#1", 10, "Builder 1", t3)          # 4.5M Elixir
    s = Schedule(created_at=t0, jobs=[lab, camp], remaining=Resources(gold=5_500_000, elixir=0, dark_elixir=120_000))
    rev = review(snap, war, s)  # balance is 9.0M Elixir: 5.0M + 4.5M = 9.5M
    assert rev.status == "rejected"
    issue = next(i for i in rev.issues if i.code == "DOUBLE_SPEND")
    assert issue.job_id == camp.id and "balloon->8" in issue.reason


# ---- planner rules -------------------------------------------------------------------


def test_no_future_income_marks_waiting(snap, war_earlier):
    s = plan(snap, war_earlier)
    waiting = [j for j in s.jobs if j.status == "waiting"]
    assert waiting and waiting[0].worker is None and "no future income" in waiting[0].reason
    for r in ("gold", "elixir", "dark_elixir"):
        assert getattr(s.remaining, r) >= 0


def test_planner_never_proposes_hero_during_war(snap, war_earlier):
    s = plan(snap, war_earlier)
    for j in s.jobs:
        if j.kind == "hero" and j.status == "scheduled":
            assert j.finish <= war_earlier.start or j.start >= war_earlier.end


def test_lab_level_gates_research(snap, war):
    low = snap.model_copy(update={"lab": snap.lab.model_copy(update={"level": 9})})
    s = plan(low, war)
    for j in s.jobs:
        if j.kind == "research":
            assert gamedata.level_row(j.item, j.to_level).get("lab", 0) <= 9
    bad = make_job(low, "balloon", "balloon", 8, "Laboratory", low.taken_at)
    rev = review(low, war, Schedule(created_at=low.taken_at, jobs=[bad], remaining=low.resources))
    assert ("MISSING_PREREQUISITE", bad.id) in codes(rev)


def test_jobs_are_previews(snap, war):
    assert all(j.preview for j in plan(snap, war).jobs)


# ---- reviewer independence -------------------------------------------------------------


def test_reviewer_recomputes_cost_time_and_workers(snap, war):
    t0 = snap.taken_at
    good = make_job(snap, "x-bow", "x-bow#1", 6, "Builder 1", t0 + timedelta(hours=3))
    cheap = good.model_copy(update={"cost": 1})
    fast = good.model_copy(update={"id": "fast", "target": "x-bow#2", "finish": good.start + timedelta(hours=1)})
    early = make_job(snap, "air-defense", "air-defense#1", 10, "Builder 2", t0)  # builder busy for 3h
    ghost = make_job(snap, "air-defense", "air-defense#2", 10, "Builder 9", t0 + timedelta(hours=3))
    s = Schedule(created_at=t0, jobs=[cheap, fast, early, ghost], remaining=snap.resources)
    got = codes(review(snap, war, s))
    assert ("COST_MISMATCH", cheap.id) in got
    assert ("TIME_MISMATCH", "fast") in got
    assert ("WORKER_OVERLAP", "fast") in got or ("WORKER_OVERLAP", cheap.id) in got
    assert ("WORKER_BUSY", early.id) in got
    assert ("WRONG_WORKER", ghost.id) in got


def test_reviewer_checks_levels_against_snapshot(snap, war):
    t3 = snap.taken_at + timedelta(hours=3)
    skip = make_job(snap, "air-defense", "air-defense#1", 10, "Builder 1", t3).model_copy(update={"from_level": 8})
    busy = make_job(snap, "x-bow", "x-bow#3", 6, "Builder 2", t3)  # x-bow#3 is being upgraded already
    s = Schedule(created_at=snap.taken_at, jobs=[skip, busy], remaining=snap.resources)
    got = codes(review(snap, war, s))
    assert ("LEVEL_SEQUENCE", skip.id) in got and ("TARGET_BUSY", busy.id) in got


# ---- hero availability ---------------------------------------------------------------


def test_suggestion_does_not_change_battle_availability(snap, war_earlier):
    t3 = snap.taken_at + timedelta(hours=3)
    q = make_job(snap, "archer-queen", "archer-queen", 61, "Builder 1", t3)
    s = Schedule(created_at=snap.taken_at, jobs=[q], remaining=snap.resources)
    avail = {h.item: h for h in hero_availability(snap, war_earlier, s, confirmed_job_ids=[])}
    assert avail["archer-queen"].available_for_war
    avail = {h.item: h for h in hero_availability(snap, war_earlier, s, confirmed_job_ids=[q.id])}
    assert not avail["archer-queen"].available_for_war and "confirmed" in avail["archer-queen"].reason


def test_player_marked_unavailable_and_in_progress(snap, war):
    heroes = [h.model_copy(update={"marked_unavailable": h.item == "archer-queen",
                                   "upgrading_until": war.start + timedelta(hours=1)
                                   if h.item == "barbarian-king" else None}) for h in snap.heroes]
    s2 = snap.model_copy(update={"heroes": heroes})
    avail = {h.item: h.available_for_war for h in hero_availability(s2, war, None, [])}
    assert avail == {"barbarian-king": False, "archer-queen": False, "grand-warden": True}
    assert all(j.target != "barbarian-king" for j in plan(s2, war).jobs)  # already upgrading


# ---- contracts -----------------------------------------------------------------------


def test_timezone_required(snap):
    data = snap.model_dump(mode="json")
    data["taken_at"] = "2026-12-04T09:00:00"
    with pytest.raises(ValidationError):
        VillageSnapshot.model_validate(data)


def test_shared_contract_shapes(snap, war, war_earlier):
    contracts = pytest.importorskip("backend.contracts")
    ok = run(PlanRequest(snapshot=snap, war=war))
    shared = contracts.VillageReview.model_validate(to_shared_review(ok))
    assert shared.status == "approved" and shared.jobs
    t3 = snap.taken_at + timedelta(hours=3)
    bad = Schedule(created_at=snap.taken_at, remaining=snap.resources,
                   jobs=[make_job(snap, "archer-queen", "archer-queen", 61, "Builder 1", t3)])
    rev = review(snap, war_earlier, bad)
    assert rev.status == "rejected"
