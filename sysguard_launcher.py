"""Windows desktop entry point for the bundled SysGuard local hub."""
from __future__ import annotations

import json
import os
import threading
import time
import webbrowser
from urllib.request import urlopen

import uvicorn

from app.main import app


def _open_dashboard(url: str) -> None:
    for _ in range(50):
        try:
            with urlopen(url + "/api/health", timeout=0.5) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if payload.get("service") == "SysGuard":
                webbrowser.open(url, new=2)
                return
        except Exception:
            time.sleep(0.5)
    print("SysGuard did not become ready. Check the startup messages and port configuration.")


def main() -> None:
    host = os.getenv("SYSGUARD_BIND_HOST", "127.0.0.1")
    port = int(os.getenv("SYSGUARD_PORT", "8765"))
    url = f"http://127.0.0.1:{port}"
    print("=" * 58)
    print(" SysGuard — Windows Infrastructure Monitor")
    print("=" * 58)
    print(f" Dashboard: {url}")
    print(f" Bind host: {host}")
    print(" Data:      %LOCALAPPDATA%\\SysGuard\\data")
    print(" Keep this window open while using SysGuard.")
    print(" Press Ctrl+C to stop the local monitoring hub.")
    print("=" * 58)
    threading.Thread(target=_open_dashboard, args=(url,), daemon=True).start()
    try:
        uvicorn.run(app, host=host, port=port, log_level="info")
    except OSError as exc:
        print(f"Could not bind SysGuard to {host}:{port}: {exc}")
        print("If the port is already in use, set SYSGUARD_PORT to another port and restart.")
        input("Press Enter to close this window...")


if __name__ == "__main__":
    main()
