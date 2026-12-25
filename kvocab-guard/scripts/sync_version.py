#!/usr/bin/env python3
"""config.APP_VERSION 기준으로 배포용 버전 문자열을 동기화합니다."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def _configure_console_encoding() -> None:
    """Keep status/error output printable on Windows runners using cp1252."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


_configure_console_encoding()

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "src" / "kvocab_core" / "config.py"
PYPROJECT_PATH = ROOT / "pyproject.toml"
INFO_PATH = ROOT / "release" / "info.txt"
ISS_PATH = ROOT / "KVocabGuard.iss"
WHATS_NEW_PATH = ROOT / "kvocab-ui" / "src" / "whats-new.json"
TAURI_PATH = ROOT / "kvocab-ui" / "src-tauri" / "tauri.conf.json"

_VERSION_RE = re.compile(r'^APP_VERSION\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)
_PYPROJECT_VERSION_RE = re.compile(r'^(version\s*=\s*")[^"]+(")', re.MULTILINE)
_ISS_VERSION_RE = re.compile(r'(#define MyAppVersion ")[^"]+(")')


def _fail(msg: str) -> None:
    print(f"sync_version: {msg}", file=sys.stderr)
    sys.exit(1)


def read_config_version() -> str:
    text = CONFIG_PATH.read_text(encoding="utf-8")
    m = _VERSION_RE.search(text)
    if not m:
        _fail(f"{CONFIG_PATH} 에서 APP_VERSION 을 찾을 수 없습니다.")
    return m.group(1)


def write_config_version(version: str) -> None:
    text = CONFIG_PATH.read_text(encoding="utf-8")
    if not _VERSION_RE.search(text):
        _fail(f"{CONFIG_PATH} 에 APP_VERSION 할당이 없습니다.")
    text = _VERSION_RE.sub(f'APP_VERSION = "{version}"', text, count=1)
    CONFIG_PATH.write_text(text, encoding="utf-8")


def parse_version_tuple(version: str) -> tuple[int, int, int, int]:
    # Tauri expects a semantic version. Each Windows file-version field is a WORD.
    parts = version.split(".")
    if len(parts) != 3 or any(not re.fullmatch(r"0|[1-9][0-9]{0,4}", p) for p in parts):
        _fail(f"배포 버전은 1.0.0과 같이 세 숫자로 입력하세요. 입력값은 {version!r}입니다.")
    major, minor, patch = map(int, parts)
    if max(major, minor, patch) > 65535:
        _fail("버전의 각 숫자는 65535 이하여야 합니다.")
    return major, minor, patch, 0


def render_info_txt(version: str) -> str:
    a, b, c, d = parse_version_tuple(version)
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({a}, {b}, {c}, {d}),
    prodvers=({a}, {b}, {c}, {d}),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
      StringTable(
        '041204b0',
        [StringStruct('CompanyName', 'Bae Gichan'),
        StringStruct('FileDescription', '진도 - 한국어교육 단어 레벨 검사기 분석 엔진'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', 'kvocab-sidecar'),
        StringStruct('LegalCopyright', 'Copyright (c) 2026 Bae Gichan'),
        StringStruct('OriginalFilename', 'kvocab-sidecar.exe'),
        StringStruct('ProductName', '진도 - 한국어교육 단어 레벨 검사기'),
        StringStruct('ProductVersion', '{version}')])
      ]),
    VarFileInfo([VarStruct('Translation', [1042, 1200])])
  ]
)
"""


def sync_pyproject(version: str) -> None:
    text = PYPROJECT_PATH.read_text(encoding="utf-8")
    if not _PYPROJECT_VERSION_RE.search(text):
        _fail(f"{PYPROJECT_PATH} 에 version = 을 찾을 수 없습니다.")
    PYPROJECT_PATH.write_text(
        _PYPROJECT_VERSION_RE.sub(rf"\g<1>{version}\2", text), encoding="utf-8"
    )


def sync_info_txt(version: str) -> None:
    INFO_PATH.parent.mkdir(parents=True, exist_ok=True)
    INFO_PATH.write_text(render_info_txt(version), encoding="utf-8")


def sync_tauri(version: str) -> None:
    config = json.loads(TAURI_PATH.read_text(encoding="utf-8"))
    config["version"] = version
    TAURI_PATH.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def sync_iss(version: str) -> None:
    if not ISS_PATH.exists():
        _fail(f"{ISS_PATH} 가 없습니다.")
    text = ISS_PATH.read_text(encoding="utf-8")
    if not _ISS_VERSION_RE.search(text):
        _fail(f"{ISS_PATH} 에 #define MyAppVersion 을 찾을 수 없습니다.")
    ISS_PATH.write_text(_ISS_VERSION_RE.sub(rf"\g<1>{version}\2", text), encoding="utf-8")


def read_iss_version() -> str:
    text = ISS_PATH.read_text(encoding="utf-8")
    m = _ISS_VERSION_RE.search(text)
    if not m:
        _fail(f"{ISS_PATH} 에 #define MyAppVersion 을 찾을 수 없습니다.")
    return m.group(0).split('"')[1]


def read_pyproject_version() -> str:
    text = PYPROJECT_PATH.read_text(encoding="utf-8")
    m = _PYPROJECT_VERSION_RE.search(text)
    if not m:
        _fail(f"{PYPROJECT_PATH} 에 version = 을 찾을 수 없습니다.")
    return m.group(0).split('"')[1]


def read_info_version() -> str:
    text = INFO_PATH.read_text(encoding="utf-8")
    m = re.search(r"StringStruct\('FileVersion', '([^']+)'\)", text)
    if not m:
        _fail("info.txt 에서 FileVersion 을 찾을 수 없습니다.")
    return m.group(1)


def read_notes_version() -> str:
    """맨 위 항목이 이번 버전이다. 바뀐 점을 적지 않은 채 배포하지 않는다."""
    latest = json.loads(WHATS_NEW_PATH.read_text(encoding="utf-8"))[0]
    if not latest["items"] or not all(i["title"] and i["text"] for i in latest["items"]):
        _fail(f"{WHATS_NEW_PATH} 에 {latest['version']} 버전의 바뀐 점을 적어 주세요.")
    return latest["version"]


def sync_all(version: str) -> None:
    parse_version_tuple(version)
    if version != read_config_version():
        write_config_version(version)
    sync_pyproject(version)
    sync_info_txt(version)
    sync_iss(version)
    sync_tauri(version)
    print(
        f"sync_version: {version} → config.py, pyproject.toml, release/info.txt, KVocabGuard.iss, tauri.conf.json"
    )


def check_all() -> None:
    expected = read_config_version()
    parse_version_tuple(expected)
    versions = {
        "config.py": expected,
        "pyproject.toml": read_pyproject_version(),
        "release/info.txt": read_info_version(),
        "KVocabGuard.iss": read_iss_version(),
        "whats-new.json": read_notes_version(),
        "tauri.conf.json": json.loads(TAURI_PATH.read_text(encoding="utf-8")).get("version"),
    }
    bad = {k: v for k, v in versions.items() if v != expected}
    if bad:
        print("sync_version: 버전 불일치", file=sys.stderr)
        for k, v in sorted(versions.items()):
            mark = "OK" if v == expected else "!!"
            print(f"  [{mark}] {k}: {v}", file=sys.stderr)
        sys.exit(1)
    print(f"sync_version: OK (모두 {expected})")


def main() -> None:
    parser = argparse.ArgumentParser(description="진도 - 한국어교육 단어 레벨 검사기 배포 버전 동기화")
    parser.add_argument("--set", metavar="VERSION", help="버전 일괄 설정")
    parser.add_argument("--check", action="store_true", help="일치 여부만 검사")
    args = parser.parse_args()

    if args.check:
        check_all()
        return
    sync_all(args.set.strip() if args.set is not None else read_config_version())


if __name__ == "__main__":
    main()
