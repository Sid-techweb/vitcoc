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


class _StoreLock:
    """Re-entrant lock that also serialises separate PROCESSES (several uvicorn workers or replicas sharing one data
    directory): a thread lock plus an advisory lock on <data>/.store.lock, held from the outermost acquire to its release."""

    def __init__(self) -> None:
        self._t = threading.RLock()
        self._depth = 0
        self._fh = None

    def __enter__(self):
        self._t.acquire()
        if self._depth == 0:
            ROOT.mkdir(parents=True, exist_ok=True)
            self._fh = open(ROOT / ".store.lock", "a+b")  # noqa: SIM115 - held until __exit__
            try:
                if os.name == "nt":
                    import msvcrt

                    self._fh.seek(0)
                    while True:
                        try:
                            msvcrt.locking(self._fh.fileno(), msvcrt.LK_LOCK, 1)
                            break
                        except OSError:
                            continue
                else:
                    import fcntl

                    fcntl.flock(self._fh, fcntl.LOCK_EX)
            except Exception:
                self._fh.close()
                self._fh = None
                self._t.release()
                raise
        self._depth += 1
        return self

    def __exit__(self, *exc) -> None:
        self._depth -= 1
        if self._depth == 0 and self._fh is not None:
            try:
                if os.name == "nt":
                    import msvcrt

                    self._fh.seek(0)
                    msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(self._fh, fcntl.LOCK_UN)
            finally:
                self._fh.close()
                self._fh = None
        self._t.release()


_lock = _StoreLock()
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


# Input versions. Every result that is derived from an input records the versions it was computed from, and is
# stored only if those versions are still current. So a slow job can never save a stale result or an old copy of the
# project over a newer upload or army edit.
#   shot_rev  bumped when the screenshot is replaced
#   det_rev   bumped when a new detection is stored
#   army_rev  bumped when the army is attached
#   th_rev    bumped when the Defense Town Hall changes
#   enemy_rev bumped when the enemy Town Hall (confirmed or corrected) changes
#   map_rev   bumped when the player's Scout corrections change
#   war_rev   bumped when the war window or hero availability the plan depends on changes
VERSION_KEYS = ("shot_rev", "det_rev", "army_rev", "th_rev", "enemy_rev", "map_rev", "war_rev", "strat_rev")
DERIVED_FROM = {  # result field -> input versions it depends on
    "detection": ("shot_rev",),
    "analysis": ("shot_rev", "det_rev", "th_rev"),
    "layout": ("th_rev",),
    "map": ("shot_rev", "det_rev", "enemy_rev", "map_rev"),
    "strategy": ("shot_rev", "det_rev", "army_rev", "enemy_rev", "map_rev", "war_rev"),
    "plan": ("shot_rev", "det_rev", "army_rev", "enemy_rev", "map_rev", "war_rev", "strat_rev"),
}
DOWNSTREAM_OF_DETECTION = ("analysis", "map", "strategy", "plan")


def versions(p: dict, keys: tuple[str, ...] = VERSION_KEYS) -> dict[str, int]:
    return {k: int(p.get(k, 0)) for k in keys}


def create_project(p: dict, data: bytes, ext: str) -> None:
    """Store a brand-new project together with its first screenshot."""
    p.update(shot_rev=1, det_rev=0, army_rev=0, th_rev=0, enemy_rev=0, map_rev=0, war_rev=0, strat_rev=0)
    with _lock:
        write_screenshot(p["id"], data, ext)
        save_project(p)


def replace_screenshot(pid: str, data: bytes, ext: str, meta: dict) -> dict | None:
    """Swap the screenshot and invalidate everything derived from it, in one storage operation."""
    with _lock:
        p = load_project(pid)
        if p is None:
            return None
        write_screenshot(pid, data, ext)
        p["screenshot"] = meta
        p["shot_rev"] = int(p.get("shot_rev", 0)) + 1
        for field in ("detection", "map", "strategy", "analysis", "plan", "job", "live"):
            p.pop(field, None)
            p.pop(field + "_inputs", None)
        p.pop("map_edits", None)  # corrections belonged to the old image
        save_project(p)
        return p


def _bump(pid: str, rev: str, changes: dict, drop: tuple[str, ...]) -> dict | None:
    """Change one input, bump its version and drop everything derived from it, in one storage operation."""
    with _lock:
        p = load_project(pid)
        if p is None:
            return None
        p.update(changes)
        p[rev] = int(p.get(rev, 0)) + 1
        for field in drop:
            p.pop(field, None)
            p.pop(field + "_inputs", None)
        save_project(p)
        return p


def set_town_hall(pid: str, th: int) -> dict | None:
    return _bump(pid, "th_rev", {"town_hall": th}, ("analysis", "layout"))


def set_enemy_town_hall(pid: str, th: int | None) -> dict | None:
    return _bump(pid, "enemy_rev", {"enemy_town_hall": th}, ("map", "strategy", "plan", "live"))


def set_map_edits(pid: str, edits: dict) -> dict | None:
    return _bump(pid, "map_rev", {"map_edits": edits}, ("map", "strategy", "plan", "live"))


def set_war(pid: str, war: dict) -> dict | None:
    """Hero availability and the war window. The plan is dropped so it is re-reviewed against the new facts."""
    return _bump(pid, "war_rev", {"war": war}, ("live",))  # the old plan is kept: it is re-reviewed, not replanned


def set_strategy_choice(pid: str, choice: str | None) -> dict | None:
    return _bump(pid, "strat_rev", {"strategy_choice": choice}, ("plan", "live"))


def list_project_ids() -> list[str]:
    base = ROOT / "projects"
    return sorted(d.name for d in base.iterdir() if d.is_dir() and valid_id(d.name)) if base.is_dir() else []


def set_army(pid: str, army: dict) -> dict | None:
    with _lock:
        p = load_project(pid)
        if p is None:
            return None
        p["army"] = army
        p["army_rev"] = int(p.get("army_rev", 0)) + 1
        for field in ("strategy", "plan", "live"):
            p.pop(field, None)
            p.pop(field + "_inputs", None)
        save_project(p)
        return p


def commit_result(pid: str, field: str, value: dict, expect: dict[str, int] | None = None) -> dict | None:
    """Store one derived result if the inputs it was computed from have not changed since the job started.

    Reloads the project under the lock and touches only `field` (plus what depends on it), so a concurrent upload or
    army edit survives. Returns the saved project, or None if the project is gone or an input changed (stale job).
    """
    expect = expect or {}
    with _lock:
        p = load_project(pid)
        if p is None or versions(p, tuple(expect)) != expect:
            return None
        p[field] = value
        if expect:
            p[field + "_inputs"] = dict(expect)
        if field == "detection":  # a new detection makes the old analysis and plan stale
            p["det_rev"] = int(p.get("det_rev", 0)) + 1
            for dependent in DOWNSTREAM_OF_DETECTION:
                p.pop(dependent, None)
                p.pop(dependent + "_inputs", None)
        save_project(p)
        return p


def current_result(p: dict, field: str):
    """The stored result, only if it was computed from the project's current inputs (else None)."""
    if not p.get(field):
        return None
    keys = DERIVED_FROM.get(field)
    if keys is not None and p.get(field + "_inputs") != versions(p, keys):
        return None
    return p[field]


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
