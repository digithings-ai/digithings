#!/usr/bin/env python3
"""Fail when the oss image build drops its edition, or a house config opts out.

The official image is the publish_image.sh digichat build. It passes
DIGICHAT_EDITION=oss. The Dockerfile keeps the default empty, so a trial
build that does not pass the arg stays the default edition. House YAML
copied into the image must not set loading none or attribution false.
Trial and fixture documents are not that house config.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = ROOT / "apps/digichat/Dockerfile"
PUBLISH = ROOT / "scripts/local-deploy/publish_image.sh"
CONFIG = ROOT / "apps/digichat/config"

SKIP_FILES = {CONFIG / "datatap-trial-shared.yaml"}
SKIP_DIRS = {CONFIG / "fixtures"}


def main() -> int:
    errors: list[str] = []
    dockerfile = DOCKERFILE.read_text()
    for needle in (
        'ARG DIGICHAT_EDITION=""',
        "ENV DIGICHAT_EDITION=$DIGICHAT_EDITION",
        "ENV NEXT_PUBLIC_DIGICHAT_EDITION=$DIGICHAT_EDITION",
    ):
        if needle not in dockerfile:
            errors.append(f"{DOCKERFILE.relative_to(ROOT)} is missing {needle}")
    if dockerfile.count('ARG DIGICHAT_EDITION=""') < 2:
        errors.append("Dockerfile must declare DIGICHAT_EDITION in the builder and the runner")
    if '--build-arg "DIGICHAT_EDITION=oss"' not in PUBLISH.read_text():
        errors.append("publish_image.sh does not build the official image with DIGICHAT_EDITION=oss")

    paths = sorted(CONFIG.rglob("*.yaml")) + sorted(CONFIG.rglob("*.yml"))
    for path in paths:
        if path in SKIP_FILES or any(parent in SKIP_DIRS for parent in path.parents):
            continue
        text = path.read_text()
        if "loading: none" in text or "attribution: false" in text:
            errors.append(
                f"{path.relative_to(ROOT)} is copied into the image and sets "
                "loading none or attribution false"
            )

    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("oss edition lock ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
