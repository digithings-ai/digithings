"""The production gate on ``dt deploy`` (digithings#396).

Before this change the gate was ``DT_DEPLOY_APPROVED_BY == "chris"`` and both the
constant and the literal were published in this repository, so any reader could
satisfy it. Now the variable only names the approver (an audit trail), and what
stands in front of an upload is an interactive confirmation that refuses every
non-interactive caller.

That is a deliberate-action gate, not a capability boundary, and one test below
pins the difference: a caller that allocates a pty *can* answer the prompt. The
credential that authorises an upload is ``CLOUDFLARE_API_TOKEN``, which this
module never reads. The docstrings say exactly that, because a test or a comment
claiming "an agent cannot pass" would be false.

Every refusal is asserted with its reason, because a refusal that cannot say why
is the failure mode that makes an agent retry instead of stopping.
"""

from __future__ import annotations

import dataclasses
import importlib.machinery
import importlib.util
import io
import json
import os
import pty
import sys
from pathlib import Path

import pytest

from scripts.localstack import deploy

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]


class _FakeStdin:
    """A stdin that is, or is not, a terminal, and answers once."""

    def __init__(self, answer: str = "", *, tty: bool = True) -> None:
        self._answer = answer
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty

    def readline(self) -> str:
        return self._answer


def _run(monkeypatch, env, target_env="production", answer="yes", tty=True):
    monkeypatch.setattr(sys, "stdin", _FakeStdin(answer, tty=tty))
    stderr = io.StringIO()
    monkeypatch.setattr(sys, "stderr", stderr)
    approved, reason = deploy.approval_state(env, target_env)
    return approved, reason, stderr.getvalue()


def test_dev_is_refused_even_with_an_approver(monkeypatch):
    approved, reason, prompt = _run(
        monkeypatch, {deploy.APPROVAL_ENV: "the maintainer"}, target_env="dev"
    )

    assert approved is False
    assert "no hosted dev Cloudflare stack" in reason
    assert prompt == "", "a refusal before the gate must not prompt"


def test_an_unknown_target_is_refused(monkeypatch):
    approved, reason, _ = _run(
        monkeypatch, {deploy.APPROVAL_ENV: "the maintainer"}, target_env="staging"
    )

    assert approved is False
    assert "staging" in reason and deploy.TARGET_ENVS[0] in reason


@pytest.mark.parametrize("env", [{}, {deploy.APPROVAL_ENV: ""}, {deploy.APPROVAL_ENV: "   "}])
def test_production_without_an_approver_name_is_refused(monkeypatch, env):
    approved, reason, prompt = _run(monkeypatch, env)

    assert approved is False
    assert deploy.APPROVAL_ENV in reason
    assert "agents never set it" in reason
    assert prompt == "", "there is nobody to name, so there is nothing to confirm"


def test_production_without_a_terminal_is_refused(monkeypatch):
    # The regression this file exists for: the old gate accepted this env alone.
    approved, reason, prompt = _run(monkeypatch, {deploy.APPROVAL_ENV: "chris"}, tty=False)

    assert approved is False
    assert "not a TTY" in reason
    assert prompt == "", "no terminal means no prompt is shown"


def test_production_with_a_terminal_and_yes_is_approved(monkeypatch):
    approved, reason, prompt = _run(
        monkeypatch, {deploy.APPROVAL_ENV: "the maintainer"}, answer="yes\n"
    )

    assert approved is True
    assert reason == "approved by the maintainer at a terminal"
    assert "Deploy to production" in prompt
    assert "the maintainer" in prompt, "the prompt must name who is approving"


@pytest.mark.parametrize("answer", ["no\n", "\n", "y\n", "YES\n", "yes please\n"])
def test_anything_but_yes_is_refused(monkeypatch, answer):
    approved, reason, prompt = _run(
        monkeypatch, {deploy.APPROVAL_ENV: "the maintainer"}, answer=answer
    )

    assert approved is False
    assert "not confirmed" in reason
    assert repr(answer.strip()) in reason, "the reason must echo the answer it saw"
    assert prompt != ""


def test_a_pty_can_answer_the_prompt_so_this_is_not_a_capability_boundary(monkeypatch):
    """The honest limit of this gate, pinned so no docstring overclaims again.

    A pty *is* a terminal, and nothing inside this process can tell one from a
    real terminal. So the guarantee is "an upload is a deliberate act that a
    non-interactive caller cannot perform by accident", not "an agent cannot
    deploy". The credential that authorises an upload is CLOUDFLARE_API_TOKEN.
    """

    master, slave = pty.openpty()
    os.write(master, b"yes\n")
    monkeypatch.setattr(sys, "stdin", os.fdopen(slave, "r"))
    try:
        approved, reason = deploy.approval_state({deploy.APPROVAL_ENV: "an agent"}, "production")
    finally:
        os.close(master)

    assert approved is True, "the gate got stronger: update the docstrings with it"
    assert reason == "approved by an agent at a terminal"


def _explode(*args, **kwargs):
    raise AssertionError("this path must not run")


def _stub_report(*args, **kwargs):
    return deploy.StepReport(command="deploy stub", dry_run=True)


def _load_dt():
    """Load ``scripts/dt`` in-process: the file has no ``.py`` extension."""
    loader = importlib.machinery.SourceFileLoader(
        "dt_deploy_approval_cli", str(REPO / "scripts" / "dt")
    )
    spec = importlib.util.spec_from_loader("dt_deploy_approval_cli", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["dt_deploy_approval_cli"] = module
    loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def dt():
    return _load_dt()


@pytest.fixture(scope="module")
def surface():
    """A deployable surface that plans cleanly.

    No ``apps/*/wrangler.toml`` exists in this public tree -- every registry row
    is reported "registered but not on disk" -- so the fixture clears the parse
    error rather than pretending a config is there.
    """
    return dataclasses.replace(deploy.load_surfaces(REPO)[0], parse_error="")


def test_a_dry_run_never_consults_the_gate(monkeypatch, capsys, dt, surface):
    # A dry run uploads nothing, so asking "deploy to production?" would be a
    # prompt with no consequence -- and it would block a scripted dry run.
    monkeypatch.setattr(deploy, "approval_state", _explode)
    monkeypatch.setattr(deploy, "run_deploy", _stub_report)
    monkeypatch.setattr(deploy, "load_surfaces", lambda root: (surface,))

    code = dt.main(["deploy", surface.name, "--dry-run", "--env", "production", "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["approval"]["approved"] is False
    assert payload["approval"]["reason"].startswith("dry run:")
    assert payload["approval"]["dry_run"] is True


def test_a_real_deploy_without_an_approver_is_a_usage_error(monkeypatch, capsys, dt, surface):
    monkeypatch.delenv(deploy.APPROVAL_ENV, raising=False)
    monkeypatch.setattr(deploy, "run_deploy", _explode)
    monkeypatch.setattr(deploy, "load_surfaces", lambda root: (surface,))

    code = dt.main(["deploy", surface.name, "--env", "production", "--json"])

    assert code == 2, "a refusal is a usage error, not a failed step"
    assert "refusing a real deploy to production" in capsys.readouterr().err


def test_the_published_literal_is_gone():
    """The gate is not a shared secret, so it must not ship as one.

    Both files used to publish ``DT_DEPLOY_APPROVED_BY=chris``, which is exactly
    what made the equality check passable by anyone who could read the repo.
    """

    assert not hasattr(deploy, "APPROVAL_VALUE")

    module = Path(deploy.__file__).read_text()
    entrypoint = Path(deploy.__file__).resolve().parents[2] / "scripts" / "dt"
    for path, source in ((Path(deploy.__file__), module), (entrypoint, entrypoint.read_text())):
        assert f"{deploy.APPROVAL_ENV}=chris" not in source, path
