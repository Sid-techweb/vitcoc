"""Regenerate backend/battle/fixtures/*.json.

SAMPLE DATA ONLY. The map is an illustrative TH13 layout, not a real Scout detection, and the player state
is a labeled sample (is_sample_data = true). Replace with Sherwin's real Scout JSON and Sudharsan's
village snapshot when those land.

Run from the repo root:  python -m backend.battle.scripts.generate_fixtures
"""
from __future__ import annotations

import json
from pathlib import Path

from ..llm import ScriptedLLM
from ..pipeline import run_pipeline
from ..schemas import PlanRequest, ReviewRequest, Plan

FIX = Path(__file__).resolve().parents[1] / "fixtures"

CONFIRMED_MAP = {
    "image_width": 1170,
    "image_height": 2532,
    "enemy_town_hall": 13,
    "map_version": 1,
    "markers": [
        {"id": "m_th", "type": "town_hall", "box": [0.44, 0.46, 0.56, 0.52], "level": 13, "confidence": 0.96, "uncertain": False},
        {"id": "m_ss1", "type": "scattershot", "box": [0.20, 0.36, 0.28, 0.40], "level": 2, "confidence": 0.88, "uncertain": False},
        {"id": "m_ss2", "type": "scattershot", "box": [0.70, 0.55, 0.78, 0.59], "level": 2, "confidence": 0.81, "uncertain": False, "player_edited": True},
        {"id": "m_inf1", "type": "inferno_tower", "box": [0.36, 0.44, 0.42, 0.48], "level": 6, "confidence": 0.91, "uncertain": False},
        {"id": "m_inf2", "type": "inferno_tower", "box": [0.58, 0.50, 0.64, 0.54], "level": 6, "confidence": 0.90, "uncertain": False},
        {"id": "m_ad1", "type": "air_defense", "box": [0.28, 0.52, 0.34, 0.56], "level": 9, "confidence": 0.93, "uncertain": False},
        {"id": "m_ad2", "type": "air_defense", "box": [0.60, 0.38, 0.66, 0.42], "level": 9, "confidence": 0.92, "uncertain": False},
        {"id": "m_ad3", "type": "air_defense", "box": [0.46, 0.62, 0.52, 0.66], "level": 9, "confidence": 0.89, "uncertain": False},
        {"id": "m_cc", "type": "clan_castle", "box": [0.46, 0.30, 0.54, 0.35], "level": 6, "confidence": 0.94, "uncertain": False},
        {"id": "m_trap1", "type": "trap_zone", "box": [0.22, 0.42, 0.32, 0.48], "confidence": 0.4, "uncertain": True},
    ],
}

TROOPS_UNLOCKED = [
    "Barbarian", "Archer", "Giant", "Goblin", "Wall Breaker", "Balloon", "Wizard", "Healer", "Dragon",
    "P.E.K.K.A", "Baby Dragon", "Miner", "Minion", "Hog Rider", "Valkyrie", "Golem", "Witch",
    "Lava Hound", "Bowler", "Ice Golem", "Electro Dragon",
]
SPELLS_UNLOCKED = [
    "Lightning Spell", "Healing Spell", "Rage Spell", "Jump Spell", "Freeze Spell", "Clone Spell",
    "Poison Spell", "Earthquake Spell", "Haste Spell", "Skeleton Spell", "Bat Spell",
]

PLAYER = {
    "attacker_town_hall": 12,
    "source": "sample",
    "snapshot_at": "2026-12-04T10:00:00+05:30",
    "is_sample_data": True,
    "troop_capacity": 240,
    "spell_capacity": 11,
    "unlocked_troops": TROOPS_UNLOCKED,
    "unlocked_spells": SPELLS_UNLOCKED,
    "heroes": {
        "Barbarian King": {"available": True, "level": 60},
        "Archer Queen": {"available": True, "level": 63},
        "Grand Warden": {"available": True, "level": 40},
    },
    "live_inventory": None,
}

ARMY = {
    "troops": {"Giant": 8, "Wall Breaker": 6, "Wizard": 8, "Healer": 4, "Hog Rider": 10, "Archer": 30, "Barbarian": 20},
    "spells": {"Freeze Spell": 1, "Rage Spell": 2, "Healing Spell": 2, "Lightning Spell": 2},
}

ENTRY = {"side": "north_west", "marker_id": "m_ss1", "description": "Enter at the north-west corner by the left Scattershot."}


def step(i, trigger, callout, markers, **consumes):
    return {
        "id": f"s{i}",
        "trigger": trigger,
        "callout": callout,
        "marker_ids": markers,
        "consumes": {"troops": {}, "spells": {}, "heroes": [], "abilities": [], **consumes},
    }


PLAN_QUEEN = {
    "army": {**ARMY, "heroes": ["Barbarian King", "Archer Queen"]},
    "entry": ENTRY,
    "funnel": {"description": "Giants and Wall Breakers peel the outer ring so the Queen lane runs toward the Town Hall.", "marker_ids": ["m_ss1", "m_inf1"]},
    "rationale": "Queen-led ground push from the north-west. Freeze neutralizes the Scattershot while the Queen lane forms.",
    "steps": [
        step(1, "Raid timer started", "Drop Giants and Wall Breakers at the north-west corner.", ["m_ss1"], troops={"Giant": 8, "Wall Breaker": 6}),
        step(2, "Funnel complete", "Deploy King, then Queen, behind the Giants.", ["m_inf1"], heroes=["Barbarian King", "Archer Queen"]),
        step(3, "Queen enters the lane", "Cloak the Queen, Freeze the left Scattershot.", ["m_ss1"], abilities=["Archer Queen"], spells={"Freeze Spell": 1}),
        step(4, "Scattershot frozen", "Rage the push, drop Healers behind the Queen.", ["m_inf1"], troops={"Healer": 4}, spells={"Rage Spell": 2}),
        step(5, "Air Defense destroyed", "Send Hog Riders to the right side, Lightning the Air Defense.", ["m_ad2"], troops={"Hog Rider": 10}, spells={"Lightning Spell": 2}),
        step(6, "Town Hall exposed", "Drop Wizards, Archers and Barbarians to clean up.", ["m_th"], troops={"Wizard": 8, "Archer": 30, "Barbarian": 20}, spells={"Healing Spell": 2}),
    ],
}

PLAN_NO_QUEEN = {
    "army": {**ARMY, "heroes": ["Barbarian King", "Grand Warden"]},
    "entry": ENTRY,
    "funnel": {**PLAN_QUEEN["funnel"], "description": "Giants and Wall Breakers clear a lane for the King toward the Town Hall."},
    "rationale": "Queen is unavailable, so the King leads the lane and the Grand Warden's Eternal Tome covers the Freeze window.",
    "steps": [
        PLAN_QUEEN["steps"][0],
        step(2, "Funnel complete", "Deploy King, then Grand Warden, behind the Giants.", ["m_inf1"], heroes=["Barbarian King", "Grand Warden"]),
        step(3, "King enters the lane", "Eternal Tome the King, Freeze the left Scattershot.", ["m_ss1"], abilities=["Grand Warden"], spells={"Freeze Spell": 1}),
        {**PLAN_QUEEN["steps"][3], "callout": "Rage the push, drop Healers behind the King."},
        PLAN_QUEEN["steps"][4],
        PLAN_QUEEN["steps"][5],
    ],
}

# A plan that spends the single Freeze Spell twice (steps s3 and s5).
PLAN_DOUBLE_FREEZE = json.loads(json.dumps(PLAN_QUEEN))
PLAN_DOUBLE_FREEZE["steps"][4]["consumes"]["spells"]["Freeze Spell"] = 1
PLAN_DOUBLE_FREEZE["steps"][4]["callout"] = "Freeze the right Scattershot, send Hog Riders and Lightning."

CRITIC_OK = {"verdict": "approve", "issues": [], "summary": "Entry, funnel and consumption are consistent with the map."}
CRITIC_REVISE = {
    "verdict": "revise",
    "issues": [
        {"code": "FUNNEL_EXPOSED", "step_id": "s3", "severity": "warning",
         "reason": "The lane passes within range of the second Inferno Tower; keep Rage ready.", "source": "critic"}
    ],
    "summary": "Plan depends on an unavailable hero; revise.",
}


def dump(name: str, obj) -> None:
    (FIX / name).write_text(json.dumps(obj, indent=2) + "\n")


def player_with_queen_out():
    p = json.loads(json.dumps(PLAYER))
    p["heroes"]["Archer Queen"] = {"available": False, "level": 63, "unavailable_reason": "player marked unavailable"}
    return p


def main() -> None:
    FIX.mkdir(exist_ok=True)
    dump("confirmed_map.json", CONFIRMED_MAP)
    dump("player_state.json", PLAYER)
    dump("plan_queen.json", PLAN_QUEEN)
    dump("plan_no_queen.json", PLAN_NO_QUEEN)
    dump("plan_double_freeze.json", PLAN_DOUBLE_FREEZE)
    dump("critic_ok.json", CRITIC_OK)
    dump("critic_revise.json", CRITIC_REVISE)

    plan_req = {"mode": "prep", "confirmed_map": CONFIRMED_MAP, "player": PLAYER, "plan_version": 1}
    dump("request_plan.json", plan_req)
    review_req = {"mode": "prep", "confirmed_map": CONFIRMED_MAP, "player": player_with_queen_out(),
                  "plan_version": 2, "plan": PLAN_QUEEN}
    dump("request_review_queen_unavailable.json", review_req)

    # Approved: tactician plan is legal, Critic approves.
    approved = run_pipeline(ScriptedLLM({"tactician": [{"plan": PLAN_NO_QUEEN}], "critic": [CRITIC_OK]}),
                            PlanRequest.model_validate(plan_req))
    dump("response_approved.json", approved.model_dump(mode="json"))

    # Queen marked unavailable -> Python names s2/s3, one revision without her, approved.
    revised = run_pipeline(
        ScriptedLLM({"critic": [CRITIC_REVISE, CRITIC_OK], "revision": [{"plan": PLAN_NO_QUEEN}]}),
        PlanRequest.model_validate({k: v for k, v in review_req.items() if k != "plan"}),
        existing_plan=Plan.model_validate(PLAN_QUEEN),
    )
    dump("response_revised.json", revised.model_dump(mode="json"))

    # Rejected: the revision still uses the Queen -> blocked, no approval, no callouts.
    rejected = run_pipeline(
        ScriptedLLM({"critic": [CRITIC_REVISE], "revision": [{"plan": PLAN_QUEEN}]}),
        PlanRequest.model_validate({k: v for k, v in review_req.items() if k != "plan"}),
        existing_plan=Plan.model_validate(PLAN_QUEEN),
    )
    dump("response_rejected.json", rejected.model_dump(mode="json"))
    print("fixtures written to", FIX)
    for n, r in (("approved", approved), ("revised", revised), ("rejected", rejected)):
        print(n, r.status, "revisions", r.revision_count, "blockers", [(i.code, i.step_id) for i in r.issues if i.severity == "blocker"])


if __name__ == "__main__":
    main()
