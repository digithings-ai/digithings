#!/usr/bin/env python3
"""Fail when the retired digichat build-time edition lock comes back.

Branding is config-only: ``chrome.attribution`` (default on) and
``chrome.loading`` are deployment YAML, and one image serves every
deployment (#489 reversed). So the image build inputs, the product source and
the CI workflows must not carry the old ``DIGICHAT_EDITION`` wiring, and house
or trial YAML may set ``attribution: false`` / ``loading: none`` freely.

Run from the repo root: python3 scripts/check_digichat_no_edition_lock.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: Build inputs and CI files that once carried the lock.
FILES = (
    "apps/digichat/Dockerfile",
    "apps/digichat/next.config.ts",
    "scripts/local-deploy/publish_image.sh",
    ".github/workflows/public-ci.yml",
    ".forgejo/workflows/public-ci-light.yml",
)
#: Product source is scanned too; tests are exempt (schema.test.ts keeps a
#: negative control that sets the retired variables on purpose).
SRC = "apps/digichat/src"
SRC_SUFFIXES = {".ts", ".tsx", ".js", ".mjs"}

RETIRED = re.compile(
    r"DIGICHAT_EDITION|isOssEdition|editionFromEnv|check_digichat_oss_edition"
)


def _is_test(path: Path) -> bool:
    return ".test." in path.name or ".spec." in path.name


def find_violations(root: Path) -> list[str]:
    """Return one ``path:line: text`` entry per retired-lock reference."""
    candidates = [root / rel for rel in FILES]
    src = root / SRC
    if src.is_dir():
        candidates += sorted(
            p for p in src.rglob("*") if p.suffix in SRC_SUFFIXES and not _is_test(p)
        )
    violations: list[str] = []
    for path in candidates:
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            if RETIRED.search(line):
                violations.append(f"{path.relative_to(root)}:{number}: {line.strip()}")
    return violations


def main() -> int:
    violations = find_violations(ROOT)
    if violations:
        print(
            "the digichat edition lock was retired (branding is config-only); "
            "remove these references:",
            file=sys.stderr,
        )
        print("\n".join(violations), file=sys.stderr)
        return 1
    print("no digichat edition lock ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
