"""Facts about one repository and this machine, for the objectives that need them.

    forge       how source control is shaped: remotes, branches, hooks, templates, CI, gate
    identity    who the commit history says did the work
    connectors  MCP servers, plugins and skills per harness and level
    secrets     env files and the secret tools installed

Facts, never a recommendation (`secrets` names the mechanism that is installed,
not the one to buy). Nothing here touches the network or reads a credential
value: a remote URL loses its user and password, an MCP command keeps only its
program name, an env file is reported by name and size. Whether a repo is
public is not here, because a URL does not say; the objective asks.
"""

import ipaddress
import json
import re
import shlex
import shutil
import subprocess
import tomllib
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from probes import ANTIGRAVITY_ROOTS

KINDS = ("forge", "identity", "connectors", "secrets")


def facts(repo, only=None, home=None):
    """The fact sections asked for (default: all), keyed by name."""
    wanted = list(only or KINDS)
    unknown = [name for name in wanted if name not in KINDS]
    if unknown:
        raise ValueError(f"unknown fact {unknown[0]!r}; known facts are {', '.join(KINDS)}")
    repo = Path(repo).expanduser().resolve()
    out = {"repo": str(repo), "exists": repo.is_dir()}
    if not out["exists"]:
        return out
    for name in wanted:
        if name == "forge":
            out[name] = forge(repo)
        elif name == "identity":
            out[name] = identity(repo)
        elif name == "connectors":
            out[name] = connectors(repo, home=home)
        else:
            out[name] = secrets(repo)
    return out


def to_json(data):
    return json.dumps(data, indent=2, sort_keys=True)


# --- forge --------------------------------------------------------------------

# Where each forge reads a pull-request template and a CI workflow. Facts about
# the forges, used only to report which of these files exist.
TEMPLATES = (
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/pull_request_template.md",
    ".github/PULL_REQUEST_TEMPLATE",
    ".forgejo/PULL_REQUEST_TEMPLATE.md",
    ".forgejo/pull_request_template.md",
    ".gitea/PULL_REQUEST_TEMPLATE.md",
    ".gitea/pull_request_template.md",
    ".gitlab/merge_request_templates",
    "docs/pull_request_template.md",
    "PULL_REQUEST_TEMPLATE.md",
)
CI = (
    ".github/workflows",
    ".forgejo/workflows",
    ".gitea/workflows",
    ".gitlab-ci.yml",
    ".woodpecker.yml",
    ".woodpecker",
)
CLIS = ("gh", "tea", "fj", "glab", "forgejo")
KNOWN_HOSTS = {
    "github.com": "github.com",
    "gitlab.com": "gitlab.com",
    "codeberg.org": "codeberg.org",
    "bitbucket.org": "bitbucket.org",
}
LOCAL_SUFFIXES = (".local", ".lan", ".home.arpa", ".internal", ".localhost")
SCP_LIKE = re.compile(r"^(?:[^@/]+@)?([^:/]+):(?!//)")
MAKE_TARGET = re.compile(r"^review-gate\s*:", re.MULTILINE)


def _exists(repo, rel):
    """True only when the path exists with exactly this spelling.

    macOS and Windows match names case-insensitively, so `exists()` alone would
    report `PULL_REQUEST_TEMPLATE.md` and `pull_request_template.md` for one file.
    """
    path = Path(repo) / rel
    if not path.exists():
        return False
    try:
        return path.name in {entry.name for entry in path.parent.iterdir()}
    except OSError:
        return False


def _git(repo, *args):
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=20
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def host_of(url):
    """The host a remote URL points at, or "" for a filesystem path."""
    url = (url or "").strip()
    if not url:
        return ""
    if "://" in url:
        parts = urlsplit(url)
        return "" if parts.scheme == "file" else (parts.hostname or "").lower()
    match = SCP_LIKE.match(url)
    if match and not url.startswith(("/", ".", "~")):
        return match.group(1).lower()
    return ""


def _private(host):
    if host in ("localhost",) or host.endswith(LOCAL_SUFFIXES) or "." not in host:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_private or address.is_loopback or address.is_link_local


def where(url):
    """Which kind of place a remote lives. A fact about the URL, not about the forge's software.

    A host on a private address cannot be told apart from a Forgejo, a Gitea or a
    bare SSH box without asking it, so it is reported as `local network` and the
    agent asks what runs there.
    """
    host = host_of(url)
    if not host:
        return "local path"
    if host in KNOWN_HOSTS:
        return KNOWN_HOSTS[host]
    if _private(host):
        return "local network"
    return "other host"


def _redact(url):
    """A URL without credentials. `https://user:token@host/x` must never reach a report."""
    if "://" not in (url or ""):
        return url or ""
    parts = urlsplit(url)
    if not (parts.username or parts.password):
        return url
    netloc = parts.hostname or ""
    if parts.port:
        netloc += f":{parts.port}"
    return parts._replace(netloc=netloc).geturl()


def remotes(repo):
    rows = []
    for name in _git(repo, "remote").splitlines():
        name = name.strip()
        if not name:
            continue
        fetch = _git(repo, "remote", "get-url", name)
        push = _git(repo, "remote", "get-url", "--push", name)
        rows.append(
            {
                "name": name,
                "url": _redact(fetch),
                "push_url": _redact(push) if push and push != fetch else "",
                "where": where(fetch),
                "host": host_of(fetch),
                "visibility": None,
            }
        )
    return rows


def _hooks(repo):
    configured = _git(repo, "config", "--get", "core.hooksPath")
    if configured:
        directory = Path(repo) / configured if not Path(configured).is_absolute() else Path(configured)
    else:
        git_dir = _git(repo, "rev-parse", "--git-path", "hooks")
        directory = (Path(repo) / git_dir) if git_dir and not Path(git_dir).is_absolute() else Path(git_dir or "")
    found = []
    if directory and directory.is_dir():
        found = sorted(
            path.name for path in directory.iterdir()
            if path.is_file() and not path.name.endswith(".sample")
        )
    return {"hooks_path": configured, "hooks": found}


def _review_gate(repo):
    repo = Path(repo)
    target = False
    for name in ("Makefile", "makefile", "GNUmakefile"):
        path = repo / name
        if path.is_file():
            try:
                target = target or bool(MAKE_TARGET.search(path.read_text(encoding="utf-8", errors="replace")))
            except OSError:
                pass
    return {"vendored": (repo / ".digidev" / "gate.py").is_file(), "make_target": target}


def _forge_repo(repo):
    """Everything this module knows about one repository's source control."""
    repo = Path(repo).expanduser().resolve()
    if not repo.is_dir():
        return {"repo": str(repo), "exists": False, "git": False}
    inside = _git(repo, "rev-parse", "--is-inside-work-tree") == "true"
    base = {
        "repo": str(repo),
        "exists": True,
        "git": inside,
        "templates": [rel for rel in TEMPLATES if _exists(repo, rel)],
        "ci": [rel for rel in CI if _exists(repo, rel)],
        "review_gate": _review_gate(repo),
    }
    if not inside:
        base.update({"remotes": [], "branch": "", "default_branch": "", "branches": [], "hooks": {}})
        return base
    head = _git(repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    base.update(
        {
            "remotes": remotes(repo),
            "branch": _git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
            "default_branch": head.split("/", 1)[1] if "/" in head else "",
            "branches": sorted(
                line.strip() for line in _git(repo, "branch", "--format=%(refname:short)").splitlines() if line.strip()
            ),
            "hooks": _hooks(repo),
        }
    )
    return base


def machine():
    """The forge CLIs on PATH. Which is signed in is not checked: that would be a network call."""
    return {"clis": {name: shutil.which(name) for name in CLIS if shutil.which(name)}}


def forge(repo):
    """How this repository's source control is shaped, plus the forge CLIs on PATH."""
    return {**_forge_repo(repo), "machine": machine()}



# --- identity -----------------------------------------------------------------

SEP, REC = "\x1f", "\x1e"
TRAILER = "co-authored-by"
IDENTITY_KEYS = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL")
SETTINGS = (".claude/settings.json", ".claude/settings.local.json")


def _git_out(repo, *args):
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def _config(repo, scope, key):
    out = _git_out(repo, "config", scope, "--get", key)
    return (out or "").strip()


def config(repo):
    """The identity git would use here, and where each value comes from."""
    out = {}
    for scope in ("--local", "--global"):
        out[scope.strip("-")] = {
            "name": _config(repo, scope, "user.name"),
            "email": _config(repo, scope, "user.email"),
            "signing": _config(repo, scope, "commit.gpgsign"),
        }
    return out


def history(repo, limit=200):
    """Authors, committers and co-author trailers over the last `limit` commits."""
    fmt = SEP.join(("%an <%ae>", "%cn <%ce>", "%B")) + REC
    out = _git_out(repo, "log", f"-n{int(limit)}", f"--format={fmt}")
    if out is None:
        return {"commits": 0, "authors": {}, "committers": {}, "co_authors": {}, "with_trailer": 0}
    authors, committers, co_authors = Counter(), Counter(), Counter()
    commits = with_trailer = 0
    for record in out.split(REC):
        if not record.strip():
            continue
        parts = record.strip("\n").split(SEP, 2)
        if len(parts) < 3:
            continue
        author, committer, body = parts
        commits += 1
        authors[author] += 1
        committers[committer] += 1
        found = False
        for line in body.splitlines():
            key, _, value = line.partition(":")
            if key.strip().lower() == TRAILER and value.strip():
                co_authors[value.strip()] += 1
                found = True
        with_trailer += found
    return {
        "commits": commits,
        "authors": dict(authors.most_common()),
        "committers": dict(committers.most_common()),
        "co_authors": dict(co_authors.most_common()),
        "with_trailer": with_trailer,
    }


def harness_overrides(repo):
    """Identity keys a harness sets in the repo's own settings. Values are names, not secrets."""
    rows = []
    for rel in SETTINGS:
        path = Path(repo) / rel
        if not path.is_file():
            continue
        try:
            env = (json.loads(path.read_text(encoding="utf-8")) or {}).get("env") or {}
        except (OSError, ValueError, AttributeError):
            rows.append({"source": rel, "error": "does not parse"})
            continue
        for key in IDENTITY_KEYS:
            if key in env:
                rows.append({"source": rel, "key": key, "value": str(env[key])})
    return rows


def identity(repo, limit=200):
    """Who the commit history says did the work."""
    repo = Path(repo).expanduser().resolve()
    if not repo.is_dir():
        return {"repo": str(repo), "exists": False, "git": False}
    inside = _git_out(repo, "rev-parse", "--is-inside-work-tree")
    if (inside or "").strip() != "true":
        return {"repo": str(repo), "exists": True, "git": False}
    return {
        "repo": str(repo),
        "exists": True,
        "git": True,
        "config": config(repo),
        "history": history(repo, limit),
        "overrides": harness_overrides(repo),
    }



# --- connectors ---------------------------------------------------------------

HARNESSES = ("claude", "cursor", "codex", "opencode", "antigravity", "grok", "agents")

# (harness, relative path, format, kind). Relative to the home directory for
# machine level and to the repository for project level.
MACHINE = (
    ("claude", ".claude.json", "claude-json", "mcp"),
    ("claude", ".claude/settings.json", "claude-settings", "plugin"),
    ("cursor", ".cursor/mcp.json", "mcp-json", "mcp"),
    ("codex", ".codex/config.toml", "codex-toml", "mcp"),
    # Grok's TOML is the same shape: `[mcp_servers.<name>]` in a `config.toml`.
    ("grok", ".grok/config.toml", "codex-toml", "mcp"),
    ("opencode", ".config/opencode/opencode.json", "opencode", "mcp"),
    ("antigravity", ".gemini/config/mcp_config.json", "mcp-json", "mcp"),
)
PROJECT = (
    ("claude", ".mcp.json", "mcp-json", "mcp"),
    ("claude", ".claude/settings.json", "claude-settings", "plugin"),
    ("cursor", ".cursor/mcp.json", "mcp-json", "mcp"),
    ("codex", ".codex/config.toml", "codex-toml", "mcp"),
    ("grok", ".grok/config.toml", "codex-toml", "mcp"),
    ("opencode", "opencode.json", "opencode", "mcp"),
    ("opencode", "opencode.jsonc", "opencode", "mcp"),
    # One row per documented workspace root, so an alias config is not invisible.
    *(("antigravity", f"{root}/mcp_config.json", "mcp-json", "mcp") for root in ANTIGRAVITY_ROOTS),
)
# Directory discovery only: a skill registered in `skills.json`, a rule in
# `rules.json` or a hook in `hooks.json` is not read here. No harness has a rules
# or hooks section in this module, so a registry parser is a cross-harness
# feature rather than one more row; `connectors` says so in its evidence line.
SKILL_DIRS = (
    ("claude", ".claude/skills"),
    ("codex", ".codex/skills"),
    ("grok", ".grok/skills"),
    ("opencode", ".opencode/skills"),
    ("opencode", ".config/opencode/skills"),
    ("agents", ".agents/skills"),
    # `.agents/skills` is the shared directory, and Antigravity reads it too, so
    # the same skill is listed under both its own name and the shared label.
    *(("antigravity", f"{root}/skills") for root in ANTIGRAVITY_ROOTS),
    ("antigravity", ".gemini/config/skills"),
)
# Plugin installs are a directory per plugin, so the directory name is the
# plugin and the manifest only marks it as one.
PLUGIN_DIRS = (
    ("grok", ".grok/plugins"),
    *(("antigravity", f"{root}/plugins") for root in ANTIGRAVITY_ROOTS),
    ("antigravity", ".gemini/config/plugins"),
)
LINE_COMMENT = re.compile(r'^\s*//.*$', re.MULTILINE)


def _load(path, fmt):
    raw = path.read_text(encoding="utf-8")
    if fmt == "codex-toml":
        return tomllib.loads(raw)
    try:
        return json.loads(raw)
    except ValueError:
        if fmt == "opencode":  # opencode accepts JSONC; full-line comments are the common case
            return json.loads(LINE_COMMENT.sub("", raw))
        raise


def _safe_url(url):
    """scheme://host[:port] only. A path or query is where tokens get pasted."""
    parts = urlsplit(str(url))
    if not parts.scheme:
        return ""
    host = parts.hostname or ""
    if parts.port:
        host += f":{parts.port}"
    return f"{parts.scheme}://{host}"


def _program(command):
    """The program's basename and nothing else. Arguments are where tokens get pasted."""
    if isinstance(command, list):
        first = str(command[0]) if command else ""
    else:
        try:
            tokens = shlex.split(str(command or ""))
        except ValueError:
            tokens = str(command or "").split()
        first = tokens[0] if tokens else ""
    name = Path(first).name
    if not name or any(ch.isspace() for ch in name) or "=" in name or "\"" in name or "'" in name:
        return "(redacted)" if name else ""
    return name


def _server(harness, level, source, name, spec):
    spec = spec if isinstance(spec, dict) else {}
    url = spec.get("url") or spec.get("serverUrl") or ""
    command = spec.get("command") or ""
    transport = spec.get("type") or spec.get("transport") or ("http" if url else ("stdio" if command else ""))
    env = spec.get("env") or spec.get("environment") or {}
    headers = spec.get("headers") or spec.get("http_headers") or {}
    return {
        "harness": harness,
        "level": level,
        "kind": "mcp",
        "name": str(name),
        "source": source,
        "transport": str(transport),
        "program": _program(command),
        "url": _safe_url(url) if url else "",
        "env_keys": sorted(str(key) for key in env) if isinstance(env, dict) else [],
        "header_keys": sorted(str(key) for key in headers) if isinstance(headers, dict) else [],
        "enabled": spec.get("enabled", spec.get("disabled") is not True) is not False,
    }


def _plain(harness, level, source, kind, name, enabled=True):
    return {
        "harness": harness, "level": level, "kind": kind, "name": str(name), "source": source,
        "transport": "", "program": "", "url": "", "env_keys": [], "header_keys": [],
        "enabled": bool(enabled),
    }


def _rows(harness, level, source, fmt, data, project=None):
    rows = []
    if not isinstance(data, dict):
        return rows
    if fmt == "claude-json":
        for name, spec in (data.get("mcpServers") or {}).items():
            rows.append(_server(harness, level, source, name, spec))
        # Claude keeps a project's private servers in the home file, keyed by path.
        if project is not None:
            scoped = (data.get("projects") or {}).get(str(project)) or {}
            for name, spec in (scoped.get("mcpServers") or {}).items():
                rows.append(_server(harness, "project (kept in home)", source, name, spec))
    elif fmt == "mcp-json":
        for name, spec in (data.get("mcpServers") or {}).items():
            rows.append(_server(harness, level, source, name, spec))
    elif fmt == "claude-settings":
        for name, enabled in (data.get("enabledPlugins") or {}).items():
            rows.append(_plain(harness, level, source, "plugin", name, enabled))
    elif fmt == "codex-toml":
        for name, spec in (data.get("mcp_servers") or {}).items():
            rows.append(_server(harness, level, source, name, spec))
    elif fmt == "opencode":
        for name, spec in (data.get("mcp") or {}).items():
            rows.append(_server(harness, level, source, name, spec))
        for name in data.get("plugin") or []:
            rows.append(_plain(harness, level, source, "plugin", name))
    return rows


def _skills(base, level):
    rows = []
    for harness, rel in SKILL_DIRS:
        directory = base / rel
        if not directory.is_dir():
            continue
        for skill in sorted(directory.glob("*/SKILL.md")):
            rows.append(_plain(harness, level, str(skill), "skill", skill.parent.name))
    return rows


def _plugins(base, level):
    rows = []
    for harness, rel in PLUGIN_DIRS:
        directory = base / rel
        if not directory.is_dir():
            continue
        for manifest in sorted(directory.glob("*/plugin.json")):
            rows.append(_plain(harness, level, str(manifest), "plugin", manifest.parent.name))
    return rows


def _read(base, table, level, project=None):
    rows, errors, seen = [], [], []
    for harness, rel, fmt, _kind in table:
        path = base / rel
        if not path.is_file():
            continue
        seen.append(harness)
        try:
            data = _load(path, fmt)
        except (OSError, ValueError, tomllib.TOMLDecodeError) as exc:
            errors.append({"source": str(path), "error": f"{type(exc).__name__}: {exc}"[:200]})
            continue
        rows.extend(_rows(harness, level, str(path), fmt, data, project))
    skills = _skills(base, level)
    plugins = _plugins(base, level)
    seen.extend(row["harness"] for row in skills + plugins)
    return rows + plugins + skills, errors, seen


def _matrix(rows, harnesses):
    """Per (kind, name): where it is, and which detected harnesses lack it. A fact, not advice."""
    table = {}
    for row in rows:
        key = (row["kind"], row["name"])
        item = table.setdefault(key, {"kind": row["kind"], "name": row["name"], "harnesses": set(), "levels": set()})
        item["harnesses"].add(row["harness"])
        item["levels"].add(row["level"])
    out = []
    for item in table.values():
        out.append({
            "kind": item["kind"],
            "name": item["name"],
            "harnesses": sorted(item["harnesses"]),
            "levels": sorted(item["levels"]),
            "missing_from": sorted(set(harnesses) - item["harnesses"]),
        })
    return sorted(out, key=lambda row: (row["kind"], row["name"]))


def connectors(repo=None, home=None):
    """Every MCP server, plugin and skill configured on this machine and in this repo."""
    home = Path(home or Path.home()).expanduser()
    repo = Path(repo).expanduser().resolve() if repo else None
    rows, errors, seen = _read(home, MACHINE, "machine", project=repo)
    if repo is not None and repo.is_dir() and repo != home:
        more, more_errors, more_seen = _read(repo, PROJECT, "project")
        rows += more
        errors += more_errors
        seen += more_seen
    harnesses = [name for name in HARNESSES if name in set(seen)]
    # A gap is only reported where it could be closed. An MCP server speaks one
    # protocol every harness reads, so its absence is a gap. A plugin is written
    # for one harness's plugin format and cannot be installed in another, so it
    # never has one. A skill is a gap only in a harness that already keeps skills;
    # `.agents/skills` is a shared directory, not a harness, so it is never "missing".
    with_skills = {row["harness"] for row in rows if row["kind"] == "skill"} - {"agents"}
    tools = {name for name in harnesses if name != "agents"}
    reach = {"mcp": tools, "skill": with_skills, "plugin": set()}
    matrix = [
        {**row, "missing_from": [h for h in row["missing_from"] if h in reach.get(row["kind"], set())]}
        for row in _matrix(rows, harnesses)
    ]
    return {
        "repo": str(repo) if repo else "",
        "home": str(home),
        "harnesses": harnesses,
        "items": sorted(rows, key=lambda row: (row["kind"], row["name"], row["harness"], row["level"])),
        "matrix": matrix,
        "errors": errors,
        "totals": {
            "mcp": sum(1 for row in rows if row["kind"] == "mcp"),
            "plugins": sum(1 for row in rows if row["kind"] == "plugin"),
            "skills": sum(1 for row in rows if row["kind"] == "skill"),
            "machine": sum(1 for row in rows if row["level"] == "machine"),
            "project": sum(1 for row in rows if row["level"] != "machine"),
            "errors": len(errors),
        },
    }



# --- secrets ------------------------------------------------------------------

# CLI -> (label, how an agent obtains a value, what it costs)
MECHANISMS = {
    "op": ("1Password", "`op run -- <cmd>` injects the environment", "needs a subscription and `op` signed in"),
    "bw": ("Bitwarden", "`bw run -- <cmd>`, or `bw get password <item>`", "needs an account and an unlocked session"),
    "security": ("macOS Keychain", "`security find-generic-password -s <service> -w`", "this machine only; does not reach a teammate or CI"),
    "sops": ("sops + age", "`sops -d secrets.enc.yaml`, or `sops exec-env`", "the key is yours to manage; works in CI"),
    "direnv": ("direnv + env files", "`direnv allow`, then the shell exports them", "plaintext at rest unless the file is encrypted"),
    "pass": ("pass", "`pass show <path>`", "GPG key must be present"),
}

ENV_PATTERNS = (".env", ".env.local", ".env.*", "*.env")


def _which(name):
    return shutil.which(name)


def _tracked(repo, path):
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "--error-unmatch", str(path)],
            capture_output=True, text=True, timeout=20,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def env_files(repo):
    """Every env file in the repo root and one level down, with whether git tracks it."""
    repo = Path(repo)
    found, seen = [], set()
    for pattern in ENV_PATTERNS:
        for path in list(repo.glob(pattern)) + list(repo.glob(f"*/{pattern}")):
            if not path.is_file() or path.name.endswith(".example"):
                continue
            if path in seen:
                continue
            seen.add(path)
            found.append({
                "path": path.relative_to(repo).as_posix(),
                "bytes": path.stat().st_size,
                "tracked": _tracked(repo, path),
            })
    return sorted(found, key=lambda row: row["path"])


def installed():
    return {name: _which(name) for name in MECHANISMS if _which(name)}


def recommend(found_clis):
    """The mechanism to suggest, and why. First match wins, most capable first."""
    for name in ("op", "bw", "security", "sops", "direnv", "pass"):
        if name in found_clis:
            label, how, cost = MECHANISMS[name]
            return {"mechanism": name, "label": label, "how": how, "cost": cost}
    return {
        "mechanism": "none",
        "label": "central env files",
        "how": "source `~/.digidev/env/<project>.env` from the shell",
        "cost": "plaintext at rest; only sensible with full-disk encryption and one user",
    }


def secrets(repo):
    """Where this repo's secrets live, and how an agent gets one. Never a value."""
    found_clis = installed()
    return {
        "repo": str(Path(repo).resolve()),
        "env_files": env_files(repo),
        "clis": sorted(found_clis),
        "recommendation": recommend(found_clis),
        "tracked_env": [row["path"] for row in env_files(repo) if row["tracked"]],
    }
