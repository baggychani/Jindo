"""Windows shortcut for the live desktop. Reopen this checkout's window on repeat clicks."""

import ctypes
import hashlib
import os
import subprocess
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
APP = ROOT / "kvocab-ui" / "src-tauri" / "target" / "debug" / "kvocab-ui.exe"
LOG = ROOT / "build" / "desktop-dev.log"

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
user = ctypes.WinDLL("user32", use_last_error=True)
Handle = wintypes.HANDLE
Window = wintypes.HWND
VisitWindow = ctypes.WINFUNCTYPE(wintypes.BOOL, Window, wintypes.LPARAM)
kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel.OpenProcess.restype = Handle
kernel.QueryFullProcessImageNameW.argtypes = [
    Handle, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
]
kernel.CloseHandle.argtypes = [Handle]
kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel.CreateMutexW.restype = Handle
user.EnumWindows.argtypes = [VisitWindow, wintypes.LPARAM]
user.GetWindowThreadProcessId.argtypes = [Window, ctypes.POINTER(wintypes.DWORD)]
user.IsWindowVisible.argtypes = [Window]
user.IsIconic.argtypes = [Window]
user.ShowWindow.argtypes = [Window, ctypes.c_int]
user.SetForegroundWindow.argtypes = [Window]


def existing_window() -> int | None:
    """Match the executable path, never another app with the same window title or port."""
    found = None

    @VisitWindow
    def visit(hwnd, _):
        nonlocal found
        if not user.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = kernel.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
        if not process:
            return True
        try:
            size = wintypes.DWORD(32768)
            path = ctypes.create_unicode_buffer(size.value)
            if kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
                if Path(path.value) == APP:
                    found = hwnd
                    return False
        finally:
            kernel.CloseHandle(process)
        return True

    user.EnumWindows(visit, 0)
    return found


def focus_app() -> bool:
    hwnd = existing_window()
    if not hwnd:
        return False
    if user.IsIconic(hwnd):
        user.ShowWindow(hwnd, 9)  # SW_RESTORE
    user.SetForegroundWindow(hwnd)
    return True


def launch() -> None:
    # Hold the named object through compilation, Rust restarts and normal app use.
    key = hashlib.sha256(os.path.normcase(str(ROOT)).encode()).hexdigest()[:24]
    mutex = kernel.CreateMutexW(None, False, "Local\\KVocabGuard-dev-" + key)
    last_error = ctypes.get_last_error()
    if not mutex:
        raise ctypes.WinError(last_error)
    try:
        if focus_app() or last_error == 183:  # ERROR_ALREADY_EXISTS, still starting
            return
        run_dev()
    finally:
        kernel.CloseHandle(mutex)


def run_dev() -> None:
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([
        str(Path.home() / ".cargo" / "bin"),
        str(Path(env.get("ProgramFiles", r"C:\Program Files")) / "nodejs"),
        env.get("PATH", ""),
    ])
    env["PYTHONUTF8"] = "1"
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("w", encoding="utf-8") as output:
        result = subprocess.run(
            [str(PYTHON), "run.py", "--tauri"],
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    if result.returncode and not focus_app():
        raise OSError("시작에 실패했습니다. 실행 기록을 확인해 주세요.")


if __name__ == "__main__":
    try:
        launch()
    except OSError as exc:
        user.MessageBoxW(None, f"{exc}\n\n실행 기록\n{LOG}", "진도 - 한국어교육 단어 레벨 검사기 (개발용)", 0x10)
