"""Deterministic base generator for any Town Hall 1-19 and a layout evaluator that works on both the generated base
and a screenshot detection.

Generator: places every building the Town Hall owns (counts and footprints from backend/rules/rules.json) on the
44x44 grid, defences by role around the centre, then walls up to the Town Hall's wall budget. The evaluator reads
defence positions only, so the player's detected base and the generated base are judged by the same rules. Measures
are spatial heuristics read from positions, not simulated battles.

A layout is only returned as valid when `check` finds every building inside the buildable area, no overlaps, every
count placed and no more walls than the budget.
"""
from __future__ import annotations

import math
import random
from itertools import combinations

from ..rules import MAX_TH, MIN_TH, rules, town_hall  # noqa: F401  (re-exported for callers)

GRID = rules()["grid"]
N = GRID["size"]
LO, HI = GRID["buildable_lo"], GRID["buildable_hi"]  # buildable tiles LO..HI-1 (40 x 40)
C = N / 2

# id -> (target radius from the centre in tiles, fixed angle in degrees or None to spread automatically)
ROLE = {
    "town-hall": (2, None), "clan-castle": (5, 180), "air-defense": (7, None), "mortar": (6, None),
    "hidden-tesla": (4.5, None), "wizard-tower": (9, None), "air-sweeper": (8, 300), "dark-elixir-storage": (10, 90),
    "gold-storage": (11, None), "elixir-storage": (11, None), "cannon": (13, None), "archer-tower": (12, None),
    "laboratory": (14, 20), "spell-factory": (14, 200), "dark-spell-factory": (14, 230), "barracks": (15, None),
    "dark-barracks": (15, None), "hero-hall": (14, 110), "army-camp": (17, None), "elixir-collector": (17, None),
    "gold-mine": (17, None), "dark-elixir-drill": (15, 250), "builders-hut": (16, None), "giant-bomb": (9, None),
    "bomb": (10, None), "air-bomb": (8, None), "seeking-air-mine": (7, None), "spring-trap": (12, None),
    # newer defences
    "eagle-artillery": (3, None), "inferno-tower": (5, None), "x-bow": (6, None), "scattershot": (7, None),
    "bomb-tower": (8, None), "monolith": (4, None), "spell-tower": (9, None), "ricochet-cannon": (11, None),
    "multi-archer-tower": (11, None), "multi-gear-tower": (10, None), "revenge-tower": (10, None),
    "firespitter": (9, None), "super-wizard-tower": (9, None), "blacksmith": (15, 140), "pet-house": (16, 320),
    "workshop": (15, 270), "tornado-trap": (8, None), "skeleton-trap": (12, None), "giga-bomb": (6, None),
}
GROUP_DEFAULT = {"core": (2, None), "defence": (9, None), "army": (16, None), "resource": (16, None), "trap": (10, None)}
# placement order: most central / most important first so they get the best spots
FIRST = ["town-hall", "eagle-artillery", "monolith", "clan-castle", "inferno-tower", "x-bow", "air-defense", "hidden-tesla",
         "mortar", "scattershot", "air-sweeper", "wizard-tower", "bomb-tower", "spell-tower", "super-wizard-tower",
         "multi-gear-tower", "revenge-tower", "firespitter", "dark-elixir-storage", "gold-storage", "elixir-storage",
         "cannon", "archer-tower", "multi-archer-tower", "ricochet-cannon", "hero-hall", "laboratory"]


def _centre(x: int, y: int, w: int, h: int) -> tuple[float, float]:
    return x + w / 2, y + h / 2


class _Grid:
    """Occupancy grid with an integral image so 'is this w x h box (plus a gap) free?' is O(1)."""

    def __init__(self) -> None:
        self.occ = [[0] * N for _ in range(N)]
        self._sum: list[list[int]] | None = None

    def _build(self) -> list[list[int]]:
        s = [[0] * (N + 1) for _ in range(N + 1)]
        for y in range(N):
            row = 0
            for x in range(N):
                row += self.occ[y][x]
                s[y + 1][x + 1] = s[y][x + 1] + row
        return s

    def free(self, x: int, y: int, w: int, h: int, gap: int) -> bool:
        if x < LO or y < LO or x + w > HI or y + h > HI:
            return False
        if self._sum is None:
            self._sum = self._build()
        x0, y0, x1, y1 = max(0, x - gap), max(0, y - gap), min(N, x + w + gap), min(N, y + h + gap)
        s = self._sum
        return s[y1][x1] - s[y0][x1] - s[y1][x0] + s[y0][x0] == 0

    def take(self, x: int, y: int, w: int, h: int) -> None:
        for j in range(y, y + h):
            for i in range(x, x + w):
                self.occ[j][i] = 1
        self._sum = None


def _order(specs: list[dict]) -> list[dict]:
    rank = {k: i for i, k in enumerate(FIRST)}
    group_rank = {"core": 0, "defence": 1, "army": 2, "resource": 3, "trap": 4}
    return sorted((s for s in specs if s["group"] != "wall"),
                  key=lambda s: (rank.get(s["id"], 100 + group_rank.get(s["group"], 9)), s["id"]))


def generate(th: int, seed: int = 1) -> dict:
    t = town_hall(th)
    specs = t["buildings"]
    wall_cap = t["walls"]["count"]
    rng = random.Random(seed * 7919 + th)
    grid = _Grid()
    placed: list[dict] = []
    offset = rng.uniform(0, 360)
    # Crowded Town Halls cannot keep a one-tile gap around everything: the gap is dropped for small and non-defence
    # buildings first, and for everything if a spot is still not found.
    area = sum(s["count"] * s["footprint"][0] * s["footprint"][1] for s in specs if s["group"] != "wall")
    crowded = (area + wall_cap) / float((HI - LO) ** 2) > 0.55

    for spec in _order(specs):
        bid, (w, h) = spec["id"], spec["footprint"]
        radius, angle = ROLE.get(bid) or GROUP_DEFAULT[spec["group"]]
        tiny = w * h <= 4 and spec["group"] == "trap"
        gaps = [0] if tiny else ([0] if crowded and spec["group"] in ("army", "resource", "trap") else [1, 0])
        for k in range(spec["count"]):
            n = spec["count"]
            ang = math.radians(angle + 12 * k) if angle is not None else math.radians(offset + 360 * k / n + (hash_bid(bid) % 90))
            tx, ty = C + radius * math.cos(ang), C + radius * math.sin(ang)
            best = None
            for gap in gaps:
                best_cost = 1e9
                for x in range(LO, HI - w + 1):
                    for y in range(LO, HI - h + 1):
                        cx, cy = _centre(x, y, w, h)
                        cost = math.hypot(cx - tx, cy - ty) + rng.random() * 0.8
                        if cost < best_cost and grid.free(x, y, w, h, gap):
                            best, best_cost = (x, y), cost
                if best:
                    break
            if best is None:
                continue  # reported by check(): the layout is then invalid instead of silently short
            x, y = best
            grid.take(x, y, w, h)
            placed.append({"id": bid, "name": spec["name"], "group": spec["group"], "x": x, "y": y, "w": w, "h": h,
                           "level": spec["max_level"], "sprite": spec["sprite"]})

    # Walls: rectangular rings around growing radii (inner rings first) on free tiles, never past the budget.
    walls: list[list[int]] = []
    for r in (5, 7, 9, 11, 13, 15, 17, 19):
        for x in range(int(C - r), int(C + r) + 1):
            for y in range(int(C - r), int(C + r) + 1):
                if len(walls) >= wall_cap:
                    break
                if max(abs(x - C + .5), abs(y - C + .5)) < r - .5 or not grid.free(x, y, 1, 1, 0):
                    continue
                grid.take(x, y, 1, 1)
                walls.append([x, y])
    return {"town_hall": th, "rules_version": rules()["rules_version"], "status": t["status"], "seed": seed, "grid": N,
            "buildings": placed, "walls": walls, "report": check(th, placed, walls)}


def hash_bid(bid: str) -> int:  # stable across runs (Python's hash() is salted)
    return sum(ord(c) * (i + 1) for i, c in enumerate(bid))


def check(th: int, placed: list[dict], walls: list[list[int]]) -> dict:
    """Verify a layout against the Town Hall's rules: bounds, overlaps, counts and wall budget."""
    t = town_hall(th)
    spec = {b["id"]: b for b in t["buildings"]}
    wall_cap = t["walls"]["count"]
    issues: list[str] = []
    occ: dict[tuple[int, int], str] = {}
    for b in placed:
        s = spec.get(b["id"])
        if s is None:
            issues.append(f"{b['name']} does not exist at Town Hall {th}.")
        elif [b["w"], b["h"]] != s["footprint"]:
            issues.append(f"{b['name']} has the wrong footprint.")
        if b["x"] < LO or b["y"] < LO or b["x"] + b["w"] > HI or b["y"] + b["h"] > HI:
            issues.append(f"{b['name']} is outside the buildable area.")
        for i in range(b["x"], b["x"] + b["w"]):
            for j in range(b["y"], b["y"] + b["h"]):
                if (i, j) in occ:
                    issues.append(f"{b['name']} overlaps {occ[(i, j)]}.")
                occ[(i, j)] = b["name"]
    seen_walls: set[tuple[int, int]] = set()
    for x, y in walls:
        if not (LO <= x < HI and LO <= y < HI):
            issues.append("A wall is outside the buildable area.")
        if (x, y) in occ:
            issues.append("A wall overlaps a building.")
        if (x, y) in seen_walls:
            issues.append("Two walls share a tile.")
        seen_walls.add((x, y))
    counts: dict[str, int] = {}
    for b in placed:
        counts[b["id"]] = counts.get(b["id"], 0) + 1
    for i, s in spec.items():
        if i != "wall" and counts.get(i, 0) != s["count"]:
            issues.append(f"{s['name']}: placed {counts.get(i, 0)} of {s['count']}.")
    if len(walls) > wall_cap:
        issues.append(f"Too many walls ({len(walls)} of {wall_cap}).")
    return {"valid": not issues, "issues": issues[:20], "counts": counts, "walls": len(walls), "wall_cap": wall_cap,
            "town_hall": th}


def expected_counts(th: int) -> dict[str, int]:
    return {b["id"]: b["count"] for b in town_hall(th)["buildings"] if b["group"] == "defence" and b["id"] != "builders-hut"}


# ---------------------------------------------------------------------------------------------- evaluation
DEF = {"air_defense", "mortar", "wizard_tower", "cannon", "archer_tower", "hidden_tesla", "air_sweeper",
       "town_hall", "clan_castle", "inferno_tower", "x_bow", "eagle_artillery", "scattershot", "bomb_tower",
       "monolith", "spell_tower", "ricochet_cannon", "multi_archer_tower", "multi_gear_tower", "revenge_tower",
       "firespitter", "super_wizard_tower"}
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


def compare_counts(th: int, pts: dict[str, list[tuple[float, float]]]) -> list[dict]:
    """Detected defences against what Town Hall `th` can own. Detection can miss buildings, so a shortfall is a
    note about the screenshot, not a flaw in the base; a surplus means the Town Hall choice or a detection is wrong."""
    rows = []
    for bid, expected in sorted(expected_counts(th).items()):
        found = len(pts.get(bid.replace("-", "_"), []))
        if found or bid.replace("-", "_") in DEF:
            rows.append({"id": bid, "name": next(b["name"] for b in town_hall(th)["buildings"] if b["id"] == bid),
                         "detected": found, "max_at_th": expected,
                         "note": "more than this Town Hall can own" if found > expected else ""})
    return rows


def evaluate(pts: dict[str, list[tuple[float, float]]], walls_known: bool, walls: int | None = None, th: int | None = None) -> dict:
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

    th_pts = R.get("town_hall", [])
    if th_pts:
        d = math.hypot(*th_pts[0]) / 1.0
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
    if walls_known:
        floor = max(1, round(0.4 * town_hall(th)["walls"]["count"])) if th else 120
        good = (walls or 0) >= floor
        add("walls", "Walls and compartments", "Walls form nested compartments that slow Giants and Hog Riders."
            if good else "Few walls, so ground troops can run straight to defences.", f"{walls} walls", good)
    else:
        metrics.append({"key": "walls", "label": "Walls and compartments", "value": "not measured", "good": None})
    return {"enough": True, "message": "", "metrics": metrics, "strengths": strengths, "weaknesses": weaknesses, "counts": counts}
