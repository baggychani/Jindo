"""Start the React desktop client or serve it locally for development."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "kvocab-ui"


def smoke() -> None:
    import json

    from kvocab_core.cli_server import _dispatch
    from kvocab_core.morph import KoreanMorphAnalyzer

    analyzer = KoreanMorphAnalyzer()
    tokens = analyzer.analyze("축구 경기를 보는 건 재미있습니다.")
    if analyzer.backend_name != "kiwi" or "보다" not in {t.lemma for t in tokens}:
        raise RuntimeError("Kiwi 형태소 분석을 확인할 수 없습니다.")
    if json.loads(_dispatch({"method": "ping"})).get("data") != "pong":
        raise RuntimeError("분석기에서 응답이 없습니다.")
    print("Kiwi / JSON RPC OK")


def main() -> None:
    parser = argparse.ArgumentParser(description="진도 - 한국어교육 단어 레벨 검사기")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--tauri", action="store_true", help="데스크톱 창 실행 (기본)")
    mode.add_argument("--browser", "--dev-server", action="store_true", help="브라우저에서 열기")
    mode.add_argument("--sidecar", action="store_true", help="표준 입출력으로 분석기 실행")
    mode.add_argument("--smoke", "--smoke-analyze", action="store_true", help="분석기 동작 확인")
    args = parser.parse_args()
    if args.sidecar:
        from kvocab_core.cli_server import run

        run()
        return
    if args.smoke:
        smoke()
        return

    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm or not (UI / "package.json").exists():
        parser.error("Node.js와 프로젝트의 kvocab-ui 폴더가 필요합니다.")
    if not (UI / "node_modules" / ".bin" / ("vite.cmd" if os.name == "nt" else "vite")).exists():
        subprocess.run([npm, "ci"], cwd=UI, check=True)

    command = ["dev", "--", "--open"] if args.browser else ["tauri", "dev"]
    env = {**os.environ, "KVOCAB_PYTHON": sys.executable}
    try:
        raise SystemExit(subprocess.call([npm, "run", *command], cwd=UI, env=env))
    except KeyboardInterrupt:
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
