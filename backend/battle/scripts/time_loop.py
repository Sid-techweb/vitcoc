"""Time the Queen-unavailable review loop (Critic -> revision -> Critic).

Real model when GROQ_API_KEY and LLM_MODEL are set; otherwise fixture mode, clearly labeled.
Run from the repo root:  python -m backend.battle.scripts.time_loop [runs]
"""
from __future__ import annotations

import json
import os
import statistics
import sys

from ..fixtures_loader import load, scripted_llm_from_fixtures
from ..llm import GroqClient, LLMUnavailable
from ..pipeline import run_pipeline
from ..schemas import Plan, PlanRequest


def main() -> None:
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    try:
        make = GroqClient
        make()
        label = "REAL MODEL"
    except LLMUnavailable as exc:
        print(f"[model not configured: {exc}] -> using FIXTURE responses; these timings are NOT model latency.")
        make, label = scripted_llm_from_fixtures, "FIXTURE"
    req = load("request_review_queen_unavailable.json")
    plan = Plan.model_validate(req.pop("plan"))
    totals = []
    for i in range(runs):
        res = run_pipeline(make(), PlanRequest.model_validate(req), existing_plan=plan)
        t = res.timing
        totals.append(t.total_ms)
        print(f"run {i + 1} [{label}] status={res.status} revisions={res.revision_count} calls={t.model_calls} "
              f"total={t.total_ms}ms critic={t.critic_ms}ms revision={t.revision_ms}ms")
    print(f"{label}: median total {statistics.median(totals)} ms over {runs} runs; model={os.environ.get('LLM_MODEL') or 'n/a'}")


if __name__ == "__main__":
    main()
