"""The compact engine: measure, propose, and only ever write through a guard.

Every test here is about one promise: a rule the owner wrote is either kept
byte-for-byte or re-expressed shorter, never silently deleted. The keep fence
and the never_compact list are the two absolute exemptions; the writer is the
only path to disk and it refuses anything else.
"""

import errno
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin" / "digidev"
sys.path.insert(0, str(ROOT / "lib"))

import compact  # noqa: E402

import config  # noqa: E402

FORBIDDEN = [
    r"/Users/",
    r"~/",
    r"\bapollo\b",
    r"\bgaia\b",
    r"\bzeus\b",
    r"\bdatatap\b",
    r"\bdigithings\b",
    r"\b(claude|gpt|gemini|deepseek|glm|grok|sonnet|opus|haiku|llama|mistral)\b",
    r"\bsk-[A-Za-z0-9]",
    r"\bghp_",
    r"github_pat_",
]

TOML = "\n".join(
    [
        'instruction_root = "POLICY.md"',
        'changelog = "docs/INSTRUCTION-CHANGELOG.md"',
        "[budgets]",
        "policy = 80",
        "pages = 120",
    ]
)

POLICY = """# Policy

- Never push to a protected branch.
- Run the local gate before review.

See [the profile](docs/page-one.md).
"""

PAGE_ONE = """# Page one

- Keep one rule here.
- Keep one rule here.

[Next](page-two.md).
"""

PAGE_TWO = """# Page two

- A rule for page two.
- A rule for page two.
"""


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.delenv("DIGIDEV_HOME", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    return path


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "ws"
    (root / ".digidev-workspace").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "private").mkdir()
    (root / "other").mkdir()
    (root / "digidev.toml").write_text(TOML, encoding="utf-8")
    (root / ".digidev-workspace" / "workspace.json").write_text(
        json.dumps({"workspace_root": str(root)}), encoding="utf-8"
    )
    (root / "docs" / "INSTRUCTION-CHANGELOG.md").write_text("", encoding="utf-8")
    (root / "POLICY.md").write_text(POLICY, encoding="utf-8")
    (root / "docs" / "page-one.md").write_text(PAGE_ONE, encoding="utf-8")
    (root / "docs" / "page-two.md").write_text(PAGE_TWO, encoding="utf-8")
    (root / "private" / "secret.md").write_text(
        "# Private\n\n- never compact   this file.\n- never compact   this file.\n",
        encoding="utf-8",
    )
    (root / "other" / "unlinked.md").write_text(
        "# Unlinked\n\n- not part of the instruction set.\n", encoding="utf-8"
    )
    return root


@pytest.fixture
def cfg(workspace):
    return config.load(workspace)


@pytest.fixture
def cli(home):
    def run(*args, cwd=None):
        environment = dict(os.environ)
        environment["HOME"] = str(home)
        environment.pop("DIGIDEV_HOME", None)
        environment.pop("PYTHONPATH", None)
        return subprocess.run(
            [sys.executable, str(BIN), *[str(arg) for arg in args]],
            capture_output=True,
            text=True,
            cwd=str(cwd or ROOT),
            env=environment,
            timeout=120,
        )

    return run


def snapshot(root):
    tree = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            tree[str(path.relative_to(root))] = path.read_bytes()
    return tree


def entry_for(plan, name):
    return next(item for item in plan["files"] if item["file"] == name)


def rewrite_config(root, extra):
    """Insert top-level keys before the [budgets] table, where TOML wants them."""
    head, _, tail = TOML.partition("[budgets]")
    (root / "digidev.toml").write_text(
        head + extra + "\n\n[budgets]" + tail + "\n", encoding="utf-8"
    )


# --- measurement and discovery -------------------------------------------------


def test_measures_lines_and_bytes_per_file(cfg, workspace):
    plan = compact.plan_workspace(cfg)
    entry = entry_for(plan, "POLICY.md")
    text = (workspace / "POLICY.md").read_text(encoding="utf-8")

    assert entry["before"] == {"lines": len(text.splitlines()), "bytes": len(text.encode("utf-8"))}
    assert entry["after"]["lines"] <= entry["before"]["lines"]
    assert entry["after"]["bytes"] <= entry["before"]["bytes"]
    assert entry["saved"] == {
        "lines": entry["before"]["lines"] - entry["after"]["lines"],
        "bytes": entry["before"]["bytes"] - entry["after"]["bytes"],
    }


def test_over_budget_is_detected_against_the_configured_budget(workspace):
    cfg = config.load(workspace, budgets=["policy=2", "pages=3"])
    plan = compact.plan_workspace(cfg)

    assert entry_for(plan, "POLICY.md")["before"]["lines"] > 2
    assert "POLICY.md" in plan["over_budget"]


def test_discovery_follows_links_transitively_and_stays_in_the_instruction_set(cfg):
    relpaths = [item["file"] for item in compact.plan_workspace(cfg)["files"]]

    assert relpaths == ["POLICY.md", "docs/page-one.md", "docs/page-two.md"]
    assert "other/unlinked.md" not in relpaths


# --- what the compactor is allowed to change --------------------------------


def test_duplicate_bullets_are_merged_and_the_rule_survives(cfg, workspace):
    plan = compact.plan_workspace(cfg)
    entry = entry_for(plan, "docs/page-one.md")

    assert entry["saved"]["lines"] == 1
    assert plan["changes"]["docs/page-one.md"].count("Keep one rule here.") == 1


def test_filler_wording_is_shortened_without_losing_the_rule(workspace):
    path = workspace / "POLICY.md"
    path.write_text("# Policy\n\n- Please note that the gate is run locally.\n", encoding="utf-8")
    cfg = config.load(workspace)

    after = compact.plan_workspace(cfg)["changes"]["POLICY.md"]

    assert "- The gate is run locally." in after
    assert "Please note that" not in after


def test_a_rule_that_cannot_be_shortened_is_kept_and_reported(workspace):
    rule = "- Never delete a rule you cannot re-express in fewer words."
    (workspace / "POLICY.md").write_text(f"# Policy\n\n{rule}\n", encoding="utf-8")
    cfg = config.load(workspace, budgets=["policy=1"])

    plan = compact.plan_workspace(cfg)
    entry = entry_for(plan, "POLICY.md")
    kept = [item["text"] for item in entry["kept_over_budget"]]

    assert rule[2:] in kept
    assert "POLICY.md" in plan["over_budget"]
    compact.apply(plan, cfg)
    assert rule in (workspace / "POLICY.md").read_text(encoding="utf-8")


def test_keep_fence_content_is_byte_identical_after_apply(cfg, workspace):
    fenced = "<!-- digidev:keep -->\n- Never   push   to a protected branch.   \n<!-- /digidev:keep -->\n"
    policy = "# Policy\n\n- duplicate rule.\n- duplicate rule.\n\n" + fenced
    (workspace / "POLICY.md").write_text(policy, encoding="utf-8")
    cfg = config.load(workspace)

    plan = compact.plan_workspace(cfg)
    compact.apply(plan, cfg)

    after = (workspace / "POLICY.md").read_text(encoding="utf-8")
    start = policy.index("<!-- digidev:keep -->")
    end = policy.index("<!-- /digidev:keep -->") + len("<!-- /digidev:keep -->")
    assert fenced.splitlines()[1] in after
    assert after[after.index("<!-- digidev:keep -->"):].startswith(policy[start:end])


def test_never_compact_paths_are_skipped_entirely(workspace):
    rewrite_config(workspace, 'never_compact = ["private"]')
    policy = POLICY.replace(
        "See [the profile](docs/page-one.md).",
        "See [the profile](docs/page-one.md) and [private](private/secret.md).",
    )
    (workspace / "POLICY.md").write_text(policy, encoding="utf-8")
    cfg = config.load(workspace)

    plan = compact.plan_workspace(cfg)
    before = (workspace / "private" / "secret.md").read_bytes()
    compact.apply(plan, cfg)

    assert all(item["file"] != "private/secret.md" for item in plan["files"])
    assert (workspace / "private" / "secret.md").read_bytes() == before


# --- writing ------------------------------------------------------------------


def test_dry_run_is_the_default_and_writes_nothing(cli, workspace):
    before = snapshot(workspace)

    result = cli("compact", "--workspace", workspace, "--json")

    payload = json.loads(result.stdout)
    assert payload["dry_run"] is True
    assert snapshot(workspace) == before
    assert result.returncode == 0


def test_apply_rewrites_files_and_appends_one_changelog_line_per_file(cli, workspace):
    before = snapshot(workspace)

    result = cli("compact", "--workspace", workspace, "--apply", "--quiet")

    assert result.returncode == 0, result.stderr
    after = snapshot(workspace)
    changed = sorted(
        name for name in before if before[name] != after.get(name) and name != "docs/INSTRUCTION-CHANGELOG.md"
    )
    assert changed == ["docs/page-one.md", "docs/page-two.md"]
    assert before["POLICY.md"] == after["POLICY.md"]

    changelog = after["docs/INSTRUCTION-CHANGELOG.md"].decode("utf-8").splitlines()
    assert len(changelog) == len(changed)
    for name in changed:
        assert any(name in line for line in changelog)


def test_an_injected_writer_refusal_raises_and_writes_nothing(cfg, workspace):
    plan = compact.plan_workspace(cfg)
    before = (workspace / "docs" / "page-one.md").read_bytes()

    def deny(path, text):
        raise compact.WriteRefused(f"denied for test: {path}")

    with pytest.raises(compact.WriteRefused):
        compact.apply(plan, cfg, writer=deny)

    assert (workspace / "docs" / "page-one.md").read_bytes() == before


def test_a_refused_changelog_exits_2_and_writes_no_instruction_file(cli, workspace):
    rewrite_config(workspace, 'never_compact = ["docs/INSTRUCTION-CHANGELOG.md"]')
    before = snapshot(workspace)

    result = cli("compact", "--workspace", workspace, "--apply", "--json")

    assert result.returncode == 2
    assert "refus" in result.stderr.lower()
    assert "docs/INSTRUCTION-CHANGELOG.md" in result.stderr
    assert snapshot(workspace) == before


def test_the_guarded_writer_refuses_a_path_outside_the_instruction_set(cfg):
    writer = compact.guarded_writer(cfg, allowed=[])

    with pytest.raises(compact.WriteRefused):
        writer(Path("/etc/hosts"), "no")


def test_the_guarded_writer_refuses_a_traversal_path(cfg, workspace):
    writer = compact.guarded_writer(cfg, allowed=[workspace / "POLICY.md"])

    with pytest.raises(compact.WriteRefused):
        writer(workspace / ".." / "outside.md", "no")


def test_the_guarded_writer_refuses_a_symlink_that_leaves_the_root(cfg, workspace, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("untouched", encoding="utf-8")
    link = workspace / "LINK.md"
    link.symlink_to(outside)
    writer = compact.guarded_writer(cfg, allowed=[link])

    with pytest.raises(compact.WriteRefused):
        writer(link, "no")

    assert outside.read_text(encoding="utf-8") == "untouched"


def test_a_disk_failure_mid_write_leaves_the_original_bytes(cfg, workspace, monkeypatch):
    """The reviewer's medium: write_text truncated POLICY.md to 28 of 91 bytes under ENOSPC."""
    target = workspace / "POLICY.md"
    original = target.read_bytes()
    writer = compact.guarded_writer(cfg, allowed=[target])

    def full(_fd):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError):
        writer(target, "truncated to almost nothing")

    assert target.read_bytes() == original
    assert not list(target.parent.glob(f".{target.name}.digidev-*"))


# --- output contract ----------------------------------------------------------


def test_json_matches_the_documented_shape(cli, workspace):
    result = cli("compact", "--workspace", workspace, "--budget", "policy=2", "--json")
    payload = json.loads(result.stdout)

    assert payload["command"] == "compact"
    assert payload["dry_run"] is True
    assert payload["workspace"] == str(workspace.resolve())
    assert "POLICY.md" in payload["over_budget"]
    assert result.returncode == 1

    entry = payload["files"][0]
    assert set(entry) == {"file", "before", "after", "saved", "kept_over_budget"}
    assert set(entry["before"]) == {"lines", "bytes"}
    assert set(entry["after"]) == {"lines", "bytes"}
    assert set(entry["saved"]) == {"lines", "bytes"}
    assert isinstance(entry["kept_over_budget"], list)


# --- de-personalization and offline -------------------------------------------


def test_new_source_carries_no_model_ids_clients_secrets_or_network():
    sources = [ROOT / "lib" / "compact.py", ROOT / "lib" / "cli_workspace.py"]
    offenders = []
    for source in sources:
        text = source.read_text(encoding="utf-8")
        for pattern in FORBIDDEN:
            for match in re.finditer(pattern, text, re.IGNORECASE):
                line = text.count("\n", 0, match.start()) + 1
                offenders.append(f"{source.name}:{line}: {match.group(0)}")
        for module in ("socket", "urllib", "http.client", "requests", "httpx"):
            if re.search(rf"^\s*(import|from)\s+{re.escape(module)}\b", text, re.MULTILINE):
                offenders.append(f"{source.name}: imports {module}")
    assert offenders == [], offenders
