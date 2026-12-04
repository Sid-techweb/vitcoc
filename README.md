# ORION — Clash of Clans AI War Room

War Room Wizards · PS-AI-03. A player reviews a raid plan in Battle Room and an upgrade schedule in Village Planner. This first integration milestone uses labeled sample responses. The numbers and times are illustrative.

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
python -m uvicorn backend.main:app --port 8000
```

Open http://localhost:8000. During UI development run the API on port 8000 and run `npm run dev` from frontend/ to enable the Vite API proxy.

## Try the two workflows

1. In Battle Room select Queen available, tap Raid started and then Funnel complete. Changing to Queen unavailable removes the approved callouts and shows the affected step.
2. In Village Planner compare Available builders and lab with Queen upgrade overlaps war.

## Team integration

Siva owns the screens, shared schemas, routes and deployment. Sherwin owns Scout detection, Siddharth owns battle planning and criticism, and Sudharsan owns scheduling and review. See /docs on the running API and fixtures/ for example payloads. Scout boxes use normalized left, top, right, bottom coordinates. Approved battle examples carry a plan version and ordered, player-triggered callouts. Village times use explicit UTC offsets.

The starter runs without credentials. Live screenshot inference, hosted Qwen, actual village import, scheduling and deployment are subsequent integrations. Keep model weights outside Git and Groq credentials on the server.
