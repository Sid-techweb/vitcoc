# Scout evaluation (IoU >= 0.5)

Images: 13. Detector latency per image (CPU): median 142 ms.

| type | ground truth | found | missed (add) | false/mislabelled (delete or relabel) | recall | precision |
|---|---|---|---|---|---|---|
| air_defense **(priority)** | 52 | 52 | 0 | 5 | 100% | 91% |
| air_sweeper | 25 | 25 | 0 | 0 | 100% | 100% |
| archer_queen_altar | 13 | 0 | 13 | 0 | 0% | 0% |
| barbarian_king_altar | 13 | 0 | 13 | 0 | 0% | 0% |
| bomb_tower | 25 | 24 | 1 | 0 | 96% | 100% |
| cannon | 87 | 87 | 0 | 2 | 100% | 98% |
| clan_castle **(priority)** | 13 | 13 | 0 | 0 | 100% | 100% |
| eagle_artillery | 13 | 12 | 1 | 0 | 92% | 100% |
| grand_warden_altar | 12 | 0 | 12 | 0 | 0% | 0% |
| inferno_tower **(priority)** | 39 | 39 | 0 | 1 | 100% | 98% |
| mortar | 47 | 46 | 1 | 5 | 98% | 90% |
| royal_champion_altar | 13 | 0 | 13 | 0 | 0% | 0% |
| scattershot **(priority)** | 26 | 26 | 0 | 0 | 100% | 100% |
| town_hall **(priority)** | 13 | 13 | 0 | 0 | 100% | 100% |
| wizard_tower | 65 | 65 | 0 | 3 | 100% | 96% |
| x_bow | 51 | 51 | 0 | 6 | 100% | 89% |

Per image corrections (all types / priority types + TH), priority corrections listed:

| image | GT boxes | detections | corrections | priority corrections | priority details |
|---|---|---|---|---|---|
| 20200920093240_jpg.rf.b4 | 40 | 39 | 7 | 2 | relabel air_defense-6 air_defense -> air_sweeper; delete air_defense-3 air_defense |
| 20210117131843_jpg.rf.e9 | 39 | 35 | 9 | 1 | delete air_defense-5 air_defense |
| 20210117132140_jpg.rf.69 | 40 | 36 | 4 | 0 |  |
| IMG_1885_jpg.rf.b90f0cdf | 36 | 36 | 14 | 0 |  |
| IMG_1932_jpg.rf.f6c69662 | 40 | 38 | 6 | 1 | delete air_defense-3 air_defense |
| IMG_1942_jpg.rf.6f2c969b | 40 | 36 | 4 | 0 |  |
| IMG_1946_jpg.rf.5a06337e | 40 | 36 | 4 | 0 |  |
| IMG_1973_jpg.rf.c1bb6763 | 40 | 37 | 6 | 1 | delete air_defense-1 air_defense |
| IMG_1976_jpg.rf.23c110c6 | 40 | 36 | 4 | 0 |  |
| IMG_1991_jpg.rf.cde0dced | 40 | 36 | 4 | 0 |  |
| IMG_2027_jpg.rf.77f40129 | 40 | 36 | 4 | 0 |  |
| IMG_2030_jpg.rf.a7af6f19 | 40 | 37 | 5 | 0 |  |
| IMG_2035_jpg.rf.db18f3c9 | 40 | 37 | 5 | 1 | delete inferno_tower-1 inferno_tower |
