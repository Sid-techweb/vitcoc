import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]  # repo root
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.scout.core import RawDetection  # noqa: E402
from backend.scout.schemas import ModelInfo  # noqa: E402


class FakeDetector:
    """Stands in for YOLO: fixed pixel boxes for a 1000x800 image."""

    def __init__(self, raws=None):
        self.raws = raws if raws is not None else [
            RawDetection("ad", 100, 100, 160, 160, 0.91),
            RawDetection("ad", 600, 500, 660, 560, 0.88),
            RawDetection("inferno", 450, 350, 490, 390, 0.80),
            RawDetection("scattershot", 300, 200, 360, 260, 0.75),
            RawDetection("clancastle", 480, 420, 520, 460, 0.70),
            RawDetection("th13", 500, 380, 580, 460, 0.95),
            RawDetection("canon", 900, 700, 940, 740, 0.40),
        ]

    def detect(self, image):
        return list(self.raws), 12.5

    def info(self, latency_ms=None):
        return ModelInfo(name="fake", revision="test", conf_threshold=0.25, iou_threshold=0.45, input_size=640,
                         latency_ms=latency_ms)


@pytest.fixture
def fake_detector():
    return FakeDetector()


@pytest.fixture
def png_bytes():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (1000, 800), (60, 120, 60)).save(buf, format="PNG")
    return buf.getvalue()
