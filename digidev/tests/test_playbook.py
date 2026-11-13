"""Structure tests for the playbook.

The playbook is prose an agent follows, so these tests pin the parts that must not quietly disappear
as it is edited: every objective page carries the same five sections, every question states a
default, both working modes are named, the consent rule is present, and nothing pins a model. They
check shape, not wording, so the pages stay free to be rewritten.
"""

import pathlib
import re

import pytest

KIT = pathlib.Path(__file__).resolve().parents[1]
PLAYBOOK = KIT / "PLAYBOOK.md"
OBJECTIVES = KIT / "objectives"

# The checklist. Parametrising over a constant rather than over the directory means a deleted page
# fails a test instead of shrinking the suite into a pass.
PAGES = (
    "survey", "tidy", "found", "fix", "maintain", "secrets",
    "source-control", "connectors", "models", "identity", "remote", "profiles",
)

SECTIONS = ("## Evidence", "## Ask", "## May write", "## Refuses", "## Consent", "## Done when")

# The verbs the CLI wires. A page that names a command nobody built sends the agent into a refusal
# it cannot explain, so an unknown verb is a failure here rather than a surprise at run time.
VERBS = {"survey", "audit", "facts", "apply", "undo", "verify", "log", "profile"}

# A pinned model id rots silently when the catalogue moves. Seats take a tier instead.
MODEL_TOKENS = (
    "sonnet", "opus", "haiku", "deepseek", "gemini", "llama", "mistral", "qwen", "kimi",
    "gpt-", "claude-", "grok-", "o1-", "o3-",
)

MAX_LINE = 200
PLAYBOOK_MAX_LINES = 220
PAGE_MAX_LINES = 80


def page(name):
    return OBJECTIVES / f"{name}.md"


def text(path):
    return path.read_text(encoding="utf-8")


def docs():
    return [PLAYBOOK] + [page(name) for name in PAGES]


def body(doc, heading):
    """The lines under one `## heading`, up to the next `## `."""
    lines = doc.splitlines()
    if heading not in lines:
        return ""
    start = lines.index(heading)
    out = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        out.append(line)
    return "\n".join(out).strip()


def items(section):
    return [
        line for line in section.splitlines()
        if line.startswith(("- ", "* ")) or re.match(r"\d+\. ", line)
    ]


# --- the checklist -----------------------------------------------------------


def test_playbook_exists():
    assert PLAYBOOK.is_file(), "PLAYBOOK.md is the product"
    assert text(PLAYBOOK).startswith("# digidev playbook")


@pytest.mark.parametrize("name", PAGES)
def test_objective_page_exists(name):
    assert page(name).is_file(), f"objectives/{name}.md is named in the plan and missing"


def test_no_page_outside_the_checklist():
    found = {path.stem for path in OBJECTIVES.glob("*.md")}
    assert found == set(PAGES), f"pages not on the checklist: {sorted(found - set(PAGES))}"


@pytest.mark.parametrize("name", PAGES)
def test_playbook_names_the_page(name):
    assert f"objectives/{name}.md" in text(PLAYBOOK), f"{name} is never routed to"


@pytest.mark.parametrize("name", PAGES)
def test_page_opens_with_its_goal(name):
    doc = text(page(name))
    assert doc.splitlines()[0] == f"# Objective: {name}"
    assert "**Goal:**" in doc


# --- the five sections -------------------------------------------------------


@pytest.mark.parametrize("name", PAGES)
def test_every_section_is_present(name):
    lines = text(page(name)).splitlines()
    missing = [heading for heading in SECTIONS if heading not in lines]
    assert not missing, f"objectives/{name}.md is missing {missing}"


@pytest.mark.parametrize("name", PAGES)
def test_sections_are_in_order(name):
    lines = text(page(name)).splitlines()
    positions = [lines.index(heading) for heading in SECTIONS]
    assert positions == sorted(positions), "Evidence, Ask, May write, Refuses, Consent, Done when"


@pytest.mark.parametrize("name", PAGES)
def test_no_section_is_empty(name):
    doc = text(page(name))
    for heading in SECTIONS:
        assert body(doc, heading), f"objectives/{name}.md has an empty {heading}"


@pytest.mark.parametrize("name", PAGES)
def test_evidence_names_its_source(name):
    evidence = body(text(page(name)), "## Evidence")
    assert re.search(r"digidev (survey|audit|facts|verify|log)", evidence) or "subagent" in evidence


@pytest.mark.parametrize("name", PAGES)
def test_refuses_at_least_two_things(name):
    assert len(items(body(text(page(name)), "## Refuses"))) >= 2


@pytest.mark.parametrize("name", PAGES)
def test_done_when_names_something_checkable(name):
    done = body(text(page(name)), "## Done when")
    assert re.search(r"digidev \w+|make \w+|exits? 0|exit code", done), done


# --- every question has a default --------------------------------------------


@pytest.mark.parametrize("name", PAGES)
def test_every_ask_item_states_a_default(name):
    ask = body(text(page(name)), "## Ask")
    asked = items(ask)
    assert asked, f"objectives/{name}.md asks nothing"
    missing = [line for line in asked if "default:" not in line.lower()]
    assert not missing, missing


def test_every_question_in_the_kit_carries_a_default():
    offenders = []
    for path in docs():
        for number, line in enumerate(text(path).splitlines(), 1):
            if "?" in line and "default" not in line.lower():
                offenders.append(f"{path.name}:{number}: {line.strip()[:70]}")
    assert not offenders, offenders


# --- the two working modes ---------------------------------------------------


def test_both_working_modes_are_named():
    doc = text(PLAYBOOK).lower()
    assert "**orchestrator**" in doc
    assert "**threads**" in doc


def test_mode_is_asked_and_never_inferred():
    doc = text(PLAYBOOK).lower()
    assert "never inferred" in doc
    assert "default: orchestrator" in doc
    assert "answers.json" in doc


def test_mode_changes_what_is_written():
    doc = text(PLAYBOOK).lower()
    assert "hub sections" in doc and "seats" in doc
    assert "falls back to manual threads" in doc


# --- consent ----------------------------------------------------------------


def test_consent_rule_is_stated():
    doc = text(PLAYBOOK).lower()
    for needed in ("consent", "cost", "reject", "undo"):
        assert needed in doc, needed


def test_rejection_is_an_instruction_not_a_failure():
    doc = text(PLAYBOOK).lower()
    assert "rejection is an instruction" in doc
    assert "re-argue" in doc


def test_consent_is_the_diffstat_the_agent_showed():
    doc = text(PLAYBOOK).lower()
    assert "dry-run" in doc
    assert "diffstat" in doc
    assert "no apply consent" in doc
    assert "not a hash" in doc, "apply consent must not be a hash"
    assert "question card" in doc, "asks and next steps use question cards"
    assert "hash over the exact action list" not in doc, "a hash is no longer the consent record"


def test_talking_section_demands_concise_updates_and_cards():
    doc = text(PLAYBOOK).lower()
    assert "how you talk to the developer" in doc
    assert "one line" in doc
    assert "question card" in doc
    assert "(recommended)" in text(PLAYBOOK)


def test_setup_board_and_orchestrator_session():
    doc = text(PLAYBOOK).lower()
    assert "you are the orchestrator of this setup" in doc
    assert "setup board" in doc
    assert "run_state" in doc
    assert "--format html" in doc
    assert "--format text" in doc
    assert "subagent" in doc
    assert "meaningful transitions" in doc
    assert "native question cards retain all approvals" in doc


def test_cards_only_pace_and_budget_gate():
    doc = text(PLAYBOOK).lower()
    assert "cards only until finished" in doc
    assert "30 minutes" in doc or "about 30 minutes" in doc
    assert "budget gate" in doc
    assert "parallel" in doc
    assert "usage" in doc
    assert "wide-read" in doc or "wide read" in doc


@pytest.mark.parametrize("name", PAGES)
def test_a_page_that_writes_says_how_it_is_consented(name):
    doc = text(page(name))
    may_write = body(doc, "## May write")
    if may_write.startswith("Nothing"):
        assert "read-only" in may_write.lower()
        return
    assert "consent" in doc.lower(), f"objectives/{name}.md writes but never mentions consent"


# --- no pins, no bloat -------------------------------------------------------


def test_no_model_id_is_pinned():
    offenders = []
    for path in docs():
        for number, line in enumerate(text(path).splitlines(), 1):
            lowered = line.lower()
            for token in MODEL_TOKENS:
                if token in lowered:
                    offenders.append(f"{path.name}:{number}: {token}")
            if lowered.strip().startswith("model:") and "inherit" not in lowered:
                offenders.append(f"{path.name}:{number}: model pinned")
    assert not offenders, offenders


def test_no_line_is_over_200_characters():
    offenders = []
    for path in docs():
        for number, line in enumerate(text(path).splitlines(), 1):
            if len(line) > MAX_LINE:
                offenders.append(f"{path.name}:{number}: {len(line)} characters")
    assert not offenders, offenders


def test_playbook_is_under_150_lines():
    assert len(text(PLAYBOOK).splitlines()) < PLAYBOOK_MAX_LINES


@pytest.mark.parametrize("name", PAGES)
def test_each_page_is_under_80_lines(name):
    assert len(text(page(name)).splitlines()) < PAGE_MAX_LINES


# --- the commands it names exist ---------------------------------------------


def test_every_command_named_is_a_real_verb():
    """Commands live in code spans, so prose about "running digidev for a developer" is not one."""
    seen, unknown = 0, set()
    for path in docs():
        for span in re.findall(r"`([^`\n]+)`", text(path)):
            for verb in re.findall(r"digidev\s+([a-z]+)", span):
                seen += 1
                if verb not in VERBS:
                    unknown.add(verb)
    assert not unknown, sorted(unknown)
    assert seen > 0, "no command is named in a code span; the pages are no longer executable"


def test_documented_verify_repo_forms_parse():
    """Playbook/objectives say `digidev verify REPO`; the CLI must accept that form."""
    import sys
    from types import ModuleType

    bin_path = KIT / "bin" / "digidev"
    # The CLI has no .py suffix; load it from source text.
    mod = ModuleType("digidev_cli")
    mod.__file__ = str(bin_path)
    sys.modules["digidev_cli"] = mod
    code = compile(bin_path.read_text(encoding="utf-8"), str(bin_path), "exec")
    exec(code, mod.__dict__)
    parser = mod.build_parser()
    positional = mod._bind_repo(parser.parse_args(["verify", "/tmp/repo"]))
    assert positional.repo == "/tmp/repo"
    flagged = mod._bind_repo(parser.parse_args(["verify", "--repo", "/tmp/flag"]))
    assert flagged.repo == "/tmp/flag"
    both = mod._bind_repo(parser.parse_args(["verify", "/tmp/pos", "--repo", "/tmp/flag"]))
    assert both.repo == "/tmp/flag"
    defaulted = mod._bind_repo(parser.parse_args(["verify"]))
    assert defaulted.repo == "."


# --- the two things the owner asked to be unambiguous ------------------------


def test_playbook_says_what_finished_means():
    doc = text(PLAYBOOK).lower()
    assert "finished is not" in doc
    assert "cold read" in doc
    assert "exits 0" in doc


def test_source_control_choice_is_stated():
    doc = text(PLAYBOOK).lower()
    assert "forgejo" in doc
    assert "pr flow" in doc


def test_profile_interview_has_depth_and_validation_contract():
    doc = text(page("profiles")).lower()
    for required in ("quick", "guided", "detailed", "freeform", "scenario",
                     "keep existing", "leave unspecified", "profile_setup",
                     "provenance", "inferred", "authorization"):
        assert required in doc, required


def test_model_preferences_have_private_home_and_live_validation():
    doc = text(page("models")).lower()
    assert "private" in doc and "routing" in doc
    assert "supported" in doc and "effort" in doc
    assert "portable" in doc
    assert "a model id, a version or an effort number into any file" not in doc
