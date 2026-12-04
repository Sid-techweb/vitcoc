"""File-backed storage for projects (screenshot + metadata) and saved armies. Lives under <repo>/data/."""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get("ORION_DATA_DIR") or Path(__file__).resolve().parents[2] / "data")
_lock = threading.RLock()
_ID = re.compile(r"^[0-9a-f]{32}$")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex


def valid_id(value: str) -> bool:
    return bool(_ID.match(value))


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)


# ------------------------------------------------------------------ projects
def project_dir(pid: str) -> Path:
    return ROOT / "projects" / pid


def load_project(pid: str) -> dict | None:
    if not valid_id(pid):
        return None
    f = project_dir(pid) / "project.json"
    with _lock:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def save_project(p: dict) -> None:
    p["updated_at"] = now()
    with _lock:
        _write(project_dir(p["id"]) / "project.json", p)


def delete_project(pid: str) -> bool:
    import shutil

    if not valid_id(pid) or not project_dir(pid).is_dir():
        return False
    with _lock:
        shutil.rmtree(project_dir(pid), ignore_errors=True)
    return True


def screenshot_path(pid: str) -> Path | None:
    files = list(project_dir(pid).glob("screenshot.*")) if valid_id(pid) else []
    return files[0] if files else None


def write_screenshot(pid: str, data: bytes, ext: str) -> None:
    d = project_dir(pid)
    with _lock:
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("screenshot.*"):
            old.unlink()
        (d / f"screenshot{ext}").write_bytes(data)


# ------------------------------------------------------------------ saved armies
def _armies_file() -> Path:
    return ROOT / "armies.json"


def list_armies() -> list[dict]:
    f = _armies_file()
    with _lock:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []


def save_armies(items: list[dict]) -> None:
    with _lock:
        _write(_armies_file(), items)
