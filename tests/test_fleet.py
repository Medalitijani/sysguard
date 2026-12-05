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


def test_overview_prefers_latest_agent_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "overview.db")
    monkeypatch.setenv("SYSGUARD_ENROLLMENT_TOKEN", "test-enrollment-secret")
    with TestClient(app) as client:
        enrolled = client.post(
            "/api/agents/enroll",
            headers={"X-Enrollment-Token": "test-enrollment-secret"},
            json={"hostname": "REMOTE-PC", "display_name": "Remote workstation", "agent_version": "1.0.0"},
        )
        token = enrolled.json()["agent_token"]
        snapshot = {
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "hostname": "REMOTE-PC",
            "cpu_percent": 31.0,
            "memory_percent": 52.0,
            "disk_percent": 44.0,
            "os": "Windows",
            "os_release": "11",
        }
        report = client.post(
            "/api/agents/report",
            headers={"Authorization": "Bearer " + token},
            json=snapshot,
        )
        assert report.status_code == 200

        overview = client.get("/api/overview")
        assert overview.status_code == 200
        assert overview.json()["snapshot"]["hostname"] == "REMOTE-PC"
        assert overview.json()["snapshot"]["cpu_percent"] == 31.0
        assert overview.json()["history"][-1]["cpu_percent"] == 31.0


def test_agent_report_rejects_out_of_range_metrics(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "validation.db")
    monkeypatch.setenv("SYSGUARD_ENROLLMENT_TOKEN", "test-enrollment-secret")
    with TestClient(app) as client:
        enrolled = client.post(
            "/api/agents/enroll",
            headers={"X-Enrollment-Token": "test-enrollment-secret"},
            json={"hostname": "PC-VALIDATION"},
        )
        token = enrolled.json()["agent_token"]
        invalid_snapshot = {
            "hostname": "PC-VALIDATION",
            "cpu_percent": 140,
            "memory_percent": 40,
            "disk_percent": 50,
        }
        response = client.post(
            "/api/agents/report",
            headers={"Authorization": "Bearer " + token},
            json=invalid_snapshot,
        )
        assert response.status_code == 422


def test_agent_becomes_offline_after_heartbeat_timeout(tmp_path, monkeypatch):
    from datetime import timedelta

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "offline.db")
    monkeypatch.setenv("SYSGUARD_ENROLLMENT_TOKEN", "test-enrollment-secret")
    with TestClient(app) as client:
        enrolled = client.post(
            "/api/agents/enroll",
            headers={"X-Enrollment-Token": "test-enrollment-secret"},
            json={"hostname": "PC-OFFLINE"},
        )
        token = enrolled.json()["agent_token"]
        snapshot = {
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "hostname": "PC-OFFLINE",
            "cpu_percent": 10,
            "memory_percent": 20,
            "disk_percent": 30,
        }
        accepted = client.post(
            "/api/agents/report",
            headers={"Authorization": "Bearer " + token},
            json=snapshot,
        )
        assert accepted.status_code == 200
        with database.session() as conn:
            old_seen = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
            conn.execute("UPDATE agents SET last_seen=? WHERE hostname=?", (old_seen, "PC-OFFLINE"))

        systems = client.get("/api/systems")
        assert systems.status_code == 200
        assert systems.json()[0]["status"] == "offline"


def test_offline_alert_opens_and_resolves_after_heartbeat_returns(tmp_path, monkeypatch):
    from datetime import timedelta

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "offline-alert.db")
    monkeypatch.setenv("SYSGUARD_ENROLLMENT_TOKEN", "test-enrollment-secret")
    with TestClient(app) as client:
        enrolled = client.post(
            "/api/agents/enroll",
            headers={"X-Enrollment-Token": "test-enrollment-secret"},
            json={"hostname": "PC-RECOVERY", "display_name": "Recovery PC"},
        )
        token = enrolled.json()["agent_token"]
        snapshot = {
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "cpu_percent": 15,
            "memory_percent": 25,
            "disk_percent": 35,
            "network_check": {"reachable": True, "target": "1.1.1.1"},
            "stopped_services": [],
        }
        assert client.post(
            "/api/agents/report",
            headers={"Authorization": "Bearer " + token},
            json=snapshot,
        ).status_code == 200

        with database.session() as conn:
            old_seen = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
            conn.execute("UPDATE agents SET last_seen=? WHERE hostname=?", (old_seen, "PC-RECOVERY"))

        client.get("/api/systems")
        alerts = client.get("/api/alerts").json()
        offline = next(a for a in alerts if "Agent offline" in a["title"])
        assert offline["status"] == "open"

        assert client.post(
            "/api/agents/report",
            headers={"Authorization": "Bearer " + token},
            json=snapshot,
        ).status_code == 200
        client.get("/api/systems")
        alerts = client.get("/api/alerts").json()
        recovered = next(a for a in alerts if a["id"] == offline["id"])
        assert recovered["status"] == "resolved"
        assert recovered["resolved_at"]


def test_disabling_agent_revokes_token_and_preserves_registration(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "revocation.db")
    monkeypatch.setenv("SYSGUARD_ENROLLMENT_TOKEN", "test-enrollment-secret")
    with TestClient(app) as client:
        enrolled = client.post(
            "/api/agents/enroll",
            headers={"X-Enrollment-Token": "test-enrollment-secret"},
            json={"hostname": "PC-REVOKE"},
        )
        token = enrolled.json()["agent_token"]
        disabled = client.post(f"/api/agents/{enrolled.json()['agent_id']}/disable")
        assert disabled.status_code == 200
        rejected = client.post(
            "/api/agents/report",
            headers={"Authorization": "Bearer " + token},
            json={"cpu_percent": 10, "memory_percent": 20, "disk_percent": 30},
        )
        assert rejected.status_code == 401
        systems = client.get("/api/systems").json()
        assert systems[0]["status"] == "disabled"


def test_per_agent_thresholds_trigger_and_resolve_alerts(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "thresholds.db")
    monkeypatch.setenv("SYSGUARD_ENROLLMENT_TOKEN", "test-enrollment-secret")
    with TestClient(app) as client:
        enrolled = client.post(
            "/api/agents/enroll",
            headers={"X-Enrollment-Token": "test-enrollment-secret"},
            json={"hostname": "PC-THRESHOLD"},
        )
        agent_id = enrolled.json()["agent_id"]
        token = enrolled.json()["agent_token"]
        configured = client.patch(
            f"/api/agents/{agent_id}/thresholds",
            json={"cpu": 80, "memory": 85},
        )
        assert configured.status_code == 200
        assert configured.json()["thresholds"]["cpu"] == 80

        snapshot = {
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "cpu_percent": 82,
            "memory_percent": 30,
            "disk_percent": 40,
            "network_check": {"reachable": True},
            "stopped_services": [],
        }
        assert client.post(
            "/api/agents/report",
            headers={"Authorization": "Bearer " + token},
            json=snapshot,
        ).status_code == 200
        alerts = client.get("/api/alerts").json()
        cpu_alert = next(a for a in alerts if "High CPU usage" in a["title"])
        assert cpu_alert["status"] == "open"

        snapshot["cpu_percent"] = 20
        snapshot["collected_at"] = datetime.now(timezone.utc).isoformat()
        client.post("/api/agents/report", headers={"Authorization": "Bearer " + token}, json=snapshot)
        alerts = client.get("/api/alerts").json()
        resolved = next(a for a in alerts if a["id"] == cpu_alert["id"])
        assert resolved["status"] == "resolved"


def test_per_agent_thresholds_reject_invalid_values(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bad-thresholds.db")
    monkeypatch.setenv("SYSGUARD_ENROLLMENT_TOKEN", "test-enrollment-secret")
    with TestClient(app) as client:
        enrolled = client.post(
            "/api/agents/enroll",
            headers={"X-Enrollment-Token": "test-enrollment-secret"},
            json={"hostname": "PC-BAD-THRESHOLD"},
        )
        response = client.patch(
            f"/api/agents/{enrolled.json()['agent_id']}/thresholds",
            json={"cpu": 150},
        )
        assert response.status_code == 422


def test_agent_report_handles_optional_malformed_diagnostics_safely(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "optional-fields.db")
    monkeypatch.setenv("SYSGUARD_ENROLLMENT_TOKEN", "test-enrollment-secret")
    with TestClient(app) as client:
        enrolled = client.post(
            "/api/agents/enroll",
            headers={"X-Enrollment-Token": "test-enrollment-secret"},
            json={"hostname": "PC-OPTIONAL"},
        )
        response = client.post(
            "/api/agents/report",
            headers={"Authorization": "Bearer " + enrolled.json()["agent_token"]},
            json={
                "cpu_percent": 15,
                "memory_percent": 25,
                "disk_percent": 35,
                "os": None,
                "os_release": None,
                "network_check": "unexpected",
                "dns_check": None,
                "stopped_services": [None, "invalid"],
            },
        )
        assert response.status_code == 200
        system = client.get("/api/systems").json()[0]
        assert system["platform"].strip() == "Unknown"
