"""Download the pinned Scout weights outside Git and verify their SHA-256.

    python backend/scout/tools/download_weights.py [--dest backend/scout/weights/best.pt]

The file is a PyTorch pickle: loading it can run code, so we only accept the exact
pinned revision and hash.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

REPO = "keremberke/yolov5m-clash-of-clans"
REVISION = "c5ac52421af462bae136e5668ff24f02db4c3973"
URL = f"https://huggingface.co/{REPO}/resolve/{REVISION}/best.pt"
SIZE = 42_331_433
SHA256 = "f9d20ad4d875eda3792cafeeefa5f08191da45ebb139b8fa46b908dc950dfa3b"  # = HF X-Linked-ETag


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=str(Path(__file__).resolve().parents[1] / "weights" / "best.pt"))
    dest = Path(ap.parse_args().dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(".part")
    have = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(URL, headers={"Range": f"bytes={have}-"} if have else {})
    with urllib.request.urlopen(req, timeout=60) as r, part.open("ab" if have else "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    if part.stat().st_size != SIZE:
        print(f"incomplete download ({part.stat().st_size}/{SIZE} bytes); run again to resume", file=sys.stderr)
        return 1
    got = sha256(part)
    if got != SHA256:
        print(f"SHA-256 mismatch: {got}", file=sys.stderr)
        return 2
    part.replace(dest)
    print(f"ok {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
