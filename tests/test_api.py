from fastapi.testclient import TestClient
from app import database
from app.main import app


def test_health_endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "sysguard.db")
    with TestClient(app) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


def test_dashboard_is_served(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "sysguard.db")
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "SysGuard" in response.text


def test_history_endpoint_shape(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "sysguard.db")
    with TestClient(app) as client:
        response = client.get("/api/history?limit=5")
        assert response.status_code == 200
        assert isinstance(response.json(), list)
