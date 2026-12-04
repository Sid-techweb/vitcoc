"""Map battle output/input to and from Siva's shared contracts (backend/contracts.py).

Siva owns contracts.py; this module only converts. If the shared contract changes, update here.
"""
from __future__ import annotations

from ..contracts import BattleReview, Issue as SharedIssue, ScoutResult, Step as SharedStep
from .schemas import BattleResponse, ConfirmedMap, Marker, MarkerType, Severity


def _flat_consumes(step) -> dict[str, int]:
    c = step.consumes
    out: dict[str, int] = {**c.troops, **c.spells}
    for hero in c.heroes:
        out[hero] = 1
    for hero in c.abilities:
        out[f"{hero} ability"] = 1
    return out


def to_shared_review(res: BattleResponse) -> BattleReview:
    """Rejected reviews carry no steps, matching fixtures/battle-rejected.json."""
    approved = res.status == "approved"
    issues = [
        SharedIssue(
            target_id=i.step_id or "plan",
            reason=i.reason,
            severity="blocking" if i.severity == Severity.blocker else "warning",
        )
        for i in res.issues
        if i.severity != Severity.info
    ]
    steps = (
        [
            SharedStep(id=s.id, trigger=s.trigger, callout=s.callout, marker_ids=s.marker_ids, consumes=_flat_consumes(s))
            for s in res.plan.steps
        ]
        if approved
        else []
    )
    return BattleReview(
        source="live" if res.output_source == "model" else "fixture",
        status="approved" if approved else "rejected",
        plan_version=str(res.plan_version),
        steps=steps,
        issues=issues,
    )


def _marker_type(label: str) -> MarkerType:
    s = label.lower().replace("-", " ").replace("_", " ")
    for key, t in (
        ("scatter", MarkerType.scattershot),
        ("inferno", MarkerType.inferno_tower),
        ("air", MarkerType.air_defense),
        ("clan", MarkerType.clan_castle),
        ("castle", MarkerType.clan_castle),
        ("town", MarkerType.town_hall),
        ("trap", MarkerType.trap_zone),
    ):
        if key in s:
            return t
    return MarkerType.other


def confirmed_map_from_scout(scout: ScoutResult, enemy_town_hall: int, map_version: int = 1) -> ConfirmedMap:
    """Build the battle map from Siva's ScoutResult (after the player's corrections are applied)."""
    return ConfirmedMap(
        image_width=scout.width,
        image_height=scout.height,
        enemy_town_hall=enemy_town_hall,
        map_version=map_version,
        markers=[
            Marker(id=m.id, type=_marker_type(m.building_type), box=m.box, confidence=m.confidence)
            for m in scout.markers
        ],
    )
