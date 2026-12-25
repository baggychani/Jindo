"""릴리스 조회와 파일 검증은 네트워크 없이 응답 픽스처로 검사한다."""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import replace
from email.message import Message
from urllib.request import BaseHandler, ProxyHandler, build_opener
from urllib.response import addinfourl

import pytest

from kvocab_core import releases
from kvocab_core.config import GITHUB_API_LATEST_RELEASE, GITHUB_OWNER, GITHUB_REPO
from kvocab_core.releases import Release, ReleaseError, download_release, latest_release

_ROOT = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download"
_SETUP = "Jindo-Setup.exe"
_ZIP = "Jindo-portable.zip"
_BODY = b"release test fixture"
_DIGEST = "sha256:" + hashlib.sha256(_BODY).hexdigest()
_RELEASE = Release("1.10.0", _SETUP, f"{_ROOT}/v1.10.0/{_SETUP}", len(_BODY), _DIGEST)


def _metadata():
    return {
        "tag_name": "v1.10.0",
        "draft": False,
        "prerelease": False,
        "assets": [
            {
                "name": name,
                "browser_download_url": f"{_ROOT}/v1.10.0/{name}",
                "size": len(_BODY),
                "digest": _DIGEST,
            }
            for name in [_SETUP, _ZIP]
        ],
    }


class _Responses(BaseHandler):
    """테스트 중에는 실제 TLS 접속 이전에 요청을 기록하고 준비된 응답만 반환한다."""

    handler_order = 10

    def __init__(self):
        self.urls = []
        self.queue = []

    def enqueue(self, body=b"", code=200, **headers):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        self.queue.append((body, code, headers))

    def https_open(self, req):
        self.urls.append(req.full_url)
        assert 0 < req.timeout <= 15
        body, code, headers = self.queue.pop(0)
        message = Message()
        for key, value in headers.items():
            message[key] = value
        response = addinfourl(io.BytesIO(body), message, req.full_url, code)
        response.msg = "Fixture"
        return response

    http_open = https_open


@pytest.fixture(autouse=True)
def responses(monkeypatch):
    replies = _Responses()
    monkeypatch.setattr(releases, "APP_VERSION", "1.9.9")
    monkeypatch.setattr(
        releases,
        "build_opener",
        lambda *handlers: build_opener(ProxyHandler({}), replies, *handlers),
    )
    return replies


@pytest.mark.parametrize("portable, name", [(False, _SETUP), (True, _ZIP)])
def test_latest_release_uses_numeric_order_and_matching_artifact(responses, portable, name):
    responses.enqueue(_metadata())
    release = latest_release(portable=portable)
    assert release == replace(_RELEASE, name=name, url=f"{_ROOT}/v1.10.0/{name}")
    assert responses.urls == [GITHUB_API_LATEST_RELEASE]


@pytest.mark.parametrize(
    "overrides",
    [{"draft": True}, {"prerelease": True}, {"tag_name": "v1.9.9"}, {"tag_name": "v1.8.12"}],
)
def test_not_a_new_stable_release(responses, overrides):
    responses.enqueue({**_metadata(), **overrides, "assets": []})
    assert latest_release() is None


@pytest.mark.parametrize(
    "field, value",
    [
        ("digest", None),
        ("digest", "sha1:" + "a" * 64),
        ("digest", "sha256:" + "x" * 64),
        ("size", True),
        ("size", 0),
        ("size", None),
        ("size", 2**31),
        ("name", _SETUP + ".bak"),
        ("browser_download_url", _RELEASE.url.replace("github.com", "github.com.example.org")),
        ("browser_download_url", _RELEASE.url.replace(GITHUB_REPO, "elsewhere")),
        ("browser_download_url", _RELEASE.url.replace("v1.10.0/", "v1.9.9/")),
        ("browser_download_url", _RELEASE.url + "?file=other"),
    ],
)
def test_new_release_requires_exact_metadata(responses, field, value):
    data = _metadata()
    data["assets"][0][field] = value
    responses.enqueue(data)
    with pytest.raises(ReleaseError):
        latest_release()


def test_reject_invalid_or_oversized_information(responses):
    responses.enqueue(b"not json")
    responses.enqueue({**_metadata(), "tag_name": "v1.10.0-rc.1"})
    responses.enqueue(b" " * (1024 * 1024 + 1))
    for _ in range(3):
        with pytest.raises(ReleaseError):
            latest_release()


def test_stream_to_verified_file_after_signed_redirect(responses, tmp_path, monkeypatch):
    url = "https://release-assets.githubusercontent.com/asset/123?signature=xyz"
    responses.enqueue(code=302, Location=url)
    responses.enqueue(_BODY, **{"Content-Length": str(len(_BODY))})
    monkeypatch.setattr(releases, "_CHUNK", 5)
    progress = []

    def report(received, total):
        assert not (tmp_path / _SETUP).exists()
        progress.append((received, total))

    path = download_release(_RELEASE, tmp_path, report)
    assert progress == [(n, len(_BODY)) for n in (5, 10, 15, 20)]
    assert responses.urls == [_RELEASE.url, url]
    assert path == tmp_path / _SETUP
    assert path.read_bytes() == _BODY
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(
    "url",
    [
        "http://release-assets.githubusercontent.com/asset",
        "https://release-assets.githubusercontent.com.example.org/asset",
        "https://other@objects.githubusercontent.com/asset",
        "https://objects.githubusercontent.com:8080/asset",
        "https://github.com/other/project/releases/download/v1/other",
    ],
)
def test_check_every_redirect_before_following(responses, tmp_path, url):
    allowed = "https://objects.githubusercontent.com/test"
    responses.enqueue(code=302, Location=allowed)
    responses.enqueue(code=307, Location=url)
    with pytest.raises(ReleaseError):
        download_release(_RELEASE, tmp_path)
    assert responses.urls == [_RELEASE.url, allowed]
    assert not list(tmp_path.iterdir())


def test_metadata_must_not_follow_redirect(responses):
    responses.enqueue(code=302, Location="https://objects.githubusercontent.com/file")
    with pytest.raises(ReleaseError):
        latest_release()
    assert responses.urls == [GITHUB_API_LATEST_RELEASE]


def test_excess_redirects_and_incorrect_length_are_rejected(responses, tmp_path):
    for i in range(4):
        responses.enqueue(code=301, Location=f"https://objects.githubusercontent.com/asset/{i}")
    with pytest.raises(ReleaseError):
        download_release(_RELEASE, tmp_path)
    assert len(responses.urls) == 4
    responses.enqueue(_BODY, **{"Content-Length": "123"})
    with pytest.raises(ReleaseError, match="크기"):
        download_release(_RELEASE, tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("body", [_BODY[:-1], _BODY + b"x", b"x" * len(_BODY)])
def test_size_and_hash_failures_keep_previous_file(responses, tmp_path, body):
    prior = tmp_path / _SETUP
    prior.write_bytes(b"previous")
    responses.enqueue(body)
    with pytest.raises(ReleaseError):
        download_release(_RELEASE, tmp_path)
    assert prior.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [prior]


def test_download_revalidates_input_before_request(responses, tmp_path):
    with pytest.raises(ReleaseError):
        download_release(replace(_RELEASE, name="../other.exe"), tmp_path)
    with pytest.raises(ReleaseError):
        download_release(replace(_RELEASE, url="https://example.org/file"), tmp_path)
    assert not responses.urls


def test_timeout_cleans_partial_file(responses, tmp_path, monkeypatch):
    responses.enqueue(_BODY)
    times = iter([0, 901])
    monkeypatch.setattr(releases.time, "monotonic", lambda: next(times))
    with pytest.raises(ReleaseError, match="초과"):
        download_release(_RELEASE, tmp_path)
    assert not list(tmp_path.iterdir())


def test_summary_shows_only_the_changes(responses):
    body = "## 새로워진 점\r\n\r\n- **제목** · 설명\r\n- 둘째\r\n\r\n## 다운로드\r\n\r\n- 파일"
    responses.enqueue({**_metadata(), "body": body})
    assert latest_release(portable=False).summary == "· 제목 · 설명\n· 둘째"
    responses.enqueue({**_metadata(), "body": None})
    assert latest_release(portable=False).summary == ""
