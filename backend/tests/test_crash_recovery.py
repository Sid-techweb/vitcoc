"""A real backend process is killed in the middle of a job; a new process picks the same job up from the last safe stage.

Uses the real detector on the real TH13 screenshot fixture, so it is skipped when the weights are not installed.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHOT = ROOT / "backend" / "scout" / "fixtures" / "th13_enemy_base.jpg"
pytestmark = pytest.mark.skipif(
    not any((ROOT / "backend" / "scout").rglob("best.pt")) and not os.environ.get("ORION_WEIGHTS"),
    reason="detector weights are not installed",
)

ARMY = {"name": "Crash test", "town_hall": 9, "buildings": {"barracks": 11, "dark_barracks": 6, "spell_factory": 4, "laboratory": 7,
        "camp_levels": [7, 7, 7, 7]}, "troops": [{"id": "dragon", "count": 4, "level": 3}],
        "spells": [{"id": "rage-spell", "count": 2, "level": 3}], "heroes": {"barbarian-king": 20}}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(port, method, path, body=None, files=None):
    url = f"http://127.0.0.1:{port}{path}"
    if files:
        import uuid

        b = uuid.uuid4().hex
        parts = [f'--{b}\r\nContent-Disposition: form-data; name="kind"\r\n\r\nattack\r\n'.encode(),
                 f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode(),
                 files, f"\r\n--{b}--\r\n".encode()]
        req = urllib.request.Request(url, b"".join(parts), method=method, headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    else:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310 (fixed local http URL)
        return json.loads(r.read() or b"{}")


def start(port, data_dir, **env):
    e = {**os.environ, "ORION_DATA_DIR": str(data_dir), "BATTLE_RATE_LIMIT": "0", **env}
    e.pop("GROQ_API_KEY", None) if "GROQ_API_KEY" not in env else None
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--port", str(port)], cwd=ROOT, env=e,  # noqa: S603
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(240):
        try:
            call(port, "GET", "/api/health")
            return proc
        except Exception:  # noqa: BLE001
            if proc.poll() is not None:
                raise RuntimeError("server exited during startup") from None
            time.sleep(0.5)
    proc.kill()
    raise RuntimeError("server did not start")


def wait_job(port, pid, want, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        j = call(port, "GET", f"/api/projects/{pid}/job")["job"]
        if j and j["status"] in want:
            return j
        time.sleep(0.5)
    raise AssertionError(f"job never reached {want}: {j}")


@pytest.mark.slow
def test_killed_backend_resumes_the_same_job(tmp_path):
    port = free_port()
    a = start(port, tmp_path, LLM_MODEL="x", ORION_JOB_BACKOFF_S="300,300,300", BATTLE_FIXTURE_MODE="0")
    try:
        pid = call(port, "POST", "/api/projects", files=SHOT.read_bytes())["id"]
        call(port, "PUT", f"/api/projects/{pid}/army", {"army": ARMY})
        call(port, "PUT", f"/api/projects/{pid}/enemy-town-hall", {"town_hall": 13})
        # no model key: the plan stage keeps failing and waits to retry, after detect, map and strategy finished
        j = wait_job(port, pid, {"retrying", "failed"})
        assert j["status"] == "retrying" and j["completed"] == ["detect", "map", "strategy"], j
        scan_id = call(port, "GET", f"/api/projects/{pid}/detect")["scan_id"]
    finally:
        a.kill()  # the process dies mid-job
        a.wait()
    port2 = free_port()
    b = start(port2, tmp_path, LLM_MODEL="x", ORION_JOB_BACKOFF_S="1,1,1", BATTLE_FIXTURE_MODE="1")  # the model is back
    try:
        j2 = wait_job(port2, pid, {"succeeded", "failed"})
        assert j2["id"] == j["id"], "a new job was started instead of resuming the old one"
        assert j2["status"] == "succeeded", j2
        assert call(port2, "GET", f"/api/projects/{pid}/detect")["scan_id"] == scan_id  # detection was not redone
        assert call(port2, "GET", f"/api/projects/{pid}/plan")  # and the plan exists
    finally:
        b.kill()
        b.wait()
