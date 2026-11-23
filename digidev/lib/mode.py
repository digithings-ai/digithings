"""Workspace mode: one intent value in one state file.

The mode is an intent that other tools read. Only `digidev mode set` writes
the state file (no environment value override, so there is no second writer).
Reads never create the file: a missing file means the default mode.

Contract: PM dashboard spec, section 5.8 (workspace-mode contract).
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

MODES = ("auto", "full", "maintenance", "cheap", "travel")
DEFAULT_MODE = "auto"
SOURCE_FILE = "file"
SOURCE_DEFAULT = "default"
_FIELDS = ("mode", "updatedAt", "updatedBy", "source")

logger = logging.getLogger("digidev.mode")

# Unknown modes already logged by `effective_mode`, so each is reported once.
_warned_modes: set[str] = set()

# Seam for automations. Each hook is called with the new ModeState after a
# successful `set`, outside the lock. Empty by default. The PM-pass re-apply
# (spec sections 5.8 and 6.3) registers here in a later leaf, and that leaf adds
# the mapping of a failed re-apply to exit 6.
AFTER_SET_HOOKS: list = []


class ModeError(Exception):
    """Base error. `exit_code` and `kind` follow the `digidev mode` contract."""

    exit_code = 1
    kind = "error"


class ModeValidationError(ModeError):
    """Invalid mode name or invalid state file."""

    exit_code = 4
    kind = "validation"


class ModeLockError(ModeError):
    """Another writer holds the state lock."""

    exit_code = 3
    kind = "lock"


class ModeIOError(ModeError):
    """The state file or its directory could not be read or written."""

    exit_code = 5
    kind = "io"


class AfterSetError(ModeError):
    """A post-write hook failed (for example the pm-pass re-apply). Exit 6."""

    exit_code = 6
    kind = "host"


@dataclass(frozen=True)
class ModeState:
    mode: str
    updated_at: str | None
    updated_by: str | None
    source: str

    def to_doc(self):
        return {
            "mode": self.mode,
            "updatedAt": self.updated_at,
            "updatedBy": self.updated_by,
            "source": self.source,
        }


def _default_state():
    return ModeState(DEFAULT_MODE, None, None, SOURCE_DEFAULT)


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def mode_path(path=None):
    """State file: explicit path, then $DIGIDEV_MODE_FILE, then ~/.digidev/mode.json."""
    if path is not None:
        return Path(path).expanduser()
    env = os.environ.get("DIGIDEV_MODE_FILE")
    if env:
        return Path(env).expanduser()
    return Path(os.path.expanduser("~/.digidev/mode.json"))


def default_actor(actor=None):
    return actor or os.environ.get("DIGIDEV_ACTOR") or "unknown"


def _parse(data, *, strict):
    """Validate a decoded state document. Nothing is coerced.

    `strict` rejects a mode name outside MODES. The consumer view turns off
    that check so it can treat a future mode name as the default.
    """
    if not isinstance(data, dict):
        raise ModeValidationError("mode file must hold a JSON object")
    missing = [key for key in _FIELDS if key not in data]
    if missing:
        raise ModeValidationError(f"missing field(s): {', '.join(missing)}")
    for key in _FIELDS:
        if not isinstance(data[key], str):
            raise ModeValidationError(f"{key} must be a string")
    if data["source"] != SOURCE_FILE:
        raise ModeValidationError(f"source must be {SOURCE_FILE!r}, got {data['source']!r}")
    if strict and data["mode"] not in MODES:
        raise ModeValidationError(f"unknown mode {data['mode']!r}")
    return ModeState(data["mode"], data["updatedAt"], data["updatedBy"], data["source"])


def _read(path, *, strict):
    try:
        if not path.exists():
            return _default_state()
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ModeValidationError(f"mode file is not UTF-8: {exc}") from exc
    except OSError as exc:
        raise ModeIOError(str(exc)) from exc
    if not raw.strip():
        raise ModeValidationError("empty mode file")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ModeValidationError(f"unreadable JSON: {exc}") from exc
    return _parse(data, strict=strict)


def read_mode(path=None):
    """Return the stored mode. Invalid state raises ModeValidationError (exit 4)."""
    return _read(mode_path(path), strict=True)


def effective_mode(path=None):
    """Mode for a consumer to act on. An unknown future mode becomes the default.

    The unknown name is logged once per process. Invalid state still raises.
    """
    state = _read(mode_path(path), strict=False)
    if state.mode in MODES:
        return state.mode
    if state.mode not in _warned_modes:
        _warned_modes.add(state.mode)
        logger.warning("unknown workspace mode %r; treating it as %r", state.mode, DEFAULT_MODE)
    return DEFAULT_MODE


@contextmanager
def _locked(path):
    lock = path.parent / f"{path.name}.lock"
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as exc:
        raise ModeIOError(str(exc)) from exc
    handle = os.fdopen(fd, "w")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.close()
        raise ModeLockError("workspace mode is locked by another writer") from exc
    except OSError as exc:
        handle.close()
        raise ModeIOError(str(exc)) from exc
    try:
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _atomic_write(path, doc):
    """Temp file, fsync, then rename. Same pattern as pm._atomic_write."""
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def write_mode(name, *, actor=None, path=None):
    """Store `name` as the workspace mode and return the new state."""
    if name not in MODES:
        raise ModeValidationError(f"unknown mode {name!r}; expected one of {', '.join(MODES)}")
    target = mode_path(path)
    state = ModeState(name, _now(), default_actor(actor), SOURCE_FILE)
    with _locked(target):
        try:
            _atomic_write(target, state.to_doc())
        except OSError as exc:
            raise ModeIOError(str(exc)) from exc
    for hook in AFTER_SET_HOOKS:
        hook(state)
    return state


# --- CLI ---------------------------------------------------------------------


def _report(exc, as_json):
    if as_json:
        print(json.dumps({"error": exc.kind, "detail": str(exc)}, sort_keys=True))
    else:
        print(f"error: {exc}", file=sys.stderr)
    return exc.exit_code


def _print_state(state, as_json):
    if as_json:
        print(json.dumps(state.to_doc(), indent=2, sort_keys=True))
    else:
        print(
            f"{state.mode}  source={state.source}  "
            f"updatedAt={state.updated_at or '-'}  updatedBy={state.updated_by or '-'}"
        )


def cmd_mode_get(args):
    try:
        state = read_mode()
    except ModeError as exc:
        return _report(exc, args.json)
    _print_state(state, args.json)
    return 0


def cmd_mode_set(args):
    try:
        state = write_mode(args.name, actor=args.by)
    except ModeError as exc:
        return _report(exc, args.json)
    _print_state(state, args.json)
    return 0


def add_subcommands(subparsers):
    p = subparsers.add_parser("get", help="print the workspace mode; changes nothing")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_mode_get)

    p = subparsers.add_parser("set", help="set the workspace mode (the only writer)")
    p.add_argument("name", metavar="MODE", help=f"one of: {', '.join(MODES)}")
    p.add_argument(
        "--by",
        default=None,
        metavar="ACTOR",
        help="who set it (default: $DIGIDEV_ACTOR, else 'unknown')",
    )
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_mode_set)
