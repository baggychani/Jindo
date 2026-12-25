"""GitHub 정식 릴리스 조회와 검증된 Windows 업데이트 파일 다운로드."""

from __future__ import annotations

import hashlib
import json
import re
import ssl
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from kvocab_core.config import (
    APP_VERSION,
    GITHUB_API_LATEST_RELEASE,
    GITHUB_OWNER,
    GITHUB_REPO,
)

_DOWNLOAD_ROOT = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download"
_ASSET_HOSTS = {
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
    "github-releases.githubusercontent.com",
}
_MAX_JSON = 1024 * 1024
_MAX_FILE = 1024 * 1024 * 1024
_CHUNK = 256 * 1024
_MAX_REDIRECTS = 3


class ReleaseError(RuntimeError):
    """사용자에게 표시할 수 있는 업데이트 오류."""


@dataclass(frozen=True)
class Release:
    version: str
    name: str
    url: str
    size: int
    digest: str
    summary: str = ""


def _version(value: str) -> tuple[int, ...]:
    if not isinstance(value, str):
        raise ReleaseError("업데이트 버전 번호를 확인할 수 없습니다.")
    parts = value.split(".")
    if len(parts) != 3 or any(not re.fullmatch(r"0|[1-9][0-9]{0,4}", p) for p in parts):
        raise ReleaseError("업데이트 버전 번호를 확인할 수 없습니다.")
    numbers = tuple(map(int, parts))
    if max(numbers) > 65535:
        raise ReleaseError("업데이트 버전 번호가 허용 범위를 벗어났습니다.")
    return numbers


def _filename(portable: bool) -> str:
    # 이름에 버전을 넣지 않아야 releases/latest/download/ 링크가 항상 최신 파일로 이어진다.
    return "Jindo-portable.zip" if portable else "Jindo-Setup.exe"


def _summary(body: object) -> str:
    """릴리스 설명에서 '새로워진 점'만 업데이트 창에 보여 줄 짧은 글로 고른다."""
    if not isinstance(body, str):
        return ""
    lines = body.replace("\r\n", "\n").partition("## 새로워진 점\n")[2].split("\n## ")[0]
    text = lines.replace("**", "").replace("\n- ", "\n· ").strip()
    return text if len(text) <= 600 else text[:600].rstrip() + "…"


def _validate(release: Release) -> None:
    if _version(release.version) <= _version(APP_VERSION):
        raise ReleaseError("현재 설치된 버전보다 새 버전을 선택해 주세요.")
    if release.name not in (_filename(False), _filename(True)):
        raise ReleaseError("업데이트 파일 이름이 올바르지 않습니다.")
    if release.url != f"{_DOWNLOAD_ROOT}/v{release.version}/{release.name}":
        raise ReleaseError("공식 저장소의 다운로드 주소를 확인할 수 없습니다.")
    if type(release.size) is not int or not 0 < release.size <= _MAX_FILE:
        raise ReleaseError("업데이트 파일 크기가 없거나 허용 범위를 벗어났습니다.")
    if not isinstance(release.digest, str) or not re.fullmatch(
        r"sha256:[a-fA-F0-9]{64}", release.digest
    ):
        raise ReleaseError("업데이트 파일의 SHA-256 검증 정보가 없거나 올바르지 않습니다.")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # 각 요청 전에 다음 주소를 검사한다. 리디렉션 응답 본문은 읽지 않는다.
        return None


def _open(url: str, *, asset: bool):
    opener = build_opener(HTTPSHandler(context=ssl.create_default_context()), _NoRedirect())
    headers = {
        "User-Agent": f"KVocabGuard/{APP_VERSION}",
        "Accept": "application/octet-stream" if asset else "application/vnd.github+json",
    }
    for attempt in range(_MAX_REDIRECTS + 1):
        try:
            return opener.open(Request(url, headers=headers), timeout=15 if asset else 8)
        except HTTPError as exc:
            exc.close()
            if not asset or exc.code not in (301, 302, 303, 307, 308):
                raise ReleaseError(
                    f"GitHub에서 업데이트를 가져올 수 없습니다 (HTTP {exc.code})."
                ) from exc
            if attempt == _MAX_REDIRECTS:
                break
            url = exc.headers.get("Location", "")
            target = urlsplit(url)
            if target.scheme != "https" or target.netloc not in _ASSET_HOSTS or target.fragment:
                raise ReleaseError("GitHub의 업데이트 파일 주소를 확인할 수 없습니다.") from exc
    raise ReleaseError("업데이트 파일의 주소가 너무 많이 변경되었습니다.")


def _chunks(url: str, expected: int | None = None) -> Iterator[bytes]:
    asset = expected is not None
    limit = expected if asset else _MAX_JSON
    deadline = time.monotonic() + (900 if asset else 15)
    received = 0
    try:
        with _open(url, asset=asset) as response:
            if response.status != 200:
                raise ReleaseError("GitHub에서 업데이트를 온전히 받지 못했습니다.")
            length = response.headers.get("Content-Length")
            if length is not None:
                declared = int(length)
                if not 0 <= declared <= limit or (asset and declared != expected):
                    raise ReleaseError("업데이트 응답의 크기가 올바르지 않습니다.")
            while True:
                chunk = response.read1(min(_CHUNK, limit - received + 1))
                if time.monotonic() >= deadline:
                    raise ReleaseError("업데이트 요청 시간이 초과되었습니다. 다시 시도해 주세요.")
                if not chunk:
                    break
                received += len(chunk)
                if received > limit:
                    raise ReleaseError("업데이트 응답이 허용 크기를 초과했습니다.")
                yield chunk
            if asset and received != expected:
                raise ReleaseError("다운로드한 파일의 크기가 릴리스 정보와 일치하지 않습니다.")
    except TimeoutError as exc:
        raise ReleaseError("업데이트 요청 시간이 초과되었습니다. 다시 시도해 주세요.") from exc
    except (OSError, HTTPException, ValueError) as exc:
        raise ReleaseError(
            "GitHub에서 업데이트를 받지 못했습니다. 인터넷 연결을 확인해 주세요."
        ) from exc


def latest_release(*, portable: bool = False) -> Release | None:
    """현재 버전보다 최신인 정식 릴리스에서 해당 배포 파일을 선택한다."""
    raw = b"".join(_chunks(GITHUB_API_LATEST_RELEASE))
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ReleaseError("GitHub 릴리스 정보를 읽을 수 없습니다.") from exc
    if (
        not isinstance(data, dict)
        or type(data.get("draft")) is not bool
        or type(data.get("prerelease")) is not bool
    ):
        raise ReleaseError("정식 릴리스인지 확인할 수 없습니다.")
    if data["draft"] or data["prerelease"]:
        return None
    tag = data.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise ReleaseError("GitHub 릴리스의 버전 태그가 올바르지 않습니다.")
    version = tag[1:]
    if _version(version) <= _version(APP_VERSION):
        return None
    name = _filename(portable)
    assets = data.get("assets")
    if not isinstance(assets, list):
        raise ReleaseError("업데이트 파일 목록을 확인할 수 없습니다.")
    matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
    if len(matches) != 1:
        raise ReleaseError(f"릴리스에서 {name} 파일을 확인할 수 없습니다.")
    asset = matches[0]
    release = Release(
        version,
        name,
        asset.get("browser_download_url"),
        asset.get("size"),
        asset.get("digest"),
        _summary(data.get("body")),
    )
    _validate(release)
    return release


def download_release(
    release: Release, directory: Path, progress: Callable[[int, int], None] | None = None
) -> Path:
    """검증이 끝날 때까지 실행 파일과 압축 파일은 임시 폴더에 둔다."""
    _validate(release)
    target = directory / release.name
    checksum = hashlib.sha256()
    received = 0
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=directory, prefix=".kvocab-") as staging:
            partial = Path(staging) / "download.part"
            with (
                partial.open("xb") as stream,
                closing(_chunks(release.url, release.size)) as chunks,
            ):
                for chunk in chunks:
                    stream.write(chunk)
                    checksum.update(chunk)
                    received += len(chunk)
                    if progress and received < release.size:
                        progress(received, release.size)
            if "sha256:" + checksum.hexdigest() != release.digest.lower():
                raise ReleaseError("다운로드한 파일의 SHA-256 검증에 실패했습니다.")
            if progress:
                progress(received, release.size)
            partial.replace(target)
    except OSError as exc:
        raise ReleaseError(
            "업데이트 파일을 저장할 수 없습니다. 저장 공간과 권한을 확인해 주세요."
        ) from exc
    return target
