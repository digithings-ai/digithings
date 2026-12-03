"""The push half of scripts/local-deploy/publish_image.sh (moving release cut).

Why this exists
---------------
DigiChat moved to the moving ``0.1.0`` release line (Chris, 2 Dec 2026): every
cut replaces the ``v0.1.0`` tag instead of bumping a number. The script used to
refuse any name that was already published ("cut a new patch version"), which
was right for numbered releases and wrong for a moving one — and it had no
immutable name at all, so a deploy could not pin a build or roll back to the
previous cut (DataTap's deploy review, 2 Dec 2026).

So the push half has these rules, and a wrong one is silent: the registry keeps
serving whatever it last accepted.

* an immutable ``v<version>-<short sha>`` name is published exactly once,
  because a deploy pins it;
* the moving ``v<version>`` name is replaced, but only while the version is the
  pinned moving one — a numbered release republished under the same name still
  means someone forgot to cut a new one;
* the immutable name is pushed first, so a failed immutable push publishes
  nothing and a failed moving push still leaves a deployable cut;
* every existing refusal survives: a rehearsal ``sha-`` image, a registry that
  cannot answer (refused, never guessed), and the single-name digillm path.

The check runs the real block from the script, extracted by its first line, in
a subshell that keeps the script's own ``set -euo pipefail``, with a fake
``docker`` on the function namespace: ``manifest inspect`` answers for one name
and can be told to answer "denied", ``push`` is recorded and can be told to
fail. No registry, no daemon, no image.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "local-deploy" / "publish_image.sh"

#: The push half starts at the approval guard and runs to the end of the file.
BLOCK_ANCHOR = ': "${LOCAL_DEPLOY_APPROVED_BY'

#: Same options the script runs under, so an aborted push is not swallowed.
HARNESS = r"""
set -euo pipefail
PRESENT="$PRESENT"
UNREADABLE="${UNREADABLE:-}"
PUSH_FAIL="${PUSH_FAIL:-}"
NAME="$NAME"
VERSION="$VERSION"
IMMUTABLE="$IMMUTABLE"
PUSH=1
LOCAL_DEPLOY_APPROVED_BY=tester
docker() {
  if [ "$1" = manifest ]; then
    name="${3:-}"
    if [ "$name" = "$PRESENT" ]; then echo "manifest ok"; return 0; fi
    if [ "$name" = "$UNREADABLE" ]; then echo "denied: unauthorized" >&2; return 1; fi
    echo "manifest unknown: $name" >&2
    return 1
  fi
  if [ "$1" = push ]; then
    if [ "${2:-}" = "$PUSH_FAIL" ]; then echo "denied: push refused" >&2; return 1; fi
    echo "FAKEPUSH ${2:-}"
    return 0
  fi
  return 0
}
source "$BLOCK"
"""

CH = "ghcr.io/digithings-ai/digichat"


def _block() -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    start = text.index(BLOCK_ANCHOR)
    return text[start:]


def run_case(
    *,
    present: str,
    name: str,
    version: str,
    immutable: str,
    unreadable: str = "",
    push_fail: str = "",
) -> tuple[int, str]:
    """Run the push block once; return (exit code, stdout+stderr)."""
    block = _block()
    program = HARNESS.replace('source "$BLOCK"', block)
    env = {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "PRESENT": present,
        "UNREADABLE": unreadable,
        "PUSH_FAIL": push_fail,
        "NAME": name,
        "VERSION": version,
        "IMMUTABLE": immutable,
    }
    result = subprocess.run(
        ["bash", "-c", program],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    return result.returncode, result.stdout + result.stderr


def test_moving_cut_publishes_the_immutable_name_first() -> None:
    rc, out = run_case(
        present="", name=f"{CH}:v0.1.0", version="0.1.0", immutable=f"{CH}:v0.1.0-abc123456789"
    )
    assert rc == 0, out
    pushed = [line for line in out.splitlines() if line.startswith("FAKEPUSH ")]
    assert pushed == [f"FAKEPUSH {CH}:v0.1.0-abc123456789", f"FAKEPUSH {CH}:v0.1.0"], out


def test_recut_replaces_the_moving_name() -> None:
    rc, out = run_case(
        present=f"{CH}:v0.1.0",
        name=f"{CH}:v0.1.0",
        version="0.1.0",
        immutable=f"{CH}:v0.1.0-abc123456789",
    )
    assert rc == 0, out
    assert "is published already and is replaced" in out, out


def test_immutable_name_is_published_once() -> None:
    rc, out = run_case(
        present=f"{CH}:v0.1.0-abc123456789",
        name=f"{CH}:v0.1.0",
        version="0.1.0",
        immutable=f"{CH}:v0.1.0-abc123456789",
    )
    assert rc == 1, out
    assert "an immutable cut name is published once" in out, out
    assert "FAKEPUSH" not in out, out


def test_numbered_release_is_still_published_once() -> None:
    rc, out = run_case(
        present=f"{CH}:v2.8.1",
        name=f"{CH}:v2.8.1",
        version="2.8.1",
        immutable=f"{CH}:v2.8.1-abc123456789",
    )
    assert rc == 1, out
    assert "cut a new patch version" in out, out
    assert "FAKEPUSH" not in out, out


def test_numbered_first_publish_pushes_both_names() -> None:
    rc, out = run_case(
        present="", name=f"{CH}:v2.8.1", version="2.8.1", immutable=f"{CH}:v2.8.1-abc123456789"
    )
    assert rc == 0, out
    assert f"PUSHED {CH}:v2.8.1-abc123456789 (immutable)" in out, out


def test_digillm_keeps_the_single_name_behaviour() -> None:
    rc, out = run_case(
        present="ghcr.io/digithings-ai/digillm:0.1.0",
        name="ghcr.io/digithings-ai/digillm:0.1.0",
        version="0.1.0",
        immutable="",
    )
    assert rc == 1, out
    assert "digillm:0.1.0 is already published" in out, out

    rc, out = run_case(
        present="", name="ghcr.io/digithings-ai/digillm:0.1.0", version="0.1.0", immutable=""
    )
    assert rc == 0, out
    assert "PUSHED ghcr.io/digithings-ai/digillm:0.1.0" in out, out


def test_rehearsal_image_is_never_pushed() -> None:
    rc, out = run_case(present="", name=f"{CH}:sha-abc123456789", version="0.1.0", immutable="")
    assert rc == 1, out
    assert "must never be pushed" in out, out


def test_unreadable_registry_refuses_the_immutable_name() -> None:
    rc, out = run_case(
        present="",
        name=f"{CH}:v0.1.0",
        version="0.1.0",
        immutable=f"{CH}:v0.1.0-abc123456789",
        unreadable=f"{CH}:v0.1.0-abc123456789",
    )
    assert rc == 1, out
    assert "refusing to guess" in out, out
    assert "FAKEPUSH" not in out, out


def test_unreadable_registry_refuses_to_replace_the_moving_name() -> None:
    rc, out = run_case(
        present="",
        name=f"{CH}:v0.1.0",
        version="0.1.0",
        immutable=f"{CH}:v0.1.0-abc123456789",
        unreadable=f"{CH}:v0.1.0",
    )
    assert rc == 1, out
    assert "refusing to guess" in out, out
    assert "FAKEPUSH" not in out, out


def test_failed_immutable_push_publishes_nothing_else() -> None:
    rc, out = run_case(
        present="",
        name=f"{CH}:v0.1.0",
        version="0.1.0",
        immutable=f"{CH}:v0.1.0-abc123456789",
        push_fail=f"{CH}:v0.1.0-abc123456789",
    )
    assert rc == 1, out
    assert "nothing else was pushed" in out, out
    assert f"FAKEPUSH {CH}:v0.1.0\n" not in out, out


def test_failed_moving_push_leaves_the_immutable_cut_deployable() -> None:
    rc, out = run_case(
        present="",
        name=f"{CH}:v0.1.0",
        version="0.1.0",
        immutable=f"{CH}:v0.1.0-abc123456789",
        push_fail=f"{CH}:v0.1.0",
    )
    assert rc == 1, out
    assert f"FAKEPUSH {CH}:v0.1.0-abc123456789" in out, out
    assert "finish the moving tag by hand" in out, out
