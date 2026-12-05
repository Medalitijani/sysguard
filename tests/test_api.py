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


def test_monitoring_history_csv_export(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "export.db")
    with TestClient(app) as client:
        response = client.get("/api/export/snapshots.csv")
        assert response.status_code == 200
        assert "text/csv" in response.headers["content-type"]
        assert "hostname,cpu_percent" in response.text


def test_alert_migration_preserves_acknowledged_state(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "migration.db")
    with database.session() as conn:
        conn.execute("""
            CREATE TABLE alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                severity TEXT NOT NULL,
                title TEXT NOT NULL,
                details TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                acknowledged INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.execute(
            "INSERT INTO alerts(created_at,severity,title,details,fingerprint,acknowledged) VALUES(?,?,?,?,?,1)",
            ("2026-01-01T00:00:00+00:00", "warning", "Old alert", "Previously acknowledged", "old-alert"),
        )
    database.initialize()
    alerts = database.list_alerts()
    assert alerts[0]["status"] == "acknowledged"


def test_history_retention_prunes_old_snapshots_and_resolved_alerts(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "retention.db")
    database.initialize()
    old = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
    recent = datetime.now(timezone.utc).isoformat()
    with database.session() as conn:
        conn.execute(
            "INSERT INTO snapshots(collected_at,hostname,cpu_percent,memory_percent,disk_percent,payload) VALUES(?,?,?,?,?,?)",
            (old, "OLD-PC", 10, 20, 30, "{}"),
        )
        conn.execute(
            "INSERT INTO snapshots(collected_at,hostname,cpu_percent,memory_percent,disk_percent,payload) VALUES(?,?,?,?,?,?)",
            (recent, "NEW-PC", 10, 20, 30, "{}"),
        )
        conn.execute(
            "INSERT INTO alerts(created_at,severity,title,details,fingerprint,status,resolved_at) VALUES(?,?,?,?,?,?,?)",
            (old, "warning", "Old resolved", "Old", "old-resolved", "resolved", old),
        )
        conn.execute(
            "INSERT INTO alerts(created_at,severity,title,details,fingerprint,status) VALUES(?,?,?,?,?,'open')",
            (old, "critical", "Old active", "Keep active", "old-active"),
        )
    result = database.prune_history(180)
    assert result["snapshots_deleted"] == 1
    assert result["alerts_deleted"] == 1
    with database.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM alerts WHERE status='open'").fetchone()[0] == 1
