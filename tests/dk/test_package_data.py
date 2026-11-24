"""Every non-Python file inside a package must be declared as package data.

``digikey/src/digikey/store/d1_schema.sql`` is read at runtime by
``store/d1_store.py`` through ``Path(__file__).with_name(...)``. It sits inside
the package directory, so it looks shipped — but setuptools includes no data file
in a wheel unless it is declared, and the wheel carried no package-data at all.
Measured on the wheel built from ``develop`` before the fix: 40 members, zero
data files, ``d1_store.py`` present and ``d1_schema.sql`` missing, so a
``pip install`` of digikey could not initialise the D1 store.

A file that is only reachable from a source checkout is the defect this guards
against, and it is invisible from a test run inside the repo: the file is right
there. So the guard is static — it compares what is inside ``src/`` against what
``pyproject.toml`` declares — plus one check that the loader's path resolves.

A test that builds the wheel would be the stronger check, and it is what caught
this; it is not used here because it needs a build backend available in the unit
job.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from digikey.store import d1_store

DIGIKEY = Path(__file__).resolve().parents[2] / "digikey"
SRC = DIGIKEY / "src"
PYPROJECT = DIGIKEY / "pyproject.toml"
BUILD_DIRS = frozenset({"__pycache__", "build", "dist"})


def _declared_patterns() -> dict[str, list[str]]:
    data = tomllib.loads(PYPROJECT.read_text())
    declared = data.get("tool", {}).get("setuptools", {}).get("package-data")
    assert declared, (
        "digikey declares no [tool.setuptools.package-data]; any data file inside "
        "src/digikey is then silently dropped from the wheel"
    )
    return {package: list(patterns) for package, patterns in declared.items()}


def _package_of(path: Path) -> tuple[str, str]:
    """Return (dotted package of the file's own directory, path relative to it)."""
    parts: list[str] = []
    directory = path.parent
    package_dir = directory
    while (directory / "__init__.py").is_file() and directory != SRC:
        parts.append(directory.name)
        directory = directory.parent
    relative = path.relative_to(package_dir).as_posix()
    package = ".".join(reversed(parts))
    return package, relative


def _package_roots() -> set[str]:
    return {
        entry.name
        for entry in SRC.iterdir()
        if entry.is_dir() and (entry / "__init__.py").is_file()
    }


def _data_files() -> list[tuple[Path, str, str]]:
    """(path, dotted package, path relative to that package) for data under src/.

    Build output is skipped: a local ``python -m build`` leaves an
    ``src/digikey.egg-info/`` directory behind, and its files are not inside a
    package, so they would be reported as undeclared. Files under a package root
    that sit outside every importable package are *kept*, with an empty package
    name, because setuptools cannot ship them and the guard must say so rather
    than skip them.
    """
    roots = _package_roots()
    found = []
    for path in SRC.rglob("*"):
        if not path.is_file() or path.suffix == ".py":
            continue
        if any(part in BUILD_DIRS or part.endswith(".egg-info") for part in path.parts):
            continue
        if path.relative_to(SRC).parts[0] not in roots:
            continue
        package, relative = _package_of(path)
        found.append((path, package, relative))
    return sorted(found)


def _matches(relative: str, pattern: str) -> bool:
    """setuptools matches package-data patterns with glob, where ``*`` stops at ``/``.

    ``fnmatch`` would let ``*`` cross a directory separator, so a bare ``"*"``
    pattern would appear to cover a nested file that setuptools does not ship.
    """
    out: list[str] = []
    index = 0
    while index < len(pattern):
        if pattern.startswith("**", index):
            out.append(".*")
            index += 2
        elif pattern[index] == "*":
            out.append("[^/]*")
            index += 1
        elif pattern[index] == "?":
            out.append("[^/]")
            index += 1
        else:
            out.append(re.escape(pattern[index]))
            index += 1
    return re.fullmatch("".join(out), relative) is not None


def test_every_file_inside_a_package_is_declared_as_package_data() -> None:
    declared = _declared_patterns()
    undeclared = []
    for path, package, relative in _data_files():
        patterns = declared.get(package, []) if package else []
        if package and any(_matches(relative, pattern) for pattern in patterns):
            continue
        shown = path.relative_to(SRC).as_posix()
        if package:
            undeclared.append(f"{shown} (no pattern for {package}:{relative})")
        else:
            undeclared.append(f"{shown} (outside any package, so it cannot ship)")
    assert not undeclared, (
        "these files are inside src/ but no [tool.setuptools.package-data] pattern "
        "ships them, so they are absent from the wheel: " + repr(undeclared)
    )


def test_the_d1_schema_is_declared() -> None:
    """Name the file this guard exists for, so a rename cannot silently pass."""
    declared = _declared_patterns()
    assert "d1_schema.sql" in declared.get("digikey.store", []), (
        "digikey.store must declare d1_schema.sql; the D1 store reads it from beside d1_store.py"
    )


def test_the_d1_schema_the_store_opens_exists() -> None:
    """The runtime contract: the path the store resolves is a real file."""
    assert d1_store._SCHEMA_PATH.name == "d1_schema.sql"
    assert d1_store._SCHEMA_PATH.is_file(), (
        f"{d1_store._SCHEMA_PATH} does not exist; the D1 store cannot initialise"
    )


def test_a_bare_star_does_not_match_across_directories() -> None:
    """Guard the matcher itself: the difference from fnmatch is the point."""
    assert _matches("d1_schema.sql", "*.sql")
    assert not _matches("nested/d1_schema.sql", "*.sql")
    assert _matches("nested/d1_schema.sql", "**/*.sql")
    assert _matches("d1_schema.sql", "d1_schema.sql")
