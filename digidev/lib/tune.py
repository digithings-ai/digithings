"""Turn evidence into instruction proposals, classified by risk.

`digidev tune` reads evidence (default `.digidev/lanes/digidev-feedback.md`, plus
the counters `digidev check` keeps) and the instruction set. A directive line in
an evidence file::

    <!-- digidev:tune {"file": "POLICY.md", "why": "tighten it",
        "find": "old sentence", "replace": "new sentence"} -->

becomes a proposal: one file, a unified diff, a reason and the evidence line it
came from. The JSON object stays single-line, so one evidence line is one
proposal and its line number is its citation.

Every proposal is classified mechanically, in the spec's order, and the
classifier errs towards T1: a behaviour word anywhere in a changed line is
enough, even when the line is prose and the change is cosmetic.

  T1  behaviour-trigger line, a modal/permission verb on a changed line (a
      prose rule, not just a bullet), a rule added/removed, a heading change,
      the policy's authority/scope/do-not-touch sections, a lane brief's
      `## Authority limits`, more than one file, >10 changed lines or >400
      changed characters, or a line-budget raise above 5%.
  T0  everything else: wording, clarity, de-duplication, a typo, a stale fact,
      one file, within both caps, no trigger line, no permission verb, no
      budget raise above 5%.

`--apply` also holds the whole run to one file, 10 changed lines and 400
changed characters: a T0 set beyond that writes nothing and exits 2 with the
excess printed as cards.
  T2  the structural subset: a new file, a deletion, a rename/move, a split or
      merge, a budget change beyond 5%, or anything the classifier cannot
      place. Always a card.

`--apply` writes only T0 proposals, only through the injected writer, and only
inside the instruction set; one changelog line is appended per applied change.
A single T1 or T2 makes the whole run refuse with exit 2 and write nothing.
"""

from __future__ import annotations

import difflib
import json
import re
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import check
import compact

# The spec's trigger list, verbatim. A match anywhere in a changed line is T1.
TRIGGERS = re.compile(
    r"delegat|review|source.?control|merge|approve|secret|credential|token|"
    r"keychain|model|provider|gate|deploy|production|client|promote|release|"
    r"budget|authority",
    re.IGNORECASE,
)

# A rule can be prose, not a bullet. A modal or permission verb on a changed
# line is T1 whatever the shape of the line.
PERMISSION_WORDS = re.compile(
    r"\b(?:must|never|only|always|shall|may\s+not|do(?:es)?\s+not)\b",
    re.IGNORECASE,
)

_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
_HEADING = re.compile(r"^\s*#{1,6}\s+\S")
_DIRECTIVE = re.compile(r"<!--\s*digidev:tune\s+(\{.*\})\s*-->")

MAX_LINES = 10
MAX_CHARACTERS = 400
MAX_BUDGET_PERCENT = 5

DEFAULT_EVIDENCE = (".digidev/lanes/digidev-feedback.md",)
DEFAULT_LANE_BRIEF_DIR = ".digidev/lanes"

# The root page's protected sections, and the one every lane brief carries.
POLICY_SECTIONS = re.compile(r"^#{1,6}\s+(authority|scope|do not touch)\b", re.IGNORECASE)
BRIEF_SECTION = re.compile(r"^#{1,6}\s+authority limits\b", re.IGNORECASE)


class TuneError(Exception):
    """The evidence or the instruction set cannot be used. Not a bug: exit 2."""


class TuneRefused(TuneError):
    """The run would apply a T1/T2 proposal. Nothing was written."""


@dataclass(frozen=True)
class Change:
    """One file before and after; `None` means the file does not exist."""

    file: str
    before: str | None
    after: str | None
    budget_before: int | None = None
    budget_after: int | None = None
    old_file: str | None = None


# --- the classifier ---------------------------------------------------------


def classification_stats(before, after):
    """Changed lines, changed characters, and the diff opcodes they came from."""
    a = (before or "").splitlines()
    b = (after or "").splitlines()
    opcodes = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    lines = characters = added = removed = 0
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            continue
        gone, came = a[i1:i2], b[j1:j2]
        removed += len(gone)
        added += len(came)
        lines += len(gone) + len(came)
        characters += sum(len(item) for item in gone) + sum(len(item) for item in came)
    return {
        "opcodes": opcodes,
        "before": a,
        "after": b,
        "lines": lines,
        "characters": characters,
        "added": added,
        "removed": removed,
    }


def _section_ranges(lines, pattern):
    ranges = []
    start = None
    for index, line in enumerate(lines):
        if not _HEADING.match(line):
            continue
        if start is not None:
            ranges.append((start, index))
        start = index if pattern.match(line) else None
    if start is not None:
        ranges.append((start, len(lines)))
    return ranges


def _inside(ranges, indices):
    return any(start <= index < end for start, end in ranges for index in indices)


def _changed_indices(stats, side):
    indices = []
    for tag, i1, i2, j1, j2 in stats["opcodes"]:
        if tag == "equal":
            continue
        indices.extend(range(i1, i2) if side == "before" else range(j1, j2))
    return indices


def _trigger_reasons(stats):
    reasons = []
    changed = [
        stats["before"][index] for index in _changed_indices(stats, "before")
    ] + [stats["after"][index] for index in _changed_indices(stats, "after")]
    for line in changed:
        for match in TRIGGERS.finditer(line):
            reason = f'a changed line touches behaviour trigger "{match.group(0).lower()}"'
            if reason not in reasons:
                reasons.append(reason)
    return reasons


def _permission_reasons(stats):
    """A modal or permission verb on a changed line makes the change T1."""
    reasons = []
    changed = [
        stats["before"][index] for index in _changed_indices(stats, "before")
    ] + [stats["after"][index] for index in _changed_indices(stats, "after")]
    for line in changed:
        for match in PERMISSION_WORDS.finditer(line):
            reason = f'a changed line carries a permission verb "{match.group(0).lower()}"'
            if reason not in reasons:
                reasons.append(reason)
    return reasons


def _rule_reasons(stats):
    reasons = []
    for tag, i1, i2, j1, j2 in stats["opcodes"]:
        if tag == "equal":
            continue
        gone, came = stats["before"][i1:i2], stats["after"][j1:j2]
        if any(_HEADING.match(line) for line in gone + came):
            if "changes a heading" not in reasons:
                reasons.append("changes a heading")
        bullets_gone = [line for line in gone if _BULLET.match(line)]
        bullets_came = [line for line in came if _BULLET.match(line)]
        rule_change = False
        if tag == "replace":
            rule_change = bool(bullets_gone or bullets_came) and len(bullets_gone) != len(
                bullets_came
            )
        elif tag == "delete":
            rule_change = bool(bullets_gone)
        elif tag == "insert":
            rule_change = bool(bullets_came)
        if rule_change and "adds or removes a rule" not in reasons:
            reasons.append("adds or removes a rule")
    return reasons


def _section_reasons(change, stats, instruction_root):
    pattern = POLICY_SECTIONS if change.file == instruction_root else BRIEF_SECTION
    before_hit = _inside(
        _section_ranges(stats["before"], pattern), _changed_indices(stats, "before")
    )
    after_hit = _inside(_section_ranges(stats["after"], pattern), _changed_indices(stats, "after"))
    if before_hit or after_hit:
        name = "authority, scope or do-not-touch" if pattern is POLICY_SECTIONS else "authority"
        return [f"edits the {name} section of {change.file}"]
    return []


def _structural_reasons(change, stats):
    reasons = []
    if change.old_file is not None:
        reasons.append(f"renames or moves {change.old_file} to {change.file}")
    if change.before is None:
        reasons.append(f"needs a new file: {change.file}")
    if change.after is None:
        reasons.append(f"deletes {change.file}")
    if change.budget_before is not None and change.budget_after is not None:
        raise_by = change.budget_after - change.budget_before
        if raise_by > 0 and raise_by * 100 > change.budget_before * MAX_BUDGET_PERCENT:
            percent = raise_by * 100 / change.budget_before
            reasons.append(
                f"raises the {change.file} budget {change.budget_before} -> "
                f"{change.budget_after} ({percent:.1f}% > {MAX_BUDGET_PERCENT}%)"
            )
    if (
        not reasons
        and change.before is not None
        and change.after is not None
        and stats["lines"] == 0
    ):
        reasons.append(f"cannot place the change to {change.file}: no changed line")
    return reasons


def classify(changes, instruction_root="POLICY.md"):
    """The tier for one or more changes, with every reason that raised it."""
    changes = list(changes)
    if not changes:
        return {
            "tier": "T2",
            "reasons": ["cannot place the change: nothing to classify"],
            "stats": {"files": 0, "lines": 0, "characters": 0},
        }

    stats = [classification_stats(change.before, change.after) for change in changes]
    structural, raised = [], []
    for change, stat in zip(changes, stats):
        structural.extend(_structural_reasons(change, stat))
        raised.extend(_trigger_reasons(stat))
        raised.extend(_permission_reasons(stat))
        raised.extend(_rule_reasons(stat))
        raised.extend(_section_reasons(change, stat, instruction_root))

    lines = sum(stat["lines"] for stat in stats)
    characters = sum(stat["characters"] for stat in stats)
    if len(changes) > 1:
        raised.append(f"edits {len(changes)} files; a proposal touches one")
    if lines > MAX_LINES:
        raised.append(f"changes {lines} lines; the T0 cap is {MAX_LINES}")
    if characters > MAX_CHARACTERS:
        raised.append(f"changes {characters} characters; the T0 cap is {MAX_CHARACTERS}")

    if structural:
        tier, reasons = "T2", structural + raised
    elif raised:
        tier, reasons = "T1", raised
    else:
        tier, reasons = "T0", []

    return {
        "tier": tier,
        "reasons": reasons,
        "stats": {"files": len(changes), "lines": lines, "characters": characters},
    }


def classify_text(
    file, before, after, *, budget_before=None, budget_after=None, instruction_root="POLICY.md"
):
    """`classify` for one file, which is how every proposal is classified."""
    change = Change(file, before, after, budget_before=budget_before, budget_after=budget_after)
    return classify([change], instruction_root=instruction_root)


# --- the run-level cap ------------------------------------------------------


def run_totals(proposals):
    """The T0 set's aggregate diffstat and the caps it is measured against."""
    t0 = [item for item in proposals if item["tier"] == "T0"]
    return {
        "files": len({item["file"] for item in t0}),
        "lines": sum(item["diffstat"]["lines"] for item in t0),
        "characters": sum(item["diffstat"]["characters"] for item in t0),
        "line_cap": MAX_LINES,
        "character_cap": MAX_CHARACTERS,
    }


def _cap_reasons(totals):
    """Why the T0 set does not fit inside one run, if it does not."""
    reasons = []
    if totals["files"] > 1:
        reasons.append(
            f'the run edits {totals["files"]} files; the T0 cap is one file per run'
        )
    if totals["lines"] > MAX_LINES:
        reasons.append(
            f'the run changes {totals["lines"]} lines; the T0 cap is {MAX_LINES} per run'
        )
    if totals["characters"] > MAX_CHARACTERS:
        reasons.append(
            f'the run changes {totals["characters"]} characters; '
            f"the T0 cap is {MAX_CHARACTERS} per run"
        )
    return reasons


def _excess_proposals(proposals):
    """The T0 proposals that do not fit in one run, in order, as cards."""
    lines = characters = 0
    files = set()
    for index, item in enumerate(proposals):
        if item["tier"] != "T0":
            continue
        next_files = files | {item["file"]}
        if (
            len(next_files) > 1
            or lines + item["diffstat"]["lines"] > MAX_LINES
            or characters + item["diffstat"]["characters"] > MAX_CHARACTERS
        ):
            return [other for other in proposals[index:] if other["tier"] == "T0"]
        files = next_files
        lines += item["diffstat"]["lines"]
        characters += item["diffstat"]["characters"]
    return []


# --- the evidence -----------------------------------------------------------


def settings(cfg):
    """The `[tune]` table: evidence files, all workspace-relative."""
    path = cfg.root / "digidev.toml"
    data = {}
    if path.is_file():
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            raise TuneError(f"{path}: not valid TOML: {exc}") from None
        except OSError as exc:
            raise TuneError(f"{path}: cannot be read: {exc}") from None
    table = data.get("tune", {})
    if not isinstance(table, dict):
        raise TuneError(f"{path}: [tune] must be a table")
    evidence = table.get("evidence", list(DEFAULT_EVIDENCE))
    if not isinstance(evidence, list) or not all(isinstance(item, str) for item in evidence):
        raise TuneError(f"{path}: [tune] evidence must be a list of relative paths")
    for item in evidence:
        if Path(item).is_absolute() or item.startswith("~"):
            raise TuneError(f"{path}: [tune] evidence must be relative, got {item!r}")
    lane_dir = table.get("lane_brief_dir", DEFAULT_LANE_BRIEF_DIR)
    if not isinstance(lane_dir, str):
        raise TuneError(f"{path}: [tune] lane_brief_dir must be a relative path")
    return {"evidence": list(evidence), "lane_brief_dir": lane_dir}


def _instruction_set(cfg):
    try:
        paths = compact.discover(cfg)
    except compact.CompactError as exc:
        raise TuneError(str(exc)) from None
    root = cfg.root.resolve()
    return {path.resolve().relative_to(root).as_posix(): path for path in paths}


def _counters(cfg):
    """The friction counters `check` keeps, or an empty map with the reason."""
    try:
        result = check.run(cfg)
    except Exception as exc:  # a broken reporter must not break tune
        return {}, f"{type(exc).__name__}: {exc}"
    return {str(key): int(value) for key, value in sorted((result.get("counts") or {}).items())}, None


def _read(path, rel):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise TuneError(f"cannot read {rel}: {exc}") from None


def _payload(raw, evidence_rel, number):
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise TuneError(f"{evidence_rel}:{number}: not a JSON directive: {exc}") from None
    if not isinstance(payload, dict):
        raise TuneError(f"{evidence_rel}:{number}: a directive must be a JSON object")
    for key in ("file", "find", "replace"):
        if not isinstance(payload.get(key), str) or not payload[key]:
            raise TuneError(f"{evidence_rel}:{number}: the directive needs a non-empty {key!r}")
    return payload


def _evidence_ref(evidence):
    if "counter" in evidence:
        return f"counter:{evidence['counter']}={evidence.get('value')}"
    return f"{evidence['file']}:{evidence['line']}"


def _card(proposal):
    lines = [
        f"{proposal['tier']} — {proposal['file']}",
        f"why       {proposal['why']}",
        f"evidence  {_evidence_ref(proposal['evidence'])}",
        f"diffstat  {proposal['diffstat']['lines']} line(s), "
        f"{proposal['diffstat']['characters']} character(s)",
        "",
        proposal["diff"],
    ]
    return "\n".join(lines)


def _diff(rel, before, after):
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
        )
    )


def _proposal(cfg, files, counters, evidence_rel, number, payload, before):
    rel = payload["file"]
    if rel not in files:
        raise TuneError(
            f"{evidence_rel}:{number}: {rel} is outside the instruction set; "
            "tune never writes outside it"
        )
    find, replace = payload["find"], payload["replace"]
    occurrences = before.count(find)
    if occurrences != 1:
        raise TuneError(
            f"{evidence_rel}:{number}: find text occurs {occurrences} time(s) in {rel}; "
            "a directive must match exactly once"
        )
    after = before.replace(find, replace)

    if "counter" in payload:
        name = payload["counter"]
        if name not in counters:
            raise TuneError(f"{evidence_rel}:{number}: no such counter: {name!r}")
        evidence = {"counter": name, "value": counters[name]}
    else:
        evidence = {"file": evidence_rel, "line": number}

    verdict = classify_text(
        rel,
        before,
        after,
        instruction_root=cfg.instruction_root.as_posix(),
    )
    why = payload.get("why") or f"evidence at {evidence_rel}:{number}"
    proposal = {
        "tier": verdict["tier"],
        "file": rel,
        "why": why,
        "evidence": evidence,
        "diffstat": {
            "files": 1,
            "lines": verdict["stats"]["lines"],
            "characters": verdict["stats"]["characters"],
        },
        "diff": _diff(rel, before, after),
        "card": None,
        "applied": False,
        "reasons": verdict["reasons"],
    }
    if proposal["tier"] != "T0":
        proposal["card"] = _card(proposal)
    return proposal, after


def plan(cfg):
    """Read the evidence and the instruction set; write nothing."""
    root = cfg.root.resolve()
    opts = settings(cfg)
    files = _instruction_set(cfg)
    counters, counters_error = _counters(cfg)

    proposals, changes = [], {}
    working = {}
    for evidence_rel in opts["evidence"]:
        path = (root / evidence_rel).resolve()
        if not path.is_file():
            continue
        if not path.is_relative_to(root):
            raise TuneError(f"evidence file escapes the workspace: {evidence_rel}")
        text = _read(path, evidence_rel)
        for number, line in enumerate(text.splitlines(), start=1):
            match = _DIRECTIVE.search(line)
            if not match:
                continue
            payload = _payload(match.group(1), evidence_rel, number)
            rel = payload["file"]
            if rel not in working:
                working[rel] = _read(files[rel], rel) if rel in files else ""
            proposal, after = _proposal(
                cfg, files, counters, evidence_rel, number, payload, working[rel]
            )
            working[rel] = after
            proposals.append(proposal)
            changes[rel] = after

    proposals.sort(key=lambda item: (item["tier"], item["file"]))
    return {
        "workspace": str(root),
        "evidence": list(opts["evidence"]),
        "counters": counters,
        "counters_error": counters_error,
        "proposals": proposals,
        "changes": changes,
        "totals": run_totals(proposals),
    }


def _append_changelog(writer, changelog, lines):
    try:
        existing = changelog.read_text(encoding="utf-8")
    except FileNotFoundError:
        existing = ""
    separator = "" if not existing or existing.endswith("\n") else "\n"
    writer(changelog, existing + separator + "\n".join(lines) + "\n")


def _changelog_line(proposal, day):
    return (
        f"{day} · {proposal['file']} · {proposal['tier']} · "
        f"{proposal['why']} · {_evidence_ref(proposal['evidence'])}"
    )


def apply(plan_result, cfg, writer=None, clock=None):
    """Write the T0 proposals and their changelog lines; refuse anything else.

    The caps are per run, not per proposal: the T0 set must stay inside one
    file, 10 changed lines and 400 changed characters, or nothing is written.
    """
    proposals = plan_result.get("proposals") or []
    blocking = [item for item in proposals if item["tier"] != "T0"]
    if blocking:
        tiers = "/".join(sorted({item["tier"] for item in blocking}))
        raise TuneRefused(
            f"refused: {len(blocking)} proposal(s) are {tiers}; only T0 applies automatically"
        )
    totals = run_totals(proposals)
    cap_reasons = _cap_reasons(totals)
    if cap_reasons:
        for item in _excess_proposals(proposals):
            item["card"] = _card(item)
        raise TuneRefused(
            "refused: the T0 set for this run exceeds the cap: " + "; ".join(cap_reasons)
        )
    changes = plan_result.get("changes") or {}
    if not changes:
        return []

    root = cfg.root.resolve()
    paths = {rel: root / rel for rel in changes}
    changelog = (root / cfg.changelog).resolve()
    writer = writer or compact.guarded_writer(cfg, allowed=[*paths.values(), changelog])

    checker = getattr(writer, "check", None)
    if checker is not None:
        for path in (*paths.values(), changelog):
            checker(path)

    for rel in sorted(changes):
        writer(paths[rel], changes[rel])

    day = (clock or (lambda: datetime.now(timezone.utc)))().date().isoformat()
    lines = [_changelog_line(item, day) for item in sorted(proposals, key=lambda p: p["file"])]
    _append_changelog(writer, changelog, lines)
    return sorted(changes)
