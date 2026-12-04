"""Scout entry points used by the API router and by tests."""
from __future__ import annotations

import hashlib
import io
from typing import Optional

from PIL import Image, ImageOps, UnidentifiedImageError

from .core import build_result
from .schemas import Calibration, ScoutResult

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000


class BadImage(ValueError):
    """Upload is not a readable image (or too large)."""


def load_image(data: bytes) -> tuple[Image.Image, str]:
    if not data:
        raise BadImage("empty upload")
    if len(data) > MAX_BYTES:
        raise BadImage(f"image larger than {MAX_BYTES // (1024 * 1024)} MB")
    try:
        img = Image.open(io.BytesIO(data))
        if (img.format or "").upper() not in {"PNG", "JPEG", "WEBP"}:
            raise BadImage("file is not a PNG, JPEG or WebP image")
        if img.width * img.height > MAX_PIXELS:
            raise BadImage("image has too many pixels")
        img = ImageOps.exif_transpose(img).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise BadImage("file is not a readable PNG/JPEG/WebP image") from exc
    return img, hashlib.sha256(data).hexdigest()


def warm_up() -> None:
    """Load the detector now (about 10 s on CPU) instead of on the first upload. Call from app startup."""
    from .detector import Detector

    Detector.get()


def scan(data: bytes, calibration: Optional[Calibration] = None, detector=None) -> ScoutResult:
    """Run the detector on an uploaded screenshot. `detector` is injectable for tests;
    by default the worker-wide singleton is used (raises DetectorUnavailable if missing)."""
    img, sha = load_image(data)
    if detector is None:
        from .detector import Detector

        detector = Detector.get()
    raws, latency = detector.detect(img)
    return build_result(
        raws,
        width=img.width,
        height=img.height,
        image_sha256=sha,
        model=detector.info(latency_ms=round(latency, 1)),
        mode="model",
        calibration=calibration,
    )
