"""Scout output must validate against the teammates' real schemas (imported, not copied)."""
import pytest

from backend.scout.adapters import NotReadyForBattle, to_battle_confirmed_map, to_shared_scout_result
from backend.scout.edits import apply_edits
from backend.scout.schemas import ConfirmRequest
from backend.scout.service import scan


def _cm(res, edits=(), th=None):
    body = {"scout": res.model_dump(mode="json"), "edits": list(edits)}
    if th:
        body["enemy_town_hall_level"] = th
    return apply_edits(ConfirmRequest.model_validate(body))


def test_shared_contract(png_bytes, fake_detector):
    contracts = pytest.importorskip("backend.contracts")
    res = scan(png_bytes, detector=fake_detector)
    shared = contracts.ScoutResult.model_validate(to_shared_scout_result(res))
    assert (shared.width, shared.height) == (1000, 800) and len(shared.markers) == 7


def test_battle_confirmed_map(png_bytes, fake_detector):
    battle = pytest.importorskip("backend.battle.schemas")
    res = scan(png_bytes, detector=fake_detector)
    cm = _cm(res, [{"op": "add", "building_type": "air_defense", "box": [0.8, 0.1, 0.86, 0.18]},
                   {"op": "set_level", "id": "air_defense-1", "level": 10}], th=13)
    out = battle.ConfirmedMap.model_validate(to_battle_confirmed_map(cm))
    by_id = {m.id: m for m in out.markers}
    assert out.enemy_town_hall == 13
    assert by_id["player-air_defense-1"].player_edited
    assert by_id["air_defense-1"].level == 10
    assert by_id["cannon-1"].type.value == "other" and by_id["cannon-1"].uncertain  # conf 0.40
    assert any(m.type.value == "trap_zone" and m.uncertain for m in out.markers)


def test_battle_map_version_changes_on_correction(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    a = to_battle_confirmed_map(_cm(res, th=13))
    b = to_battle_confirmed_map(_cm(res, [{"op": "delete", "id": "cannon-1"}], th=13))
    assert a["map_version"] != b["map_version"] and a["map_version"] >= 1
    assert to_battle_confirmed_map(_cm(res, th=13), map_version=4)["map_version"] == 4


def test_battle_needs_town_hall(fake_detector, png_bytes):
    fake_detector.raws = [r for r in fake_detector.raws if r.label != "th13"]
    res = scan(png_bytes, detector=fake_detector)
    with pytest.raises(NotReadyForBattle):
        to_battle_confirmed_map(_cm(res))


def test_scale_fields_when_requested(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    out = to_battle_confirmed_map(_cm(res, th=13), scale_fields=True)
    assert out["tile_px"] == pytest.approx(20.0)
    by_id = {m["id"]: m for m in out["markers"]}
    assert by_id["air_defense-1"]["range_tiles"] == 10
    assert by_id["clan_castle-1"]["range_tiles"] is None
    assert all(m["range_tiles"] is None for m in out["markers"] if m["type"] == "trap_zone")
    plain = to_battle_confirmed_map(_cm(res, th=13), scale_fields=False)
    assert "tile_px" not in plain and all("range_tiles" not in m for m in plain["markers"])


def test_auto_detect_matches_battle_schema(png_bytes, fake_detector):
    battle = pytest.importorskip("backend.battle.schemas")
    res = scan(png_bytes, detector=fake_detector)
    battle.ConfirmedMap.model_validate(to_battle_confirmed_map(_cm(res, th=13)))  # whatever main declares


def test_calibrated_flag_sent_only_when_battle_declares_it(png_bytes, fake_detector, monkeypatch):
    from backend.scout import adapters

    res = scan(png_bytes, detector=fake_detector)
    monkeypatch.setattr(adapters, "battle_accepts_field", lambda name: True)
    est = adapters.to_battle_confirmed_map(_cm(res, th=13), scale_fields=True)
    assert est["tile_px_calibrated"] is False
    cal = {"scout": res.model_dump(mode="json"), "edits": [], "enemy_town_hall_level": 13,
           "calibration": {"calibrated": True, "tile_px": 30, "method": "two_click"}}
    out = adapters.to_battle_confirmed_map(apply_edits(ConfirmRequest.model_validate(cal)), scale_fields=True)
    assert out["tile_px_calibrated"] is True and out["tile_px"] == 30
    monkeypatch.setattr(adapters, "battle_accepts_field", lambda name: False)
    assert "tile_px_calibrated" not in adapters.to_battle_confirmed_map(_cm(res, th=13), scale_fields=True)
