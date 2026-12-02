"""The published artifact runs: the agent definitions and the checklist ship in the wheel.

``scheduler.default_agents_dir()`` resolved ``Path(__file__).parents[2] / "agents"`` and
``heartbeat_runner._heartbeat_checklist_path()`` ended with
``Path(__file__).parents[2] / "docs"``. Both are the repository directory in a checkout
and the install prefix once installed, and ``digibot/pyproject.toml`` declared no
package-data, so a wheel carried neither.

Measured on the wheel built before the fix: no ``data/agents/*.yaml`` and no
``data/HEARTBEAT.md``. An installed digibot then started with no agents at all —
``load_agent_definitions`` raises ``agents_dir_missing`` — and logged no
``heartbeat_checklist_seen`` event, quietly.

The suite could not see it because every other test imports ``digibot`` from ``src/``,
where the repository layout still exists. These tests import it from the built wheel
instead.

The build runs on a copy of the package, never the worktree: setuptools reuses an
existing ``build/lib``, and a stale tree there ships data files the declaration does
not mention — a guard that green-lights the defect it exists to catch.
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
PACKAGE_DIR = REPO_ROOT / "digibot"
AGENT_MEMBERS = (
    "digibot/data/agents/example-continuous.yaml",
    "digibot/data/agents/example-cron.yaml",
    "digibot/data/agents/web-watch-tick.yaml",
)
CHECKLIST_MEMBER = "digibot/data/HEARTBEAT.md"


def _build_wheel(out_dir: Path, package_dir: Path) -> Path:
    """Build the real wheel with the backend ``pyproject.toml`` declares."""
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
    wheels = sorted(out_dir.glob("digibot-*.whl"))
    assert wheels, f"no wheel produced in {out_dir}"
    return wheels[-1]


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """The wheel, and a directory holding exactly what installing it writes."""
    work = tmp_path_factory.mktemp("dc-wheel")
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
    """Run against the extracted wheel only, with no inherited override."""
    env = dict(os.environ)
    env.pop("DIGIBOT_AGENTS_DIR", None)
    env["DIGI_WORKSPACE"] = str(installed)
    env["PYTHONPATH"] = str(installed)
    return env


def test_wheel_ships_the_agent_definitions_and_checklist(built: tuple[Path, Path]) -> None:
    """No package-data was the root cause; this is the regression guard."""
    wheel, _target = built
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
    missing = [member for member in (*AGENT_MEMBERS, CHECKLIST_MEMBER) if member not in names]
    assert not missing, (
        f"the wheel is missing {missing}; data/agents/*.yaml and data/*.md are not packaged"
    )


def test_installed_layout_resolves_agents_and_checklist(built: tuple[Path, Path]) -> None:
    """The resolvers must find the packaged data, not the checkout.

    ``pages`` is the count of definitions so a resolver that returns an empty directory
    fails here instead of loading nothing and passing.
    """
    _wheel, installed = built
    code = (
        "from digibot.heartbeat_runner import _heartbeat_checklist_path;"
        "from digibot.schedule_schema import load_agent_definitions;"
        "from digibot.scheduler import default_agents_dir;"
        "agents = default_agents_dir();"
        "print(agents);"
        "print(len(load_agent_definitions(agents)));"
        "print(_heartbeat_checklist_path())"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=str(installed),
        env=_clean_env(installed),
    )
    assert result.returncode == 0, result.stderr
    agents_dir, pages, checklist = result.stdout.split()
    assert Path(agents_dir).is_relative_to(installed), (
        f"agents resolved to {agents_dir}, outside the installed layout {installed}"
    )
    assert int(pages) >= 3, f"loaded {pages} agent definitions from the wheel"
    assert Path(checklist).is_relative_to(installed), (
        f"checklist resolved to {checklist}, outside the installed layout {installed}"
    )
