"""The installed artifact imports: digigraph's required config ships inside the wheel.

`model-policy.json` and `byok-providers.json` are read at **import** time and are
fail-loud, so before #364 an installed digigraph died on `import digigraph` with
`FileNotFoundError: Model policy file not found at <prefix>/config/model-policy.json`
unless the operator set `DIGI_CONFIG_PATH`. Both were resolved as
`Path(__file__).parents[3] / "config"`, which is the repository root in a checkout and the
install prefix once installed, and the wheel carried no config at all.

The rest of the suite cannot see this: every other test imports `digigraph` from `src/`,
where the repository layout still exists. These tests import it from the built wheel
instead — extraction is what an install of a pure-Python wheel writes into site-packages,
so the reported layout is reproduced without pip, uv or a network.

The order matters as much as the presence. A packaged copy must never shadow an operator's
file or the copy baked into the container image, so the tests pin both directions.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_DIR = REPO_ROOT / "digigraph"
CONFIG_DIR = REPO_ROOT / "config"
PACKAGED_MEMBER = "digigraph/config/"

#: The three files the resolvers read, and the name each resolver is asked for.
CONFIG_FILES = ("model-policy.json", "byok-providers.json", "mcp_servers.yaml")


def _build_wheel(out_dir: Path, package_dir: Path) -> Path:
    """Build the real wheel with setuptools, the backend ``pyproject.toml`` declares.

    ``package_dir`` is a copy, never the checkout: setuptools reuses an existing
    ``build/lib`` and ships whatever is already in it, which made an earlier guard of this
    shape pass on a tree whose data files came from a previous build.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            f"from setuptools import build_meta; print(build_meta.build_wheel({str(out_dir)!r}))",
        ],
        capture_output=True,
        text=True,
        cwd=str(package_dir),
    )
    if result.returncode != 0:  # pragma: no cover - a build failure is the report
        pytest.fail(f"wheel build failed:\n{result.stdout}\n{result.stderr}")
    wheels = sorted(out_dir.glob("digigraph-*.whl"))
    assert wheels, f"no wheel produced in {out_dir}"
    return wheels[-1]


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """The wheel, and a directory holding exactly what installing it writes."""
    work = tmp_path_factory.mktemp("dg-wheel")
    source = work / "source"
    shutil.copytree(
        PACKAGE_DIR,
        source,
        ignore=shutil.ignore_patterns("build", "dist", "*.egg-info", "__pycache__"),
    )
    wheel = _build_wheel(source / "dist", source)
    target = work / "site-packages"
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(target)
    return wheel, target


def _env(installed: Path, config_dir: Path | None = None) -> dict[str, str]:
    """Run against the extracted wheel only, with no inherited config override."""
    env = dict(os.environ)
    for name in ("DIGI_CONFIG_PATH", "DIGIQUANT_CONFIG_DIR"):
        env.pop(name, None)
    env["PYTHONPATH"] = str(installed)
    if config_dir is not None:
        env["DIGI_CONFIG_PATH"] = str(config_dir)
    return env


def _resolve_all(
    installed: Path, config_dir: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Import the three modules in a child process and print where each file resolved."""
    code = (
        "import digigraph.model_config as model_config;"
        "import digigraph.llm_auth as llm_auth;"
        "from digigraph.orchestration import registry;"
        "print(model_config._MODEL_POLICY_PATH);"
        "print(llm_auth._BYOK_CATALOG_PATH);"
        "print(registry._resolve_mcp_config_path(registry._DEFAULT_MCP_CONFIG))"
    )
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=str(installed),
        env=_env(installed, config_dir),
    )


def test_wheel_ships_the_required_config(built: tuple[Path, Path]) -> None:
    """No config in the wheel was the root cause; this is the regression guard."""
    wheel, _target = built
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
    missing = [name for name in CONFIG_FILES if f"{PACKAGED_MEMBER}{name}" not in names]
    assert not missing, f"the wheel is missing {missing} under {PACKAGED_MEMBER}"


def test_packaged_config_matches_the_repository_copy() -> None:
    """Two copies exist for two consumers, so a test has to keep them identical.

    ``config/`` is what a checkout, the tools and the container image read;
    ``digigraph/src/digigraph/config/`` is what travels in the wheel. If they drift, an
    install ships a policy its author never reviewed — a model added to one and not the
    other is exactly the class of bug this guards.
    """
    for name in CONFIG_FILES:
        repository_copy = CONFIG_DIR / name
        packaged_copy = PACKAGE_DIR / "src" / "digigraph" / "config" / name
        assert repository_copy.is_file(), f"missing {repository_copy}"
        assert packaged_copy.is_file(), f"missing {packaged_copy}"
        assert packaged_copy.read_bytes() == repository_copy.read_bytes(), (
            f"{name} has drifted between config/ and the packaged copy; update both"
        )


def test_installed_layout_resolves_the_packaged_config(built: tuple[Path, Path]) -> None:
    """All three resolvers must work on an installed artifact, without an override."""
    _wheel, installed = built
    result = _resolve_all(installed)
    assert result.returncode == 0, result.stderr
    resolved = result.stdout.split()
    assert len(resolved) == 3, result.stdout
    for path in resolved:
        assert Path(path).is_relative_to(installed), (
            f"resolved {path}, which is outside the installed layout {installed}"
        )
    for path, name in zip(resolved, CONFIG_FILES, strict=True):
        assert Path(path).name == name, f"expected {name}, got {path}"


def test_an_operator_config_directory_still_wins(built: tuple[Path, Path], tmp_path: Path) -> None:
    """The packaged copy is last: an operator's files must never be shadowed by it.

    This is the half of #364 that a "ship the files" fix can break. Option A ships the
    files *and* keeps the operator directory authoritative, so both are asserted.
    """
    _wheel, installed = built
    for name in CONFIG_FILES:
        shutil.copyfile(CONFIG_DIR / name, tmp_path / name)
    result = _resolve_all(installed, tmp_path)
    assert result.returncode == 0, result.stderr
    resolved = result.stdout.split()
    assert len(resolved) == 3, result.stdout
    assert [Path(p).parent for p in resolved] == [tmp_path] * 3, (
        f"the operator directory did not win for all three files: {resolved}"
    )


def test_a_wheel_without_the_config_still_fails_loudly(
    built: tuple[Path, Path], tmp_path: Path
) -> None:
    """Negative control: the guard above must fail when the config is absent.

    Without this, a passing "resolves inside the install" test proves only that *some*
    path came back. Deleting the packaged file has to reproduce the original crash, and
    the message has to name the missing file rather than a silent default.
    """
    _wheel, installed = built
    stripped = tmp_path / "site-packages"
    shutil.copytree(installed, stripped)
    (stripped / "digigraph" / "config" / "model-policy.json").unlink()
    result = _resolve_all(stripped)
    assert result.returncode != 0, "import succeeded with no packaged model-policy.json"
    assert "FileNotFoundError" in result.stderr, result.stderr
    assert "model-policy.json" in result.stderr, result.stderr
