"""Battle module tests. Run from the repo root:  python -m pytest backend/battle/tests -q"""
from __future__ import annotations

import copy
import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from .. import callouts, rules
from ..agents import ModelOutputInvalid, run_tactician, sanitize_critic_issues
from ..fixtures_loader import load
from ..llm import GroqClient, LLMUnavailable, ScriptedLLM
from ..pipeline import run_pipeline
from ..router import get_llm_factory, router
from ..schemas import (
    BattleResponse,
    ConfirmedMap,
    CriticOutput,
    Plan,
    PlanRequest,
    PlayerState,
    Severity,
)

# Fake credentials are assembled at runtime so secret scanners never see a key-shaped literal in the source.
FAKE_PREFIX = "gs" + "k_"

CRITIC_OK = load("critic_ok.json")
CRITIC_REVISE = load("critic_revise.json")


def base_request(queen_available: bool = True, **over) -> PlanRequest:
    player = copy.deepcopy(load("player_state.json"))
    if not queen_available:
        player["heroes"]["Archer Queen"] = {"available": False, "level": 63, "unavailable_reason": "player marked unavailable"}
    data = {"mode": "prep", "confirmed_map": load("confirmed_map.json"), "player": player, "plan_version": 3}
    data.update(over)
    return PlanRequest.model_validate(data)


def plan(name: str) -> Plan:
    return Plan.model_validate(load(name))


def blockers_by_step(issues):
    return sorted((i.code, i.step_id) for i in issues if i.severity == Severity.blocker)


# ------------------------------------------------------------------ first deliverable: Queen loop


def test_queen_unavailable_names_step_and_revises_legally():
    llm = ScriptedLLM({"critic": [CRITIC_REVISE, CRITIC_OK], "revision": [{"plan": load("plan_no_queen.json")}]})
    res = run_pipeline(llm, base_request(queen_available=False), existing_plan=plan("plan_queen.json"))

    first = res.attempts[0]
    hero_issues = [i for i in first.issues if i.code == "HERO_UNAVAILABLE"]
    # The plan deploys the Queen in s2 and uses her ability in s3: both are named.
    assert {i.step_id for i in hero_issues if i.step_id} == {"s2", "s3"}
    assert all(i.severity == Severity.blocker for i in hero_issues)

    assert res.status == "approved"
    assert res.revision_count == 1
    assert [a.label for a in res.attempts] == ["initial", "revision"]
    assert "Archer Queen" not in res.plan.army.heroes
    assert not any("Archer Queen" in s.consumes.heroes + s.consumes.abilities for s in res.plan.steps)
    assert res.live_script is not None and res.live_script.plan_version == 3
    assert res.timing.total_ms >= 0 and res.timing.model_calls == 3  # critic, revision, critic


def test_unresolved_blocker_withholds_approval_and_callouts():
    llm = ScriptedLLM({"critic": [CRITIC_REVISE], "revision": [{"plan": load("plan_queen.json")}]})
    res = run_pipeline(llm, base_request(queen_available=False), existing_plan=plan("plan_queen.json"))
    assert res.status == "blocked"
    assert res.revision_count == 1  # only one automatic revision
    assert res.live_script is None
    assert "Archer Queen" in res.blocker_reason
    assert any(i.code == "HERO_UNAVAILABLE" and i.step_id == "s2" for i in res.issues)
    assert len(llm.calls) == 2  # critic + revision; revised plan is Python-blocked so no second critic call


def test_critic_cannot_approve_over_a_python_blocker():
    llm = ScriptedLLM({"critic": [CRITIC_OK], "revision": [{"plan": load("plan_queen.json")}]})
    res = run_pipeline(llm, base_request(queen_available=False), existing_plan=plan("plan_queen.json"))
    assert res.status == "blocked"


def test_clean_plan_is_approved_without_revision():
    llm = ScriptedLLM({"tactician": [{"plan": load("plan_queen.json")}], "critic": [CRITIC_OK]})
    res = run_pipeline(llm, base_request())
    assert res.status == "approved" and res.revision_count == 0
    assert res.output_source == "fixture"
    assert [c[0] for c in llm.calls] == ["tactician", "critic"]


# ------------------------------------------------------------------ cumulative consumption


def test_second_freeze_names_the_overspending_step():
    p = plan("plan_double_freeze.json")
    issues = rules.run_python_checks(p, base_request().confirmed_map, base_request().player, "prep")
    # army brings one Freeze Spell; s3 uses it legally, s5 overspends.
    overspend = [i for i in issues if i.code == "OVERSPEND_SPELL"]
    assert [(i.step_id) for i in overspend] == ["s5"]
    assert "Freeze Spell" in overspend[0].reason


def test_live_mode_budget_is_the_original_inventory_not_the_plans_claim():
    req = base_request(mode="live")
    live = copy.deepcopy(load("player_state.json"))
    live["live_inventory"] = {
        "troops": {"Giant": 8, "Wall Breaker": 6, "Wizard": 8, "Healer": 4, "Hog Rider": 10, "Archer": 30, "Barbarian": 20},
        "spells": {"Freeze Spell": 0, "Rage Spell": 2, "Healing Spell": 2, "Lightning Spell": 2},
        "heroes": ["Barbarian King", "Archer Queen"],
        "abilities": ["Archer Queen"],
    }
    req = PlanRequest.model_validate({**req.model_dump(mode="json"), "player": live})
    issues = rules.run_python_checks(plan("plan_queen.json"), req.confirmed_map, req.player, "live")
    codes = {(i.code, i.step_id) for i in issues if i.severity == Severity.blocker}
    assert ("EXCEEDS_LIVE_INVENTORY", None) in codes  # army claims a Freeze that is gone
    assert ("OVERSPEND_SPELL", "s3") in codes


def test_hero_ability_rules():
    p = plan("plan_queen.json").model_dump()
    p["steps"][1]["consumes"]["heroes"] = ["Barbarian King"]  # Queen never deployed
    issues = rules.check_consumption(Plan.model_validate(p), base_request().player, "prep")
    assert ("ABILITY_BEFORE_DEPLOY", "s3") in {(i.code, i.step_id) for i in issues}


# ------------------------------------------------------------------ army legality


def test_capacity_unlocks_and_unknown_units():
    p = plan("plan_queen.json").model_dump()
    p["army"]["troops"] = {"Golem": 9, "Meteor Golem": 1, "Not A Troop": 1}
    p["army"]["spells"] = {"Freeze Spell": 12}
    issues = rules.check_army(Plan.model_validate(p), base_request().player, "prep")
    codes = {i.code for i in issues}
    assert {"NOT_UNLOCKED", "UNKNOWN_UNIT", "OVER_SPELL_CAPACITY"} <= codes
    # Golem is 30 housing: 9 Golems = 270 > 240
    assert "OVER_TROOP_CAPACITY" in codes


def test_housing_comes_from_pinned_data():
    data = rules.game_data()
    assert data["version"] == "v0.19.1"
    assert rules.housing_space("troops", "Giant") == 5
    assert rules.housing_space("spells", "Freeze Spell") == 1
    t, s = rules.army_housing(plan("plan_queen.json").army.troops, plan("plan_queen.json").army.spells)
    assert (t, s) == (240, 11)


def test_marker_references_and_uncertain_markers():
    p = plan("plan_queen.json").model_dump()
    p["steps"][0]["marker_ids"] = ["m_deleted"]
    p["funnel"]["marker_ids"] = ["m_trap1"]
    issues = rules.check_markers(Plan.model_validate(p), base_request().confirmed_map)
    by = {(i.code, i.step_id): i.severity for i in issues}
    assert by[("UNKNOWN_MARKER", "s1")] == Severity.blocker
    assert by[("UNCERTAIN_MARKER", None)] == Severity.warning  # trap zone: uncertain, never blocker


def test_trap_zone_is_always_uncertain():
    cm = ConfirmedMap.model_validate(load("confirmed_map.json"))
    assert cm.marker("m_trap1").uncertain is True


def test_entry_overlapping_threats_is_a_warning():
    cm = load("confirmed_map.json")
    # Pull an Inferno and an Air Defense next to the entry anchor m_ss1.
    for m in cm["markers"]:
        if m["id"] == "m_inf1":
            m["box"] = [0.24, 0.38, 0.30, 0.42]
        if m["id"] == "m_ad1":
            m["box"] = [0.18, 0.40, 0.24, 0.44]
    issues = rules.check_entry_threats(plan("plan_queen.json"), ConfirmedMap.model_validate(cm))
    assert [i.code for i in issues] == ["ENTRY_OVERLAPPING_THREATS"]
    assert issues[0].severity == Severity.warning


def test_confirmed_map_is_what_the_tactician_sees():
    seen = {}

    class Spy(ScriptedLLM):
        def complete_json(self, role, system, user):
            seen[role] = json.loads(user)
            return super().complete_json(role, system, user)

    req = base_request()
    edited = req.model_dump(mode="json")
    edited["confirmed_map"]["markers"] = [m for m in edited["confirmed_map"]["markers"] if m["id"] != "m_ss2"]
    edited["confirmed_map"]["markers"].append(
        {"id": "m_new", "type": "scattershot", "box": [0.1, 0.1, 0.2, 0.15], "level": 1, "uncertain": False, "player_edited": True}
    )
    req = PlanRequest.model_validate(edited)
    llm = Spy({"tactician": [{"plan": load("plan_queen.json")}], "critic": [CRITIC_OK]})
    run_pipeline(llm, req)
    ids = [m["id"] for m in seen["tactician"]["confirmed_map"]["markers"]]
    assert "m_new" in ids and "m_ss2" not in ids
    assert "m_new" in [m["id"] for m in seen["critic"]["confirmed_map"]["markers"]]


# ------------------------------------------------------------------ live callouts: zero model calls


def test_advancing_the_raid_makes_no_model_or_network_call(monkeypatch):
    llm = ScriptedLLM({"tactician": [{"plan": load("plan_queen.json")}], "critic": [CRITIC_OK]})
    res = run_pipeline(llm, base_request())
    assert res.live_script is not None
    calls_before = len(llm.calls)

    def boom(*a, **k):
        raise AssertionError("network used while advancing the raid")

    monkeypatch.setattr(httpx.Client, "send", boom)
    monkeypatch.setattr(httpx.Client, "request", boom)

    script = res.live_script
    assert script.label == "Player-triggered"
    nxt = callouts.advance(script, "s2")  # player taps "Funnel complete"
    assert nxt.step_id == "s3"
    assert nxt.callout == res.plan.steps[2].callout
    assert callouts.advance(script, "s6") is None
    assert len(llm.calls) == calls_before


def test_live_script_tracks_remaining_inventory():
    res = run_pipeline(ScriptedLLM({"tactician": [{"plan": load("plan_queen.json")}], "critic": [CRITIC_OK]}), base_request())
    ev = {e.step_id: e for e in res.live_script.events}
    assert ev["s2"].remaining.heroes == []  # both deployed
    assert ev["s3"].remaining.spells["Freeze Spell"] == 0
    assert ev["s1"].remaining.troops["Giant"] == 0


def test_advance_unknown_step_is_an_error():
    res = run_pipeline(ScriptedLLM({"tactician": [{"plan": load("plan_queen.json")}], "critic": [CRITIC_OK]}), base_request())
    with pytest.raises(KeyError):
        callouts.advance(res.live_script, "s99")


# ------------------------------------------------------------------ model output validation


def test_invalid_tactician_output_gets_one_repair_then_fails():
    llm = ScriptedLLM({"tactician": [{"plan": {"nope": 1}}]})
    with pytest.raises(ModelOutputInvalid):
        run_tactician(llm, "prep", base_request().confirmed_map, base_request().player)
    assert len(llm.calls) == 2  # original + one repair


def test_invalid_then_valid_output_is_repaired():
    llm = ScriptedLLM({"tactician": [{"plan": {"nope": 1}}, {"plan": load("plan_queen.json")}]})
    plan_, calls = run_tactician(llm, "prep", base_request().confirmed_map, base_request().player)
    assert calls == 2 and plan_.steps[0].id == "s1"


def test_critic_unknown_step_ids_are_sanitized():
    out = CriticOutput.model_validate(
        {"verdict": "revise", "issues": [{"code": "X", "step_id": "s77", "severity": "warning", "reason": "r", "source": "python"}]}
    )
    issues = sanitize_critic_issues(out, plan("plan_queen.json"))
    assert issues[0].step_id is None and issues[0].source == "critic" and "s77" in issues[0].reason


def test_plan_schema_rejects_bad_ids_and_extra_fields():
    bad = load("plan_queen.json")
    bad["steps"][0]["id"] = "first"
    with pytest.raises(Exception):
        Plan.model_validate(bad)
    bad = load("plan_queen.json")
    bad["surprise"] = 1
    with pytest.raises(Exception):
        Plan.model_validate(bad)


# ------------------------------------------------------------------ Groq client


def _groq(handler, **kw) -> GroqClient:
    return GroqClient(api_key=FAKE_PREFIX + "test_secret", model="qwen/qwen3-32b", transport=httpx.MockTransport(handler), **kw)


def test_groq_client_request_shape_and_think_stripping():
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        content = '<think>hmm</think>```json\n{"ok": true}\n```'
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    out = _groq(handler).complete_json("critic", "sys", "usr")
    assert out == {"ok": True}
    assert seen["body"]["model"] == "qwen/qwen3-32b"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["auth"] == "Bearer " + FAKE_PREFIX + "test_secret"


def test_groq_errors_are_visible_and_never_leak_the_key():
    def handler(request):
        return httpx.Response(401, text="invalid api key")

    with pytest.raises(LLMUnavailable) as e:
        _groq(handler).complete_json("critic", "s", "u")
    assert "401" in str(e.value) and FAKE_PREFIX + "test_secret" not in str(e.value)

    def down(request):
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(LLMUnavailable) as e:
        _groq(down).complete_json("critic", "s", "u")
    assert FAKE_PREFIX + "test_secret" not in str(e.value)


def test_groq_client_requires_server_side_config(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(LLMUnavailable, match="GROQ_API_KEY"):
        GroqClient()
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with pytest.raises(LLMUnavailable, match="LLM_MODEL"):
        GroqClient()


# ------------------------------------------------------------------ HTTP routes


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("BATTLE_FIXTURE_MODE", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_route_reports_visible_error_when_model_unconfigured(client):
    r = client.post("/api/battle/plan", json=load("request_plan.json"))
    assert r.status_code == 503
    assert r.json()["detail"]["error"] == "model_unavailable"
    assert "GROQ_API_KEY" in r.json()["detail"]["message"]


def test_route_model_failure_is_a_503_not_a_fixture(client):
    class Down(ScriptedLLM):
        def complete_json(self, *a):
            raise LLMUnavailable("GroqCloud returned HTTP 503")

    client.app.dependency_overrides[get_llm_factory] = lambda: (lambda: Down({}))
    r = client.post("/api/battle/plan", json=load("request_plan.json"))
    assert r.status_code == 503 and "503" in r.json()["detail"]["message"]


def test_route_fixture_mode_end_to_end_queen_scenario(client, monkeypatch):
    monkeypatch.setenv("BATTLE_FIXTURE_MODE", "1")
    r = client.post("/api/battle/review", json=load("request_review_queen_unavailable.json"))
    assert r.status_code == 200, r.text
    body = BattleResponse.model_validate(r.json())
    assert body.output_source == "fixture" and body.status == "approved" and body.revision_count == 1
    assert body.plan_version == 2


def test_route_rejects_extra_fields(client):
    bad = load("request_plan.json")
    bad["surprise"] = True
    assert client.post("/api/battle/plan", json=bad).status_code == 422


def test_status_endpoint_never_returns_key(client, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", FAKE_PREFIX + "super_secret")
    monkeypatch.setenv("LLM_MODEL", "qwen/qwen3-32b")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    r = client.get("/api/battle/status")
    assert r.json() == {"fixture_mode": False, "model_configured": True, "model": "qwen/qwen3-32b", "server": "groq"}
    assert FAKE_PREFIX + "super_secret" not in r.text


# ------------------------------------------------------------------ shared examples stay valid


@pytest.mark.parametrize("name", ["response_approved.json", "response_revised.json", "response_rejected.json"])
def test_example_responses_match_schema(name):
    res = BattleResponse.model_validate(load(name))
    assert (res.status == "approved") == (res.live_script is not None)
    if res.status == "blocked":
        assert res.blocker_reason


def test_examples_inputs_validate():
    PlanRequest.model_validate(load("request_plan.json"))
    assert PlayerState.model_validate(load("player_state.json")).is_sample_data is True


# ------------------------------------------------------------------ adapter to Siva's shared contracts


def test_adapter_maps_to_shared_battle_review():
    from ..adapters import confirmed_map_from_scout, to_shared_review
    from ...contracts import BattleReview, ScoutResult

    approved = to_shared_review(BattleResponse.model_validate(load("response_revised.json")))
    assert isinstance(approved, BattleReview) and approved.status == "approved" and approved.source == "fixture"
    assert approved.plan_version == "2" and approved.steps[1].consumes == {"Barbarian King": 1, "Grand Warden": 1}
    assert approved.steps[2].consumes["Grand Warden ability"] == 1

    rejected = to_shared_review(BattleResponse.model_validate(load("response_rejected.json")))
    assert rejected.status == "rejected" and rejected.steps == []
    assert any(i.severity == "blocking" and i.target_id == "s2" for i in rejected.issues)

    scout = ScoutResult.model_validate(
        {"width": 100, "height": 200, "markers": [{"id": "a", "building_type": "Air Defense", "box": [0.1, 0.1, 0.2, 0.2], "confidence": 0.9},
                                                  {"id": "b", "building_type": "Scattershot", "box": [0.3, 0.3, 0.4, 0.4], "confidence": 0.8}]}
    )
    cm = confirmed_map_from_scout(scout, enemy_town_hall=13)
    assert [m.type.value for m in cm.markers] == ["air_defense", "scattershot"]


def test_groq_retries_on_rate_limit_then_succeeds(monkeypatch):
    from .. import llm as llm_mod

    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: None)
    n = {"c": 0}

    def handler(request):
        n["c"] += 1
        if n["c"] < 3:
            return httpx.Response(429, text='{"error":{"message":"Please try again in 2.5s."}}')
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": 1}'}}]})

    client = _groq(handler)
    assert client.complete_json("critic", "s", "u") == {"ok": 1}
    assert n["c"] == 3 and client.rate_limit_wait_s == 6.0


def test_groq_gives_up_after_repeated_rate_limits(monkeypatch):
    from .. import llm as llm_mod

    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: None)
    with pytest.raises(LLMUnavailable, match="429"):
        _groq(lambda r: httpx.Response(429, text="slow down")).complete_json("critic", "s", "u")


# ------------------------------------------------------------------ exposure only blocks when Python confirms


def _critic(code, step, reason, severity="blocker"):
    return CriticOutput.model_validate({"verdict": "revise", "issues": [{"code": code, "step_id": step, "severity": severity, "reason": reason, "source": "critic"}]})


def test_unconfirmed_exposure_blocker_becomes_warning():
    cm = ConfirmedMap.model_validate(load("confirmed_map.json"))
    out = _critic("FUNNEL_EXPOSURE", "s1", "Funnel exposed to m_ad3 near the town hall.")
    issue = sanitize_critic_issues(out, plan("plan_queen.json"), cm)[0]
    assert issue.severity == Severity.warning and issue.step_id == "s1" and "not confirmed by Python" in issue.reason


def test_python_confirmed_exposure_stays_blocker():
    cm = load("confirmed_map.json")
    for m in cm["markers"]:  # put m_inf1 and m_ad1 within the overlap radius
        if m["id"] == "m_inf1":
            m["box"] = [0.24, 0.38, 0.30, 0.42]
        if m["id"] == "m_ad1":
            m["box"] = [0.18, 0.40, 0.24, 0.44]
    cm = ConfirmedMap.model_validate(cm)
    out = _critic("ENTRY_EXPOSURE", "s1", "Entry exposed to m_inf1 and m_ad1.")
    assert sanitize_critic_issues(out, plan("plan_queen.json"), cm)[0].severity == Severity.blocker


def test_uncertain_marker_issue_can_only_warn():
    cm = ConfirmedMap.model_validate(load("confirmed_map.json"))
    out = _critic("ROUTE_UNSAFE", "s1", "Hidden trap at m_trap1 blocks the route.")
    assert sanitize_critic_issues(out, plan("plan_queen.json"), cm)[0].severity == Severity.warning


def test_non_exposure_critic_blocker_is_kept():
    cm = ConfirmedMap.model_validate(load("confirmed_map.json"))
    out = _critic("TRIGGER_NOT_VISIBLE", "s2", "Trigger cannot be seen by the player.")
    assert sanitize_critic_issues(out, plan("plan_queen.json"), cm)[0].severity == Severity.blocker


def test_python_blockers_unaffected_by_demotion():
    llm = ScriptedLLM({"critic": [CRITIC_OK], "revision": [{"plan": load("plan_queen.json")}]})
    res = run_pipeline(llm, base_request(queen_available=False), existing_plan=plan("plan_queen.json"))
    assert res.status == "blocked"


# ------------------------------------------------------------------ Scout scale (tile_px, range_tiles)


def _scaled_map(inf_box, ad_box, tile_px=22.7, inf_range=9, ad_range=10):
    cm = load("confirmed_map.json")
    cm["tile_px"] = tile_px
    for m in cm["markers"]:
        m["range_tiles"] = None
        if m["id"] == "m_inf1":
            m["box"], m["range_tiles"] = inf_box, inf_range
        if m["id"] == "m_ad1":
            m["box"], m["range_tiles"] = ad_box, ad_range
    return ConfirmedMap.model_validate(cm)


def test_range_px_formula_matches_scouts_definition():
    cm = _scaled_map([0.24, 0.38, 0.30, 0.42], [0.18, 0.40, 0.24, 0.44])
    assert round(rules.range_px(cm.marker("m_inf1"), cm), 2) == round(9 * 22.7 / 2 ** 0.5, 2)
    assert rules.range_px(cm.marker("m_ss1"), cm) is None  # no range_tiles -> no scale


def test_scale_overlap_uses_pixels_and_lower_bound():
    near = _scaled_map([0.30, 0.38, 0.36, 0.42], [0.18, 0.40, 0.24, 0.44])
    pairs = [o for o in rules.threat_overlaps(near) if {o["a"], o["b"]} == {"m_inf1", "m_ad1"}]
    assert pairs and pairs[0]["basis"] == "range_tiles"
    # Same pair pushed far apart: no overlap even though the old 0.12 heuristic might have been close.
    far = _scaled_map([0.80, 0.80, 0.86, 0.84], [0.18, 0.40, 0.24, 0.44])
    assert not [o for o in rules.threat_overlaps(far) if {o["a"], o["b"]} == {"m_inf1", "m_ad1"}]


def test_missing_scale_falls_back_to_heuristic():
    cm = ConfirmedMap.model_validate(load("confirmed_map.json"))
    assert all(o["basis"] == "heuristic" for o in rules.threat_overlaps(cm))


def test_scout_payload_with_scale_fields_validates():
    cm = load("confirmed_map.json")
    cm["tile_px"] = 22.7
    cm["markers"][0]["range_tiles"] = None
    cm["markers"][1]["range_tiles"] = 7
    assert ConfirmedMap.model_validate(cm).tile_px == 22.7


def test_calibrated_scale_uses_full_ranges_estimate_uses_lower_bound():
    # Pair distance between the 0.7x and 1.0x reach: overlaps only when calibrated.
    base = _scaled_map([0.30, 0.38, 0.36, 0.42], [0.18, 0.40, 0.24, 0.44]).model_dump(mode="json")
    cm_est = ConfirmedMap.model_validate(base)
    a, b = cm_est.marker("m_inf1"), cm_est.marker("m_ad1")
    reach = rules.range_px(a, cm_est) + rules.range_px(b, cm_est)
    d = rules._dist_px(a, b, cm_est)
    scale = (0.85 * reach) / d  # place the pair at 0.85 of full reach
    for m in base["markers"]:
        if m["id"] == "m_inf1":
            cx, cy = (0.18 + 0.24) / 2, (0.40 + 0.44) / 2  # ad1 centre
            m["box"] = [cx + 0.12 * scale - 0.03, cy - 0.02, cx + 0.12 * scale + 0.03, cy + 0.02]
    est = ConfirmedMap.model_validate(base)
    cal = ConfirmedMap.model_validate({**base, "tile_px_calibrated": True})
    pair = lambda cm: [o for o in rules.threat_overlaps(cm) if {o["a"], o["b"]} == {"m_inf1", "m_ad1"}]
    d2 = rules._dist_px(est.marker("m_inf1"), est.marker("m_ad1"), est)
    full = rules.range_px(est.marker("m_inf1"), est) + rules.range_px(est.marker("m_ad1"), est)
    assert 0.7 * full < d2 <= full  # sanity: between the two thresholds
    assert pair(cal) and not pair(est)


def test_scaled_scout_fixture_validates_offline():
    import json as _json
    from pathlib import Path as _P

    path = _P(__file__).resolve().parents[2] / "scout" / "fixtures" / "th13_battle_confirmed_map_scaled.json"
    if not path.exists():
        pytest.skip("scaled Scout fixture not present")
    cm = ConfirmedMap.model_validate(_json.loads(path.read_text()))
    assert cm.tile_px and cm.tile_px_calibrated is False
    pairs = rules.threat_overlaps(cm)
    assert pairs and all(p["basis"] == "range_tiles" for p in pairs)


# ------------------------------------------------------------------ entry side exposure


def test_entry_side_exposure_ranks_sides_and_warns_on_worst():
    cm = ConfirmedMap.model_validate(load("confirmed_map.json"))
    table = rules.entry_side_exposure(cm)
    assert set(table) == set(rules.ENTRY_SIDES) and all(v >= 0 for v in table.values())
    worst = max(table, key=table.get)
    best = min(table.values())
    if table[worst] - best >= 2.0:
        p = plan("plan_queen.json").model_dump()
        p["entry"]["side"] = worst
        issues = rules.check_entry_side(Plan.model_validate(p), cm)
        assert [i.code for i in issues] == ["ENTRY_SIDE_NOT_CLEAREST"] and issues[0].severity == Severity.warning
    clear = [s for s, v in table.items() if v == best][0]
    p = plan("plan_queen.json").model_dump()
    p["entry"]["side"] = clear
    assert rules.check_entry_side(Plan.model_validate(p), cm) == []


def test_entry_side_table_is_sent_to_tactician_and_critic():
    seen = {}

    class Spy(ScriptedLLM):
        def complete_json(self, role, system, user):
            seen[role] = json.loads(user)
            return super().complete_json(role, system, user)

    run_pipeline(Spy({"tactician": [{"plan": load("plan_queen.json")}], "critic": [CRITIC_OK]}), base_request())
    assert "entry_side_exposure" in seen["tactician"]["python"]
    assert "entry_side_exposure" in seen["critic"]["python"]


def test_entry_side_on_real_scout_map():
    import json as _j
    from pathlib import Path as _P

    path = _P(__file__).resolve().parents[2] / "scout" / "fixtures" / "th13_battle_confirmed_map_scaled.json"
    if not path.exists():
        pytest.skip("scaled Scout fixture not present")
    table = rules.entry_side_exposure(ConfirmedMap.model_validate(_j.loads(path.read_text())))
    assert min(table.values()) < max(table.values())  # the real base has a clearer side


def test_unaddressed_threat_blocker_needs_python_confirmation():
    cm = ConfirmedMap.model_validate(load("confirmed_map.json"))
    out = _critic("UNADDRESSED_THREAT", "s5", "Inferno Tower 1 overlaps Air Defense 1 but is not addressed.")
    assert sanitize_critic_issues(out, plan("plan_queen.json"), cm)[0].severity == Severity.warning


def test_local_base_url_needs_no_groq_key_and_never_sends_it(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1/")
    monkeypatch.setenv("GROQ_API_KEY", FAKE_PREFIX + "must_not_be_sent")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"choices": [{"message": {"content": "{\"ok\": true}"}}]})

    c = GroqClient(model="qwen2.5:7b", transport=httpx.MockTransport(handler))
    assert c.complete_json("critic", "s", "u") == {"ok": True}
    assert seen["url"] == "http://localhost:11434/v1/chat/completions"
    assert seen["auth"] is None
