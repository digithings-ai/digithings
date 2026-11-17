"""Public/internal profiles for the agent-surface generator.

WHAT THIS PINS. `agents.yml` declares `/review`, whose body names the board's
agent and run ids and states the merge queue's role-ownership rules, so its
source exists only in the private tree. Without a profile a public checkout has
two bad choices: a missing-source error, or a second `agents.yml` that drifts
from the internal one. The profile keeps one declaration and lets each tree
render only what it ships.

The last test is the one that would catch the divergence coming back: the public
profile must render in a tree where the internal source is absent, and must omit
the command entirely, while the internal profile still requires that source.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "agents_init.py"


def _generator():
    spec = importlib.util.spec_from_file_location("agents_init_profiles", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def generator(monkeypatch):
    module = _generator()
    monkeypatch.delenv(module.PROFILE_ENV, raising=False)
    return module


def test_active_profile_defaults_to_public(generator):
    assert generator.active_profile() == "public"


def test_active_profile_reads_the_environment(generator, monkeypatch):
    monkeypatch.setenv(generator.PROFILE_ENV, "internal")
    assert generator.active_profile() == "internal"


def test_explicit_profile_beats_the_environment(generator, monkeypatch):
    monkeypatch.setenv(generator.PROFILE_ENV, "internal")
    assert generator.active_profile("public") == "public"


def test_unknown_profile_is_refused(generator):
    with pytest.raises(SystemExit):
        generator.active_profile("everything")


def test_public_profile_drops_internal_only_entries(generator):
    cfg = {
        "claude_code_surface": {
            "subagents": [{"name": "router"}],
            "skills": [{"name": "triage", "internal_only": True}],
            "commands": [
                {"name": "/spec", "path": ".claude/commands/spec.md"},
                {"name": "/review", "path": ".claude/commands/review.md", "internal_only": True},
            ],
        }
    }

    public = generator.apply_profile(cfg, "public")
    assert [c["name"] for c in public["claude_code_surface"]["commands"]] == ["/spec"]
    assert public["claude_code_surface"]["skills"] == []
    assert [s["name"] for s in public["claude_code_surface"]["subagents"]] == ["router"]


def test_internal_profile_keeps_every_declared_entry(generator):
    cfg = {
        "claude_code_surface": {
            "commands": [
                {"name": "/spec", "path": ".claude/commands/spec.md"},
                {"name": "/review", "path": ".claude/commands/review.md", "internal_only": True},
            ]
        }
    }

    internal = generator.apply_profile(cfg, "internal")
    assert [c["name"] for c in internal["claude_code_surface"]["commands"]] == ["/spec", "/review"]


def test_public_profile_renders_without_the_internal_source(generator, tmp_path, monkeypatch):
    """The load-bearing case: no internal source, public profile, no failure."""
    sources = tmp_path / "agents" / "sources"
    (sources / "commands").mkdir(parents=True)
    (sources / "subagents").mkdir(parents=True)
    (sources / "commands" / "spec.md").write_text("# spec\n", encoding="utf-8")

    manifest = tmp_path / "agents.yml"
    manifest.write_text(
        yaml.safe_dump(
            {
                "claude_code_surface": {
                    "subagents": [],
                    "skills": [],
                    "commands": [
                        {"name": "/spec", "path": ".claude/commands/spec.md"},
                        {"name": "/review", "path": ".claude/commands/review.md", "internal_only": True},
                    ],
                }
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(generator, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(generator, "CONFIG_PATH", manifest)
    monkeypatch.setattr(generator, "SOURCES_ROOT", sources)

    public_cfg = generator.apply_profile(generator.load_config(), "public")
    rendered = generator.collect_claude_outputs(public_cfg)
    assert [p.relative_to(tmp_path).as_posix() for p, _ in rendered] == [".claude/commands/spec.md"]

    internal_cfg = generator.apply_profile(generator.load_config(), "internal")
    with pytest.raises(SystemExit):
        generator.collect_claude_outputs(internal_cfg)


def test_shipped_manifest_declares_review_as_internal_only(generator):
    """The public tree's own declaration, not a fixture."""
    cfg = generator.apply_profile(generator.load_config(), "internal")
    commands = cfg["claude_code_surface"]["commands"]
    review = [c for c in commands if c["name"] == "/review"]
    assert len(review) == 1, "agents.yml must keep exactly one /review declaration"
    assert review[0]["internal_only"] is True

    public_names = [c["name"] for c in generator.apply_profile(generator.load_config(), "public")["claude_code_surface"]["commands"]]
    assert "/review" not in public_names
    # Pinned deliberately: a wrong `internal_only` marker on any other entry would
    # drop it from all three adapters with no error, and only this assertion makes
    # that a failing test instead of a quiet shrinkage of the public surface.
    assert set(public_names) == {
        "/normalize",
        "/spec",
        "/task",
        "/opsx-propose",
        "/opsx-apply",
        "/opsx-archive",
    }, f"public command surface changed unexpectedly: {sorted(public_names)}"
    assert not (generator.SOURCES_ROOT / "commands" / "review.md").exists(), (
        "the public tree must not carry the internal /review source"
    )
