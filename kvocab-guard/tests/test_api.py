"""데스크톱 앱이 사용하는 JSON API의 왕복 테스트."""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest

from kvocab_core import api, cli_server
from kvocab_core.analyzer import invalidate_lexeme_index
from kvocab_core.config import APP_VERSION, DEFAULT_SEED_XLSX
from kvocab_core.database import init_db
from kvocab_core.seed import full_seed, set_seed_fingerprint
from kvocab_core.tools.import_xlsx import VOCAB_HEADERS
from kvocab_desktop import prefs

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def seeded_db(tmp_path_factory):
    """테스트별로 복사할 기본 DB를 한 번만 준비한다."""
    xlsx = DEFAULT_SEED_XLSX
    if not xlsx.exists():
        pytest.skip("seed xlsx missing")
    path = tmp_path_factory.mktemp("api_template") / "seeded.db"
    factory = init_db(path)
    with factory() as session:
        full_seed(session, xlsx)
    factory.kw["bind"].dispose()
    return path


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("KVOCAB_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(api, "DEFAULT_DB_PATH", tmp_path / "kvocab.db")
    yield
    invalidate_lexeme_index()
    api._factory_for_path.cache_clear()


@pytest.fixture
def db_path(tmp_path, seeded_db):
    path = tmp_path / "test_api.db"
    shutil.copyfile(seeded_db, path)
    yield str(path)
    api._get_factory(str(path)).kw["bind"].dispose()


def _data(raw: str):
    response = json.loads(raw)
    assert response["ok"], response
    return response["data"]


def _encode(content: bytes) -> str:
    return base64.b64encode(content).decode("ascii")


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------


def test_init_returns_ok(db_path):
    raw = api.init(db_path=db_path)
    result = json.loads(raw)
    assert result["ok"] is True
    assert result["data"]["seeded"] is True
    assert result["data"]["lexeme_count"] > 0
    assert result["data"]["version"] == APP_VERSION
    assert result["data"]["last_target_level"] == ""
    assert result["data"]["last_target_lesson"] == ""


def test_desktop_startup_keeps_literal_question_mark_in_sqlite_path(db_path, tmp_path):
    # Windows verbatim paths and POSIX filenames can both contain a literal '?'.
    if os.name == "nt":
        path = "\\\\?\\" + str(Path(db_path).resolve()).removeprefix("\\\\?\\")
    else:
        path = str(tmp_path / "교재 ? 1A.db")
        shutil.copyfile(db_path, path)
    factory = api._get_factory(path)
    try:
        assert Path(factory.kw["bind"].url.database) == Path(path).resolve()
        assert _data(api.init(path))["lexeme_count"] > 0
        assert _data(api.list_levels_and_lessons(path))["lessons"]["1A"][0]["lesson"] == "1-1"
    finally:
        factory.kw["bind"].dispose()


def test_init_keeps_existing_database_even_with_stale_fingerprint(db_path, monkeypatch):
    with api._get_factory(db_path)() as session:
        set_seed_fingerprint(session, "older-version")
    monkeypatch.setattr(api, "full_seed", lambda *a, **kw: pytest.fail("unexpected reset"))
    assert _data(api.init(db_path))["seeded"]


def test_switching_db_paths_keeps_data_separate(db_path):
    assert _data(api.get_db_counts(db_path))["lexemes"] > 0
    assert _data(api.get_db_counts())["lexemes"] == 0
    added = _data(api.add_to_allowlist("과학동아리", db_path=db_path))
    assert _data(api.get_allowlist()) == []
    assert _data(api.add_to_allowlist("과학동아리", db_path=db_path)) == added
    api._get_factory().kw["bind"].dispose()


def test_save_target_keeps_other_preferences(db_path):
    prefs.save_prefs({"last_update_check": "2026-07-11", "custom": "설정값"})
    request = {"id": 8, "method": "save_target", "params": {"level": "1B", "lesson": "9-2"}}
    saved = _data(cli_server._dispatch(request))
    assert saved == {"last_target_level": "1B", "last_target_lesson": "9-2"}
    assert prefs.load_prefs() == {"last_update_check": "2026-07-11", "custom": "설정값", **saved}
    assert _data(api.init(db_path)).items() >= saved.items()


def test_updated_from_is_reported_until_acknowledged(db_path):
    assert _data(api.init(db_path))["updated_from"] == ""  # 처음 설치
    prefs.save_prefs({**prefs.load_prefs(), "last_run_version": "0.9.0"})
    for _ in range(2):
        assert _data(api.init(db_path))["updated_from"] == "0.9.0"
    _data(cli_server._dispatch({"id": 1, "method": "ack_version", "params": {}}))
    assert _data(api.init(db_path))["updated_from"] == ""


def test_draft_survives_restart_until_cleared(db_path):
    text = "첫 줄\n둘째 줄 😀\r\n끝"
    for value in (text, ""):
        _data(cli_server._dispatch({"id": 1, "method": "save_draft", "params": {"text": value}}))
        assert _data(api.init(db_path))["draft"] == value


# ---------------------------------------------------------------------------
# list_levels_and_lessons
# ---------------------------------------------------------------------------


def test_list_levels_has_known_levels(db_path):
    raw = api.list_levels_and_lessons(db_path=db_path)
    result = json.loads(raw)
    assert result["ok"] is True
    level_codes = {lv["level"] for lv in result["data"]["levels"]}
    assert "1A" in level_codes
    assert "2A" in level_codes


def test_list_lessons_has_lessons_for_each_level(db_path):
    raw = api.list_levels_and_lessons(db_path=db_path)
    result = json.loads(raw)
    lessons = result["data"]["lessons"]
    assert "1A" in lessons
    assert len(lessons["1A"]) > 0


# ---------------------------------------------------------------------------
# analyze_text
# ---------------------------------------------------------------------------


def test_analyze_text_basic(db_path):
    request_json = json.dumps(
        {
            "text": "동호회에 가입하고 싶어요.",
            "target_level": "2A",
            "target_lesson": "2-1",
            "strictness": "balanced",
        }
    )
    raw = api.analyze_text(request_json=request_json, db_path=db_path)
    result = json.loads(raw)
    assert result["ok"] is True
    data = result["data"]
    assert "summary" in data
    assert "issues" in data
    assert data["summary"]["issue_count"] >= 0


def test_analyze_text_returns_valid_issue_fields(db_path):
    request_json = json.dumps(
        {
            "text": "동호회에 가입하고 싶어요.",
            "target_level": "2A",
            "target_lesson": "2-1",
        }
    )
    raw = api.analyze_text(request_json=request_json, db_path=db_path)
    result = json.loads(raw)
    issues = result["data"]["issues"]
    for issue in issues:
        assert "surface" in issue
        assert "lemma" in issue
        assert "status" in issue
        assert "sentence" in issue


def test_analyze_text_bad_json_returns_error(db_path):
    # 잘못된 레벨
    request_json = json.dumps(
        {
            "text": "테스트",
            "target_level": "INVALID",
            "target_lesson": "1-1",
        }
    )
    raw = api.analyze_text(request_json=request_json, db_path=db_path)
    result = json.loads(raw)
    assert result["ok"] is False
    assert "error" in result


# ---------------------------------------------------------------------------
# search_dictionary
# ---------------------------------------------------------------------------


def test_search_dictionary_returns_results(db_path):
    raw = api.search_dictionary(query="안녕", db_path=db_path)
    result = json.loads(raw)
    assert result["ok"] is True
    assert isinstance(result["data"], list)


def test_search_dictionary_empty_returns_all(db_path):
    raw = api.search_dictionary(query="", db_path=db_path)
    result = json.loads(raw)
    assert result["ok"] is True
    assert len(result["data"]) > 0


# ---------------------------------------------------------------------------
# allowlist CRUD
# ---------------------------------------------------------------------------


def test_allowlist_add_and_get(db_path):
    add_raw = api.add_to_allowlist(text="테스트단어", note="테스트용", db_path=db_path)
    add_result = json.loads(add_raw)
    assert add_result["ok"] is True
    assert add_result["data"]["text"] == "테스트단어"

    get_raw = api.get_allowlist(db_path=db_path)
    get_result = json.loads(get_raw)
    assert get_result["ok"] is True
    texts = [item["text"] for item in get_result["data"]]
    assert "테스트단어" in texts


def test_allowlist_delete(db_path):
    add_raw = api.add_to_allowlist(text="삭제테스트", db_path=db_path)
    item_id = json.loads(add_raw)["data"]["id"]

    del_raw = api.remove_from_allowlist(item_id=item_id, db_path=db_path)
    del_result = json.loads(del_raw)
    assert del_result["ok"] is True
    assert del_result["data"]["deleted_id"] == item_id


def test_allowlist_delete_nonexistent_returns_error(db_path):
    raw = api.remove_from_allowlist(item_id=99999, db_path=db_path)
    result = json.loads(raw)
    assert result["ok"] is False


# ---------------------------------------------------------------------------
# cli_server dispatch
# ---------------------------------------------------------------------------


def test_cli_server_dispatch_ping():
    response = json.loads(cli_server._dispatch({"id": 1, "method": "ping", "params": {}}))
    assert response["id"] == 1
    assert response["ok"] is True
    assert response["data"] == "pong"


def test_cli_server_dispatch_unknown_method():
    response = json.loads(cli_server._dispatch({"id": 2, "method": "does_not_exist", "params": {}}))
    assert response["id"] == 2
    assert response["ok"] is False
    assert "unknown method" in response["error"]


def test_cli_server_utf8_first_run_and_target_change(tmp_path):
    sentence = "감기에 걸렸어요. 감기에 걸려서 학교에 안 갔어요."

    def analyze(level, lesson):
        request = {"target_level": level, "target_lesson": lesson, "text": sentence}
        return {
            "method": "analyze_text",
            "params": {"request_json": json.dumps(request, ensure_ascii=False)},
        }

    messages = [
        {"method": "init"},
        analyze("1A", "5-1"),
        analyze("1B", "9-2"),
        {"method": "add_to_allowlist", "params": {"text": "장미반", "note": "학급🌸"}},
        {"method": "get_allowlist"},
    ]
    payload = "\n".join(
        json.dumps({"id": i, **msg}, ensure_ascii=False) for i, msg in enumerate(messages)
    )
    proc = subprocess.run(
        [sys.executable, "-B", str(Path(cli_server.__file__).resolve())],
        cwd=tmp_path,
        env={**os.environ, "PYTHONIOENCODING": "ascii", "PYTHONPATH": ""},
        input=("[]\n" + payload + "\n").encode("utf-8"),
        capture_output=True,
        timeout=120,
        check=True,
    )
    invalid, *lines = proc.stdout.decode("utf-8").splitlines()
    assert json.loads(invalid)["ok"] is False
    assert [json.loads(line)["id"] for line in lines] == list(range(len(messages)))
    init, early, learned, added, allowlist = map(_data, lines)
    assert init["seeded"] and init["lexeme_count"] > 0
    assert (tmp_path / "kvocab.db").exists()
    assert [issue["lemma"] for issue in early["issues"]] == ["감기에 걸리다"] * 2
    assert early["summary"]["issue_count"] == 2
    assert learned["summary"]["issue_count"] == 0
    assert added["text"] == "장미반"
    assert any(row["note"] == "학급🌸" for row in allowlist)


def test_extract_document_upload_uses_only_extension(tmp_path):
    original = tmp_path / "원본.TXT"
    original.write_text("원본", encoding="utf-8")
    message = {
        "method": "extract_document_upload",
        "params": {"filename": str(original), "content_base64": _encode("업로드한 글".encode())},
    }
    assert _data(cli_server._dispatch(message)) == {
        "text": "업로드한 글",
        "message": None,
        "page_count": 1,
    }
    assert original.read_text(encoding="utf-8") == "원본"


def test_upload_rejects_invalid_data_and_limits_decoded_size(monkeypatch):
    assert api._MAX_UPLOAD_BYTES == 32 * 1024 * 1024
    monkeypatch.setattr(api, "_MAX_UPLOAD_BYTES", 2)
    assert _data(api.extract_document_upload("note.txt", _encode(b"ab")))["text"] == "ab"
    for filename, data in [
        ("note.txt", _encode(b"abc")),
        ("note.txt", _encode(b"abcd")),
        ("note.txt", "!!!!"),
        ("note.xlsx", _encode(b"ab")),
    ]:
        assert not json.loads(api.extract_document_upload(filename, data))["ok"]
    assert not json.loads(api.import_vocabulary_upload("note.txt", _encode(b"a")))["ok"]


def test_import_upload_refreshes_analysis_and_preserves_existing_data(db_path):
    word = "구름별교실"
    request = json.dumps(
        {"text": word, "target_level": "1A", "target_lesson": "1-1", "use_morph": False}
    )
    assert _data(api.analyze_text(request, db_path))["issues"][0]["status"] == "unknown"
    count = _data(api.get_db_counts(db_path))["lexemes"]
    book = openpyxl.Workbook()
    book.active.title = "Vocabulary"
    book.active.append(VOCAB_HEADERS)
    book.active.append(["1A", 1, 1, "인사", "도입", 22, 101011, word, "classroom", "custom"])
    buffer = io.BytesIO()
    book.save(buffer)
    book.close()
    message = {
        "method": "import_vocabulary_upload",
        "params": {
            "filename": "../추가.XLSX",
            "content_base64": _encode(buffer.getvalue()),
            "db_path": db_path,
        },
    }
    stats = _data(cli_server._dispatch(message))["stats"]
    assert stats["imported_lexemes"] == 1
    assert _data(api.analyze_text(request, db_path))["allowed"][0]["lemma"] == word
    assert not json.loads(api.import_vocabulary_upload("bad.xlsx", _encode(b"bad"), db_path))["ok"]
    assert _data(api.init(db_path))["lexeme_count"] == count + 1
