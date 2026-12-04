"""The recorded real detector run and its corrected maps must stay valid and consistent."""
import json
from pathlib import Path

import pytest

from backend.scout.schemas import ConfirmedMap, ScoutResult

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def test_recorded_scan_is_valid():
    res = ScoutResult.model_validate_json((FIX / "th13_enemy_base.scout.json").read_text(encoding="utf-8"))
    assert res.model.name == "keremberke/yolov5m-clash-of-clans"
    assert (res.image.width, res.image.height) == (1920, 1920)
    assert res.enemy_town_hall.level == 13 and not res.enemy_town_hall.confirmed


def test_corrected_maps_are_valid_for_battle():
    cm = ConfirmedMap.model_validate_json((FIX / "th13_confirmed_map.json").read_text(encoding="utf-8"))
    assert cm.enemy_town_hall.confirmed and cm.enemy_town_hall.level == 13
    counts = {}
    for m in cm.markers:
        counts[m.building_type.value] = counts.get(m.building_type.value, 0) + 1
    assert counts["air_defense"] == 4 and counts["inferno_tower"] == 3 and counts["scattershot"] == 2
    battle = pytest.importorskip("backend.battle.schemas")
    battle.ConfirmedMap.model_validate(json.loads((FIX / "th13_battle_confirmed_map.json").read_text()))
