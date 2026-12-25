"""설치 파일을 실제로 설치해 본다. GitHub Actions의 Windows에서만 실행한다.

1. 직전 버전을 설치하고 허용어와 진도를 저장한 뒤, 창을 켜 둔 채 앱과 같은 방법으로 업데이트한다.
2. 설치에 실패하면 쓰던 버전이 그대로 켜지는지 본다.
3. 관리자 권한으로 설치하던 예전 설치판 위에 새 설치 파일을 실행한다.
4. 제거해도 허용어와 진도가 남는지 본다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if sys.platform == "win32":
    import winreg

APP = "KVocabGuard.exe"
UNINSTALL = (
    r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    r"\{8F3C2A1B-4D5E-6F70-8A9B-0C1D2E3F4A5B}_is1"
)
WORD = "설치시험용표현"
TARGET = {"level": "2A", "lesson": "2-1"}
QUIET = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/TASKS=desktopicon"]


def check(condition: object, message: str) -> None:
    if not condition:
        raise SystemExit(f"설치 시험 실패: {message}")
    print(f"확인: {message}", flush=True)


def wait_until(condition, message: str, seconds: float = 120):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if value := condition():
            print(f"확인: {message}", flush=True)
            return value
        time.sleep(0.5)
    raise SystemExit(f"설치 시험 실패: {message} (시간 초과)")


def registered(root) -> dict | None:
    try:
        with winreg.OpenKey(root, UNINSTALL, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            names = ("InstallLocation", "DisplayVersion", "UninstallString")
            return {name: winreg.QueryValueEx(key, name)[0] for name in names}
    except FileNotFoundError:
        return None


def install(setup: Path, expected: int = 0) -> None:
    log = Path(tempfile.mkdtemp()) / "setup.log"
    code = subprocess.run([str(setup), *QUIET, f"/LOG={log}"], timeout=300).returncode
    if code != expected:
        print(log.read_text(encoding="utf-8-sig", errors="replace")[-6000:], flush=True)
    check(code == expected, f"{setup.name} 실행 결과 {code}")


def processes(image: str) -> list[int]:
    query = f"Get-Process -Name '{Path(image).stem}' -ErrorAction SilentlyContinue | % Id"
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", query], capture_output=True, text=True
    )
    return [int(pid) for pid in out.stdout.split()]


def stop_app() -> None:
    for image in (APP, "kvocab-sidecar.exe"):
        subprocess.run(["taskkill", "/F", "/IM", image], capture_output=True)
    wait_until(lambda: not processes(APP) and not processes("kvocab-sidecar.exe"), "앱 종료", 30)


def engine(app: Path, *calls: tuple[str, dict]) -> list:
    """설치된 분석기에 직접 묻는다. 사용자 데이터 위치도 실제 앱과 같다."""
    requests = [{"id": i, "method": m, "params": p} for i, (m, p) in enumerate(calls)]
    proc = subprocess.run(
        [str(app / "engine/kvocab-sidecar.exe")],
        input="".join(json.dumps(r, ensure_ascii=False) + "\n" for r in requests),
        stdout=subprocess.PIPE, encoding="utf-8", check=True, timeout=180,
    )
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    if len(replies) != len(calls) or not all(reply["ok"] for reply in replies):
        raise SystemExit(f"설치 시험 실패: 분석기 응답 {replies}")
    return [reply["data"] for reply in replies]


def check_data(app: Path, version: str | None = None) -> None:
    init, words = engine(app, ("init", {}), ("get_allowlist", {}))
    check(any(item["text"] == WORD for item in words), "허용어가 남아 있음")
    saved = {"level": init["last_target_level"], "lesson": init["last_target_lesson"]}
    check(saved == TARGET, "고른 진도가 남아 있음")
    if version:
        check(init["version"] == version, f"새 분석기의 버전은 {version}")


def update(app: Path, asset: Path, version: str) -> subprocess.Popen:
    """앱이 '지금 업데이트'에서 하는 일. 창이 켜진 채 도우미를 시작하고 창을 닫는다."""
    with subprocess.Popen([str(app / APP)], cwd=app) as window:
        wait_until(lambda: processes("kvocab-sidecar.exe"), "창과 분석기 실행")
        time.sleep(5)
        folder = Path(tempfile.mkdtemp(prefix="KVocabGuard-update-"))
        helper = shutil.copy2(app / "KVocabUpdate.exe", folder)
        copy = shutil.copy2(asset, folder)
        digest = hashlib.sha256(Path(copy).read_bytes()).hexdigest()
        process = subprocess.Popen(
            [helper, "--app-dir", str(app), "--asset", copy, "--sha256", digest,
             "--version", version, "--pid", str(window.pid)],
            cwd=folder,
        )
        time.sleep(5)
        check(process.poll() is None and window.poll() is None, "창이 닫힐 때까지 설치를 기다림")
        stop_app()
    return process


def shortcuts() -> list[Path]:
    desktops = [Path(os.environ["USERPROFILE"]), Path(os.environ["PUBLIC"])]
    return [link for home in desktops for link in (home / "Desktop").glob("진도*.lnk")]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--legacy", type=Path, required=True)
    parser.add_argument("--setup", type=Path, required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
        parser.error("실제 설치와 사용자 데이터를 건드리므로 GitHub Actions에서만 실행합니다.")

    print("== 직전 버전 위에 업데이트", flush=True)
    install(args.previous.resolve())
    old = registered(winreg.HKEY_CURRENT_USER)
    check(old, "관리자 권한 없이 사용자 폴더에 설치됨")
    app = Path(old["InstallLocation"])
    engine(app, ("init", {}), ("add_to_allowlist", {"text": WORD}), ("save_target", TARGET))
    leftover = app / "engine/leftover-from-old-version.dll"
    leftover.write_bytes(b"old")

    broken = Path(tempfile.mkdtemp()) / "Jindo-Setup.exe"
    # 실행은 되지만 설치하지 않고 오류로 끝나는 파일
    shutil.copy2(Path(os.environ["SYSTEMROOT"]) / "System32/find.exe", broken)
    helper = update(app, broken, args.version)
    wait_until(lambda: processes(APP), "설치에 실패하면 쓰던 버전을 다시 켬")
    helper.kill()  # 실패 안내 창을 닫는다.
    check(leftover.is_file() and not list(app.glob(".kvocab-*")), "쓰던 버전의 파일을 모두 되돌림")
    stop_app()
    check_data(app)

    helper = update(app, args.setup.resolve(), args.version)
    check(helper.wait(timeout=300) == 0, "업데이트 완료")
    wait_until(lambda: processes(APP) and processes("kvocab-sidecar.exe"), "새 버전이 다시 켜짐")
    time.sleep(5)
    check(len(processes(APP)) == 1, "새 버전이 계속 켜져 있음")
    subprocess.Popen([str(app / APP)], cwd=app)
    time.sleep(8)
    check(len(processes(APP)) == 1, "아이콘을 다시 눌러도 창은 하나")
    stop_app()
    new = registered(winreg.HKEY_CURRENT_USER)
    check(new["DisplayVersion"] == args.version, f"설치된 버전은 {new['DisplayVersion']}")
    check(new["InstallLocation"] == old["InstallLocation"], "같은 폴더에 설치됨")
    check(not leftover.exists() and not list(app.glob(".kvocab-*")), "이전 버전의 파일이 남지 않음")
    check(len(shortcuts()) == 1, "바탕화면 아이콘은 하나")
    check_data(app, args.version)

    print("== 제거", flush=True)
    subprocess.run([new["UninstallString"].strip('"'), *QUIET[:3]], check=True, timeout=120)
    wait_until(lambda: not registered(winreg.HKEY_CURRENT_USER), "제거됨", 60)
    data = Path(os.environ["LOCALAPPDATA"]) / "KVocabGuard"
    check((data / "kvocab.db").is_file() and (data / "prefs.json").is_file(), "사용자 데이터는 남음")

    print("== 예전 설치판 위에 설치", flush=True)
    install(args.legacy.resolve())
    legacy = registered(winreg.HKEY_LOCAL_MACHINE)
    check(legacy, "예전 방식은 모든 사용자용으로 설치됨")
    with subprocess.Popen([str(Path(legacy["InstallLocation"]) / APP)]):
        wait_until(lambda: processes("kvocab-sidecar.exe"), "예전 버전의 창 실행")
        install(args.setup.resolve(), expected=7)  # 창을 닫아 달라고 안내하고 멈춘다.
        check(registered(winreg.HKEY_LOCAL_MACHINE), "창이 열려 있으면 예전 버전을 건드리지 않음")
        stop_app()
    install(args.setup.resolve())
    check(not registered(winreg.HKEY_LOCAL_MACHINE), "예전 설치판이 제거됨")
    check(not (Path(legacy["InstallLocation"]) / APP).exists(), "예전 프로그램 파일이 남지 않음")
    now = registered(winreg.HKEY_CURRENT_USER)
    check(now and now["DisplayVersion"] == args.version, "새 버전만 설치되어 있음")
    check(len(shortcuts()) == 1, "바탕화면 아이콘은 하나")
    check_data(Path(now["InstallLocation"]), args.version)


if __name__ == "__main__":
    main()
