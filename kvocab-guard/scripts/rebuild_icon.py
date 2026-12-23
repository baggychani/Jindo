#!/usr/bin/env python3
"""Sync the approved Jindo PNG and multi-size ICO without cropping or repositioning."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "src" / "kvocab_desktop" / "assets"
UI = ROOT / "kvocab-ui"
ICONS = UI / "src-tauri" / "icons"


def rebuild() -> None:
    cli = UI / "node_modules" / ".bin" / ("tauri.cmd" if os.name == "nt" else "tauri")
    # Keep the desktop variants. Tauri also generates unused Android and iOS trees.
    with tempfile.TemporaryDirectory() as temp:
        subprocess.run(
            [cli, "icon", ASSETS / "app_icon.png", "--output", temp], cwd=UI, check=True
        )
        for icon in Path(temp).iterdir():
            if icon.suffix in {".png", ".icns"}:
                shutil.copyfile(icon, ICONS / icon.name)
    for target in (ICONS / "icon.ico", ASSETS / "setup_icon.ico"):
        shutil.copyfile(ASSETS / "app_icon.ico", target)


if __name__ == "__main__":
    rebuild()
