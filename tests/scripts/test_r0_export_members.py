import json
from pathlib import Path

import pytest

from scripts.r0_export.members import (
    check_members,
    load_members,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / "config" / "r0-export-members.json"


@pytest.mark.unit
def test_wheels_are_exactly_nine_and_names_unique():
    m = load_members(CONFIG)
    assert len(m.wheels) == 9
    names = [w.name for w in m.wheels]
    assert len(set(names)) == len(names)


@pytest.mark.unit
def test_membership_matches_workspace():
    m = load_members(CONFIG)
    assert check_members(REPO_ROOT, m) == []


@pytest.mark.unit
def test_npm_closure_includes_every_workspace_dependency(tmp_path):
    # synthetic repo
    (tmp_path / "apps" / "digichat").mkdir(parents=True)
    (tmp_path / "apps" / "digichat" / "package.json").write_text(
        json.dumps({"name": "digichat", "dependencies": {"@digithings-ai/ui": "*"}})
    )
    (tmp_path / "packages" / "ui").mkdir(parents=True)
    (tmp_path / "packages" / "ui" / "package.json").write_text(
        json.dumps(
            {
                "name": "@digithings-ai/ui",
                "version": "0.3.0",
                "dependencies": {"@digithings-ai/perf-math": "0.1.0"},
            }
        )
    )
    (tmp_path / "packages" / "perf-math").mkdir(parents=True)
    (tmp_path / "packages" / "perf-math" / "package.json").write_text(
        json.dumps({"name": "@digithings-ai/perf-math", "version": "0.1.0"})
    )
    # member config without perf-math
    cfg = {
        "wheels": [],
        "npm": [
            {
                "name": "@digithings-ai/ui",
                "version": "0.3.0",
                "workspace": "packages/ui",
                "reason": "public",
            },
        ],
        "files": [
            {"id": "app-source", "role": "app-source", "source": "apps/digichat"},
        ],
    }
    cfg_path = tmp_path / "members.json"
    cfg_path.write_text(json.dumps(cfg))
    members = load_members(cfg_path)
    errs = check_members(tmp_path, members)
    assert "closure_gap:@digithings-ai/perf-math" in errs


@pytest.mark.unit
def test_obsolete_names_rejected(tmp_path):
    (tmp_path / "packages" / "x").mkdir(parents=True)
    (tmp_path / "packages" / "x" / "package.json").write_text(
        json.dumps({"name": "@digithings-ai/x", "version": "1"})
    )
    cfg = {
        "wheels": [],
        "npm": [
            {
                "name": "@digithings-ai/design",
                "version": "1",
                "workspace": "packages/x",
                "reason": "x",
            },
            {
                "name": "@digithings-ai/hero-banner",
                "version": "1",
                "workspace": "packages/x",
                "reason": "x",
            },
            {
                "name": "@digithings-ai/digichat-ui",
                "version": "1",
                "workspace": "packages/x",
                "reason": "x",
            },
        ],
        "files": [],
    }
    cfg_path = tmp_path / "members.json"
    cfg_path.write_text(json.dumps(cfg))
    members = load_members(cfg_path)
    errs = check_members(tmp_path, members)
    for name in [
        "@digithings-ai/design",
        "@digithings-ai/hero-banner",
        "@digithings-ai/digichat-ui",
    ]:
        assert f"unknown_workspace:{name}" in errs


@pytest.mark.unit
def test_extra_not_declared_rejected(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "pyproject.toml").write_text(
        '[project]\nname = "digibase"\nversion = "0.1.0"\n'
    )
    cfg = {
        "wheels": [{"name": "digibase", "version": "0.1.0", "extras": ["nope"], "path": "pkg"}],
        "npm": [],
        "files": [],
    }
    cfg_path = tmp_path / "members.json"
    cfg_path.write_text(json.dumps(cfg))
    members = load_members(cfg_path)
    errs = check_members(tmp_path, members)
    assert "unknown_extra:digibase:nope" in errs


@pytest.mark.unit
def test_file_role_must_be_one_of_the_schema_roles(tmp_path):
    (tmp_path / "apps" / "digichat").mkdir(parents=True)
    (tmp_path / "apps" / "digichat" / "keep.txt").write_text("ok")
    cfg = {
        "wheels": [],
        "npm": [],
        "files": [
            {"id": "app-source", "role": "notes", "source": "apps/digichat"},
        ],
    }
    cfg_path = tmp_path / "members.json"
    cfg_path.write_text(json.dumps(cfg))
    errs = check_members(tmp_path, load_members(cfg_path))
    assert "invalid_role:app-source:notes" in errs


@pytest.mark.unit
def test_missing_git_is_not_a_clean_check(tmp_path):
    cfg_path = tmp_path / "members.json"
    cfg_path.write_text(json.dumps({"wheels": [], "npm": [], "files": []}))
    errs = check_members(tmp_path, load_members(cfg_path))
    assert errs == ["git_unavailable"]
