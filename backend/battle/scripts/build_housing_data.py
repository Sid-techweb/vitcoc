"""Build backend/battle/data/housing.json from the pinned game-data release.

Source: https://github.com/chiefpansancolt/clash-of-clans-data (MIT-style data repo, see its LICENSE)
Pinned tag: v0.19.1 (commit 7afaa0375e5865c04021836a3a4192ffcfea092d, 2026-11-06 head at fetch time).
Only housing space is extracted; the battle module needs nothing else from it.

Run:  python backend/battle/scripts/build_housing_data.py
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

TAG = "v0.19.1"
RAW = f"https://raw.githubusercontent.com/chiefpansancolt/clash-of-clans-data/{TAG}/data/home"
API = f"https://api.github.com/repos/chiefpansancolt/clash-of-clans-data/git/trees/{TAG}?recursive=1"
OUT = Path(__file__).resolve().parents[1] / "data" / "housing.json"


def fetch(url: str):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def main() -> None:
    tree = fetch(API)["tree"]
    paths = [t["path"] for t in tree if t["path"].startswith(("data/home/troops/", "data/home/spells/"))]
    troops, spells = {}, {}
    for p in sorted(paths):
        d = fetch(f"https://raw.githubusercontent.com/chiefpansancolt/clash-of-clans-data/{TAG}/{p}")
        entry = {"housing_space": d["housingSpace"]}
        if d.get("category") == "troop":
            troops[d["name"]] = entry
        elif d.get("category") == "spell":
            spells[d["name"]] = entry
    OUT.write_text(
        json.dumps(
            {
                "source": "chiefpansancolt/clash-of-clans-data",
                "version": TAG,
                "troops": troops,
                "spells": spells,
            },
            indent=1,
            sort_keys=True,
        )
    )
    print(f"wrote {OUT}: {len(troops)} troops, {len(spells)} spells")


if __name__ == "__main__":
    main()
