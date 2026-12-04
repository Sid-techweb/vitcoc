"""A job runs in one process only, and the store survives writers in several processes (several uvicorn workers or replicas
sharing one data directory)."""
import subprocess
import sys
import time
from pathlib import Path

from backend.projects import jobs, store

ROOT = Path(__file__).resolve().parents[3]
PID = "a" * 32

CHILD = """
import sys, time
from backend.projects import store, jobs
store.ROOT = __import__('pathlib').Path(sys.argv[1])
jobs.LEASE_TTL_S = float(sys.argv[2])
print('claimed' if jobs._claim(sys.argv[3]) else 'refused', flush=True)
time.sleep(float(sys.argv[4]))
"""


def _child(tmp, ttl, hold):
    return subprocess.Popen([sys.executable, "-c", CHILD, str(tmp), str(ttl), PID, str(hold)], cwd=ROOT,  # noqa: S603
                            stdout=subprocess.PIPE, text=True)


def test_only_one_process_can_hold_a_projects_job(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "ROOT", tmp_path)
    monkeypatch.setattr(jobs, "LEASE_TTL_S", 1.0)
    a = _child(tmp_path, 1.0, 3)
    assert a.stdout.readline().strip() == "claimed"
    assert jobs._claim(PID) is False  # a live lease in another process: this one must not run the job
    time.sleep(1.2)  # the first process stops refreshing (it is sleeping, as a dead worker would): the lease expires
    assert jobs._claim(PID) is True  # and the job can be taken over
    jobs._release(PID)
    assert not (store.project_dir(PID) / "job.lease").exists()
    a.wait(timeout=10)


def test_store_lock_serialises_processes(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "ROOT", tmp_path)
    code = ("import sys, time, pathlib\nfrom backend.projects import store\nstore.ROOT = pathlib.Path(sys.argv[1])\n"
            "with store._lock:\n    print('held', flush=True)\n    time.sleep(1.5)\n")
    p = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], cwd=ROOT, stdout=subprocess.PIPE, text=True)  # noqa: S603
    assert p.stdout.readline().strip() == "held"
    t0 = time.monotonic()
    with store._lock:  # blocks until the other process lets go
        waited = time.monotonic() - t0
    assert waited >= 0.8
    p.wait(timeout=10)
