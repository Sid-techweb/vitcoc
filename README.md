# ORION — Clash of Clans AI War Room

War Room Wizards · PS-AI-03. A player reviews a raid plan in Battle Room and an upgrade schedule in Village Planner. The Battle Room calls the planning and review API. Village Planner currently uses labeled sample responses. Sample values are illustrative.

## Run locally

Use Python 3.11+ and Node 22.12+.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cd frontend
npm ci
npm run build
cd ..
BATTLE_FIXTURE_MODE=1 python -m uvicorn backend.main:app --port 8000
```

Open http://localhost:8000. During UI development run the API on port 8000 and run `npm run dev` from frontend/ to enable the Vite API proxy.

## Try the two workflows

1. In Battle Room select **Generate plan**, then **Raid timer started** and **Funnel complete**. Select **Mark Queen unavailable** to clear the current approval, then **Review previous plan** to see the affected steps and revision.
2. In Village Planner compare Available builders and lab with Queen upgrade overlaps war.

## Team integration

Siva owns the screens, shared schemas, routes and deployment. Sherwin owns Scout detection, Siddharth owns battle planning and criticism, and Sudharsan owns scheduling and review. See /docs on the running API and fixtures/ for example payloads. Scout boxes use normalized left, top, right, bottom coordinates. Approved battle examples carry a plan version and ordered, player-triggered callouts. Village times use explicit UTC offsets.

## Hosted battle reasoning

Set `GROQ_API_KEY` through your private backend environment or hosting secret settings, with `LLM_MODEL=qwen/qwen3.8-27b`, `LLM_REASONING_EFFORT=none`, and `BATTLE_FIXTURE_MODE=0`. This account does not have access to `qwen/qwen3-32b`.

For local model calls, copy `backend/battle/.env.example` to `backend/battle/.env.local` if the local file does not already exist, fill in the key, and start the API from the repository root:

```sh
python -m uvicorn backend.main:app --env-file backend/battle/.env.local --port 8000
```

The environment file is gitignored; never put the key in frontend code. Existing shell environment variables take precedence, so clear any previous `BATTLE_FIXTURE_MODE=1` override before starting. On a hosted backend, set these four values in the host's environment settings and restart the API.

The endpoint `/api/battle/status` reports model configuration without exposing credentials. Run `python -m backend.battle.scripts.time_loop 1` and confirm its output says **REAL MODEL** before reporting latency. The timing script loads the same local environment file. The team's free-tier observation is about 11 seconds for a fresh review loop; plans started back to back within a minute can wait 40 seconds or more due to rate limits.

## Scout screenshots

Prepare the backend before deployment with `python backend/tools/prepare_deploy.py` from the deployment environment. It installs the CPU detector dependencies and downloads the pinned, hash-checked weights outside Git. Run this during the host's build step, before starting Uvicorn. Scout warms the detector at API startup; if weights are missing, Battle remains available and Scout reports a visible 503. See the [Scout setup](backend/scout/README.md#setup) for details.

In Battle Room, upload a screenshot, check the drawn boxes, warnings and shaded possible trap / Clan Castle troop areas, and enter the defender’s Town Hall. Use the marker controls to correct labels, positions, and verified building levels. To show defense ranges, select **Calibrate tile scale** and click the left and right corners of one ground tile diamond in the uploaded image; then select **Confirm map for planning**. Editing a marker clears the reviewed plan. **Use sample map** restores the preloaded demo input.

Village import and scheduling and public deployment are pending. Keep model weights outside Git and Groq credentials on the server.
