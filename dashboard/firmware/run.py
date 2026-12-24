"""Entry point to run the Gestell CAN Logger Dashboard server and open the Web UI."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

from app.server import create_app


def _is_port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def _open_browser_when_ready(url: str, delay: float = 0.8) -> None:
    timer = threading.Timer(delay, lambda: webbrowser.open(url))
    timer.daemon = True
    timer.start()


def main() -> int:
    parser = argparse.ArgumentParser(description="Gestell ESP32 CAN Logger Dashboard")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="HTTP port (default: 8765)")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open the browser automatically",
    )
    parser.add_argument(
        "--no-sim",
        action="store_true",
        help="Start disconnected instead of auto-starting the simulated stream",
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        help="Enable Uvicorn auto-reload for development",
    )
    args = parser.parse_args()

    if _is_port_in_use(args.host, args.port):
        print(
            f"Error: {args.host}:{args.port} is already in use. "
            "Stop the existing server first (./stop_dashboard.sh) or pass --port.",
            file=sys.stderr,
        )
        return 1

    url = f"http://{args.host}:{args.port}"
    if not args.no_browser and not os.environ.get("CAN_DASHBOARD_NO_BROWSER"):
        _open_browser_when_ready(url)

    if args.reload:
        app_dir = str(Path(__file__).resolve().parent / "app")
        uvicorn.run(
            "app.server:app",
            host=args.host,
            port=args.port,
            reload=True,
            reload_dirs=[app_dir],
            log_level="info",
        )
    else:
        app = create_app(auto_connect_sim=not args.no_sim)
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
