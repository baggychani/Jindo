"""main에 푸시했을 때 의도하지 않은 버전이 게시되지 않는지 검사한다."""

from __future__ import annotations

import pytest
from scripts import release_plan
from scripts.sync_version import read_config_version


def _decide(**changes):
    state = {
        "event": "push", "ref": "refs/heads/main", "requested": False, "version": "1.0.1",
        "latest": "1.0.0", "tagged": None, "commit": "new",
    }
    return release_plan.decide(**{**state, **changes})[0]


def test_push_publishes_only_a_raised_version_on_main():
    assert _decide()
    assert _decide(version="1.10.0", latest="1.9.9")
    assert not _decide(version="1.0.0")
    assert not _decide(version="0.9.9")
    assert not _decide(ref="refs/heads/other")
    assert not _decide(event="pull_request")


def test_first_release_waits_for_a_person():
    assert not _decide(latest=None)
    dispatch = {"event": "workflow_dispatch", "latest": None}
    assert not _decide(**dispatch)
    assert _decide(**dispatch, requested=True)


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"tagged": "old"}, "태그"),
        ({"event": "workflow_dispatch", "requested": True, "tagged": "old"}, "태그"),
        ({"event": "workflow_dispatch", "requested": True, "version": "1.0.0"}, "이미"),
        ({"event": "workflow_dispatch", "requested": True, "ref": "refs/heads/x"}, "main"),
    ],
)
def test_conflicting_release_fails_before_building(changes, message):
    with pytest.raises(release_plan.PlanError, match=message):
        _decide(**changes)


def test_tag_already_on_this_commit_can_be_published():
    assert _decide(tagged="new")


def test_notes_use_the_same_text_as_the_app():
    notes = release_plan.release_notes(read_config_version())
    assert "## 새로워진 점\n" in notes and "Jindo-Setup.exe" in notes
    with pytest.raises(release_plan.PlanError):
        release_plan.release_notes("9.9.9")
