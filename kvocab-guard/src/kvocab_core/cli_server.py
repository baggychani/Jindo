"""Tauri sidecar 진입점 — stdin/stdout JSON-RPC 루프.

Tauri 에서 sidecar 로 실행되면, 이 프로세스가 뜨고
stdin 으로 JSON 요청을 줄 단위로 받아 stdout 으로 JSON 응답을 내보낸다.

Protocol::

    → {"id": 1, "method": "analyze_text", "params": {"request_json": "...", "db_path": null}}
    ← {"id": 1, "ok": true, "data": {...}}

    → {"id": 2, "method": "ping", "params": {}}
    ← {"id": 2, "ok": true, "data": "pong"}

Unknown method::

    ← {"id": 3, "ok": false, "error": "unknown method: foo"}

stdin EOF 수신 시 프로세스 종료.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

if not __package__ and not getattr(sys, "frozen", False):
    # 소스 트리에서 이 파일을 직접 실행하는 경우에도 패키지를 찾는다.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kvocab_core import api
from kvocab_core.updates import engine_updates

_METHODS: dict[str, Callable[..., str]] = {
    "update_status": engine_updates.status,
    "update_check": engine_updates.check,
    "update_download": engine_updates.download,
    "update_install": lambda: engine_updates.install(restart=True),
    "update_on_exit": lambda: engine_updates.install(restart=False),
    "ping": lambda **_: api._ok("pong"),  # noqa: SLF001
    "init": api.init,
    "save_target": api.save_target,
    "save_draft": api.save_draft,
    "ack_version": api.ack_version,
    "run_seed": api.run_seed,
    "get_db_counts": api.get_db_counts,
    "list_levels_and_lessons": api.list_levels_and_lessons,
    "analyze_text": api.analyze_text,
    "search_dictionary": api.search_dictionary,
    "get_allowlist": api.get_allowlist,
    "add_to_allowlist": api.add_to_allowlist,
    "remove_from_allowlist": api.remove_from_allowlist,
    "extract_text_from_file": api.extract_text_from_file,
    "extract_document_upload": api.extract_document_upload,
    "import_vocabulary_upload": api.import_vocabulary_upload,
    "get_cover_base64": api.get_cover_base64,
}


def _dispatch(request: dict) -> str:
    if not isinstance(request, dict):
        return json.dumps({"id": None, "ok": False, "error": "expected JSON object"})
    req_id = request.get("id", 0)
    method = request.get("method", "")
    params = request.get("params") or {}

    fn = _METHODS.get(method) if isinstance(method, str) else None
    if fn is None:
        payload = json.dumps(
            {"id": req_id, "ok": False, "error": f"unknown method: {method}"},
            ensure_ascii=False,
        )
        return payload

    try:
        raw = fn(**params)
        inner = json.loads(raw)
        inner["id"] = req_id
        return json.dumps(inner, ensure_ascii=False)
    except Exception as exc:
        return json.dumps(
            {"id": req_id, "ok": False, "error": str(exc)},
            ensure_ascii=False,
        )


def run() -> None:
    """stdin 줄 단위 JSON-RPC 루프."""
    # 파이프를 쓸 때도 Windows 시스템 코드 페이지에 의존하지 않는다.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n", line_buffering=True)

    # 사람이 터미널에서 직접 실행한 경우 안내 메시지 출력
    if sys.stdin.isatty() or sys.stdout.isatty():
        print(
            "[KVocabGuard-Sidecar] 대기 중... (Tauri 용 JSON-RPC 입력 대기 중. 종료하려면 Ctrl+C)",
            file=sys.stderr,
            flush=True,
        )

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError as exc:
            response = json.dumps(
                {"id": None, "ok": False, "error": f"JSON parse error: {exc}"},
                ensure_ascii=False,
            )
            print(response, flush=True)
            continue

        response = _dispatch(request)
        print(response, flush=True)


if __name__ == "__main__":
    run()
