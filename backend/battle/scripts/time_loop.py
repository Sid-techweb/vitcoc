"""Time the Queen-unavailable review loop (Critic -> revision -> Critic).

Real model when GROQ_API_KEY and LLM_MODEL are set; otherwise fixture mode, clearly labeled.
Run from the repo root:  python -m backend.battle.scripts.time_loop [runs]
"""
from __future__ import annotations

import json
import os
import statistics
from pathlib import Path
import sys

from ..fixtures_loader import load, scripted_llm_from_fixtures
from ..llm import GroqClient, LLMUnavailable
from ..pipeline import run_pipeline
from ..schemas import Plan, PlanRequest


def load_local_env() -> None:
    """Load KEY=VALUE lines from backend/battle/.env.local (gitignored) without printing them."""
    path = Path(__file__).resolve().parents[1] / ".env.local"
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main() -> None:
    load_local_env()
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
        client = make()
        res = run_pipeline(client, PlanRequest.model_validate(req), existing_plan=plan)
        t = res.timing
        totals.append(t.total_ms)
        queen = "Archer Queen"
        deps = [st.id for st in res.plan.steps if queen in st.consumes.heroes + st.consumes.abilities]
        in_army = queen in res.plan.army.heroes
        in_script = [e.step_id for e in (res.live_script.events if res.live_script else []) if queen in e.consumes.heroes + e.consumes.abilities]
        print(f"   queen check: army={in_army} steps={deps} live_callouts={in_script} -> {'STILL DEPENDS ON QUEEN' if (in_army or deps or in_script) else 'no Queen dependency'}")
        if res.status == "blocked":
            print(f"   blocker: {res.blocker_reason}")
        print(f"run {i + 1} [{label}] model={os.environ.get('LLM_MODEL') if label == 'REAL MODEL' else 'fixture'} status={res.status} revisions={res.revision_count} calls={t.model_calls} "
              f"total={t.total_ms}ms critic={t.critic_ms}ms revision={t.revision_ms}ms rate_limit_wait={getattr(client, 'rate_limit_wait_s', 0):.1f}s out_tokens={getattr(client, 'output_tokens', 0)}")
    print(f"{label}: median total {statistics.median(totals)} ms over {runs} runs; model={os.environ.get('LLM_MODEL') or 'n/a'}")


if __name__ == "__main__":
    main()
