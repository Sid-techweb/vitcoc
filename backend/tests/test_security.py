"""Security middleware: body caps and response headers."""
from fastapi.testclient import TestClient

from backend.main import app
from backend.security import MAX_JSON_BYTES, MAX_UPLOAD_BYTES

client = TestClient(app)


def test_security_headers_on_api_response():
    res = client.get("/api/health")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in res.headers["content-security-policy"]
    assert res.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_docs_pages_skip_csp_but_keep_other_headers():
    res = client.get("/docs")
    assert "content-security-policy" not in res.headers
    assert res.headers["x-content-type-options"] == "nosniff"


def test_oversized_json_is_413():
    res = client.post("/api/battle/plan", content=b"x" * (MAX_JSON_BYTES + 1),
                      headers={"content-type": "application/json"})
    assert res.status_code == 413


def test_oversized_upload_is_413_before_reading():
    res = client.post("/api/scout/scan", content=b"x" * (MAX_UPLOAD_BYTES + 1),
                      headers={"content-type": "multipart/form-data; boundary=x"})
    assert res.status_code == 413


def test_small_requests_still_pass():
    assert client.get("/api/health").status_code == 200
    assert client.post("/api/battle/plan", json={}).status_code == 422

def test_spa_paths_get_csp_even_when_their_name_starts_with_docs():
    assert "frame-ancestors 'none'" in client.get("/docs-example").headers["content-security-policy"]


def test_browser_writes_are_same_site_only():
    foreign = client.post("/api/battle/plan", headers={"sec-fetch-site": "cross-site"}, json={})
    assert foreign.status_code == 403
    assert foreign.headers["x-content-type-options"] == "nosniff"
    local = client.post("/api/battle/plan", headers={"sec-fetch-site": "same-origin"}, json={})
    assert local.status_code == 422


def test_streamed_limit_returns_consistent_error(monkeypatch):
    from backend import security

    monkeypatch.setattr(security, "MAX_JSON_BYTES", 4)
    response = client.post("/api/battle/plan", content=iter([b"123", b"45"]),
                           headers={"content-type": "application/json"})
    assert response.status_code == 413
    assert response.json() == {"detail": "Request body is too large."}
    assert response.headers["x-frame-options"] == "DENY"
