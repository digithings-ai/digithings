"""Reproducible stack wheels and hash-pinned requirements (R0 export, leaf 5).

This module is the evidence-producing half of the build-input contract:

* ``read_wheel`` describes one wheel — filename, metadata, inventory and tree
  digest — and refuses anything a pure-Python stack wheel may not be.
* ``build_wheels`` materialises the declared member trees out of a signed
  release, builds each one twice, and refuses the result unless the two passes
  are byte identical.
* ``export_requirements`` and ``merge_requirements`` turn ``uv export`` output
  into one deterministic, hash-pinned requirements file; ``verify_requirements``
  re-checks it line by line, because a whole-file hash alone would hide which
  dependency changed. The merged document holds exact pins only: R5 installs it
  with ``--require-hashes``, so every line must use ``==`` and anything else is
  refused as ``unexpected_export_line``.

L2 (``members``), L3 (``source``) and L4 (``toolchain``) are not merged yet, so
the functions take them by injection and duck-type only the fields they need.
Nothing here reaches into the working tree or the network: member bytes come
from the injected ``source`` and every build runs with ``--offline``.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .inventory import Entry, inventory_from_zip, sha256_file, tree_digest

ERROR_CODES = frozenset(
    {
        "non_reproducible_wheel",
        "platform_specific_wheel",
        "wheel_count_mismatch",
        "wheel_metadata_mismatch",
        "wheel_contains_bytecode",
        "build_failed",
        "uv_unavailable",
        "source_unavailable",
        "unexpected_export_line",
        "conflicting_requirement",
        "missing_hash_coverage",
        "altered_dependency_bytes",
    }
)

# Exit 1 is a proven refusal: the evidence exists and says no. Exit 2 means the
# evidence could not be produced (a tool is absent or a build command failed).
_UNABLE_CODES = frozenset({"uv_unavailable", "source_unavailable", "build_failed"})

_SHA256 = re.compile(r"[0-9a-f]{64}")
_HASH = re.compile(r"--hash=sha256:([0-9a-f]{64})")
_REQUIREMENT = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"(?:\[(?P<extras>[^\]]*)\])?"
    r"\s*(?P<operator>===?|~=|>=|<=|!=|>|<)\s*"
    r"(?P<version>[^;\s]+)"
)
_LOCAL_PREFIX = re.compile(r"^(?:\.{1,2}/|/|~/|[A-Za-z]:[\\/])")
_VCS_PREFIXES = ("git+", "hg+", "svn+", "bzr+", "file:", "http:", "https:")
_NAME_SEPARATORS = re.compile(r"[-_.]+")


class WheelError(Exception):
    """A wheel or requirements input was refused.

    ``code`` is one of ``ERROR_CODES``. ``path`` names the offending member
    (never file content) or is ``None``. ``exit_code`` is 1 for a proven
    refusal and 2 when the evidence could not be produced.
    """

    code: str
    path: str | None
    exit_code: int

    def __init__(self, code: str, path: str | None = None) -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"unknown wheel error code: {code!r}")
        self.code = code
        self.path = path
        self.exit_code = 2 if code in _UNABLE_CODES else 1
        super().__init__(code if path is None else f"{code}: {_bounded(path)}")


def _bounded(text: str) -> str:
    shown = ascii(text)
    return shown if len(shown) <= 200 else shown[:200] + "..."


@dataclass(frozen=True)
class WheelArtifact:
    """One inspected wheel. ``path`` is where this copy lives on disk."""

    id: str
    filename: str
    path: Path
    size: int
    sha256: str
    name: str
    version: str
    extras: tuple[str, ...]
    requires_python: str | None
    tag: str
    inventory: tuple[Entry, ...]
    tree_digest: str


@dataclass(frozen=True)
class RequirementsRecord:
    """What was written, and the digest of every line that was written."""

    path: Path
    sha256: str
    text: str
    line_digests: dict[str, str] = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# wheel inspection
# --------------------------------------------------------------------------- #


def _normalize(name: str) -> str:
    return _NAME_SEPARATORS.sub("-", name).lower()


def _split_filename(filename: str) -> tuple[str, str, str]:
    if not filename.endswith(".whl"):
        raise WheelError("wheel_metadata_mismatch", filename)
    parts = filename[: -len(".whl")].split("-")
    if len(parts) != 5 or not all(parts):
        raise WheelError("wheel_metadata_mismatch", filename)
    name, version = parts[0], parts[1]
    return name, version, "-".join(parts[2:])


def _parse_headers(raw: bytes, path: Path) -> dict[str, list[str]]:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WheelError("wheel_metadata_mismatch", path.name) from exc
    headers: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        if not line:
            break  # end of the metadata headers
        if line[0] in " \t":
            if current is None:
                raise WheelError("wheel_metadata_mismatch", path.name)
            headers[current][-1] += " " + line.strip()
            continue
        key, separator, value = line.partition(":")
        if not separator:
            raise WheelError("wheel_metadata_mismatch", path.name)
        current = key.strip().lower()
        headers.setdefault(current, []).append(value.strip())
    return headers


def _single(headers: Mapping[str, list[str]], key: str, path: Path) -> str:
    values = headers.get(key, [])
    if len(values) != 1:
        raise WheelError("wheel_metadata_mismatch", path.name)
    return values[0]


def read_wheel(path: Path | str) -> WheelArtifact:
    """Inspect one wheel and refuse it unless it is a pure Python artefact.

    The filename must end ``py3-none-any.whl``, ``WHEEL`` must say
    ``Root-Is-Purelib: true``, and no ``.pyc`` file or ``__pycache__`` entry may
    exist. The inventory is read in place; the wheel is never extracted.
    """
    path = Path(path)
    filename = path.name
    name, version, tag = _split_filename(filename)
    if tag != "py3-none-any":
        raise WheelError("platform_specific_wheel", filename)

    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            for member in names:
                if member.endswith(".pyc") or "__pycache__" in member.split("/"):
                    raise WheelError("wheel_contains_bytecode", member)
            metadata_dirs = sorted(
                {member.split("/")[0] for member in names if member.endswith(".dist-info/METADATA")}
            )
            if len(metadata_dirs) != 1:
                raise WheelError("wheel_metadata_mismatch", filename)
            dist_info = metadata_dirs[0]
            metadata = _parse_headers(archive.read(f"{dist_info}/METADATA"), path)
            wheel_headers = _parse_headers(archive.read(f"{dist_info}/WHEEL"), path)
    except zipfile.BadZipFile as exc:
        raise WheelError("wheel_metadata_mismatch", filename) from exc
    except KeyError as exc:  # a declared dist-info member is missing
        raise WheelError("wheel_metadata_mismatch", filename) from exc

    metadata_name = _single(metadata, "name", path)
    metadata_version = _single(metadata, "version", path)
    if _normalize(metadata_name) != _normalize(name) or metadata_version != version:
        raise WheelError("wheel_metadata_mismatch", filename)

    extras = tuple(sorted(set(metadata.get("provides-extra", []))))
    requires_python = None
    requires = metadata.get("requires-python", [])
    if len({value.strip() for value in requires}) > 1:
        raise WheelError("wheel_metadata_mismatch", filename)
    if requires:
        requires_python = requires[0]

    purelib = _single(wheel_headers, "root-is-purelib", path).strip().lower()
    if purelib == "false":
        raise WheelError("platform_specific_wheel", filename)
    if purelib != "true":
        raise WheelError("wheel_metadata_mismatch", filename)
    if tag not in wheel_headers.get("tag", []):
        raise WheelError("wheel_metadata_mismatch", filename)

    inventory = tuple(inventory_from_zip(path))
    return WheelArtifact(
        id=f"{metadata_name}-{metadata_version}",
        filename=filename,
        path=path,
        size=path.stat().st_size,
        sha256=sha256_file(path),
        name=metadata_name,
        version=metadata_version,
        extras=extras,
        requires_python=requires_python,
        tag=tag,
        inventory=inventory,
        tree_digest=tree_digest(inventory),
    )


# --------------------------------------------------------------------------- #
# building
# --------------------------------------------------------------------------- #


def _field(member: object, key: str, default: Any = None) -> Any:
    if isinstance(member, Mapping):
        return member.get(key, default)
    return getattr(member, key, default)


def _member_list(members: object) -> list[object]:
    nested = _field(members, "wheels")
    if nested is not None:
        return list(nested)
    if isinstance(members, Mapping):
        return list(members.values())
    return list(members)  # type: ignore[arg-type]


def _tree_root(member: object) -> str:
    for key in ("path", "directory", "source_path"):
        value = _field(member, key)
        if value:
            return str(value).strip("/")
    name = _field(member, "name")
    if name is None:
        raise WheelError("build_failed")
    return str(name).strip("/")


def _load_source() -> object:
    """Import L3's ``source`` module, or report that it is not available."""
    if importlib.util.find_spec("r0_export.source") is None:
        raise WheelError("source_unavailable")
    try:
        return importlib.import_module("r0_export.source")
    except ImportError as exc:
        raise WheelError("source_unavailable") from exc


def _constraints(toolchain: object) -> Path | None:
    """L4 may publish a build-constraints file; use it when it does."""
    value = _field(toolchain, "build_constraints")
    return Path(str(value)) if value else None


def _source_date_epoch(value: object) -> int:
    if isinstance(value, bool):
        raise WheelError("build_failed")
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, datetime):
        moment = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return int(moment.timestamp())
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return int(text)
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise WheelError("build_failed") from exc
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return int(moment.timestamp())
    raise WheelError("build_failed")


def _safe_relative(relative: str) -> str:
    parts = relative.split("/")
    if not relative or relative.startswith("/") or any(part in ("", ".", "..") for part in parts):
        raise WheelError("build_failed", relative)
    return relative


def _materialize(
    source: object,
    repo_root: Path,
    tree: object,
    root: str,
    destination: Path,
) -> None:
    """Write only the member's declared subtree, never the working tree."""
    prefix = root.rstrip("/")
    written = 0
    for raw in source.list_tree(repo_root, tree):  # type: ignore[attr-defined]
        path = str(raw).replace("\\", "/").strip("/")
        if path == prefix:
            continue
        if not prefix or not path.startswith(prefix + "/"):
            continue
        relative = _safe_relative(path[len(prefix) + 1 :])
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_file(repo_root, tree, raw))  # type: ignore[attr-defined]
        written += 1
    if written == 0:
        raise WheelError("build_failed", root)


def _build_once(
    run: Callable[..., Any],
    uv: str,
    source_dir: Path,
    out_dir: Path,
    env: Mapping[str, str],
    constraints: Path | None,
) -> None:
    command = [
        uv,
        "build",
        "--wheel",
        "--no-build-isolation",
        "--offline",
        "--python",
        sys.executable,
        "-o",
        str(out_dir),
        str(source_dir),
    ]
    if constraints is not None:
        command[2:2] = ["--build-constraints", str(constraints)]
    try:
        result = run(
            command,
            cwd=str(source_dir),
            env=dict(env),
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise WheelError("uv_unavailable") from exc
    except OSError as exc:
        raise WheelError("build_failed") from exc
    if getattr(result, "returncode", 1) != 0:
        raise WheelError("build_failed")


def _sole_wheel(directory: Path) -> Path:
    wheels = sorted(directory.glob("*.whl"))
    if len(wheels) != 1:
        raise WheelError("build_failed")
    return wheels[0]


def _member_extras(member: object) -> tuple[str, ...]:
    extras = _field(member, "extras", ()) or ()
    if isinstance(extras, str):
        extras = extras.split(",")
    return tuple(sorted(str(extra).strip() for extra in extras if str(extra).strip()))


def _check_member_metadata(member: object, artifact: WheelArtifact) -> None:
    name = _field(member, "name")
    version = _field(member, "version")
    if name is None or version is None:
        raise WheelError("wheel_metadata_mismatch", artifact.filename)
    if _normalize(str(name)) != _normalize(artifact.name):
        raise WheelError("wheel_metadata_mismatch", artifact.filename)
    if str(version) != artifact.version:
        raise WheelError("wheel_metadata_mismatch", artifact.filename)
    if _member_extras(member) != artifact.extras:
        raise WheelError("wheel_metadata_mismatch", artifact.filename)


def build_wheels(
    release: object,
    repo_root: Path | str,
    members: object,
    toolchain: object,
    out_dir: Path | str,
    *,
    source: object | None = None,
    run: Callable[..., Any] | None = None,
    uv: str = "uv",
    expected_count: int = 9,
) -> list[WheelArtifact]:
    """Build every declared member twice and keep only byte-identical wheels.

    ``members`` is duck-typed: an object with a ``.wheels`` sequence, a mapping,
    or a plain sequence. Each member needs ``name``, ``version``, ``extras`` and
    a tree directory (``path``, ``directory`` or ``source_path``; ``name`` is the
    fallback). ``release`` supplies ``commit_time`` (and optionally ``tree``);
    ``toolchain`` may supply ``build_constraints``.

    ``source`` is L3: it must expose ``list_tree(repo_root, tree)`` and
    ``read_file(repo_root, tree, path)``. When it is ``None`` this imports
    ``r0_export.source`` and refuses with ``source_unavailable`` if that module
    has not merged yet. The working tree is never read.
    """
    member_list = _member_list(members)
    if len(member_list) != expected_count:
        raise WheelError("wheel_count_mismatch")

    source = source if source is not None else _load_source()
    runner = run or subprocess.run
    repo_root = Path(repo_root)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    epoch = _source_date_epoch(_field(release, "commit_time"))
    environment = {**os.environ, "SOURCE_DATE_EPOCH": str(epoch)}
    constraints = _constraints(toolchain)
    tree = _field(release, "tree")
    artifacts: list[WheelArtifact] = []

    with tempfile.TemporaryDirectory(prefix="r0-export-wheels-") as scratch:
        scratch_path = Path(scratch)
        for index, member in enumerate(member_list):
            name = str(_field(member, "name") or f"member-{index}")
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
            root = _tree_root(member)

            materialized = scratch_path / "src" / safe
            materialized.mkdir(parents=True)
            _materialize(source, repo_root, tree, root, materialized)

            first = scratch_path / "pass-1" / safe
            second = scratch_path / "pass-2" / safe
            first.mkdir(parents=True)
            second.mkdir(parents=True)
            _build_once(runner, uv, materialized, first, environment, constraints)
            _build_once(runner, uv, materialized, second, environment, constraints)

            left = _sole_wheel(first)
            right = _sole_wheel(second)
            if sha256_file(left) != sha256_file(right):
                raise WheelError("non_reproducible_wheel", left.name)

            artifact = read_wheel(left)
            _check_member_metadata(member, artifact)
            final = out_dir / artifact.filename
            shutil.copyfile(left, final)
            artifacts.append(replace(artifact, path=final))

    artifacts.sort(key=lambda artifact: artifact.name)
    return artifacts


# --------------------------------------------------------------------------- #
# requirements
# --------------------------------------------------------------------------- #


def _logical_lines(text: str) -> list[str]:
    """Join backslash continuations; drop comments and blanks."""
    lines: list[str] = []
    buffer: list[str] = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.endswith("\\"):
            buffer.append(stripped[:-1].rstrip())
            continue
        buffer.append(stripped)
        lines.append(" ".join(buffer))
        buffer.clear()
    if buffer:
        lines.append(" ".join(buffer))
    return lines


def _require_registry_line(line: str) -> None:
    lowered = line.lower()
    if line.startswith("-") or lowered.startswith(_VCS_PREFIXES) or _LOCAL_PREFIX.match(line):
        raise WheelError("unexpected_export_line")
    if "@" in line:
        reference = line.partition("@")[2].strip().lower()
        if reference.startswith(("file:", "http:", "https:", "git+", "/", "./", "../", "~")):
            raise WheelError("unexpected_export_line")


def _hash_coverage(line: str) -> None:
    if not _HASH.search(line):
        raise WheelError("missing_hash_coverage")


def merge_requirements(
    lines_per_package: Mapping[str, Sequence[str]] | Sequence[Sequence[str] | str],
) -> str:
    """Merge per-package requirement lines into one deterministic document.

    Every line must be an exact pin: R5 installs the result with
    ``--require-hashes``, so a frozen, hash-pinned export contains ``==``
    requirements and nothing else. Any other operator (``!=``, ``>=``, ``<=``,
    ``>``, ``<``, ``~=``, ``===``) or a line with no operator at all is refused
    as ``unexpected_export_line`` before any pin is recorded.

    Identical lines collapse; the same normalised package name at two different
    versions is ``conflicting_requirement``; markers are kept verbatim. Only
    registry lines carrying at least one lowercase ``--hash=sha256:`` digest are
    accepted. Output is sorted by package name then line, and
    newline-terminated.
    """
    groups = (
        list(lines_per_package.values())
        if isinstance(lines_per_package, Mapping)
        else list(lines_per_package)
    )
    seen: set[str] = set()
    pins: dict[str, str] = {}
    merged: list[tuple[str, str]] = []

    for group in groups:
        lines = group.splitlines() if isinstance(group, str) else list(group)
        for raw in lines:
            line = str(raw).strip()
            if not line or line.startswith("#"):
                continue
            _require_registry_line(line)
            _hash_coverage(line)
            match = _REQUIREMENT.match(line)
            if match is None or match.group("operator") != "==":
                raise WheelError("unexpected_export_line")
            name = _normalize(match.group("name"))
            version = match.group("version")
            if line in seen:
                continue
            previous = pins.get(name)
            if previous is not None and previous != version:
                raise WheelError("conflicting_requirement", name)
            pins[name] = version
            seen.add(line)
            merged.append((name, line))

    merged.sort(key=lambda entry: (entry[0], entry[1]))
    return "".join(f"{line}\n" for _, line in merged)


def _line_digest(line: str) -> str:
    return hashlib.sha256(line.encode("utf-8")).hexdigest()


def verify_requirements(text: str, record: RequirementsRecord) -> None:
    """Re-check a requirements file against the per-line digests recorded on write.

    ``missing_hash_coverage`` is raised first, so a line that lost its hash is
    reported as such rather than as altered bytes. Any other difference — a
    changed dependency hash, a removed line, a changed marker — is
    ``altered_dependency_bytes``.
    """
    current = [
        line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")
    ]
    for line in current:
        _hash_coverage(line)
    for line in current:
        if record.line_digests.get(line) != _line_digest(line):
            raise WheelError("altered_dependency_bytes", record.path.name)
    if set(current) != set(record.line_digests):
        raise WheelError("altered_dependency_bytes", record.path.name)
    if record.sha256 and hashlib.sha256(text.encode("utf-8")).hexdigest() != record.sha256:
        raise WheelError("altered_dependency_bytes", record.path.name)


def _export_help(uv: str, run: Callable[..., Any]) -> str:
    """Probe ``uv export --help`` once; every flag decision reads this text."""
    try:
        result = run([uv, "export", "--help"], check=False, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise WheelError("uv_unavailable") from exc
    except OSError as exc:
        raise WheelError("build_failed") from exc
    if getattr(result, "returncode", 1) != 0:
        raise WheelError("build_failed")
    return getattr(result, "stdout", "") or ""


def _export_flags(uv: str, run: Callable[..., Any]) -> list[str]:
    """The ``uv export`` flags for this installed uv, decided from one probe.

    ``--generate-hashes`` is added only where uv knows it: 0.10.2 has no such
    flag, because ``uv export`` emits hashes by default and only ``--no-hashes``
    opts out.

    ``--no-emit-workspace`` is added where uv knows it, and it matters: without
    it uv 0.10.2 emits ``-e ./digibase`` for a workspace member, and
    ``merge_requirements`` rightly refuses that editable line as
    ``unexpected_export_line``. Workspace members must not appear in the
    requirement file at all — R5 installs our wheels separately and the export
    covers only what comes from an index.
    """
    help_text = _export_help(uv, run)
    flags = ["--frozen", "--no-emit-project", "--offline"]
    if "--generate-hashes" in help_text:
        flags.insert(0, "--generate-hashes")
    if "--no-emit-workspace" in help_text:
        flags.append("--no-emit-workspace")
    return flags


def _workspace_members(repo_root: Path) -> list[str]:
    manifest = repo_root / "pyproject.toml"
    try:
        document = tomllib.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise WheelError("build_failed", "pyproject.toml") from exc
    workspace = document.get("tool", {}).get("uv", {}).get("workspace", {})
    members = workspace.get("members", [])
    names = sorted(Path(str(entry)).name for entry in members)
    if not names:
        raise WheelError("build_failed", "pyproject.toml")
    return names


def export_requirements(
    *,
    repo_root: Path | str,
    out_path: Path | str,
    packages: Sequence[str] | None = None,
    run: Callable[..., Any] | None = None,
    uv: str = "uv",
) -> RequirementsRecord:
    """Export one hash-pinned requirements file from the frozen workspace lock.

    Runs ``uv export --frozen --no-emit-project --offline --package <name>`` for
    every package. ``--generate-hashes`` and ``--no-emit-workspace`` are added
    when the installed uv supports them: members are installed as wheels, never
    as editable requirements, and every line that survives must come from an
    index. The results are merged, ``out_path`` is written and the file digest,
    the merged text and a digest per line are returned. R5 installs with
    ``--require-hashes``.
    """
    runner = run or subprocess.run
    repo_root = Path(repo_root)
    out_path = Path(out_path)
    names = list(packages) if packages is not None else _workspace_members(repo_root)

    flags = _export_flags(uv, runner)
    environment = {**os.environ, "UV_OFFLINE": "1"}

    per_package: list[list[str]] = []
    for name in names:
        command = [uv, "export", *flags, "--package", str(name)]
        try:
            result = runner(
                command,
                cwd=str(repo_root),
                env=environment,
                check=False,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as exc:
            raise WheelError("uv_unavailable") from exc
        except OSError as exc:
            raise WheelError("build_failed") from exc
        if getattr(result, "returncode", 1) != 0:
            raise WheelError("build_failed")
        per_package.append(_logical_lines(getattr(result, "stdout", "") or ""))

    text = merge_requirements(per_package)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    digests = {line: _line_digest(line) for line in text.splitlines()}
    return RequirementsRecord(
        path=out_path,
        sha256=sha256_file(out_path),
        text=text,
        line_digests=digests,
    )
