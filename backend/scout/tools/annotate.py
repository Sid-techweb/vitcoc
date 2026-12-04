"""Run the real detector on a screenshot; write the JSON response and an annotated PNG.

    python backend/scout/tools/annotate.py path/to/base.jpg --out backend/scout/out
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from backend.scout.schemas import ScoutResult  # noqa: E402
from backend.scout.service import scan  # noqa: E402

COLOURS = {
    "air_defense": (0, 170, 255), "inferno_tower": (255, 80, 0), "scattershot": (255, 0, 200),
    "clan_castle": (255, 220, 0), "town_hall": (255, 255, 255),
}


def draw(img: Image.Image, res: ScoutResult) -> Image.Image:
    out = img.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    w, h = out.size
    for z in res.uncertain_zones:
        x0, y0, x1, y1 = z.box
        d.rectangle([x0 * w, y0 * h, x1 * w, y1 * h], outline=(200, 200, 200), width=1)
    for det in res.detections:
        x0, y0, x1, y1 = det.box
        c = COLOURS.get(det.building_type.value, (120, 255, 120))
        d.rectangle([x0 * w, y0 * h, x1 * w, y1 * h], outline=c, width=3 if det.priority else 1)
        label = f"{det.id} {det.confidence:.2f}" if det.confidence is not None else det.id
        d.text((x0 * w + 2, max(y0 * h - 11, 0)), label, fill=c)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--out", default=str(ROOT / "backend" / "scout" / "out"))
    a = ap.parse_args()
    src, out = Path(a.image), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    res = scan(src.read_bytes())
    (out / f"{src.stem}.scout.json").write_text(res.model_dump_json(indent=2), encoding="utf-8")
    draw(Image.open(src), res).save(out / f"{src.stem}.annotated.jpg", quality=85)
    print(f"{len(res.detections)} detections, {res.model.latency_ms} ms -> {out}")
    for det in res.detections:
        print(f"  {det.id:24s} {det.confidence:.2f} {det.box}")


if __name__ == "__main__":
    main()
