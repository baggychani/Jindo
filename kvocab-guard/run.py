"""Bootstrap a checkout on the first run and start the desktop application."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main() -> None:
    if not PYTHON.exists():
        subprocess.run([sys.executable, "-m", "venv", str(ROOT / ".venv")], check=True)
        subprocess.run([str(PYTHON), "-m", "pip", "install", "-e", "."], cwd=ROOT, check=True)
    try:
        raise SystemExit(subprocess.call(
            [str(PYTHON), "-m", "kvocab_desktop.app", *sys.argv[1:]],
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
            cwd=ROOT,
        ))
    except KeyboardInterrupt:
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
