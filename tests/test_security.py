from fastapi.testclient import TestClient


def test_dashboard_api_requires_login(client):
    anonymous = TestClient(client.app)
    assert anonymous.get("/api/health").status_code == 200
    assert anonymous.get("/api/overview").status_code == 401
    assert anonymous.get("/api/collectors/token").status_code == 401
    assert anonymous.put("/api/zabbix", json={"url": "", "token": None}).status_code == 401
    assert anonymous.post("/api/devices/sync-all").status_code == 401
    session = anonymous.get("/api/session").json()
    assert session["authenticated"] is False


def test_login_rejects_wrong_token(client):
    anonymous = TestClient(client.app)
    denied = anonymous.post("/api/login", json={"token": "wrong-token"})
    assert denied.status_code == 401
    accepted = anonymous.post("/api/login", json={"token": "test-dashboard-token"})
    assert accepted.status_code == 200
    assert anonymous.get("/api/overview").status_code == 200
    token = anonymous.get("/api/collectors/token")
    assert token.status_code == 200
    assert token.json()["token"] == "test-collector-token"


def test_collector_report_still_uses_collector_token(client):
    anonymous = TestClient(client.app)
    report = {"collector_id": "factory-line-1", "devices": []}
    denied = anonymous.post("/api/collector/report", json=report)
    assert denied.status_code == 401
    accepted = anonymous.post(
        "/api/collector/report",
        json=report,
        headers={"Authorization": "Bearer test-collector-token"},
    )
    assert accepted.status_code == 200


def test_static_fallback_blocks_path_traversal(client):
    anonymous = TestClient(client.app)
    for path in ("/../../etc/passwd", "/..%2f..%2fetc/passwd", "/%2e%2e/%2e%2e/etc/passwd"):
        response = anonymous.get(path)
        assert response.status_code in {200, 404}
        assert "root:x:" not in response.text
        assert "daemon:" not in response.text
