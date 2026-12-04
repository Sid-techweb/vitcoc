"""Blacksmith equipment and magic items: planned only from what the player holds, and re-checked by the Chief Reviewer."""
from datetime import timedelta

import pytest

from backend.village import gamedata
from backend.village.importer import ImportRequest, from_export
from backend.village.pipeline import hero_availability, run
from backend.village.planner import plan
from backend.village.reviewer import review
from backend.village.schemas import BuildingState, EquipmentUpgrade, MagicItemUse, Ore, PlanRequest


def with_smith(snap, level=2, ore=Ore(shiny=1000, glowy=100, starry=10), equipment=None, magic=None):
    return snap.model_copy(update={
        "buildings": [*snap.buildings, BuildingState(id="blacksmith#1", item="blacksmith", level=level)],
        "ore": ore, "equipment": equipment if equipment is not None else {"rage-vial": 1, "giant-gauntlet": 1},
        "magic_items": magic or {}})


def codes(rev):
    return {(i.code, i.job_id) for i in rev.issues if i.severity == "blocking"}


def test_pinned_data_is_loaded():
    assert gamedata.equipment("rage-vial")["hero"] == "barbarian-king"
    assert gamedata.magic_item("book-of-heroes")["effect"]["type"] == "instant-complete"


def test_equipment_is_planned_only_from_owned_equipment_and_entered_ore(snap, war):
    s = with_smith(snap)
    sched = plan(s, war)
    assert sched.equipment, "owned equipment the ore can pay for must be planned"
    for u in sched.equipment:
        assert u.equipment in s.equipment and u.from_level == s.equipment[u.equipment]
    spent = {k: sum(getattr(u, k) for u in sched.equipment) for k in ("shiny", "glowy", "starry")}
    assert sched.ore_remaining.shiny == s.ore.shiny - spent["shiny"]
    assert review(s, war, sched).status == "approved"


def test_no_ore_balance_means_no_equipment_and_says_why(snap, war):
    s = with_smith(snap).model_copy(update={"ore": None})
    sched = plan(s, war)
    assert sched.equipment == [] and any("Ore balances were not entered" in a for a in sched.assumptions)


def test_no_blacksmith_means_no_equipment(snap, war):
    s = snap.model_copy(update={"ore": Ore(shiny=999999, glowy=9999, starry=999), "equipment": {"rage-vial": 1}})
    sched = plan(s, war)
    assert sched.equipment == [] and any("No Blacksmith" in a for a in sched.assumptions)


def test_blacksmith_level_caps_equipment(snap, war):
    s = with_smith(snap, level=1, equipment={"rage-vial": 9}, ore=Ore(shiny=10**6, glowy=10**5, starry=10**4))
    assert plan(s, war).equipment == []  # Blacksmith 1 allows common equipment only up to level 9


def test_reviewer_rejects_overspent_ore_and_unowned_equipment(snap, war):
    s = with_smith(snap, ore=Ore(shiny=100, glowy=0, starry=0), equipment={"rage-vial": 1})
    cost = gamedata.ore_cost("rage-vial", 2)
    up = EquipmentUpgrade(id="rage-vial->2", equipment="rage-vial", name="Rage Vial 1 -> 2", hero="barbarian-king", from_level=1,
                          to_level=2, reason="t", **cost)
    sched = plan(s, war).model_copy(update={"equipment": [up]})
    assert ("DOUBLE_SPEND_ORE", "rage-vial->2") in codes(review(s, war, sched))
    ghost = up.model_copy(update={"id": "x", "equipment": "giant-gauntlet"})
    assert ("EQUIPMENT_NOT_OWNED", "x") in codes(review(s, war, plan(s, war).model_copy(update={"equipment": [ghost]})))
    wrong = up.model_copy(update={"shiny": 1})
    assert any(c == "ORE_COST_MISMATCH" for c, _ in codes(review(with_smith(snap), war, plan(snap, war).model_copy(update={"equipment": [wrong]}))))


def test_book_of_heroes_covers_a_hero_upgrade_that_runs_into_the_war(snap, war):
    ends = war.start + timedelta(hours=6)
    heroes = [h.model_copy(update={"upgrading_until": ends}) if h.item == "archer-queen" else h for h in snap.heroes]
    s = with_smith(snap, magic={"book-of-heroes": 1}).model_copy(update={"heroes": heroes})
    sched = plan(s, war)
    assert [(m.item, m.target) for m in sched.magic_items][0] == ("book-of-heroes", "archer-queen")
    assert sched.magic_items[0].use_by < war.start
    assert review(s, war, sched).status == "approved"
    # a suggestion changes nothing until the player confirms it
    unconfirmed = next(a for a in hero_availability(s, war, sched, []) if a.item == "archer-queen")
    confirmed = next(a for a in hero_availability(s, war, sched, [sched.magic_items[0].id]) if a.item == "archer-queen")
    assert not unconfirmed.available_for_war and confirmed.available_for_war


def test_no_book_in_the_inventory_means_none_is_suggested(snap, war):
    heroes = [h.model_copy(update={"upgrading_until": war.start + timedelta(hours=6)}) if h.item == "archer-queen" else h for h in snap.heroes]
    s = with_smith(snap, magic={}).model_copy(update={"heroes": heroes})
    assert plan(s, war).magic_items == []


def test_reviewer_rejects_items_not_held_late_use_and_wrong_target(snap, war):
    s = with_smith(snap, magic={"book-of-heroes": 1})
    base = plan(s, war)
    use = MagicItemUse(id="u1", item="book-of-heroes", name="Book of Heroes", target="archer-queen", use_by=war.start - timedelta(hours=1),
                       effect="instant-complete", reason="t")
    nothing = codes(review(s, war, base.model_copy(update={"magic_items": [use]})))
    assert ("MAGIC_ITEM_NOTHING_TO_FINISH", "u1") in nothing  # no upgrade is running, so there is nothing to finish
    two = codes(review(s, war, base.model_copy(update={"magic_items": [use, use.model_copy(update={"id": "u2"})]})))
    assert ("MAGIC_ITEM_NOT_OWNED", "u2") in two
    late = codes(review(s, war, base.model_copy(update={"magic_items": [use.model_copy(update={"use_by": war.start + timedelta(hours=1)})]})))
    assert ("MAGIC_ITEM_TIMING", "u1") in late
    bad = codes(review(s, war, base.model_copy(update={"magic_items": [use.model_copy(update={"target": "town-hall"})]})))
    assert ("MAGIC_ITEM_TARGET", "u1") in bad


def test_hammer_of_heroes_raises_a_hero_the_hall_allows(snap, war):
    s = with_smith(snap, magic={"hammer-of-heroes": 1})
    sched = plan(s, war)
    h = [m for m in sched.magic_items if m.item == "hammer-of-heroes"]
    assert len(h) == 1 and h[0].target in {x.item for x in s.heroes}
    assert review(s, war, sched).status == "approved"


def test_full_pipeline_with_equipment_and_magic_through_the_chief_reviewer(snap, war):
    s = with_smith(snap, magic={"hammer-of-heroes": 1})
    res = run(PlanRequest(snapshot=s, war=war))
    assert res.status == "approved" and res.schedule.equipment and res.schedule.magic_items


def test_importer_carries_ore_magic_items_and_export_equipment(snap):
    from backend.village.tests.conftest import load

    export = load("export_th12_synthetic")
    rage = gamedata.equipment("rage-vial")["data_id"]
    export = {**export, "equipment": [{"data": rage, "lvl": 3}, {"data": 1, "lvl": 1}]}
    res = from_export(ImportRequest(export=export, resources={"gold": 1, "elixir": 1, "dark_elixir": 1},
                                    ore={"shiny": 500, "glowy": 50, "starry": 5}, magic_items={"book-of-heroes": 1}))
    assert res.snapshot.equipment == {"rage-vial": 3}
    assert res.snapshot.ore.shiny == 500 and res.snapshot.magic_items == {"book-of-heroes": 1}
    assert {"section": "equipment", "data": 1, "lvl": 1} in res.unmapped
    with pytest.raises(ValueError, match="unknown magic item"):
        from_export(ImportRequest(export=export, resources={"gold": 1, "elixir": 1, "dark_elixir": 1}, magic_items={"made-up": 1}))
