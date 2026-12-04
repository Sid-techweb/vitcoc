import pytest


@pytest.fixture(autouse=True)
def _no_background_jobs(monkeypatch):
    """Existing project tests drive the steps by hand; the automatic War Room job is tested in test_jobs.py."""
    monkeypatch.setenv("ORION_JOBS_AUTO", "0")
