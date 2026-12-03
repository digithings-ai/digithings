#!/usr/bin/env python3
"""Build-only image check for Forgejo light CI (``image-build-check.yml``).

Two jobs share this module:

``static``
    Parse every candidate Dockerfile and fail on the things that break a build
    before any layer runs: a missing ``COPY``/``ADD`` source (relative to the
    build context, which is the repository root for every image here), a
    floating ``:latest`` or untagged ``FROM`` base, and a Dockerfile named in
    the contract that is not in the tree. Cheap, no network, no daemon.

``matrix``
    Decide which images changed, so a pull request only builds what it touched.
    A pull request runs this job unfiltered, so this decides whether anything
    builds at all; a develop push is still path-filtered at the workflow level.

Why not ``docker build``: the Forgejo runner's job containers get no docker
socket (``docker_host: "-"``) and no ``CAP_SYS_ADMIN`` (``privileged: false``),
so buildah/podman cannot even ``unshare(CLONE_NEWUSER)``. The build legs use the
kaniko executor, which needs only ``chroot``. Background and the measured
runner limits: docs/agents/PUBLIC_CI_SPLIT.md, "Image build check".
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Build context is the repository root for every image (each Dockerfile's
#: header says so: ``docker build -f <path> .``), because the service images
#: COPY sibling packages (digibase, digikey, ...) out of the monorepo.
CONTEXT = "."


@dataclass(frozen=True)
class Image:
    """One ``(name, dockerfile)`` pair the workflow can build."""

    name: str
    dockerfile: str


#: Built on every affected pull request. Each entry's install closure is small
#: enough for the runner's 2-CPU / 5 GiB job container.
IMAGES: tuple[Image, ...] = (
    Image("digivault-mcp", "digivault/Dockerfile.mcp"),
    Image("digivault", "digivault/Dockerfile"),
    Image("digikey", "digikey/Dockerfile"),
    Image("digibot", "digibot/Dockerfile"),
    Image("digitrace", "digitrace/Dockerfile"),
    Image("digiquant-mcp", "digiquant/Dockerfile.mcp"),
    Image("digigraph", "digigraph/Dockerfile"),
)

#: In the contract, but only built on a manual dispatch that opts in. Both pull
#: a dependency set measured in gigabytes (digisearch: chromadb + onnxruntime +
#: the minilm extras; digiquant: nautilus-trader), which does not fit the light
#: runner's job clock and would hold one of its two slots for the whole build.
HEAVY_IMAGES: tuple[Image, ...] = (
    Image("digisearch", "digisearch/Dockerfile"),
    Image("digiquant", "digiquant/Dockerfile"),
)

#: Dockerfiles this check deliberately does not build, with the reason. Kept in
#: step with ci/licence-gate/images.json by tests/config/test_image_build_check.py.
EXCLUDED: dict[str, str] = {
    "apps/digichat/Dockerfile": "node:22-alpine npm ci image, not a Python service closure",
    "apps/digichat/reference/assistant-ui-templates/base-assistant-ui/Dockerfile": (
        "reference template, not built or published by this repository"
    ),
    "apps/digichat/reference/assistant-ui-templates/product-page-assistant/Dockerfile": (
        "reference template, not built or published by this repository"
    ),
    "apps/digichat/reference/assistant-ui-templates/webpage-assistant/Dockerfile": (
        "reference template, not built or published by this repository"
    ),
    "digiquant/Dockerfile.sandbox": (
        "pip install -r of a generated requirements file that is not in the tree"
    ),
    "infra/docker/Dockerfile.digillm": "litellm[proxy] image; not part of this matrix yet",
}

#: Paths that invalidate every matrix leg: they are the shared inputs of every
#: service image (workspace layout and dependency export).
SHARED_PATHS: frozenset[str] = frozenset({"pyproject.toml", "uv.lock"})

FROM_RE = re.compile(r"^FROM\s+(?P<base>\S+)(?:\s+[Aa][Ss]\s+(?P<stage>\S+))?\s*$")
COPY_RE = re.compile(r"^(?P<op>COPY|ADD)\s+(?P<args>.*)$")
FLAG_RE = re.compile(r"^--[A-Za-z-]+(=.*)?$")
DIGEST_RE = re.compile(r"@sha256:[0-9a-f]{64}$")
REMOTE_RE = re.compile(r"^[a-z]+://")


def directives(dockerfile: Path) -> list[str]:
    """Logical Dockerfile lines: continuations joined, comments and blanks dropped."""
    lines: list[str] = []
    pending = ""
    for raw in dockerfile.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if line.lstrip().startswith("#"):
            continue
        if not line.strip() and not pending:
            continue
        if line.endswith("\\"):
            pending += line[:-1] + " "
            continue
        merged = (pending + line).strip()
        pending = ""
        if merged:
            lines.append(merged)
    if pending.strip():
        lines.append(pending.strip())
    return lines


def froms(dockerfile: Path) -> list[str]:
    """Every ``FROM`` base image, excluding references to an earlier stage."""
    stages: set[str] = set()
    bases: list[str] = []
    for line in directives(dockerfile):
        match = FROM_RE.match(line)
        if not match:
            continue
        base = match.group("base")
        if match.group("stage"):
            stages.add(match.group("stage").lower())
        if base.lower() not in stages:
            bases.append(base)
    return bases


def copy_sources(dockerfile: Path) -> list[str]:
    """Source paths of every ``COPY``/``ADD`` that reads from this build context."""
    sources: list[str] = []
    for line in directives(dockerfile):
        match = COPY_RE.match(line)
        if not match:
            continue
        tokens = [token for token in shlex.split(match.group("args")) if not FLAG_RE.match(token)]
        # A --from= copy reads another stage's filesystem, not the context. The
        # flag itself was dropped above, so detect it from the raw argument list.
        if "--from" in match.group("args") or "--from=" in match.group("args"):
            continue
        if len(tokens) < 2:
            continue
        for source in tokens[:-1]:
            if REMOTE_RE.match(source):
                continue
            sources.append(source)
    return sources


def check_dockerfile(dockerfile: Path) -> list[str]:
    """Problems that would fail the build, as human-readable strings."""
    problems: list[str] = []
    bases = froms(dockerfile)
    if not bases:
        problems.append("no FROM line")
    for base in bases:
        if base.endswith(":latest") or (":" not in base.rsplit("/", 1)[-1] and "@" not in base):
            problems.append(f"FROM {base} is not pinned to a tag or digest")
    for source in copy_sources(dockerfile):
        target = (REPO_ROOT / CONTEXT / source).resolve()
        if any(char in source for char in "*?["):
            if not list(target.parent.glob(target.name)):
                problems.append(f"COPY source matches nothing: {source}")
            continue
        if not target.exists():
            problems.append(f"COPY source is missing from the build context: {source}")
    return problems


def run_static(*, quiet: bool = False) -> int:
    """Check every contract Dockerfile. Returns an exit code; prints the summary."""
    failures: dict[str, list[str]] = {}
    unpinned: dict[str, list[str]] = {}
    for image in IMAGES + HEAVY_IMAGES:
        dockerfile = REPO_ROOT / image.dockerfile
        if not dockerfile.is_file():
            failures[image.dockerfile] = ["Dockerfile is not in the tree"]
            continue
        problems = check_dockerfile(dockerfile)
        if problems:
            failures[image.dockerfile] = problems
        for base in froms(dockerfile):
            if not DIGEST_RE.search(base):
                unpinned.setdefault(image.dockerfile, []).append(base)

    if not quiet:
        for dockerfile, bases in sorted(unpinned.items()):
            print(f"note: {dockerfile} FROM is tagged but not digest-pinned: {', '.join(bases)}")
        for dockerfile in sorted(failures):
            for problem in failures[dockerfile]:
                print(f"FAIL {dockerfile}: {problem}")
        covered = len(IMAGES) + len(HEAVY_IMAGES)
        print(
            f"checked {covered} Dockerfiles "
            f"({len(IMAGES)} built per pull request, {len(HEAVY_IMAGES)} opt-in): "
            f"{len(failures)} failing"
        )
    return 1 if failures else 0


def affected(changed: list[str], *, include_heavy: bool = False) -> tuple[list[Image], list[Image]]:
    """Split the contract into ``(selected, skipped_heavy)`` for a change set."""
    selected: list[Image] = []
    skipped: list[Image] = []
    normalized = {path.strip().removeprefix("./") for path in changed if path.strip()}
    # A change to the shared workspace inputs (the root lock/manifest or any
    # package ``pyproject.toml``) or to this check's own files invalidates every
    # leg, so every leg runs: it errs wide rather than under-selecting.
    untargeted = (
        bool(normalized & SHARED_PATHS)
        or any(path.endswith("/pyproject.toml") for path in normalized)
        or any(
            path.startswith("scripts/ci/") or path.startswith(".forgejo/workflows/")
            for path in normalized
        )
    )
    for image in IMAGES + HEAVY_IMAGES:
        hit = untargeted or image.dockerfile in normalized
        if not hit:
            continue
        if image in HEAVY_IMAGES and not include_heavy:
            skipped.append(image)
        else:
            selected.append(image)
    return selected, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("static", help="check every contract Dockerfile")

    matrix = sub.add_parser("matrix", help="which images a change set affects")
    source = matrix.add_mutually_exclusive_group(required=True)
    source.add_argument("--changed", type=Path, help="file of changed paths, one per line")
    source.add_argument("--all", action="store_true", help="treat every image as affected")
    matrix.add_argument(
        "--include-heavy",
        action="store_true",
        help="also select the opt-in heavy images (digisearch, digiquant service)",
    )
    matrix.add_argument(
        "--github-output",
        action="store_true",
        help="write count/any/images to $GITHUB_OUTPUT instead of stdout",
    )

    args = parser.parse_args(argv)

    if args.command == "static":
        return run_static()

    changed = (
        [image.dockerfile for image in IMAGES + HEAVY_IMAGES]
        if args.all
        else [line for line in args.changed.read_text(encoding="utf-8").splitlines() if line]
    )
    selected, skipped = affected(changed, include_heavy=args.include_heavy)
    images = ",".join(image.name for image in selected)
    payload = {"count": len(selected), "any": bool(selected), "images": images}

    if args.github_output:
        import os

        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as handle:
            for key, value in payload.items():
                handle.write(f"{key}={str(value).lower() if isinstance(value, bool) else value}\n")
    print(
        f"affected: {images or '(none)'}"
        + (f" | opt-in skipped: {','.join(i.name for i in skipped)}" if skipped else ""),
        file=sys.stderr if args.github_output else sys.stdout,
    )
    if not args.github_output:
        print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
