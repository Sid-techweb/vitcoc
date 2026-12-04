# ORION — Clash of Clans AI War Room

**Assignment PS-AI-03 · Team War Room Wizards**

ORION is one website with two screens and five specialized agents. **It is advice only.** The player makes every
in-game decision. ORION never automates gameplay, never touches an emulator, never deploys troops, spends
resources or runs upgrades. Unofficial fan project; not affiliated with Supercell.

| Screen | What the player does | Agents |
|---|---|---|
| **Battle Room** | Upload an enemy base screenshot, correct the detected defenses, get an army / entry / funnel plan, then tap visible raid events to see the next approved callout | Scout, Battle Tactician, Critic |
| **Village Planner** | Supply a timestamped village snapshot and the war window, get a builder and Laboratory schedule | Upgrade & Economy Agent, Chief Reviewer |

> **Status:** Battle Room (Scout → Tactician → Critic → revision → live callouts) runs end to end against the real
> hosted model. Village Planner runs the real Python scheduler and Chief Reviewer on a **labeled sample village** or on a
> village you import from the game's Data Export (tested so far with a synthetic export only). **Live URL: not deployed yet** (see [Deployment](#deployment)).

## Player persona

A Town Hall 9–12 clan-war player who attacks from a phone. Before a war attack they want a second opinion on the
army, the entry point and which spell goes where, and during the raid they only want a short next instruction after
they tap what they just saw. They want to know *why* a plan was rejected, and they never want a tool to play for them.
(Persona is our working assumption, not user research.)

## Architecture

```
React + Vite (SVG overlay)  ──►  FastAPI (backend/main.py, serves frontend/dist)
                                   ├─ /api/scout/*   YOLOv5m detector (CPU, loaded once at startup)
                                   ├─ /api/battle/*  Tactician + Critic ──► GroqCloud (hosted Qwen)
                                   ├─ /api/village/* import, Upgrade & Economy Agent, Chief Reviewer (pure Python)
                                   └─ /api/examples/village/*  older labeled fixtures (shared contract)
```

- **Scout** (`backend/scout/`): `keremberke/yolov5m-clash-of-clans` → normalized boxes `[x_min, y_min, x_max, y_max]`
  (0–1, original image). Player edits become the *confirmed map*; any edit gives it a new version.
- **Battle** (`backend/battle/`): the Tactician and Critic share one hosted Qwen model with separate instructions;
  every output is validated with Pydantic. **Python does all exact checks** (unlocks, housing space from pinned game
  data, hero availability per step, cumulative consumption per step, marker references, defense-range overlap).
  The model cannot approve a plan over a Python blocker. One automatic revision is allowed; if a blocker remains,
  approval is withheld and the reason is shown.
- **Live callouts** are precomputed when a plan is approved. Tapping a raid step only reads that precomputed list
  (labeled "Player-triggered"): **zero model calls**.
- Changing a confirmed marker, the army or hero availability clears the old approval and callouts, and late
  responses for superseded plan versions are discarded.
- The UI labels **fixture** output separately from **model** output, and shows service errors as text.

## Setup (fresh clone)

Needs Python 3.11 and Node 22.12+ (we developed and tested locally on Python 3.10; the Docker image uses 3.11).

```sh
git clone https://github.com/Siva402-ai/Orion.git && cd Orion
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt                        # includes CPU torch and yolov5 for Scout
python backend/scout/tools/download_weights.py         # YOLO weights, outside Git, SHA-256 checked
cd frontend && npm ci && npm run build && cd ..
cp backend/battle/.env.example backend/battle/.env.local   # then edit; see Configuration
python -m uvicorn backend.main:app --env-file backend/battle/.env.local --port 8000
```

Open http://localhost:8000. For UI work, run the API on port 8000 and `npm run dev` in `frontend/` (Vite proxies `/api`).

`python backend/tools/prepare_deploy.py` does the pip install and weight download in one step for a host build.
Without weights the site still starts: Battle works and Scout reports a visible 503 on upload.

### YOLO weights

`download_weights.py` fetches `best.pt` (about 40 MB) from the pinned Hugging Face revision of
`keremberke/yolov5m-clash-of-clans` and refuses a file whose SHA-256 differs. Weights are never committed.
The detector loads once per backend worker and is warmed at startup (first load about 10 s).

### Configuration (server-side only)

| Variable | Value |
|---|---|
| `GROQ_API_KEY` | your key, in the host's secret settings or the gitignored `backend/battle/.env.local`; never in React, logs, fixtures or Git |
| `LLM_MODEL` | `qwen/qwen3.8-27b` (the Qwen model on our Groq account; `qwen/qwen3-32b` is not available to it) |
| `LLM_REASONING_EFFORT` | `none` (keeps output tokens low) |
| `BATTLE_FIXTURE_MODE` | `0` for the real model; `1` replays recorded plans, labeled `fixture` in the UI |
| `LLM_TIMEOUT_S` | optional, default 90 |

`GET /api/battle/status` reports whether a model is configured, never the key. A missing or failing model is a
visible 503 — there is no silent fallback to fixtures. Shell environment variables win over the env file, so clear any
leftover `BATTLE_FIXTURE_MODE=1`.

### Deployment

One Docker image serves both screens and the API (`Dockerfile`): it builds the frontend, installs CPU dependencies,
downloads the pinned weights, and starts `uvicorn` on `$PORT`. Set the four variables above in the host's environment
and expose the port. The deployed backend only needs to reach GroqCloud; developer laptops can be offline.
**Live URL: _pending deployment_.**

## Demo walkthrough

1. Open the site, **Battle Room**. Upload an enemy base screenshot (or **Use sample map**).
2. Check the boxes, warnings and shaded *possible* trap / Clan Castle troop areas; enter the enemy Town Hall;
   correct a marker (relabel, move, delete or add). To draw ranges, **Calibrate tile scale** by clicking two corners of a tile.
3. **Confirm map for planning**, then **Generate attack plan**. The plan shows army, entry, funnel, steps, the
   Critic's issues and per-stage timing, labeled *Model output* or *Fixture output*.
4. Tap **Mark Queen unavailable**: the approval and callouts disappear immediately. **Review previous plan** names
   the affected steps and returns a legal revision, or shows the blocker.
5. Raid screen: tap **Funnel complete** — the next approved callout appears instantly with no network request.
6. **Village Planner** (labeled sample village, or **Import your own village**: paste the in-game Data Export and type your resources): **Plan upgrades for this war** shows the idle Laboratory starting
   research now and both builders starting after they free up, with no two jobs spending the same funds. Then
   **Move war date earlier**: the Chief Reviewer blocks the Queen upgrade that overlaps the war, the planner revises,
   and the revised schedule is re-checked before approval.

## What we actually tested

| Area | Result |
|---|---|
| Automated tests | `python -m pytest backend -q` — Scout, Battle and startup suites (86 pass at time of writing) |
| Battle, real model (`qwen/qwen3.8-27b`, Groq free tier) | Fresh plan or review loop about **11 s**; back-to-back requests inside one minute **40–75 s** because of the 1,000 output-tokens-per-minute limit. Real runs on the corrected TH13 map ended approved in some runs and blocked in others (the Critic is strict) |
| Battle, player/enemy levels | Attacker **TH12** (sample player state) vs enemy **TH13**, including 2 Scattershots. Other Town Halls are not tested |
| Scout, real detector (CPU) | 13 held-out TH13 screenshots from the detector's own dataset: Air Defense, Inferno, Scattershot, Clan Castle and Town Hall all found; 6 extra priority boxes; about **0.17 s** per scan. Worked example needed **7 manual corrections** |
| Scout, fresh web layouts | 4 TH12 + 4 TH13: Air Defense 31/32, Inferno 18/24, Scattershot 7/8, **Clan Castle 3/8**; TH12 needs a typed Town Hall level. Details in [`backend/scout/fixtures/eval_web_th12_th13.md`](backend/scout/fixtures/eval_web_th12_th13.md) |
| Village Planner | Sample TH12 village: Balloon research starts now, both builders start 3 h later; moving the war earlier blocks the Queen upgrade and the revision is approved (Python, about 1–2 ms) |
| Not yet verified | Deployed site on a second device, import of a real in-game export, fresh phone screenshots, the Docker image build |

## Assumptions and limits

- Enemy range overlap uses Scout's tile-size estimate (about ±30%); blockers only use the conservative lower bound.
  Hidden traps and Clan Castle troops are always shown as **uncertain**, never as detected.
- Game rules (housing space, durations, prerequisites) come from `chiefpansancolt/clash-of-clans-data` **v0.19.1**
  (`backend/battle/data/housing.json`). Python computes inventory and totals.
- Player and village values in fixtures are **sample data** and labeled as such.
- No custom model training. Target player Town Halls are TH1–TH12; attacker and enemy Town Halls are stored separately.

## Credits

- Detector: [`keremberke/yolov5m-clash-of-clans`](https://huggingface.co/keremberke/yolov5m-clash-of-clans) (model card
  states no license); trained on the [Find This Base dataset](https://universe.roboflow.com/find-this-base/clash-of-clans-vop4y)
  (CC BY 4.0); run with the `yolov5` package (GPL-3.0).
- Game data: [`chiefpansancolt/clash-of-clans-data`](https://github.com/chiefpansancolt/clash-of-clans-data) v0.19.1.
- Reasoning: Qwen served by [GroqCloud](https://groq.com).
- Web layout screenshots used only for Scout evaluation are linked, not copied, from the
  [`nschmeller/clash-bases`](https://github.com/nschmeller/clash-bases) index (images belong to their sites).
- Built with FastAPI, Pydantic, React, Vite, Tailwind CSS and PyTorch.

## Team

Siva — screens, shared contracts, deployment · Sherwin — Scout · Siddharth — Battle Tactician, Critic, revision,
callouts · Sudharsan — Village scheduling and Chief Reviewer. See [`backend/scout/README.md`](backend/scout/README.md)
and [`backend/battle/README.md`](backend/battle/README.md) for module contracts and examples.
