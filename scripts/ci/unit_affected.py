#!/usr/bin/env python3
"""Map changed paths to pytest selectors for Forgejo light CI (unit-affected).

Fail-closed: any non-docs path that does not match PREFIX_MAP causes exit 2 so
the map must be extended before the light job can claim coverage. Docs-only
changes report mode=docs (skip unit). Mapped changes report mode=affected and
a deduplicated pytest path list on stdout / GITHUB_OUTPUT.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Longest-prefix wins. Values are pytest path args (directories or files).
PREFIX_MAP: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("tests/db/", ("tests/db",)),
    ("tests/dc/", ("tests/dc",)),
    ("tests/dg/", ("tests/dg",)),
    ("tests/dk/", ("tests/dk",)),
    ("tests/dq/", ("tests/dq",)),
    ("tests/ds/", ("tests/ds",)),
    ("tests/dsk/", ("tests/dsk",)),
    ("tests/dsm/", ("tests/dsm",)),
    ("tests/dv/", ("tests/dv",)),
    ("tests/dvo/", ("tests/dvo",)),
    ("tests/scripts/", ("tests/scripts",)),
    ("tests/", ("tests",)),
    ("digibase/", ("tests/db",)),
    ("digibot/", ("tests/dc",)),
    ("digigraph/", ("tests/dg",)),
    ("digikey/", ("tests/dk",)),
    ("digiquant/", ("tests/dq",)),
    ("digisearch/", ("tests/ds",)),
    ("digiskills/", ("tests/dsk",)),
    ("digism/", ("tests/dsm",)),
    ("digivault/", ("tests/dv",)),
    ("digivoice/", ("tests/dvo",)),
    ("digidev/", ("digidev/tests",)),
    ("digillm/", ("digillm/tests",)),
    ("digifetch/", ("digifetch/tests",)),
    ("digitrace/", ("tests",)),  # no dedicated short prefix; keep honest via tests/
    ("scripts/ci/", ("tests/scripts",)),
    # The repo-local copy of the review gate (make review-gate) is pinned to
    # digidev/lib/gate.py by tests/scripts/test_review_gate_copy.py.
    (".digidev/", ("tests/scripts",)),
    ("scripts/", ("tests/scripts",)),
    # The R0 export pins are checked by tests/scripts.
    ("config/r0-export", ("tests/scripts",)),
    # Tables read by unit-marked tests/scripts suites (provider probes/key
    # checks, BYOK catalog refresh).
    ("config/provider-", ("tests/scripts",)),
    ("config/byok-providers.json", ("tests/scripts",)),
    ("config/model_modes.yaml", ("tests/scripts",)),
    ("config/litellm", ("tests/scripts",)),
    # Read by digivoice runtime (catalog, settings, rewrite): its own suite.
    ("config/digivoice-rewrite-models.json", ("tests/dvo",)),
    # Catch-all for the rest of config/: tests/config is unit-marked and reads
    # the model catalog, its exemptions, the litellm aliases and the contract,
    # so a catalog or stack-config refresh must run it rather than fail closed.
    ("config/", ("tests/config",)),
    ("config/contract/generated/compose.env", ("tests/scripts",)),
    # Root Makefile: its test targets are guarded by tests/scripts (#280).
    ("Makefile", ("tests/scripts",)),
    # The release manifest mirrors the digichat package version and
    # scripts/ci_paths.yaml already routes it to the release guards, so a
    # hand-cut version change is not docs-only and must not fail `scope` closed.
    (".release-please-manifest.json", ("tests/scripts",)),
    # tests/scripts/test_gitignore_knowledge_policy.py asserts .gitignore's
    # confidential-data and scratch rules, so an edit there is not docs-only.
    (".gitignore", ("tests/scripts",)),
    # Root files that a tests/scripts suite reads directly: the credential
    # placeholders in `.env.example`, the gitleaks rules, and the plugin the
    # projects-path guard test loads by path (#214 edits them, so a docs-only
    # fast path would be wrong).
    (".env.example", ("tests/scripts",)),
    (".gitleaks.toml", ("tests/scripts",)),
    (".opencode/plugins/projects-path-guard.js", ("tests/scripts",)),
    # Root ruff config: read by the `lint` job, which runs on every pull request,
    # and by no pytest suite. Unmapped it fails `scope` closed, so a config-only
    # change could not open a pull request at all (#281).
    ("ruff.toml", ()),
    # Root packaging and workspace config. No suite asserts it, but a dependency
    # or source-table change breaks imports first, so the light lane runs the
    # same root suite the full workflow's `unit` job runs (#411).
    ("pyproject.toml", ("tests",)),
    # Readers of the root lock, not the whole scripts tree. `tests/baseline`
    # guards that this is the only lock. Two scripts tests parse its packages
    # and pins (`test_digisearch_published_extras.py`,
    # `test_r0_export_toolchain.py`). `tests/test_ci_config.py` reads the ruff
    # pin the light lint step greps out of the lock.
    # `ci/licence-gate/test_product_gate.py` hashes the lock against the
    # inventory's two binding fields, and a lock-only edit drifts that binding
    # silently: 50fd176aaa changed the lock and did not rebind, so the gate
    # exits 2 on every branch until it is fixed. One node ID, not the whole
    # file: `test_exports_the_real_workspace_lock` runs `uv export --frozen`
    # against the root lock through `scripts/r0_export/wheels.py`, so a pin
    # change must reach it too. The other tests/scripts files do not open the
    # lock, so a pin change must not select that whole tree (#411).
    (
        "uv.lock",
        (
            "tests/baseline",
            "tests/scripts/test_digisearch_published_extras.py",
            "tests/scripts/test_r0_export_toolchain.py",
            "tests/scripts/test_r0_export_wheels.py::test_exports_the_real_workspace_lock",
            "tests/test_ci_config.py",
            "ci/licence-gate",
        ),
    ),
    # Collection config and the root conftest (which loads the paid-LLM guard)
    # apply to the whole root tree, so changing either runs the root suite (#411).
    ("pytest.ini", ("tests",)),
    ("conftest.py", ("tests",)),
    # The agent surface: `tests/agents/test_agents_init_profiles.py` reads the real
    # `agents.yml`, and `agents/sources/` is what the generator emits from (#411).
    ("agents.yml", ("tests/agents",)),
    ("agents/", ("tests/agents",)),
    # Generated agent surfaces (`make agents-init`) and the ownership file: no
    # pytest suite reads them, so a change here needs lint, not unit (#411).
    (".claude/", ()),
    (".cursor/", ()),
    ("CODEOWNERS", ()),
    # The licence gate's inventory names this image by path (images.json).
    ("infra/docker/Dockerfile.digillm", ("ci/licence-gate",)),
    ("ci/licence-gate/", ("ci/licence-gate",)),
    # The self-host pull path: `tests/config/test_compose_ghcr_publish.py` reads
    # `infra/self-host/compose.ghcr.yml` and holds it against the publish
    # workflows, so that suite is the lane. Unmapped, the file failed `scope`
    # closed and a self-host compose change could not run its own guard (#520).
    ("infra/self-host/", ("tests/config",)),
    # No Python unit suites here: the JS apps and packages are covered by the
    # web lane's own CI, and the stack config is exercised by tests/config on
    # the GitHub full workflow. Mapping them to no selectors keeps a config- or
    # frontend-only pull request out of unit-affected while every path NOT
    # listed anywhere in this map still fails closed (2026-11-23).
    ("apps/", ()),
    ("packages/", ()),
    ("clients/", ()),
    ("docker-compose.yml", ()),
    ("package-lock.json", ()),
    # Root files no Python or JS suite reads; the same rule as above — mapped to
    # no selectors so a rename-only change to them does not fail closed (#214),
    # while any path absent from this map still does.
    (".dockerignore", ()),
    (".gitleaksignore", ()),
    (".prettierignore", ()),
    (".sctl.yml", ()),
    (".vscode/launch.json", ()),
    (".vulture_whitelist.py", ()),
    ("eslint.base.mjs", ()),
    ("tsconfig.base.json", ()),
)

# Paths that never require unit-affected (lint/scope only on light CI).
DOCS_PREFIXES: tuple[str, ...] = (
    "docs/",
    "website/",
    ".github/",
    ".forgejo/",
    "openwiki/",
    "openspec/",
)

DOCS_ROOT_NAMES: frozenset[str] = frozenset(
    {
        "README.md",
        "AGENTS.md",
        "CLAUDE.md",
        "ARCHITECTURE.md",
        "CONTRIBUTING.md",
        "ONBOARDING.md",
        "RELEASES.md",
        "ROADMAP.md",
        "BRANCHING.md",
        "LICENSE",
        "LICENSE.md",
        "SECURITY.md",
        "NOTICE",
        "CHANGELOG.md",
    }
)

DOCS_SUFFIXES: tuple[str, ...] = (".md", ".mdx", ".rst", ".txt")


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def changed_files(base_ref: str) -> list[str]:
    merge_base = git("merge-base", base_ref, "HEAD")
    raw = git("diff", "--name-only", merge_base, "HEAD")
    return [line.strip().replace("\\", "/") for line in raw.splitlines() if line.strip()]


def is_docs_only(path: str) -> bool:
    if path in DOCS_ROOT_NAMES or ("/" not in path and path.endswith(DOCS_SUFFIXES)):
        return True
    for prefix in DOCS_PREFIXES:
        if path.startswith(prefix):
            return True
    if path.endswith("/AGENTS.md") or path.endswith("/CLAUDE.md"):
        return True
    if path.endswith("/ARCHITECTURE.md") or path.endswith("/README.md"):
        return True
    return False


def map_path(path: str) -> tuple[str, ...] | None:
    """Return pytest selectors, or None if the path is unmapped (fail-closed)."""
    if is_docs_only(path):
        return ()
    best: tuple[str, ...] | None = None
    best_len = -1
    for prefix, selectors in PREFIX_MAP:
        if path.startswith(prefix) and len(prefix) > best_len:
            best = selectors
            best_len = len(prefix)
    return best


def classify(files: list[str]) -> tuple[str, list[str], list[str]]:
    """Return (mode, pytest_paths, unmapped).

    mode is docs | affected | unmapped.
    """
    selectors: list[str] = []
    unmapped: list[str] = []
    saw_code = False
    for path in files:
        mapped = map_path(path)
        if mapped is None:
            unmapped.append(path)
            continue
        if mapped:
            saw_code = True
            selectors.extend(mapped)
    if unmapped:
        return "unmapped", [], unmapped
    if not saw_code:
        return "docs", [], []
    # stable unique
    seen: set[str] = set()
    ordered: list[str] = []
    for item in selectors:
        if item not in seen:
            seen.add(item)
            ordered.append(item)
    return "affected", ordered, []


# Trees that ship tests without @pytest.mark.unit. `pytest <path> -m unit`
# selects nothing there and exits 5, so the light workflow runs these paths
# without the marker (2026-11-23: every digidev change failed unit-affected).
MARKERLESS: tuple[str, ...] = ("digidev/tests",)


def split_marked(paths: list[str]) -> tuple[list[str], list[str]]:
    """(paths that need -m unit, paths that must run without it)."""
    marked: list[str] = []
    plain: list[str] = []
    for path in paths:
        (plain if path in MARKERLESS else marked).append(path)
    return marked, plain


def write_output(mode: str, paths: list[str]) -> None:
    out = os.environ.get("GITHUB_OUTPUT")
    if not out:
        return
    marked, plain = split_marked(paths)
    with open(out, "a", encoding="utf-8") as handle:
        handle.write(f"mode={mode}\n")
        handle.write(f"pytest_paths={' '.join(paths)}\n")
        handle.write(f"pytest_paths_marked={' '.join(marked)}\n")
        handle.write(f"pytest_paths_plain={' '.join(plain)}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base",
        default=os.environ.get("UNIT_AFFECTED_BASE", "origin/develop"),
        help="git ref to diff against (merge-base with HEAD)",
    )
    parser.add_argument(
        "--files-from",
        help="optional file listing paths (one per line) instead of git diff",
    )
    args = parser.parse_args(argv)

    if args.files_from:
        files = [
            line.strip().replace("\\", "/")
            for line in Path(args.files_from).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    else:
        try:
            files = changed_files(args.base)
        except subprocess.CalledProcessError as exc:
            print(f"unit_affected: git error: {exc}", file=sys.stderr)
            return 1

    if not files:
        print("unit_affected: no changed files; treating as docs-only")
        write_output("docs", [])
        return 0

    mode, paths, unmapped = classify(files)
    if mode == "unmapped":
        print("unit_affected: fail-closed — unmapped paths (extend PREFIX_MAP):", file=sys.stderr)
        for path in unmapped:
            print(f"  {path}", file=sys.stderr)
        write_output("unmapped", [])
        return 2

    write_output(mode, paths)
    print(f"unit_affected: mode={mode} files={len(files)} pytest_paths={paths or '-'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
