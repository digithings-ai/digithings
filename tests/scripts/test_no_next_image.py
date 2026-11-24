"""sharp cannot reach a shipped image (digithings#96).

`sharp` is not declared anywhere in this repository; it arrives as an optional dependency
of `next`, and the prebuilt `@img/sharp-libvips-*` binaries statically embed imagequant
(GPL-3.0-or-later). Chris's decision was to drop it from the shipped image rather than carry
the obligation, so the guarantee this suite protects is:

- no application code imports `next/image`, which is the only thing that makes Next's
  optimiser reachable (and therefore the only reason sharp would be needed at runtime);
- both Next app configs pin `images.unoptimized`, so the optimiser is inert even if a
  future import slips past;
- nothing declares `sharp` directly, so removing it stays a build-config concern — the in-repo
  Dockerfile deletes its standalone copies in the builder stage after `next build`
  (digithings#367) — and not a manifest edit somebody has to remember.

If a test here fails, the fix is a discussion about the licence, not a loosened assertion.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_SOURCE_DIRS = (ROOT / "apps",)
SOURCE_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}

# Vendored templates under `reference/` are excluded from the build by
# apps/digichat/tsconfig.json, tests are not shipped, and next-env.d.ts only
# carries a type reference. Everything else under `apps/` is compiled.
SKIP_PARTS = {"node_modules", ".next", "dist", "out", "reference"}

NEXT_IMAGE = re.compile(
    r"""(?:from|import)\s*\(?\s*["']next/image(?:\.js)?["']|require\(\s*["']next/image["']\s*\)"""
)


def _source_files() -> list[Path]:
    files: list[Path] = []
    for base in APP_SOURCE_DIRS:
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix not in SOURCE_SUFFIXES:
                continue
            if any(part in SKIP_PARTS for part in path.parts):
                continue
            if ".test." in path.name or path.name == "next-env.d.ts":
                continue
            if path.name in {"next.config.ts", "next.config.mjs", "next.config.js"}:
                continue
            files.append(path)
    return files


def test_no_application_code_imports_next_image() -> None:
    offenders = []
    for path in _source_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        if NEXT_IMAGE.search(text):
            offenders.append(str(path.relative_to(ROOT)))

    assert offenders == [], (
        "next/image makes Next's optimiser reachable, and the optimiser is what would need "
        "sharp/@img/sharp-libvips (GPL-3.0-or-later imagequant). See digithings#96 before "
        f"reintroducing it: {offenders}"
    )


def test_next_apps_pin_images_unoptimized() -> None:
    configs = [ROOT / "apps/digichat/next.config.ts", ROOT / "apps/digiweb/next.config.mjs"]
    for config in configs:
        text = config.read_text(encoding="utf-8")
        assert re.search(r"images:\s*\{\s*unoptimized:\s*true", text), (
            f"{config.relative_to(ROOT)} must set `images: {{ unoptimized: true }}` so the "
            "image optimiser can never pull a GPL libvips into a shipped artifact (#96)"
        )


def test_no_manifest_declares_sharp() -> None:
    offenders = []
    for manifest in ROOT.rglob("package.json"):
        if any(part in {"node_modules", ".next", ".worktrees"} for part in manifest.parts):
            continue
        try:
            doc = json.loads(manifest.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        for field in ("dependencies", "devDependencies", "optionalDependencies"):
            if "sharp" in (doc.get(field) or {}):
                offenders.append(f"{manifest.relative_to(ROOT)}:{field}")

    assert offenders == [], (
        "sharp may only arrive as an optional dependency of next: a direct declaration would make "
        "this project depend on it deliberately, and the builder-stage deletion (digithings#367) "
        f"would then be hiding a declared dependency (#96). Found: {offenders}"
    )
