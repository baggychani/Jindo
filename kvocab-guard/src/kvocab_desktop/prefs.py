"""앱 로컬 설정 (업데이트 확인 시각, 마지막 목표 단원 등)."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from kvocab_core.runtime_paths import writable_data_dir

_PREFS_NAME = "prefs.json"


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


def save_prefs(prefs: dict) -> None:
    """쓰기가 완료된 파일만 교체하고 실패 시 호출자에게 알린다."""
    fp = app_data_dir() / _PREFS_NAME
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=fp.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            json.dump(prefs, stream, ensure_ascii=False, indent=2)
        temp.replace(fp)
    finally:
        temp.unlink(missing_ok=True)
