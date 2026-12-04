# Scout on fresh web screenshots (no ground-truth labels)

Layout screenshots listed in nschmeller/clash-bases (MIT index; images belong to oneclash.com /
basemelon.com, linked, not copied). Real detector, CPU, conf 0.5, 640 px input.
Latency per scan: median 146 ms.

Counts are detected/expected for that Town Hall level (layout bases show every building).
'Min corrections' = missing + extra priority markers + entering the TH level; a lower bound,
since a wrong box at the right count is not caught by counting.

| base | TH | image | air def / inferno / scattershot / clan castle / town hall (det/exp) | min corrections | tile_px est |
|---|---|---|---|---|---|
| [th12-basemelon-2053](https://img.basemelon.com/bases/th12/2053/md.jpg) | TH12 | 1000x577 | 4/4, 3/3, 0/0, 0/1, 1/1 | 2 | 12.0 |
| [th12-basemelon-3130](https://img.basemelon.com/bases/th12/3130/md.jpg) | TH12 | 1000x578 | 4/4, 2/3, 0/0, 0/1, 2/1 | 4 | 11.93 |
| [th12-cocbases-9qq7t](https://media.oneclash.com/optimized/resized-1746966350192-1600w.webp) | TH12 | 1600x738 | 4/4, 4/3, 0/0, 0/1, 1/1 | 3 | 15.44 |
| [th12-cocbases-fye5i](https://media.oneclash.com/optimized/resized-59BAD21B-149C-4D99-B212-00251A86FD4A-1600w.webp) | TH12 | 1600x737 | 3/4, 0/3, 0/0, 1/1, 1/1 | 5 | 18.54 |
| [th13-basemelon-1951](https://img.basemelon.com/bases/th13/1951/md.jpg) | TH13 | 1000x578 | 4/4, 3/3, 2/2, 1/1, 1/1 | 1 | 12.69 |
| [th13-basemelon-2374](https://img.basemelon.com/bases/th13/2374/md.jpg) | TH13 | 1000x578 | 4/4, 3/3, 2/2, 0/1, 2/1 | 3 | 12.86 |
| [th13-cocbases-btyvs](https://media.oneclash.com/optimized/resized-AC8908A4-E48D-4FFE-B570-EB5FC29DCE24-1600w.webp) | TH13 | 1600x739 | 4/4, 3/3, 2/2, 1/1, 2/1 | 2 | 16.53 |
| [th13-cocbases-rl769](https://media.oneclash.com/optimized/resized-3EF7BC71-B554-476E-946B-3162A0A06B0F-1600w.webp) | TH13 | 1600x739 | 4/4, 1/3, 1/2, 0/1, 1/1 | 5 | 15.56 |

| TH | type | expected | missed | extra |
|---|---|---|---|---|
| 12 | air_defense | 16 | 1 | 0 |
| 12 | inferno_tower | 12 | 4 | 1 |
| 12 | scattershot | 0 | 0 | 0 |
| 12 | clan_castle | 4 | 3 | 0 |
| 12 | town_hall | 4 | 0 | 1 |
| 13 | air_defense | 16 | 0 | 0 |
| 13 | inferno_tower | 12 | 2 | 0 |
| 13 | scattershot | 8 | 1 | 0 |
| 13 | clan_castle | 4 | 2 | 0 |
| 13 | town_hall | 4 | 0 | 2 |
