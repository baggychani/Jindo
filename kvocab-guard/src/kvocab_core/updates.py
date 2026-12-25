"""Background release checks and verified Windows update handoff."""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from kvocab_core import releases
from kvocab_core.runtime_paths import is_frozen


@contextmanager
def _system_dll_path():
    # Don't make the independent one-file helper load the sidecar's DLLs.
    if sys.platform != "win32" or not is_frozen():
        yield
        return
    set_directory = ctypes.windll.kernel32.SetDllDirectoryW
    set_directory(None)
    try:
        yield
    finally:
        set_directory(sys._MEIPASS)


def _prune_downloads() -> None:
    # Only clean old, marked staging directories. Never recursively remove
    # unknown files or follow symlinks from the temp folder.
    cutoff = time.time() - 24 * 3600
    for folder in Path(tempfile.gettempdir()).resolve().glob("KVocabGuard-update-*"):
        try:
            marker = folder / ".kvocab-update"
            if folder.resolve() != folder or not marker.is_file() or marker.stat().st_mtime > cutoff:
                continue
            for entry in folder.iterdir():
                if entry.name.startswith(".kvocab-") and entry.resolve() == entry and entry.is_dir():
                    (entry / "download.part").unlink(missing_ok=True)
                    entry.rmdir()
                if entry.name == "KVocabUpdate.exe" or entry.name in {"Jindo-Setup.exe", "Jindo-portable.zip"}:
                    entry.unlink(missing_ok=True)
            marker.unlink()
            folder.rmdir()
        except OSError:
            continue


@dataclass
class Progress:
    mode: str
    phase: str = "idle"
    version: str = ""
    summary: str = ""
    received: int = 0
    total: int = 0
    error: str = ""


class Updater:
    def __init__(self, app_dir: Path | None = None) -> None:
        # The packaged engine lives in <application>/engine. Source checkouts
        # may check GitHub, but must never be replaced by a published binary.
        self.app_dir = app_dir
        mode = "dev"
        if app_dir:
            mode = "installed" if (app_dir / "installed.marker").is_file() else "portable"
        self.state = Progress(mode)
        self.lock = threading.RLock()
        self.release: releases.Release | None = None
        self.asset: Path | None = None

    def status(self) -> str:
        with self.lock:
            return json.dumps({"ok": True, "data": asdict(self.state)}, ensure_ascii=False)

    def check(self) -> str:
        with self.lock:
            if self.state.phase in {"idle", "current", "error", "available"}:
                self.state = Progress(self.state.mode, phase="checking")
                threading.Thread(target=self._check, daemon=True).start()
            return self.status()

    def _check(self) -> None:
        try:
            if self.app_dir:
                _prune_downloads()
            release = releases.latest_release(portable=self.state.mode == "portable")
            with self.lock:
                self.release = release
                if release:
                    self.state.version = release.version
                    self.state.summary = release.summary
                    self.state.total = release.size
                    self.state.phase = "available"
                else:
                    self.state.phase = "current"
        except Exception as exc:
            self._fail(exc)

    def _fail(self, exc: Exception) -> None:
        with self.lock:
            self.state.phase = "error"
            self.state.error = str(exc) or "업데이트를 완료할 수 없습니다."

    def download(self) -> str:
        with self.lock:
            if self.app_dir and self.release and self.state.phase == "available":
                self.state.phase = "downloading"
                threading.Thread(target=self._download, args=(self.release,), daemon=True).start()
            return self.status()

    def _download(self, release: releases.Release) -> None:
        def progress(received: int, total: int) -> None:
            with self.lock:
                self.state.received = received
                self.state.total = total

        folder = None
        try:
            folder = Path(tempfile.mkdtemp(prefix="KVocabGuard-update-"))
            (folder / ".kvocab-update").touch()
            asset = releases.download_release(release, folder, progress=progress)
            with self.lock:
                self.asset = asset
                self.state.received = self.state.total
                self.state.phase = "ready"
        except Exception as exc:
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
            self._fail(exc)

    def install(self, *, restart: bool) -> str:
        with self.lock:
            if not (self.app_dir and self.release and self.asset and self.state.phase == "ready"):
                return self.status()
            try:
                if not self.asset.is_file():
                    raise FileNotFoundError("업데이트 파일이 없어 다시 받아야 합니다.")
                helper = self.asset.parent / "KVocabUpdate.exe"
                shutil.copyfile(self.app_dir / helper.name, helper)
                args = [
                    str(helper), "--app-dir", str(self.app_dir), "--asset", str(self.asset),
                    "--sha256", self.release.digest.removeprefix("sha256:"),
                    "--version", self.release.version, "--pid", str(os.getppid()),
                ]
                if not restart:
                    args.append("--no-restart")
                # A separate one-file executable must unpack its own Python runtime.
                with _system_dll_path():
                    subprocess.Popen(
                        args,
                        cwd=helper.parent,
                        env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                self.state.phase = "installing"
            except OSError as exc:
                self._fail(exc)
            return self.status()


engine_updates = Updater(
    Path(sys.executable).resolve().parent.parent
    if is_frozen() and sys.platform == "win32" else None
)
