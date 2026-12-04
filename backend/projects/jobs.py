"""Persistent, resumable War Room jobs (Attack: detect -> map -> strategy -> plan/review).

A job is one record inside the project file, so it lives on the same storage as the project and survives a backend
restart. Each stage stores its result with the input versions it was computed from, so "the last safe stage" is simply
the last stage whose stored result is still current: a resumed job skips finished stages and never repeats them.

Guarantees
- One active job per project. A second request with the same inputs returns the running job (no second job).
- Changing an input (upload, army, enemy Town Hall, map correction, war window or hero availability) makes the old
  job stale. Its result can never be stored (store.commit_result checks versions), and a new job starts by itself.
- Transient failures (model unavailable, rate limited, a bad model answer) are retried a bounded number of times with
  a growing delay; when they run out the job ends as `failed` with a message and `recoverable: true`. Saved work
  (screenshot, army, corrections, finished stages) stays available either way.
- After a crash the job record says `running` but no thread owns it; `resume_if_orphaned` (called on startup and
  whenever a client asks for the job) puts it back to work from the last safe stage under the same job id.
- Advice only: nothing here upgrades, deploys or plays; every step ends in text for the player.
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from pydantic import ValidationError

from . import store

log = logging.getLogger(__name__)

STAGES = ("detect", "map", "strategy", "plan")
ACTIVE = ("queued", "running", "retrying")
MAX_ATTEMPTS = 3
def _backoff() -> tuple[float, ...]:
    try:
        v = tuple(float(x) for x in os.environ.get("ORION_JOB_BACKOFF_S", "2,6,15").split(",") if x.strip())
        return v or (2.0, 6.0, 15.0)
    except ValueError:
        return (2.0, 6.0, 15.0)


BACKOFF_S = _backoff()  # wait before attempt 2, 3 ... (a longer rate-limit Retry-After is honoured, capped at MAX_WAIT_S)
MAX_WAIT_S = 30.0
INLINE = False  # tests run jobs on the calling thread

LEASE_TTL_S = float(os.environ.get("ORION_LEASE_TTL_S", "20"))  # a worker that stops heartbeating loses its job after this
_OWNER = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="orion-job")
_inflight: set[str] = set()  # project ids with a worker in THIS process
_guard = threading.Lock()


class Transient(Exception):
    """Worth retrying: the model or detector was briefly unavailable, or the quota is used up."""

    def __init__(self, message: str, wait_s: float | None = None):
        super().__init__(message)
        self.wait_s = wait_s


class Stale(Exception):
    """An input changed while this stage ran; its result was not stored."""


class Blocked(Exception):
    """The stage cannot run until the player supplies something (listed in `missing`)."""

    def __init__(self, missing: list[str], message: str):
        super().__init__(message)
        self.missing = missing


class Fatal(Exception):
    def __init__(self, message: str, recoverable: bool = True):
        super().__init__(message)
        self.recoverable = recoverable


# --------------------------------------------------------------------------- the record
def _now() -> str:
    return store.now()


def _set(pid: str, job_id: str, **fields) -> dict | None:
    """Update the job record only while it is still the project's current job."""
    with store._lock:
        p = store.load_project(pid)
        if p is None or (p.get("job") or {}).get("id") != job_id:
            return None
        p["job"].update(fields, updated_at=_now())
        store.save_project(p)
        return p["job"]


def current_inputs(p: dict) -> dict[str, int]:
    return store.versions(p, store.DERIVED_FROM["plan"])


def public(job: dict | None) -> dict | None:
    return job


def get(pid: str) -> dict | None:
    p = store.load_project(pid)
    return (p or {}).get("job")


# --------------------------------------------------------------------------- start / dedupe
def ensure(pid: str) -> dict | None:
    """Start the job for the project's current inputs unless one is already doing it. Safe to call any number of times."""
    with store._lock:
        p = store.load_project(pid)
        if p is None or p.get("kind") != "attack":
            return None
        cur = current_inputs(p)
        job = p.get("job")
        if job and job["inputs"] == cur:
            if job["status"] in ACTIVE:
                _resume_locked(pid, job)
                return job  # duplicate click or request: same job
            if job["status"] in ("succeeded", "failed", "waiting_input"):
                return job  # finished, or waiting on the player / an explicit retry
        if job and job["status"] in ACTIVE:
            job["status"] = "stale"  # superseded; its worker stops at the next stage and cannot store a result
        new = {"id": uuid.uuid4().hex, "status": "queued", "inputs": cur, "stage": "detect", "completed": [],
               "attempt": 1, "max_attempts": MAX_ATTEMPTS, "error": None, "recoverable": True, "missing": [],
               "retry_at": None, "created_at": _now(), "updated_at": _now(), "progress": "Waiting to start"}
        p["job"] = new
        store.save_project(p)
    _submit(pid, new["id"])
    return new


def kick(pid: str) -> None:
    """Called after every input change: start dependent steps automatically. Never raises into the caller.
    ORION_JOBS_AUTO=0 turns the automatic start off (tests that drive the stages by hand)."""
    if os.environ.get("ORION_JOBS_AUTO", "1") == "0":
        return
    try:
        ensure(pid)
    except Exception:  # noqa: BLE001 - an input edit must not fail because a job could not start
        log.exception("could not start the War Room job for %s", pid)


def retry(pid: str) -> dict | None:
    """After a failure that ran out of retries: try again from the last safe stage (a new attempt count, same inputs)."""
    with store._lock:
        p = store.load_project(pid)
        if p is None or not p.get("job"):
            return None
        job = p["job"]
        if job["status"] in ACTIVE and pid in _inflight:
            return job
        job.update(status="queued", attempt=1, error=None, missing=[], retry_at=None, updated_at=_now(),
                   inputs=current_inputs(p), progress="Retrying from the last finished stage")
        store.save_project(p)
    _submit(pid, job["id"])
    return get(pid) or job  # the stored record (an inline run may already have finished)


def _resume_locked(pid: str, job: dict) -> None:
    with _guard:
        if pid in _inflight:
            return
    _submit(pid, job["id"])


def resume_if_orphaned(pid: str) -> dict | None:
    """The record says the job is running but this process has no worker for it (the server was restarted)."""
    with store._lock:
        p = store.load_project(pid)
        job = (p or {}).get("job")
        if job and job["status"] in ACTIVE and job["inputs"] == current_inputs(p):
            _resume_locked(pid, job)
        elif job and job["status"] in ACTIVE:
            return ensure(pid)
        return job


def recover() -> int:
    """On startup: resume every job that was in flight when the previous process died."""
    n = 0
    for pid in store.list_project_ids():
        p = store.load_project(pid)
        if p and (p.get("job") or {}).get("status") in ACTIVE:
            resume_if_orphaned(pid)
            n += 1
    return n


# A job runs in exactly one process. _inflight only knows THIS process; the lease is a file next to the project, claimed
# atomically and refreshed while the worker lives, so several workers or replicas on one data directory never run it twice.
def _lease_path(pid: str):
    return store.project_dir(pid) / "job.lease"


def _claim(pid: str) -> bool:
    path = _lease_path(pid)
    path.parent.mkdir(parents=True, exist_ok=True)
    with store._lock:
        try:
            age = time.time() - path.stat().st_mtime
            owner = path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            age, owner = None, ""
        if age is not None and age < LEASE_TTL_S and owner != _OWNER:
            return False  # another live process holds it
        path.write_text(_OWNER, encoding="utf-8")
        return True


_last_beat: dict[str, float] = {}


def _heartbeat(pid: str, force: bool = False) -> None:
    now = time.monotonic()
    if not force and now - _last_beat.get(pid, 0) < LEASE_TTL_S / 4:
        return
    _last_beat[pid] = now
    try:
        _lease_path(pid).write_text(_OWNER, encoding="utf-8")
    except OSError:
        log.warning("could not refresh the job lease for %s", pid)


def _release(pid: str) -> None:
    _last_beat.pop(pid, None)
    try:
        with store._lock:
            if _lease_path(pid).read_text(encoding="utf-8").strip() == _OWNER:
                _lease_path(pid).unlink()
    except OSError:
        pass


def _submit(pid: str, job_id: str) -> None:
    with _guard:
        if pid in _inflight:
            return
        if not _claim(pid):
            return  # another process is running this project's job
        _inflight.add(pid)
    if INLINE:
        _worker(pid, job_id)
    else:
        _pool.submit(_worker, pid, job_id)


# --------------------------------------------------------------------------- the worker
def _alive(pid: str, job_id: str) -> bool:
    _heartbeat(pid)
    p = store.load_project(pid)
    return bool(p) and (p.get("job") or {}).get("id") == job_id and p["job"]["status"] in ACTIVE


def _worker(pid: str, job_id: str) -> None:
    stop = threading.Event()

    def beat() -> None:  # keeps the lease fresh through a long model call, which blocks the worker itself
        while not stop.wait(LEASE_TTL_S / 4):
            _heartbeat(pid, force=True)

    threading.Thread(target=beat, name=f"orion-lease-{pid[:6]}", daemon=True).start()
    try:
        _run(pid, job_id)
    except Exception as exc:  # noqa: BLE001 - never leave a job "running" because of a bug
        log.exception("War Room job %s crashed", job_id)
        _set(pid, job_id, status="failed", error=f"Unexpected error: {type(exc).__name__}. Your saved work is intact.",
             recoverable=True)
    finally:
        stop.set()
        with _guard:
            _inflight.discard(pid)
        _release(pid)
        # inputs may have changed while we worked: the project's newer job (or a new one) must not be left unstarted
        p = store.load_project(pid)
        job = (p or {}).get("job")
        if job and job["status"] in ACTIVE:
            _submit(pid, job["id"])
        elif job and job["status"] == "stale":
            ensure(pid)


def _sleep(seconds: float, pid: str, job_id: str) -> bool:
    """Wait without blocking a restart or an input change; False if the job was superseded."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not _alive(pid, job_id):
            return False
        time.sleep(min(0.2, max(end - time.monotonic(), 0)))
    return True


def _run(pid: str, job_id: str) -> None:
    from . import jobstages as st

    for stage in STAGES:
        if not _alive(pid, job_id):
            return
        p = store.load_project(pid)
        if st.is_current(p, stage):
            _mark_done(pid, job_id, stage)
            continue
        attempt = (get(pid) or {}).get("attempt", 1)
        while True:
            _set(pid, job_id, status="running", stage=stage, attempt=attempt, error=None, retry_at=None,
                 missing=[], progress=st.LABEL[stage])
            try:
                st.execute(pid, stage)
                _mark_done(pid, job_id, stage)
                break
            except Stale:
                _set(pid, job_id, status="stale")
                return
            except Blocked as b:
                _set(pid, job_id, status="waiting_input", missing=b.missing, error=None, progress=str(b))
                return
            except Fatal as f:
                _set(pid, job_id, status="failed", error=str(f), recoverable=f.recoverable)
                return
            except Transient as t:
                if attempt >= MAX_ATTEMPTS:
                    _set(pid, job_id, status="failed", recoverable=True,
                         error=f"{t} Tried {MAX_ATTEMPTS} times. Your upload, army and corrections are saved; "
                               "retry when the service is back.")
                    return
                wait = min(max(BACKOFF_S[min(attempt - 1, len(BACKOFF_S) - 1)], t.wait_s or 0.0), MAX_WAIT_S)
                _set(pid, job_id, status="retrying", error=str(t), retry_at=f"in {wait:.0f}s",
                     progress=f"{st.LABEL[stage]} (retry {attempt} of {MAX_ATTEMPTS - 1} after: {t})")
                attempt += 1
                if not _sleep(wait, pid, job_id):
                    return
            except ValidationError as v:
                _set(pid, job_id, status="failed", error=f"The inputs for {stage} are not valid: {v.error_count()} problem(s).",
                     recoverable=True)
                return
    p = store.load_project(pid)
    if p and _alive(pid, job_id):
        _set(pid, job_id, status="succeeded", progress="Plan reviewed and approved callouts are ready"
             if (p.get("plan") or {}).get("result", {}).get("status") == "approved" else "Plan finished")


def _mark_done(pid: str, job_id: str, stage: str) -> None:
    with store._lock:
        p = store.load_project(pid)
        if p and (p.get("job") or {}).get("id") == job_id and stage not in p["job"]["completed"]:
            p["job"]["completed"].append(stage)
            p["job"]["updated_at"] = _now()
            store.save_project(p)


Hook = Callable[[], None]
