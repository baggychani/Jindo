"""배포할지 정하고 GitHub 릴리스 설명을 만든다. Release 워크플로에서만 쓴다."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

if __package__:
    from scripts.sync_version import (
        WHATS_NEW_PATH,
        check_all,
        parse_version_tuple,
        read_config_version,
    )
else:
    from sync_version import WHATS_NEW_PATH, check_all, parse_version_tuple, read_config_version


class PlanError(RuntimeError):
    """배포를 시작하면 안 되는 상태."""


def decide(
    *, event: str, ref: str, requested: bool, version: str, latest: str | None,
    tagged: str | None, commit: str,
) -> tuple[bool, str]:
    """(게시 여부, 이유). tagged는 이 버전의 태그가 이미 가리키는 커밋이다."""
    if event == "pull_request":
        return False, "PR에서는 빌드와 설치 시험만 합니다."
    manual = event == "workflow_dispatch"
    if manual and not requested:
        return False, "게시하지 않고 빌드와 설치 시험만 합니다."
    if ref != "refs/heads/main":
        if manual:
            raise PlanError("게시는 main에서만 할 수 있습니다.")
        return False, "main이 아니므로 게시하지 않습니다."
    if latest is None and not manual:
        return False, "첫 배포는 Actions의 Run workflow로 직접 시작합니다. 그다음부터 자동입니다."
    if latest is not None and parse_version_tuple(version) <= parse_version_tuple(latest):
        reason = f"이미 {latest} 버전이 배포되어 있습니다."
        if manual:
            raise PlanError(reason + " 버전을 올린 뒤 다시 실행하세요.")
        return False, reason
    if tagged and tagged != commit:
        raise PlanError(
            f"v{version} 태그가 다른 커밋({tagged[:7]})에 붙어 있어 새 버전이 옛 코드에 연결됩니다. "
            "태그를 지운 뒤 다시 실행하세요."
        )
    return True, f"{version} 버전을 게시합니다."


def _api(path: str) -> dict | None:
    result = subprocess.run(["gh", "api", path], capture_output=True, encoding="utf-8")
    if result.returncode == 0:
        return json.loads(result.stdout)
    # Only a real 404 means "none yet". A network error must not look like a first release.
    if "HTTP 404" in result.stderr:
        return None
    raise PlanError(result.stderr.strip() or "GitHub에서 배포 상태를 확인하지 못했습니다.")


def _tagged_commit(repo: str, version: str) -> str | None:
    if _api(f"repos/{repo}/git/ref/tags/v{version}") is None:
        return None
    return _api(f"repos/{repo}/commits/tags/v{version}")["sha"]


def release_notes(version: str) -> str:
    entry = json.loads(WHATS_NEW_PATH.read_text(encoding="utf-8"))[0]
    if entry["version"] != version:
        raise PlanError(f"whats-new.json에 {version} 버전의 바뀐 점이 없습니다.")
    changes = "\n".join(f"- **{item['title']}** · {item['text']}" for item in entry["items"])
    return f"""## 새로워진 점

{changes}

## 다운로드

- **설치형(추천)**: `Jindo-Setup.exe`를 받아 실행하세요.
- **포터블**: `Jindo-portable.zip`의 압축을 모두 풀고 `KVocabGuard.exe`를 여세요.

이미 쓰고 있다면 앱이 새 버전을 알려 드려요. 설치할 때 "Windows의 PC 보호" 화면이 나오면 **추가 정보 → 실행**을 누르세요. 아직 코드 서명을 하지 않아 나올 수 있는 안내입니다.
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=Path, help="릴리스 설명만 이 파일에 쓰기")
    args = parser.parse_args()
    version = read_config_version()
    if args.notes:
        args.notes.write_text(release_notes(version), encoding="utf-8")
        return
    check_all()
    event = os.environ["GITHUB_EVENT_NAME"]
    repo = os.environ["GITHUB_REPOSITORY"]
    latest = _api(f"repos/{repo}/releases/latest")
    publish, reason = decide(
        event=event,
        ref=os.environ["GITHUB_REF"],
        requested=os.environ.get("REQUESTED") == "true",
        version=version,
        latest=latest["tag_name"].removeprefix("v") if latest else None,
        tagged=_tagged_commit(repo, version),
        commit=os.environ["GITHUB_SHA"],
    )
    print(f"::notice::{reason}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"version={version}", file=output)
        print(f"publish={str(publish).lower()}", file=output)
        # 게시하지 않는 main 푸시는 PR에서 이미 시험했으므로 Windows 빌드를 되풀이하지 않는다.
        print(f"build={str(publish or event != 'push').lower()}", file=output)


if __name__ == "__main__":
    try:
        main()
    except PlanError as exc:
        print(f"::error::{exc}")
        sys.exit(1)
