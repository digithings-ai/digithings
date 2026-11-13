"""The reference set is an example set, not a manual.

These tests exist because prose cannot hold a promise. Six of them are load-bearing:

  - both hub variants exist and differ, because one hub for both working modes is how
    the mode split quietly disappears again;
  - every file says where it would be copied, so an exemplar can never be pasted blind;
  - no model id and no personal path, so a reference file cannot pin a brand or leak a
    machine;
  - no paragraph of 40+ words appears twice, which is the duplication this package was
    created to remove (it existed three times in the old kit);
  - the tree stays under the line budget;
  - every file is reachable from the index.

The findings-record and `.mcp.json` exemplars are checked against the real gate and the
real MCP probe, because an example that would fail its own tooling is worse than none.
"""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
REF = KIT / "reference"
GATE = KIT / "lib" / "gate.py"
PROBES = KIT / "lib" / "probes.py"

LINE_BUDGET = 403  # decision 20: raised when the Seats section and the Do-not-touch slot both had to stay
FILE_BUDGET = 60
PARAGRAPH_WORDS = 40
INDEX = "README.md"

# A capability tier is named in a seat; a product name with a version is a pin.
MODEL_ID = re.compile(
    r"\b(?:claude|gpt|gemini|deepseek|glm|grok|llama|mistral|qwen|sonnet|opus|haiku)"
    r"[-_. ]?\d",
    re.IGNORECASE,
)
PERSONAL_PATH = re.compile(r"/Users/|/home/|\$HOME/|~/Code|~/\.claude")


def files():
    return sorted(p for p in REF.rglob("*") if p.is_file())


def read(path):
    return path.read_text(encoding="utf-8")


def rel(path):
    return path.relative_to(REF).as_posix()


def first_line(path):
    for line in read(path).splitlines():
        if line.strip():
            return line.strip()
    return ""


def paragraphs(path):
    """Blank-line separated blocks, whitespace normalised, code fences included on purpose.

    A fenced block copied into two files is the same defect as a sentence copied into two
    files, so it is not special-cased.
    """
    blocks, current = [], []
    for line in read(path).splitlines():
        if line.strip():
            current.append(line.strip())
        elif current:
            blocks.append(" ".join(current))
            current = []
    if current:
        blocks.append(" ".join(current))
    return [" ".join(block.split()) for block in blocks]


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60
    )


def git_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "-c", "user.email=a@b.c", "-c", "user.name=a",
        "commit", "-q", "--allow-empty", "-m", "x")
    return repo


# --- the set itself -------------------------------------------------------------------


def test_the_set_is_not_empty():
    found = [rel(p) for p in files()]
    assert len(found) >= 12, found


def test_total_line_budget():
    total = sum(len(read(p).splitlines()) for p in files())
    assert total <= LINE_BUDGET, f"{total} lines in reference/, budget is {LINE_BUDGET}"


def test_no_file_grows_into_a_manual():
    over = {
        rel(p): len(read(p).splitlines())
        for p in files()
        if len(read(p).splitlines()) > FILE_BUDGET
    }
    assert not over, f"these are chapters, not examples: {over}"


def test_every_file_is_an_example_that_names_its_destination():
    """An exemplar with no destination cannot be adapted, only admired."""
    missing = []
    for path in files():
        line = first_line(path)
        if "EXAMPLE" not in line:
            missing.append((rel(path), "not labelled EXAMPLE"))
        if path.name != INDEX and "<repo>/" not in line:
            missing.append((rel(path), "first line names no destination"))
    assert not missing, missing


def test_the_index_names_every_file():
    index = read(REF / INDEX)
    unnamed = [rel(p) for p in files() if p.name != INDEX and rel(p) not in index]
    assert not unnamed, f"not reachable from {INDEX}: {unnamed}"


def test_no_model_ids_and_no_pins():
    offenders = []
    for path in files():
        for number, line in enumerate(read(path).splitlines(), 1):
            if MODEL_ID.search(line):
                offenders.append(f"{rel(path)}:{number}: {line.strip()}")
            if re.search(r"^\s*model\s*:", line):
                offenders.append(f"{rel(path)}:{number}: {line.strip()}")
    assert not offenders, offenders


def test_no_personal_paths():
    offenders = []
    for path in files():
        for number, line in enumerate(read(path).splitlines(), 1):
            match = PERSONAL_PATH.search(line)
            if match:
                offenders.append(f"{rel(path)}:{number}: {match.group(0)}")
    assert not offenders, offenders


def test_no_paragraph_appears_in_two_files():
    """The duplication this package removes: the same 40+ word block in two files."""
    seen = {}
    duplicates = []
    for path in files():
        for block in paragraphs(path):
            if len(block.split()) < PARAGRAPH_WORDS:
                continue
            if block in seen:
                duplicates.append((seen[block], rel(path), block[:60]))
            else:
                seen[block] = rel(path)
    assert not duplicates, duplicates


def test_headings_are_separated_from_the_paragraph_above():
    """A heading glued to the line before it is how a section becomes a sentence.

    The first line is the EXAMPLE label, which a copied file drops, so it is skipped.
    """
    offenders = []
    for path in files():
        lines = read(path).splitlines()
        for number, line in enumerate(lines[2:], 3):
            if line.startswith("## ") and lines[number - 2].strip():
                offenders.append(f"{rel(path)}:{number}: {line.strip()}")
    assert not offenders, offenders


# --- the two hubs ---------------------------------------------------------------------


def hub(name):
    return REF / "hub" / name


def headings(path):
    return {
        line.lstrip("#").strip().lower()
        for line in read(path).splitlines()
        if line.startswith("## ")
    }


ORCHESTRATOR_ONLY = {"dispatch", "child brief", "integration"}
THREADS_ONLY = {"claim", "hand back"}


def test_both_hub_variants_exist_and_differ():
    orchestrator, threads = hub("orchestrator.md"), hub("threads.md")
    assert orchestrator.is_file() and threads.is_file()
    orch, thr = headings(orchestrator), headings(threads)
    assert ORCHESTRATOR_ONLY <= orch, sorted(orch)
    assert THREADS_ONLY <= thr, sorted(thr)
    assert not ORCHESTRATOR_ONLY & thr, "threads hub copies the orchestrator's sections"
    assert not THREADS_ONLY & orch, "orchestrator hub copies the threads sections"
    assert orch != thr


def test_the_shared_half_of_a_hub_exists_once():
    """Commands, seats and non-negotiables live in the body, never repeated per mode."""
    body = read(hub("body.md"))
    for shared in ("## Where the detail lives", "## Commands", "## Non-negotiable"):
        assert shared in body, shared
        for mode in ("orchestrator.md", "threads.md"):
            assert shared not in read(hub(mode)), f"{mode} repeats {shared}"
    for mode in ("orchestrator.md", "threads.md"):
        assert "hub/body.md" in first_line(hub(mode))


# --- seats and the tooling the examples feed ------------------------------------------


def seats_file():
    return REF / "seats" / "seats.md"


def named_seats():
    """Every backticked seat the hub names, so a hub cannot invent a seat that is not defined."""
    names, inside = set(), False
    for line in read(hub("body.md")).splitlines():
        if line.startswith("## "):
            inside = line.lstrip("#").strip().lower() == "seats"
            continue
        if inside:
            names.update(re.findall(r"`([a-z][a-z-]+)`", line))
    return names


def test_seats_resolve():
    named = named_seats()
    assert named, "the hub names no seats"
    defined = headings(seats_file())
    assert named <= defined, f"named but undefined: {sorted(named - defined)}"


def test_every_seat_names_a_tier_not_a_model():
    blocks = read(seats_file()).split("\n## ")[1:]
    assert len(blocks) >= 4
    for block in blocks:
        assert "Tier:" in block, block.splitlines()[0]


def test_mcp_example_embeds_no_credential(tmp_path):
    data = json.loads(read(REF / "mcp" / "mcp.json"))
    servers = data["mcpServers"]
    assert servers, "the example shows no server"
    for name, server in servers.items():
        for key, value in (server.get("env") or {}).items():
            assert str(value).startswith(("${", "env:")), f"{name}.{key} embeds a value"

    repo = tmp_path / "probe"
    (repo).mkdir()
    (repo / ".mcp.json").write_text(read(REF / "mcp" / "mcp.json"), encoding="utf-8")
    probes = load_module(PROBES, "digidev_probes_reference")
    assert probes.mcp(repo) == []


def test_findings_record_passes_the_real_gate(tmp_path):
    """The example is fed to the gate verbatim: if it did not pass, it would teach a lie."""
    record = json.loads(
        re.search(r"```json\n(.*?)```", read(REF / "gate" / "review-record.md"), re.S).group(1)
    )
    repo = git_repo(tmp_path)
    head = git(repo, "rev-parse", "HEAD").stdout.strip()
    record["head"] = head
    gate_file = repo / ".agent-tmp" / "digidev" / "review.json"
    gate_file.parent.mkdir(parents=True)

    severities = [f["severity"] for f in record["findings"]]
    assert "blocker" in severities and "nit" in severities

    gate_file.write_text(json.dumps(record), encoding="utf-8")
    passed = subprocess.run([sys.executable, str(GATE), str(repo)],
                            capture_output=True, text=True, timeout=120)
    assert passed.returncode == 0, passed.stderr

    record["findings"][0]["disposition"] = "wont-fix"
    gate_file.write_text(json.dumps(record), encoding="utf-8")
    failed = subprocess.run([sys.executable, str(GATE), str(repo)],
                             capture_output=True, text=True, timeout=120)
    assert failed.returncode == 1
    assert "fixed <sha>" in failed.stderr
