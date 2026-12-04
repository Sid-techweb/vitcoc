import pytest
from pydantic import ValidationError

from backend.scout.core import DETECTOR_CLASS_MAP, RawDetection, build_result, load_gamedata
from backend.scout.edits import EditError, apply_edits
from backend.scout.schemas import (
    BuildingType,
    Calibration,
    Certainty,
    ConfirmRequest,
    Detection,
)
from backend.scout.service import BadImage, scan


# ---- detection output ---------------------------------------------------------------


def test_scan_returns_dimensions_and_normalised_boxes(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    assert (res.image.width, res.image.height) == (1000, 800)
    assert res.mode == "model"
    ad = next(d for d in res.detections if d.raw_label == "ad" and d.confidence == 0.91)
    assert ad.box == (0.1, 0.125, 0.16, 0.2)
    for d in res.detections:
        x0, y0, x1, y1 = d.box
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
        assert d.certainty == Certainty.detected


def test_ids_are_stable_and_unique(png_bytes, fake_detector):
    a = scan(png_bytes, detector=fake_detector)
    b = scan(png_bytes, detector=type(fake_detector)(list(reversed(fake_detector.raws))))
    assert [d.id for d in a.detections] == [d.id for d in b.detections]
    assert [d.box for d in a.detections] == [d.box for d in b.detections]
    assert len({d.id for d in a.detections}) == len(a.detections)
    assert a.scan_id == b.scan_id
    # numbered top-to-bottom within a type
    ads = sorted((d for d in a.detections if d.building_type == BuildingType.air_defense), key=lambda d: d.id)
    assert [d.id for d in ads] == ["air_defense-1", "air_defense-2"] and ads[0].box[1] < ads[1].box[1]


def test_all_detector_classes_are_mapped():
    expected = {"ad", "airsweeper", "bombtower", "canon", "clancastle", "eagle", "inferno", "kingpad", "mortar",
                "queenpad", "rcpad", "scattershot", "th13", "wardenpad", "wizztower", "xbow"}
    assert set(DETECTOR_CLASS_MAP) == expected


def test_unknown_class_and_out_of_frame_boxes():
    raws = [RawDetection("mystery", 10, 10, 50, 50, 0.5), RawDetection("ad", -20, -20, 40, 40, 0.6),
            RawDetection("ad", 50, 50, 50, 90, 0.6)]  # zero-width box dropped
    res = build_result(raws, 100, 100, "x" * 64, model=None)
    types = sorted(d.building_type.value for d in res.detections)
    assert types == ["air_defense", "unknown"]
    ad = next(d for d in res.detections if d.building_type == BuildingType.air_defense)
    assert ad.box == (0.0, 0.0, 0.4, 0.4)
    assert any("mystery" in w for w in res.warnings)


def test_priority_and_town_hall_needs_player_confirmation(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    pri = {d.building_type for d in res.detections if d.priority}
    assert pri == {BuildingType.air_defense, BuildingType.inferno_tower, BuildingType.scattershot,
                   BuildingType.clan_castle}
    # One detector class "th13" covers every Town Hall look: a box locates the Town Hall, never gives its level.
    assert res.enemy_town_hall.level is None and res.enemy_town_hall.confirmed is False
    assert res.enemy_town_hall.marker_id == "town_hall-1" and "Enter the enemy Town Hall level" in res.enemy_town_hall.hint
    assert any("not confirmed" in w for w in res.warnings)
    assert all(d.level is None and not d.level_confirmed for d in res.detections)


def test_uncertain_zones_cover_traps_and_cc(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    kinds = {(z.kind, z.near_marker_id) for z in res.uncertain_zones}
    assert ("clan_castle_troops", "clan_castle-1") in kinds
    assert ("possible_traps", "inferno_tower-1") in kinds
    assert all(z.certainty == Certainty.uncertain for z in res.uncertain_zones)


# ---- ranges -------------------------------------------------------------------------


def test_range_in_tiles_only_when_not_calibrated(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    ad = next(d for d in res.detections if d.building_type == BuildingType.air_defense)
    assert ad.range.tiles == 10 and ad.range.radius_norm_x is None
    sc = next(d for d in res.detections if d.building_type == BuildingType.scattershot)
    assert (sc.range.tiles, sc.range.min_tiles) == (10, 3)
    assert "clash-of-clans-data@" in ad.range.source
    cc = next(d for d in res.detections if d.building_type == BuildingType.clan_castle)
    assert cc.range is None  # no verified value -> nothing drawn
    assert any("calibrate to draw ranges" in w for w in res.warnings)


def test_scale_estimate_is_labelled_and_never_draws(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    cal = res.calibration
    assert cal.estimated and not cal.calibrated and cal.method == "auto_footprint_estimate"
    # fake boxes: AD 60px/3, inferno 40px/2, scattershot 60px/3, CC 40px/3, TH 80px/4, cannon 40px/3
    assert cal.tile_px == pytest.approx(20.0)
    assert all(d.range is None or d.range.radius_norm_x is None for d in res.detections)


def test_scale_estimate_needs_enough_buildings(png_bytes, fake_detector):
    res = scan(png_bytes, detector=type(fake_detector)([RawDetection("ad", 100, 100, 160, 160, 0.9)]))
    assert res.calibration.tile_px is None and not res.calibration.estimated
    assert any("not calibrated" in w for w in res.warnings)


def test_player_calibration_overrides_estimate(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    cm = _confirm(res, [], calibration={"calibrated": True, "tile_px": 30, "method": "two_click"})
    assert cm.calibration.calibrated and cm.calibration.tile_px == 30 and not cm.calibration.estimated
    ad = next(m for m in cm.markers if m.building_type == BuildingType.air_defense)
    assert ad.range.radius_norm_x is not None


def test_range_drawn_when_calibrated(png_bytes, fake_detector):
    cal = Calibration(calibrated=True, tile_px=20 * 2 ** 0.5, tile_height_px=15 * 2 ** 0.5, method="test")
    res = scan(png_bytes, calibration=cal, detector=fake_detector)
    ad = next(d for d in res.detections if d.building_type == BuildingType.air_defense)
    assert ad.range.radius_norm_x == pytest.approx(10 * 20 / 1000)
    assert ad.range.radius_norm_y == pytest.approx(10 * 15 / 800)


def test_calibration_requires_scale():
    with pytest.raises(ValidationError):
        Calibration(calibrated=True)


def test_gamedata_is_pinned():
    g = load_gamedata()
    assert g["commit"] == "7afaa0375e5865c04021836a3a4192ffcfea092d" and g["licence"] == "MIT"
    assert g["defenses"]["scattershot"]["count_per_th"].get("12") is None
    assert g["defenses"]["air-defense"]["count_per_th"]["12"] == 4


# ---- bad input ----------------------------------------------------------------------


def test_rejects_non_image(fake_detector):
    with pytest.raises(BadImage):
        scan(b"not an image", detector=fake_detector)
    with pytest.raises(BadImage):
        scan(b"", detector=fake_detector)


@pytest.mark.parametrize("box", [(0.5, 0.5, 0.4, 0.6), (-0.1, 0, 0.2, 0.2), (0, 0, 1.2, 0.5)])
def test_box_validation(box):
    with pytest.raises(ValidationError):
        Detection(id="x", building_type=BuildingType.cannon, box=box)


# ---- player corrections -> confirmed map --------------------------------------------


def _confirm(res, edits, **kw):
    return apply_edits(ConfirmRequest.model_validate({"scout": res.model_dump(mode="json"), "edits": edits, **kw}))


def test_add_move_relabel_delete_reflected_in_confirmed_map(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    cm = _confirm(res, [
        {"op": "add", "building_type": "air_defense", "box": [0.8, 0.1, 0.86, 0.18]},
        {"op": "move", "id": "inferno_tower-1", "box": [0.40, 0.40, 0.45, 0.45]},
        {"op": "relabel", "id": "cannon-1", "building_type": "x_bow"},
        {"op": "delete", "id": "clan_castle-1"},
        {"op": "set_level", "id": "air_defense-1", "level": 10},
        {"op": "confirm", "id": "scattershot-1"},
    ], enemy_town_hall_level=12)
    by_id = {m.id: m for m in cm.markers}
    added = by_id["player-air_defense-1"]
    assert added.origin == "player" and added.certainty == Certainty.user_corrected and added.priority
    assert by_id["inferno_tower-1"].box == (0.4, 0.4, 0.45, 0.45)
    assert by_id["inferno_tower-1"].certainty == Certainty.user_corrected
    assert by_id["cannon-1"].building_type == BuildingType.x_bow and by_id["cannon-1"].range.tiles == 14
    assert "clan_castle-1" not in by_id
    assert not any(z.near_marker_id == "clan_castle-1" for z in cm.uncertain_zones)
    assert by_id["air_defense-1"].level == 10 and by_id["air_defense-1"].level_confirmed
    assert by_id["scattershot-1"].certainty == Certainty.user_confirmed
    assert cm.enemy_town_hall.level == 12 and cm.enemy_town_hall.confirmed
    assert [r.op for r in cm.edits_applied] == ["add", "move", "relabel", "delete", "set_level", "confirm"]
    # TH12 has no Scattershot: the sanity check must say so
    assert any("scattershot" in w and "TH12 allows 0" in w for w in cm.warnings)


def test_map_version_changes_with_any_marker_change(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    base = _confirm(res, [])
    same = _confirm(res, [])
    moved = _confirm(res, [{"op": "move", "id": "air_defense-1", "box": [0.1, 0.1, 0.2, 0.2]}])
    th = _confirm(res, [], enemy_town_hall_level=13)
    assert base.map_version == same.map_version
    assert len({base.map_version, moved.map_version, th.map_version}) == 3


def test_edit_on_missing_marker_is_rejected(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    with pytest.raises(EditError):
        _confirm(res, [{"op": "delete", "id": "clan_castle-1"}, {"op": "move", "id": "clan_castle-1",
                                                                 "box": [0.1, 0.1, 0.2, 0.2]}])


def test_deleting_town_hall_marker_clears_link(png_bytes, fake_detector):
    res = scan(png_bytes, detector=fake_detector)
    cm = _confirm(res, [{"op": "delete", "id": "town_hall-1"}])
    assert cm.enemy_town_hall.marker_id is None


def test_benchmark_coverage_marks_untested_town_halls_and_separates_the_three_measures():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("scout_evaluate", Path(__file__).resolve().parents[1] / "tools" / "evaluate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    table = mod.coverage_table({13: {"images": 13, "th_found": 13, "th_gt": 13, "prio_tp": 130, "prio_gt": 130}})
    rows = {int(r.split("|")[1]): r for r in table.splitlines()[2:]}
    assert len(rows) == 19 and "untested" in rows[7] and "untested" in rows[19]  # no number is invented for unlabelled Town Halls
    assert "13 / 13 (100%)" in rows[13] and "130 / 130" in rows[13]
    assert "level is never inferred" in rows[13]  # exact level is not claimed from a single Town Hall class
