"""Resolution tests for the Wrangler runtime path in conftest_d1.

The fixture used to hard-code a personal absolute path
(`/Users/chrisstefan/Code/digithings/node_modules/.bin/wrangler`), which broke on
any other machine and leaked a personal username into the tree of a repo going
public (digithings#216). These tests pin the replacement resolution order:
repo-relative first, then PATH, then None (the fixture fails bounded).
"""

from __future__ import annotations

from pathlib import Path

from tests.dq.data.conftest_d1 import resolve_wrangler_runtime


def test_repo_relative_node_modules_wins(tmp_path: Path) -> None:
    runtime = tmp_path / "node_modules" / ".bin" / "wrangler"
    runtime.parent.mkdir(parents=True)
    runtime.write_text("#!/bin/sh\n")
    assert resolve_wrangler_runtime(tmp_path) == runtime


def test_path_fallback_when_node_modules_absent(
    tmp_path: Path, monkeypatch
) -> None:
    on_path = tmp_path / "wrangler-on-path"
    on_path.write_text("#!/bin/sh\n")
    monkeypatch.setattr(
        "tests.dq.data.conftest_d1.shutil.which", lambda _: str(on_path)
    )
    assert resolve_wrangler_runtime(tmp_path) == on_path


def test_neither_repo_nor_path_returns_none(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        "tests.dq.data.conftest_d1.shutil.which", lambda _: None
    )
    assert resolve_wrangler_runtime(tmp_path) is None


def test_repo_relative_beats_path(tmp_path: Path, monkeypatch) -> None:
    runtime = tmp_path / "node_modules" / ".bin" / "wrangler"
    runtime.parent.mkdir(parents=True)
    runtime.write_text("#!/bin/sh\n")
    monkeypatch.setattr(
        "tests.dq.data.conftest_d1.shutil.which", lambda _: "/definitely/not/it"
    )
    assert resolve_wrangler_runtime(tmp_path) == runtime
