"""Measure what a player would have to correct, against COCO ground truth.

    python backend/scout/tools/evaluate.py <image_dir> <_annotations.coco.json> [--out report.md]

Per image, a detection matches a ground-truth box of the same type at IoU >= 0.5 (greedy, by confidence).
Unmatched detections overlapping another type's box -> "relabel"; other unmatched -> "delete";
unmatched ground truth -> "add". Images are only read, never modified.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from backend.scout.core import DETECTOR_CLASS_MAP  # noqa: E402
from backend.scout.schemas import PRIORITY_TYPES, BuildingType  # noqa: E402
from backend.scout.service import scan  # noqa: E402

FOCUS = sorted({t.value for t in PRIORITY_TYPES} | {BuildingType.town_hall.value})


def iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def evaluate_image(dets, gts):
    """dets: [(type, box, conf, id)], gts: [(type, box)] -> (tp, fp, fn, corrections)"""
    tp, fp, fn = Counter(), Counter(), Counter()
    corrections = []
    used = set()
    for t, box, conf, did in sorted(dets, key=lambda d: -d[2]):
        best, bi = 0.0, None
        for gi, (gt_t, gbox) in enumerate(gts):
            if gi in used or gt_t != t:
                continue
            v = iou(box, gbox)
            if v > best:
                best, bi = v, gi
        if bi is not None and best >= 0.5:
            used.add(bi)
            tp[t] += 1
        else:
            fp[t] += 1
            other = max(
                ((iou(box, g), gi, gt_t) for gi, (gt_t, g) in enumerate(gts) if gt_t != t and gi not in used),
                default=(0, None, None),
            )
            if other[0] >= 0.5:
                used.add(other[1])  # the box is right, only the label is wrong
                corrections.append(("relabel", did, f"{t} -> {other[2]}"))
            else:
                corrections.append(("delete", did, t))
    for gi, (gt_t, _) in enumerate(gts):
        if gi not in used:
            fn[gt_t] += 1
            corrections.append(("add", "-", gt_t))
    return tp, fp, fn, corrections


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("images")
    ap.add_argument("coco")
    ap.add_argument("--out")
    a = ap.parse_args()
    coco = json.loads(Path(a.coco).read_text(encoding="utf-8"))
    cats = {c["id"]: c["name"] for c in coco["categories"]}
    anns = defaultdict(list)
    for an in coco["annotations"]:
        anns[an["image_id"]].append(an)
    TP, FP, FN = Counter(), Counter(), Counter()
    lines, latencies = [], []
    for im in sorted(coco["images"], key=lambda i: i["file_name"]):
        res = scan((Path(a.images) / im["file_name"]).read_bytes())
        latencies.append(res.model.latency_ms)
        w, h = res.image.width, res.image.height
        gts = []
        for an in anns[im["id"]]:
            name = cats[an["category_id"]]
            if name not in DETECTOR_CLASS_MAP:
                continue
            x, y, bw, bh = an["bbox"]
            gts.append((DETECTOR_CLASS_MAP[name].value, (x / w, y / h, (x + bw) / w, (y + bh) / h)))
        dets = [(d.building_type.value, d.box, d.confidence or 0, d.id) for d in res.detections]
        tp, fp, fn, corr = evaluate_image(dets, gts)
        TP.update(tp), FP.update(fp), FN.update(fn)
        focus_corr = [c for c in corr if c[2].split(" ")[0] in FOCUS]
        lines.append(f"| {im['file_name'][:24]} | {len(gts)} | {len(dets)} | {len(corr)} | {len(focus_corr)} | "
                     + "; ".join(f"{op} {i} {t}" for op, i, t in focus_corr) + " |")
    out = ["# Scout evaluation (IoU >= 0.5)", "",
           f"Images: {len(lines)}. Detector latency per image (CPU): "
           f"median {sorted(latencies)[len(latencies) // 2]:.0f} ms.", "",
           "| type | ground truth | found | missed (add) | false/mislabelled (delete or relabel) | recall | precision |",
           "|---|---|---|---|---|---|---|"]
    for t in sorted(set(TP) | set(FN) | set(FP)):
        gt = TP[t] + FN[t]
        rec = TP[t] / gt if gt else 0
        prec = TP[t] / (TP[t] + FP[t]) if TP[t] + FP[t] else 0
        mark = " **(priority)**" if t in FOCUS else ""
        out.append(f"| {t}{mark} | {gt} | {TP[t]} | {FN[t]} | {FP[t]} | {rec:.0%} | {prec:.0%} |")
    out += ["", "Per image corrections (all types / priority types + TH), priority corrections listed:", "",
            "| image | GT boxes | detections | corrections | priority corrections | priority details |",
            "|---|---|---|---|---|---|", *lines]
    text = "\n".join(out) + "\n"
    print(text)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
