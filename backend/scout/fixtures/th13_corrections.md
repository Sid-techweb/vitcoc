# Player corrections for th13_enemy_base.jpg (real detector run)

Detector: keremberke/yolov5m-clash-of-clans @ c5ac524, conf 0.5, input 640px, CPU latency 248.8 ms.
Detections: 39. Ground-truth boxes (detector classes): 40. Corrections needed: 7 + confirm enemy TH13.

| # | edit | marker | detail |
|---|---|---|---|
| 1 | relabel | air_defense-6 | air_defense -> air_sweeper |
| 2 | relabel | cannon-6 | cannon -> grand_warden_altar |
| 3 | delete | air_defense-3 | air_defense |
| 4 | delete | wizard_tower-6 | wizard_tower |
| 5 | add | - | royal_champion_altar |
| 6 | add | - | barbarian_king_altar |
| 7 | add | - | archer_queen_altar |

Warnings shown to the player before corrections:

- Scale estimated from building sizes (~22 px per tile, spread 12%); calibrate to draw ranges.
- Enemy Town Hall level not confirmed by the player.
- 6 air_defense marked but TH13 allows 4 - check for false positives.
- 8 cannon marked but TH13 allows 7 - check for false positives.
- 6 wizard_tower marked but TH13 allows 5 - check for false positives.
- Defense levels are not visible to the detector; levels are unconfirmed.

Confirmed map version after corrections: `map-d05d065e07bd`.
Scale after corrections: {'calibrated': False, 'tile_px': 22.68, 'method': 'auto_footprint_estimate', 'estimated': True, 'spread': 0.124}.
