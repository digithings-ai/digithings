"""CLI tests. Skipped unless typer (the [service] extra) is installed."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("typer")

from digivault.cli import app
from typer.testing import CliRunner

from digivault import __version__

pytestmark = pytest.mark.unit

runner = CliRunner()


def test_version_flag_prints_package_version() -> None:
    """`--version` exits 0 and reads `digivault.__version__` (no second hard-coded string)."""
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0, result.output
    assert result.output.strip() == f"digivault {__version__}"


def test_init_and_lint(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert (tmp_path / ".digivault.yml").is_file()

    (tmp_path / "a.md").write_text("links [[b]]\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("leaf\n", encoding="utf-8")
    ok = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert ok.exit_code == 0
    assert "vault OK" in ok.stdout


def test_lint_fails_on_unresolved(tmp_path: Path) -> None:
    (tmp_path / "a.md").write_text("links [[missing]]\n", encoding="utf-8")
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 1


def test_new_note(tmp_path: Path) -> None:
    result = runner.invoke(app, ["new-note", "hello", "--title", "Hi", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert (tmp_path / "hello.md").is_file()


def test_missing_root_errors() -> None:
    result = runner.invoke(app, ["lint"])
    assert result.exit_code == 2


def test_reindex_missing_root_is_bounded_error(tmp_path: Path) -> None:
    """A missing vault root is reported as one `error:` line, not a traceback."""
    missing = tmp_path / "no-such-vault"
    result = runner.invoke(app, ["reindex", "--root", str(missing)])

    assert result.exit_code == 2, result.output
    errors = [line for line in result.stderr.splitlines() if line.startswith("error:")]
    assert len(errors) == 1, result.stderr
    assert "Traceback" not in result.stderr + result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)


def test_init_uncreatable_root_is_bounded_error(tmp_path: Path) -> None:
    """A root that cannot be created is reported as one `error:` line, not a traceback."""
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory\n", encoding="utf-8")
    result = runner.invoke(app, ["init", "--root", str(blocker / "vault")])

    assert result.exit_code == 2, result.output
    errors = [line for line in result.stderr.splitlines() if line.startswith("error:")]
    assert len(errors) == 1, result.stderr
    assert "Traceback" not in result.stderr + result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
