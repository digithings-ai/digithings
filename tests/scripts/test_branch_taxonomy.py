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

Two contracts get their own section because both were fail-open once: a push is
admitted only on exit 0 *and* an ``admitted`` answer, so a name like ``-h`` cannot
reach the checker's help path and be read as consent; and the installer never
writes through a symlink, writing a temp file beside the target and moving it
into place instead. The end-to-end tests push to a local bare repository, because
"the hook refuses" is a claim about `git push`, not about the script's text.

Nothing here touches the network, and every git repository it creates is under
``tmp_path``. Git is run with the global and system config files disabled so a
developer's own ``core.hooksPath`` cannot decide what these tests see.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import stat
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

#: git creates these refs happily. Anything that parses argv reads them as
#: options, so a hook that hands one to argparse without `--` hands over a name
#: nobody judged: `-h` prints usage and exits 0.
OPTION_SHAPED = ("-h", "--help", "--he", "-x", "--scope=github")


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
        ("http://[::1]:3000/digidev/digithings.git", "local-forgejo"),
        ("HTTP://LOCALHOST:3000/digidev/digithings.git", "local-forgejo"),
        # Userinfo before the host: the last `@` separates it from the host, so a
        # user name cannot smuggle a different host past the match...
        ("http://user@localhost:3000/digidev/digithings.git", "local-forgejo"),
        # ...and a userinfo-looking prefix in front of a foreign host stays GitHub.
        ("http://localhost:3000@evil.example/digidev/digithings.git", "github"),
        (GITHUB_URL, "github"),
        ("git@github.com:digithings-ai/digithings.git", "github"),
        ("http://localhost:8080/digidev/digithings.git", "github"),
        # scp-style has no port: the `:3000` is the first path component.
        ("git@localhost:3000/digidev/digithings.git", "github"),
        ("git@forgejo:digidev/digithings.git", "github"),
        ("localhost:3000/digidev/digithings.git", "github"),
        # Lookalikes the review named.
        ("http://localhost:3000.evil.example/digidev/digithings.git", "github"),
        ("http://evil.example/localhost:3000/digidev/digithings.git", "github"),
        ("http://localhost:3000?x=y/digidev/digithings.git", "github"),
        ("http://evil.example\\@localhost:3000/digidev/digithings.git", "github"),
        ("http://localhost:notaport/digidev/digithings.git", "github"),
        # A local path remote carries no host at all.
        ("/tmp/remote.git", "github"),
        ("", "github"),
    ],
)
def test_scope_for_remote(url: str, expected: str) -> None:
    assert bt.scope_for_remote(url) == expected


def test_cli_scope_prints_the_destination() -> None:
    local = subprocess.run(
        [sys.executable, str(SCRIPT), "scope", "--remote-url", LOCAL_FORGE_URL],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert local.returncode == 0, local.stderr
    assert local.stdout.strip() == "local-forgejo"

    github = subprocess.run(
        [sys.executable, str(SCRIPT), "scope", "--remote-url", "git@localhost:3000/x.git"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert github.stdout.strip() == "github"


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


def test_verify_fails_when_the_prefixes_appear_only_in_prose(tmp_path: Path) -> None:
    root = _copy_tree_root(tmp_path)
    tax = bt.load()
    prose = ", ".join(marker for arm in tax.arms for marker in bt.arm_doc_markers(arm, tax))
    (root / "BRANCHING.md").write_text(
        "# Branching\n\n"
        f"Source of truth: `{bt.CONFIG_REL.as_posix()}`.\n\n"
        f"Admitted prefixes: {prose}, `main`, `develop`.\n",
        encoding="utf-8",
    )
    problems = bt.verify(root)
    assert len(problems) == 1
    assert "no taxonomy table" in problems[0]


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


@pytest.mark.parametrize("name", OPTION_SHAPED)
def test_check_refuses_a_name_that_begins_with_a_dash(name: str) -> None:
    ok, reason = bt.check(name, "github")
    assert not ok, f"{name} must be refused, not read as an option"
    assert "begins with '-'" in reason


@pytest.mark.parametrize("name", OPTION_SHAPED)
def test_cli_check_refuses_a_name_that_begins_with_a_dash(name: str) -> None:
    # `--` is what makes the name a positional again; the module then refuses it.
    # Without the separator argparse prints help and exits 0, which a caller can
    # only mistake for consent.
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "check", "--scope", "github", "--", name],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.startswith("refused")
    assert "begins with '-'" in result.stdout


def test_summary_names_every_pattern_and_the_local_only_arm() -> None:
    tax = bt.load()
    text = bt.summary(tax)
    for arm in tax.arms:
        assert bt.arm_regex(arm, tax) in text, f"{arm.id} missing from the summary"
    assert "change/" in text and "local-forgejo only" in text


# --------------------------------------------------------------------------- #
# The hook, run the way git runs it
# --------------------------------------------------------------------------- #


#: The local forge as the tracked hook spells it. `branch_taxonomy.py scope`
#: calls any `localhost:3000` a forge, but the hook's own allow-list names the
#: project too and refuses before a name is judged, so the hook only ever sees
#: this shape.
HOOK_LOCAL_FORGE_URL = "http://localhost:3000/digithings-ai/digithings.git"


def _hook_tree(tmp_path: Path) -> tuple:
    """A throwaway checkout carrying the tracked hook, and a ref it can judge.

    The tracked hook is no longer name-only: it also scans the range it is handed
    for a live-trading touch and for secrets, and it refuses a ref it cannot diff.
    So a name-check test needs a real commit graph with an `origin/develop` base,
    a `.gitleaks.toml`, and a *stub* `gitleaks` on PATH — never the real binary.
    The two advisory checkers are stubbed silent, so an admitted push prints
    nothing. Returns (root, hook, tip).
    """
    root = tmp_path / "checkout"
    (root / "scripts" / "hooks").mkdir(parents=True)
    (root / "config").mkdir()
    (tmp_path / "bin").mkdir()
    shutil.copy2(SCRIPT, root / "scripts" / "branch_taxonomy.py")
    shutil.copy2(CONFIG, root / "config" / "branch-taxonomy.json")
    hook = root / "scripts" / "hooks" / "pre-push"
    shutil.copy2(HOOK, hook)
    hook.chmod(0o755)
    (root / ".gitleaks.toml").write_text('[allowlist]\ndescription = "stub"\n', encoding="utf-8")
    for name in ("branch_restart_check.py", "branch_age_warning.py"):
        (root / "scripts" / name).write_text("import sys\n\nsys.exit(0)\n", encoding="utf-8")
    gitleaks = tmp_path / "bin" / "gitleaks"
    gitleaks.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    gitleaks.chmod(0o755)

    _git_init(root)
    _git(root, "symbolic-ref", "HEAD", "refs/heads/develop")
    tip = _commit_empty(root, "init")
    _git(root, "update-ref", "refs/remotes/origin/develop", tip)
    return root, hook, tip


def _commit_empty(root: Path, message: str) -> str:
    """Commit an empty change and return the new sha."""
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.invalid",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            message,
        ],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
        timeout=60,
    )
    return _git(root, "rev-parse", "HEAD")


def _ref(local_sha: str, remote_name: str, remote_sha: str = SHA1_ZERO) -> str:
    return f"refs/heads/{remote_name} {local_sha} refs/heads/{remote_name} {remote_sha}\n"


def _hook_env(hook: Path) -> Dict[str, str]:
    """`GIT_ENV` plus the stub `gitleaks` `_hook_tree` puts on PATH.

    The inherited `ALLOW_*` and `PRE_PUSH_SKIP_GITLEAKS` are dropped: a variable
    exported in the developer's shell must not decide what this suite measures.
    """
    bin_dir = hook.parents[2].parent / "bin"
    env = {
        key: value
        for key, value in GIT_ENV.items()
        if key not in ("ALLOW_MAIN_PUSH", "ALLOW_DEVELOP_PUSH", "PRE_PUSH_SKIP_GITLEAKS")
    }
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    return env


def _run_hook(
    hook: Path,
    stdin: str,
    remote_url: str = GITHUB_URL,
    env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess:
    """Run the hook the way git does: exec it, ref lines on stdin, cwd set.

    Executed directly rather than through `/bin/sh`, because the hook's shebang
    is bash and `/bin/sh` is dash on CI.
    """
    return subprocess.run(
        [str(hook), "origin", remote_url],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=str(hook.parents[2]),
        env=env if env is not None else _hook_env(hook),
        timeout=120,
    )


def test_hook_admits_a_good_name(tmp_path: Path) -> None:
    root, hook, tip = _hook_tree(tmp_path)
    result = _run_hook(hook, _ref(tip, "feat/model-picker"))
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


def test_hook_refuses_a_bad_name(tmp_path: Path) -> None:
    root, hook, tip = _hook_tree(tmp_path)
    result = _run_hook(hook, _ref(tip, "orch-rebase/whatever"))
    assert result.returncode == 1
    assert "refused" in result.stderr
    assert "orch-rebase/whatever" in result.stderr
    # The refusal has to name what is allowed and say not to bypass it.
    assert "allowed branch names:" in result.stderr
    assert "task/[0-9]+-[a-z0-9-]+" in result.stderr
    assert "--no-verify" in result.stderr


def test_hook_judges_every_ref_and_refuses_the_batch(tmp_path: Path) -> None:
    root, hook, tip = _hook_tree(tmp_path)
    stdin = _ref(tip, "feat/fine") + _ref(tip, "Feature/Bad")
    result = _run_hook(hook, stdin)
    assert result.returncode == 1
    assert "Feature/Bad" in result.stderr
    assert "feat/fine" not in result.stderr


@pytest.mark.parametrize("zero", [SHA1_ZERO, SHA256_ZERO])
def test_hook_skips_a_deletion(tmp_path: Path, zero: str) -> None:
    root, hook, tip = _hook_tree(tmp_path)
    stdin = f"(delete) {zero} refs/heads/orch-rebase/stranded {tip}\n"
    result = _run_hook(hook, stdin)
    assert result.returncode == 0, result.stderr


def test_hook_skips_a_tag(tmp_path: Path) -> None:
    root, hook, tip = _hook_tree(tmp_path)
    stdin = f"refs/tags/v9 {tip} refs/tags/v9 {SHA1_ZERO}\n"
    result = _run_hook(hook, stdin)
    assert result.returncode == 0, result.stderr


def test_hook_uses_the_remote_url_to_pick_the_scope(tmp_path: Path) -> None:
    root, hook, tip = _hook_tree(tmp_path)
    allowed = _run_hook(
        hook, _ref(tip, "change/516-vibe-usage-http-source"), HOOK_LOCAL_FORGE_URL
    )
    assert allowed.returncode == 0, allowed.stderr
    refused = _run_hook(hook, _ref(tip, "change/516-vibe-usage-http-source"), GITHUB_URL)
    assert refused.returncode == 1
    assert "local-forgejo only" in refused.stderr


def test_hook_fails_closed_when_python3_is_missing(tmp_path: Path) -> None:
    """The name check refuses without python3 — it does not warn and pass.

    The guards that were pure bash in the untracked hook (the allow-list, the
    draft rule, the main/develop guard, the live-trading and gitleaks scans)
    still run; only the name judgement fails closed. `tests/scripts/
    test_pre_push_parity.py` covers those arms one by one.
    """
    root, hook, tip = _hook_tree(tmp_path)
    bin_dir = tmp_path / "narrow"
    bin_dir.mkdir()
    for name in ("bash", "git", "dirname", "head", "grep"):
        resolved = shutil.which(name)
        assert resolved, f"{name} is needed to build a python-free PATH"
        (bin_dir / name).symlink_to(resolved)
    env = {**GIT_ENV, "PATH": str(bin_dir)}
    result = _run_hook(hook, _ref(tip, "feat/model-picker"), env=env)
    assert result.returncode == 1, "an unjudged name must not read as admitted"
    assert "python3 is not on PATH" in result.stderr
    assert "Refusing rather than passing unjudged" in result.stderr


def test_hook_refuses_when_the_checker_crashes(tmp_path: Path) -> None:
    root, hook, tip = _hook_tree(tmp_path)
    (root / "scripts" / "branch_taxonomy.py").write_text(
        "import sys\nprint('Traceback (most recent call last):', file=sys.stderr)\nsys.exit(1)\n",
        encoding="utf-8",
    )
    result = _run_hook(hook, _ref(tip, "feat/fine"))
    assert result.returncode == 1, "a crash in the lookup must refuse, not pass"
    assert "cannot tell which destination" in result.stderr
    assert "Traceback" in result.stderr


@pytest.mark.parametrize("name", OPTION_SHAPED)
def test_hook_refuses_a_name_that_looks_like_an_option(tmp_path: Path, name: str) -> None:
    root, hook, tip = _hook_tree(tmp_path)
    result = _run_hook(hook, _ref(tip, name))
    assert result.returncode == 1, (
        f"{name} made the hook admit the push; the checker's help path exits 0"
    )
    assert "begins with '-'" in result.stderr
    assert "usage:" not in result.stderr


def test_hook_refuses_when_the_checker_exits_zero_without_a_verdict(tmp_path: Path) -> None:
    root, hook, tip = _hook_tree(tmp_path)
    (root / "scripts" / "branch_taxonomy.py").write_text(
        "import sys\n"
        "if sys.argv[1] == 'scope':\n"
        "    print('github')\n"
        "    sys.exit(0)\n"
        "print('usage: branch_taxonomy.py check ...')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    result = _run_hook(hook, _ref(tip, "feat/fine"))
    assert result.returncode == 1, "exit 0 with anything but `admitted` is not a verdict"
    assert "gave no verdict" in result.stderr
    assert "usage:" in result.stderr


def test_hook_refuses_when_the_destination_cannot_be_determined(tmp_path: Path) -> None:
    root, hook, tip = _hook_tree(tmp_path)
    (root / "scripts" / "branch_taxonomy.py").write_text(
        "import sys\nprint('', file=sys.stderr)\nsys.exit(1)\n", encoding="utf-8"
    )
    result = _run_hook(hook, _ref(tip, "feat/fine"))
    assert result.returncode == 1
    assert "cannot tell which destination" in result.stderr


# --------------------------------------------------------------------------- #
# The hook, through a real `git push`
# --------------------------------------------------------------------------- #


def _wrapped_checkout(tmp_path: Path) -> tuple:
    """A checkout that carries the tracked hook with the wrapper installed.

    Returns (checkout, tip): the hook now diffs the ref it is handed, so a test
    has to push a commit that exists rather than a made-up sha.
    """
    checkout, hook, tip = _hook_tree(tmp_path)
    ih.install(checkout)
    return checkout, tip


#: The end-to-end `git push` cases live in `tests/scripts/test_pre_push_parity.py`.
#: Parity put the remote allow-list in front of everything else, and a local bare
#: repository is not one of the allowed destinations — the untracked hook refused
#: it too — so a real push here can only demonstrate that refusal. The ref-line
#: cases above exercise the rest, and the parity suite owns the two real pushes.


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
    assert stat.S_IMODE(target.stat().st_mode) == 0o755
    text = target.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh\n")
    # The marker is the second line, and only the second line.
    assert text.splitlines()[1].startswith(ih.MARKER)
    assert 'exec "$hook" "$@"' in text
    # A checkout without the tracked hook refuses rather than passing silently.
    assert "has no executable scripts/hooks/pre-push" in text
    # The write is atomic: no temp file is left behind next to the wrapper.
    assert not list((repo / ".git" / "hooks").glob(".pre-push.*.tmp"))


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
    checkout, tip = _wrapped_checkout(tmp_path)
    hook = checkout / "scripts" / "hooks" / "pre-push"
    wrapper = checkout / ".git" / "hooks" / "pre-push"
    refused = subprocess.run(
        ["/bin/sh", str(wrapper), "origin", GITHUB_URL],
        input=_ref(tip, "orch-rebase/whatever"),
        capture_output=True,
        text=True,
        cwd=str(checkout),
        env=_hook_env(hook),
        timeout=120,
    )
    assert refused.returncode == 1
    assert "refused" in refused.stderr

    allowed = subprocess.run(
        ["/bin/sh", str(wrapper), "origin", GITHUB_URL],
        input=_ref(tip, "feat/model-picker"),
        capture_output=True,
        text=True,
        cwd=str(checkout),
        env=_hook_env(hook),
        timeout=120,
    )
    assert allowed.returncode == 0, allowed.stderr


@pytest.mark.parametrize("damage", ["missing", "not-executable"])
def test_installed_wrapper_refuses_when_the_checkout_lacks_the_tracked_hook(
    tmp_path: Path, damage: str
) -> None:
    """The common hooks dir outlives a checkout, so the wrapper must say so.

    The wrapper lives in the clone's shared hooks directory while the hook it
    execs lives in the worktree. A worktree cut before this change has no tracked
    hook, and a bare `exec` there failed with exit 126 and no reason.
    """
    checkout, tip = _wrapped_checkout(tmp_path)
    tracked = checkout / "scripts" / "hooks" / "pre-push"
    if damage == "missing":
        tracked.unlink()
    else:
        tracked.chmod(0o644)
    wrapper = checkout / ".git" / "hooks" / "pre-push"
    result = subprocess.run(
        ["/bin/sh", str(wrapper), "origin", GITHUB_URL],
        input=_ref(tip, "feat/fine"),
        capture_output=True,
        text=True,
        cwd=str(checkout),
        env=GIT_ENV,
        timeout=120,
    )
    assert result.returncode == 1, "a checkout without the tracked hook must refuse"
    assert "has no executable scripts/hooks/pre-push" in result.stderr
    assert "branch develop" in result.stderr
    assert "install_hooks.py uninstall" in result.stderr


# --------------------------------------------------------------------------- #
# The installer, and the paths it must not write to
# --------------------------------------------------------------------------- #


def _symlinked_hook_checkout(tmp_path: Path) -> tuple:
    """A checkout whose `.git/hooks/pre-push` links to the tracked hook."""
    repo = _git_init(tmp_path / "repo")
    tracked = repo / "scripts" / "hooks" / "pre-push"
    tracked.parent.mkdir(parents=True)
    shutil.copy2(HOOK, tracked)
    tracked.chmod(0o755)
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    target = hooks / "pre-push"
    target.symlink_to(os.path.relpath(tracked, hooks))
    return repo, tracked, target


def _installed_entries(repo: Path) -> list:
    hooks = repo / ".git" / "hooks"
    return sorted(p.name for p in hooks.iterdir() if not p.name.endswith(".sample"))


def test_installer_refuses_a_symlinked_hook(tmp_path: Path) -> None:
    repo, tracked, target = _symlinked_hook_checkout(tmp_path)
    before = tracked.read_bytes()
    with pytest.raises(ih.InstallError):
        ih.install(repo)
    assert os.path.islink(target)
    assert tracked.read_bytes() == before, "the installer wrote through the link"
    assert before != ih.WRAPPER.encode()
    report, effective = ih.status(repo)
    assert not effective
    assert report.startswith("BROKEN")


def test_installer_replace_replaces_the_link_itself(tmp_path: Path) -> None:
    repo, tracked, target = _symlinked_hook_checkout(tmp_path)
    before = tracked.read_bytes()
    report = ih.install(repo, replace=True)
    assert "symlink" in report
    assert not os.path.islink(target), "the link must be replaced, not written through"
    assert ih.wraps_tracked_hook(target)
    assert tracked.read_bytes() == before, "the installer wrote through the link"
    assert _installed_entries(repo) == ["pre-push"]


def test_installer_refuses_a_dangling_symlink(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside" / "target"
    target = hooks / "pre-push"
    target.symlink_to(outside)
    with pytest.raises(ih.InstallError):
        ih.install(repo)
    assert not outside.exists(), "the installer created a file outside the hooks dir"
    assert not outside.parent.exists()
    assert os.path.islink(target)
    report, effective = ih.status(repo)
    assert not effective
    assert report.startswith("BROKEN")


def test_installer_refuses_a_symlinked_hooks_dir(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    hooks = repo / ".git" / "hooks"
    shutil.rmtree(hooks)
    shared = tmp_path / "shared-hooks"
    shared.mkdir()
    hooks.symlink_to(shared, target_is_directory=True)
    with pytest.raises(ih.InstallError):
        ih.install(repo)
    assert list(shared.iterdir()) == [], "the installer wrote into the link's target"
    report, effective = ih.status(repo)
    assert not effective
    assert report.startswith("BROKEN")
    with pytest.raises(ih.InstallError):
        ih.uninstall(repo)


def test_installer_uninstall_refuses_a_symlink(tmp_path: Path) -> None:
    """A link that looks like our wrapper is still not a file we wrote."""
    repo = _git_init(tmp_path / "repo")
    kept = tmp_path / "kept" / "pre-push"
    kept.parent.mkdir()
    kept.write_text(ih.WRAPPER, encoding="utf-8")
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    target = hooks / "pre-push"
    target.symlink_to(kept)
    with pytest.raises(ih.InstallError):
        ih.uninstall(repo)
    assert os.path.islink(target), "uninstall followed the link and removed it"
    assert kept.exists()


def test_installer_marker_is_the_wrapper_line_only(tmp_path: Path) -> None:
    """A user hook that merely mentions the marker is not ours to remove."""
    repo = _git_init(tmp_path / "repo")
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    foreign = hooks / "pre-push"
    foreign.write_text(
        f"#!/bin/sh\n# my own hook, echoing {ih.MARKER} here\n echo mine\n",
        encoding="utf-8",
    )
    assert not ih.wraps_tracked_hook(foreign)
    with pytest.raises(ih.InstallError):
        ih.install(repo)
    with pytest.raises(ih.InstallError):
        ih.uninstall(repo)
    assert foreign.exists()


def test_status_reports_broken_for_a_non_executable_wrapper(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    ih.install(repo)
    target = repo / ".git" / "hooks" / "pre-push"
    target.chmod(0o644)
    report, effective = ih.status(repo)
    assert not effective, "git ignores a hook it cannot execute, so this is not EFFECTIVE"
    assert report.startswith("BROKEN")
    assert "not executable" in report
    assert _run_installer("--repo", str(repo), "status").returncode == 1
    # And install repairs it instead of answering "already installed".
    assert ih.install(repo).startswith("refreshed")
    assert os.access(target, os.X_OK)


class _FrozenClock:
    """A ``datetime`` stand-in that always reports the same instant."""

    def now(self, tz: Any = None) -> "_FrozenClock":
        return self

    def strftime(self, fmt: str) -> str:
        return "20261202T000000000000Z"


def test_replace_backups_do_not_collide(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _git_init(tmp_path / "repo")
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ih, "datetime", _FrozenClock())
    foreign = hooks / "pre-push"
    foreign.write_text("#!/bin/sh\necho one\n", encoding="utf-8")
    ih.install(repo, replace=True)
    foreign.write_text("#!/bin/sh\necho two\n", encoding="utf-8")
    ih.install(repo, replace=True)
    backups = sorted(hooks.glob("pre-push.bak-*"))
    assert len(backups) == 2, "a second --replace in the same instant overwrote the first backup"
    assert sorted(p.read_text(encoding="utf-8") for p in backups) == [
        "#!/bin/sh\necho one\n",
        "#!/bin/sh\necho two\n",
    ]


# --------------------------------------------------------------------------- #
# `install` when core.hooksPath makes the wrapper inert
# --------------------------------------------------------------------------- #


def test_install_reports_inert_with_a_distinct_exit_code(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    overlay = tmp_path / "overlay-hooks"
    _git(repo, "config", "core.hooksPath", str(overlay))
    result = _run_installer("--repo", str(repo), "install")
    assert result.returncode == ih.INERT_EXIT == 3, result.stdout + result.stderr
    assert (repo / ".git" / "hooks" / "pre-push").exists(), "install still writes the wrapper"
    assert "INERT(" in result.stdout
    assert str(overlay) in result.stdout
    assert 'exec "$(git rev-parse --show-toplevel)/scripts/hooks/pre-push" "$@"' in result.stdout
    assert "INERT" in result.stderr
    # status is unchanged: exit 0 only for EFFECTIVE, so this stays 1.
    assert _run_installer("--repo", str(repo), "status").returncode == 1


def test_install_reports_inert_for_a_relative_hooks_path(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    _git(repo, "config", "core.hooksPath", "overlay-hooks")
    result = _run_installer("--repo", str(repo), "install")
    assert result.returncode == 3, result.stdout + result.stderr
    assert "INERT(core.hooksPath=overlay-hooks" in result.stdout


def test_install_reports_inert_for_a_per_worktree_hooks_path(tmp_path: Path) -> None:
    repo = _git_init(tmp_path / "repo")
    _git(repo, "config", "extensions.worktreeConfig", "true")
    overlay = tmp_path / "overlay-hooks"
    _git(repo, "config", "--worktree", "core.hooksPath", str(overlay))
    result = _run_installer("--repo", str(repo), "install")
    assert result.returncode == 3, result.stdout + result.stderr
    assert "INERT(" in result.stdout
    assert (repo / ".git" / "hooks" / "pre-push").exists()

