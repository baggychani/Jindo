"""업데이트 상태 전이와 설치 프로그램으로 넘기는 인자를 검사한다."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from kvocab_core import releases, updates

_BODY = b"test release"
_HASH = hashlib.sha256(_BODY).hexdigest()


def _release(*, portable: bool) -> releases.Release:
    name = (
        "KVocabGuard-windows-x64-portable-v2.0.0.zip"
        if portable
        else "KVocabGuard_v2.0.0_Setup.exe"
    )
    return releases.Release(
        "2.0.0", name, "https://example.invalid/", len(_BODY), f"sha256:{_HASH}"
    )


def _download(release, directory, progress):
    path = directory / release.name
    path.write_bytes(_BODY)
    progress(len(_BODY), release.size)
    return path


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    temp_root = tmp_path / "임시 폴더"
    temp_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_root))
    monkeypatch.setattr(releases, "latest_release", Mock(side_effect=_release))
    monkeypatch.setattr(releases, "download_release", Mock(side_effect=_download))
    monkeypatch.setattr(subprocess, "Popen", Mock())
    return temp_root


@pytest.fixture
def app_dir(tmp_path):
    app = tmp_path / "프로그램 경로"
    app.mkdir()
    (app / "KVocabUpdate.exe").write_bytes(b"test helper")
    return app


def _data(raw):
    response = json.loads(raw)
    assert response["ok"], response
    return response["data"]


def _wait(updater, phase):
    deadline = time.monotonic() + 5
    while True:
        state = _data(updater.status())
        if state["phase"] not in {"checking", "downloading"}:
            assert state["phase"] == phase, state
            return state
        assert time.monotonic() < deadline, state
        time.sleep(0.005)


def test_reuse_active_check_and_report_current(app_dir):
    started = threading.Event()
    finish = threading.Event()

    def blocked_check(*, portable):
        started.set()
        assert finish.wait(5)
        return None

    releases.latest_release.side_effect = blocked_check
    updater = updates.Updater(app_dir)
    try:
        assert _data(updater.check())["phase"] == "checking"
        assert started.wait(5)
        assert _data(updater.check())["phase"] == "checking"
        assert _data(updater.download())["phase"] == "checking"
        assert _data(updater.install(restart=True))["phase"] == "checking"
    finally:
        finish.set()
    _wait(updater, "current")
    releases.latest_release.assert_called_once_with(portable=True)
    releases.download_release.assert_not_called()
    subprocess.Popen.assert_not_called()


def test_development_can_check_but_never_download_or_install(isolated):
    updater = updates.Updater()
    updater.check()
    available = _wait(updater, "available")
    assert available["mode"] == "dev"
    assert _data(updater.download()) == available
    assert _data(updater.install(restart=True)) == available
    releases.download_release.assert_not_called()
    subprocess.Popen.assert_not_called()
    assert not list(isolated.iterdir())


@pytest.mark.parametrize("mode", ["installed", "portable"])
@pytest.mark.parametrize("restart", [True, False])
def test_progress_and_installer_handoff(app_dir, isolated, mode, restart):
    if mode == "installed":
        (app_dir / "installed.marker").touch()
    updater = updates.Updater(app_dir)
    updater.check()
    available = _wait(updater, "available")
    expected = _release(portable=mode == "portable")
    assert available["mode"] == mode
    assert available["version"] == expected.version
    assert available["total"] == expected.size
    started = threading.Event()
    finish = threading.Event()

    def blocked_download(release, directory, progress):
        progress(3, release.size)
        started.set()
        assert finish.wait(5)
        return _download(release, directory, progress)

    releases.download_release.side_effect = blocked_download
    try:
        assert _data(updater.download())["phase"] == "downloading"
        assert started.wait(5)
        progress = _data(updater.status())
        assert (progress["received"], progress["total"]) == (3, expected.size)
        assert _data(updater.download()) == progress
        assert _data(updater.check()) == progress
        assert _data(updater.install(restart=restart)) == progress
        subprocess.Popen.assert_not_called()
    finally:
        finish.set()
    ready = _wait(updater, "ready")
    assert ready["received"] == ready["total"] == expected.size
    releases.latest_release.assert_called_once_with(portable=mode == "portable")
    releases.download_release.assert_called_once()
    assert _data(updater.install(restart=restart))["phase"] == "installing"
    updater.install(restart=restart)
    subprocess.Popen.assert_called_once()
    positional, kwargs = subprocess.Popen.call_args
    args = positional[0]
    helper = Path(args[0])
    asset = Path(args[args.index("--asset") + 1])
    assert asset.name == expected.name and asset.read_bytes() == _BODY
    assert helper == asset.parent / "KVocabUpdate.exe"
    assert helper.is_relative_to(isolated)
    assert helper.read_bytes() == (app_dir / helper.name).read_bytes()
    assert args[args.index("--app-dir") + 1] == str(app_dir)
    assert args[args.index("--sha256") + 1] == _HASH
    assert args[args.index("--pid") + 1] == str(os.getppid())
    assert args[args.index("--version") + 1] == expected.version
    assert ("--no-restart" in args) == (not restart)
    assert Path(kwargs["cwd"]) == helper.parent
    assert kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    for stream in ("stdin", "stdout", "stderr"):
        assert kwargs[stream] == subprocess.DEVNULL


def test_failed_check_and_download_can_retry_without_partial_files(app_dir, isolated):
    untouched = isolated / "기존 파일.txt"
    untouched.write_text("유지", encoding="utf-8")
    updater = updates.Updater(app_dir)
    release = _release(portable=True)
    releases.latest_release.side_effect = [releases.ReleaseError("조회 실패"), release, release]
    updater.check()
    assert _wait(updater, "error")["error"] == "조회 실패"
    updater.check()
    assert _wait(updater, "available")["error"] == ""

    def interrupted(release, directory, progress):
        (directory / "partial").write_bytes(_BODY[:3])
        progress(3, release.size)
        raise releases.ReleaseError("다운로드 중단")

    releases.download_release.side_effect = interrupted
    updater.download()
    assert _wait(updater, "error")["error"] == "다운로드 중단"
    assert list(isolated.iterdir()) == [untouched]
    assert _data(updater.install(restart=False))["phase"] == "error"
    releases.download_release.side_effect = _download
    updater.check()
    available = _wait(updater, "available")
    assert available["received"] == 0 and available["error"] == ""
    updater.download()
    _wait(updater, "ready")
    subprocess.Popen.assert_not_called()


def test_failed_helper_start_does_not_report_installing(app_dir):
    updater = updates.Updater(app_dir)
    updater.check()
    _wait(updater, "available")
    updater.download()
    _wait(updater, "ready")
    subprocess.Popen.side_effect = OSError("설치 프로그램 실행 실패")
    state = _data(updater.install(restart=False))
    assert state["phase"] == "error"
    assert state["error"]
    subprocess.Popen.assert_called_once()
