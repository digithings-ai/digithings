"""The no-edition-lock guard: one digichat image, branding is config-only.

The build-time edition lock (#489, ``DIGICHAT_EDITION``) was reversed. The
guard keeps it gone: it fails when edition wiring reappears in the build
inputs or the CI workflows, and it must not forbid the config opt-outs
(``chrome.attribution: false``, ``chrome.loading: none``) the lock used to ban.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
_SCRIPT = REPO / "scripts" / "check_digichat_no_edition_lock.py"

pytestmark = pytest.mark.unit


def _load():
    spec = importlib.util.spec_from_file_location("check_digichat_no_edition_lock", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tree(root: Path, overrides: dict[str, str] | None = None) -> Path:
    files = {
        "apps/digichat/Dockerfile": "FROM node\nARG DIGICHAT_VERSION=dev\n",
        "apps/digichat/next.config.ts": "export default {};\n",
        "scripts/local-deploy/publish_image.sh": 'docker build --build-arg "DIGICHAT_VERSION=1" .\n',
        ".github/workflows/public-ci.yml": "jobs: {}\n",
        ".forgejo/workflows/public-ci-light.yml": "jobs: {}\n",
        "apps/digichat/src/lib/branding.ts": "export const on = true;\n",
        "apps/digichat/config/house.yaml": "chrome:\n  attribution: false\n  loading: none\n",
    }
    files.update(overrides or {})
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def test_clean_tree_passes_and_config_opt_outs_are_allowed(tmp_path: Path) -> None:
    assert _load().find_violations(_tree(tmp_path)) == []


@pytest.mark.parametrize(
    "rel, text",
    [
        ("apps/digichat/Dockerfile", 'ARG DIGICHAT_EDITION=""\n'),
        ("apps/digichat/next.config.ts", "env: { NEXT_PUBLIC_DIGICHAT_EDITION: 'oss' }\n"),
        (
            "scripts/local-deploy/publish_image.sh",
            'docker build --build-arg "DIGICHAT_EDITION=oss" .\n',
        ),
        (".github/workflows/public-ci.yml", "run: python3 scripts/check_digichat_oss_edition.py\n"),
        (".forgejo/workflows/public-ci-light.yml", "env:\n  DIGICHAT_EDITION: oss\n"),
        ("apps/digichat/src/lib/branding.ts", "export const isOssEdition = () => true;\n"),
    ],
)
def test_reintroduced_edition_wiring_is_reported(tmp_path: Path, rel: str, text: str) -> None:
    violations = _load().find_violations(_tree(tmp_path, {rel: text}))
    assert len(violations) == 1
    assert rel in violations[0]


def test_the_real_tree_has_no_edition_lock() -> None:
    assert _load().main() == 0
