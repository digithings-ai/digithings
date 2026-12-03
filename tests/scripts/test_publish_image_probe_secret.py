"""The boot probe's environment in scripts/local-deploy/publish_image.sh.

Why this exists
---------------
The probe boots the image and waits for ``/healthz``. It used to boot it with no
environment at all, on the theory that production supplies what it needs by
``secretRef`` and that a rehearsal handing the container an environment proves a
configuration the release never runs. That theory broke against DigiChat's own
startup guard: ``apps/digichat/src/instrumentation.ts`` calls
``assertAuthSecretUsable()``, which fails closed with "AUTH_SECRET is not set",
so the container exited before serving and the probe tested the guard rather
than the image. The 2026-12-03 cut could build the image and not publish it.

The rule now (Chris, 3 Dec 2026): the probe supplies ONLY the image's required
secret — a fresh ``AUTH_SECRET`` generated in the process — and nothing else.
These tests pin the whole command, not a fragment, so a second variable cannot
ride along in a form a substring check would miss (``--env``, ``--env-file``, a
pass-through ``-e NAME``, an extra flag on a continuation line). They also pin
that the secret is never written to the log: no ``echo``/``printf`` carries it
and xtrace is never switched on, since the script tees its own output.

Text assertions are the right instrument here: the value of the rule is exactly
which arguments the probe passes, and running it would need a daemon and a built
image.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "local-deploy" / "publish_image.sh"

#: The whole probe command, whitespace-normalised. Every argument is intentional.
EXPECTED_PROBE = (
    'docker run --detach --rm --publish 127.0.0.1::3000 '
    '-e AUTH_SECRET="$(openssl rand -base64 32)" "$NAME"'
)


def _script() -> str:
    return SCRIPT.read_text()


def _probe_command() -> str:
    """The digichat `probe_container="$(docker run …)"` command, normalised.

    Continuation backslashes are dropped and whitespace is collapsed, so the
    comparison is about the arguments rather than the line wrapping. The digillm
    branch uses `probe_container=` too but without the command substitution, so
    the substitution is what selects the digichat path.
    """
    body = _script()
    match = re.search(r'probe_container="\$\((.*?)\)"\n', body, re.DOTALL)
    assert match, "the digichat probe command was not found in the script"
    return " ".join(match.group(1).replace("\\\n", " ").split())


def test_probe_command_is_exactly_the_required_secret_and_nothing_else() -> None:
    """One variable rides along: the required secret. Every other argument is pinned.

    A substring check for `-e AUTH_SECRET=` would still pass with `--env FOO=bar`,
    `--env-file`, a pass-through `-e FOO` or an extra flag appended, so the whole
    command is compared instead.
    """
    assert _probe_command() == EXPECTED_PROBE


def test_probe_secret_is_generated_per_run() -> None:
    """The value comes from openssl at run time, never a literal that could leak."""
    command = _probe_command()
    assert "$(openssl rand -base64 32)" in command
    passed = re.findall(r"-e\s+([A-Za-z_][A-Za-z0-9_]*)=", command)
    assert passed == ["AUTH_SECRET"], passed


def test_the_probe_no_longer_boots_bare() -> None:
    """The old bare form is gone, not merely supplemented."""
    assert 'docker run --detach --rm --publish 127.0.0.1::3000 "$NAME"' not in _script()


def test_the_secret_is_never_written_to_the_log() -> None:
    """No echo/printf carries it, and xtrace is never enabled (the script tees)."""
    for line in _script().splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if "AUTH_SECRET" in stripped and ("echo" in stripped or "printf" in stripped):
            pytest.fail(f"the probe secret is printed on this line: {stripped}")
    for line in _script().splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        # `set -x`, `set -euxo pipefail`, `set -e -x`, `set -o xtrace` and
        # `true; set -x` are one behaviour: the secret lands in the log the
        # script tees. The long form is the spelling a careful editor writes.
        if re.search(r"(^|[;&|]\s*)set\s[^;#]*(-[A-Za-z]*x|\bxtrace\b)", stripped):
            pytest.fail(f"xtrace would write the probe secret into the log: {stripped}")


def test_the_comment_states_what_the_probe_proves() -> None:
    """The contract is written down where the next editor reads it."""
    body = _script()
    assert "required secret" in body
    assert "fails closed" in body
    assert "never logged or echoed" in body
