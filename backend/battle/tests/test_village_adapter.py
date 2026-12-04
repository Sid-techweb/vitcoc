"""Village snapshot -> Battle player state."""
import copy
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.battle.router import router
from backend.battle.village_adapter import PlayerStateIncomplete, player_state_from_village

SNAP = json.loads((Path(__file__).resolve().parents[2] / "village" / "fixtures" / "snapshot_th12_sample.json").read_text(encoding="utf-8"))
client = TestClient(FastAPI())
client.app.include_router(router)


def snap(**over):
    s = copy.deepcopy(SNAP)
    s.update(over)
    return s


def test_capacity_from_pinned_data_and_missing_spell_factory_is_reported():
    with pytest.raises(PlayerStateIncomplete) as e:
        player_state_from_village(SNAP)
    assert any("spell capacity" in m for m in e.value.missing)
    r = player_state_from_village(SNAP, spell_capacity=11)
    assert r.player.troop_capacity == 260  # 4 Army Camps at level 9 x 65
    assert r.player.spell_capacity == 11
    assert r.player.is_sample_data and r.player.source == "sample"
    assert any("Sample data" in n for n in r.notes)


def test_units_come_from_research_and_split_into_troops_and_spells():
    r = player_state_from_village(SNAP, spell_capacity=11)
    assert r.player.unlocked_troops == ["Balloon", "Lava Hound"]
    assert r.player.unlocked_spells == ["Freeze Spell", "Lightning Spell", "Rage Spell"]


def test_spell_factories_sum_capacity():
    s = snap(buildings=SNAP["buildings"] + [{"id": "spell-factory#1", "item": "spell-factory", "level": 6},
                                            {"id": "dark-spell-factory#1", "item": "dark-spell-factory", "level": 3}])
    assert player_state_from_village(s).player.spell_capacity == 10 + 1  # pinned data: Spell Factory 6 = 10, Dark Spell Factory 3 = 1


def test_only_marked_or_running_upgrades_make_a_hero_unavailable():
    heroes = [
        {"item": "barbarian-king", "level": 60, "marked_unavailable": True},
        {"item": "archer-queen", "level": 60, "upgrading_until": "2026-12-05T09:00:00+05:30"},  # still running
        {"item": "grand-warden", "level": 30, "upgrading_until": "2026-12-04T08:00:00+05:30"},  # finished before snapshot
    ]
    p = player_state_from_village(snap(heroes=heroes), spell_capacity=11).player
    assert p.heroes["Barbarian King"].available is False
    assert p.heroes["Barbarian King"].unavailable_reason == "player marked unavailable"
    assert p.heroes["Archer Queen"].available is False and "in progress" in p.heroes["Archer Queen"].unavailable_reason
    assert p.heroes["Grand Warden"].available is True


def test_suggested_upgrades_never_change_availability():
    # The adapter has no schedule input; a snapshot with an extra suggested-job key is still all-available.
    s = snap(suggested_jobs=[{"item": "archer-queen", "to_level": 61, "preview": True}])
    p = player_state_from_village(s, spell_capacity=11).player
    assert all(h.available for h in p.heroes.values())


def test_town_hall_above_12_is_refused():
    with pytest.raises(PlayerStateIncomplete):
        player_state_from_village(snap(town_hall=13), spell_capacity=11)


def test_route_returns_player_and_lists_missing_fields():
    ok = client.post("/api/battle/player-from-village", json={"snapshot": SNAP, "spell_capacity": 11})
    assert ok.status_code == 200 and ok.json()["player"]["troop_capacity"] == 260
    bad = client.post("/api/battle/player-from-village", json={"snapshot": SNAP})
    assert bad.status_code == 422 and bad.json()["detail"]["missing"]
    assert client.post("/api/battle/player-from-village", json={}).status_code == 422
