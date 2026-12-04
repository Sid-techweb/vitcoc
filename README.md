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

Set `GROQ_API_KEY` through your private backend environment or hosting secret settings. Set `LLM_MODEL=qwen/qwen3-32b` if the project has access to that Groq model, then set `BATTLE_FIXTURE_MODE=0` and restart the API. The endpoint `/api/battle/status` reports model configuration without exposing credentials. From the same configured environment, run `python -m backend.battle.scripts.time_loop 3` and confirm its output says **REAL MODEL** before reporting latency.

## Scout screenshots

Install the vision dependencies and download the weights using the [Scout setup](backend/scout/README.md#setup). In Battle Room, upload a screenshot, check the drawn boxes, and enter the defender’s Town Hall. Use the marker controls to correct the labels, positions, and verified building levels, then select **Confirm map for planning**. Editing a marker clears the reviewed plan. The **Use sample map** control restores the preloaded demo input.

Village import and scheduling and public deployment are pending. Keep model weights outside Git and Groq credentials on the server.
