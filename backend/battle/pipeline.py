"""Tactician -> Python checks -> Critic -> (one) revision -> re-validation -> approval or blocker."""
from __future__ import annotations

import time

from . import rules
from .agents import run_critic, run_tactician, sanitize_critic_issues
from .callouts import build_live_script
from .llm import LLMClient
from .schemas import (
    Attempt,
    BattleResponse,
    Issue,
    PlanRequest,
    Plan,
    Severity,
    Timing,
)

MAX_REVISIONS = 1  # spec: allow one automatic revision


def _evaluate(llm: LLMClient, req: PlanRequest, plan: Plan, label: str, skip_critic_if_blocked: bool):
    """Return (attempt, critic_calls, critic_seconds)."""
    py_issues = rules.run_python_checks(plan, req.confirmed_map, req.player, req.mode)
    verdict, summary, critic_issues, calls, secs = None, "", [], 0, 0.0
    if not (skip_critic_if_blocked and rules.blockers(py_issues)):
        t0 = time.perf_counter()
        out, calls = run_critic(llm, req.mode, req.confirmed_map, req.player, plan, py_issues)
        secs = time.perf_counter() - t0
        verdict, summary = out.verdict, out.summary
        critic_issues = sanitize_critic_issues(out, plan, req.confirmed_map)
    issues = py_issues + critic_issues
    if verdict == "revise" and not rules.blockers(issues):
        issues.append(
            Issue(
                code="CRITIC_PREFERS_REVISION",
                severity=Severity.warning,
                reason="Critic asked for a revision but raised no blocker; plan is allowed with this warning.",
                source="critic",
            )
        )
    attempt = Attempt(label=label, plan=plan, issues=issues, critic_verdict=verdict, critic_summary=summary)
    return attempt, calls, secs


def run_pipeline(llm: LLMClient, req: PlanRequest, existing_plan: Plan | None = None) -> BattleResponse:
    start = time.perf_counter()
    calls = 0
    tactician_s = critic_s = revision_s = 0.0

    if existing_plan is None:
        t0 = time.perf_counter()
        plan, n = run_tactician(llm, req.mode, req.confirmed_map, req.player, strategy_hint=req.strategy_hint)
        tactician_s = time.perf_counter() - t0
        calls += n
    else:
        plan = existing_plan

    attempts: list[Attempt] = []
    first, n, secs = _evaluate(llm, req, plan, "initial", skip_critic_if_blocked=False)
    attempts.append(first)
    calls += n
    critic_s += secs
    final = first
    revisions = 0

    if rules.blockers(first.issues) and revisions < MAX_REVISIONS:
        t0 = time.perf_counter()
        revised, n = run_tactician(
            llm, req.mode, req.confirmed_map, req.player, previous_plan=plan, issues=first.issues,
            strategy_hint=req.strategy_hint,
        )
        revision_s = time.perf_counter() - t0
        calls += n
        revisions += 1
        second, n, secs = _evaluate(llm, req, revised, "revision", skip_critic_if_blocked=True)
        attempts.append(second)
        calls += n
        critic_s += secs
        final = second

    blocked = rules.blockers(final.issues)
    status = "blocked" if blocked else "approved"
    reason = None
    if blocked:
        reason = "; ".join(
            f"{i.step_id + ': ' if i.step_id else ''}{i.reason}" for i in blocked
        )
    script = None if blocked else build_live_script(final.plan, req.player, req.mode, req.plan_version)

    return BattleResponse(
        plan_version=req.plan_version,
        status=status,
        output_source=llm.source,
        model=llm.model,
        plan=final.plan,
        issues=final.issues,
        revision_count=revisions,
        blocker_reason=reason,
        attempts=attempts,
        live_script=script,
        timing=Timing(
            total_ms=round((time.perf_counter() - start) * 1000, 2),
            tactician_ms=round(tactician_s * 1000, 2),
            critic_ms=round(critic_s * 1000, 2),
            revision_ms=round(revision_s * 1000, 2),
            model_calls=calls,
        ),
    )
