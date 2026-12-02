"""The published artifact runs: the rewrite catalog ships inside the wheel.

Release QA caught this on the built wheel for #87 rows 1 and 2: ``pip install`` of
``digivoice-0.1.0-py3-none-any.whl`` produced a CLI where **every** command, ``--version``
included, died at import with ``FileNotFoundError: digivoice rewrite-model catalog not
found at <prefix>/config/digivoice-rewrite-models.json``. The catalog was resolved as
``Path(__file__).parents[3] / "config"``, which is the repository root in a checkout and
the install prefix once installed, and the wheel shipped no JSON at all.

The suite could not see it because every existing test imports ``digivoice`` from ``src/``,
where the repository layout still exists. These tests import it from the built wheel
instead: extraction is what an install of a pure-Python wheel writes into site-packages,
so it reproduces the reported layout without needing pip, uv, or a network.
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
PACKAGE_DIR = REPO_ROOT / "digivoice"
PACKAGE_SOURCE = PACKAGE_DIR / "src" / "digivoice"
CATALOG_NAME = "digivoice-rewrite-models.json"
CATALOG_MEMBER = f"digivoice/data/{CATALOG_NAME}"


def _build_wheel(out_dir: Path, package_dir: Path) -> Path:
    """Build the real wheel with setuptools, the backend ``pyproject.toml`` declares.

    Calling the backend directly instead of going through the ``build`` frontend keeps
    this test from depending on a tool that is not a declared dev dependency: setuptools
    is present wherever the package can be built at all, so the guard cannot silently
    skip and let the root cause come back unseen.

    ``package_dir`` is a copy, never the checkout: setuptools reuses an existing
    ``build/lib`` and ships whatever is already in it, so building in the worktree made
    these tests pass on a tree where an earlier build had left the data files behind —
    a guard that green-lights the defect it exists to catch.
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
    wheels = sorted(out_dir.glob("digivoice-*.whl"))
    assert wheels, f"no wheel produced in {out_dir}"
    return wheels[-1]


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """The wheel, and a directory holding exactly what installing it writes."""
    work = tmp_path_factory.mktemp("dvo-wheel")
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


def _clean_env(installed: Path) -> dict[str, str]:
    """Run against the extracted wheel only, with no inherited config override."""
    env = dict(os.environ)
    env.pop("DIGI_CONFIG_PATH", None)
    env["PYTHONPATH"] = str(installed)
    return env


def test_wheel_ships_the_rewrite_catalog(built: tuple[Path, Path]) -> None:
    """No JSON in the wheel was the root cause; this is the regression guard."""
    wheel, _target = built
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
    assert CATALOG_MEMBER in names, (
        f"{CATALOG_MEMBER} is not in the wheel; data/*.json is not packaged"
    )
    assert any(name.endswith(".json") for name in names), "the wheel contains no JSON at all"


def test_packaged_catalog_matches_the_repository_copy() -> None:
    """Two copies exist for two consumers, so a test has to keep them identical.

    ``config/`` holds the copy the repository tools read through ``DIGI_CONFIG_PATH``;
    ``digivoice/src/digivoice/data/`` is the one that travels in the wheel. They must not
    drift — a model added to one and not the other ships a catalog its author never saw.
    """
    repository_copy = REPO_ROOT / "config" / CATALOG_NAME
    packaged_copy = PACKAGE_SOURCE / "data" / CATALOG_NAME
    assert repository_copy.is_file(), f"missing {repository_copy}"
    assert packaged_copy.is_file(), f"missing {packaged_copy}"
    assert packaged_copy.read_bytes() == repository_copy.read_bytes(), (
        "the packaged rewrite catalog and config/ have drifted; update both"
    )


def test_installed_layout_resolves_the_packaged_catalog(built: tuple[Path, Path]) -> None:
    """The resolver must find the catalog in an installed layout, not the checkout.

    Pre-fix this printed a path under the install prefix and then raised
    ``FileNotFoundError``; post-fix it prints a path inside the extracted wheel.
    """
    _wheel, installed = built
    code = (
        "import digivoice.catalog as catalog;"
        "print(catalog._resolve_rewrite_catalog());"
        "print(catalog.default_rewrite_model().id)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=str(installed),
        env=_clean_env(installed),
    )
    assert result.returncode == 0, result.stderr
    resolved, model_id = result.stdout.split()
    assert Path(resolved).is_relative_to(installed), (
        f"resolved {resolved}, which is outside the installed layout {installed}"
    )
    assert model_id


def test_installed_layout_prints_version(built: tuple[Path, Path]) -> None:
    """``digivoice --version`` on an installed artifact — the exact Release QA failure."""
    _wheel, installed = built
    result = subprocess.run(
        [sys.executable, "-m", "digivoice", "--version"],
        capture_output=True,
        text=True,
        cwd=str(installed),
        env=_clean_env(installed),
    )
    assert result.returncode == 0, f"exit {result.returncode}:\n{result.stderr}"
    assert result.stdout.strip().startswith("digivoice "), result.stdout
    assert "Traceback" not in result.stderr, result.stderr


ADAPTER_MEMBER = "digivoice/data/hammerspoon/"
ADAPTER_FILES = (
    "theme_registry.json",
    "init.lua",
    "banner_core.lua",
    "hotkeys.lua",
    "assets/digivoice-mark.png",
)


def test_wheel_ships_the_hammerspoon_adapter(built: tuple[Path, Path]) -> None:
    """#366: the adapter lived outside ``src/``, so no wheel ever carried it.

    ``themes.py`` reads ``theme_registry.json`` and ``install`` copies the lua, but both
    resolved through ``Path(__file__).parents[2]`` — the repository directory in a
    checkout, and nothing at all once installed. The wheel is the only place this is
    visible, so the assertion is on the wheel's member list.
    """
    wheel, _target = built
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
    missing = [name for name in ADAPTER_FILES if f"{ADAPTER_MEMBER}{name}" not in names]
    assert not missing, (
        f"the wheel is missing {missing} under {ADAPTER_MEMBER}; data/hammerspoon/* is not packaged"
    )


def test_installed_layout_resolves_the_adapter_and_its_theme_registry(
    built: tuple[Path, Path],
) -> None:
    """Both consumers resolve from an installed layout, not the checkout.

    The registry is read at theme resolve time and the adapter directory is walked by
    ``install``; resolving either through the repository path works only while the
    source tree is beside the package.
    """
    _wheel, installed = built
    code = (
        "from digivoice import themes;"
        "from digivoice.install import adapter_source_dir;"
        "print(themes._registry_path());"
        "print(themes.resolve_theme('vesper', 'dark', system_dark=True).bg);"
        "print(adapter_source_dir());"
        "print(','.join(sorted(p.name for p in adapter_source_dir().glob('*.lua'))))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=str(installed),
        env=_clean_env(installed),
    )
    assert result.returncode == 0, result.stderr
    registry, background, adapter_dir, lua = result.stdout.split()
    assert Path(registry).is_relative_to(installed), (
        f"registry resolved to {registry}, outside the installed layout {installed}"
    )
    assert background.startswith("#"), f"unexpected theme colour {background!r}"
    assert Path(adapter_dir).is_relative_to(installed), (
        f"adapter resolved to {adapter_dir}, outside the installed layout {installed}"
    )
    assert set(lua.split(",")) >= {"init.lua", "banner_core.lua", "hotkeys.lua"}
