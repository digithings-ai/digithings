"""Toolchain pin verification (R0 export, leaf 4).

An export is reproducible only when the tools that produced it are identified
exactly. This module is the verifier half of that claim:

* ``verify_toolchain`` resolves each tool the lock names on a platform,
  hashes the executable, reads its version and refuses any difference from
  the pin (exit 1), or any tool or platform the host cannot supply (exit 2).
* ``Toolchain`` is what the contract records: per-tool name, version and
  executable digest, plus the builder identity — ``{"kind": "host"}`` when no
  builder image is pinned, or the ``sha256:`` digest when one is.
* ``load_lock`` reads the committed ``config/r0-export-toolchain.json``.

A builder reference that is a tag (``python:3.12``) is refused because it can
move; only a ``sha256:`` digest is immutable enough to record. There is one
open decision carried into the PR: whether the validator trust policy accepts
``{"kind": "host"}``. This module records the fact and leaves the policy to
R5.

Stdlib only. Nothing here runs a build or reaches the network.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform as _platform
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ERROR_CODES = frozenset(
    {
        "toolchain_invalid",
        "unsupported_platform",
        "missing_tool",
        "version_mismatch",
        "digest_mismatch",
        "builder_not_pinned",
    }
)

_VERSION_FLAG = "--version"
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_TOKEN_PUNCTUATION = " ,;()[]{}"


class ToolchainError(Exception):
    """A toolchain could not be verified.

    ``code`` is one of ``ERROR_CODES`` and ``exit_code`` is the process status
    the caller must use: 1 for a proven mismatch, 2 when the evidence could not
    be produced.
    """

    code: str
    exit_code: int

    def __init__(self, code: str, exit_code: int) -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"unknown toolchain error code: {code!r}")
        if exit_code not in (1, 2):
            raise ValueError(f"unknown toolchain exit code: {exit_code!r}")
        self.code = code
        self.exit_code = exit_code
        super().__init__(code)


@dataclass(frozen=True)
class ToolIdentity:
    """One verified tool: what it is, what version it reported, its digest."""

    name: str
    version: str
    sha256: str
    path: str

    def as_json(self) -> dict[str, str]:
        return {
            "name": self.name,
            "version": self.version,
            "sha256": self.sha256,
            "path": self.path,
        }


@dataclass(frozen=True)
class Toolchain:
    """Every verified tool on one platform, plus the builder identity."""

    platform: str
    tools: tuple[ToolIdentity, ...]
    builder: Mapping[str, str]

    def tool(self, name: str) -> ToolIdentity:
        for tool in self.tools:
            if tool.name == name:
                return tool
        raise KeyError(name)

    def as_json(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "tools": [tool.as_json() for tool in self.tools],
            "builder": dict(self.builder),
        }


def current_platform() -> str:
    """The lock's key for this host, e.g. ``darwin-arm64`` or ``linux-x86_64``."""
    machine = _platform.machine().lower() or "unknown"
    return f"{sys.platform}-{machine}"


def load_lock(path: str | Path) -> dict[str, Any]:
    """Read and shape-check the committed toolchain lock."""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("platforms"), dict):
        raise ToolchainError("toolchain_invalid", 2)
    return document


def _digest_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _reported_version(text: str) -> set[str]:
    """Version tokens, with a leading ``v`` accepted either way.

    ``node`` prints ``v26.10.0`` while the pin is ``26.10.0``; both name the
    same release, so the comparison normalises the prefix rather than the pin.
    """
    tokens: set[str] = set()
    for raw in text.split():
        token = raw.strip(_TOKEN_PUNCTUATION)
        if not token:
            continue
        tokens.add(token)
        if token[:1] in {"v", "V"} and token[1:2].isdigit():
            tokens.add(token[1:])
    return tokens


def verify_toolchain(
    lock: Mapping[str, Any],
    *,
    platform: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    env: Mapping[str, str] | None = None,
) -> Toolchain:
    """Verify every pinned tool on ``platform`` and return what was seen.

    Raises :class:`ToolchainError`: ``unsupported_platform`` or
    ``missing_tool`` with exit 2 when the evidence cannot be produced;
    ``version_mismatch``, ``digest_mismatch`` or ``builder_not_pinned`` with
    exit 1 when the evidence disagrees with the pin.
    """
    key = platform or current_platform()
    platforms = lock.get("platforms")
    if not isinstance(platforms, Mapping):
        raise ToolchainError("toolchain_invalid", 2)
    entry = platforms.get(key)
    if not isinstance(entry, Mapping):
        raise ToolchainError("unsupported_platform", 2)
    pinned = entry.get("tools")
    if not isinstance(pinned, Mapping) or not pinned:
        raise ToolchainError("toolchain_invalid", 2)

    verified: list[ToolIdentity] = []
    for name in sorted(pinned):
        pin = pinned[name]
        if not isinstance(pin, Mapping):
            raise ToolchainError("toolchain_invalid", 2)
        expected_version = str(pin.get("version", ""))
        expected_digest = str(pin.get("sha256", ""))
        if not expected_version or not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
            raise ToolchainError("toolchain_invalid", 2)

        resolved = which(name)
        if not resolved:
            raise ToolchainError("missing_tool", 2)
        executable = Path(resolved).resolve()
        if not executable.is_file() or not os.access(executable, os.X_OK):
            raise ToolchainError("missing_tool", 2)

        seen_digest = _digest_of(executable)
        if seen_digest != expected_digest:
            raise ToolchainError("digest_mismatch", 1)

        completed = run(
            [str(executable), _VERSION_FLAG],
            capture_output=True,
            text=True,
            env=None if env is None else dict(env),
            check=False,
        )
        output = f"{completed.stdout or ''}\n{completed.stderr or ''}"
        if completed.returncode != 0 or expected_version not in _reported_version(output):
            raise ToolchainError("version_mismatch", 1)

        verified.append(
            ToolIdentity(
                name=name,
                version=expected_version,
                sha256=seen_digest,
                path=str(executable),
            )
        )

    return Toolchain(
        platform=key,
        tools=tuple(verified),
        builder=_verify_builder(entry.get("builder"), env),
    )


BUILDER_ENV = "R0_EXPORT_BUILDER_IMAGE_DIGEST"


def _verify_builder(builder: object, env: Mapping[str, str] | None = None) -> Mapping[str, str]:
    """Resolve the builder identity.

    ``R0_EXPORT_BUILDER_IMAGE_DIGEST`` wins when it is set: a ``sha256:``
    digest is recorded, anything else is refused because a tag can move. When
    the lock has no builder and the environment sets nothing, the export is
    recorded as ``{"kind": "host"}`` — the open decision the leaf carries into
    the PR is whether R5's validator accepts that.
    """
    from_env = (env or {}).get(BUILDER_ENV)
    if from_env:
        if _DIGEST.fullmatch(from_env):
            return {"kind": "image", "ref": from_env}
        raise ToolchainError("builder_not_pinned", 1)
    if builder is None:
        return {"kind": "host"}
    if not isinstance(builder, Mapping):
        raise ToolchainError("toolchain_invalid", 2)
    kind = str(builder.get("kind", ""))
    if kind == "host":
        return {"kind": "host"}
    reference = str(builder.get("ref", ""))
    if kind == "image" and _DIGEST.fullmatch(reference):
        return {"kind": "image", "ref": reference}
    raise ToolchainError("builder_not_pinned", 1)


def python_backend_pins(lock: Mapping[str, Any]) -> Mapping[str, str]:
    """The build-backend pins the contract records (setuptools, wheel)."""
    backends = lock.get("python_backends")
    if not isinstance(backends, Mapping):
        raise ToolchainError("toolchain_invalid", 2)
    return {str(name): str(version) for name, version in sorted(backends.items())}


__all__ = [
    "ERROR_CODES",
    "ToolIdentity",
    "Toolchain",
    "ToolchainError",
    "current_platform",
    "load_lock",
    "python_backend_pins",
    "verify_toolchain",
]
