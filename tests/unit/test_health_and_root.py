"""Unit & API tests for root, ping, and health check endpoints."""

from unittest.mock import MagicMock, patch


def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"message": "Welcome"}


def test_ping_endpoint(client):
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "message": "Backend is reachable"}


def test_m1_root_and_ping(client):
    root_res = client.get("/sgir/v1/m1/")
    assert root_res.status_code == 200
    assert root_res.json() == {"message": "Welcome"}

    ping_res = client.get("/sgir/v1/m1/ping")
    assert ping_res.status_code == 200
    assert ping_res.json()["status"] == "ok"


def test_health_postgres_ok(client):
    response = client.get("/sgir/v1/m1/health/postgres")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["db"] == "PostgreSQL"
    assert data["result"] == 2


def test_health_ping_requires_auth(client):
    res = client.post("/sgir/v1/m1/health/ping", json={"ip": "10.0.0.1"})
    assert res.status_code == 401


def test_health_ping_reachable_and_unreachable(client, admin_headers):
    alive_host = MagicMock(is_alive=True)
    with patch("app.routes.healths.health_routes.ping", return_value=alive_host):
        res = client.post("/sgir/v1/m1/health/ping", json={"ip": "10.0.0.1"}, headers=admin_headers)
        assert res.status_code == 200
        assert res.json() is True

    dead_host = MagicMock(is_alive=False)
    with patch("app.routes.healths.health_routes.ping", return_value=dead_host):
        res = client.post("/sgir/v1/m1/health/ping", json={"ip": "10.0.0.99"}, headers=admin_headers)
        assert res.status_code == 200
        assert res.json() is False


def test_health_ping_exception_returns_false(client, admin_headers):
    with patch("app.routes.healths.health_routes.ping", side_effect=PermissionError("no socket")):
        res = client.post("/sgir/v1/m1/health/ping", json={"ip": "10.0.0.1"}, headers=admin_headers)
        assert res.status_code == 200
        assert res.json() is False
