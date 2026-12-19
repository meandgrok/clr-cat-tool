#!/usr/bin/env python3
"""CLR Cat → The Deck Host (companion window, stays above the desktop)"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROD = Path(__file__).resolve().parent
CLR_SYS = PROD / "clr_sys"
# Inside the ROM collection the desk window host lives three folders up,
# beside the ROM category folders.
DECK_HOST_PY = PROD.parents[2] / "Maker_CC" / "ROM_DECK" / "shell" / "deck_host.py"

PORT = os.environ.get("CLR_PORT", "43175")
URL = os.environ.get("CLR_URL", f"http://127.0.0.1:{PORT}/")
HEALTH = os.environ.get("CLR_HEALTH", f"http://127.0.0.1:{PORT}/api/health")


def main() -> int:
    if not (CLR_SYS / "server.py").is_file():
        print(f"server missing: {CLR_SYS}", file=sys.stderr)
        return 1
    if not DECK_HOST_PY.is_file():
        print(f"Deck Host not found: {DECK_HOST_PY}", file=sys.stderr)
        return 1

    width = os.environ.get("CLR_WIDTH", "380")
    height = os.environ.get("CLR_HEIGHT", "640")
    cmd = [
        sys.executable,
        str(DECK_HOST_PY),
        "--title",
        "CLR Cat",
        "--profile",
        "companion",
        "--on-top",
        "--width",
        str(width),
        "--height",
        str(height),
        "--min-width",
        "300",
        "--min-height",
        "480",
        "--url",
        URL,
        "--health",
        HEALTH,
        "--health-timeout",
        "20",
        "--spawn",
        f"{sys.executable} server.py",
        "--spawn-cwd",
        str(CLR_SYS),
    ]
    print("CLR Cat · CO.DCC-002-CLR · Deck Host")
    print(f"  url: {URL}")
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
