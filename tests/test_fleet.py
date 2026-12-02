from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import database
from app.main import app


def test_agent_enrollment_and_report(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "fleet.db")
    monkeypatch.setenv("SYSGUARD_ENROLLMENT_TOKEN", "test-enrollment-secret")
    with TestClient(app) as client:
        denied = client.post("/api/agents/enroll", json={"hostname": "PC-01"})
        assert denied.status_code == 401

        enrolled = client.post(
            "/api/agents/enroll",
            headers={"X-Enrollment-Token": "test-enrollment-secret"},
            json={"hostname": "PC-01", "display_name": "Office PC 01", "agent_version": "1.0.0"},
        )
        assert enrolled.status_code == 200
        credentials = enrolled.json()
        assert credentials["agent_id"]
        assert credentials["agent_token"]

        snapshot = {
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "hostname": "PC-01",
            "os": "Windows",
            "os_release": "11",
            "platform": "Windows 11",
            "cpu_percent": 23.0,
            "memory_percent": 48.0,
            "disk_percent": 61.0,
            "network_check": {"target": "1.1.1.1", "reachable": True, "latency_ms": 22.0},
            "network_interfaces": [],
            "stopped_services": [],
        }
        rejected = client.post("/api/agents/report", json=snapshot)
        assert rejected.status_code == 401

        accepted = client.post(
            "/api/agents/report",
            headers={"Authorization": "Bearer " + credentials["agent_token"]},
            json=snapshot,
        )
        assert accepted.status_code == 200
        assert accepted.json()["accepted"] is True

        systems = client.get("/api/systems")
        assert systems.status_code == 200
        assert len(systems.json()) == 1
        assert systems.json()[0]["hostname"] == "PC-01"
        assert systems.json()[0]["display_name"] == "Office PC 01"
        assert systems.json()[0]["status"] == "online"
        assert systems.json()[0]["cpu_percent"] == 23.0
