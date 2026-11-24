"""`digidev tune`: evidence becomes proposals, classified by risk.

Three things are proven here, and each one is the contract:

  * the classifier is mechanical and errs to T1: a behaviour word anywhere in a
    changed line is enough, and the three boundary cases (10 lines, 400
    characters, a 5% budget raise) are T0 exactly at the boundary and not one
    step beyond;
  * a proposal carries the diff, a reason and the evidence line or counter it
    came from;
  * `--apply` writes only T0 proposals, only inside the instruction set, and
    refuses the whole run with exit 2 when any T1/T2 is present.

The fixture workspace is a real one: `digidev.toml`, a `POLICY.md` and a
feedback file with inline `<!-- digidev:tune {...} -->` directives, which is how
a line of evidence becomes a concrete instruction edit.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin" / "digidev"
sys.path.insert(0, str(ROOT / "lib"))

import tune  # noqa: E402

import config  # noqa: E402

TOML = """\
instruction_root = "POLICY.md"
changelog = "docs/INSTRUCTION-CHANGELOG.md"

[budgets]
policy = 80
pages = 120
"""

POLICY = """\
# Policy

This page is the policy for everyone.

## Notes

Keep the tree tidy.

Never push to main.
And the tree stays tidy.

Alpha first line.
Alpha second line.
Bravo first line.
Bravo second line.
Charlie first line.
Charlie second line.
"""

T0_DIRECTIVE = (
    '<!-- digidev:tune {"file": "POLICY.md", "why": "tighten the opening line", '
    '"find": "This page is the policy for everyone.", '
    '"replace": "This page is the policy for all."} -->'
)
T1_DIRECTIVE = (
    '<!-- digidev:tune {"file": "POLICY.md", "why": "merge is a behaviour rule", '
    '"find": "Keep the tree tidy.", '
    '"replace": "Merge only when the gate is green."} -->'
)
# Deletes a plain-sentence rule: no trigger word, no bullet, only a modal verb.
RULE_DIRECTIVE = (
    '<!-- digidev:tune {"file": "POLICY.md", "why": "the push rule no longer applies", '
    '"find": "Never push to main.\\nAnd the tree stays tidy.", '
    '"replace": "And the tree stays tidy."} -->'
)
# Two T0 proposals, 2 changed lines each: 4 lines and ~60 characters, inside the cap.
WITHIN_CAP_DIRECTIVES = [
    '<!-- digidev:tune {"file": "POLICY.md", "why": "shorter line", '
    '"find": "Alpha first line.", "replace": "Alpha 1st line."} -->',
    '<!-- digidev:tune {"file": "POLICY.md", "why": "shorter line", '
    '"find": "Bravo first line.", "replace": "Bravo 1st line."} -->',
]
# Three T0 proposals, 4 changed lines each: 12 lines across one file, over the cap.
OVER_CAP_DIRECTIVES = [
    '<!-- digidev:tune {"file": "POLICY.md", "why": "reword the pair", '
    '"find": "Alpha first line.\\nAlpha second line.", '
    '"replace": "Alpha first rule.\\nAlpha second rule."} -->',
    '<!-- digidev:tune {"file": "POLICY.md", "why": "reword the pair", '
    '"find": "Bravo first line.\\nBravo second line.", '
    '"replace": "Bravo first rule.\\nBravo second rule."} -->',
    '<!-- digidev:tune {"file": "POLICY.md", "why": "reword the pair", '
    '"find": "Charlie first line.\\nCharlie second line.", '
    '"replace": "Charlie first rule.\\nCharlie second rule."} -->',
]

FEEDBACK = "\n".join(
    [
        "# feedback",
        "",
        "- 2026-11-20 | all | runtime | opening line is wordy | slow read | tighten it | open",
        T0_DIRECTIVE,
        "",
    ]
)


# --- classifier -------------------------------------------------------------


def _tier(result):
    return result["tier"]


def _prose(before_lines, after_lines):
    return "\n".join(before_lines) + "\n", "\n".join(after_lines) + "\n"


def _classify(before, after, **kwargs):
    return tune.classify_text("POLICY.md", before, after, **kwargs)


def test_wording_change_is_t0():
    before, after = _prose(["The tree is tidy today."], ["The tree is tidy now."])
    result = _classify(before, after)
    assert _tier(result) == "T0", result["reasons"]


def test_behaviour_word_in_a_changed_line_is_t1_even_in_prose():
    before, after = _prose(["The house rule applies."], ["The review rule applies."])
    result = _classify(before, after)
    assert _tier(result) == "T1"
    assert any("review" in reason for reason in result["reasons"])


def test_a_trigger_word_on_an_unchanged_line_does_not_raise_the_tier():
    before = "# Policy\n\nMerge only when green.\n\nThe tree is tidy.\n"
    after = before.replace("The tree is tidy.", "The tree is neat.")
    assert _tier(_classify(before, after)) == "T0"


@pytest.mark.parametrize(
    "word",
    [
        "delegate",
        "review",
        "source control",
        "merge",
        "approve",
        "secret",
        "credential",
        "token",
        "keychain",
        "model",
        "provider",
        "gate",
        "deploy",
        "production",
        "client",
        "promote",
        "release",
        "budget",
        "authority",
    ],
)
def test_every_trigger_word_is_t1(word):
    before, after = _prose(["The house rule applies."], [f"The {word} rule applies."])
    assert _tier(_classify(before, after)) == "T1"


def test_adding_a_rule_is_t1():
    before, after = _prose(["Intro."], ["Intro.", "- A new rule."])
    result = _classify(before, after)
    assert _tier(result) == "T1"
    assert any("rule" in reason for reason in result["reasons"])


def test_deleting_a_rule_is_t1():
    before, after = _prose(["Intro.", "- An old rule."], ["Intro."])
    assert _tier(_classify(before, after)) == "T1"


def test_rewording_a_bullet_is_not_a_rule_change():
    before, after = _prose(["- Keep the tree in sync."], ["- Keep the tree tidy."])
    assert _tier(_classify(before, after)) == "T0"


@pytest.mark.parametrize(
    "sentence",
    [
        "Never push to main.",
        "You must keep the tree tidy.",
        "Only the owner edits this page.",
        "Always run the tests.",
        "You may not skip the tests.",
        "You shall keep it tidy.",
        "Do not skip the tests.",
        "It does not apply here.",
    ],
)
def test_a_changed_line_with_a_permission_verb_is_t1(sentence):
    # No behaviour-trigger word and no bullet: the modal alone must raise the tier.
    before, after = _prose(["Intro."], ["Intro.", sentence])
    result = _classify(before, after)
    assert _tier(result) == "T1", result["reasons"]
    assert any("permission" in reason.lower() for reason in result["reasons"])


def test_deleting_a_plain_prose_rule_is_t1():
    before, after = _prose(
        ["Intro.", "Never push to main.", "Keep the tree tidy."],
        ["Intro.", "Keep the tree tidy."],
    )
    result = _classify(before, after)
    assert _tier(result) == "T1", result["reasons"]
    assert any("never" in reason for reason in result["reasons"])


def test_a_permission_verb_on_an_unchanged_line_does_not_raise_the_tier():
    before = "# Policy\n\nNever push to main.\n\nThe tree is tidy.\n"
    after = before.replace("The tree is tidy.", "The tree is neat.")
    assert _tier(_classify(before, after)) == "T0"


def test_a_typo_fix_without_a_permission_verb_stays_t0():
    before, after = _prose(["The tree is tidy today."], ["The tree is tidy tody."])
    assert _tier(_classify(before, after)) == "T0"


def test_changing_a_heading_is_t1():
    before, after = _prose(["# Policy", "", "Intro."], ["# Rules", "", "Intro."])
    result = _classify(before, after)
    assert _tier(result) == "T1"
    assert any("heading" in reason for reason in result["reasons"])


def test_two_files_is_t1():
    change = tune.Change("POLICY.md", "Intro.\n", "Intro plane.\n")
    other = tune.Change("docs/other.md", "Text.\n", "Text now.\n")
    result = tune.classify([change, other])
    assert _tier(result) == "T1"
    assert any("file" in reason for reason in result["reasons"])


def test_policy_authority_section_is_t1():
    before = "# Policy\n\nIntro.\n\n## Authority limits\n\nChris owns this page.\n"
    after = before.replace("Chris owns this page.", "The owner runs this page.")
    result = _classify(before, after)
    assert _tier(result) == "T1"
    assert any("authority" in reason.lower() for reason in result["reasons"])


def test_policy_do_not_touch_section_is_t1():
    before = "# Policy\n\nIntro.\n\n## Do not touch\n\n- credentials\n"
    after = before.replace("- credentials", "- credentials and tokens")
    result = _classify(before, after)
    assert _tier(result) == "T1"


def test_lane_brief_authority_limits_is_t1():
    before = "# Brief\n\n## Authority limits\n\nChris decides.\n"
    after = before.replace("Chris decides.", "The owner decides.")
    result = tune.classify_text(".digidev/lanes/one.md", before, after)
    assert _tier(result) == "T1"
    assert any("authority" in reason.lower() for reason in result["reasons"])


def test_exactly_ten_changed_lines_is_t0_and_eleven_is_t1():
    at_limit = _prose([f"alpha {i}" for i in range(5)], [f"bravo {i}" for i in range(5)])
    beyond = _prose([f"alpha {i}" for i in range(6)], [f"bravo {i}" for i in range(5)])
    boundary = _classify(*at_limit)
    assert boundary["stats"]["lines"] == 10
    assert _tier(boundary) == "T0"
    result = _classify(*beyond)
    assert result["stats"]["lines"] == 11
    assert _tier(result) == "T1"
    assert any("lines" in reason for reason in result["reasons"])


def test_exactly_400_changed_characters_is_t0_and_401_is_t1():
    before = "a" * 98 + "\n" + "a" * 99 + "\n"
    after = "b" * 101 + "\n" + "b" * 102 + "\n"
    boundary = _classify(before, after)
    assert boundary["stats"]["characters"] == 400
    assert _tier(boundary) == "T0"
    result = _classify(before, after.replace("b" * 102, "b" * 103))
    assert result["stats"]["characters"] == 401
    assert _tier(result) == "T1"
    assert any("characters" in reason for reason in result["reasons"])


def test_exactly_five_percent_budget_raise_is_t0_and_beyond_is_t2():
    before, after = _prose(["Intro."], ["Intro plane."])
    boundary = _classify(before, after, budget_before=80, budget_after=84)
    assert _tier(boundary) == "T0"
    result = _classify(before, after, budget_before=80, budget_after=85)
    assert _tier(result) == "T2"
    assert any("budget" in reason for reason in result["reasons"])


def test_new_file_rename_and_deletion_are_t2():
    assert _tier(tune.classify([tune.Change("POLICY.md", None, "# Policy\n")])) == "T2"
    rename = tune.Change("POLICY.md", "Intro.\n", "Intro.\n", old_file="OLD.md")
    assert _tier(tune.classify([rename])) == "T2"
    assert _tier(tune.classify([tune.Change("POLICY.md", "Intro.\n", None)])) == "T2"


def test_no_change_is_unplaceable_and_t2():
    assert _tier(_classify("Intro.\n", "Intro.\n")) == "T2"


# --- workspace fixtures -----------------------------------------------------


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.delenv("DIGIDEV_HOME", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    return path


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "ws"
    (root / ".digidev-workspace").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / ".digidev" / "lanes").mkdir(parents=True)
    (root / "digidev.toml").write_text(TOML, encoding="utf-8")
    (root / "docs" / "INSTRUCTION-CHANGELOG.md").write_text("", encoding="utf-8")
    (root / "POLICY.md").write_text(POLICY, encoding="utf-8")
    (root / ".digidev" / "lanes" / "digidev-feedback.md").write_text(FEEDBACK, encoding="utf-8")
    return root


@pytest.fixture
def cli(home):
    def run(*args, cwd=None):
        environment = dict(os.environ)
        environment["HOME"] = str(home)
        environment.pop("DIGIDEV_HOME", None)
        environment.pop("PYTHONPATH", None)
        return subprocess.run(
            [sys.executable, str(BIN), *[str(arg) for arg in args]],
            capture_output=True,
            text=True,
            cwd=str(cwd or ROOT),
            env=environment,
            timeout=120,
        )

    return run


def snapshot(root):
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _plan(workspace):
    return tune.plan(config.load(workspace))


# --- proposals --------------------------------------------------------------


def test_a_directive_becomes_a_proposal_with_diff_reason_and_evidence(workspace):
    plan = _plan(workspace)
    assert len(plan["proposals"]) == 1
    proposal = plan["proposals"][0]
    assert proposal["tier"] == "T0"
    assert proposal["file"] == "POLICY.md"
    assert proposal["why"] == "tighten the opening line"
    assert proposal["evidence"] == {
        "file": ".digidev/lanes/digidev-feedback.md",
        "line": 4,
    }
    assert proposal["card"] is None
    assert "-This page is the policy for everyone." in proposal["diff"]
    assert "+This page is the policy for all." in proposal["diff"]
    assert proposal["diffstat"] == {
        "files": 1,
        "lines": 2,
        "characters": len("This page is the policy for everyone.")
        + len("This page is the policy for all."),
    }
    assert plan["counters"]["links"] == 0


def test_evidence_path_is_configurable(tmp_path):
    root = tmp_path / "custom"
    (root / "docs").mkdir(parents=True)
    (root / "digidev.toml").write_text(TOML + '\n[tune]\nevidence = ["feedback.md"]\n')
    (root / "POLICY.md").write_text(POLICY, encoding="utf-8")
    (root / "feedback.md").write_text(FEEDBACK, encoding="utf-8")
    plan = tune.plan(config.load(root))
    assert plan["proposals"][0]["evidence"]["file"] == "feedback.md"


def test_a_directive_outside_the_instruction_set_is_refused(workspace):
    (workspace / "notes.md").write_text("# Notes\n", encoding="utf-8")
    directive = T0_DIRECTIVE.replace('"POLICY.md"', '"notes.md"')
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(FEEDBACK.replace(T0_DIRECTIVE, directive), encoding="utf-8")
    with pytest.raises(tune.TuneError, match="outside the instruction set"):
        tune.plan(config.load(workspace))


def test_apply_uses_only_the_injected_writer(workspace):
    plan = _plan(workspace)
    writes = {}

    def writer(path, text):
        writes[Path(path).relative_to(workspace).as_posix()] = text

    applied = tune.apply(plan, config.load(workspace), writer=writer)
    assert applied == ["POLICY.md"]
    assert set(writes) == {"POLICY.md", "docs/INSTRUCTION-CHANGELOG.md"}
    assert "This page is the policy for all." in writes["POLICY.md"]
    line = writes["docs/INSTRUCTION-CHANGELOG.md"].strip()
    assert re.match(r"^\d{4}-\d{2}-\d{2} · POLICY\.md · T0 · tighten the opening line · ", line)
    assert "digidev-feedback.md:4" in line
    # the injected writer did not touch the real policy file
    assert (workspace / "POLICY.md").read_text(encoding="utf-8") == POLICY


def test_apply_refuses_the_whole_run_when_a_t1_is_present(workspace):
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(
        FEEDBACK.replace(T0_DIRECTIVE, T0_DIRECTIVE + "\n" + T1_DIRECTIVE), encoding="utf-8"
    )
    plan = _plan(workspace)
    assert {item["tier"] for item in plan["proposals"]} == {"T0", "T1"}
    with pytest.raises(tune.TuneRefused, match="T1"):
        tune.apply(plan, config.load(workspace))


def test_apply_refuses_a_t2_proposal(workspace):
    plan = {"proposals": [{"tier": "T2"}], "changes": {"POLICY.md": "x"}}
    with pytest.raises(tune.TuneRefused, match="T2"):
        tune.apply(plan, config.load(workspace))


def test_the_t0_cap_is_per_run_not_per_proposal(workspace):
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(
        "\n".join(["# feedback", "", *OVER_CAP_DIRECTIVES, ""]), encoding="utf-8"
    )
    plan = _plan(workspace)
    assert len(plan["proposals"]) == 3
    assert {item["tier"] for item in plan["proposals"]} == {"T0"}
    totals = plan["totals"]
    assert totals["files"] == 1
    assert totals["lines"] == 12
    assert totals["characters"] <= 400
    assert totals["line_cap"] == 10
    assert totals["character_cap"] == 400

    writes = {}
    with pytest.raises(tune.TuneRefused, match="lines"):
        tune.apply(plan, config.load(workspace), writer=lambda path, text: writes.update({path: text}))
    assert writes == {}
    assert any(item["card"] for item in plan["proposals"]), "the excess must be cards"


def test_a_directive_can_cite_a_check_counter(workspace):
    directive = T0_DIRECTIVE.replace('"why"', '"counter": "links", "why"')
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(FEEDBACK.replace(T0_DIRECTIVE, directive), encoding="utf-8")
    proposal = tune.plan(config.load(workspace))["proposals"][0]
    assert proposal["evidence"] == {"counter": "links", "value": 0}


# --- the CLI ----------------------------------------------------------------


def test_tune_is_dry_run_by_default_and_writes_nothing(cli, workspace):
    before = snapshot(workspace)
    result = cli("tune", "--workspace", workspace, "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["mode"] == "dry-run"
    assert payload["dry_run"] is True
    assert payload["status"] == "proposals"
    assert payload["proposals"][0]["tier"] == "T0"
    assert snapshot(workspace) == before


def test_apply_writes_t0_through_the_sanctioned_path_and_logs_it(cli, workspace):
    result = cli("tune", "--workspace", workspace, "--apply", "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["mode"] == "apply"
    assert payload["status"] == "applied"
    assert payload["applied"] == ["POLICY.md"]
    assert "This page is the policy for all." in (workspace / "POLICY.md").read_text(
        encoding="utf-8"
    )
    changelog = (workspace / "docs" / "INSTRUCTION-CHANGELOG.md").read_text(encoding="utf-8")
    assert "· POLICY.md · T0 · tighten the opening line · " in changelog


def test_apply_with_a_t1_exits_2_and_writes_nothing(cli, workspace):
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(FEEDBACK.replace(T0_DIRECTIVE, T1_DIRECTIVE), encoding="utf-8")
    before = snapshot(workspace)
    result = cli("tune", "--workspace", workspace, "--apply", "--json")
    assert result.returncode == 2, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "refused"
    assert payload["applied"] == []
    card = payload["proposals"][0]["card"]
    assert "--- a/POLICY.md" in card and "+++ b/POLICY.md" in card
    assert "T1" in card
    assert snapshot(workspace) == before


def test_a_t1_and_a_t0_together_write_neither(cli, workspace):
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(
        FEEDBACK.replace(T0_DIRECTIVE, T0_DIRECTIVE + "\n" + T1_DIRECTIVE), encoding="utf-8"
    )
    before = snapshot(workspace)
    result = cli("tune", "--workspace", workspace, "--apply")
    assert result.returncode == 2
    assert "refused" in result.stderr.lower()
    assert snapshot(workspace) == before


def test_apply_refuses_a_deleted_plain_rule_and_writes_nothing(cli, workspace):
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(FEEDBACK.replace(T0_DIRECTIVE, RULE_DIRECTIVE), encoding="utf-8")
    before = snapshot(workspace)
    result = cli("tune", "--workspace", workspace, "--apply", "--json")
    assert result.returncode == 2, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "refused"
    assert payload["applied"] == []
    assert payload["proposals"][0]["tier"] == "T1"
    assert snapshot(workspace) == before


def test_apply_refuses_a_run_over_the_cap_and_prints_the_excess_as_cards(cli, workspace):
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(
        "\n".join(["# feedback", "", *OVER_CAP_DIRECTIVES, ""]), encoding="utf-8"
    )
    before = snapshot(workspace)
    result = cli("tune", "--workspace", workspace, "--apply", "--json")
    assert result.returncode == 2, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "refused"
    assert payload["applied"] == []
    assert payload["totals"]["files"] == 1
    assert payload["totals"]["lines"] == 12
    assert payload["totals"]["line_cap"] == 10
    assert payload["totals"]["character_cap"] == 400
    cards = [item["card"] for item in payload["proposals"] if item["card"]]
    assert cards, "the excess must be printed as cards"
    assert "--- a/POLICY.md" in cards[-1]
    assert snapshot(workspace) == before


def test_apply_within_the_cap_applies_the_t0_set_and_reports_totals(cli, workspace):
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(
        "\n".join(["# feedback", "", *WITHIN_CAP_DIRECTIVES, ""]), encoding="utf-8"
    )
    result = cli("tune", "--workspace", workspace, "--apply", "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "applied"
    assert payload["applied"] == ["POLICY.md"]
    assert payload["totals"] == {
        "files": 1,
        "lines": 4,
        "characters": len("Alpha first line.")
        + len("Alpha 1st line.")
        + len("Bravo first line.")
        + len("Bravo 1st line."),
        "line_cap": 10,
        "character_cap": 400,
    }
    text = (workspace / "POLICY.md").read_text(encoding="utf-8")
    assert "Alpha 1st line." in text and "Bravo 1st line." in text


def test_dry_run_prints_a_copy_pasteable_card_for_t1(cli, workspace):
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(FEEDBACK.replace(T0_DIRECTIVE, T1_DIRECTIVE), encoding="utf-8")
    result = cli("tune", "--workspace", workspace)
    assert result.returncode == 0, result.stderr
    assert "T1" in result.stdout
    assert "--- a/POLICY.md" in result.stdout
    assert "evidence  .digidev/lanes/digidev-feedback.md:4" in result.stdout


def test_a_directive_outside_the_instruction_set_exits_2(cli, workspace):
    (workspace / "notes.md").write_text("# Notes\n", encoding="utf-8")
    directive = T0_DIRECTIVE.replace('"POLICY.md"', '"notes.md"')
    feedback = workspace / ".digidev" / "lanes" / "digidev-feedback.md"
    feedback.write_text(FEEDBACK.replace(T0_DIRECTIVE, directive), encoding="utf-8")
    before = snapshot(workspace)
    result = cli("tune", "--workspace", workspace, "--apply", "--json")
    assert result.returncode == 2
    assert "outside the instruction set" in result.stderr
    assert snapshot(workspace) == before


def test_json_schema_is_stable(cli, workspace):
    payload = json.loads(cli("tune", "--workspace", workspace, "--json").stdout)
    assert set(payload) == {
        "command",
        "workspace",
        "config",
        "mode",
        "dry_run",
        "counters",
        "counters_error",
        "proposals",
        "applied",
        "status",
        "totals",
    }
    assert set(payload["proposals"][0]) == {
        "tier",
        "file",
        "why",
        "evidence",
        "diffstat",
        "diff",
        "card",
        "applied",
        "reasons",
    }


def test_no_evidence_means_no_proposals_and_a_clean_exit(cli, workspace):
    (workspace / ".digidev" / "lanes" / "digidev-feedback.md").unlink()
    before = snapshot(workspace)
    result = cli("tune", "--workspace", workspace, "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["proposals"] == []
    assert payload["status"] == "clean"
    assert snapshot(workspace) == before
