"""Workspace root and config discovery for the maintenance commands.

One rule, shared by compact, update, check and tune: an explicit `--workspace`,
else the nearest ancestor holding `digidev.toml`, else the nearest ancestor
holding the existing workspace marker. The config file is TOML (stdlib
`tomllib`); `workspace.json` is read for compatibility and never written.

Every path in the config is relative to the workspace root, so a config is
portable and no machine path is baked into it.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

TOML_NAME = "digidev.toml"
MARKER_DIR = ".digidev-workspace"
MARKER_FILE = "workspace.json"

DEFAULT_INSTRUCTION_ROOT = "POLICY.md"
DEFAULT_CHANGELOG = "docs/INSTRUCTION-CHANGELOG.md"
DEFAULT_BUDGETS = {"policy": 80, "pages": 120}

# `--budget` names that mean the same number, so a caller is not punished for
# typing `page=90` where the config says `pages`.
BUDGET_ALIASES = {"policy": "policy", "page": "pages", "pages": "pages", "linked": "pages"}


class ConfigError(Exception):
    """The workspace or its config cannot be used. Not a bug: no traceback."""


def _marker_file(directory: Path) -> Path:
    return directory / MARKER_DIR / MARKER_FILE


def find_workspace(start=None):
    """The workspace root above `start`, or None when nothing marks the tree.

    A `digidev.toml` anywhere in the ancestors wins; the older marker is only
    the fallback, so adding a config file never changes which root is found.
    """
    here = Path(start if start is not None else Path.cwd()).expanduser()
    try:
        here = here.resolve()
    except OSError:
        return None
    if here.is_file():
        here = here.parent
    candidates = (here, *here.parents)
    for directory in candidates:
        if (directory / TOML_NAME).is_file():
            return directory
    for directory in candidates:
        if _marker_file(directory).is_file():
            return directory
    return None


def parse_budgets(values):
    """`["policy=60", "pages=90"]` -> `{"policy": 60, "pages": 90}`."""
    parsed = {}
    for item in values or []:
        name, separator, raw = str(item).partition("=")
        name = name.strip().lower()
        if not separator or name not in BUDGET_ALIASES:
            known = ", ".join(sorted(BUDGET_ALIASES))
            raise ConfigError(
                f"--budget wants <name>=<lines>, with name one of: {known}; got {item!r}"
            )
        try:
            number = int(raw.strip())
        except ValueError:
            raise ConfigError(f"--budget {name} needs a whole number, got {raw!r}") from None
        if number < 1:
            raise ConfigError(f"--budget {name} must be at least 1 line, got {number}")
        parsed[BUDGET_ALIASES[name]] = number
    return parsed


def _relative(value, key, root):
    """A config path is relative: an absolute one would not be portable."""
    path = Path(str(value))
    if path.is_absolute() or str(value).startswith("~"):
        raise ConfigError(
            f"{TOML_NAME}: {key} must be a relative path inside {root}, got {value!r}"
        )
    return path


def _budget_table(data, root):
    table = data.get("budgets", {})
    if not isinstance(table, dict):
        raise ConfigError(f"{TOML_NAME}: [budgets] must be a table, got {type(table).__name__}")
    budgets = dict(DEFAULT_BUDGETS)
    for key, value in table.items():
        if key not in DEFAULT_BUDGETS:
            raise ConfigError(
                f"{TOML_NAME}: unknown budget {key!r}; use {', '.join(DEFAULT_BUDGETS)}"
            )
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ConfigError(
                f"{TOML_NAME}: budget {key} must be a whole number of lines, got {value!r}"
            )
        budgets[key] = value
    return budgets


@dataclass
class WorkspaceConfig:
    """The resolved workspace: root, instruction set and the numbers it is held to."""

    root: Path
    source: str
    instruction_root: Path = Path(DEFAULT_INSTRUCTION_ROOT)
    changelog: Path = Path(DEFAULT_CHANGELOG)
    budgets: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_BUDGETS))
    never_compact: list[str] = field(default_factory=list)
    workspace: dict | None = None
    workspace_json: Path | None = None

    def as_dict(self):
        """The `--json` shape: strings for paths, so one object is enough to act on."""
        return {
            "workspace": str(self.root),
            "source": self.source,
            "instruction_root": str(self.instruction_root),
            "changelog": str(self.changelog),
            "budgets": dict(self.budgets),
            "never_compact": list(self.never_compact),
            "workspace_json": str(self.workspace_json) if self.workspace_json else None,
        }


def _load_toml(path):
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: not valid TOML: {exc}") from None
    except OSError as exc:
        raise ConfigError(f"{path}: cannot be read: {exc}") from None


def _load_marker(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path}: not valid JSON: {exc}") from None
    except OSError as exc:
        raise ConfigError(f"{path}: cannot be read: {exc}") from None


def load(workspace=None, start=None, budgets=None):
    """Resolve the workspace and its config.

    A missing config is refused rather than guessed: the caller is told the
    exact file to create.
    """
    if workspace is not None:
        root = Path(workspace).expanduser()
        if not root.is_dir():
            raise ConfigError(f"--workspace is not a directory: {root}")
        root = root.resolve()
    else:
        found = find_workspace(start)
        if found is None:
            here = Path(start if start is not None else Path.cwd()).resolve()
            raise ConfigError(
                f"no {TOML_NAME} found above {here}. Create {here / TOML_NAME} "
                f"with at least:\n  [budgets]\n  policy = 80\n  pages = 120"
            )
        root = found

    toml_path = root / TOML_NAME
    marker_path = _marker_file(root)
    if not toml_path.is_file() and not marker_path.is_file():
        raise ConfigError(
            f"no {TOML_NAME} in {root}. Create {toml_path} with at least:\n"
            f"  [budgets]\n  policy = 80\n  pages = 120\n"
            f"(a {MARKER_DIR}/{MARKER_FILE} marker is also accepted for compatibility)"
        )

    data = _load_toml(toml_path) if toml_path.is_file() else {}
    if not isinstance(data, dict):
        raise ConfigError(f"{toml_path}: the top level must be a table")

    instruction_root = _relative(
        data.get("instruction_root", DEFAULT_INSTRUCTION_ROOT), "instruction_root", root
    )
    changelog = _relative(data.get("changelog", DEFAULT_CHANGELOG), "changelog", root)

    never_compact = data.get("never_compact", [])
    if not isinstance(never_compact, list) or not all(
        isinstance(item, str) for item in never_compact
    ):
        raise ConfigError(f"{toml_path}: never_compact must be a list of relative paths")

    merged = _budget_table(data, root)
    merged.update(parse_budgets(budgets))

    workspace_data = _load_marker(marker_path) if marker_path.is_file() else None
    return WorkspaceConfig(
        root=root,
        source=TOML_NAME if toml_path.is_file() else MARKER_FILE,
        instruction_root=instruction_root,
        changelog=changelog,
        budgets=merged,
        never_compact=list(never_compact),
        workspace=workspace_data,
        workspace_json=marker_path.resolve() if marker_path.is_file() else None,
    )
