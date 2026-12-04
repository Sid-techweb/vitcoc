"""Live callouts are computed once at approval time. Advancing the raid never calls a model."""
from __future__ import annotations

from . import rules
from .schemas import Inventory, LiveEvent, LiveScript, Mode, Plan, PlayerState


def build_live_script(plan: Plan, player: PlayerState, mode: Mode, plan_version: int) -> LiveScript:
    inventory = rules.budget_for(plan, player, mode)
    events: list[LiveEvent] = []
    remaining: Inventory = inventory
    for i, step in enumerate(plan.steps):
        remaining = rules.remaining_after(inventory, step.consumes, previous=remaining)
        nxt = plan.steps[i + 1].id if i + 1 < len(plan.steps) else None
        events.append(
            LiveEvent(
                step_id=step.id,
                label=step.trigger,
                callout=step.callout,
                marker_ids=list(step.marker_ids),
                consumes=step.consumes,
                remaining=remaining,
                next_step_id=nxt,
            )
        )
    return LiveScript(plan_version=plan_version, events=events)


def first_event(script: LiveScript) -> LiveEvent | None:
    return script.events[0] if script.events else None


def advance(script: LiveScript, confirmed_step_id: str) -> LiveEvent | None:
    """The player confirmed `confirmed_step_id`'s trigger. Return the next approved callout, or None at the end.

    Pure lookup over precomputed data: no network, no model.
    """
    for ev in script.events:
        if ev.step_id == confirmed_step_id:
            if ev.next_step_id is None:
                return None
            return next(e for e in script.events if e.step_id == ev.next_step_id)
    raise KeyError(f"step '{confirmed_step_id}' is not in the approved live script")
