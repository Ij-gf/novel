"""S-2：本机绑定 + 写操作自定义头 + CORS 收紧"""

from fastapi.testclient import TestClient

import web.app as webapp


def _client(home, headers=None):
    webapp.creator = None
    client = TestClient(webapp.app, base_url="http://127.0.0.1:8000")
    if headers:
        client.headers.update(headers)
    return client


def test_write_requires_client_header(home):
    with _client(home) as client:
        response = client.post("/api/config", json={"mock": True})
        assert response.status_code == 403
        assert response.json()["code"] == "MISSING_CLIENT_HEADER"
    webapp.creator = None


def test_forged_origin_rejected(home):
    headers = {"X-Gaojiang-Client": "pytest", "Origin": "http://evil.example.com"}
    with _client(home, headers) as client:
        response = client.post("/api/config", json={"mock": True})
        assert response.status_code == 403
        assert response.json()["code"] == "FORBIDDEN_ORIGIN"

        response = client.get("/api/status")
        assert response.status_code == 403
    webapp.creator = None


def test_local_origin_allowed_and_cors_scoped(home):
    headers = {
        "X-Gaojiang-Client": "pytest",
        "Origin": "http://127.0.0.1:8000",
    }
    with _client(home, headers) as client:
        response = client.post("/api/config", json={"mock": True})
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:8000"

        # 端口不匹配的「本机来源」也拒绝
        bad = client.get("/api/status", headers={**headers, "Origin": "http://127.0.0.1:9999"})
        assert bad.status_code == 403
    webapp.creator = None


def test_cors_preflight_only_local(home):
    with _client(home) as client:
        ok = client.options(
            "/api/config",
            headers={
                "Origin": "http://localhost:8000",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert ok.status_code == 204
        assert ok.headers["access-control-allow-origin"] == "http://localhost:8000"

        bad = client.options(
            "/api/config",
            headers={
                "Origin": "http://evil.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert bad.status_code == 403
    webapp.creator = None


def test_favicon_not_404(home):
    with _client(home) as client:
        response = client.get("/favicon.ico")
        assert response.status_code == 200
        assert "svg" in response.headers.get("content-type", "")
    webapp.creator = None


def test_read_only_requests_allowed_without_header(home):
    with _client(home) as client:
        assert client.get("/api/status").status_code == 200
        assert client.get("/").status_code == 200
    webapp.creator = None
