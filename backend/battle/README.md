# backend/battle — Tactician, Critic, revision, live callouts (owner: Siddharth)

## Integrate (Siva)
```python
from backend.battle.router import router as battle_router
app.include_router(battle_router)
```
Needs `fastapi pydantic httpx` (pytest for tests). Python 3.10+ works; target is 3.11.

| Route | Purpose |
|---|---|
| `POST /api/battle/plan` | Tactician → Python checks → Critic → ≤1 revision. Body: `PlanRequest`. |
| `POST /api/battle/review` | Re-review an existing plan after state changed (e.g. Queen marked unavailable). Body: `ReviewRequest` (= `PlanRequest` + `plan`). |
| `GET /api/battle/status` | `{fixture_mode, model_configured, model}`; never the key. |

Both POSTs return `BattleResponse` (`schemas.py`). Key fields for the UI:
- `output_source`: `"model"` or `"fixture"` — show it. Model/service failure is **HTTP 503/502** with `detail.message`; there is no silent fallback.
- `status`: `"approved"` | `"blocked"`; `blocker_reason` when blocked; `issues[]` = `{code, step_id, severity, reason, source}`.
- `attempts[]`: initial and revision plans with their issues, so the UI can show what was rejected and why.
- `live_script`: **only when approved**. Labeled `Player-triggered`. Each `events[i]` has `label` (the step's visible trigger), `callout`, `marker_ids`, `consumes`, `remaining`. Tapping step N shows event N+1's callout from this array; no request is made.
- `plan_version` echoes the request's `plan_version`. Siva increments it on any marker/army/hero change and drops responses whose version is stale.
- `timing`: `total_ms, tactician_ms, critic_ms, revision_ms, model_calls`.

Examples (same inputs used by tests): `fixtures/request_plan.json`, `request_review_queen_unavailable.json`,
`response_approved.json`, `response_revised.json` (Queen → revised, approved), `response_rejected.json` (blocked).
All fixtures are **sample data**; regenerate with `python -m backend.battle.scripts.generate_fixtures`.

## Config (server side only)
Set `GROQ_API_KEY`, `LLM_MODEL=qwen/qwen3.8-27b`, `LLM_REASONING_EFFORT=none`, and `BATTLE_FIXTURE_MODE=0` for this account. `LLM_TIMEOUT_S` is optional. `BATTLE_FIXTURE_MODE=1` replays recorded plans (labeled `fixture`).

Locally, keep these settings in the gitignored `backend/battle/.env.local` and start from the repository root with `python -m uvicorn backend.main:app --env-file backend/battle/.env.local --port 8000`. Existing shell variables take precedence. Hosted deployments must set the same values in their backend environment and restart.

On the free tier, the team's observed fresh review loop takes about 11 seconds. Back-to-back requests within a minute can wait 40 seconds or more.

## What Python decides (not the model)
Unlocks, troop/spell housing (pinned `clash-of-clans-data` v0.19.1 via `data/housing.json`), hero availability
per step, cumulative consumption per step, hero deploy/ability order, marker references, uncertain markers
(warning), overlapping defenses near the entry (warning, uncalibrated heuristic). Approval = no blocker issues;
the Critic cannot override a Python blocker.

## Tests / timing
```
python -m pytest backend/battle/tests -q
python -m backend.battle.scripts.time_loop 3     # real model if configured, else labeled fixture timings
```

## Village snapshot -> Battle player state

`POST /api/battle/player-from-village` with `{snapshot, troop_capacity?, spell_capacity?}` returns `{player, notes}` ready for
`/api/battle/plan`. Capacities come from the snapshot's Army Camps and Spell Factories (pinned data in `data/capacity.json`);
if the snapshot has none, the call returns 422 `{"detail": {"missing": [...]}}` and the screen must ask the player.
A hero is unavailable only when the player marked it or the snapshot shows an upgrade still running; planner suggestions
never change availability. After a new import, the screen must bump `plan_version` so old approvals and callouts clear.
See `PROGRESSION_AUDIT.md` for which mechanics are and are not covered.
