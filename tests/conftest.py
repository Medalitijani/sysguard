from datetime import datetime, timezone

import pytest


@pytest.fixture(autouse=True)
def deterministic_local_collector(monkeypatch):
    """Keep API tests independent of the runner's real network and Windows services."""
    collected_at = datetime.now(timezone.utc).isoformat()

    def sample_snapshot():
        return {
            "collected_at": collected_at,
            "hostname": "TEST-HUB",
            "platform": "Test platform",
            "os": "TestOS",
            "os_release": "1.0",
            "architecture": "x64",
            "processor": "Test CPU",
            "cpu_percent": 10.0,
            "cpu_cores": 2,
            "cpu_threads": 2,
            "memory_total_gb": 4.0,
            "memory_used_gb": 1.0,
            "memory_percent": 25.0,
            "disk_total_gb": 100.0,
            "disk_used_gb": 30.0,
            "disk_percent": 30.0,
            "uptime_seconds": 3600,
            "boot_time": collected_at,
            "network_interfaces": [],
            "network_io": {},
            "network_check": {"target": "1.1.1.1", "reachable": True, "latency_ms": 10.0, "packet_loss_percent": 0.0},
            "default_gateway": "192.168.1.1",
            "dns_check": {"hostname": "example.com", "resolved": True, "latency_ms": 5.0},
            "stopped_services": [],
        }

    monkeypatch.setattr("app.main.collect_snapshot", sample_snapshot)
