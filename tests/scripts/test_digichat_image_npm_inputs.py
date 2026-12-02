"""Every ``@digithings-ai/*`` package ``packages/ui`` imports must ship in the image.

2026-11-19 (A6 run, merge 1ddf3f2b): DataTap's ACR build of the digichat image
died inside ``next build`` with ``Module not found: Can't resolve
'@digithings-ai/perf-math/live-performance-kpis'``. ``packages/ui`` had taken a
runtime dependency on ``perf-math`` (``components/finance-tearsheet/index.ts``
re-exports it), but the image carried only the ``ui`` and ``catalog`` tarballs,
so the package existed in the monorepo and nowhere in the build context.

Nothing in the generator or the Dockerfile could notice that: both list packages
by hand, and a hand-kept list of imports is exactly what goes stale. This module
derives the answer from the import sites and from the font loader's paths, and
pins the three places the list is written down — ``NPM_PACKAGES``/``NPM_MANIFESTS``
in the generator, the digichat Dockerfile's COPY and ``tar`` lines, and the
composite action's guard — so the next folded package fails here instead of in a
cloud build.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
UI_SRC = REPO / "packages" / "ui" / "src"
#: ``packages/ui``'s one font loader. It reaches the vendored faces through a
#: filesystem path rather than a module specifier, so the import scan below
#: cannot see that package.
UI_FONTS = REPO / "packages" / "ui" / "design" / "fonts.ts"
DOCKERFILE = REPO / "apps" / "digichat" / "Dockerfile"
ACTION = REPO / ".github" / "actions" / "package-digichat-image-inputs" / "action.yml"
GENERATOR = REPO / "scripts" / "package_r5_image_inputs.py"

#: ``packages/ui`` importing itself is what the image's ``ui`` tarball is for.
SELF = "@digithings-ai/ui"

#: A module specifier, from either an ``import``/``export ... from`` or a
#: side-effect import. Deep paths (``.../perf-math/live-performance-kpis``)
#: resolve to the package name: the image ships the package, not one subpath.
_SPECIFIER = re.compile(
    r"""(?:\bfrom|\bimport)\s*\(?\s*["'](@digithings-ai/[A-Za-z0-9._-]+)"""
)
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_TARBALL_GUARD = re.compile(r'if\s+\[\s*"\$tarballs"\s*!=\s*"(\d+)"\s*\]')

#: A ``next/font/local`` face, as ``packages/ui/design/fonts.ts`` writes it:
#: ``path: "../../digifonts/fonts/openmono/woff2/OpenMono-Bold.woff2"``. The
#: first segment after the two ``../`` is the workspace package directory. The
#: path is read by the compiler, not npm, so a missing tree fails in
#: ``next build`` with a font-path error instead of a module-not-found one.
_FONT_PATH = re.compile(r"""path:\s*["']\.\./\.\./([A-Za-z0-9._-]+)/""")


def _strip_comments(text: str) -> str:
    """Drop comments so a doc example is not read as an import.

    Only whole-line ``//`` and JSDoc continuation lines are dropped, plus
    ``/* ... */`` blocks: an inline ``//`` would swallow the rest of a line that
    may hold real code, and a URL inside a string may contain one.
    """
    kept = []
    for line in _BLOCK_COMMENT.sub("", text).splitlines():
        stripped = line.strip()
        if stripped.startswith("//") or stripped.startswith("*"):
            continue
        kept.append(line)
    return "\n".join(kept)


def _ui_imported_packages() -> set[str]:
    """The non-self ``@digithings-ai/*`` packages ``packages/ui/src`` imports."""
    found: set[str] = set()
    files = sorted(
        path
        for path in UI_SRC.rglob("*")
        if path.is_file() and path.suffix in (".ts", ".tsx")
    )
    assert files, f"no .ts/.tsx sources under {UI_SRC}"
    for path in files:
        text = _strip_comments(path.read_text(encoding="utf-8"))
        found.update(name for name in _SPECIFIER.findall(text) if name != SELF)
    return found


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("package_r5_image_inputs", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _joined(path: Path) -> str:
    """A Dockerfile/action body with ``\\`` continuations joined into one line."""
    return path.read_text(encoding="utf-8").replace("\\\n", " ")


def _assert_packed(module: ModuleType, dockerfile: str, action: str, package: str) -> None:
    """The image carries ``package``: the generator packs it and all three places name it."""
    short = package.split("/", 1)[1]
    assert package in module.NPM_PACKAGES, (
        f"packages/ui reaches {package}, but the digichat image does not pack it: "
        f"add it to NPM_PACKAGES in scripts/package_r5_image_inputs.py"
    )
    assert short in module.NPM_MANIFESTS, (
        f"{package} is packed but has no NPM_MANIFESTS entry, so its source tree "
        f"would go unfingerprinted and npm ci would install a manifest the image "
        f"never COPYs"
    )
    assert module.NPM_MANIFESTS[short] == REPO / "packages" / short / "package.json", (
        f"NPM_MANIFESTS[{short!r}] must point at packages/{short}/package.json so the "
        f"Dockerfile's COPY and the packed workspace are the same tree"
    )
    copy_line = (
        f"COPY image-packages/digichat/manifests/{short}/package.json "
        f"packages/{short}/package.json"
    )
    assert copy_line in dockerfile, (
        f"apps/digichat/Dockerfile must COPY the {short} manifest at "
        f"{short}/package.json ({copy_line}): package-lock.json already resolves "
        f"node_modules/{package} from that path, so npm ci refuses the tree without it"
    )
    tar_line = (
        f"tar -xzf /tmp/digi-npm/digithings-ai-{short}-*.tgz -C packages/{short}"
    )
    assert tar_line in dockerfile, (
        f"apps/digichat/Dockerfile must unpack {package} with "
        f"`{tar_line}` or the build fails with Module not found"
    )
    manifest_guard = f"image-packages/digichat/manifests/{short}/package.json"
    assert manifest_guard in action, (
        f"{ACTION.relative_to(REPO)} must check {manifest_guard}, the path the "
        f"Dockerfile COPYs for {package}"
    )


def test_ui_imports_are_packed_into_the_digichat_image() -> None:
    packages = _ui_imported_packages()
    assert packages, (
        f"packages/ui/src imports no non-self @digithings-ai package, so this test "
        f"would pass vacuously; the specifier regex ({_SPECIFIER.pattern}) is broken"
    )

    module = _generator()
    dockerfile = _joined(DOCKERFILE)
    action = _joined(ACTION)
    checked = 0
    for package in sorted(packages):
        _assert_packed(module, dockerfile, action, package)
        checked += 1
    # A zero here would mean the loop never ran, which reads as a pass otherwise.
    assert checked == len(packages) > 0


def test_ui_local_font_faces_are_packed_into_the_digichat_image() -> None:
    """``next/font/local`` names a package by path, not by module specifier.

    ``packages/ui/design/fonts.ts`` loads every digimono face from
    ``../../digifonts/fonts/openmono/woff2/...``, and ``packages/ui`` declares
    ``@digithings-ai/digifonts`` as a workspace dependency for it. The import
    scan above never sees that: the compiler reads the file, npm resolves the
    workspace, so both the manifest ``npm ci`` links and the unpacked tarball
    have to be in the build context. Without them ``next build`` fails on a
    missing font path, and the image carries no faces at all.
    """
    faces = sorted(set(_FONT_PATH.findall(_strip_comments(UI_FONTS.read_text(encoding="utf-8")))))
    assert faces, (
        f"{UI_FONTS.relative_to(REPO)} names no ../../<package>/ font path, so this "
        f"test would pass vacuously; the path regex ({_FONT_PATH.pattern}) is broken"
    )

    module = _generator()
    dockerfile = _joined(DOCKERFILE)
    action = _joined(ACTION)
    for short in faces:
        _assert_packed(module, dockerfile, action, f"@digithings-ai/{short}")


def test_action_tarball_guard_matches_packed_workspaces() -> None:
    """The composite action fails the step when a tarball the image needs is absent.

    Its count is a literal in shell, so it drifts the moment a workspace is added
    to ``NPM_PACKAGES``. Asserted against ``len(NPM_PACKAGES)`` rather than a
    number, so the guard stays true as the list grows.
    """
    module = _generator()
    match = _TARBALL_GUARD.search(ACTION.read_text(encoding="utf-8"))
    assert match is not None, (
        f"{ACTION.relative_to(REPO)} has no `if [ \"$tarballs\" != \"N\" ]` guard; "
        f"without it a partial npm tree builds an image that dies in next build"
    )
    expected = len(module.NPM_PACKAGES)
    assert int(match.group(1)) == expected, (
        f"{ACTION.relative_to(REPO)} expects {match.group(1)} tarball(s), but "
        f"NPM_PACKAGES packs {expected}; the guard must equal the packed workspace count"
    )
    # The error text quotes the same number; a guard that fails with a stale count
    # sends the reader looking for the wrong tarball.
    assert f"expected {expected} " in ACTION.read_text(encoding="utf-8")
