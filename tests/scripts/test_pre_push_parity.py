"""Parity tests for the tracked pre-push hook.

The tracked hook replaced an untracked per-checkout hook that carried far more
than the branch-name taxonomy: a remote allow-list, the Origin draft rule,
protected-branch guards, a live-trading trailer gate, a gitleaks scan, a restart
check and an age warning. Installing the tracked one over it used to drop every
one of those gates, so this suite pins each arm — a refusal *and* an admit case
per arm — by running the hook the way git runs it: one `<local ref> <local sha>
<remote ref> <remote sha>` line per ref on stdin, the remote name and URL as
argv.

Everything is built under ``tmp_path``: a git repository per test, a bare
repository as a real push target, and a *stub* ``gitleaks`` on PATH — the real
binary is never pointed at real data. Nothing here touches the network, a real
``.git/hooks`` directory, or the developer's git config (``GIT_CONFIG_GLOBAL``
and ``GIT_CONFIG_SYSTEM`` are ``/dev/null``).

The content scans need a real commit graph, so the fixture builds one: an
``origin/develop`` base, a docs-only branch, a branch that touches
``digiquant/live/`` without the trailer, and the same change with it.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK = REPO_ROOT / "scripts" / "hooks" / "pre-push"
SCRIPT = REPO_ROOT / "scripts" / "branch_taxonomy.py"
CONFIG = REPO_ROOT / "config" / "branch-taxonomy.json"
INSTALLER = REPO_ROOT / "scripts" / "install_hooks.py"

ZERO_SHA1 = "0" * 40
ZERO_SHA256 = "0" * 64

GITHUB_URL = "https://github.com/digithings-ai/digithings.git"
MONO_HTTPS_URL = "https://github.com/digithings-ai/digithings-mono.git"
MONO_SSH_URL = "git@github.com:digithings-ai/digithings-mono.git"
MIRROR_URL = "https://origin.cursor.com/chrizefan/digithings.git"
ORIGIN_LOCAL_URL = "https://origin.cursor.com/chrizefan/digithings.git/local"
LOCAL_FORGE_URL = "http://localhost:3000/digithings-ai/digithings.git"

#: Destinations the old hook admitted. One row per shape of the allow-list.
ALLOWED_URLS = (
    GITHUB_URL,
    "https://github.com/digithings-ai/digithings",
    "git@github.com:digithings-ai/digithings.git",
    MONO_HTTPS_URL,
    MONO_SSH_URL,
    MIRROR_URL,
    "https://origin.cursor.com/chrizefan/digithings",
    LOCAL_FORGE_URL,
    "http://127.0.0.1:3000/digithings-ai/digithings",
)

#: Destinations it refused: a foreign host, a lookalike, a wrong port, a local
#: path, and the local forge under a different project path.
REFUSED_URLS = (
    "https://example.com/digithings-ai/digithings.git",
    "git@gitlab.com:digithings-ai/digithings.git",
    "https://github.com/someone-else/digithings.git",
    "http://localhost:8080/digithings-ai/digithings.git",
    "http://localhost:3000/digidev/digithings.git",
    "https://origin.cursor.com/chrizefan/digithings.git/other",
    "https://origin.cursor.com/chrizefan/something-else.git",
    "/tmp/remote.git",
    "file:///tmp/remote.git",
)

OPTION_SHAPED = ("-h", "--help", "--he", "-x")

GIT_ENV: Dict[str, str] = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}

#: Env vars the hook reads that a developer's shell could be carrying. Every
#: test gets them cleared, so a `PRE_PUSH_SKIP_GITLEAKS=1` exported in the
#: operator's shell cannot make this suite pass by skipping the scan.
HOOK_VARS = (
    "ALLOW_MAIN_PUSH",
    "ALLOW_DEVELOP_PUSH",
    "PRE_PUSH_SKIP_GITLEAKS",
    "BRANCH_RESTART_CHECK_PATH",
    "BRANCH_RESTART_CHECK_PYTHON",
    "BRANCH_AGE_WARNING_PATH",
    "BRANCH_AGE_WARNING_PYTHON",
    "FAKE_GITLEAKS_EXIT",
    "FAKE_RESTART_EXIT",
    "FAKE_RESTART_OUT",
    "FAKE_AGE_EXIT",
    "FAKE_AGE_OUT",
)


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ih = _load("install_hooks_parity", INSTALLER)


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
        timeout=120,
    )
    return result.stdout.strip()


def _write_stub(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


#: A stand-in for `scripts/branch_restart_check.py` / `branch_age_warning.py`.
#: The hook invokes both as `python3 <checker>`, so the stub is Python; it records
#: its argv and takes its exit code and output from the environment, which is how
#: a test asks for "the checker refused" without inventing a real overlap.
_CHECKER_STUB = """import os
import sys

log_dir = os.environ.get("FAKE_LOG_DIR")
if log_dir:
    with open(os.path.join(log_dir, "{kind}.log"), "a", encoding="utf-8") as handle:
        handle.write(" ".join(sys.argv[1:]) + "\\n")
out = os.environ.get("FAKE_{KIND}_OUT")
if out:
    print(out)
sys.exit(int(os.environ.get("FAKE_{KIND}_EXIT", "0")))
"""


def _checker_stub(kind: str) -> str:
    """The stub for one advisory checker, logging to `<kind>.log`."""
    return _CHECKER_STUB.replace("{kind}", kind).replace("{KIND}", kind.upper())


@dataclass
class Harness:
    """A checkout carrying the tracked hook, and the refs the arms need."""

    root: Path
    hook: Path
    bin_dir: Path
    log_dir: Path
    tip: str  # `work`: a docs-only commit on top of origin/develop
    live: str  # `live`: digiquant/live/ changed, no trailer
    approved: str  # `approved`: the same, with a Human-Approved-By trailer
    base: str  # origin/develop

    def env(self, **extra: str) -> Dict[str, str]:
        env = {key: value for key, value in GIT_ENV.items() if key not in HOOK_VARS}
        env["PATH"] = f"{self.bin_dir}{os.pathsep}{env.get('PATH', '')}"
        env["FAKE_LOG_DIR"] = str(self.log_dir)
        env.update(extra)
        return env

    def run(
        self,
        lines: List[str],
        url: str = GITHUB_URL,
        env: Optional[Dict[str, str]] = None,
    ) -> subprocess.CompletedProcess:
        """Run the hook the way git does: argv url, ref lines on stdin."""
        return subprocess.run(
            [str(self.hook), "origin", url],
            input="".join(lines),
            capture_output=True,
            text=True,
            cwd=str(self.root),
            env=env if env is not None else self.env(),
            timeout=180,
        )

    def log(self, name: str) -> str:
        path = self.log_dir / f"{name}.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""


def ref(name: str, local_sha: str, remote_sha: str = ZERO_SHA1) -> str:
    """One stdin line for a branch push."""
    return f"refs/heads/{name} {local_sha} refs/heads/{name} {remote_sha}\n"


def deletion(name: str, zero: str = ZERO_SHA1) -> str:
    """One stdin line for a branch deletion: git sends an all-zero local sha."""
    return f"(delete) {zero} refs/heads/{name} {zero}\n"


def commit_live_change(hook: "Harness", branch: str, *messages: str) -> str:
    """A branch off ``work`` touching ``digiquant/live/``, committed with ``messages``.

    The message is the whole point of the trailer tests: what the *trailer block*
    says is the only thing the gate may read, so the fixture has to be able to put
    a marker in the body without one in the block.
    """
    _git(hook.root, "checkout", "-q", "-b", branch, "work")
    (hook.root / "digiquant" / "live").mkdir(parents=True, exist_ok=True)
    (hook.root / "digiquant" / "live" / "engine.py").write_text(
        f"print('{branch}')\n", encoding="utf-8"
    )
    _git(hook.root, "add", "digiquant/live/engine.py")
    args = ["commit", "-q"]
    for message in messages:
        args += ["-m", message]
    _git(hook.root, *args)
    return _git(hook.root, "rev-parse", "HEAD")


def build_hook_repo(tmp_path: Path, object_format: Optional[str] = None) -> Harness:
    """A throwaway checkout with the tracked hook and a commit graph per arm."""
    root = tmp_path / "checkout"
    (root / "scripts" / "hooks").mkdir(parents=True)
    (root / "config").mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log_dir = tmp_path / "logs"
    log_dir.mkdir()

    shutil.copy2(SCRIPT, root / "scripts" / "branch_taxonomy.py")
    shutil.copy2(CONFIG, root / "config" / "branch-taxonomy.json")
    hook = root / "scripts" / "hooks" / "pre-push"
    shutil.copy2(HOOK, hook)
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)

    (root / ".gitleaks.toml").write_text(
        '[allowlist]\ndescription = "stub config for the hook parity tests"\n',
        encoding="utf-8",
    )

    # The two advisory checkers are stubbed — in Python, because the hook runs
    # them as `python3 <checker>`. This suite is about the hook's wiring of them,
    # not their git logic, and a stub makes "was it called, with what, and did the
    # push survive a refusal" observable.
    (root / "scripts" / "branch_restart_check.py").write_text(
        _checker_stub("restart"), encoding="utf-8"
    )
    (root / "scripts" / "branch_age_warning.py").write_text(_checker_stub("age"), encoding="utf-8")
    _write_stub(
        bin_dir / "gitleaks",
        'if [ -n "${FAKE_LOG_DIR:-}" ]; then printf "%s\\n" "$*" >> "$FAKE_LOG_DIR/gitleaks.log"; fi\n'
        'exit "${FAKE_GITLEAKS_EXIT:-0}"\n',
    )

    init = ["init", "-q"]
    if object_format:
        init += ["--object-format", object_format]
    subprocess.run(
        ["git", *init, str(root)],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
        timeout=120,
    )
    _git(root, "symbolic-ref", "HEAD", "refs/heads/develop")
    _git(root, "config", "user.name", "hook-test")
    _git(root, "config", "user.email", "hook-test@example.invalid")
    _git(root, "commit", "-q", "--allow-empty", "-m", "init")
    base = _git(root, "rev-parse", "HEAD")
    _git(root, "update-ref", "refs/remotes/origin/develop", base)
    _git(root, "update-ref", "refs/remotes/local/develop", base)

    _git(root, "checkout", "-q", "-b", "work")
    (root / "docs").mkdir()
    (root / "docs" / "note.md").write_text("a docs change\n", encoding="utf-8")
    _git(root, "add", "docs/note.md")
    _git(root, "commit", "-q", "-m", "docs: a plain change")
    tip = _git(root, "rev-parse", "HEAD")

    _git(root, "checkout", "-q", "-b", "live", "work")
    (root / "digiquant" / "live").mkdir(parents=True)
    (root / "digiquant" / "live" / "engine.py").write_text("print('trade')\n", encoding="utf-8")
    _git(root, "add", "digiquant/live/engine.py")
    _git(root, "commit", "-q", "-m", "feat: touch the live engine")
    live = _git(root, "rev-parse", "HEAD")

    _git(root, "checkout", "-q", "-b", "approved", "work")
    (root / "digiquant" / "live").mkdir(parents=True, exist_ok=True)
    (root / "digiquant" / "live" / "engine.py").write_text("print('approved')\n", encoding="utf-8")
    _git(root, "add", "digiquant/live/engine.py")
    _git(
        root,
        "commit",
        "-q",
        "-m",
        "feat: touch the live engine",
        "-m",
        "Human-Approved-By: Reviewer",
    )
    approved = _git(root, "rev-parse", "HEAD")

    _git(root, "checkout", "-q", "work")
    return Harness(
        root=root,
        hook=hook,
        bin_dir=bin_dir,
        log_dir=log_dir,
        tip=tip,
        live=live,
        approved=approved,
        base=base,
    )


@pytest.fixture()
def hook(tmp_path: Path) -> Harness:
    return build_hook_repo(tmp_path)


# --------------------------------------------------------------------------- #
# 1. The remote allow-list
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("url", ALLOWED_URLS)
def test_the_allow_list_admits_every_documented_destination(hook: Harness, url: str) -> None:
    result = hook.run([ref("feat/model-picker", hook.tip)], url=url)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("url", REFUSED_URLS)
def test_the_allow_list_refuses_everything_else(hook: Harness, url: str) -> None:
    result = hook.run([ref("feat/model-picker", hook.tip)], url=url)
    assert result.returncode == 1, f"{url} was admitted"
    assert "refusing to push to" in result.stderr
    assert "Allowed: github.com/digithings-ai/digithings" in result.stderr


def test_the_allow_list_refuses_before_a_name_is_judged(hook: Harness) -> None:
    """A URL the allow-list refuses must never reach the name check.

    That ordering is the whole consistency contract with
    ``branch_taxonomy.py scope``: the two may classify a URL differently, but
    only ever in the direction of refusing earlier.
    """
    result = hook.run([ref("orch-rebase/whatever", hook.tip)], url="https://example.com/x.git")
    assert result.returncode == 1
    assert "refusing to push to 'https://example.com/x.git'" in result.stderr
    assert "matches no arm of the taxonomy" not in result.stderr
    assert "allowed branch names:" not in result.stderr


# --------------------------------------------------------------------------- #
# 2. The origin/<slug> draft rule
# --------------------------------------------------------------------------- #


def test_origin_local_admits_a_draft(hook: Harness) -> None:
    result = hook.run([ref("origin/wip-thing", hook.tip)], url=ORIGIN_LOCAL_URL)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "name", ["task/42-latency-metric", "feat/model-picker", "main", "origin/Bad"]
)
def test_origin_local_refuses_anything_but_a_draft(hook: Harness, name: str) -> None:
    result = hook.run([ref(name, hook.tip)], url=ORIGIN_LOCAL_URL)
    assert result.returncode == 1, f"{name} was admitted to the Origin-only endpoint"
    assert "cannot go to the Origin-only endpoint" in result.stderr
    assert "origin-local accepts only origin/<slug>" in result.stderr


@pytest.mark.parametrize("url", [GITHUB_URL, MIRROR_URL])
def test_a_draft_is_refused_anywhere_but_the_origin_local_endpoint(hook: Harness, url: str) -> None:
    result = hook.run([ref("origin/wip-thing", hook.tip)], url=url)
    assert result.returncode == 1
    assert "refusing to push 'origin/wip-thing' onto GitHub or the mirror remote" in result.stderr


def test_the_draft_rule_needs_no_python3(hook: Harness, tmp_path: Path) -> None:
    """The allow-list and the draft rule were pure bash in the old hook."""
    env = _minimal_env(hook, tmp_path, with_python3=False, with_gitleaks=True)
    refused = hook.run([ref("task/42-latency-metric", hook.tip)], url=ORIGIN_LOCAL_URL, env=env)
    assert refused.returncode == 1
    assert "Origin-only endpoint" in refused.stderr
    admitted = hook.run([ref("origin/wip-thing", hook.tip)], url=ORIGIN_LOCAL_URL, env=env)
    assert admitted.returncode == 0, admitted.stderr


# --------------------------------------------------------------------------- #
# 3. Protected branches
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("name", "var"), [("main", "ALLOW_MAIN_PUSH"), ("develop", "ALLOW_DEVELOP_PUSH")]
)
def test_a_protected_branch_needs_its_opt_in(hook: Harness, name: str, var: str) -> None:
    refused = hook.run([ref(name, hook.tip)])
    assert refused.returncode == 1
    assert f"refusing to push to '{name}'" in refused.stderr
    assert f"Set {var}=1" in refused.stderr

    admitted = hook.run([ref(name, hook.tip)], env=hook.env(**{var: "1"}))
    assert admitted.returncode == 0, admitted.stderr


@pytest.mark.parametrize("name", ["main", "develop"])
def test_a_protected_name_passes_the_name_check(hook: Harness, name: str) -> None:
    """`main` and `develop` are `protected_exact`: the guard, not the taxonomy, refuses.

    The old hook carried both in its name regex; the taxonomy carries them in
    `protected_exact` and `check` admits them by name. So the refusal a push to
    `develop` gets must be the guard's, never "matches no arm".
    """
    result = hook.run([ref(name, hook.tip)])
    assert result.returncode == 1
    assert "matches no arm" not in result.stderr
    assert "Set ALLOW_" in result.stderr


def test_the_main_guard_needs_no_python3(hook: Harness, tmp_path: Path) -> None:
    env = _minimal_env(hook, tmp_path, with_python3=False)
    result = hook.run([deletion("main")], env=env)
    assert result.returncode == 1
    assert "refusing to push to 'main'" in result.stderr


# --------------------------------------------------------------------------- #
# 4. Deletions
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("zero", [ZERO_SHA1, ZERO_SHA256])
def test_a_deletion_is_exempt_from_the_name_check(hook: Harness, zero: str) -> None:
    """Zero-detection is by width, so a sha256 repo's 64 zeros work too."""
    result = hook.run([deletion("orch-rebase/stranded", zero=zero)])
    assert result.returncode == 0, result.stderr


def test_a_deletion_is_not_secret_scanned(hook: Harness) -> None:
    result = hook.run([deletion("bot/stub-tsv-2459")])
    assert result.returncode == 0, result.stderr
    assert hook.log("gitleaks") == ""


@pytest.mark.parametrize("name", ["main", "develop"])
def test_a_deletion_of_a_protected_branch_is_refused(hook: Harness, name: str) -> None:
    result = hook.run([deletion(name)])
    assert result.returncode == 1
    assert f"refusing to push to '{name}'" in result.stderr


def test_a_deletion_of_a_protected_branch_honours_the_opt_in(hook: Harness) -> None:
    result = hook.run([deletion("develop")], env=hook.env(ALLOW_DEVELOP_PUSH="1"))
    assert result.returncode == 0, result.stderr


def test_a_sha256_repository_treats_a_deletion_as_a_deletion(tmp_path: Path) -> None:
    """A 40-zero literal stops matching here, which would refuse the deletion."""
    hook = build_hook_repo(tmp_path, object_format="sha256")
    assert len(hook.tip) == 64
    result = hook.run([deletion("orch-rebase/stranded", zero=ZERO_SHA256)])
    assert result.returncode == 0, result.stderr


# --------------------------------------------------------------------------- #
# 5. The live-trading guard
# --------------------------------------------------------------------------- #


def test_a_live_trading_change_without_a_trailer_is_refused(hook: Harness) -> None:
    result = hook.run([ref("feat/live-engine", hook.live)])
    assert result.returncode == 1
    assert "live-trading paths changed but no Human-Approved-By trailer" in result.stderr


def test_a_live_trading_change_with_a_trailer_is_admitted(hook: Harness) -> None:
    result = hook.run([ref("feat/live-engine", hook.approved)])
    assert result.returncode == 0, result.stderr


def test_a_change_that_does_not_touch_live_trading_is_admitted(hook: Harness) -> None:
    result = hook.run([ref("feat/model-picker", hook.tip)])
    assert result.returncode == 0, result.stderr
    assert "live-trading" not in result.stderr


def test_a_ref_with_no_diff_base_is_refused(hook: Harness) -> None:
    orphan = _git(hook.root, "commit-tree", f"{hook.tip}^{{tree}}", "-m", "orphan")
    result = hook.run([ref("feat/orphan", orphan)])
    assert result.returncode == 1
    assert "cannot determine a diff base" in result.stderr
    assert "refusing to push unscanned" in result.stderr


def test_a_failing_diff_is_refused(hook: Harness) -> None:
    """An unresolvable remote sha is a base the diff cannot read: refuse."""
    bogus = "b" * 40
    result = hook.run([ref("feat/model-picker", hook.tip, remote_sha=bogus)])
    assert result.returncode == 1
    assert "failed — refusing to push unscanned" in result.stderr


def test_a_marker_in_the_commit_body_does_not_clear_the_gate(hook: Harness) -> None:
    """Only the trailer block counts, which is why the hook asks git for trailers.

    A grep of `%B` for `^Human-Approved-By:` matches this commit — the marker is
    at the start of a body line — so a commit that merely documents the gate
    would clear it. `%(trailers:key=...)` sees no trailer block here and emits
    nothing.
    """
    sha = commit_live_change(
        hook,
        "midbody",
        "feat: touch the live engine",
        "Before pushing, the trailer block must carry\n\n"
        "Human-Approved-By: Reviewer\n\n"
        "which only a human adds.",
    )
    result = hook.run([ref("feat/live-engine", sha)])
    assert result.returncode == 1
    assert "live-trading paths changed but no Human-Approved-By trailer" in result.stderr


def test_a_bare_label_trailer_does_not_clear_the_gate(hook: Harness) -> None:
    """`Human-Approved-By:` with no value is a label, not a co-sign."""
    sha = commit_live_change(hook, "barelabel", "feat: touch the live engine", "Human-Approved-By:")
    result = hook.run([ref("feat/live-engine", sha)])
    assert result.returncode == 1
    assert "live-trading paths changed but no Human-Approved-By trailer" in result.stderr


def test_a_tag_carrying_a_live_trading_change_is_refused(hook: Harness) -> None:
    """Tags are exempt from the *name* check, never from the content scans.

    The old hook scanned every non-deletion ref, so a live-trading change pushed
    as a tag is refused here too — otherwise tagging would be the way out.
    """
    line = f"refs/tags/v1.2.3 {hook.live} refs/tags/v1.2.3 {ZERO_SHA1}\n"
    result = hook.run([line])
    assert result.returncode == 1
    assert "live-trading paths changed" in result.stderr
    assert "cannot determine a diff base" not in result.stderr


def test_the_local_forge_reads_its_diff_base_from_local_develop(hook: Harness) -> None:
    """`local/develop` first, `origin/develop` second — and only the forge does it.

    The two refs are pointed at different commits here: `local/develop` already
    carries the live-trading change, so the forge's base must come from it (an
    empty diff, admitted) while the same sha pushed to GitHub is diffed against
    `origin/develop` and refused.
    """
    _git(hook.root, "update-ref", "refs/remotes/local/develop", hook.live)

    admitted = hook.run([ref("change/516-vibe-usage", hook.live)], url=LOCAL_FORGE_URL)
    assert admitted.returncode == 0, admitted.stderr
    assert f"--log-opts={hook.live}..{hook.live}" in hook.log("gitleaks")

    elsewhere = hook.run([ref("feat/live-engine", hook.live)])
    assert elsewhere.returncode == 1
    assert "live-trading paths changed" in elsewhere.stderr


def test_the_live_trading_guard_needs_no_python3(hook: Harness, tmp_path: Path) -> None:
    env = _minimal_env(hook, tmp_path, with_python3=False)
    result = hook.run([ref("change/516-vibe-usage", hook.live)], url=LOCAL_FORGE_URL, env=env)
    assert result.returncode == 1
    assert "live-trading paths changed" in result.stderr


# --------------------------------------------------------------------------- #
# 6. The gitleaks guard
# --------------------------------------------------------------------------- #


def test_an_unavailable_gitleaks_refuses(hook: Harness, tmp_path: Path) -> None:
    env = _minimal_env(hook, tmp_path, with_python3=True)
    result = hook.run([ref("feat/model-picker", hook.tip)], env=env)
    assert result.returncode == 1
    assert "gitleaks not found — refusing to push" in result.stderr


def test_a_missing_gitleaks_config_refuses(hook: Harness) -> None:
    (hook.root / ".gitleaks.toml").unlink()
    result = hook.run([ref("feat/model-picker", hook.tip)])
    assert result.returncode == 1
    assert ".gitleaks.toml not found" in result.stderr


def test_a_secret_is_refused(hook: Harness) -> None:
    result = hook.run([ref("feat/model-picker", hook.tip)], env=hook.env(FAKE_GITLEAKS_EXIT="1"))
    assert result.returncode == 1
    assert "gitleaks found a secret" in result.stderr


def test_a_clean_scan_is_admitted(hook: Harness) -> None:
    result = hook.run([ref("feat/model-picker", hook.tip)])
    assert result.returncode == 0, result.stderr
    assert f"--log-opts={hook.base}..{hook.tip}" in hook.log("gitleaks")


def test_the_skip_names_every_unscanned_ref(hook: Harness) -> None:
    lines = [ref("feat/first", hook.tip), ref("fix/second", hook.tip)]
    result = hook.run(lines, env=hook.env(PRE_PUSH_SKIP_GITLEAKS="1"))
    assert result.returncode == 0, result.stderr
    assert "PRE_PUSH_SKIP_GITLEAKS=1" in result.stderr
    assert "Refs not scanned:" in result.stderr
    assert "           feat/first" in result.stderr
    assert "           fix/second" in result.stderr
    assert hook.log("gitleaks") == ""


def test_the_gitleaks_guard_needs_no_python3(hook: Harness, tmp_path: Path) -> None:
    env = _minimal_env(hook, tmp_path, with_python3=False, with_gitleaks=False)
    result = hook.run([ref("change/516-vibe-usage", hook.tip)], url=LOCAL_FORGE_URL, env=env)
    assert result.returncode == 1
    assert "gitleaks not found" in result.stderr


# --------------------------------------------------------------------------- #
# 7. The restart (duplicate-work) check
# --------------------------------------------------------------------------- #


def test_a_restart_refusal_blocks_the_push(hook: Harness) -> None:
    env = hook.env(FAKE_RESTART_EXIT="1", FAKE_RESTART_OUT="duplicate of feat/other (3 patches)")
    result = hook.run([ref("feat/restart", hook.tip)], env=env)
    assert result.returncode == 1
    assert "duplicate of feat/other (3 patches)" in result.stderr


def test_a_restart_check_that_passes_is_admitted(hook: Harness) -> None:
    env = hook.env(FAKE_RESTART_OUT="escape applied")
    result = hook.run([ref("feat/resume", hook.tip)], env=env)
    assert result.returncode == 0, result.stderr
    assert "escape applied" in result.stderr


def test_the_restart_check_is_told_the_kind_of_push(hook: Harness) -> None:
    created = hook.run([ref("feat/new", hook.tip)])
    assert created.returncode == 0, created.stderr
    updated = hook.run([ref("feat/new", hook.tip, remote_sha=hook.base)])
    assert updated.returncode == 0, updated.stderr
    logged = hook.log("restart").splitlines()
    assert len(logged) == 2
    assert logged[0].split()[-1] == "--is-create"
    assert "--branch-name feat/new" in logged[0]
    assert logged[1].split()[-1] == "--is-update"


def test_a_missing_restart_checker_skips_loudly(hook: Harness) -> None:
    (hook.root / "scripts" / "branch_restart_check.py").unlink()
    result = hook.run([ref("feat/model-picker", hook.tip)])
    assert result.returncode == 0, result.stderr
    assert "duplicate-work guard skipped" in result.stderr
    assert "scripts/branch_restart_check.py not found" in result.stderr


def test_a_missing_restart_python_skips_loudly(hook: Harness) -> None:
    env = hook.env(BRANCH_RESTART_CHECK_PYTHON="no-such-python")
    result = hook.run([ref("feat/model-picker", hook.tip)], env=env)
    assert result.returncode == 0, result.stderr
    assert "duplicate-work guard skipped — 'no-such-python' not found" in result.stderr


def test_the_restart_checker_path_is_overridable(hook: Harness, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "check.py").write_text(
        "import sys\n\nprint('override ran')\nsys.exit(1)\n", encoding="utf-8"
    )
    env = hook.env(BRANCH_RESTART_CHECK_PATH=str(elsewhere / "check.py"))
    result = hook.run([ref("feat/model-picker", hook.tip)], env=env)
    assert result.returncode == 1
    assert "override ran" in result.stderr


# --------------------------------------------------------------------------- #
# 8. The branch-age warning
# --------------------------------------------------------------------------- #


def test_the_age_warning_never_blocks(hook: Harness) -> None:
    """The checker may exit non-zero; the arm still has no opinion on the push."""
    env = hook.env(FAKE_AGE_EXIT="1", FAKE_AGE_OUT="this branch is 41 days old")
    result = hook.run([ref("feat/stale", hook.tip)], env=env)
    assert result.returncode == 0, result.stderr
    # The arm's own output is `2>&1 || true`, as in the old hook: a warning, on
    # whichever stream the checker chose, and never a refusal.
    assert "this branch is 41 days old" in result.stdout + result.stderr


def test_the_age_warning_is_not_a_refusal_when_the_checker_crashes(hook: Harness) -> None:
    (hook.root / "scripts" / "branch_age_warning.py").write_text(
        "import sys\n\nprint('boom', file=sys.stderr)\nsys.exit(3)\n", encoding="utf-8"
    )
    result = hook.run([ref("feat/stale", hook.tip)])
    assert result.returncode == 0, result.stderr
    assert "boom" in result.stdout + result.stderr


def test_a_missing_age_checker_skips_loudly(hook: Harness) -> None:
    (hook.root / "scripts" / "branch_age_warning.py").unlink()
    result = hook.run([ref("feat/model-picker", hook.tip)])
    assert result.returncode == 0, result.stderr
    assert "branch-age warning skipped" in result.stderr


def test_a_missing_age_python_skips_loudly(hook: Harness) -> None:
    env = hook.env(BRANCH_AGE_WARNING_PYTHON="no-such-python")
    result = hook.run([ref("feat/model-picker", hook.tip)], env=env)
    assert result.returncode == 0, result.stderr
    assert "branch-age warning skipped — 'no-such-python' not found" in result.stderr


def test_a_deletion_is_exempt_from_the_age_warning(hook: Harness) -> None:
    result = hook.run([deletion("feat/old")], env=hook.env(FAKE_AGE_OUT="stale"))
    assert result.returncode == 0, result.stderr
    assert "stale" not in result.stderr
    assert hook.log("age") == ""


# --------------------------------------------------------------------------- #
# 9. One verdict per ref, one exit at the end
# --------------------------------------------------------------------------- #


def test_a_bad_name_does_not_hide_a_live_trading_violation(hook: Harness) -> None:
    """Both refs are reported: exiting inside the loop would lose the second."""
    result = hook.run([ref("Feature/Bad", hook.tip), ref("feat/live-engine", hook.live)])
    assert result.returncode == 1
    assert "Feature/Bad" in result.stderr
    assert "live-trading paths changed" in result.stderr


def test_an_early_refusal_does_not_stop_a_later_scan(hook: Harness) -> None:
    result = hook.run([ref("orch-rebase/whatever", hook.tip), ref("feat/fine", hook.tip)])
    assert result.returncode == 1
    assert "orch-rebase/whatever" in result.stderr
    assert f"--log-opts={hook.base}..{hook.tip}" in hook.log("gitleaks")


def test_the_allowed_names_are_printed_once_for_the_batch(hook: Harness) -> None:
    result = hook.run([ref("Feature/One", hook.tip), ref("Feature/Two", hook.tip)])
    assert result.returncode == 1
    assert result.stderr.count("allowed branch names:") == 1
    assert "--no-verify" in result.stderr


#: Every arm that refuses must do so with `failed=1; continue`. An `exit 1` there
#: ends the loop and the refs after it are never examined, so the four cases below
#: pair each such arm with a violation on the *next* ref and require both reports.
#: One case per arm, because passing one of them says nothing about the others.


def test_a_draft_refusal_does_not_hide_a_later_live_trading_violation(hook: Harness) -> None:
    lines = [ref("origin/wip-thing", hook.tip), ref("feat/live-engine", hook.live)]
    result = hook.run(lines)
    assert result.returncode == 1
    assert "refusing to push 'origin/wip-thing' onto GitHub" in result.stderr
    assert "live-trading paths changed" in result.stderr


def test_an_origin_local_refusal_does_not_hide_a_later_violation(hook: Harness) -> None:
    """The Origin-only endpoint admits just `origin/<slug>`, so that is the second ref."""
    lines = [ref("task/42-latency-metric", hook.tip), ref("origin/live-engine", hook.live)]
    result = hook.run(lines, url=ORIGIN_LOCAL_URL)
    assert result.returncode == 1
    assert "cannot go to the Origin-only endpoint" in result.stderr
    assert "live-trading paths changed" in result.stderr


def test_a_missing_diff_base_does_not_hide_a_later_live_trading_violation(hook: Harness) -> None:
    orphan = _git(hook.root, "commit-tree", f"{hook.tip}^{{tree}}", "-m", "orphan")
    lines = [ref("feat/orphan", orphan), ref("feat/live-engine", hook.live)]
    result = hook.run(lines)
    assert result.returncode == 1
    assert "cannot determine a diff base" in result.stderr
    assert "live-trading paths changed" in result.stderr


def test_a_live_trading_refusal_does_not_hide_a_later_bad_name(hook: Harness) -> None:
    result = hook.run([ref("feat/live-engine", hook.live), ref("Feature/Bad", hook.tip)])
    assert result.returncode == 1
    assert "live-trading paths changed" in result.stderr
    assert "Feature/Bad" in result.stderr
    assert "allowed branch names:" in result.stderr


# --------------------------------------------------------------------------- #
# 10. What the name-only hook already did (#545)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("name", OPTION_SHAPED)
def test_an_option_shaped_name_is_refused(hook: Harness, name: str) -> None:
    result = hook.run([ref(name, hook.tip)])
    assert result.returncode == 1, f"{name} was admitted; the checker's help path exits 0"
    assert "begins with '-'" in result.stderr
    assert "usage:" not in result.stderr


def test_a_checker_that_exits_zero_without_a_verdict_is_refused(hook: Harness) -> None:
    (hook.root / "scripts" / "branch_taxonomy.py").write_text(
        "import sys\n"
        "if sys.argv[1] == 'scope':\n"
        "    print('github')\n"
        "    sys.exit(0)\n"
        "print('usage: branch_taxonomy.py check ...')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    result = hook.run([ref("feat/fine", hook.tip)])
    assert result.returncode == 1
    assert "gave no verdict" in result.stderr


def test_an_unreadable_destination_is_refused(hook: Harness) -> None:
    (hook.root / "scripts" / "branch_taxonomy.py").write_text(
        "import sys\nprint('', file=sys.stderr)\nsys.exit(1)\n", encoding="utf-8"
    )
    result = hook.run([ref("feat/fine", hook.tip)])
    assert result.returncode == 1
    assert "cannot tell which destination" in result.stderr


def test_a_broken_scope_check_refuses_before_the_name_check(hook: Harness) -> None:
    """The `exit 1` after a failed `scope` carries the refusal on its own.

    The checker below fails `scope` and would *admit* `check`, so if the hook
    carried on past the scope failure the push would go through: that is what
    makes this test fail when the `exit 1` is dropped.
    """
    (hook.root / "scripts" / "branch_taxonomy.py").write_text(
        "import sys\n"
        "if sys.argv[1] == 'scope':\n"
        "    print('traceback: config/branch-taxonomy.json is unreadable', file=sys.stderr)\n"
        "    sys.exit(2)\n"
        "print('admitted: the name check would have said yes')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    result = hook.run([ref("feat/fine", hook.tip)])
    assert result.returncode == 1
    assert "cannot tell which destination" in result.stderr
    assert "(exit 2)" in result.stderr
    assert "branch-taxonomy.json is unreadable" in result.stderr
    assert "the name check would have said yes" not in result.stderr


def test_a_broken_scope_check_refuses_even_when_the_name_check_would_too(hook: Harness) -> None:
    """A checker that cannot run at all: the refusal names the scope step."""
    (hook.root / "scripts" / "branch_taxonomy.py").write_text(
        "import sys\nsys.exit(1)\n", encoding="utf-8"
    )
    result = hook.run([ref("feat/fine", hook.tip)])
    assert result.returncode == 1
    assert "cannot tell which destination" in result.stderr
    assert "(exit 1)" in result.stderr
    assert "gave no verdict" not in result.stderr


def test_a_change_branch_is_local_forge_only(hook: Harness) -> None:
    admitted = hook.run([ref("change/516-vibe-usage", hook.tip)], url=LOCAL_FORGE_URL)
    assert admitted.returncode == 0, admitted.stderr
    refused = hook.run([ref("change/516-vibe-usage", hook.tip)], url=GITHUB_URL)
    assert refused.returncode == 1
    assert "local-forgejo only" in refused.stderr


@pytest.mark.parametrize("remote_ref", ["refs/tags/v9.9.9", "refs/notes/commits"])
def test_a_tag_or_note_is_not_name_checked(hook: Harness, remote_ref: str) -> None:
    line = f"{remote_ref} {hook.tip} {remote_ref} {ZERO_SHA1}\n"
    result = hook.run([line])
    assert result.returncode == 0, result.stderr


def test_the_name_check_is_driven_by_the_config(hook: Harness) -> None:
    """The hook carries no name regex: retire an arm and the same push is refused."""
    config = hook.root / "config" / "branch-taxonomy.json"
    config.write_text(
        config.read_text(encoding="utf-8")
        .replace('"id": "conventional"', '"id": "conventional-retired"')
        .replace('"(feat|fix|docs|chore|revert)/[a-z0-9-]+"', '"Zretired-conventional/[a-z0-9-]+"'),
        encoding="utf-8",
    )
    result = hook.run([ref("feat/fine", hook.tip)])
    assert result.returncode == 1
    assert "matches no arm of the taxonomy" in result.stderr


def test_the_hook_is_executable_and_runs_under_bash() -> None:
    """The installer's wrapper only execs this file, so the shebang decides."""
    text = HOOK.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env bash\n")
    assert os.access(HOOK, os.X_OK)
    # bash 3.2 is what ships as /bin/sh on macOS and what the old hook had to run
    # on, so the arms stay inside its syntax.
    assert "3.2 compatible" in text
    assert "declare -A" not in text


def test_the_old_hooks_make_target_claim_is_gone() -> None:
    """`make hooks-install` does not exist; naming it sends people to a dead end."""
    text = HOOK.read_text(encoding="utf-8")
    assert "make hooks-install" not in text
    assert "scripts/install_hooks.py install" in text


# --------------------------------------------------------------------------- #
# 11. Without python3
# --------------------------------------------------------------------------- #


def test_without_python3_the_name_check_refuses(hook: Harness, tmp_path: Path) -> None:
    """Fail closed: an unjudged name is not an admitted one."""
    env = _minimal_env(hook, tmp_path, with_python3=False)
    result = hook.run([ref("feat/model-picker", hook.tip)], env=env)
    assert result.returncode == 1
    assert "python3 is not on PATH" in result.stderr
    assert "Refusing rather than passing unjudged" in result.stderr


def test_without_python3_the_allow_list_still_refuses(hook: Harness, tmp_path: Path) -> None:
    env = _minimal_env(hook, tmp_path, with_python3=False)
    result = hook.run(
        [ref("feat/model-picker", hook.tip)], url="https://example.com/x.git", env=env
    )
    assert result.returncode == 1
    assert "refusing to push to 'https://example.com/x.git'" in result.stderr


def test_without_python3_a_clean_push_still_needs_the_content_scans(
    hook: Harness, tmp_path: Path
) -> None:
    """The bash-only arms are the whole gate when python3 is absent."""
    env = _minimal_env(hook, tmp_path, with_python3=False, with_gitleaks=True)
    result = hook.run([ref("change/516-vibe-usage", hook.tip)], url=LOCAL_FORGE_URL, env=env)
    assert result.returncode == 0, result.stderr
    assert hook.log("gitleaks") != ""


def test_without_python3_a_protected_branch_is_refused_despite_its_opt_in(
    hook: Harness, tmp_path: Path
) -> None:
    """The header says so, because it is surprising: ALLOW_*_PUSH alone is not enough.

    `main` and `develop` are `protected_exact` — the guard refuses them, but the
    name check is what admits them past the taxonomy, and without python3 there is
    no admission to be had.
    """
    env = _minimal_env(hook, tmp_path, with_python3=False, with_gitleaks=True)
    result = hook.run([ref("develop", hook.tip)], env={**env, "ALLOW_DEVELOP_PUSH": "1"})
    assert result.returncode == 1
    assert "python3 is not on PATH" in result.stderr
    assert "Set ALLOW_DEVELOP_PUSH=1" not in result.stderr


def test_the_header_states_the_python3_free_protected_branch_consequence() -> None:
    text = HOOK.read_text(encoding="utf-8")
    assert "ALLOW_MAIN_PUSH=1 /" in text
    assert "ALLOW_DEVELOP_PUSH=1" in text


# --------------------------------------------------------------------------- #
# 12. Malformed and degenerate ref lines
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("line", ["feat/fine\n", "feat/fine 1a2b3c\n", "\tonly-a-ref\n"])
def test_a_ref_line_with_missing_fields_is_refused(hook: Harness, line: str) -> None:
    """git sends four fields; anything else is a line nothing can judge.

    Skipping these made a fail-closed gate read as clean: with no remote ref there
    is no name to check, with no local sha there is no range to diff, so the
    live-trading and gitleaks scans silently never ran.
    """
    result = hook.run([line])
    assert result.returncode == 1, f"'{line.strip()}' was skipped"
    assert "malformed ref line" in result.stderr


def test_a_malformed_line_is_refused_before_any_scan_runs(hook: Harness) -> None:
    result = hook.run([f"feat/fine {hook.tip}\n"])
    assert result.returncode == 1
    assert "malformed ref line" in result.stderr
    assert "live-trading" not in result.stderr
    assert hook.log("gitleaks") == ""


def test_a_blank_line_is_still_skipped(hook: Harness) -> None:
    result = hook.run(["\n", ref("feat/fine", hook.tip), "\n"])
    assert result.returncode == 0, result.stderr
    assert "malformed" not in result.stderr


def test_a_branch_ref_with_an_empty_name_is_refused(hook: Harness) -> None:
    """`refs/heads/` is a branch ref with a name nothing can admit, not a tag.

    The old hook refused it: the `refs/heads/*` case arm decided the question and
    the empty name then failed the name regex.
    """
    line = f"refs/heads/ {hook.tip} refs/heads/ {ZERO_SHA1}\n"
    result = hook.run([line])
    assert result.returncode == 1
    assert "the branch name is empty" in result.stderr
    assert "cannot determine a diff base" not in result.stderr


def test_an_empty_branch_name_is_refused_on_the_origin_local_endpoint(hook: Harness) -> None:
    line = f"refs/heads/ {hook.tip} refs/heads/ {ZERO_SHA1}\n"
    result = hook.run([line], url=ORIGIN_LOCAL_URL)
    assert result.returncode == 1
    assert "cannot go to the Origin-only endpoint" in result.stderr


def test_an_empty_branch_name_is_refused_without_python3(hook: Harness, tmp_path: Path) -> None:
    env = _minimal_env(hook, tmp_path, with_python3=False, with_gitleaks=True)
    line = f"refs/heads/ {hook.tip} refs/heads/ {ZERO_SHA1}\n"
    result = hook.run([line], env=env)
    assert result.returncode == 1
    assert "python3 is not on PATH" in result.stderr


# --------------------------------------------------------------------------- #
# Real pushes
# --------------------------------------------------------------------------- #


def test_a_real_push_to_a_local_bare_repo_is_refused_by_the_allow_list(tmp_path: Path) -> None:
    """A local path is not one of the allowed destinations — parity keeps that.

    The old hook refused it too, so the hook cannot be exercised end to end
    against a local bare repository; this test pins the refusal rather than
    letting the wrapper look like it silently stopped working.
    """
    hook = build_hook_repo(tmp_path)
    ih.install(hook.root)
    bare = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "-q", "--bare", str(bare)],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
        timeout=120,
    )
    result = subprocess.run(
        ["git", "-C", str(hook.root), "push", str(bare), "HEAD:refs/heads/feat/model-picker"],
        capture_output=True,
        text=True,
        env=hook.env(),
        timeout=180,
    )
    assert result.returncode != 0, result.stdout
    assert "refusing to push to" in result.stderr
    landed = subprocess.run(
        ["git", "-C", str(bare), "for-each-ref", "--format=%(refname)"],
        capture_output=True,
        text=True,
        env=GIT_ENV,
        timeout=60,
    ).stdout
    assert landed == ""


def test_a_real_push_refuses_on_the_url_before_the_name(tmp_path: Path) -> None:
    hook = build_hook_repo(tmp_path)
    ih.install(hook.root)
    bare = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "-q", "--bare", str(bare)],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
        timeout=120,
    )
    result = subprocess.run(
        ["git", "-C", str(hook.root), "push", str(bare), "HEAD:refs/heads/orch-rebase/whatever"],
        capture_output=True,
        text=True,
        env=hook.env(),
        timeout=180,
    )
    assert result.returncode != 0
    assert "refusing to push to" in result.stderr
    assert "matches no arm" not in result.stderr


# --------------------------------------------------------------------------- #
# A PATH with only the commands a case needs
# --------------------------------------------------------------------------- #


def _minimal_env(
    hook: Harness,
    tmp_path: Path,
    *,
    with_python3: bool,
    with_gitleaks: bool = False,
) -> Dict[str, str]:
    """A PATH holding only the tools a python-free (or gitleaks-free) case needs.

    ``bash`` is on it because the hook's shebang is ``/usr/bin/env bash``: drop it
    and the test would measure the kernel's error instead of the hook's.
    """
    bin_dir = tmp_path / "narrow-bin"
    bin_dir.mkdir(exist_ok=True)
    wanted = ["git", "bash", "dirname", "head", "grep"]
    if with_python3:
        wanted.append("python3")
    if with_gitleaks:
        wanted.append("gitleaks")
    for name in wanted:
        resolved = hook.bin_dir / name if (hook.bin_dir / name).exists() else shutil.which(name)
        assert resolved, f"{name} is needed to build a PATH for this test"
        link = bin_dir / name
        if not link.exists():
            link.symlink_to(resolved)
    env = {key: value for key, value in GIT_ENV.items() if key not in HOOK_VARS}
    env["PATH"] = str(bin_dir)
    env["FAKE_LOG_DIR"] = str(hook.log_dir)
    return env
