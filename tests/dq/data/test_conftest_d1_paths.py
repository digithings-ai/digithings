"""Wrangler resolution in the local D1 fixture must be portable, and absence must skip.

Refs digithings#216: the fixture used to hard-code one developer's absolute path,
which broke every other machine and published a personal username.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

CONFTEST = Path(__file__).resolve().parent / "conftest_d1.py"

# Assembled from parts so this guard file does not itself trip a personal-path grep.
PERSONAL_HOME = "/" + "Users" + "/"
PERSONAL_HOME_WINDOWS = "C:" + "\\" + "Users" + "\\"


def _conftest_source():
    return CONFTEST.read_text(encoding="utf-8")


def _runtime_assignment():
    tree = ast.parse(_conftest_source())
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(t, ast.Name) and t.id == "runtime" for t in node.targets):
            return node
    raise AssertionError("no `runtime = ...` assignment found in conftest_d1.py")


def test_no_personal_absolute_path_in_source():
    offending = [
        f"line {number}: {line.strip()}"
        for number, line in enumerate(_conftest_source().splitlines(), start=1)
        if PERSONAL_HOME in line
    ]
    assert offending == []
    assert PERSONAL_HOME_WINDOWS not in _conftest_source()


def _resolver_function():
    tree = ast.parse(_conftest_source())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "resolve_wrangler_runtime":
            return node
    raise AssertionError("missing resolve_wrangler_runtime helper")


def testresolve_wrangler_runtime_is_repo_relative_or_which_based():
    assignment = _runtime_assignment()
    names = {n.id for n in ast.walk(assignment) if isinstance(n, ast.Name)}
    calls = {
        n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        for n in ast.walk(assignment)
        if isinstance(n, ast.Call)
    }
    assert "root" in names, "wrangler must resolve from the repo root"
    assert "resolve_wrangler_runtime" in calls, "resolution must go through the portable helper"

    resolver = _resolver_function()
    resolver_calls = {
        n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        for n in ast.walk(resolver)
        if isinstance(n, ast.Call)
    }
    literals = {
        n.value
        for n in ast.walk(resolver)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }
    assert "which" in resolver_calls, "must fall back to shutil.which"
    assert "node_modules" in literals
    assert not any(value.startswith("/") for value in literals), literals


def test_repo_relative_binary_wins_over_path(monkeypatch, tmp_path):
    module = importlib.import_module("tests.dq.data.conftest_d1")
    resolver = getattr(module, "resolve_wrangler_runtime", None)
    assert resolver is not None, "missing resolve_wrangler_runtime helper"
    binary = tmp_path / "node_modules" / ".bin" / "wrangler"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(
        module.shutil, "which", lambda name: pytest.fail("which() must not win over the repo copy")
    )
    assert resolver(tmp_path) == binary


def test_falls_back_to_which_when_repo_copy_absent(monkeypatch, tmp_path):
    module = importlib.import_module("tests.dq.data.conftest_d1")
    resolver = getattr(module, "resolve_wrangler_runtime", None)
    assert resolver is not None, "missing resolve_wrangler_runtime helper"
    monkeypatch.setattr(
        module.shutil, "which", lambda name: "/opt/bin/wrangler" if name == "wrangler" else None
    )
    assert resolver(tmp_path) == Path("/opt/bin/wrangler")


def test_d1_fixture_skips_without_wrangler(monkeypatch):
    module = importlib.import_module("tests.dq.data.conftest_d1")
    fixture = getattr(module.local_d1_client, "__wrapped__", module.local_d1_client)
    monkeypatch.setattr(module, "resolve_wrangler_runtime", lambda root: None)
    with pytest.raises(pytest.skip.Exception) as caught:
        next(fixture())
    assert "wrangler" in str(caught.value).lower()


def test_no_fail_on_missing_wrangler():
    source = _conftest_source()
    assert "pytest.skip(" in source
    assert "existing Wrangler binary absent" not in source
