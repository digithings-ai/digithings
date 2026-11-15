"""Published digisearch selections must not install tld.

digithings#134. The image Dockerfile and the R5 stack input both enable
``web-search``. ``tld`` arrives only through ``trafilatura`` -> ``courlan``.
That package belongs on ``web-extract``, which neither selection enables.
"""

from __future__ import annotations

import importlib.util
import re
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
PYPROJECT = REPO / "digisearch" / "pyproject.toml"
DOCKERFILE = REPO / "digisearch" / "Dockerfile"
LOCK = REPO / "uv.lock"
GENERATOR = REPO / "scripts" / "package_r5_image_inputs.py"
FORBIDDEN = frozenset({"trafilatura", "courlan", "tld"})
_NAME = re.compile(r'name = "([^"]+)"')
_EDITABLE = re.compile(r'-e\s+"\.\[([^\]]+)\]"')
_EXPORT_EXTRA = re.compile(r"--extra\s+(\S+)")


def _extras() -> dict[str, list[str]]:
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    return data["project"]["optional-dependencies"]


def _names(requirements: list[str]) -> set[str]:
    names: set[str] = set()
    for requirement in requirements:
        names.add(requirement.split("[", 1)[0].split(">", 1)[0].split("=", 1)[0].strip())
    return names


def _dockerfile_commands() -> list[str]:
    """Comment-stripped Dockerfile commands, with ``\\`` continuations joined."""
    commands: list[str] = []
    pending = ""
    for raw in DOCKERFILE.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not pending and stripped.startswith("#"):
            continue
        piece = f"{pending} {stripped}".strip() if pending else stripped
        if piece.endswith("\\"):
            pending = piece[:-1].rstrip()
            continue
        pending = ""
        if piece:
            commands.append(piece)
    if pending:
        raise AssertionError("digisearch Dockerfile ends on a dangling continuation")
    return commands


def _dockerfile_extras() -> set[str]:
    """Extras on the image's own ``-e ".[...]"`` install, matched to ``uv export``."""
    install: set[str] | None = None
    export: set[str] | None = None
    for command in _dockerfile_commands():
        editable = _EDITABLE.search(command)
        if editable is not None and "digisearch[" not in command:
            install = {item.strip() for item in editable.group(1).split(",") if item.strip()}
        if "uv export" in command and "--package digisearch" in command:
            export = set(_EXPORT_EXTRA.findall(command))
    if install is None:
        raise AssertionError("digisearch Dockerfile has no published extra install")
    if export is None:
        raise AssertionError("digisearch Dockerfile has no uv export of the published extras")
    assert install == export, (
        f"Dockerfile install extras {sorted(install)} differ from uv export {sorted(export)}"
    )
    return install


def _stack_extras() -> set[str]:
    spec = importlib.util.spec_from_file_location("package_r5_image_inputs", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for package, extras in module.STACK_PACKAGES:
        if package == "digisearch":
            return set(extras)
    raise AssertionError("STACK_PACKAGES has no digisearch entry")


def _digisearch_lock_block() -> str:
    text = LOCK.read_text(encoding="utf-8")
    start = text.find('[[package]]\nname = "digisearch"\n')
    if start < 0:
        raise AssertionError("uv.lock has no digisearch package")
    nxt = text.find("\n[[package]]\n", start + 1)
    return text[start:] if nxt < 0 else text[start:nxt]


def _lock_extra_names(extra: str) -> set[str]:
    block = _digisearch_lock_block()
    marker = f"\n{extra} = [\n"
    start = block.find(marker)
    if start < 0:
        raise AssertionError(f"digisearch lock has no {extra} extra")
    body = block[start : block.find("\n]", start)]
    return set(_NAME.findall(body))


def _package_dependencies() -> dict[str, set[str]]:
    """Direct dependency names for every locked package, extras included."""
    text = LOCK.read_text(encoding="utf-8")
    packages: dict[str, set[str]] = {}
    for raw in text.split("\n[[package]]\n"):
        name_match = re.search(r'^name = "([^"]+)"', raw, re.MULTILINE)
        if name_match is None:
            continue
        packages[name_match.group(1)] = set(_NAME.findall(raw)) - {name_match.group(1)}
    return packages


def _closure(roots: set[str]) -> set[str]:
    graph = _package_dependencies()
    seen: set[str] = set()
    pending = set(roots)
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        pending.update(graph.get(name, set()) - seen)
    return seen


def test_published_selections_do_not_install_tld() -> None:
    extras = _extras()
    assert "web-extract" in extras
    assert "trafilatura" in _names(extras["web-extract"])
    assert FORBIDDEN.isdisjoint(_names(extras["web-search"]))
    for selection in (_dockerfile_extras(), _stack_extras()):
        assert "web-extract" not in selection
        direct: set[str] = set()
        for extra in selection:
            direct.update(_names(extras[extra]))
            direct.update(_lock_extra_names(extra))
        assert FORBIDDEN.isdisjoint(direct)
        assert FORBIDDEN.isdisjoint(_closure(direct))
