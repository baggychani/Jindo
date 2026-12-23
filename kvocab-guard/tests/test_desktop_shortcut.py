"""A second click should never start a second development server."""

import runpy
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop shortcut")


@pytest.fixture
def shortcut(tmp_path, monkeypatch):
    entry = Path(__file__).resolve().parents[1] / "scripts" / "desktop_dev.pyw"
    launch = runpy.run_path(str(entry))["launch"]
    monkeypatch.setitem(launch.__globals__, "ROOT", tmp_path)
    return launch


def test_repeat_click_during_build_and_after_exit(shortcut, monkeypatch):
    launches = []

    def build():
        launches.append("started")
        if len(launches) == 1:
            shortcut()

    monkeypatch.setitem(shortcut.__globals__, "focus_app", lambda: False)
    monkeypatch.setitem(shortcut.__globals__, "run_dev", build)
    shortcut()
    assert len(launches) == 1
    shortcut()
    assert len(launches) == 2


def test_already_open_window_skips_server_start(shortcut, monkeypatch):
    monkeypatch.setitem(shortcut.__globals__, "focus_app", lambda: True)
    monkeypatch.setitem(shortcut.__globals__, "run_dev", lambda: pytest.fail("duplicate server"))
    shortcut()
