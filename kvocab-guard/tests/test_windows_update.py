"""Exercise the updater in temporary folders with no install, elevation, or app launch."""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture()
def updater(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import windows_update

    return windows_update


@pytest.fixture()
def package(tmp_path, monkeypatch, updater):
    root = tmp_path / "검사기 portable"
    (root / "engine").mkdir(parents=True)
    for name in updater.REQUIRED:
        (root / name).write_bytes(b"old")
    (root / "engine/old.dll").write_bytes(b"old")
    (root / "kvocab.db").write_bytes(b"personal database")
    (root / "my notes.txt").write_bytes(b"notes")
    asset = tmp_path / "asset copy.zip"
    with zipfile.ZipFile(asset, "w") as archive:
        for name in updater.REQUIRED:
            archive.writestr(name, b"new")
        archive.writestr("engine/_internal/kiwi/model.dat", b"model")
    args = updater.parse_args(
        [
            "--app-dir",
            str(root),
            "--asset",
            str(asset),
            "--sha256",
            hashlib.sha256(asset.read_bytes()).hexdigest().upper(),
            "--version",
            "1.2.3",
            "--pid",
            "42",
        ]
    )
    events = []
    monkeypatch.setattr(updater, "wait_for_exit", lambda pid: events.append(pid))
    monkeypatch.setattr(
        updater, "restart", lambda app: events.append((app / updater.APP).read_bytes())
    )
    monkeypatch.setattr(updater, "run_setup", lambda *_: pytest.fail("unexpected installer"))
    return args, root, events


@pytest.mark.parametrize("no_restart", [True, False])
def test_portable_update_preserves_user_files(package, updater, no_restart):
    args, root, events = package
    args.no_restart = no_restart
    updater.apply_update(args)
    assert events == ([42] if no_restart else [42, b"new"])
    assert all((root / name).read_bytes() == b"new" for name in updater.REQUIRED)
    assert (root / "engine/_internal/kiwi/model.dat").read_bytes() == b"model"
    assert not (root / "engine/old.dll").exists()
    assert (root / "kvocab.db").read_bytes() == b"personal database"
    assert (root / "my notes.txt").read_bytes() == b"notes"
    assert not list(root.glob(".kvocab-*"))


@pytest.mark.parametrize("step", range(1, 7))
def test_failure_at_each_rename_restores_old_package(package, updater, monkeypatch, step):
    args, root, events = package
    original = updater._move
    count = 0

    def fail_once(source, target):
        nonlocal count
        count += 1
        if count == step:
            raise OSError("locked")
        original(source, target)

    monkeypatch.setattr(updater, "_move", fail_once)
    with pytest.raises(OSError, match="locked"):
        updater.apply_update(args)
    assert events == [42, b"old"]
    assert all((root / name).read_bytes() == b"old" for name in updater.REQUIRED)
    assert (root / "engine/old.dll").is_file()
    assert not list(root.glob(".kvocab-*"))


def test_rollback_failure_leaves_backup_and_avoids_mixed_restart(package, updater, monkeypatch):
    args, root, events = package
    original = updater._move

    def locked(source, target):
        if target.parent == root:
            raise OSError("locked")
        original(source, target)

    monkeypatch.setattr(updater, "_move", locked)
    with pytest.raises(updater.RecoveryError):
        updater.apply_update(args)
    (backup,) = root.glob(".kvocab-previous-*")
    assert all((backup / name).read_bytes() == b"old" for name in updater.REQUIRED)
    assert events == [42]


def test_timeout_leaves_running_app_untouched(package, updater, monkeypatch):
    args, root, events = package

    def timeout(pid):
        raise TimeoutError

    monkeypatch.setattr(updater, "wait_for_exit", timeout)
    with pytest.raises(TimeoutError):
        updater.apply_update(args)
    assert (root / updater.APP).read_bytes() == b"old"
    assert not events


def test_asset_is_rechecked_after_parent_exits(package, updater, monkeypatch):
    args, root, events = package
    monkeypatch.setattr(updater, "wait_for_exit", lambda pid: args.asset.write_bytes(b"changed"))
    with pytest.raises(ValueError, match="SHA-256"):
        updater.apply_update(args)
    assert events == [b"old"]
    assert (root / updater.APP).read_bytes() == b"old"


@pytest.mark.parametrize(
    "unsafe",
    [
        "../outside",
        r"engine\..\..\outside",
        "engine/../../outside",
        "engine//file",
        "engine/a./file",
        "engine/nul.txt",
        "engine/COM1.txt",
        "engine/stream:evil",
        "C:/bad",
        "/bad",
        r"\\host\share\bad",
        "engine/. /item",
        "engine/../a",
        "engine/KVOCAB-SIDECAR.EXE",
        "kvocab.db",
        "installed.marker",
        "extra.txt",
    ],
)
def test_archive_rejects_unowned_ambiguous_and_escaping_names(package, updater, unsafe):
    args, root, events = package
    with zipfile.ZipFile(args.asset, "a") as archive:
        archive.writestr(unsafe, b"unsafe")
    args.sha256 = hashlib.sha256(args.asset.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        updater.apply_update(args)
    assert events == [42, b"old"]
    assert not (root.parent / "outside").exists()
    assert (root / "kvocab.db").read_bytes() == b"personal database"
    assert (root / updater.APP).read_bytes() == b"old"


@pytest.mark.parametrize("attrs", [stat.S_IFLNK << 16, 0x400, stat.S_IFIFO << 16])
def test_link_entries_rejected_before_extraction(package, updater, attrs):
    args, _, _ = package
    link = zipfile.ZipInfo("engine/link")
    link.external_attr = attrs
    with zipfile.ZipFile(args.asset, "a") as archive:
        archive.writestr(link, b"target")
    with zipfile.ZipFile(args.asset) as archive, pytest.raises(ValueError):
        updater.check_archive(archive)


def test_incomplete_update_does_not_replace_anything(package, updater):
    args, root, _ = package
    with zipfile.ZipFile(args.asset, "w") as archive:
        archive.writestr(updater.APP, b"only main")
    args.sha256 = hashlib.sha256(args.asset.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        updater.apply_update(args)
    assert (root / updater.APP).read_bytes() == b"old"


def test_nonstandard_user_data_inside_engine_is_not_deleted(package, updater):
    args, root, _ = package
    db = root / "engine" / "custom folder" / "kvocab.db"
    db.parent.mkdir()
    db.write_bytes(b"custom data")
    with pytest.raises(ValueError, match="사용자"):
        updater.apply_update(args)
    assert db.read_bytes() == b"custom data"
    assert (root / updater.APP).read_bytes() == b"old"


@pytest.mark.parametrize("no_restart", [True, False])
def test_installed_update_routes_only_verified_exe_to_setup(
    package, updater, monkeypatch, no_restart
):
    args, root, events = package
    args.no_restart = no_restart
    (root / updater.MARKER).write_bytes(b"installed")
    with pytest.raises(ValueError):
        updater.apply_update(args)
    events.clear()
    args.asset = root.parent / "Setup file.exe"
    args.asset.write_bytes(b"test setup")
    args.sha256 = hashlib.sha256(args.asset.read_bytes()).hexdigest()

    def setup(exe, app):
        events.append((exe, app))
        assert not (app / "engine").exists()
        (app / "engine").mkdir()
        for name in updater.REQUIRED:
            (app / name).write_bytes(b"new")

    monkeypatch.setattr(updater, "run_setup", setup)
    updater.apply_update(args)
    assert events == [42, (args.asset, root)] + ([] if no_restart else [b"new"])
    assert not (root / "engine/old.dll").exists()
    assert (root / "kvocab.db").read_bytes() == b"personal database"
    assert not list(root.glob(".kvocab-*"))
    options = updater.setup_parameters(root)
    assert f'/DIR="{root}"' in options
    assert "/SILENT /SUPPRESSMSGBOXES /NORESTART /SP-" in options
    assert "/NOCLOSEAPPLICATIONS" in options


@pytest.mark.parametrize("written", [0, 1, 3])
def test_failed_setup_puts_the_old_version_back(package, updater, monkeypatch, written):
    args, root, events = package
    (root / updater.MARKER).write_bytes(b"installed")
    args.asset = root.parent / "Jindo-Setup.exe"
    args.asset.write_bytes(b"test setup")
    args.sha256 = hashlib.sha256(args.asset.read_bytes()).hexdigest()

    def setup(exe, app):
        (app / "engine").mkdir()
        for name in sorted(updater.REQUIRED)[:written]:
            (app / name).write_bytes(b"new")
        if written:
            raise RuntimeError("종료 코드 5")

    monkeypatch.setattr(updater, "run_setup", setup)
    with pytest.raises(RuntimeError):
        updater.apply_update(args)
    assert events == [42, b"old"]
    assert all((root / name).read_bytes() == b"old" for name in updater.REQUIRED)
    assert (root / "engine/old.dll").is_file()
    assert not list(root.glob(".kvocab-*"))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows ShellExecute")
def test_cancelled_launch_does_not_launch_setup(updater, monkeypatch, tmp_path):
    seen = []

    def execute(info):
        seen.append(info._obj.lpVerb)
        return False

    monkeypatch.setattr(
        updater.ctypes, "WinDLL", lambda *a, **k: SimpleNamespace(ShellExecuteExW=execute)
    )
    monkeypatch.setattr(updater.ctypes, "get_last_error", lambda: 1223)
    with pytest.raises(RuntimeError, match="취소"):
        updater.run_setup(tmp_path / "setup.exe", tmp_path)
    assert seen == ["open"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process handles")
def test_waits_for_an_isolated_child_to_exit_normally(updater):
    with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.1)"]) as child:
        updater.wait_for_exit(child.pid)
        assert child.poll() == 0


@pytest.mark.skipif(sys.platform != "win32", reason="Windows UAC")
@pytest.mark.parametrize("exit_code", [0, 1])
def test_setup_waits_and_closes_process_handle(updater, monkeypatch, tmp_path, exit_code):
    import _winapi

    calls = []

    def execute(info):
        info._obj.hProcess = 101
        return True

    def wait(handle, timeout):
        calls.append((handle, timeout))
        return _winapi.WAIT_OBJECT_0

    with monkeypatch.context() as patch:
        patch.setattr(
            updater.ctypes, "WinDLL", lambda *a, **k: SimpleNamespace(ShellExecuteExW=execute)
        )
        patch.setattr(_winapi, "WaitForSingleObject", wait)
        patch.setattr(_winapi, "GetExitCodeProcess", lambda handle: exit_code)
        patch.setattr(_winapi, "CloseHandle", calls.append)
        if exit_code:
            with pytest.raises(RuntimeError, match="종료 코드"):
                updater.run_setup(tmp_path / "setup.exe", tmp_path)
        else:
            updater.run_setup(tmp_path / "setup.exe", tmp_path)
    assert calls == [(101, _winapi.INFINITE), 101]


def test_cli_contract(updater, tmp_path):
    args = [
        "--app-dir",
        str(tmp_path),
        "--asset",
        str(tmp_path / "update.zip"),
        "--sha256",
        "1" * 64,
        "--pid",
        "42",
        "--version",
        "1.2.3",
        "--no-restart",
    ]
    assert updater.parse_args(args).no_restart
    for key, value in [
        ("--pid", "0"),
        ("--pid", str(os.getpid())),
        ("--sha256", "z" * 64),
        ("--version", "bad"),
        ("--app-dir", "relative"),
        ("--asset", "invalid"),
    ]:
        changed = args.copy()
        changed[changed.index(key) + 1] = value
        with pytest.raises(SystemExit):
            updater.parse_args(changed)
