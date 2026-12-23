"""Build and verify the portable Windows app used by the Inno Setup installer."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "kvocab-ui"
UI_EXE = UI / "src-tauri" / "target" / "release" / "kvocab-ui.exe"
DIST = ROOT / "dist" / "KVocabGuard"


def build_ui(*, install: bool) -> None:
    if install:
        subprocess.run(["npm.cmd", "ci"], cwd=UI, check=True)
    subprocess.run(
        ["npm.cmd", "run", "tauri", "build", "--", "--no-bundle"],
        cwd=UI,
        check=True,
        env={**os.environ, "CARGO_TARGET_DIR": str(UI / "src-tauri" / "target")},
    )


def build_engine(stage: Path) -> None:
    # Keep the spec, intermediate files and onedir output in this build's own directory.
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--onedir",
            "--console",
            "--name",
            "kvocab-sidecar",
            "--specpath",
            str(stage),
            "--workpath",
            str(stage / "work"),
            "--distpath",
            str(stage / "bin"),
            "--icon",
            str(ROOT / "src/kvocab_desktop/assets/app_icon.ico"),
            "--version-file",
            str(ROOT / "release/info.txt"),
            "--collect-all",
            "kiwipiepy",
            "--collect-all",
            "kiwipiepy_model",
            "--add-data",
            f"{ROOT / 'data/seed/vocabulary_database.xlsx'};data/seed",
            "--add-data",
            f"{ROOT.parent / 'covers'};covers",
            "--paths",
            str(ROOT / "src"),
            str(ROOT / "src/kvocab_core/cli_server.py"),
        ],
        cwd=ROOT,
        check=True,
    )


def build_updater(stage: Path) -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--onefile",
            "--console",
            "--name",
            "KVocabUpdate",
            "--specpath",
            str(stage),
            "--workpath",
            str(stage / "work"),
            "--distpath",
            str(stage / "bin"),
            "--icon",
            str(ROOT / "src/kvocab_desktop/assets/setup_icon.ico"),
            str(ROOT / "scripts/windows_update.py"),
        ],
        cwd=ROOT,
        check=True,
    )


def smoke_updater(package: Path) -> None:
    if (package / "installed.marker").exists():
        raise RuntimeError("The installation marker must not ship in a portable build")
    with tempfile.TemporaryDirectory(prefix="kvocab-update-") as temp:
        # Use a copy as the live application does. Never install an update during a build.
        helper = shutil.copy2(package / "KVocabUpdate.exe", Path(temp) / "KVocabUpdate.exe")
        proc = subprocess.run(
            [str(helper), "--help"], cwd=temp, check=True, stdout=subprocess.PIPE, timeout=60
        )
        if any(
            opt not in proc.stdout
            for opt in (
                b"--app-dir",
                b"--asset",
                b"--sha256",
                b"--pid",
                b"--version",
                b"--no-restart",
            )
        ):
            raise RuntimeError("Packaged update helper CLI is incomplete")
    print("Update helper smoke passed")


def smoke_engine(package: Path) -> None:
    """Exercise the frozen JSON protocol without opening the user's database."""
    analysis = {
        "text": "토스트에 잼을 발라 먹어요.",
        "target_level": "1A",
        "target_lesson": "1-1",
        "use_morph": True,
    }
    requests = [
        {"id": 1, "method": "ping", "params": {}},
        {"id": 2, "method": "init", "params": {}},
        {
            "id": 3,
            "method": "analyze_text",
            "params": {"request_json": json.dumps(analysis, ensure_ascii=False)},
        },
    ]
    with tempfile.TemporaryDirectory(prefix="kvocab-smoke-") as data_dir:
        env = {**os.environ, "KVOCAB_DATA_DIR": data_dir}
        env.pop("KVOCAB_BUNDLE_DATA_DIR", None)
        proc = subprocess.run(
            [str(package / "engine" / "kvocab-sidecar.exe")],
            cwd=data_dir,
            env=env,
            input="".join(json.dumps(req, ensure_ascii=False) + "\n" for req in requests),
            stdout=subprocess.PIPE,
            encoding="utf-8",
            check=True,
            timeout=180,
        )
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        for req, reply in zip(requests, replies, strict=True):
            if reply["id"] != req["id"] or not reply["ok"]:
                raise RuntimeError(f"{req['method']} failed: {reply}")
        pong, init, result = (reply["data"] for reply in replies)
        if pong != "pong" or not init["seeded"] or init["lexeme_count"] < 1:
            raise RuntimeError(f"Packaged engine initialization failed: {pong!r}, {init!r}")
        if not (Path(data_dir) / "kvocab.db").is_file():
            raise RuntimeError("Missing isolated smoke-test database")
        if not any(i["lemma"] == "바르다" and i["surface"] == "발라" for i in result["issues"]):
            raise RuntimeError(f"Packaged Korean analysis failed: {result!r}")
        print(f"Engine smoke passed: ping, {init['lexeme_count']} lexemes, Korean analysis")


def smoke_window(package: Path) -> None:
    """Require a fresh database initialized via the UI, Rust bridge and packaged engine."""
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    with tempfile.TemporaryDirectory(prefix="kvocab-ui-", ignore_cleanup_errors=True) as temp:
        env = {**os.environ, "KVOCAB_DATA_DIR": temp, "WEBVIEW2_USER_DATA_FOLDER": temp}
        env.pop("KVOCAB_BUNDLE_DATA_DIR", None)
        db = Path(temp) / "kvocab.db"
        with subprocess.Popen(
            [str(package / "KVocabGuard.exe")], cwd=temp, env=env, startupinfo=info
        ) as app:
            try:
                deadline = time.monotonic() + 180
                while time.monotonic() < deadline:
                    if app.poll() is not None:
                        raise RuntimeError(f"Packaged app exited during startup ({app.returncode})")
                    if db.is_file():
                        try:
                            with closing(
                                sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
                            ) as conn:
                                if conn.execute("SELECT 1 FROM lexemes LIMIT 1").fetchone():
                                    print(
                                        "Window smoke passed: initialized local vocabulary database"
                                    )
                                    return
                        except sqlite3.OperationalError:
                            pass  # The engine may still be creating tables.
                    time.sleep(1)
                raise TimeoutError("Packaged app did not initialize vocabulary within 180 seconds")
            finally:
                if app.poll() is None:
                    app.terminate()


def publish(package: Path) -> None:
    # Replace only after a successful smoke test. Preserve the whole previous build.
    DIST.parent.mkdir(exist_ok=True)
    if DIST.resolve() != DIST:
        raise RuntimeError(f"Refusing to replace a linked output directory: {DIST}")
    previous = DIST.with_name(f"KVocabGuard.previous-{datetime.now():%Y%m%d-%H%M%S-%f}")
    if DIST.exists():
        DIST.rename(previous)
        print(f"Previous build preserved in {previous}")
    try:
        package.rename(DIST)
    except OSError:
        if previous.exists() and not DIST.exists():
            previous.rename(DIST)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-npm-ci", action="store_true", help="Reuse installed node_modules")
    parser.add_argument("--skip-ui-build", action="store_true", help="Reuse the release UI binary")
    parser.add_argument("--skip-window-smoke", action="store_true", help="Skip launching the UI")
    parser.add_argument("--smoke-only", action="store_true", help="Test an existing package")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run this script on Windows")
    if args.smoke_only:
        smoke_updater(DIST)
        smoke_engine(DIST)
        if not args.skip_window_smoke:
            smoke_window(DIST)
        return
    subprocess.run([sys.executable, "scripts/sync_version.py", "--check"], cwd=ROOT, check=True)
    if not args.skip_ui_build:
        build_ui(install=not args.skip_npm_ci)
    if not UI_EXE.is_file():
        raise FileNotFoundError(UI_EXE)
    with tempfile.TemporaryDirectory(prefix="kvocab-", dir=ROOT) as temp:
        stage = Path(temp)
        build_engine(stage)
        build_updater(stage)
        package = stage / "KVocabGuard"
        package.mkdir()
        shutil.copy2(UI_EXE, package / "KVocabGuard.exe")
        (stage / "bin" / "KVocabUpdate.exe").rename(package / "KVocabUpdate.exe")
        (stage / "bin" / "kvocab-sidecar").rename(package / "engine")
        smoke_updater(package)
        smoke_engine(package)
        publish(package)
    if not args.skip_window_smoke:
        smoke_window(DIST)
    print(f"Windows app ready in {DIST}")


if __name__ == "__main__":
    main()
