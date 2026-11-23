"""Compress the instruction set to its line budget without losing a rule.

The input is a workspace `POLICY.md` plus every markdown page it links,
transitively, limited to the configured instruction set. The output is a plan:
a unified diff per file, measurements before and after, and the rules that were
kept because they could not be re-expressed shorter.

What this module will change, and why each change is safe:

  - a duplicated bullet in the same file is dropped, because the first copy
    still states the rule;
  - a bullet is shortened by collapsing runs of spaces and by removing pure
    filler ("please note that", "remember to"), never by touching its content;
  - blank-line runs collapse to one, and trailing spaces go;
  - a fenced code block is left byte-identical, because its content is an
    example, not prose.

What it will not change: a `<!-- digidev:keep -->` … `<!-- /digidev:keep -->`
region, a file on the `never_compact` list, or any rule it cannot shorten. A
file still over budget after compaction reports those rules under
`kept_over_budget`; nothing is deleted to meet a number.

Writing is not part of planning. `apply` writes only through a writer, and the
default writer refuses any path outside the instruction set or on the
never_compact list. Every path is checked before the first byte is written, so
a refusal leaves the tree untouched.
"""

from __future__ import annotations

import difflib
import re
from datetime import datetime, timezone
from pathlib import Path

import actions

KEEP_OPEN = "<!-- digidev:keep -->"
KEEP_CLOSE = "<!-- /digidev:keep -->"

# A markdown inline link: [text](target) or [text](target "title").
_LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?[^)]*\)")
# A bullet or numbered item: the marker, then its text.
_RULE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)(\S.*)$")
_SPACES = re.compile(r"[ \t]+")

# Filler that carries no rule content. Stripped only when what remains still
# starts with a word, so "- Note that." is left alone.
_FILLERS = (
    ("please note that ", ""),
    ("it is important to ", ""),
    ("it's important to ", ""),
    ("always remember to ", ""),
    ("remember to ", ""),
    ("make sure to ", ""),
    ("make sure that ", ""),
    ("be sure to ", ""),
    ("you should ", ""),
    ("you must ", ""),
    ("in order to ", "to "),
)


class CompactError(Exception):
    """The instruction set cannot be compacted. Not a bug: exit 2."""


class WriteRefused(CompactError):
    """A writer refused a path. Nothing was written."""


# --- discovery -----------------------------------------------------------------


def _is_skipped(rel, never_compact):
    for item in never_compact:
        prefix = str(item).rstrip("/")
        if rel == prefix or rel.startswith(prefix + "/"):
            return True
    return False


def _links(text):
    for match in _LINK.finditer(text):
        target = match.group(1).strip()
        if "://" in target or target.startswith(("mailto:", "tel:", "#")):
            continue
        yield target


def _resolve_link(target, base, root):
    """A link target as a path inside the workspace, or None when it escapes."""
    target = target.split("#", 1)[0]
    if not target:
        return None
    candidate = root / target.lstrip("/") if target.startswith("/") else base / target
    try:
        resolved = candidate.resolve()
    except OSError:
        return None
    if not resolved.is_relative_to(root):
        return None
    return resolved


def discover(cfg):
    """The instruction root and every markdown page it links, transitively."""
    root = cfg.root.resolve()
    start = (root / cfg.instruction_root).resolve()
    if not start.is_file():
        raise CompactError(f"instruction root not found: {start}")
    if not start.is_relative_to(root):
        raise CompactError(f"instruction root escapes the workspace: {start}")

    queue = [start]
    seen = set()
    files = []
    while queue:
        path = queue.pop(0)
        rel = path.relative_to(root).as_posix()
        if rel in seen:
            continue
        seen.add(rel)
        if _is_skipped(rel, cfg.never_compact):
            continue
        files.append(path)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise CompactError(f"cannot read {rel}: {exc}") from None
        for target in _links(text):
            resolved = _resolve_link(target, path.parent, root)
            if resolved is None or resolved.suffix.lower() != ".md" or not resolved.is_file():
                continue
            queue.append(resolved)
    return files


def budget_for(rel, cfg):
    """The root page is held to `policy`, every linked page to `pages`."""
    if rel == cfg.instruction_root.as_posix():
        return int(cfg.budgets.get("policy", 80))
    return int(cfg.budgets.get("pages", 120))


# --- compaction ----------------------------------------------------------------


def _split_ending(raw):
    if raw.endswith("\r\n"):
        return raw[:-2], "\r\n"
    if raw.endswith("\n"):
        return raw[:-1], "\n"
    return raw, ""


def _is_fence(stripped):
    return stripped.startswith("```") or stripped.startswith("~~~")


def _normalise(rest):
    return _SPACES.sub(" ", rest).strip()


def _shorten(text):
    """Drop filler wording, keeping the rule that follows it."""
    for prefix, replacement in _FILLERS:
        if text.lower().startswith(prefix):
            candidate = replacement + text[len(prefix):]
            if candidate and candidate[0].isalnum():
                if not replacement and candidate[0].isalpha():
                    candidate = candidate[0].upper() + candidate[1:]
                return candidate
            break
    return text


def _bullet_key(prefix, rule):
    marker = prefix.strip()
    if not marker or marker[0] not in "-*+":
        return None
    return " ".join(_normalise(rule).lower().split())


def compact_text(text):
    """Return (compacted text, {rule text: times it survived unshortened})."""
    out = []
    seen_bullets = set()
    unchanged = {}
    mode = None  # None, "keep" or "code"
    previous_blank = False

    for raw in text.splitlines(keepends=True):
        stripped = raw.strip()

        if mode == "keep":
            out.append(raw)
            if KEEP_CLOSE in raw:
                mode = None
            previous_blank = False
            continue

        if mode == "code":
            out.append(raw)
            if _is_fence(stripped):
                mode = None
            previous_blank = False
            continue

        if KEEP_OPEN in raw and KEEP_CLOSE not in raw:
            out.append(raw)
            mode = "keep"
            previous_blank = False
            continue

        if _is_fence(stripped):
            out.append(raw)
            mode = "code"
            previous_blank = False
            continue

        body, ending = _split_ending(raw)

        if not body.strip():
            if previous_blank:
                continue
            out.append(ending or "\n")
            previous_blank = True
            continue

        lead = body[: len(body) - len(body.lstrip())]
        rest = body.strip()

        match = _RULE.match(body)
        if match:
            prefix = match.group(1)
            rule = _normalise(match.group(2))
            key = _bullet_key(prefix, rule)
            if key is not None:
                if key in seen_bullets:
                    previous_blank = False
                    continue
                seen_bullets.add(key)
            shortened = _shorten(rule)
            if shortened == rule:
                unchanged[rule] = unchanged.get(rule, 0) + 1
            out.append(prefix + shortened + ending)
            previous_blank = False
            continue

        out.append(lead + rest + ending)
        previous_blank = False

    return "".join(out), unchanged


def _kept_over_budget(text, unchanged):
    """Rules that survive the rewrite untouched, as they appear in `text`."""
    kept = []
    remaining = dict(unchanged)
    mode = None

    for number, raw in enumerate(text.splitlines(keepends=True), start=1):
        stripped = raw.strip()

        if mode == "keep":
            if KEEP_CLOSE in raw:
                mode = None
            continue
        if mode == "code":
            if _is_fence(stripped):
                mode = None
            continue
        if KEEP_OPEN in raw and KEEP_CLOSE not in raw:
            mode = "keep"
            continue
        if _is_fence(stripped):
            mode = "code"
            continue

        match = _RULE.match(raw.rstrip("\r\n"))
        if not match:
            continue
        rule = _normalise(match.group(2))
        if remaining.get(rule, 0) > 0:
            remaining[rule] -= 1
            kept.append({"line": number, "text": rule})
    return kept


def _measure(text):
    return {"lines": len(text.splitlines()), "bytes": len(text.encode("utf-8"))}


def _diff(rel, before, after):
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
        )
    )


def plan_file(cfg, path):
    root = cfg.root.resolve()
    rel = path.resolve().relative_to(root).as_posix()
    try:
        before = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CompactError(f"cannot read {rel}: {exc}") from None

    after, unchanged = compact_text(before)
    before_size, after_size = _measure(before), _measure(after)
    budget = budget_for(rel, cfg)
    over = after_size["lines"] > budget

    return {
        "entry": {
            "file": rel,
            "before": before_size,
            "after": after_size,
            "saved": {
                "lines": before_size["lines"] - after_size["lines"],
                "bytes": before_size["bytes"] - after_size["bytes"],
            },
            "kept_over_budget": _kept_over_budget(after, unchanged) if over else [],
        },
        "budget": budget,
        "text": after,
        "diff": _diff(rel, before, after),
    }


def plan_workspace(cfg):
    """The whole instruction set, planned and not written."""
    entries = []
    changes = {}
    diffs = {}
    over_budget = []
    root = cfg.root.resolve()

    for path in discover(cfg):
        planned = plan_file(cfg, path)
        entries.append(planned["entry"])
        if planned["entry"]["after"]["lines"] > planned["budget"]:
            over_budget.append(planned["entry"]["file"])
        if planned["text"] != path.read_text(encoding="utf-8"):
            rel = planned["entry"]["file"]
            changes[rel] = planned["text"]
            diffs[rel] = planned["diff"]

    return {
        "workspace": str(root),
        "budgets": dict(cfg.budgets),
        "files": entries,
        "over_budget": over_budget,
        "changes": changes,
        "diffs": diffs,
    }


# --- writing -------------------------------------------------------------------


class GuardedWriter:
    """The only path to disk: instruction set members, never never_compact."""

    def __init__(self, cfg, allowed):
        self.root = cfg.root.resolve()
        self.never_compact = list(cfg.never_compact)
        self.allowed = {Path(item).resolve() for item in allowed}

    def check(self, path):
        target = Path(path)
        try:
            resolved = target.resolve()
        except OSError as exc:
            raise WriteRefused(f"refused {target}: cannot resolve it: {exc}") from None
        if not resolved.is_relative_to(self.root):
            raise WriteRefused(f"refused {target}: outside the workspace {self.root}")
        rel = resolved.relative_to(self.root).as_posix()
        if _is_skipped(rel, self.never_compact):
            raise WriteRefused(f"refused {rel}: listed in never_compact")
        if resolved not in self.allowed:
            raise WriteRefused(f"refused {rel}: outside the instruction set")
        return resolved

    def __call__(self, path, text):
        resolved = self.check(path)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        # Bytes land all at once or not at all: an ENOSPC mid-write must not
        # truncate an instruction file (write_text did; see review of #292).
        mode = resolved.stat().st_mode if resolved.exists() else None
        actions._atomic(resolved, text.encode("utf-8"), mode=mode)


def guarded_writer(cfg, allowed):
    return GuardedWriter(cfg, allowed)


def changelog_line(rel, saved, when=None):
    day = when or datetime.now(timezone.utc).date().isoformat()
    return (
        f"{day} · {rel} · compact · "
        f"{saved['lines']} line(s), {saved['bytes']} byte(s) saved · digidev compact"
    )


def _append_changelog(writer, changelog, lines):
    try:
        existing = changelog.read_text(encoding="utf-8")
    except FileNotFoundError:
        existing = ""
    separator = "" if not existing or existing.endswith("\n") else "\n"
    writer(changelog, existing + separator + "\n".join(lines) + "\n")


def apply(plan, cfg, writer=None):
    """Write the plan's changed files, then one changelog line per file.

    Every target is checked before anything is written, so a refusal is total:
    the tree is left exactly as it was.
    """
    changes = plan.get("changes") or {}
    if not changes:
        return []

    root = cfg.root.resolve()
    paths = {rel: root / rel for rel in changes}
    changelog = (root / cfg.changelog).resolve()
    writer = writer or guarded_writer(cfg, allowed=[*paths.values(), changelog])

    check = getattr(writer, "check", None)
    if check is not None:
        for path in (*paths.values(), changelog):
            check(path)

    saved = {item["file"]: item["saved"] for item in plan.get("files", [])}
    for rel in sorted(changes):
        writer(paths[rel], changes[rel])

    lines = [changelog_line(rel, saved[rel]) for rel in sorted(changes)]
    _append_changelog(writer, changelog, lines)
    return sorted(changes)
