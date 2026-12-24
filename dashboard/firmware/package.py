"""Build a standalone zero-install executable for team/client delivery using PyInstaller."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    dashboard_dir = Path(__file__).resolve().parent
    sep = ";" if os.name == "nt" else ":"
    static_src = dashboard_dir / "app" / "static"
    entry = dashboard_dir / "run.py"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "gestell-can-dashboard",
        "--add-data",
        f"{static_src}{sep}app/static",
        "--distpath",
        str(dashboard_dir / "dist"),
        "--workpath",
        str(dashboard_dir / "build"),
        "--specpath",
        str(dashboard_dir / "build"),
        str(entry),
    ]
    print("Running:", " ".join(cmd))
    return subprocess.call(cmd, cwd=dashboard_dir)


if __name__ == "__main__":
    raise SystemExit(main())
