"""Build backend/scout/data/defense_ranges.json from a pinned chiefpansancolt/clash-of-clans-data commit.

Usage: python backend/scout/tools/build_ranges.py <dir with downloaded defense JSON files>

Source (MIT): https://github.com/chiefpansancolt/clash-of-clans-data
Files: data/home/defenses/<id>.json at the commit in DATA_COMMIT.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

DATA_REPO = "chiefpansancolt/clash-of-clans-data"
DATA_COMMIT = "7afaa0375e5865c04021836a3a4192ffcfea092d"
DATA_IDS = [
    "air-defense", "air-sweeper", "bomb-tower", "cannon", "eagle-artillery",
    "inferno-tower", "mortar", "scattershot", "wizard-tower", "x-bow",
    # added for TH14-18 enemies (the detector cannot find these; the player can add them as markers)
    "monolith", "spell-tower", "ricochet-cannon", "multi-archer-tower", "multi-gear-tower", "revenge-tower",
    "firespitter", "super-wizard-tower",
]
TH_RANGE = range(1, 19)  # every Town Hall the pinned data covers (enemy bases can be any of them)


def max_level_per_th(levels: list[dict]) -> dict[str, int]:
    # Regular levels come first; supercharge rows restart at level 1 -> stop there.
    regular, last = [], 0
    for row in levels:
        if row["level"] <= last:
            break
        regular.append(row)
        last = row["level"]
    out: dict[str, int] = {}
    for th in TH_RANGE:
        lv = [r["level"] for r in regular if (r.get("townHallRequired") or 99) <= th]
        if lv:
            out[str(th)] = max(lv)
    return out


def main(src: Path, dst: Path) -> None:
    defenses = {}
    for data_id in DATA_IDS:
        d = json.loads((src / f"{data_id}.json").read_text(encoding="utf-8"))
        modes = {
            name: {k: m[k] for k in ("range", "minRange") if k in m}
            for name, m in d["modes"].items()
        }
        defenses[data_id] = {
            "name": d["name"],
            "size": d["size"],
            "target_type": d.get("targetType"),
            "modes": modes,
            "max_level_per_th": max_level_per_th(d["levels"]),
            "count_per_th": {
                str(r["townHallLevel"]): r["count"]
                for r in d.get("availablePerTownHall", [])
                if r["townHallLevel"] in TH_RANGE
            },
        }
    out = {
        "source": f"https://github.com/{DATA_REPO}",
        "licence": "MIT",
        "commit": DATA_COMMIT,
        "files": [f"data/home/defenses/{i}.json" for i in DATA_IDS],
        "units": "tiles",
        "defenses": defenses,
    }
    dst.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(__file__).resolve().parents[1] / "data" / "defense_ranges.json")
