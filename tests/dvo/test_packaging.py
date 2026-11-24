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


def _build_wheel(out_dir: Path) -> Path:
    """Build the real wheel. Skips when the build frontend is not installed."""
    try:
        import build  # noqa: F401  (presence is the check; the CLI runs in a subprocess)
    except ImportError:  # pragma: no cover - depends on the environment
        pytest.skip("`build` is not installed; the wheel cannot be built here")

    out_dir.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "build",
        "--wheel",
        "--no-isolation",
        # setuptools ships its own bdist_wheel; the `wheel` distribution is not installed
        # here and adding it would be a dependency change for the sake of a test.
        "--skip-dependency-check",
        "--outdir",
        str(out_dir),
        str(PACKAGE_DIR),
    ]
    result = subprocess.run(command, capture_output=True, text=True, cwd=REPO_ROOT)
    if result.returncode != 0:  # pragma: no cover - a build failure is the report
        pytest.fail(f"wheel build failed:\n{result.stdout}\n{result.stderr}")
    wheels = sorted(out_dir.glob("digivoice-*.whl"))
    assert wheels, f"no wheel produced in {out_dir}"
    return wheels[-1]


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """The wheel, and a directory holding exactly what installing it writes."""
    work = tmp_path_factory.mktemp("dvo-wheel")
    wheel = _build_wheel(work / "dist")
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
