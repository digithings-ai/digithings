"""CLI tests. Skipped unless typer (the `[cli]` extra) is installed."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("typer")

from digiskills.cli import app
from digiskills.ingest import DEFAULT_MAX_FILE_CHARS
from typer.testing import CliRunner

from digiskills import __version__

pytestmark = pytest.mark.unit

runner = CliRunner()


def test_version_flag_prints_package_version() -> None:
    """`--version` exits 0 and reads `digiskills.__version__` (no second hard-coded string)."""
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0, result.output
    assert result.output.strip() == f"digiskills {__version__}"


def test_compile_writes_package(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "README.md").write_text("# Acme\n\nUse get_widget().\n")
    out = tmp_path / "out"

    result = runner.invoke(
        app,
        [
            "compile",
            str(src),
            "--name",
            "acme-sdk",
            "--description",
            "Acme docs",
            "--out",
            str(out),
        ],
    )

    assert result.exit_code == 0, result.output
    assert (out / "acme-sdk" / "SKILL.md").exists()


def test_compile_requires_name(tmp_path: Path) -> None:
    result = runner.invoke(app, ["compile", str(tmp_path)])
    assert result.exit_code != 0


def test_compile_zip_flag(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "README.md").write_text("content\n")
    out = tmp_path / "out"

    result = runner.invoke(
        app, ["compile", str(src), "--name", "acme-sdk", "--out", str(out), "--zip"]
    )

    assert result.exit_code == 0, result.output
    assert (out / "acme-sdk.zip").exists()


def _big_reference(out: Path) -> str:
    return (out / "acme-sdk" / "references" / "big.json.md").read_text()


def test_compile_truncates_large_file_by_default(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    # Comfortably over the default per-file cap.
    oversized = DEFAULT_MAX_FILE_CHARS + 50_000
    (src / "big.json").write_text("x" * oversized)
    out = tmp_path / "out"

    result = runner.invoke(app, ["compile", str(src), "--name", "acme-sdk", "--out", str(out)])

    assert result.exit_code == 0, result.output
    assert "truncated" in result.output  # warning surfaced on stderr
    assert _big_reference(out).count("x") <= DEFAULT_MAX_FILE_CHARS


def test_max_file_chars_flag_lifts_truncation(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    oversized = DEFAULT_MAX_FILE_CHARS + 50_000
    (src / "big.json").write_text("x" * oversized)
    out = tmp_path / "out"

    result = runner.invoke(
        app,
        [
            "compile",
            str(src),
            "--name",
            "acme-sdk",
            "--out",
            str(out),
            "--max-file-chars",
            str(oversized + 10_000),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "truncated" not in result.output
    assert _big_reference(out).count("x") == oversized


def test_compile_help_shows_llm_extra() -> None:
    """`compile --help` keeps the literal `[llm]` extra name (rich must not eat it)."""
    result = runner.invoke(app, ["compile", "--help"])

    assert result.exit_code == 0, result.output
    assert "[llm]" in result.output


def test_compile_missing_source_is_bounded_error(tmp_path: Path) -> None:
    """Nonexistent source: exit 1 with one `error:` line, no traceback, no package."""
    missing = tmp_path / "does-not-exist-72"
    out = tmp_path / "out"

    result = runner.invoke(
        app,
        ["compile", str(missing), "--name", "bad-path", "--out", str(out)],
    )

    assert result.exit_code == 1
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "error:" in result.output
    assert "does-not-exist-72" in result.output
    assert "Traceback" not in result.output
    assert not out.exists()


def test_compile_invalid_slug_is_bounded_error(tmp_path: Path) -> None:
    """Invalid slug: exit 1 with one `error:` line naming the field, no pydantic dump."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "README.md").write_text("content\n")
    out = tmp_path / "out"

    result = runner.invoke(
        app,
        ["compile", str(src), "--name", "Bad_Slug!", "--out", str(out)],
    )

    assert result.exit_code == 1
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "error:" in result.output
    assert "name" in result.output
    assert "Traceback" not in result.output
    assert "validation error" not in result.output
    assert not out.exists()


def test_compile_llm_runtime_error_is_bounded_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--llm` raising RuntimeError (e.g. no API key): exit 1, one `error:` line, no traceback."""
    digillm = pytest.importorskip("digillm")
    src = tmp_path / "src"
    src.mkdir()
    (src / "README.md").write_text("content\n")
    out = tmp_path / "out"

    def raise_runtime(*args: object, **kwargs: object) -> object:
        raise RuntimeError("No LLM API key configured: set LITELLM_PROXY_API_KEY")

    monkeypatch.setattr(digillm, "completion", raise_runtime)

    result = runner.invoke(
        app,
        ["compile", str(src), "--name", "acme-sdk", "--out", str(out), "--llm"],
    )

    assert result.exit_code == 1
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "error:" in result.output
    assert "No LLM API key configured" in result.output
    assert "Traceback" not in result.output
    assert not out.exists()


def test_compile_llm_missing_digillm_is_bounded_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--llm` with digillm unavailable: exit 1, one `error:` line, no traceback."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "README.md").write_text("content\n")
    out = tmp_path / "out"

    monkeypatch.setitem(sys.modules, "digillm", None)

    result = runner.invoke(
        app,
        ["compile", str(src), "--name", "acme-sdk", "--out", str(out), "--llm"],
    )

    assert result.exit_code == 1
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "error:" in result.output
    assert "Traceback" not in result.output
    assert not out.exists()
