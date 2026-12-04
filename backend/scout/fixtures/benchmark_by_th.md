# Scout detector benchmark by Town Hall

Source of every number: `fixtures/eval_th13.md` (the 13 labelled TH13 screenshots evaluated at IoU >= 0.5), re-expressed per Town Hall by
`tools/evaluate.py --th-map`. Priority defenses here are air_defense, clan_castle, inferno_tower and scattershot (130 labelled boxes);
the Town Hall is scored separately in the location column. No other Town Hall has any labelled screenshot in this repository, so no number is given for it.

What this does and does not show:
- It is TH13 only, 13 screenshots. It does not show the detector works at any other Town Hall, and the sample is small.
- I cannot confirm from the repository that these 13 were held out from the weights' training data, so treat the recall as an upper bound.
- The detector has one `town_hall` class. It finds WHERE the Town Hall is. It never reports the level, so exact-level accuracy is not measured
  and a Town Hall-looking box is never turned into a level; the player's own entry (saved once) supplies it.

| Town Hall | labelled screenshots | TH location (found / labelled) | exact TH level | priority-defense recall (found / labelled) |
|---|---|---|---|---|
| 1 | 0 | untested | untested | untested |
| 2 | 0 | untested | untested | untested |
| 3 | 0 | untested | untested | untested |
| 4 | 0 | untested | untested | untested |
| 5 | 0 | untested | untested | untested |
| 6 | 0 | untested | untested | untested |
| 7 | 0 | untested | untested | untested |
| 8 | 0 | untested | untested | untested |
| 9 | 0 | untested | untested | untested |
| 10 | 0 | untested | untested | untested |
| 11 | 0 | untested | untested | untested |
| 12 | 0 | untested | untested | untested |
| 13 | 13 | 13 / 13 (100%) | not measured: one Town Hall class, level is never inferred | 130 / 130 (100%) |
| 14 | 0 | untested | untested | untested |
| 15 | 0 | untested | untested | untested |
| 16 | 0 | untested | untested | untested |
| 17 | 0 | untested | untested | untested |
| 18 | 0 | untested | untested | untested |
| 19 | 0 | untested | untested | untested |

To add a Town Hall: put labelled screenshots in a COCO folder, write a `{file_name: level}` JSON, and run
`python backend/scout/tools/evaluate.py <images> <coco.json> --th-map <map.json> --out report.md`.
