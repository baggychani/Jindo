"""앱 로컬 설정 (업데이트 확인 시각, 마지막 목표 단원 등)."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from kvocab_core.runtime_paths import writable_data_dir

_PREFS_NAME = "prefs.json"
_DRAFT_NAME = "draft.txt"


def app_data_dir() -> Path:
    """DB와 동일한 writable_data_dir 사용 (%LOCALAPPDATA%/KVocabGuard 등)."""
    return writable_data_dir()


def load_prefs() -> dict:
    fp = app_data_dir() / _PREFS_NAME
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, UnicodeDecodeError, FileNotFoundError):
        return {}


def _write(name: str, content: str) -> None:
    """쓰기가 완료된 파일만 교체하고 실패 시 호출자에게 알린다."""
    fp = app_data_dir() / name
    stream = NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=fp.parent, delete=False
    )
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(content)
        temp.replace(fp)
    finally:
        temp.unlink(missing_ok=True)


def save_prefs(prefs: dict) -> None:
    _write(_PREFS_NAME, json.dumps(prefs, ensure_ascii=False, indent=2))


def load_draft() -> str:
    try:
        with (app_data_dir() / _DRAFT_NAME).open(encoding="utf-8", newline="") as stream:
            return stream.read()
    except (OSError, UnicodeDecodeError):
        return ""


def write_draft(text: str) -> None:
    if text:
        _write(_DRAFT_NAME, text)
    else:
        (app_data_dir() / _DRAFT_NAME).unlink(missing_ok=True)
