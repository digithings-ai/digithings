"""The workspace config loader owns discovery and every typed default.

Discovery is the rule the four workspace commands share: an explicit
`--workspace`, else the nearest ancestor holding `digidev.toml`, else the
nearest ancestor holding the existing workspace marker. `workspace.json` is
read for compatibility and never written here.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import config  # noqa: E402


def write_toml(root, text=""):
    (root / "digidev.toml").write_text(text, encoding="utf-8")
    return root / "digidev.toml"


def write_marker(root, payload=None):
    marker = root / ".digidev-workspace"
    marker.mkdir(exist_ok=True)
    data = payload if payload is not None else {"workspace_root": str(root)}
    (marker / "workspace.json").write_text(json.dumps(data), encoding="utf-8")
    return marker / "workspace.json"


def test_find_workspace_prefers_toml_in_nearest_ancestor(tmp_path):
    root = tmp_path / "ws"
    (root / "nested" / "deeper").mkdir(parents=True)
    write_toml(root)

    assert config.find_workspace(root / "nested" / "deeper") == root.resolve()


def test_find_workspace_falls_back_to_workspace_marker(tmp_path):
    root = tmp_path / "ws"
    (root / "nested").mkdir(parents=True)
    write_marker(root)

    assert config.find_workspace(root / "nested") == root.resolve()


def test_find_workspace_returns_none_when_nothing_marks_the_tree(tmp_path):
    (tmp_path / "plain").mkdir()
    assert config.find_workspace(tmp_path / "plain") is None


def test_load_defaults_when_the_toml_is_empty(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    write_toml(root, "")

    loaded = config.load(root)

    assert loaded.root == root.resolve()
    assert loaded.instruction_root == Path("POLICY.md")
    assert loaded.changelog == Path("docs/INSTRUCTION-CHANGELOG.md")
    assert loaded.budgets == {"policy": 80, "pages": 120}
    assert loaded.never_compact == []
    assert loaded.source == "digidev.toml"


def test_load_reads_toml_values(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    write_toml(
        root,
        "\n".join(
            [
                'instruction_root = "INSTRUCTIONS.md"',
                'changelog = "records/CHANGELOG.md"',
                'never_compact = ["POLICY.md", "docs/authority.md"]',
                "[budgets]",
                "policy = 60",
                "pages = 90",
            ]
        ),
    )

    loaded = config.load(root)

    assert loaded.instruction_root == Path("INSTRUCTIONS.md")
    assert loaded.changelog == Path("records/CHANGELOG.md")
    assert loaded.never_compact == ["POLICY.md", "docs/authority.md"]
    assert loaded.budgets == {"policy": 60, "pages": 90}


def test_load_reads_workspace_json_without_writing_it(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    write_toml(root, "")
    marker = write_marker(root, {"workspace_root": str(root), "project_allowlist": ["one"]})
    before = marker.read_bytes()

    loaded = config.load(root)

    assert loaded.workspace is not None
    assert loaded.workspace["project_allowlist"] == ["one"]
    assert loaded.workspace_json == marker.resolve()
    assert marker.read_bytes() == before


def test_load_accepts_the_marker_alone_for_compatibility(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    write_marker(root)

    loaded = config.load(root)

    assert loaded.source == "workspace.json"
    assert loaded.workspace is not None


def test_missing_config_is_an_actionable_error_naming_the_toml(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()

    with pytest.raises(config.ConfigError) as caught:
        config.load(root)

    message = str(caught.value)
    assert "digidev.toml" in message
    assert str(root.resolve()) in message


def test_workspace_flag_must_be_an_existing_directory(tmp_path):
    with pytest.raises(config.ConfigError) as caught:
        config.load(tmp_path / "absent")
    assert "not a directory" in str(caught.value)


def test_invalid_toml_is_a_config_error_naming_the_file(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    write_toml(root, "instruction_root = [unclosed\n")

    with pytest.raises(config.ConfigError) as caught:
        config.load(root)

    assert "digidev.toml" in str(caught.value)


def test_absolute_paths_are_rejected(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    write_toml(root, 'instruction_root = "/etc/POLICY.md"\n')

    with pytest.raises(config.ConfigError) as caught:
        config.load(root)

    assert "relative" in str(caught.value)


def test_budget_overrides_are_parsed_and_validated(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    write_toml(root, "")

    loaded = config.load(root, budgets=["policy=50", "pages=70"])
    assert loaded.budgets == {"policy": 50, "pages": 70}

    with pytest.raises(config.ConfigError):
        config.load(root, budgets=["policy"])
    with pytest.raises(config.ConfigError):
        config.load(root, budgets=["policy=0"])
    with pytest.raises(config.ConfigError):
        config.load(root, budgets=["unknown=10"])
