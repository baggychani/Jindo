"""Apply an already downloaded KVocabGuard Windows update after the app exits."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

APP = "KVocabGuard.exe"
UPDATER = "KVocabUpdate.exe"
ENGINE = "engine"
SIDECAR = "engine/kvocab-sidecar.exe"
MARKER = "installed.marker"
OWNED = (APP, ENGINE, UPDATER)
REQUIRED = {APP, UPDATER, SIDECAR}


class RecoveryError(RuntimeError):
    """A file could not be restored. Keep the backup and do not start a mixed build."""


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--app-dir", required=True, type=Path)
    parser.add_argument("--asset", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--version", required=True)
    parser.add_argument("--no-restart", action="store_true")
    args = parser.parse_args(argv)
    if not args.app_dir.is_absolute() or not args.asset.is_absolute():
        parser.error("app-dir and asset must be absolute paths")
    if not 0 < args.pid < 2**32 or args.pid == os.getpid():
        parser.error("invalid application PID")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", args.sha256):
        parser.error("expected a SHA-256 digest in hex")
    if (
        not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}", args.version)
        or max(map(int, args.version.split("."))) > 65535
    ):
        parser.error("expected a version like 1.0.1")
    return args


def wait_for_exit(pid: int) -> None:
    import _winapi

    try:
        handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
    except OSError as exc:
        if exc.winerror == 87:  # The caller exited while the onefile helper was unpacking.
            return
        raise
    try:
        if _winapi.WaitForSingleObject(handle, 120_000) != _winapi.WAIT_OBJECT_0:
            raise TimeoutError("앱이 종료되지 않았습니다. 작업을 마친 뒤 다시 시도하세요.")
    finally:
        _winapi.CloseHandle(handle)


def open_asset(path: Path) -> BinaryIO:
    if sys.platform != "win32":
        return path.open("rb")
    import _winapi
    import msvcrt

    # Permit readers only. Keep the verified file locked even while Setup is running.
    handle = _winapi.CreateFile(str(path), _winapi.GENERIC_READ, 1, 0, _winapi.OPEN_EXISTING, 0, 0)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        _winapi.CloseHandle(handle)
        raise
    return os.fdopen(fd, "rb")


def setup_parameters(app_dir: Path) -> str:
    return (
        "/SILENT /SUPPRESSMSGBOXES /NORESTART /SP- /NOCLOSEAPPLICATIONS /NOFORCECLOSEAPPLICATIONS "
        f'/NORESTARTAPPLICATIONS /DIR="{app_dir}"'
    )


def run_setup(asset: Path, app_dir: Path) -> None:
    """설치 프로그램은 사용자 폴더에 설치하므로 관리자 권한을 요청하지 않는다."""
    import _winapi
    from ctypes import wintypes as wt

    class ShellExecuteInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wt.DWORD),
            ("fMask", wt.ULONG),
            ("hwnd", wt.HWND),
            ("lpVerb", wt.LPCWSTR),
            ("lpFile", wt.LPCWSTR),
            ("lpParameters", wt.LPCWSTR),
            ("lpDirectory", wt.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wt.HINSTANCE),
            ("lpIDList", wt.LPVOID),
            ("lpClass", wt.LPCWSTR),
            ("hkeyClass", wt.HKEY),
            ("dwHotKey", wt.DWORD),
            ("hIcon", wt.HANDLE),
            ("hProcess", wt.HANDLE),
        ]

    info = ShellExecuteInfo(
        cbSize=ctypes.sizeof(ShellExecuteInfo),
        fMask=0x40 | 0x100 | 0x400,  # NOCLOSEPROCESS | NOASYNC | FLAG_NO_UI
        lpVerb="open",
        lpFile=str(asset),
        lpParameters=setup_parameters(app_dir),
        lpDirectory=str(asset.parent),
        nShow=1,
    )
    execute = ctypes.WinDLL("shell32", use_last_error=True).ShellExecuteExW
    execute.argtypes = [ctypes.POINTER(ShellExecuteInfo)]
    execute.restype = wt.BOOL
    if not execute(ctypes.byref(info)):
        error = ctypes.get_last_error()
        if error == 1223:
            raise RuntimeError("설치 프로그램 실행이 취소되었습니다.")
        raise ctypes.WinError(error)
    if not info.hProcess:
        raise RecoveryError("설치 완료 여부를 확인하지 못했습니다. 설치 후 앱을 직접 여세요.")
    try:
        _winapi.WaitForSingleObject(info.hProcess, _winapi.INFINITE)
        code = _winapi.GetExitCodeProcess(info.hProcess)
    finally:
        _winapi.CloseHandle(info.hProcess)
    if code != 0:
        raise RuntimeError(f"설치가 완료되지 않았습니다. 설치 프로그램 종료 코드 {code}")


def _unsafe_part(part: str) -> bool:
    device = part.split(".")[0].rstrip().upper()
    return (
        not part
        or part.endswith((".", " "))
        or re.search(r'[\x00-\x1f<>:"|?*]', part) is not None
        or device in {"AUX", "CON", "NUL", "PRN", "CONIN$", "CONOUT$"}
        or re.fullmatch(r"(COM|LPT)[0-9¹²³]", device) is not None
    )


def check_archive(archive: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, str]]:
    """Accept only regular files under the three portable build entries."""
    files = []
    seen = set()
    total = 0
    for info in archive.infolist():
        raw = info.orig_filename.replace("\\", "/")
        directory = raw.endswith("/")
        name = raw.removesuffix("/")
        parts = name.split("/")
        mode = stat.S_IFMT(info.external_attr >> 16)
        total += info.file_size
        if len(seen) >= 10_000 or total > 2 * 1024**3:
            raise ValueError("업데이트 압축 파일의 크기나 항목 수가 너무 큽니다.")
        if (
            any(_unsafe_part(p) for p in parts)
            or mode not in {0, stat.S_IFDIR if directory else stat.S_IFREG}
            or info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or info.flag_bits & 1
            or name.casefold() in seen
            or (directory and info.file_size)
            or not (
                (parts[0] == ENGINE and (directory or len(parts) > 1))
                or (name in {APP, UPDATER} and not directory)
            )
        ):
            raise ValueError(f"허용되지 않는 업데이트 항목입니다. {name!r}")
        seen.add(name.casefold())
        if not directory:
            files.append((info, name))
    if not REQUIRED.issubset({name for info, name in files if info.file_size > 0}):
        raise ValueError("업데이트에 필요한 실행 파일이 누락되었습니다.")
    return files


def _linked(path: Path) -> bool:
    status = path.lstat()
    return stat.S_ISLNK(status.st_mode) or bool(
        getattr(status, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _move(source: Path, target: Path) -> None:
    # The sidecar may need a moment to close its files after the window has exited.
    for attempt in range(21):
        try:
            source.rename(target)
            return
        except PermissionError:
            if attempt == 20:
                raise
            time.sleep(0.25)


def restart(app_dir: Path) -> None:
    subprocess.Popen(
        [str(app_dir / APP)], cwd=app_dir, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    )


@contextmanager
def previous_build_aside(app_dir: Path) -> Iterator[None]:
    """Keep the old build next to the new one until the update has finished.

    Any error puts every old file back, so a failed update never leaves a mixed build.
    """
    # A nonstandard KVOCAB_DATA_DIR must not turn a code update into a database reset.
    for item in (app_dir / ENGINE).rglob("*"):
        if _linked(item) or item.name.casefold() in {
            "kvocab.db",
            "kvocab.db-wal",
            "kvocab.db-shm",
            "prefs.json",
        }:
            raise ValueError(f"분석기 폴더에 사용자 파일이나 링크가 있어 중단했습니다.\n{item}")
    # Use the same volume so each rename is atomic. Never merge files into a live engine.
    backup = Path(tempfile.mkdtemp(dir=app_dir, prefix=".kvocab-previous-"))
    saved = []
    try:
        for name in OWNED:
            _move(app_dir / name, backup / name)
            saved.append(name)
        yield
    except RecoveryError:
        raise  # Setup may still be writing. Leave both builds for the user to recover.
    except Exception:
        try:
            with tempfile.TemporaryDirectory(
                dir=app_dir, prefix=".kvocab-failed-", ignore_cleanup_errors=True
            ) as failed:
                for name in reversed(saved):
                    if (app_dir / name).exists():
                        _move(app_dir / name, Path(failed) / name)
                    _move(backup / name, app_dir / name)
        except OSError as exc:
            raise RecoveryError(
                f"이전 버전 복구를 완료하지 못했습니다. 백업 위치\n{backup}"
            ) from exc
        raise
    finally:
        if not any(backup.iterdir()):
            backup.rmdir()
    # Only the three owned entries from this successful transaction are removed.
    if backup.resolve().parent == app_dir and not _linked(backup):
        shutil.rmtree(backup, ignore_errors=True)


def replace_portable(stream: BinaryIO, app_dir: Path, *, relaunch: bool) -> None:
    with tempfile.TemporaryDirectory(dir=app_dir, prefix=".kvocab-new-") as temp:
        stage = Path(temp)
        with zipfile.ZipFile(stream) as archive:
            for info, name in check_archive(archive):
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.resolve().is_relative_to(stage):
                    raise ValueError("업데이트 폴더 밖에 파일을 쓸 수 없습니다.")
                with archive.open(info) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
        with previous_build_aside(app_dir):
            for name in reversed(OWNED):
                _move(stage / name, app_dir / name)
            if relaunch:
                restart(app_dir)


def replace_installed(asset: Path, app_dir: Path, *, relaunch: bool) -> None:
    with previous_build_aside(app_dir):
        run_setup(asset, app_dir)
        if not all((app_dir / name).is_file() for name in REQUIRED):
            raise RuntimeError("설치 후 실행 파일을 확인할 수 없습니다.")
        if relaunch:
            restart(app_dir)


def apply_update(args: argparse.Namespace) -> None:
    app_dir = args.app_dir.resolve(strict=True)
    if (
        not app_dir.name
        or _linked(args.app_dir)
        or any(_linked(app_dir / name) for name in (*OWNED, SIDECAR))
        or not all((app_dir / name).is_file() for name in REQUIRED)
    ):
        raise ValueError("진도 설치 폴더를 확인해 주세요.")
    wait_for_exit(args.pid)
    relaunch = not args.no_restart
    try:
        asset = args.asset.resolve(strict=True)
        marker = app_dir / MARKER
        installed = marker.is_file()
        if asset.suffix.lower() != (".exe" if installed else ".zip") or _linked(args.asset):
            raise ValueError("설치 방식과 업데이트 파일 형식이 일치하지 않습니다.")
        with open_asset(asset) as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != args.sha256.lower():
                raise ValueError("다운로드한 파일의 SHA-256 검증에 실패했습니다.")
            if installed:
                replace_installed(asset, app_dir, relaunch=relaunch)
            else:
                stream.seek(0)
                replace_portable(stream, app_dir, relaunch=relaunch)
    except RecoveryError:
        raise
    except Exception:
        if relaunch:
            restart(app_dir)
        raise


def main() -> int:
    args = parse_args()
    if sys.platform != "win32":
        raise SystemExit("Windows is required")
    if getattr(sys, "frozen", False):
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        apply_update(args)
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(
            None,
            f"버전 {args.version} 업데이트를 완료하지 못했습니다.\n\n{exc}",
            "진도 - 한국어교육 단어 레벨 검사기",
            0x10,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
