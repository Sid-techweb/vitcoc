"""Propose -> Chief Reviewer -> (one automatic revision -> review again) -> approved or rejected."""
from __future__ import annotations

import time

from .planner import plan
from .reviewer import review
from .schemas import HeroAvailability, Job, PlanRequest, PlanResult, Schedule, VillageSnapshot, WarWindow


def hero_availability(
    snap: VillageSnapshot, war: WarWindow, schedule: Schedule | None, confirmed_job_ids: list[str]
) -> list[HeroAvailability]:
    """Only confirmed facts change battle availability: an in-progress upgrade from the snapshot,
    a schedule job the player confirmed, or the player marking the hero unavailable. Suggestions don't."""
    confirmed = {j.target: j for j in (schedule.jobs if schedule else [])
                 if j.id in confirmed_job_ids and j.kind == "hero" and j.status == "scheduled"}
    covered = {m.target for m in (schedule.magic_items if schedule else [])
               if m.id in confirmed_job_ids and m.effect == "instant-complete"}  # the player says they will use the book
    out = []
    for h in snap.heroes:
        if h.marked_unavailable:
            out.append(HeroAvailability(item=h.item, available_for_war=False, reason="marked unavailable by the player"))
        elif h.upgrading_until and h.upgrading_until > war.start and h.item in covered:
            out.append(HeroAvailability(item=h.item, available_for_war=True,
                                        reason="a confirmed Book finishes the upgrade before the war"))
        elif h.upgrading_until and h.upgrading_until > war.start:
            out.append(HeroAvailability(item=h.item, available_for_war=False,
                                        reason=f"upgrade in progress until {h.upgrading_until.isoformat()}"))
        elif (j := confirmed.get(h.item)) and j.start < war.end and j.finish > war.start:
            out.append(HeroAvailability(item=h.item, available_for_war=False,
                                        reason=f"confirmed upgrade {j.id} overlaps the war"))
        else:
            out.append(HeroAvailability(item=h.item, available_for_war=True,
                                        reason="no confirmed upgrade overlaps the war"))
    return out


def run(req: PlanRequest, previous: Schedule | None = None) -> PlanResult:
    """previous: an existing schedule to re-check (e.g. after the war date moved)."""
    t0 = time.perf_counter()
    proposal = previous if previous is not None else plan(req.snapshot, req.war, req.horizon_hours)
    t1 = time.perf_counter()
    first = review(req.snapshot, req.war, proposal)
    t2 = time.perf_counter()
    revision = revision_review = None
    final, final_review = proposal, first
    if first.status == "rejected":
        blocked_targets = {j.target for j in proposal.jobs
                           if any(i.job_id == j.id and i.severity == "blocking" for i in first.issues)}
        revision = plan(req.snapshot, req.war, req.horizon_hours, exclude_targets=_replannable(blocked_targets, proposal))
        revision_review = review(req.snapshot, req.war, revision)
        final, final_review = revision, revision_review
    t3 = time.perf_counter()
    approved = final_review.status == "approved"
    return PlanResult(
        status="approved" if approved else "rejected",
        schedule=final if approved else None,
        proposal=proposal,
        review=first,
        revision=revision,
        revision_review=revision_review,
        hero_availability=hero_availability(req.snapshot, req.war, final, req.confirmed_job_ids),
        timings_ms={"plan": round((t1 - t0) * 1000, 2), "review": round((t2 - t1) * 1000, 2),
                    "revision": round((t3 - t2) * 1000, 2)},
    )


def _replannable(blocked_targets: set[str], proposal: Schedule) -> set[str]:
    """Hero conflicts are fixed by re-planning (the planner never overlaps war), so the hero may still be
    scheduled outside the window; every other blocked target is left out of the revision."""
    heroes = {j.target for j in proposal.jobs if j.kind == "hero"}
    return {t for t in blocked_targets if t not in heroes}


def to_shared_review(result: PlanResult) -> dict:
    """Shape of backend.contracts.VillageReview (Siva's shared contract)."""
    sched = result.schedule or result.revision or result.proposal
    rev = result.revision_review or result.review

    def job(j: Job) -> dict:
        return {"id": j.id, "name": j.name, "worker": j.worker, "currency": j.resource, "cost": j.cost,
                "start": j.start.isoformat(), "finish": j.finish.isoformat(), "reason": j.reason}

    issues = [{"target_id": i.job_id, "reason": f"{i.code}: {i.reason}", "severity": i.severity} for i in rev.issues]
    issues += [{"target_id": j.id, "reason": f"WAITING: {j.reason}", "severity": "warning"}
               for j in sched.jobs if j.status == "waiting"]
    return {
        "source": "fixture" if result.mode == "fixture" else "live",
        "status": result.status,
        "jobs": [job(j) for j in sched.jobs if j.status == "scheduled"] if result.status == "approved" else [],
        "issues": issues,
    }
