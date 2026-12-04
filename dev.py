#!/usr/bin/env python3
"""Launch the backend (uvicorn) and frontend (vite) together.

Usage::

    pip install -r backend/requirements.txt
    cd frontend && npm install && cd ..
    python dev.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def npm_command() -> str:
    if os.name == "nt":
        return shutil.which("npm.cmd") or "npm.cmd"
    return shutil.which("npm") or "npm"


def main() -> int:
    if not (FRONTEND / "node_modules").is_dir():
        print(
            "Frontend dependencies are missing. Run: cd frontend && npm install",
            file=sys.stderr,
        )
        return 1

    processes: list[subprocess.Popen[bytes]] = []
    try:
        print("Starting backend on http://localhost:8000 ...", flush=True)
        processes.append(
            subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"],
                cwd=BACKEND,
            )
        )
        print("Starting frontend on http://localhost:5173 ...", flush=True)
        processes.append(subprocess.Popen([npm_command(), "run", "dev"], cwd=FRONTEND))
        print("Press Ctrl+C to stop both.", flush=True)
        for process in processes:
            process.wait()
    except KeyboardInterrupt:
        print("\nStopping ...", flush=True)
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
