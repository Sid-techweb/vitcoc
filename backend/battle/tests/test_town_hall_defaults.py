"""Default attacker state per Town Hall, from the pinned game data."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.battle.router import router
from backend.battle.town_hall_defaults import player_state_for_town_hall

client = TestClient(FastAPI())
client.app.include_router(router)


def test_units_grow_with_town_hall_and_respect_unlock_levels():
    th3, th9, th12 = (player_state_for_town_hall(t).player for t in (3, 9, 12))
    assert {"Barbarian", "Archer", "Giant", "Goblin"} <= set(th3.unlocked_troops)
    assert "Lava Hound" not in th3.unlocked_troops and "Lava Hound" in th9.unlocked_troops
    assert "Yeti" not in th9.unlocked_troops and "Yeti" in th12.unlocked_troops  # Yeti needs TH12
    assert "Dragon Rider" not in th12.unlocked_troops  # TH13
    assert th3.unlocked_spells == []  # no Spell Factory before TH5
    assert len(th12.unlocked_troops) > len(th9.unlocked_troops) > len(th3.unlocked_troops)


def test_heroes_follow_the_hero_hall():
    assert player_state_for_town_hall(6).player.heroes == {}
    assert set(player_state_for_town_hall(7).player.heroes) == {"Barbarian King"}
    assert set(player_state_for_town_hall(12).player.heroes) == {
        "Barbarian King", "Archer Queen", "Grand Warden", "Minion Prince"}
    assert "Royal Champion" in player_state_for_town_hall(13).player.heroes
    assert all(h.available for h in player_state_for_town_hall(12).player.heroes.values())


def test_capacity_comes_from_camps_and_factories_allowed_at_that_town_hall():
    p12 = player_state_for_town_hall(12).player
    assert p12.troop_capacity == 4 * 70  # 4 Army Camps, highest level allowed at TH12 (pinned data: level 10 = 70)
    assert p12.spell_capacity == 10 + 1  # Spell Factory 6 (10) + Dark Spell Factory 6 (1)
    assert player_state_for_town_hall(3).player.troop_capacity == 2 * 35
    assert player_state_for_town_hall(3).player.spell_capacity == 0


def test_result_is_labelled_as_an_assumption():
    r = player_state_for_town_hall(10)
    assert r.player.is_sample_data is False and r.player.attacker_town_hall == 10
    assert any("Assumed from Town Hall 10" in n for n in r.notes)


@pytest.mark.parametrize("bad", [0, 20])
def test_out_of_range_town_hall_is_rejected(bad):
    with pytest.raises(ValueError):
        player_state_for_town_hall(bad)
    assert client.get(f"/api/battle/player-for-town-hall/{bad}").status_code == 422


@pytest.mark.parametrize("th", range(1, 20))
def test_every_town_hall_gets_a_player_the_planner_accepts(th):
    r = player_state_for_town_hall(th)
    assert r.player.attacker_town_hall == th and r.player.troop_capacity > 0
    assert (th >= 7) == bool(r.player.heroes)
    assert (th >= 5) == bool(r.player.unlocked_spells)


def test_route_returns_a_player_the_planner_accepts():
    r = client.get("/api/battle/player-for-town-hall/11")
    assert r.status_code == 200
    body = r.json()["player"]
    assert body["attacker_town_hall"] == 11 and body["troop_capacity"] > 0
