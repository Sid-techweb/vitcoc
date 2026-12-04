# Scout Agent (owner: Sherwin)

Enemy base screenshot → normalised defense markers → player corrections → **ConfirmedMap** for the
Battle Tactician and Critic. Advisory only: the Scout reads an image the player uploads; it never
touches the game.

## API (router: `backend/scout/router.py`, register with `app.include_router(scout_router)`)

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/api/scout/scan` | multipart `image` (+ optional `calibration` JSON string) | `ScoutResult` (`mode: "model"`) |
| POST | `/api/scout/confirm` | `ConfirmRequest` `{scout, edits[], enemy_town_hall_level?, calibration?}` | `ConfirmedMap` |
| GET | `/api/scout/fixture` | — | recorded real `ScoutResult` with `mode: "fixture"` |

Errors are text in `detail`: 415 unreadable image, 422 bad calibration, 409 edit on a missing marker,
**503 detector unavailable** (weights or yolov5 missing — show it, never fall back silently).

## Contract (see `schemas.py`)
- `image`: original `width`, `height`, `sha256`.
- `detections[]`: `id` (stable: `air_defense-1`, numbered top→bottom per type; player-added markers are
  `player-<type>-<n>`), `building_type`, `box` = **`[x_min, y_min, x_max, y_max]` in 0–1 of the original
  image** (multiply by the *displayed* width/height to draw — the overlay stays aligned on resize),
  `confidence`, `raw_label`, `origin` (detector|player), `certainty`
  (detected|user_confirmed|user_corrected|uncertain), `priority` (AD / Inferno / Scattershot / CC),
  `level` + `level_confirmed` (the detector cannot read levels), `range`.
- `range`: verified range in **tiles** from pinned game data (`tiles`, `min_tiles`, `source`).
  `radius_norm_x/y` are filled **only when `calibration.calibrated`** — otherwise do not draw a circle,
  show "10 tiles". Clan Castle has no verified range → `null`.
- `uncertain_zones[]`: `possible_traps` around key targets and `clan_castle_troops` around the CC. Heuristic
  areas, always `certainty: "uncertain"`; traps and CC troops are never detected.
- `enemy_town_hall`: `{level, marker_id, confirmed, hint}`. The model only knows the TH13 look, so the
  player must confirm/enter the level (`enemy_town_hall_level` in `/confirm`).
- `warnings[]`: missing priority defenses, counts above/below the per-TH limit, unconfirmed TH/levels,
  uncalibrated scale.
- `ConfirmedMap`: `map_version` is a content hash — **any** add/move/relabel/delete/level/TH change gives a
  new version, so the Battle side can drop approvals built on an older map. `edits_applied[]` records
  every correction.

### Edits (`ConfirmRequest.edits[]`, applied in order)
```json
{"op": "add", "building_type": "air_defense", "box": [0.8, 0.1, 0.86, 0.18], "level": 10}
{"op": "move", "id": "inferno_tower-1", "box": [0.40, 0.40, 0.45, 0.45]}
{"op": "relabel", "id": "cannon-1", "building_type": "x_bow"}
{"op": "delete", "id": "clan_castle-1"}
{"op": "set_level", "id": "air_defense-1", "level": 10}
{"op": "confirm", "id": "scattershot-1"}
```

### Calibration (optional)
`{"calibrated": true, "tile_px": 28.3, "tile_height_px": 21.2, "method": "two_click"}` — on-screen width
and height of one tile diamond in original-image pixels. A ground range of R tiles is drawn as an ellipse
with horizontal radius `R * tile_px / √2`.

## Setup
```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r backend/scout/requirements.txt
python backend/scout/tools/download_weights.py        # -> backend/scout/weights/best.pt (git-ignored)
# or: export SCOUT_WEIGHTS=/path/to/best.pt
python -m pytest backend/scout/tests -q                # tests use a fake detector; no weights needed
python backend/scout/tools/annotate.py some_base.jpg   # real run -> backend/scout/out/
```
Env: `SCOUT_WEIGHTS`, `SCOUT_DEVICE` (cpu), `SCOUT_CONF` (0.25), `SCOUT_IOU` (0.45), `SCOUT_IMG_SIZE` (640).
The model loads once per worker on first scan.

## Credits and terms
- Detector: [keremberke/yolov5m-clash-of-clans](https://huggingface.co/keremberke/yolov5m-clash-of-clans),
  pinned revision `c5ac524`. The model card states no licence; it was trained on the
  [Clash of Clans dataset by Find This Base](https://universe.roboflow.com/find-this-base/clash-of-clans-vop4y)
  (CC BY 4.0). Loaded with the `yolov5` pip package (GPL-3.0).
- Game data: [chiefpansancolt/clash-of-clans-data](https://github.com/chiefpansancolt/clash-of-clans-data)
  (MIT), commit `7afaa03`; regenerate with `tools/build_ranges.py`.
- This material is unofficial and is not endorsed by Supercell. For more information see Supercell's Fan
  Content Policy: www.supercell.com/fan-content-policy.
