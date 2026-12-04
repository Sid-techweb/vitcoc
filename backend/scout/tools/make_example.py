"""Turn the recorded real scan of fixtures/th13_enemy_base.jpg into the player-corrected example.

Ground-truth comparison (dataset labels) decides which corrections a player would make; they are applied
through the normal /confirm logic. Writes fixtures/th13_confirm_request.json, th13_confirmed_map.json,
th13_battle_confirmed_map.json and th13_corrections.md.

    python backend/scout/tools/make_example.py <_annotations.coco.json>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from backend.scout.adapters import to_battle_confirmed_map  # noqa: E402
from backend.scout.core import DETECTOR_CLASS_MAP  # noqa: E402
from backend.scout.edits import apply_edits  # noqa: E402
from backend.scout.schemas import ConfirmRequest, ScoutResult  # noqa: E402
from backend.scout.tools.evaluate import evaluate_image  # noqa: E402

FIX = ROOT / "backend" / "scout" / "fixtures"
SOURCE_NAME = "20200920093240_jpg.rf.b4d439543f7d8ac9a1f665076da2a3ec.jpg"


def main(coco_path: Path) -> None:
    res = ScoutResult.model_validate_json((FIX / "th13_enemy_base.scout.json").read_text(encoding="utf-8"))
    coco = json.loads(coco_path.read_text(encoding="utf-8"))
    cats = {c["id"]: c["name"] for c in coco["categories"]}
    im = next(i for i in coco["images"] if i["file_name"] == SOURCE_NAME)
    w, h = im["width"], im["height"]
    gts = []
    for an in coco["annotations"]:
        if an["image_id"] == im["id"] and cats[an["category_id"]] in DETECTOR_CLASS_MAP:
            x, y, bw, bh = an["bbox"]
            gts.append((DETECTOR_CLASS_MAP[cats[an["category_id"]]].value, (x / w, y / h, (x + bw) / w, (y + bh) / h)))
    dets = [(d.building_type.value, d.box, d.confidence or 0, d.id) for d in res.detections]
    _, _, _, corrections = evaluate_image(dets, gts)

    # missed boxes -> "add" with the ground-truth box (what the player would draw)
    matched_types = [c[2] for c in corrections if c[0] == "add"]
    edits = []
    for op, mid, detail in corrections:
        if op == "delete":
            edits.append({"op": "delete", "id": mid})
        elif op == "relabel":
            edits.append({"op": "relabel", "id": mid, "building_type": detail.split(" -> ")[1]})
    used = set()
    for t in matched_types:
        for gi, (gt_t, box) in enumerate(gts):
            covered = any(d[0] == gt_t and _iou(d[1], box) >= 0.5 for d in dets)
            if gt_t == t and gi not in used and not covered:
                used.add(gi)
                edits.append({"op": "add", "building_type": t, "box": [round(v, 5) for v in box]})
                break
    req = ConfirmRequest.model_validate(
        {"scout": res.model_dump(mode="json"), "edits": edits, "enemy_town_hall_level": 13}
    )
    cm = apply_edits(req)
    (FIX / "th13_confirm_request.json").write_text(
        json.dumps({"edits": edits, "enemy_town_hall_level": 13}, indent=2) + "\n", encoding="utf-8"
    )
    (FIX / "th13_confirmed_map.json").write_text(cm.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (FIX / "th13_battle_confirmed_map.json").write_text(
        json.dumps(to_battle_confirmed_map(cm, scale_fields=False), indent=2) + "\n", encoding="utf-8"
    )
    (FIX / "th13_battle_confirmed_map_scaled.json").write_text(
        json.dumps(to_battle_confirmed_map(cm, scale_fields=True), indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# Player corrections for th13_enemy_base.jpg (real detector run)",
        "",
        f"Detector: {res.model.name} @ {res.model.revision[:7]}, conf {res.model.conf_threshold}, "
        f"input {res.model.input_size}px, CPU latency {res.model.latency_ms} ms.",
        f"Detections: {len(res.detections)}. Ground-truth boxes (detector classes): {len(gts)}. "
        f"Corrections needed: {len(edits)} + confirm enemy TH13.",
        "",
        "| # | edit | marker | detail |",
        "|---|---|---|---|",
    ]
    for i, (op, mid, detail) in enumerate(corrections, 1):
        lines.append(f"| {i} | {op} | {mid} | {detail} |")
    lines += ["", "Warnings shown to the player before corrections:", ""]
    lines += [f"- {w_}" for w_ in res.warnings]
    lines += ["", f"Confirmed map version after corrections: `{cm.map_version}`.",
              f"Scale after corrections: {cm.calibration.model_dump(exclude_none=True)}."]
    (FIX / "th13_corrections.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u else 0.0


if __name__ == "__main__":
    main(Path(sys.argv[1]))
