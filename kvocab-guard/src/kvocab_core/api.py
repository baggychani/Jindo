"""데스크톱 앱과 CLI가 공유하는 JSON 응답 API."""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import BadZipFile

from sqlalchemy import text

from kvocab_core.allowlist import (
    add_allowlist_item,
    delete_allowlist_item,
    ensure_default_allowlist,
    is_protected_allowlist_norm,
    list_allowlist,
)
from kvocab_core.analyzer import Analyzer, invalidate_lexeme_index
from kvocab_core.config import APP_VERSION, DEFAULT_DB_PATH, cover_image_path
from kvocab_core.database import get_counts, init_db
from kvocab_core.dictionary import list_lexemes, search_lexemes_multi
from kvocab_core.document_extractors import extract_document
from kvocab_core.models import AppMeta, CustomAllowlist, Lesson, Level, Lexeme
from kvocab_core.schemas import AllowlistItem, AnalyzeRequest, Strictness
from kvocab_core.seed import full_seed
from kvocab_core.tools.import_xlsx import import_vocabulary_xlsx
from kvocab_desktop.prefs import load_draft, load_prefs, save_prefs, write_draft

# ---------------------------------------------------------------------------
# 내부 헬퍼
# ---------------------------------------------------------------------------


@lru_cache(maxsize=8)
def _factory_for_path(path: Path):
    return init_db(path)


def _get_factory(db_path: str | None = None):
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    return _factory_for_path(path if path == Path(":memory:") else path.resolve())


def _ok(data: Any) -> str:
    return json.dumps({"ok": True, "data": data}, ensure_ascii=False)


def _err(msg: str) -> str:
    return json.dumps({"ok": False, "error": msg}, ensure_ascii=False)


def _safe(fn, *args, **kwargs) -> str:
    """예외를 잡아 JSON error 응답으로 변환하는 래퍼."""
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        return _err(str(exc) or type(exc).__name__)


# ---------------------------------------------------------------------------
# DB / 초기화
# ---------------------------------------------------------------------------


def init(db_path: str | None = None) -> str:
    """비어 있는 DB에만 기본 어휘를 채운다. 기존 어휘 갱신은 명시적 요청에 한한다."""

    def _run() -> str:
        factory = _get_factory(db_path)
        with factory() as session:
            # 두 창이 동시에 시작해도 처음 한 번만 기본 데이터를 불러온다.
            session.execute(text("BEGIN IMMEDIATE"))
            counts = get_counts(session)
            count = counts["lexemes"]
            if (
                not any(n for k, n in counts.items() if k != "allowlist")
                and not session.query(AppMeta).first()
            ):
                full_seed(session, preserve_allowlist=True)
                invalidate_lexeme_index()
                count = session.query(Lexeme).count()
            else:
                ensure_default_allowlist(session)
        prefs = load_prefs()
        previous = str(prefs.get("last_run_version") or "")
        if not previous:
            # 처음 설치한 사용자에게는 "새로워진 점"을 띄우지 않는다.
            try:
                save_prefs({**prefs, "last_run_version": APP_VERSION})
            except OSError:
                pass  # 설정을 쓸 수 없어도 검사는 할 수 있어야 한다.
        return _ok(
            {
                "seeded": count > 0,
                "lexeme_count": count,
                "last_target_level": str(prefs.get("last_target_level") or ""),
                "last_target_lesson": str(prefs.get("last_target_lesson") or ""),
                "version": APP_VERSION,
                "updated_from": previous if previous != APP_VERSION else "",
                "draft": load_draft(),
            }
        )

    return _safe(_run)


def ack_version() -> str:
    """"새로워진 점"을 확인한 버전을 기억해 다시 보여 주지 않는다."""

    def _run() -> str:
        save_prefs({**load_prefs(), "last_run_version": APP_VERSION})
        return _ok(APP_VERSION)

    return _safe(_run)


def save_draft(text: str) -> str:
    """업데이트로 다시 시작하는 동안 작성 중인 지문을 보관한다. 빈 글이면 지운다."""

    def _run() -> str:
        write_draft(text)
        return _ok(None)

    return _safe(_run)


def save_target(level: str, lesson: str) -> str:
    """다른 로컬 설정을 유지하면서 마지막 검사 진도를 저장한다."""

    def _run() -> str:
        if not level.strip() or not lesson.strip():
            return _err("레벨과 단원을 모두 선택해 주세요.")
        target = {"last_target_level": level.strip(), "last_target_lesson": lesson.strip()}
        save_prefs({**load_prefs(), **target})
        return _ok(target)

    return _safe(_run)


def run_seed(db_path: str | None = None, *, preserve_allowlist: bool = True) -> str:
    """DB를 초기화하고 seed 데이터를 로드한다.

    Returns:
        JSON ``{"ok": true, "data": {"stats": str}}``
    """

    def _run() -> str:
        factory = _get_factory(db_path)
        with factory() as session:
            stats = full_seed(session, preserve_allowlist=preserve_allowlist)
        invalidate_lexeme_index()
        return _ok({"stats": str(stats)})

    return _safe(_run)


def get_db_counts(db_path: str | None = None) -> str:
    """DB 통계(어휘 수, 레벨 수 등)를 반환한다."""

    def _run() -> str:
        factory = _get_factory(db_path)
        with factory() as session:
            counts = get_counts(session)
        return _ok(counts)

    return _safe(_run)


# ---------------------------------------------------------------------------
# 레벨 / 단원
# ---------------------------------------------------------------------------


def list_levels_and_lessons(db_path: str | None = None) -> str:
    """레벨 및 단원 목록을 반환한다.

    Returns:
        JSON ``{"ok": true, "data": {"levels": [...], "lessons": {level: [...]}}}``
    """

    def _run() -> str:
        factory = _get_factory(db_path)
        with factory() as session:
            levels = session.query(Level).order_by(Level.sort_order).all()
            lessons = session.query(Lesson).order_by(Lesson.order_index).all()

        level_data = [
            {
                "level": lv.level,
                "series": lv.series,
                "title_ko": lv.title_ko,
                "title_en": lv.title_en,
                "sort_order": lv.sort_order,
            }
            for lv in levels
        ]
        lesson_data: dict[str, list[dict]] = {}
        for ls in lessons:
            lesson_data.setdefault(ls.level, []).append(
                {
                    "lesson": ls.lesson,
                    "unit_no": ls.unit_no,
                    "lesson_no": ls.lesson_no,
                    "unit_topic": ls.unit_topic,
                    "unit_title": ls.unit_title,
                    "order_index": ls.order_index,
                }
            )
        return _ok({"levels": level_data, "lessons": lesson_data})

    return _safe(_run)


# ---------------------------------------------------------------------------
# 텍스트 분석
# ---------------------------------------------------------------------------


def analyze_text(request_json: str, db_path: str | None = None) -> str:
    """텍스트를 분석하고 결과를 반환한다.

    Args:
        request_json: ``AnalyzeRequest`` 필드를 담은 JSON 문자열.
            예) ``'{"text": "안녕하세요", "target_level": "1A",
                     "target_lesson": "1-1"}'``
        db_path: DB 경로 (None 이면 기본 경로).

    Returns:
        JSON ``{"ok": true, "data": <AnalyzeResult as dict>}``
    """

    def _run() -> str:
        params = json.loads(request_json)
        if "strictness" in params:
            params["strictness"] = Strictness(params["strictness"])
        request = AnalyzeRequest(**params)
        factory = _get_factory(db_path)
        with factory() as session:
            result = Analyzer(session).analyze(request)
        return _ok(result.model_dump(mode="json"))

    return _safe(_run)


# ---------------------------------------------------------------------------
# 어휘 사전
# ---------------------------------------------------------------------------


def search_dictionary(
    query: str, db_path: str | None = None, target_level: str = "", target_lesson: str = ""
) -> str:
    """어휘 사전을 검색한다.

    Args:
        query: 검색어. 빈 문자열이면 전체 목록을 반환.
        target_level / target_lesson: 목표 단원 (단원 내/후 표시에 사용).

    Returns:
        JSON ``{"ok": true, "data": [<LexemeSearchResult>, ...]}``
    """

    def _run() -> str:
        factory = _get_factory(db_path)
        with factory() as session:
            # 목표 단원의 order_index 조회
            target_oi: int | None = None
            if target_level and target_lesson:
                ls = (
                    session.query(Lesson)
                    .filter(Lesson.level == target_level, Lesson.lesson == target_lesson)
                    .one_or_none()
                )
                target_oi = ls.order_index if ls else None

            if query.strip():
                results = search_lexemes_multi(session, query.strip(), target_order_index=target_oi)
            else:
                results = list_lexemes(session, target_order_index=target_oi)
        return _ok([r.model_dump(mode="json") for r in results])

    return _safe(_run)


# ---------------------------------------------------------------------------
# 허용어
# ---------------------------------------------------------------------------


def get_allowlist(db_path: str | None = None) -> str:
    """허용어 목록을 반환한다."""

    def _run() -> str:
        factory = _get_factory(db_path)
        with factory() as session:
            items = list_allowlist(session)
        data = [
            AllowlistItem(
                id=i.id,
                text=i.text,
                normalized_text=i.normalized_text,
                allow_type=i.allow_type,
                note=i.note,
                is_protected=is_protected_allowlist_norm(i.normalized_text),
            ).model_dump(mode="json")
            for i in items
        ]
        return _ok(data)

    return _safe(_run)


def add_to_allowlist(
    text: str, allow_type: str = "global", note: str | None = None, db_path: str | None = None
) -> str:
    """허용어를 추가한다."""

    def _run() -> str:
        factory = _get_factory(db_path)
        with factory() as session:
            item = add_allowlist_item(session, text, allow_type=allow_type, note=note)
            return _ok({"id": item.id, "text": item.text, "normalized_text": item.normalized_text})

    return _safe(_run)


def remove_from_allowlist(item_id: int, db_path: str | None = None) -> str:
    """허용어를 삭제한다. 보호된 항목은 삭제할 수 없다."""

    def _run() -> str:
        factory = _get_factory(db_path)
        with factory() as session:
            item = session.get(CustomAllowlist, item_id)
            if item and is_protected_allowlist_norm(item.normalized_text):
                return _err("교재 고정 등장인물은 삭제할 수 없습니다.")
            deleted = delete_allowlist_item(session, item_id)
        if not deleted:
            return _err(f"항목 ID {item_id}를 찾을 수 없습니다.")
        return _ok({"deleted_id": item_id})

    return _safe(_run)


# ---------------------------------------------------------------------------
# 문서 추출 및 표지 이미지
# ---------------------------------------------------------------------------


def get_cover_base64(level: str) -> str:
    """교재 레벨의 표지 이미지(covers/{level}.jpg 등)를 Base64 인코딩하여 반환한다.

    Returns:
        JSON ``{"ok": true, "data": {"base64": str|null}}``
    """

    def _run() -> str:
        path = cover_image_path(level)
        if not path or not path.exists():
            return _ok({"base64": None})
        try:
            with open(path, "rb") as f:
                data = f.read()
            b64_str = base64.b64encode(data).decode("utf-8")
            ext = path.suffix[1:]  # e.g., 'jpg', 'png'
            if ext == "jpg":
                ext = "jpeg"
            return _ok({"base64": f"data:image/{ext};base64,{b64_str}"})
        except Exception as exc:
            return _err(f"이미지 변환 실패: {exc}")

    return _safe(_run)


def _extract(path: Path) -> str:
    doc = extract_document(path)
    return _ok({"text": doc.text, "message": doc.message, "page_count": len(doc.pages)})


def extract_text_from_file(file_path: str) -> str:
    """로컬 문서에서 텍스트를 추출한다."""
    return _safe(_extract, Path(file_path))


_MAX_UPLOAD_BYTES = 32 * 1024 * 1024
_DOCUMENT_TYPES = {".txt", ".pdf", ".hwp", ".hwpx", ".docx"}


@contextmanager
def _uploaded_file(filename: str, content_base64: str, extensions: set[str]) -> Iterator[Path]:
    """전달받은 파일명에서는 허용된 확장자만 사용한다."""
    suffix = Path(filename).suffix.lower()
    if suffix not in extensions:
        raise ValueError("지원하지 않는 파일 형식입니다.")
    if len(content_base64) > ((_MAX_UPLOAD_BYTES + 2) // 3) * 4:
        raise ValueError("파일은 32 MiB까지 불러올 수 있습니다.")
    try:
        content = base64.b64decode(content_base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("파일 데이터를 읽을 수 없습니다.") from exc
    if len(content) > _MAX_UPLOAD_BYTES:
        raise ValueError("파일은 32 MiB까지 불러올 수 있습니다.")
    with TemporaryDirectory(prefix="kvocab-") as directory:
        path = Path(directory) / f"upload{suffix}"
        path.write_bytes(content)
        yield path


def extract_document_upload(filename: str, content_base64: str) -> str:
    """앱에서 업로드한 문서의 텍스트와 페이지 수를 반환한다."""

    def _run() -> str:
        with _uploaded_file(filename, content_base64, _DOCUMENT_TYPES) as path:
            return _extract(path)

    return _safe(_run)


def import_vocabulary_upload(filename: str, content_base64: str, db_path: str | None = None) -> str:
    """기존 DB에 엑셀의 어휘를 추가하고 다음 검사에서 새 어휘를 반영한다."""

    def _run() -> str:
        with _uploaded_file(filename, content_base64, {".xlsx"}) as path:
            factory = _get_factory(db_path)
            with factory() as session:
                try:
                    stats = import_vocabulary_xlsx(session, path)
                except (BadZipFile, KeyError) as exc:
                    raise ValueError("Vocabulary 시트가 있는 XLSX 파일을 선택해 주세요.") from exc
            invalidate_lexeme_index()
            return _ok({"stats": stats})

    return _safe(_run)
