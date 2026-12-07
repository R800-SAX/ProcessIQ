def test_health_live(client):
    resp = client.get("/api/v1/health/live")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["data"]["status"] == "ok"
    assert "X-Request-ID" in resp.headers


def test_health_ready(client):
    resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["data"]["status"] == "ready"
    assert body["data"]["dependencies"]["database"] == "ok"


def test_landing_page(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"ProcessIQ" in resp.data


def test_404_returns_json_error(client):
    resp = client.get("/api/v1/nonexistent-endpoint")
    assert resp.status_code == 404
    body = resp.get_json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["request_id"]
