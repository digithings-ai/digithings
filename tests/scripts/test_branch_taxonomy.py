"""Tests for the branch taxonomy: config, generated ruleset, hook, installer.

The taxonomy used to live in two untracked places at once — a Nov-5
``.git/hooks/pre-push`` in one developer's checkout and a hand-synced GitHub
payload — and they disagreed in both directions. This suite is what keeps the
tracked source of truth (``config/branch-taxonomy.json``), the generated
ruleset, the doc and the hook from drifting apart again, so it fails on the
drift rather than on a style question:

- the accepted/refused tables are the brief's own list, per destination;
- ``verify`` is exercised from both sides — green on this tree, red on a
  mutated ruleset and on an arm the doc has lost;
- the hook is run the way git runs it (stdin ref lines, remote URL as argv), in
  a throwaway tree, because the behaviour that matters is the exit code and
  the message, not the script's text;
- the installer is run against throwaway repos, and the assertion that it
  leaves a foreign hook and ``core.hooksPath`` alone matters more than the
  happy path.

Nothing here touches the network, and every git repository it creates is under
``tmp_path``. Git is run with the global and system config files disabled so a
developer's own ``core.hooksPath`` cannot decide what these tests see.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "branch_taxonomy.py"
INSTALLER = REPO_ROOT / "scripts" / "install_hooks.py"
HOOK = REPO_ROOT / "scripts" / "hooks" / "pre-push"
CONFIG = REPO_ROOT / "config" / "branch-taxonomy.json"
RULESET = REPO_ROOT / "scripts" / "github-rulesets" / "01-branch-naming.json"
DOC = REPO_ROOT / "BRANCHING.md"

SHA1_ZERO = "0" * 40
SHA256_ZERO = "0" * 64
SHA = "a" * 40

GIT_ENV: Dict[str, str] = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}

#: The taxonomy's answer, per destination, for the names the brief calls out.
ACCEPTED_BOTH = (
    "release/v0.1.0",
    "release/v2.3.2",
    "release-please--branches--develop--components--digichat",
    "task/42-latency-metric",
    "claude/guardrail-hooks",
    "codex/refactor-rag-chunker",
    "cursor/docs-migration",
    "copilot/fix-import-order",
    "feat/model-picker",
    "fix/auth-retry",
    "docs/vision-update",
    "chore/bump-pydantic",
    "revert/digiquant-to-7de39ec9a",
    "bot/agent-backlog-snapshot",
    "rescue/DIG-1234-2026-10-21",
    "DIG-12-foo",
    "chrizefan/x",
    "chrizefan/vision-pass",
)

REFUSED_ON_GITHUB = (
    "change/x",
    "change/516-vibe-usage-http-source",
    "maintainer/x",
    "ops/x",
    "ci/x",
    "security/x",
    "grokbot/x",
    "orch-rebase/x",
    "Feature/x",
    "fix/Under_score",
    "task/no-number",
    "bot/Upper",
    "change/-foo",
)

LOCAL_FORGE_URL = "http://localhost:3000/digidev/digithings.git"
GITHUB_URL = "https://github.com/digithings-ai/digithings.git"


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bt = _load("branch_taxonomy", SCRIPT)
ih = _load("install_hooks", INSTALLER)


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
        timeout=60,
    )
    return result.stdout.strip()


def _run_installer(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(INSTALLER), *args],
        capture_output=True,
        text=True,
        env=GIT_ENV,
        timeout=120,
    )


def _git_init(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "-q", str(path)],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
        timeout=60,
    )
    return path


# --------------------------------------------------------------------------- #
# The taxonomy itself
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("name", ACCEPTED_BOTH)
def test_admitted_on_both_destinations(name: str) -> None:
    for scope in bt.SCOPES:
        ok, reason = bt.check(name, scope)
        assert ok, f"{name} should be admitted on {scope}: {reason}"
        assert reason.startswith("admitted")


@pytest.mark.parametrize("name", REFUSED_ON_GITHUB)
def test_refused_on_github(name: str) -> None:
    ok, reason = bt.check(name, "github")
    assert not ok, f"{name} should be refused on github"
    assert reason.startswith("refused on github")


def test_change_arm_is_local_forge_only() -> None:
    ok, reason = bt.check("change/516-vibe-usage-http-source", "local-forgejo")
    assert ok, reason
    ok, reason = bt.check("change/x", "github")
    assert not ok
    assert "local-forgejo only" in reason


def test_change_slug_must_start_alphanumeric() -> None:
    ok, reason = bt.check("change/-foo", "local-forgejo")
    assert not ok, reason


@pytest.mark.parametrize("name", ["main", "develop"])
def test_protected_exact_names_are_admitted(name: str) -> None:
    for scope in bt.SCOPES:
        ok, reason = bt.check(name, scope)
        assert ok, f"{name} should be admitted on {scope}: {reason}"
        assert "protected exact" in reason


def test_contributor_handle_comes_from_the_config() -> None:
    tax = bt.load()
    assert "chrizefan" in tax.contributors
    assert "chrizefan/[a-z0-9-]+" in bt.build_regex("github", tax)
    # An unregistered handle is refused rather than silently admitted.
    assert not bt.check("alice/fix-login", "github")[0]


def test_registered_handle_is_interpolated_not_hardcoded() -> None:
    tax = bt.load()
    edited = bt.Taxonomy(
        version=tax.version,
        contributors=tax.contributors + ("alice",),
        arms=tax.arms,
        protected_exact=tax.protected_exact,
    )
    assert bt.check("alice/fix-login", "github", edited)[0]
    assert "alice" in bt.build_regex("github", edited)


def test_unknown_scope_is_an_error() -> None:
    with pytest.raises(bt.TaxonomyError):
        bt.build_regex("gitlab")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://localhost:3000/digidev/digithings.git", "local-forgejo"),
        ("https://localhost:3000/digidev/digithings", "local-forgejo"),
        ("http://127.0.0.1:3000/digidev/digithings.git", "local-forgejo"),
        ("ssh://git@forgejo:3000/digidev/digithings.git", "local-forgejo"),
        (GITHUB_URL, "github"),
        ("git@github.com:digithings-ai/digithings.git", "github"),
        ("http://localhost:8080/digidev/digithings.git", "github"),
        ("", "github"),
    ],
)
def test_scope_for_remote(url: str, expected: str) -> None:
    assert bt.scope_for_remote(url) == expected


# --------------------------------------------------------------------------- #
# The generated ruleset and the doc
# --------------------------------------------------------------------------- #


def test_ruleset_equals_render_ruleset() -> None:
    assert RULESET.read_text(encoding="utf-8") == bt.render_ruleset()


def test_ruleset_leaves_protected_names_to_conditions() -> None:
    payload = json.loads(RULESET.read_text(encoding="utf-8"))
    exclude = payload["conditions"]["ref_name"]["exclude"]
    assert exclude == ["refs/heads/main", "refs/heads/develop"]
    pattern = payload["rules"][0]["parameters"]["pattern"]
    assert pattern.startswith("^(") and pattern.endswith(")$")
    assert "main/" not in pattern
    assert "develop/" not in pattern
    # The arm that is local-forgejo only must not reach the GitHub payload.
    assert "change/" not in pattern
    for dropped in ("maintainer/", "ci/", "security/", "grokbot/", "ops/"):
        assert dropped not in pattern


def test_verify_passes_on_this_tree(capsys: pytest.CaptureFixture[str]) -> None:
    assert bt.verify() == []
    assert bt.main(["verify"]) == 0
    assert "agree" in capsys.readouterr().out


def _copy_tree_root(tmp_path: Path) -> Path:
    root = tmp_path / "tree"
    (root / "config").mkdir(parents=True)
    (root / "scripts" / "github-rulesets").mkdir(parents=True)
    shutil.copy2(CONFIG, root / "config" / "branch-taxonomy.json")
    shutil.copy2(RULESET, root / "scripts" / "github-rulesets" / "01-branch-naming.json")
    shutil.copy2(DOC, root / "BRANCHING.md")
    return root


def test_verify_fails_on_a_mutated_ruleset(tmp_path: Path) -> None:
    root = _copy_tree_root(tmp_path)
    assert bt.verify(root) == []

    ruleset = root / "scripts" / "github-rulesets" / "01-branch-naming.json"
    ruleset.write_text(
        ruleset.read_text(encoding="utf-8").replace('"~ALL"', '"refs/heads/*"'),
        encoding="utf-8",
    )
    problems = bt.verify(root)
    assert len(problems) == 1
    assert "render-ruleset" in problems[0]


def test_verify_fails_when_an_arm_is_missing_from_the_doc(tmp_path: Path) -> None:
    root = _copy_tree_root(tmp_path)
    doc = root / "BRANCHING.md"
    doc.write_text(
        doc.read_text(encoding="utf-8").replace("copilot/", "co-pilot/"),
        encoding="utf-8",
    )
    problems = bt.verify(root)
    assert len(problems) == 1
    assert "copilot/" in problems[0]


def test_verify_fails_when_the_doc_does_not_name_the_source(tmp_path: Path) -> None:
    root = _copy_tree_root(tmp_path)
    doc = root / "BRANCHING.md"
    doc.write_text(
        doc.read_text(encoding="utf-8").replace("config/branch-taxonomy.json", "the tables"),
        encoding="utf-8",
    )
    problems = bt.verify(root)
    assert problems
    assert any("source of truth" in problem for problem in problems)


def test_verify_cli_reports_failures_on_stderr(tmp_path: Path) -> None:
    root = _copy_tree_root(tmp_path)
    (root / "scripts" / "github-rulesets" / "01-branch-naming.json").write_text(
        "{}\n", encoding="utf-8"
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "verify", "--root", str(root)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    assert "render-ruleset" in result.stderr


def test_cli_check_exit_codes() -> None:
    good = subprocess.run(
        [sys.executable, str(SCRIPT), "check", "task/42-latency-metric", "--scope", "github"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert good.returncode == 0, good.stderr
    assert good.stdout.startswith("admitted")

    bad = subprocess.run(
        [sys.executable, str(SCRIPT), "check", "orch-rebase/x", "--scope", "github"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert bad.returncode == 1
    assert bad.stdout.startswith("refused")

    by_remote = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "check",
            "change/x",
            "--remote-url",
            LOCAL_FORGE_URL,
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert by_remote.returncode == 0, by_remote.stdout + by_remote.stderr


def test_summary_names_every_pattern_and_the_local_only_arm() -> None:
    tax = bt.load()
    text = bt.summary(tax)
    for arm in tax.arms:
        assert bt.arm_regex(arm, tax) in text, f"{arm.id} missing from the summary"
    assert "change/" in text and "local-forgejo only" in text


# --------------------------------------------------------------------------- #
# The hook, run the way git runs it
# --------------------------------------------------------------------------- #


def _hook_tree(tmp_path: Path) -> tuple:
    root = tmp_path / "checkout"
    (root / "scripts" / "hooks").mkdir(parents=True)
    (root / "config").mkdir()
    shutil.copy2(SCRIPT, root / "scripts" / "branch_taxonomy.py")
    shutil.copy2(CONFIG, root / "config" / "branch-taxonomy.json")
    hook = root / "scripts" / "hooks" / "pre-push"
    shutil.copy2(HOOK, hook)
    hook.chmod(0o755)
    return root, hook


def _ref(local_sha: str, remote_name: str, remote_sha: str = SHA1_ZERO) -> str:
    return f"refs/heads/{remote_name} {local_sha} refs/heads/{remote_name} {remote_sha}\n"


def _run_hook(
    hook: Path,
    stdin: str,
    remote_url: str = GITHUB_URL,
    env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["/bin/sh", str(hook), "origin", remote_url],
        input=stdin,
        capture_output=True,
        text=True,
        env=env if env is not None else GIT_ENV,
        timeout=120,
    )


def test_hook_admits_a_good_name(tmp_path: Path) -> None:
    _, hook = _hook_tree(tmp_path)
    result = _run_hook(hook, _ref(SHA, "feat/model-picker"))
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


def test_hook_refuses_a_bad_name(tmp_path: Path) -> None:
    _, hook = _hook_tree(tmp_path)
    result = _run_hook(hook, _ref(SHA, "orch-rebase/whatever"))
    assert result.returncode == 1
    assert "refused" in result.stderr
    assert "orch-rebase/whatever" in result.stderr
    # The refusal has to name what is allowed and say not to bypass it.
    assert "allowed branch names:" in result.stderr
    assert "task/[0-9]+-[a-z0-9-]+" in result.stderr
    assert "--no-verify" in result.stderr


def test_hook_judges_every_ref_and_refuses_the_batch(tmp_path: Path) -> None:
    _, hook = _hook_tree(tmp_path)
    stdin = _ref(SHA, "feat/fine") + _ref(SHA, "Feature/Bad")
    result = _run_hook(hook, stdin)
    assert result.returncode == 1
    assert "Feature/Bad" in result.stderr
    assert "feat/fine" not in result.stderr


@pytest.mark.parametrize("zero", [SHA1_ZERO, SHA256_ZERO])
def test_hook_skips_a_deletion(tmp_path: Path, zero: str) -> None:
    _, hook = _hook_tree(tmp_path)
    stdin = f"(delete) {zero} refs/heads/orch-rebase/stranded {SHA}\n"
    result = _run_hook(hook, stdin)
    assert result.returncode == 0, result.stderr


def test_hook_skips_a_tag(tmp_path: Path) -> None:
    _, hook = _hook_tree(tmp_path)
    stdin = f"refs/tags/v9 {SHA} refs/tags/v9 {SHA1_ZERO}\n"
    result = _run_hook(hook, stdin)
    assert result.returncode == 0, result.stderr


def test_hook_uses_the_remote_url_to_pick_the_scope(tmp_path: Path) -> None:
    _, hook = _hook_tree(tmp_path)
    allowed = _run_hook(hook, _ref(SHA, "change/516-vibe-usage-http-source"), LOCAL_FORGE_URL)
    assert allowed.returncode == 0, allowed.stderr
    refused = _run_hook(hook, _ref(SHA, "change/516-vibe-usage-http-source"), GITHUB_URL)
    assert refused.returncode == 1
    assert "local-forgejo only" in refused.stderr


def test_hook_fails_open_only_when_python3_is_missing(tmp_path: Path) -> None:
    _, hook = _hook_tree(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    dirname = shutil.which("dirname")
    assert dirname, "dirname is needed to build a python-free PATH"
    (bin_dir / "dirname").symlink_to(dirname)
    env = {**GIT_ENV, "PATH": str(bin_dir)}
    result = _run_hook(hook, _ref(SHA, "orch-rebase/whatever"), env=env)
    assert result.returncode == 0, result.stderr
    assert "WARNING python3 is not on PATH" in result.stderr


def test_hook_refuses_when_the_checker_crashes(tmp_path: Path) -> None:
    root, hook = _hook_tree(tmp_path)
    (root / "scripts" / "branch_taxonomy.py").write_text(
        "import sys\nprint('Traceback (most recent call last):', file=sys.stderr)\nsys.exit(1)\n",
        encoding="utf-8",
    )
    result = _run_hook(hook, _ref(SHA, "feat/fine"))
    assert result.returncode == 1, "a crash in the lookup must refuse, not pass"
    assert "checker failed" in result.stderr
    assert "Traceback" in result.stderr


# --------------------------------------------------------------------------- #
# The installer
# --------------------------------------------------------------------------- #


def test_installer_writes_an_executable_wrapper(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    report = ih.install(repo)
    target = repo / ".git" / "hooks" / "pre-push"
    assert target.exists()
    assert report.startswith("installed:")
    assert os.access(target, os.X_OK)
    text = target.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh\n")
    assert ih.MARKER in text
    assert 'exec "$(git rev-parse --show-toplevel)/scripts/hooks/pre-push" "$@"' in text


def test_installer_is_idempotent(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    ih.install(repo)
    target = repo / ".git" / "hooks" / "pre-push"
    before = target.read_text(encoding="utf-8")
    assert ih.install(repo).startswith("already installed:")
    assert target.read_text(encoding="utf-8") == before


def test_installer_refuses_to_clobber_a_foreign_hook(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    foreign = hooks / "pre-push"
    foreign.write_text("#!/bin/sh\necho mine\n", encoding="utf-8")
    with pytest.raises(ih.InstallError):
        ih.install(repo)
    assert foreign.read_text(encoding="utf-8") == "#!/bin/sh\necho mine\n"


def test_installer_replace_backs_the_old_hook_up(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    foreign = hooks / "pre-push"
    foreign.write_text("#!/bin/sh\necho mine\n", encoding="utf-8")
    report = ih.install(repo, replace=True)
    assert "previous hook saved as" in report
    backups = list(hooks.glob("pre-push.bak-*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "#!/bin/sh\necho mine\n"
    assert ih.wraps_tracked_hook(foreign)


def test_installer_status_is_effective_then_inert(tmp_path: Path) -> None:
    # Through the CLI, with the developer's own git config out of the way: the
    # answer depends on core.hooksPath, and that is exactly what a machine with
    # an overlay configured has set.
    repo = _git_init(tmp_path / "repo")
    assert _run_installer("--repo", str(repo), "install").returncode == 0

    effective = _run_installer("--repo", str(repo), "status")
    assert effective.returncode == 0, effective.stderr
    assert effective.stdout.startswith("EFFECTIVE")

    other = tmp_path / "overlay-hooks"
    _git(repo, "config", "core.hooksPath", str(other))
    inert = _run_installer("--repo", str(repo), "status")
    assert inert.returncode == 1
    assert inert.stdout.startswith("INERT(")
    assert str(other) in inert.stdout
    assert 'exec "$(git rev-parse --show-toplevel)/scripts/hooks/pre-push" "$@"' in inert.stdout
    # core.hooksPath is the operator's, and the installer left it alone.
    assert _git(repo, "config", "--get", "core.hooksPath") == str(other)


def test_installer_status_missing_without_a_wrapper(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    report, effective = ih.status(repo)
    assert not effective
    assert report.startswith("MISSING")
    assert "install" in report


def test_installer_never_writes_outside_the_hooks_dir(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    before = sorted(p.name for p in (repo / ".git").iterdir())
    ih.install(repo)
    after = sorted(p.name for p in (repo / ".git").iterdir())
    assert before == after
    assert not (repo / ".git" / "config").read_text(encoding="utf-8").count("hooksPath")
    written = sorted(
        p.name for p in (repo / ".git" / "hooks").iterdir() if not p.name.endswith(".sample")
    )
    assert written == ["pre-push"]


def test_installer_uninstall_removes_only_its_own_wrapper(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    ih.install(repo)
    assert ih.uninstall(repo).startswith("removed:")
    assert not (repo / ".git" / "hooks" / "pre-push").exists()

    hooks = repo / ".git" / "hooks"
    foreign = hooks / "pre-push"
    foreign.write_text("#!/bin/sh\necho mine\n", encoding="utf-8")
    with pytest.raises(ih.InstallError):
        ih.uninstall(repo)
    assert foreign.exists()


def test_installed_wrapper_runs_the_tracked_hook(tmp_path: Path) -> None:
    """The wrapper is a real chain: end to end, a bad name is refused."""
    checkout = tmp_path / "checkout"
    (checkout / "scripts" / "hooks").mkdir(parents=True)
    (checkout / "config").mkdir()
    shutil.copy2(SCRIPT, checkout / "scripts" / "branch_taxonomy.py")
    shutil.copy2(CONFIG, checkout / "config" / "branch-taxonomy.json")
    shutil.copy2(HOOK, checkout / "scripts" / "hooks" / "pre-push")
    (checkout / "scripts" / "hooks" / "pre-push").chmod(0o755)
    _git_init(checkout)
    ih.install(checkout)

    wrapper = checkout / ".git" / "hooks" / "pre-push"
    refused = subprocess.run(
        ["/bin/sh", str(wrapper), "origin", GITHUB_URL],
        input=_ref(SHA, "orch-rebase/whatever"),
        capture_output=True,
        text=True,
        cwd=str(checkout),
        env=GIT_ENV,
        timeout=120,
    )
    assert refused.returncode == 1
    assert "refused" in refused.stderr

    allowed = subprocess.run(
        ["/bin/sh", str(wrapper), "origin", GITHUB_URL],
        input=_ref(SHA, "feat/model-picker"),
        capture_output=True,
        text=True,
        cwd=str(checkout),
        env=GIT_ENV,
        timeout=120,
    )
    assert allowed.returncode == 0, allowed.stderr
