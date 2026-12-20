"""F1 / F3 / F2：HTTP 接口层（不触发后台生成任务的轻量用例）"""

from fastapi.testclient import TestClient

import web.app as webapp


def _client(home, headers=None):
    webapp.creator = None
    client = TestClient(webapp.app, base_url="http://127.0.0.1:8000")
    client.headers.update({"X-Gaojiang-Client": "pytest"})
    if headers:
        client.headers.update(headers)
    return client


def test_index_contains_wizard_and_status(home):
    with _client(home) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "配置向导" in page.text

        status = client.get("/api/status").json()
        assert status["ok"] is True
        assert status["configured"] is False
        assert status["license"]["licensed"] is False
        assert status["license"]["machine"]
        assert status["trial"]["valid"] is True
        assert status["trial"]["remaining_chapters"] == 3
    webapp.creator = None


def test_config_endpoint_rejects_bad_key(home):
    with _client(home) as client:
        response = client.post("/api/config", json={"api_key": "bad-key", "mock": True})
        assert response.status_code == 401
        assert response.json()["code"] == "INVALID_API_KEY"
        assert "Key" in response.json()["message"]

        response = client.post(
            "/api/config", json={"api_key": "sk-" + "d" * 32, "mock": True}
        )
        assert response.status_code == 200
        assert response.json()["configured"] is True
        assert client.get("/api/status").json()["configured"] is True
    webapp.creator = None


def test_license_endpoint_roundtrip(home):
    from conftest import make_license

    token = make_license(home, machine="1111-2222-3333-4444")
    with _client(home) as client:
        # 机器码不匹配 -> 400 MACHINE_MISMATCH
        response = client.post("/api/license", json={"license": token})
        assert response.status_code == 400
        assert response.json()["code"] == "MACHINE_MISMATCH"

        good = make_license(home)
        response = client.post("/api/license", json={"license": good})
        assert response.status_code == 200
        assert response.json()["license"]["licensed"] is True

        assert client.delete("/api/license").json()["license"]["licensed"] is False
    webapp.creator = None


def test_diagnostics_and_projects(home):
    with _client(home) as client:
        diag = client.get("/api/diagnostics").json()
        assert diag["ok"] is True
        assert "events" in diag
        assert client.get("/api/projects").json() == {"projects": []}
    webapp.creator = None
