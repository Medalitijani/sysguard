"""Windows desktop entry point for the bundled SysGuard local hub."""
from __future__ import annotations

import os
import threading
import webbrowser

import uvicorn

from app.main import app


def _open_dashboard() -> None:
    webbrowser.open(f"http://127.0.0.1:{os.getenv('SYSGUARD_PORT', '8765')}", new=2)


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
    threading.Timer(1.5, _open_dashboard).start()
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
