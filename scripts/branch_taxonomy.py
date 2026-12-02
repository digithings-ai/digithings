#!/usr/bin/env python3
"""The branch-name taxonomy: one tracked source, one regex per destination.

``config/branch-taxonomy.json`` is the source of truth. It is read here, and
nothing else in the tree carries its own copy: ``scripts/github-rulesets/01-branch-naming.json``
is generated from it, ``scripts/hooks/pre-push`` asks it whether a ref may
leave the machine, and ``BRANCHING.md`` is checked against it by ``verify``.

Two destinations, because the local forge and GitHub do not admit the same
names. An arm's ``scopes`` say where it is admitted; ``change/<slug>`` is the
one arm that exists on the local forge only, so it is in the local-forgejo regex
and absent from the GitHub one.

The GitHub regex the ruleset carries leaves ``main`` and ``develop`` out of the
pattern on purpose: they are ``protected_exact`` names, and the ruleset's
``conditions.ref_name.exclude`` carves those two refs out before the pattern
runs. ``check`` still admits them by name.

Deletions are not this module's concern. A push that removes a ref has no name
to judge, and the hook skips it before calling here.

Usage::

    python3 scripts/branch_taxonomy.py check --scope github -- <name>
    python3 scripts/branch_taxonomy.py check --remote-url <url> -- <name>
    python3 scripts/branch_taxonomy.py scope --remote-url <url>
    python3 scripts/branch_taxonomy.py render-ruleset
    python3 scripts/branch_taxonomy.py summary
    python3 scripts/branch_taxonomy.py verify

``check`` exits 0 when the name is admitted, 1 when it is refused, and prints a
single line either way beginning ``admitted`` or ``refused`` — so a caller can
tell a refusal from a crash. Anything else is an internal error.

Pass the name after ``--``. Git admits a branch called ``-h`` or ``--help``, and
without the separator ``argparse`` would read that name as its own option and
print usage; ``check`` refuses a name beginning with ``-`` on its own as well, so
both ends of the call agree that an option-shaped name is a refusal.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

CONFIG_REL = Path("config") / "branch-taxonomy.json"
RULESET_REL = Path("scripts") / "github-rulesets" / "01-branch-naming.json"
DOC_REL = Path("BRANCHING.md")

SCOPES = ("github", "local-forgejo")

#: A contributor arm's pattern carries this token; ``build_regex`` replaces it
#: with an alternation over ``contributors``.
CONTRIBUTOR_TOKEN = "{contributors}"

#: The remote a name is bound for, by host and port. A local forge is only ever
#: the one this stack runs, so the port is part of the match: a GitHub remote
#: whose host happened to be `localhost` is not a thing, and the reverse is.
LOCAL_FORGE_HOSTS = ("localhost", "127.0.0.1", "::1", "forgejo")
LOCAL_FORGE_PORT = 3000

#: ``scheme://`` — the one thing that says the ``:`` after a remote's host is a
#: port rather than the first character of the path (see ``_remote_endpoint``).
_SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*)://")

#: Prettier's ``printWidth`` for this repo (`.prettierrc.json`): the ruleset
#: file is formatted to it, and keeping the generator at the same width is what
#: makes regeneration a no-op rather than a reformat.
DUMP_WIDTH = 100

_RULESET_NAME = "branch-naming-taxonomy"
_RULESET_RULE_NAME = "Must match branch taxonomy (see BRANCHING.md)"
_META = "([{.+*?^$\\"


class TaxonomyError(ValueError):
    """The config on disk is not a taxonomy this module can build a regex from."""


@dataclass(frozen=True)
class Arm:
    """One admitted name shape, and the destinations that admit it."""

    id: str
    pattern: str
    scopes: Tuple[str, ...]
    description: str
    example: str

    def applies_to(self, scope: str) -> bool:
        return scope in self.scopes


@dataclass(frozen=True)
class Taxonomy:
    version: int
    contributors: Tuple[str, ...]
    arms: Tuple[Arm, ...]
    protected_exact: Tuple[str, ...]


def repo_root() -> Path:
    """The checkout this script belongs to, from any worktree."""
    return Path(__file__).resolve().parent.parent


def load(path: Optional[Path] = None) -> Taxonomy:
    """Read and validate the taxonomy file."""
    source = Path(path) if path is not None else repo_root() / CONFIG_REL
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except OSError as exc:
        raise TaxonomyError(f"cannot read {source}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise TaxonomyError(f"{source} is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise TaxonomyError(f"{source} must hold a JSON object")

    version = raw.get("version")
    if not isinstance(version, int):
        raise TaxonomyError("version must be an integer")

    contributors = raw.get("contributors")
    if not isinstance(contributors, list) or not all(
        isinstance(handle, str) and handle for handle in contributors
    ):
        raise TaxonomyError("contributors must be a list of handles")

    protected = raw.get("protected_exact")
    if not isinstance(protected, list) or not all(
        isinstance(name, str) and name for name in protected
    ):
        raise TaxonomyError("protected_exact must be a list of names")

    raw_arms = raw.get("arms")
    if not isinstance(raw_arms, list) or not raw_arms:
        raise TaxonomyError("arms must be a non-empty list")

    arms: List[Arm] = []
    seen: set = set()
    for entry in raw_arms:
        if not isinstance(entry, dict):
            raise TaxonomyError("every arm must be an object")
        missing = {"id", "pattern", "scopes", "description", "example"} - set(entry)
        if missing:
            raise TaxonomyError(f"arm {entry.get('id')!r} is missing {sorted(missing)}")
        arm_id = entry["id"]
        if not isinstance(arm_id, str) or not arm_id:
            raise TaxonomyError("every arm needs a non-empty id")
        if arm_id in seen:
            raise TaxonomyError(f"duplicate arm id {arm_id!r}")
        seen.add(arm_id)
        scopes = entry["scopes"]
        if not isinstance(scopes, list) or not scopes:
            raise TaxonomyError(f"arm {arm_id!r} needs at least one scope")
        unknown = [scope for scope in scopes if scope not in SCOPES]
        if unknown:
            raise TaxonomyError(f"arm {arm_id!r} has unknown scope(s) {unknown}")
        pattern = entry["pattern"]
        if not isinstance(pattern, str) or not pattern:
            raise TaxonomyError(f"arm {arm_id!r} needs a pattern")
        arms.append(
            Arm(
                id=arm_id,
                pattern=pattern,
                scopes=tuple(scopes),
                description=str(entry["description"]),
                example=str(entry["example"]),
            )
        )

    tax = Taxonomy(
        version=version,
        contributors=tuple(contributors),
        arms=tuple(arms),
        protected_exact=tuple(protected),
    )
    # A pattern that does not compile is a config bug, and the hook must say so
    # loudly rather than pass every push. Building every scope is the check.
    for scope in SCOPES:
        re.compile(build_regex(scope, tax))
    return tax


def _contributor_alternation(contributors: Sequence[str]) -> str:
    if len(contributors) == 1:
        return re.escape(contributors[0])
    return "(" + "|".join(re.escape(handle) for handle in contributors) + ")"


def arm_regex(arm: Arm, tax: Taxonomy) -> str:
    """The arm's pattern with the contributor token resolved."""
    if CONTRIBUTOR_TOKEN not in arm.pattern:
        return arm.pattern
    return arm.pattern.replace(CONTRIBUTOR_TOKEN, _contributor_alternation(tax.contributors))


def _applicable_arms(scope: str, tax: Taxonomy) -> Iterable[Arm]:
    if scope not in SCOPES:
        raise TaxonomyError(f"unknown scope {scope!r}; one of {', '.join(SCOPES)}")
    for arm in tax.arms:
        if not arm.applies_to(scope):
            continue
        if CONTRIBUTOR_TOKEN in arm.pattern and not tax.contributors:
            # No handle registered: the arm admits nothing rather than matching
            # an empty alternation.
            continue
        yield arm


def build_regex(scope: str, tax: Optional[Taxonomy] = None) -> str:
    """One anchored regex for one destination."""
    tax = tax if tax is not None else load()
    alternation = "|".join(arm_regex(arm, tax) for arm in _applicable_arms(scope, tax))
    if not alternation:
        raise TaxonomyError(f"no arm applies to scope {scope!r}")
    return f"^({alternation})$"


def check(name: str, scope: str, tax: Optional[Taxonomy] = None) -> Tuple[bool, str]:
    """Is ``name`` admitted on ``scope``? Returns (ok, one-line reason)."""
    tax = tax if tax is not None else load()
    if scope not in SCOPES:
        raise TaxonomyError(f"unknown scope {scope!r}; one of {', '.join(SCOPES)}")
    if not name:
        return False, "refused: the branch name is empty"
    if any(ch.isspace() or ord(ch) < 32 for ch in name):
        return False, "refused: the branch name carries whitespace or a control character"
    if name.startswith("-"):
        # git will happily create refs/heads/-h. Anything that parses argv --
        # argparse, getopt, a shell builtin -- reads that name as an option, so
        # it is refused here rather than handed on to be misread.
        return (
            False,
            f"refused on {scope}: {name} begins with '-', "
            "which an argument parser reads as an option",
        )
    if name in tax.protected_exact:
        return True, f"admitted: {name} is a protected exact name"

    for arm in _applicable_arms(scope, tax):
        if re.fullmatch(arm_regex(arm, tax), name):
            return True, f"admitted: {name} matches the {arm.id} arm"

    for other in SCOPES:
        if other == scope:
            continue
        for arm in _applicable_arms(other, tax):
            if re.fullmatch(arm_regex(arm, tax), name):
                return (
                    False,
                    f"refused on {scope}: {name} matches the {arm.id} arm, which is {other} only",
                )
    return False, f"refused on {scope}: {name} matches no arm of the taxonomy"


def scope_for_remote(url: str) -> str:
    """``local-forgejo`` for the local forge's own URL, ``github`` otherwise.

    Only an exact host on the forge's own port counts. Everything else -- a
    lookalike host, a URL we cannot read, an scp-style remote -- is GitHub scope,
    which is the stricter of the two, so a misread can only ever refuse a name.
    """
    endpoint = _remote_endpoint(url)
    if endpoint is None:
        return "github"
    host, port = endpoint
    if host in LOCAL_FORGE_HOSTS and port == LOCAL_FORGE_PORT:
        return "local-forgejo"
    return "github"


def _remote_endpoint(url: str) -> Optional[Tuple[str, Optional[int]]]:
    """``(host, port)`` for a remote URL, or None when it cannot be read as one.

    Two shapes reach a pre-push hook, and they differ in whether a ``:`` after
    the host is a port:

    - a URL carries a scheme, so ``scheme://[userinfo@]host[:port]/path`` gives a
      real port;
    - an scp-style remote is ``[userinfo@]host:path`` and has no port at all, so
      ``git@localhost:3000/x`` is the host ``localhost`` with the path
      ``3000/x`` — GitHub scope, not the local forge.

    Anything ambiguous returns None instead of a guess: a backslash in the
    authority (``http://evil\\@localhost:3000/x`` is not the local forge), an
    empty host, a non-numeric port, or empty userinfo before the ``@``. The
    caller turns None into GitHub scope.
    """
    text = (url or "").strip()
    if not text:
        return None
    scheme = _SCHEME_RE.match(text)
    if scheme is not None:
        authority = text[scheme.end() :].split("/", 1)[0]
        if "\\" in authority:
            return None
        userinfo, at, hostport = authority.rpartition("@")
        if at and not userinfo:
            return None
        return _host_port(hostport)

    authority = text.split("/", 1)[0]
    if "\\" in authority:
        return None
    userinfo, at, host = authority.partition(":")[0].rpartition("@")
    if at and not userinfo:
        return None
    host = host.strip().lower()
    if not host:
        return None
    return host, None


def _host_port(text: str) -> Optional[Tuple[str, Optional[int]]]:
    """Split ``host[:port]`` (IPv6 in brackets), or None when it is not one."""
    if text.startswith("["):
        host, bracket, rest = text[1:].partition("]")
        if not bracket or (rest and not rest.startswith(":")):
            return None
        port_text = rest[1:]
    else:
        host, _, port_text = text.partition(":")
    host = host.strip().lower()
    if not host:
        return None
    if not port_text:
        return host, None
    try:
        port = int(port_text)
    except ValueError:
        return None
    return host, port


def _literal_prefix(text: str) -> Tuple[str, str]:
    for index, char in enumerate(text):
        if char in _META:
            return text[:index], text[index:]
    return text, ""


def doc_markers(pattern: str) -> List[str]:
    """The literals a doc row must carry for this arm.

    ``task/[0-9]+-[a-z0-9-]+`` asks for ``task/``; an alternation asks for every
    alternative, so a doc that documents three of four agent prefixes fails.
    """
    prefix, rest = _literal_prefix(pattern)
    if not rest.startswith("("):
        return [prefix]
    end = rest.find(")")
    if end < 0:
        return [prefix]
    tail, _ = _literal_prefix(rest[end + 1 :])
    return [prefix + alternative + tail for alternative in rest[1:end].split("|")]


def arm_doc_markers(arm: Arm, tax: Taxonomy) -> List[str]:
    return doc_markers(arm_regex(arm, tax))


def _table_rows(doc: str) -> List[str]:
    """The taxonomy table's rows: lines shaped ``| pattern | use | example |``.

    Prose is not a row. A page that mentions every prefix in a sentence documents
    nothing a reader can look a name up in, so it does not satisfy the check.
    """
    rows = []
    for line in doc.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = stripped.strip("|").split("|")
        if len(cells) >= 3:
            rows.append(stripped)
    return rows


def render_ruleset(tax: Optional[Taxonomy] = None) -> str:
    """The GitHub ruleset payload, byte-for-byte what the tracked file holds."""
    tax = tax if tax is not None else load()
    payload = {
        "name": _RULESET_NAME,
        "target": "branch",
        "enforcement": "active",
        "conditions": {
            "ref_name": {
                "include": ["~ALL"],
                "exclude": [f"refs/heads/{name}" for name in tax.protected_exact],
            }
        },
        "rules": [
            {
                "type": "branch_name_pattern",
                "parameters": {
                    "operator": "regex",
                    "pattern": build_regex("github", tax),
                    "negate": False,
                    "name": _RULESET_RULE_NAME,
                },
            }
        ],
    }
    return _dump(payload, 0, 0) + "\n"


def _dump(value: object, level: int, head_len: int) -> str:
    """JSON in the style ``prettier`` gives this repo's files.

    Scalars and short scalar lists stay on the line the key opened; containers
    of objects always expand. Matching that style is what lets the tracked
    ruleset be compared to this output as text.
    """
    pad = "  " * level
    inner = "  " * (level + 1)
    if isinstance(value, dict):
        if not value:
            return pad + "{}"
        parts = []
        for key, item in value.items():
            key_text = json.dumps(key)
            rendered = _dump(item, level + 1, len(inner) + len(key_text) + 2)
            head, sep, rest = rendered.partition("\n")
            parts.append(inner + key_text + ": " + head.lstrip(" ") + sep + rest)
        return pad + "{\n" + ",\n".join(parts) + "\n" + pad + "}"
    if isinstance(value, list):
        if not value:
            return pad + "[]"
        if all(not isinstance(item, (dict, list)) for item in value):
            inline = "[" + ", ".join(json.dumps(item) for item in value) + "]"
            if head_len + len(inline) <= DUMP_WIDTH:
                return pad + inline
        rendered_items = [_dump(item, level + 1, len(inner)) for item in value]
        return pad + "[\n" + ",\n".join(rendered_items) + "\n" + pad + "]"
    return pad + json.dumps(value)


def summary(tax: Optional[Taxonomy] = None) -> str:
    """Every admitted pattern on one line, for the hook's refusal message."""
    tax = tax if tax is not None else load()
    parts = list(tax.protected_exact)
    for arm in tax.arms:
        if CONTRIBUTOR_TOKEN in arm.pattern and not tax.contributors:
            continue
        text = arm_regex(arm, tax)
        if not arm.applies_to("github"):
            text += " (" + ", ".join(arm.scopes) + " only)"
        parts.append(text)
    return ", ".join(parts)


def verify(root: Optional[Path] = None, tax: Optional[Taxonomy] = None) -> List[str]:
    """Every disagreement between the source of truth and the files that copy it.

    Two copies exist and both are checked: the generated ruleset payload, and
    the taxonomy tables in ``BRANCHING.md``.
    """
    base = Path(root) if root is not None else repo_root()
    tax = tax if tax is not None else load(base / CONFIG_REL)
    problems: List[str] = []

    ruleset_path = base / RULESET_REL
    expected = render_ruleset(tax)
    try:
        actual = ruleset_path.read_text(encoding="utf-8")
    except OSError as exc:
        problems.append(f"{RULESET_REL} cannot be read: {exc}")
    else:
        if actual != expected:
            problems.append(
                f"{RULESET_REL} is not what render-ruleset produces; "
                "run: python3 scripts/branch_taxonomy.py render-ruleset > "
                f"{RULESET_REL}"
            )

    doc_path = base / DOC_REL
    try:
        doc = doc_path.read_text(encoding="utf-8")
    except OSError as exc:
        problems.append(f"{DOC_REL} cannot be read: {exc}")
        return problems
    if str(CONFIG_REL) not in doc:
        problems.append(f"{DOC_REL} does not name {CONFIG_REL} as the source of truth")
    rows = _table_rows(doc)
    if not rows:
        problems.append(
            f"{DOC_REL} has no taxonomy table: every arm needs a pattern/example row, "
            "and prose that merely names the prefixes is not a row"
        )
        return problems
    for arm in tax.arms:
        missing = [
            marker
            for marker in arm_doc_markers(arm, tax)
            if not any(marker in row for row in rows)
        ]
        if missing:
            problems.append(
                f"{DOC_REL} has no taxonomy table row for arm {arm.id!r}: "
                + ", ".join(f"`{m}`" for m in missing)
            )
    return problems


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="branch_taxonomy.py",
        description="The branch-name taxonomy, its GitHub ruleset and the hook's lookup.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check_parser = sub.add_parser("check", help="judge one branch name")
    check_parser.add_argument(
        "name",
        help="branch name without refs/heads/; pass it after `--` so a name that begins "
        "with '-' is read as a name and not as an option",
    )
    scope_or_remote = check_parser.add_mutually_exclusive_group(required=True)
    scope_or_remote.add_argument("--scope", choices=list(SCOPES))
    scope_or_remote.add_argument("--remote-url", help="derive the scope from the push remote's URL")
    check_parser.add_argument("--config", type=Path, default=None)

    scope_parser = sub.add_parser("scope", help="print the destination a remote URL pushes to")
    scope_parser.add_argument("--remote-url", required=True, help="the push remote's URL")

    render_parser = sub.add_parser("render-ruleset", help="print the GitHub ruleset payload")
    render_parser.add_argument("--config", type=Path, default=None)

    summary_parser = sub.add_parser("summary", help="print every admitted pattern")
    summary_parser.add_argument("--config", type=Path, default=None)

    verify_parser = sub.add_parser(
        "verify", help="fail if a generated copy disagrees with the taxonomy"
    )
    verify_parser.add_argument("--root", type=Path, default=None)
    verify_parser.add_argument("--config", type=Path, default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "check":
            tax = load(args.config)
            scope = args.scope or scope_for_remote(args.remote_url)
            ok, reason = check(args.name, scope, tax)
            print(reason)
            return 0 if ok else 1
        if args.command == "scope":
            print(scope_for_remote(args.remote_url))
            return 0
        if args.command == "render-ruleset":
            sys.stdout.write(render_ruleset(load(args.config)))
            return 0
        if args.command == "summary":
            print(summary(load(args.config)))
            return 0
        if args.command == "verify":
            if args.config is not None:
                tax = load(args.config)
                problems = verify(args.root, tax)
            else:
                problems = verify(args.root)
            for problem in problems:
                print(problem, file=sys.stderr)
            if problems:
                return 1
            print("branch taxonomy: config, ruleset and BRANCHING.md agree")
            return 0
    except TaxonomyError as exc:
        print(f"branch_taxonomy: {exc}", file=sys.stderr)
        return 2
    print(f"branch_taxonomy: unknown command {args.command!r}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
