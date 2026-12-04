"""YOLOv5 detector wrapper. Loaded once per backend worker, on first use.

Weights are NOT in Git. Run `python -m backend.scout.tools.download_weights` or set
SCOUT_WEIGHTS to the path of keremberke/yolov5m-clash-of-clans best.pt.
The .pt file is a pickle: only load the pinned file whose SHA-256 is checked below.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from pathlib import Path
from typing import Optional

from .core import RawDetection
from .schemas import ModelInfo

MODEL_NAME = "keremberke/yolov5m-clash-of-clans"
MODEL_REVISION = "c5ac52421af462bae136e5668ff24f02db4c3973"
WEIGHTS_SHA256 = "f9d20ad4d875eda3792cafeeefa5f08191da45ebb139b8fa46b908dc950dfa3b"  # = HF X-Linked-ETag
DEFAULT_WEIGHTS = Path(__file__).resolve().parent / "weights" / "best.pt"

CONF = float(os.getenv("SCOUT_CONF", "0.5"))
IOU = float(os.getenv("SCOUT_IOU", "0.45"))
SIZE = int(os.getenv("SCOUT_IMG_SIZE", "640"))


class DetectorUnavailable(RuntimeError):
    """Weights missing or the yolov5 package is not installed. Surface as a visible error."""


class Detector:
    _instance: Optional["Detector"] = None
    _lock = threading.Lock()

    def __init__(self, weights: Path):
        try:
            import yolov5  # noqa: WPS433 (heavy import kept lazy)
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise DetectorUnavailable("yolov5 package not installed (pip install -r backend/scout/requirements.txt)") from exc
        if not weights.is_file():
            raise DetectorUnavailable(f"Scout weights not found at {weights}. Run backend/scout/tools/download_weights.py")
        if file_sha256(weights) != WEIGHTS_SHA256:
            raise DetectorUnavailable(f"{weights} does not match the pinned SHA-256; refusing to unpickle it")
        self.weights = weights
        self.model = yolov5.load(str(weights.resolve()), device=os.getenv("SCOUT_DEVICE", "cpu"))
        self.model.conf, self.model.iou = CONF, IOU
        self.model.agnostic, self.model.multi_label, self.model.max_det = False, False, 300
        self.names: dict[int, str] = dict(self.model.names) if not isinstance(self.model.names, list) else dict(enumerate(self.model.names))
        self._infer_lock = threading.Lock()

    @classmethod
    def get(cls) -> "Detector":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls(Path(os.getenv("SCOUT_WEIGHTS", str(DEFAULT_WEIGHTS))))
        return cls._instance

    def info(self, latency_ms: Optional[float] = None) -> ModelInfo:
        return ModelInfo(
            name=MODEL_NAME,
            revision=MODEL_REVISION,
            conf_threshold=CONF,
            iou_threshold=IOU,
            input_size=SIZE,
            latency_ms=latency_ms,
        )

    def detect(self, image) -> tuple[list[RawDetection], float]:
        """image: RGB PIL.Image at original size. Returns pixel boxes in original coordinates."""
        t0 = time.perf_counter()
        with self._infer_lock:
            results = self.model(image, size=SIZE)
        pred = results.pred[0].cpu().numpy()
        latency = (time.perf_counter() - t0) * 1000
        out = [
            RawDetection(
                label=self.names[int(c)], x0=float(x0), y0=float(y0), x1=float(x1), y1=float(y1), confidence=float(s)
            )
            for x0, y0, x1, y1, s, c in pred
        ]
        return out, latency


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
