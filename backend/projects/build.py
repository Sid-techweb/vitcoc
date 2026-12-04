"""Deterministic TH7 base generator and a layout evaluator that works on both the generated base and a screenshot.

Generator: places every TH7 building (counts and footprints from the pinned data) on the 44x44 grid, defences by
role around the centre, then rings of walls (at most the TH7 wall count). The evaluator reads defence positions only,
so the player's detected base and the generated base are judged by the same rules. Measures are spatial heuristics
read from positions, not simulated battles.
"""
from __future__ import annotations

import math
import random
from itertools import combinations

from .catalog import catalog

TH7 = catalog(7)

N = 44
LO, HI = 3, 41  # buildable area: tiles 3..40
C = N / 2
SPEC = {b["id"]: b for b in TH7["buildings"]}
WALL_CAP = SPEC["wall"]["count"]
# id -> (target radius from centre in tiles, target angle in degrees or None to spread automatically)
ROLE = {
    "town-hall": (2, None), "clan-castle": (5, 180), "air-defense": (7, None), "mortar": (6, None),
    "hidden-tesla": (4.5, None), "wizard-tower": (9, None), "air-sweeper": (8, 300), "dark-elixir-storage": (10, 90),
    "gold-storage": (11, None), "elixir-storage": (11, None), "cannon": (13, None), "archer-tower": (12, None),
    "laboratory": (14, 20), "spell-factory": (14, 200), "barracks": (15, None), "dark-barracks": (15, None),
    "hero-hall": (14, 110), "army-camp": (17, None), "elixir-collector": (17, None), "gold-mine": (17, None),
    "dark-elixir-drill": (15, 250), "builders-hut": (16, None), "giant-bomb": (9, None), "bomb": (10, None),
    "air-bomb": (8, None), "seeking-air-mine": (7, None), "spring-trap": (12, None),
}
ORDER = ["town-hall", "clan-castle", "air-defense", "mortar", "hidden-tesla", "wizard-tower", "air-sweeper",
         "dark-elixir-storage", "gold-storage", "elixir-storage", "cannon", "archer-tower", "hero-hall", "laboratory",
         "spell-factory", "barracks", "dark-barracks", "dark-elixir-drill", "army-camp", "elixir-collector", "gold-mine",
         "builders-hut", "giant-bomb", "bomb", "air-bomb", "seeking-air-mine", "spring-trap"]


def _centre(x: int, y: int, w: int, h: int) -> tuple[float, float]:
    return x + w / 2, y + h / 2


def generate(seed: int = 1) -> dict:
    rng = random.Random(seed)
    occ: set[tuple[int, int]] = set()
    placed: list[dict] = []
    offset = rng.uniform(0, 360)
    spread_count: dict[str, int] = {}

    def free(x: int, y: int, w: int, h: int, gap: int) -> bool:
        if x < LO or y < LO or x + w > HI or y + h > HI:
            return False
        return all((i, j) not in occ for i in range(x - gap, x + w + gap) for j in range(y - gap, y + h + gap))

    for bid in ORDER:
        spec = SPEC.get(bid)
        if not spec:
            continue
        w, h = spec["footprint"]
        radius, angle = ROLE[bid]
        small = w * h <= 4 and spec["group"] == "trap"
        gap = 0 if small else 1
        for k in range(spec["count"]):
            if angle is None:
                n = spec["count"]
                target = math.radians(offset + 360 * k / n + hash(bid) % 90 * 0 + {"mortar": 60, "wizard-tower": 20}.get(bid, 0)
                                      + spread_count.get("shift", 0))
            else:
                target = math.radians(angle + 12 * k)
            tx, ty = C + radius * math.cos(target), C + radius * math.sin(target)
            best, best_cost = None, 1e9
            for x in range(LO, HI - w + 1):
                for y in range(LO, HI - h + 1):
                    cx, cy = _centre(x, y, w, h)
                    cost = math.hypot(cx - tx, cy - ty) + rng.random() * 0.8
                    if cost < best_cost and free(x, y, w, h, gap):
                        best, best_cost = (x, y), cost
            if best is None and gap:  # crowded: allow touching
                for x in range(LO, HI - w + 1):
                    for y in range(LO, HI - h + 1):
                        cx, cy = _centre(x, y, w, h)
                        cost = math.hypot(cx - tx, cy - ty)
                        if cost < best_cost and free(x, y, w, h, 0):
                            best, best_cost = (x, y), cost
            if best is None:
                continue
            x, y = best
            occ.update((i, j) for i in range(x, x + w) for j in range(y, y + h))
            placed.append({"id": bid, "name": spec["name"], "group": spec["group"], "x": x, "y": y, "w": w, "h": h,
                           "level": spec["max_level"], "sprite": spec["sprite"]})

    # Walls: rectangular rings around growing radii (inner rings first), skipping occupied tiles.
    walls: list[list[int]] = []
    wall_set: set[tuple[int, int]] = set()
    for r in (5, 9, 13, 17):
        for x in range(int(C - r), int(C + r) + 1):
            for y in range(int(C - r), int(C + r) + 1):
                if max(abs(x - C + .5), abs(y - C + .5)) < r - .5 or (x, y) in occ or (x, y) in wall_set:
                    continue
                if x < LO or y < LO or x >= HI or y >= HI or len(walls) >= WALL_CAP:
                    continue
                wall_set.add((x, y))
                walls.append([x, y])
    return {"seed": seed, "grid": N, "buildings": placed, "walls": walls, "report": check(placed, walls)}


def check(placed: list[dict], walls: list[list[int]]) -> dict:
    issues, occ = [], {}
    for b in placed:
        if b["x"] < LO or b["y"] < LO or b["x"] + b["w"] > HI or b["y"] + b["h"] > HI:
            issues.append(f"{b['name']} is outside the buildable area.")
        for i in range(b["x"], b["x"] + b["w"]):
            for j in range(b["y"], b["y"] + b["h"]):
                if (i, j) in occ:
                    issues.append(f"{b['name']} overlaps {occ[(i, j)]}.")
                occ[(i, j)] = b["name"]
    for x, y in walls:
        if (x, y) in occ:
            issues.append("A wall overlaps a building.")
    counts = {}
    for b in placed:
        counts[b["id"]] = counts.get(b["id"], 0) + 1
    missing = {i: s["count"] - counts.get(i, 0) for i, s in SPEC.items() if i != "wall" and counts.get(i, 0) < s["count"]}
    for i, n in missing.items():
        issues.append(f"{n} x {SPEC[i]['name']} could not be placed.")
    if len(walls) > WALL_CAP:
        issues.append("Too many walls.")
    return {"valid": not issues, "issues": issues, "counts": counts, "walls": len(walls), "wall_cap": WALL_CAP}


# ---------------------------------------------------------------------------------------------- evaluation
DEF = {"air_defense", "mortar", "wizard_tower", "cannon", "archer_tower", "hidden_tesla", "air_sweeper",
       "town_hall", "clan_castle", "inferno_tower", "x_bow", "eagle_artillery", "scattershot", "bomb_tower"}
LABEL = {"air_defense": "Air Defense", "mortar": "Mortar", "wizard_tower": "Wizard Tower", "town_hall": "Town Hall",
         "cannon": "Cannon", "archer_tower": "Archer Tower", "air_sweeper": "Air Sweeper", "clan_castle": "Clan Castle"}


def points_from_layout(layout: dict) -> dict[str, list[tuple[float, float]]]:
    pts: dict[str, list[tuple[float, float]]] = {}
    for b in layout["buildings"]:
        t = b["id"].replace("-", "_")
        if t in DEF:
            pts.setdefault(t, []).append(_centre(b["x"], b["y"], b["w"], b["h"]))
    return pts


def points_from_detection(det: dict) -> dict[str, list[tuple[float, float]]]:
    w, h = det["image"]["width"], det["image"]["height"]
    pts: dict[str, list[tuple[float, float]]] = {}
    for d in det["detections"]:
        t = d["building_type"]
        if t in DEF:
            x0, y0, x1, y1 = d["box"]
            pts.setdefault(t, []).append(((x0 + x1) / 2 * w, (y0 + y1) / 2 * h))
    return pts


def evaluate(pts: dict[str, list[tuple[float, float]]], walls_known: bool, walls: int | None = None) -> dict:
    allp = [p for v in pts.values() for p in v]
    if len(allp) < 4:
        return {"enough": False, "message": "Fewer than 4 defences were detected, so the layout cannot be analysed. "
                "Try a screenshot that shows the whole base.", "metrics": [], "strengths": [], "weaknesses": [], "counts": {}}
    xs, ys = [p[0] for p in allp], [p[1] for p in allp]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    half = max(max(xs) - min(xs), max(ys) - min(ys)) / 2 or 1.0

    def rel(p):  # -1..1 around the base centre
        return ((p[0] - cx) / half, (p[1] - cy) / half)

    R = {t: [rel(p) for p in v] for t, v in pts.items()}
    counts = {LABEL.get(t, t.replace("_", " ").title()): len(v) for t, v in pts.items()}
    outer = [p for t, v in R.items() if t not in ("town_hall",) for p in v if max(abs(p[0]), abs(p[1])) > 0.7]
    n_def = sum(len(v) for t, v in R.items() if t != "town_hall")
    edge = len(outer) / n_def if n_def else 0.0
    metrics, strengths, weaknesses = [], [], []

    def add(key, label, value, text, good):
        metrics.append({"key": key, "label": label, "value": text, "good": good})
        (strengths if good else weaknesses).append(value)

    th = R.get("town_hall", [])
    if th:
        d = math.hypot(*th[0]) / 1.0
        good = d <= 0.45
        add("th", "Town Hall position", "The Town Hall sits near the middle, so attackers must go deep for the 50% star on it."
            if good else "The Town Hall is close to the outside, so a quick edge attack can take it for a star.",
            f"{d:.2f} from centre", good)
    ads = R.get("air_defense", [])
    if len(ads) >= 2:
        spread = sum(math.dist(a, b) for a, b in combinations(ads, 2)) / len(list(combinations(ads, 2)))
        good = spread >= 0.8
        add("ad", "Air Defense spread", "Air Defenses are spread out, so Dragons and Balloons cannot clear them in one pass."
            if good else "Air Defenses are bunched together, so one Lightning and a Dragon push can clear them all.",
            f"{spread:.2f} average gap", good)
    elif len(ads) == 1:
        add("ad", "Air Defense spread", "", "only 1 found", False)
        weaknesses[-1] = "Only one Air Defense was found, so air attacks meet little resistance (a detection may be missing)."
    splash = R.get("mortar", []) + R.get("wizard_tower", [])
    if splash:
        near = sum(1 for p in splash if math.hypot(*p) <= 0.6) / len(splash)
        good = near >= 0.5
        add("splash", "Splash defence cover", "Mortars and Wizard Towers sit close to the core and cover the Town Hall area."
            if good else "Splash defences are far from the centre, leaving the core open to swarms of Barbarians and Archers.",
            f"{round(near * 100)}% near the core", good)
    if n_def:
        good = edge <= 0.4
        add("edge", "Defences on the outside edge", "Most defences are inside the base, so attackers cannot pick them off from the edge."
            if good else "Many defences are on the outer edge, so they can be destroyed one by one with little risk.",
            f"{round(edge * 100)}% on the edge", good)
    if "air_sweeper" in R or not walls_known:
        pass
    if walls_known:
        good = (walls or 0) >= 120
        add("walls", "Walls and compartments", "Walls form nested compartments that slow Giants and Hog Riders."
            if good else "Few walls, so ground troops can run straight to defences.", f"{walls} walls", good)
    else:
        metrics.append({"key": "walls", "label": "Walls and compartments", "value": "not measured", "good": None})
    return {"enough": True, "message": "", "metrics": metrics, "strengths": strengths, "weaknesses": weaknesses, "counts": counts}
