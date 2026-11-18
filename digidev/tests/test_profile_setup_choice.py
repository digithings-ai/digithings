"""The setup-choice contract, pinned before it exists (digidev finish-today part C).

PM ruling 2026-11-18: the setup choice is a profile/setup answer, chosen by
`--setup=a|b|both` on `profile start`, else `DIGIDEV_SETUP`, else an interactive
prompt on a tty, else the default "a". "a" maps to the project_orchestrator
template, "b" to a new local_dashboard template, "both" to both (at the state
level both records the choice and keeps the primary project_orchestrator
template; driving two full interviews through one pty session is out of scope
here). These tests are the contract the implementation leaves build to; they
fail on today's CLI for exactly the missing capabilities, and nothing else.

Persistence contract (what the store sees):
- an explicit choice (flag or env) on a fresh store records the resulting state
  as the machine `profile_setup` answer;
- the silent non-interactive default "a" records in the emitted state only and
  must not create the store;
- a rerun over an existing `profile_setup` answer keeps prior explicit/confirmed
  answers, reports the offered choices, and touches nothing unless `--force`
  or an explicit `--mode`;
- an explicit `--mode` on that rerun is honored (mode set, entry pending
  cleared) and recorded through the shown dry run;
- a different `--setup` without `--force` keeps the recorded choice and says
  that `--force` is required;
- `--force` rebuilds template-origin answers from the new template and keeps
  other explicit confirmed answers;
- the dry-run diffstat is printed on stderr before that store write;
- a second identical `--force` is idempotent, strictly: byte-identical
  answers.json and no new receipt commit (store HEAD unchanged).
"""

import json
import os
import pty
import re
import subprocess
import sys
from pathlib import Path

import pytest

BIN = Path(__file__).resolve().parents[1] / "bin" / "digidev"
CHOICES = ["a", "b", "both"]


def run(home, *args, stdin=subprocess.DEVNULL, extra_env=None):
    """One `digidev profile` call against its own HOME and DIGIDEV_HOME store."""
    env = dict(os.environ, HOME=str(home), DIGIDEV_HOME=str(home / "store"))
    env.pop("DIGIDEV_SETUP", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(BIN), "profile", *args],
        env=env,
        stdin=stdin,
        capture_output=True,
        text=True,
        timeout=120,
    )


def run_raw(home, *args):
    """One top-level (non-profile) digidev call, e.g. apply."""
    return subprocess.run(
        [sys.executable, str(BIN), *args],
        env=dict(os.environ, HOME=str(home), DIGIDEV_HOME=str(home / "store")),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
    )


def answers_file(home):
    return home / "store" / "answers.json"


def stored_setup(home):
    return json.loads(json.loads(answers_file(home).read_text())["machine"]["profile_setup"])


def store_head(home):
    result = subprocess.run(
        ["git", "-C", str(home / "store"), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def snapshot(home):
    return {"answers": answers_file(home).read_bytes(), "head": store_head(home)}


def prior_state(home):
    """A prior profile state with one explicit confirmed answer, via the CLI."""
    result = run(home, "start", "--mode", "quick")
    assert result.returncode == 0, result.stderr
    state_file = home / "prior.json"
    state_file.write_text(result.stdout)
    result = run(home, "answer", str(state_file), "--question", "setup.mode", "--value", '"quick"')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def record_in_store(home, state):
    """Record a prior profile_setup answer the way the store writes it: a plan, shown, applied."""
    plan = home / "plan.json"
    plan.write_text(
        json.dumps(
            [
                {
                    "type": "answer",
                    "name": "profile_setup",
                    "value": json.dumps(state),
                    "why": "prior setup",
                }
            ]
        )
    )
    shown = run_raw(home, "apply", str(plan), "--dry-run")
    assert shown.returncode == 0, shown.stderr
    applied = run_raw(home, "apply", str(plan))
    assert applied.returncode == 0, applied.stderr


# --- the choice surface --------------------------------------------------------


@pytest.mark.parametrize(
    ("choice", "template"),
    [
        ("a", "project_orchestrator"),
        ("b", "local_dashboard"),
        ("both", "project_orchestrator"),
    ],
)
def test_setup_flag_records_choice_and_template(tmp_path, choice, template):
    result = run(tmp_path, "start", f"--setup={choice}")
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["template"] == template
    assert state["answers"]["setup.profile"]["value"] == choice
    assert state["setup_choices"] == CHOICES


def test_setup_flag_space_form_is_accepted(tmp_path):
    result = run(tmp_path, "start", "--setup", "a")
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["template"] == "project_orchestrator"
    assert state["answers"]["setup.profile"]["value"] == "a"
    assert state["setup_choices"] == CHOICES


def test_setup_env_var_matches_flag(tmp_path):
    result = run(tmp_path, "start", extra_env={"DIGIDEV_SETUP": "b"})
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["template"] == "local_dashboard"
    assert state["answers"]["setup.profile"]["value"] == "b"
    assert state["setup_choices"] == CHOICES


def test_setup_flag_wins_over_env(tmp_path):
    result = run(tmp_path, "start", "--setup=a", extra_env={"DIGIDEV_SETUP": "b"})
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["template"] == "project_orchestrator"
    assert state["answers"]["setup.profile"]["value"] == "a"


def test_noninteractive_default_is_a_and_writes_nothing(tmp_path):
    result = run(tmp_path, "start")
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["template"] == "project_orchestrator"
    assert state["answers"]["setup.profile"]["value"] == "a"
    assert state["setup_choices"] == CHOICES
    assert not (tmp_path / "store").exists()


def test_interactive_prompt_asks_and_empty_enter_picks_a(tmp_path):
    master, slave = pty.openpty()
    env = dict(os.environ, HOME=str(tmp_path), DIGIDEV_HOME=str(tmp_path / "store"))
    env.pop("DIGIDEV_SETUP", None)
    try:
        process = subprocess.Popen(
            [sys.executable, str(BIN), "profile", "start"],
            env=env,
            stdin=slave,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        os.close(slave)
        os.write(master, b"\n")
        out, err = process.communicate(timeout=30)
    finally:
        os.close(master)
    assert process.returncode == 0, err
    # stdout stays one JSON object even on a tty, so the prompt belongs on stderr.
    state = json.loads(out)
    assert state["answers"]["setup.profile"]["value"] == "a"
    prompt = out + err
    assert re.search(r"\ba\b", prompt), prompt
    assert re.search(r"\bb\b", prompt), prompt
    assert "both" in prompt, prompt
    # A choice made at the prompt is the recorded setup answer, and the dry run is shown.
    assert "answer profile_setup =" in err
    stored = stored_setup(tmp_path)
    assert stored["answers"]["setup.profile"]["value"] == "a"


def test_invalid_setup_choice_is_refused(tmp_path):
    result = run(tmp_path, "start", "--setup=c")
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    # The flag must exist and refuse the value; argparse's missing-flag error is not a refusal.
    assert "unrecognized arguments" not in result.stderr, result.stderr
    assert result.stderr.strip()


def test_catalogue_defines_the_setup_choice_surface(tmp_path):
    result = run(tmp_path, "catalogue")
    assert result.returncode == 0, result.stderr
    catalogue = json.loads(result.stdout)
    assert "local_dashboard" in catalogue["templates"]
    question = next(q for q in catalogue["questions"] if q["id"] == "setup.profile")
    assert question["section"] == "setup"
    assert question["type"] == "enum"
    assert [option["id"] for option in question["options"]] == CHOICES


# --- what the store records ----------------------------------------------------


def test_flag_setup_is_recorded_in_store(tmp_path):
    result = run(tmp_path, "start", "--setup=a")
    assert result.returncode == 0, result.stderr
    stored = stored_setup(tmp_path)
    assert stored["template"] == "project_orchestrator"
    assert stored["answers"]["setup.profile"]["value"] == "a"


def test_env_setup_is_recorded_in_store(tmp_path):
    result = run(tmp_path, "start", extra_env={"DIGIDEV_SETUP": "b"})
    assert result.returncode == 0, result.stderr
    stored = stored_setup(tmp_path)
    assert stored["template"] == "local_dashboard"
    assert stored["answers"]["setup.profile"]["value"] == "b"


# --- the update path -----------------------------------------------------------


def test_rerun_keeps_prior_explicit_answers_and_offers_choices(tmp_path):
    record_in_store(tmp_path, prior_state(tmp_path))
    before = snapshot(tmp_path)
    result = run(tmp_path, "start", "--setup=b")
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["answers"]["setup.mode"] == {
        "value": "quick",
        "origin": "explicit",
        "confirmed": True,
    }
    assert state["template"] == "project_orchestrator"
    assert state["setup_choices"] == CHOICES
    assert snapshot(tmp_path) == before


def test_rerun_without_force_keeps_prior_setup_choice(tmp_path):
    result = run(tmp_path, "start", "--setup=a")
    assert result.returncode == 0, result.stderr
    before = snapshot(tmp_path)
    result = run(tmp_path, "start", "--setup=b")
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["answers"]["setup.profile"]["value"] == "a"
    assert state["template"] == "project_orchestrator"
    assert state["setup_choices"] == CHOICES
    assert snapshot(tmp_path) == before


def test_force_rerun_applies_new_choice_keeps_explicit_answers(tmp_path):
    record_in_store(tmp_path, prior_state(tmp_path))
    result = run(tmp_path, "start", "--setup=b", "--force")
    assert result.returncode == 0, result.stderr
    stored = stored_setup(tmp_path)
    assert stored["template"] == "local_dashboard"
    assert stored["answers"]["setup.profile"]["value"] == "b"
    assert stored["answers"]["setup.mode"] == {
        "value": "quick",
        "origin": "explicit",
        "confirmed": True,
    }


def test_second_force_rerun_is_idempotent(tmp_path):
    result = run(tmp_path, "start", "--setup=a")
    assert result.returncode == 0, result.stderr
    result = run(tmp_path, "start", "--setup=b", "--force")
    assert result.returncode == 0, result.stderr
    before = snapshot(tmp_path)
    result = run(tmp_path, "start", "--setup=b", "--force")
    assert result.returncode == 0, result.stderr
    # Strict idempotency: byte-identical answers.json AND no new receipt commit.
    assert snapshot(tmp_path) == before


def test_explicit_setup_shows_the_dry_run(tmp_path):
    result = run(tmp_path, "start", "--setup=a")
    assert result.returncode == 0, result.stderr
    assert "answer profile_setup =" in result.stderr
    state = json.loads(result.stdout)
    assert state["answers"]["setup.profile"]["value"] == "a"


def test_existing_install_rerun_honors_adjust_and_switches_template(tmp_path):
    """Rerun, then --mode adjust, then a --force template switch on one install."""
    record_in_store(tmp_path, prior_state(tmp_path))
    before = snapshot(tmp_path)

    rerun = run(tmp_path, "start")
    assert rerun.returncode == 0, rerun.stderr
    resumed = json.loads(rerun.stdout)
    assert resumed["mode"] == "quick"
    assert resumed["entry_pending"] is False
    assert resumed["template"] == "project_orchestrator"
    assert resumed["answers"]["setup.mode"]["value"] == "quick"
    assert resumed["answers"]["sessions.profile"]["value"] == "persistent_orchestrator"
    assert snapshot(tmp_path) == before
    assert "answer profile_setup =" not in rerun.stderr

    adjusted = run(tmp_path, "start", "--mode", "adjust")
    assert adjusted.returncode == 0, adjusted.stderr
    state = json.loads(adjusted.stdout)
    assert state["mode"] == "adjust"
    assert state["entry_pending"] is False
    assert state["template"] == "project_orchestrator"
    assert state["answers"]["setup.mode"] == {
        "value": "adjust",
        "origin": "explicit",
        "confirmed": True,
    }
    assert "answer profile_setup =" in adjusted.stderr
    assert stored_setup(tmp_path)["mode"] == "adjust"

    switched = run(
        tmp_path, "start", "--setup=both", "--template", "parallel_tasks", "--force"
    )
    assert switched.returncode == 0, switched.stderr
    assert "answer profile_setup =" in switched.stderr
    stored = stored_setup(tmp_path)
    assert stored["template"] == "parallel_tasks"
    assert stored["mode"] == "adjust"
    assert stored["entry_pending"] is False
    assert stored["answers"]["setup.profile"]["value"] == "both"
    assert stored["answers"]["sessions.profile"] == {
        "value": "task_threads",
        "origin": "template",
        "confirmed": False,
    }
    assert stored["answers"]["planning.profile"]["value"] == "lightweight"
    assert stored["answers"]["setup.mode"] == {
        "value": "adjust",
        "origin": "explicit",
        "confirmed": True,
    }


def test_answering_setup_profile_b_selects_local_dashboard(tmp_path):
    result = run(tmp_path, "start", "--setup=a")
    assert result.returncode == 0, result.stderr
    state_file = tmp_path / "state.json"
    state_file.write_text(result.stdout)
    result = run(
        tmp_path, "answer", str(state_file), "--question", "setup.profile", "--value", '"b"'
    )
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["template"] == "local_dashboard"
    assert state["answers"]["setup.profile"] == {
        "value": "b",
        "origin": "explicit",
        "confirmed": True,
    }


def test_rerun_different_setup_says_force_is_needed(tmp_path):
    result = run(tmp_path, "start", "--setup=a")
    assert result.returncode == 0, result.stderr
    result = run(tmp_path, "start", "--setup=b")
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["answers"]["setup.profile"]["value"] == "a"
    assert state["template"] == "project_orchestrator"
    assert "--force" in result.stderr


def test_invalid_prior_profile_is_reported(tmp_path):
    state = prior_state(tmp_path)
    record_in_store(tmp_path, state)
    # A catalogue bump can leave a stored state apply would now refuse. Plant that directly.
    data = json.loads(answers_file(tmp_path).read_text())
    bad = json.loads(data["machine"]["profile_setup"])
    bad["version"] = 0
    data["machine"]["profile_setup"] = json.dumps(bad)
    answers_file(tmp_path).write_text(json.dumps(data, indent=2) + "\n")
    result = run(tmp_path, "start", "--setup=a")
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    assert "unsupported profile state version" in result.stderr
    assert json.loads(json.loads(answers_file(tmp_path).read_text())["machine"]["profile_setup"])["version"] == 0
