"""Nine health probes. They report facts, never verdicts.

A probe answers one question: "is this thing here, and is it the shape we said
it would be?" It does not answer "is this repository good". That judgement needs
context no probe has — what the developer is working on, what they decided to
accept, what the file is for — so it belongs to the agent reading the findings,
not to the code producing them.

Every finding is a plain dict with four keys: `probe`, `severity`, `message`,
`path`. Nothing here exits, prints or decides. A caller that wants an exit code
decides what a severity is worth; the same findings serve `verify` and `report`.

These are the probes salvaged from the old kit's doctor (decision 1). Three of
its checks are deliberately not here:

  - "gate is theatre" inspected a generated make target. The new kit does not
    generate one; the gate is copied into the repo and run directly.
  - rule drift compared a `.claude` rule against its `.cursor` twin. The new
    reference design writes each rule once, so there is nothing to drift.
  - kit-version drift compared a receipt against the running kit, which is a
    fact about an installation, not about the repository.
"""

import json
import re
import subprocess
from pathlib import Path

HIGH, MEDIUM, LOW = "high", "medium", "low"

SECRET_KEY = re.compile(
    r"(token|secret|password|passwd|api[_-]?key|credential|private[_-]?key)",
    re.IGNORECASE,
)

# Codex truncates its project document at this size without erroring, Grok
# truncates each rules file at a character count with only a warning, and Google
# Antigravity truncates a rule file at a byte count on a line boundary. Grok's
# is the smaller character count, so it binds first; the byte cap catches the
# multibyte file a character count cannot.
CODEX_MAX_BYTES = 32 * 1024
GROK_MAX_CHARS = 10_000
ANTIGRAVITY_MAX_BYTES = 24_000
HUB_MAX_LINES = 150

# Google Antigravity reads a customization root under any of four documented
# spellings, so every table that names one names all four.
ANTIGRAVITY_ROOTS = (".agents", ".agent", "_agents", "_agent")

RULE_DIRS = (
    (".claude/rules/*.md", "paths"),
    (".cursor/rules/*.mdc", "globs"),
    *((f"{root}/rules/*.md", "trigger") for root in ANTIGRAVITY_ROOTS),
)
PIN_ROOTS = (
    "docs/agents", ".claude/agents", ".claude/rules", ".opencode/agent", ".cursor/rules",
    *(_dir for root in ANTIGRAVITY_ROOTS for _dir in (f"{root}/rules", f"{root}/agents")),
)
PIN_ROOT_FILES = ("CLAUDE.md", "AGENTS.md", "GEMINI.md")


def fact(probe, severity, message, path=""):
    return {"probe": probe, "severity": severity, "message": message, "path": str(path)}


def _read(path):
    """Text of a file, or "" if it cannot be read. A probe never crashes on a bad file."""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    meta = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return meta
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return {}


def gated(repo):
    """A rule with no gate loads on every message, in every session, forever."""
    out = []
    for pattern, gate in RULE_DIRS:
        for path in sorted(Path(repo).glob(pattern)):
            meta = _frontmatter(_read(path))
            if gate not in meta:
                out.append(fact("gated", HIGH, f"rule has no {gate} gate, so it always loads", path))
            elif gate == "trigger" and meta.get("trigger", "").strip().lower() == "always_on":
                out.append(fact("gated", HIGH, "rule sets trigger: always_on, so it always loads", path))
            elif meta.get("alwaysApply", "").lower() == "true":
                out.append(fact("gated", HIGH, "rule sets alwaysApply: true, so it always loads", path))
    return out


def budget(repo):
    """A hub too long to read is a hub that gets truncated, silently."""
    out = []
    hub = Path(repo) / "AGENTS.md"
    if not hub.is_file():
        return out
    text = _read(hub)
    lines = len(text.splitlines())
    size = len(text.encode("utf-8"))
    if lines > HUB_MAX_LINES:
        out.append(
            fact("budget", MEDIUM, f"AGENTS.md is {lines} lines; target is under {HUB_MAX_LINES}", hub)
        )
    if size > GROK_MAX_CHARS:
        out.append(
            fact(
                "budget",
                HIGH,
                f"AGENTS.md is {size} bytes; Grok truncates at {GROK_MAX_CHARS} characters "
                f"and Codex at {CODEX_MAX_BYTES} bytes",
                hub,
            )
        )
    elif size > CODEX_MAX_BYTES:
        out.append(
            fact(
                "budget",
                HIGH,
                f"AGENTS.md is {size} bytes; Codex truncates at {CODEX_MAX_BYTES} without an error",
                hub,
            )
        )
    return out


def stale(repo):
    """A pointer to a file that does not exist is worse than no pointer: it costs a read."""
    out = []
    hub = Path(repo) / "AGENTS.md"
    if not hub.is_file():
        return out
    for match in re.finditer(r"`(docs/agents/[^`]+\.md)`", _read(hub)):
        rel = match.group(1)
        if not (Path(repo) / rel).is_file():
            out.append(fact("stale", HIGH, f"AGENTS.md points at {rel}, which does not exist", hub))
    return out


def pins(repo):
    """A pinned model id is a dependency on today's catalogue."""
    out = []
    targets = [
        path
        for root in PIN_ROOTS
        for path in sorted((Path(repo) / root).glob("*"))
        if path.is_file()
    ]
    # The root instruction files are targets too: a model pinned in CLAUDE.md is
    # exactly what this probe exists to catch, and it is not inside any bundle dir.
    targets += [Path(repo) / name for name in PIN_ROOT_FILES]
    for path in targets:
        if not path.is_file():
            continue
        for number, line in enumerate(_read(path).splitlines(), 1):
            if line.startswith("model:") and "inherit" not in line:
                out.append(
                    fact("pins", HIGH, f"model pinned on line {number}; seats take a tier", path)
                )
    return out


_URL_USERINFO = re.compile(r"://[^\s/@:]+:[^\s/@]+@")
_NPM_AUTH = re.compile(r"_auth(Token)?\b")


def _secret_lines(text):
    """`(line number, key)` for each `key: value` or `key=value` holding a literal secret."""
    out = []
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip().removeprefix("export ").strip()
        if stripped.startswith("#"):
            continue
        # `.npmrc` registry auth looks like `//registry…/:_authToken=…` — not a comment.
        npm_auth = _NPM_AUTH.search(stripped)
        if stripped.startswith("//") and not npm_auth:
            continue
        eq, colon = stripped.find("="), stripped.find(":")
        # Prefer `=` for npm auth lines; otherwise the first `:` is the registry host separator.
        if npm_auth and eq > 0:
            cut = eq
        else:
            cut = min((i for i in (colon, eq) if i > 0), default=-1)
        if cut < 0:
            continue
        key, value = stripped[:cut], stripped[cut + 1:].strip().strip("\"',")
        if SECRET_KEY.search(key) and value and not value.startswith(("env:", "${", "$")):
            out.append((number, key.strip().strip("\"")))
    return out


def _json_auth_secret(text):
    """Why a JSON blob's Authorization / headers look like a credential, or ""."""
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return ""

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, str) and key.casefold() == "authorization":
                    if "Bearer " in value or "ghp_" in value or "sk-" in value:
                        return "Authorization holds a credential"
                if key.casefold() == "headers" and isinstance(value, dict):
                    for header, header_value in value.items():
                        if not isinstance(header_value, str):
                            continue
                        if "Bearer " in header_value or "ghp_" in header_value or "sk-" in header_value:
                            return f"headers.{header} holds a credential"
                found = walk(value)
                if found:
                    return found
        elif isinstance(node, list):
            for item in node:
                found = walk(item)
                if found:
                    return found
        return ""

    return walk(data)


def secrets(repo):
    """A literal credential in a committed profile is a credential in git history."""
    profile = Path(repo) / ".digidev" / "profile.yml"
    if not profile.is_file():
        return []
    return [
        fact("secrets", HIGH, f"line {number}: {key} holds a literal secret in a committed file", profile)
        for number, key in _secret_lines(_read(profile))
    ]


def _mcp_problems(text):
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return [f".mcp.json does not parse: {exc}"]
    if not isinstance(data, dict):
        return [".mcp.json is not an object"]
    servers = data.get("mcpServers") or {}
    if not isinstance(servers, dict):
        return [".mcp.json has a mcpServers that is not an object"]
    out = []
    for name, server in servers.items():
        if not isinstance(server, dict):
            continue
        for key, value in (server.get("env") or {}).items():
            if SECRET_KEY.search(str(key)) and not str(value).startswith(("${", "env:")):
                out.append(f"server {name!r} embeds {key} instead of referencing it")
    return out


def mcp(repo):
    """A server that embeds a credential makes the config a secret, in a file meant to be shared."""
    path = Path(repo) / ".mcp.json"
    if not path.is_file():
        return []
    return [fact("mcp", HIGH, problem, path) for problem in _mcp_problems(_read(path))]


CONFIG_SUFFIXES = (
    ".yml", ".yaml", ".json", ".toml", ".ini", ".cfg", ".conf", ".env", ".properties",
    ".npmrc", ".sh",
)


def credential(path, data):
    """Why these bytes must not be mirrored into ~/.digidev, or "" if they may be.

    The secrets and MCP probes, run on bytes instead of a repo. Prose is not
    scanned: a hub that says "never paste a token: use the vault" is not a token.
    """
    text = data.decode("utf-8", "replace") if isinstance(data, bytes) else str(data)
    name = Path(path).name
    if "BEGIN " in text and "PRIVATE KEY" in text:
        return "secrets: PEM private key"
    if _URL_USERINFO.search(text):
        return "secrets: URL with embedded userinfo credentials"
    if name == ".mcp.json" or '"mcpServers"' in text:
        problems = [p for p in _mcp_problems(text) if "embeds" in p]
        if problems:
            return f"mcp: {problems[0]}"
    auth = _json_auth_secret(text) if name.endswith(".json") or text.lstrip().startswith("{") else ""
    if auth:
        return f"secrets: {auth}"
    if name.startswith(".env") or name == ".npmrc" or name.endswith(CONFIG_SUFFIXES):
        found = _secret_lines(text)
        if found:
            return f"secrets: line {found[0][0]}: {found[0][1]} holds a literal secret"
    return ""


MAKE_SPAN = re.compile(r"`make\s+([A-Za-z0-9_.*\-]+)[^`]*`")
MAKEFILES = ("Makefile", "makefile", "GNUmakefile")


def _make_targets(repo):
    """Targets defined in the root Makefile and any `.mk` file beside or under it, one level deep."""
    repo = Path(repo)
    files = [repo / name for name in MAKEFILES] + sorted(repo.glob("*.mk")) + sorted(repo.glob("*/*.mk"))
    targets = set()
    present = False
    for path in files:
        if not path.is_file():
            continue
        present = present or path.name in MAKEFILES
        for line in _read(path).splitlines():
            if line[:1] in (" ", "\t", "#") or ":" not in line or "=" in line.split(":", 1)[0]:
                continue
            if line.split(":", 1)[1].startswith(("=", ":=")):  # `X := y` is a variable
                continue
            head = line.split(":", 1)[0]
            targets.update(name for name in head.split() if not name.startswith("."))
    return present, targets


def commands(repo):
    """A hub that names `make X` when no Makefile defines X sends every session into an error."""
    out = []
    hub = Path(repo) / "AGENTS.md"
    if not hub.is_file():
        return out
    named = sorted(set(MAKE_SPAN.findall(_read(hub))))
    if not named:
        return out
    present, targets = _make_targets(repo)
    for target in named:
        if "*" in target:
            continue  # `make deploy-*` names a family, not one target
        if not present:
            out.append(fact("commands", HIGH, f"AGENTS.md names `make {target}` and there is no Makefile", hub))
        elif target not in targets:
            out.append(fact("commands", HIGH, f"AGENTS.md names `make {target}`; no Makefile defines it", hub))
    return out


def headings(repo):
    """Two top-level headings in one hub is two documents glued together, usually by an append."""
    hub = Path(repo) / "AGENTS.md"
    if not hub.is_file():
        return []
    fenced, titles = False, []
    for number, line in enumerate(_read(hub).splitlines(), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("# "):
            titles.append(number)
    if len(titles) < 2:
        return []
    lines = ", ".join(str(n) for n in titles)
    return [fact("headings", MEDIUM, f"AGENTS.md has {len(titles)} top-level headings (lines {lines})", hub)]


# Directories an agent should never edit. Vendored code is someone else's source,
# so it is off limits whether or not git tracks it (a Go `vendor/` is tracked).
# Generated output is only flagged when git ignores it: a tracked `build/` is
# usually source that happens to have a build-ish name.
VENDORED = ("node_modules", "vendor", "third_party", "bower_components", ".venv", "venv")
GENERATED = ("dist", "build", "out", "target", "coverage", ".next", ".nuxt", ".turbo", ".svelte-kit",
             "__generated__", "generated")
UNTOUCHABLE_DEPTH = 3
_SKIP = {".git", ".agent-tmp", ".digidev", ".worktrees"}
UNTOUCHABLE_LISTED = 6


def _ignored(repo, rels):
    """The subset of `rels` git ignores. Empty when git cannot answer."""
    if not rels or not (Path(repo) / ".git").exists():
        return set()
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "check-ignore", "--stdin"],
            input="\n".join(rels) + "\n",
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    return {line.strip().rstrip("/") for line in result.stdout.splitlines() if line.strip()}


def _candidates(repo):
    """Vendored and generated directories near the top of the tree, not inside each other."""
    root = Path(repo)
    found, level = [], [root]
    for _depth in range(UNTOUCHABLE_DEPTH):
        nxt = []
        for directory in level:
            try:
                children = sorted(child for child in directory.iterdir() if child.is_dir() and not child.is_symlink())
            except OSError:
                continue
            for child in children:
                # A nested checkout is another tree with its own hub, not this repo's output.
                if child.name in _SKIP or (child / ".git").exists():
                    continue
                if child.name in VENDORED or child.name in GENERATED:
                    found.append(child.relative_to(root).as_posix())
                else:
                    nxt.append(child)
        level = nxt
    return found


def untouchable(repo):
    """A vendored or generated directory the hub never names is one an agent will edit.

    The cold read asks "what must not be touched?", and a hub with no answer gets
    the question wrong in every repo with a `node_modules`. Named means the path or
    the bare name appears in `AGENTS.md` with a trailing slash or in backticks, so
    `out` is not named by the word "without".
    """
    hub = Path(repo) / "AGENTS.md"
    if not hub.is_file():
        return []
    text = _read(hub)
    candidates = _candidates(repo)
    ignored = _ignored(repo, [rel for rel in candidates if rel.rsplit("/", 1)[-1] in GENERATED])
    unnamed = []
    for rel in candidates:
        name = rel.rsplit("/", 1)[-1]
        if name in GENERATED and name not in VENDORED and rel not in ignored:
            continue
        if any(form in text for form in (f"{rel}/", f"`{rel}`", f"{name}/", f"`{name}`")):
            continue
        unnamed.append(rel)
    if not unnamed:
        return []
    listed = ", ".join(f"{rel}/" for rel in unnamed[:UNTOUCHABLE_LISTED])
    if len(unnamed) > UNTOUCHABLE_LISTED:
        names = sorted({rel.rsplit("/", 1)[-1] for rel in unnamed})
        listed += f" and {len(unnamed) - UNTOUCHABLE_LISTED} more (names: {', '.join(names)})"
    return [
        fact(
            "untouchable",
            MEDIUM,
            f"AGENTS.md does not name {len(unnamed)} vendored or generated path(s): {listed}; "
            "put them under 'Do not touch'",
            hub,
        )
    ]


PROBES = (
    ("gated", gated),
    ("commands", commands),
    ("headings", headings),
    ("budget", budget),
    ("stale", stale),
    ("pins", pins),
    ("secrets", secrets),
    ("mcp", mcp),
    ("untouchable", untouchable),
)


def run(repo):
    """Every finding from every probe, in a stable order. Still not a verdict."""
    findings = []
    for _name, probe in PROBES:
        findings.extend(probe(repo))
    return findings
