"""Tests for ``scripts/r0_export/wheels.py`` (R0 export, leaf 5).

A wheel is what R5 installs and the merged requirements file is what R5
verifies, so the interesting behaviour is what must be REFUSED:

* a wheel that is not pure Python (platform tag, ``Root-Is-Purelib: false``);
* a wheel carrying bytecode (a ``.pyc`` file or a ``__pycache__`` entry);
* a build whose two passes are not byte identical;
* a member set that is not the declared nine;
* a requirement line without a hash, a conflicting pin, or an editable, VCS,
  local-path or URL line;
* a requirements file whose recorded line digest no longer matches.

Wheels are constructed with ``zipfile`` for the metadata and inventory cases.
The reproducibility cases have to run the real backend twice; they use
``--offline`` and never touch the network.
"""

from __future__ import annotations

import hashlib
import importlib.util
import re
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from r0_export import inventory as inv
from r0_export import wheels as w

pytestmark = pytest.mark.unit


def _real_build_blocker() -> str | None:
    """Why the cases that shell out to the real backend cannot run, if they cannot.

    Three cases feed the real toolchain: ``uv build --offline
    --no-build-isolation --python sys.executable`` and one ``uv export``. Build
    isolation is off, so the backend must already be importable by *this*
    interpreter — an environment whose ``sys.executable`` has no
    ``setuptools`` makes all three fail as ``build_failed``, which is a missing
    tool rather than a defect in the module they exercise.
    """
    if shutil.which("uv") is None:
        return "uv is not on PATH; the reproducible-build cases shell out to it"
    if importlib.util.find_spec("setuptools") is None:
        return "setuptools is not importable here; --no-build-isolation needs the backend installed"
    return None


_real_build_blocker_reason = _real_build_blocker()

requires_the_real_backend = pytest.mark.skipif(
    _real_build_blocker_reason is not None,
    reason=_real_build_blocker_reason or "the real build backend is unavailable",
)

EXPECTED_CODES = frozenset(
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

PYPROJECT = b"""[build-system]
requires = ["setuptools>=61"]
build-backend = "setuptools.build_meta"

[project]
name = "demo"
version = "1.0.0"
requires-python = ">=3.12"

[tool.setuptools]
packages = ["demo"]
"""

STAMPING_SETUP = b"""import time
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py


class Stamp(build_py):
    def run(self):
        super().run()
        Path(self.build_lib, "stamp.txt").write_text(str(time.time_ns()))


setup(cmdclass={"build_py": Stamp})
"""


# --------------------------------------------------------------------------- #
# builders
# --------------------------------------------------------------------------- #


def digest(seed: str) -> str:
    return "sha256:" + hashlib.sha256(seed.encode()).hexdigest()


def requirement(package: str, version: str, *, seed: str = "", marker: str = "") -> str:
    line = f"{package}=={version}"
    if marker:
        line += f" ; {marker}"
    return f"{line} --hash={digest(seed or f'{package}-{version}')}"


def make_wheel(
    directory: Path,
    *,
    name: str = "demo",
    version: str = "1.0.0",
    tag: str = "py3-none-any",
    metadata_name: str | None = None,
    metadata_version: str | None = None,
    wheel_tag: str | None = None,
    extras: tuple[str, ...] = (),
    requires_python: str | None = ">=3.12",
    purelib: str = "true",
    files: dict[str, bytes] | None = None,
) -> Path:
    """Write a small but structurally valid wheel, with no build backend."""
    dist = name.replace("-", "_")
    info = f"{dist}-{version}.dist-info"
    metadata = [
        "Metadata-Version: 2.1",
        f"Name: {metadata_name or name}",
        f"Version: {metadata_version or version}",
    ]
    metadata += [f"Provides-Extra: {extra}" for extra in extras]
    if requires_python is not None:
        metadata.append(f"Requires-Python: {requires_python}")
    metadata.append("")
    wheel = [
        "Wheel-Version: 1.0",
        "Generator: synthetic",
        f"Root-Is-Purelib: {purelib}",
        f"Tag: {wheel_tag or tag}",
    ]
    members = {f"{dist}/__init__.py": b"VALUE = 1\n"} if files is None else dict(files)
    members[f"{info}/METADATA"] = "\n".join(metadata).encode()
    members[f"{info}/WHEEL"] = "\n".join(wheel).encode()
    members[f"{info}/RECORD"] = b""
    path = directory / f"{dist}-{version}-{tag}.whl"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for relative, data in members.items():
            info_entry = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            zf.writestr(info_entry, data)
    return path


def code_of(call) -> str:  # type: ignore[no-untyped-def]
    with pytest.raises(w.WheelError) as excinfo:
        call()
    return excinfo.value.code


class TreeSource:
    """Just enough of L3's ``source`` for the build path."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = dict(files)

    def list_tree(self, repo_root: Path, tree: str) -> list[str]:
        return sorted(self.files)

    def read_file(self, repo_root: Path, tree: str, path: str) -> bytes:
        return self.files[path]


def synthetic_package(directory: str = "packages/demo") -> tuple[dict[str, bytes], object]:
    files = {
        f"{directory}/pyproject.toml": PYPROJECT,
        f"{directory}/demo/__init__.py": b"VALUE = 1\n",
    }
    member = SimpleNamespace(name="demo", version="1.0.0", extras=(), path=directory)
    return files, member


# --------------------------------------------------------------------------- #
# error contract
# --------------------------------------------------------------------------- #


def test_error_codes_are_pinned() -> None:
    assert w.ERROR_CODES == EXPECTED_CODES


def test_unable_codes_exit_two_and_refusals_exit_one() -> None:
    assert w.WheelError("uv_unavailable").exit_code == 2
    assert w.WheelError("source_unavailable").exit_code == 2
    assert w.WheelError("build_failed").exit_code == 2
    assert w.WheelError("platform_specific_wheel").exit_code == 1
    assert w.WheelError("altered_dependency_bytes", "requirements.txt").exit_code == 1


# --------------------------------------------------------------------------- #
# wheel metadata and inventory
# --------------------------------------------------------------------------- #


def test_read_wheel_metadata_and_inventory(tmp_path: Path) -> None:
    path = make_wheel(
        tmp_path,
        extras=("tracing", "server"),
        requires_python=">=3.12",
    )

    artifact = w.read_wheel(path)

    assert artifact.name == "demo"
    assert artifact.version == "1.0.0"
    assert artifact.tag == "py3-none-any"
    assert artifact.extras == ("server", "tracing")
    assert artifact.requires_python == ">=3.12"
    assert artifact.filename == path.name
    assert artifact.id == "demo-1.0.0"
    assert artifact.size == path.stat().st_size
    assert artifact.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()

    entries = inv.inventory_from_zip(path)
    assert list(artifact.inventory) == entries
    assert artifact.tree_digest == inv.tree_digest(entries)


def test_platform_tag_is_refused(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, tag="py3-none-macosx_11_0_arm64")
    assert code_of(lambda: w.read_wheel(path)) == "platform_specific_wheel"


def test_non_purelib_wheel_is_refused(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, purelib="false")
    assert code_of(lambda: w.read_wheel(path)) == "platform_specific_wheel"


@pytest.mark.parametrize(
    "member",
    [
        "demo/compiled.pyc",
        "demo/__pycache__/compiled.cpython-312.pyc",
    ],
)
def test_bytecode_is_refused(tmp_path: Path, member: str) -> None:
    path = make_wheel(tmp_path, files={"demo/__init__.py": b"", member: b"\x00"})
    assert code_of(lambda: w.read_wheel(path)) == "wheel_contains_bytecode"


def test_filename_and_metadata_must_agree(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, metadata_name="other")
    assert code_of(lambda: w.read_wheel(path)) == "wheel_metadata_mismatch"


def test_wheel_tag_header_must_agree_with_the_filename(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, wheel_tag="cp312-cp312-any")
    assert code_of(lambda: w.read_wheel(path)) == "wheel_metadata_mismatch"


# --------------------------------------------------------------------------- #
# build path
# --------------------------------------------------------------------------- #


def test_member_count_mismatch_is_refused_before_any_build(tmp_path: Path) -> None:
    files, member = synthetic_package()
    members = SimpleNamespace(wheels=[member, member])

    def never(cmd, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("no build may start when the count is wrong")

    release = SimpleNamespace(commit_time=1_700_000_000)
    with pytest.raises(w.WheelError) as excinfo:
        w.build_wheels(
            release,
            tmp_path,
            members,
            SimpleNamespace(),
            tmp_path / "dist",
            source=TreeSource(files),
            run=never,
        )
    assert excinfo.value.code == "wheel_count_mismatch"
    assert excinfo.value.exit_code == 1


def test_two_builds_are_byte_identical(tmp_path: Path) -> None:
    files, member = synthetic_package()
    calls: list[tuple[list[str], dict[str, object]]] = []

    def recording_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append((list(cmd), dict(kwargs)))
        return subprocess.run(cmd, **kwargs)

    release = SimpleNamespace(commit_time=1_700_000_000)
    artifacts = w.build_wheels(
        release,
        tmp_path / "repo",
        [member],
        SimpleNamespace(),
        tmp_path / "dist",
        source=TreeSource(files),
        run=recording_run,
        expected_count=1,
    )

    assert [artifact.name for artifact in artifacts] == ["demo"]
    built = tmp_path / "dist" / "demo-1.0.0-py3-none-any.whl"
    assert built.exists()
    assert artifacts[0].path == built
    assert artifacts[0].sha256 == hashlib.sha256(built.read_bytes()).hexdigest()

    builds = [call for call in calls if call[0][:2] == ["uv", "build"]]
    assert len(builds) == 2
    for cmd, kwargs in builds:
        assert "--wheel" in cmd
        assert "--no-build-isolation" in cmd
        assert "--offline" in cmd
        assert kwargs["env"]["SOURCE_DATE_EPOCH"] == "1700000000"


@requires_the_real_backend
def test_a_clock_stamping_build_is_non_reproducible(tmp_path: Path) -> None:
    files = {
        "packages/stamped/pyproject.toml": PYPROJECT.replace(b'"demo"', b'"stamped"'),
        "packages/stamped/stamped/__init__.py": b"VALUE = 2\n",
        "packages/stamped/setup.py": STAMPING_SETUP,
    }
    member = SimpleNamespace(name="stamped", version="1.0.0", extras=(), path="packages/stamped")
    release = SimpleNamespace(commit_time=1_700_000_000)

    with pytest.raises(w.WheelError) as excinfo:
        w.build_wheels(
            release,
            tmp_path / "repo",
            [member],
            SimpleNamespace(),
            tmp_path / "dist",
            source=TreeSource(files),
            expected_count=1,
        )
    assert excinfo.value.code == "non_reproducible_wheel"


# --------------------------------------------------------------------------- #
# merged requirements
# --------------------------------------------------------------------------- #


def test_identical_pins_are_deduplicated() -> None:
    line = requirement("anyio", "4.0.0")
    merged = w.merge_requirements({"alpha": [line], "beta": [line]})
    assert merged.splitlines() == [line]


def test_conflicting_pins_are_refused() -> None:
    group = [requirement("anyio", "4.0.0"), requirement("anyio", "4.1.0")]
    assert code_of(lambda: w.merge_requirements([group])) == "conflicting_requirement"


def test_markers_are_preserved_verbatim() -> None:
    line = requirement("typing-extensions", "4.12.0", marker='python_version < "3.13"')
    merged = w.merge_requirements([[line]])
    assert merged.splitlines() == [line]


@pytest.mark.parametrize(
    "line",
    [
        "-e ./packages/demo",
        "git+https://example.invalid/demo.git",
        "demo @ https://example.invalid/demo-1.0.0-py3-none-any.whl",
        "demo @ file:///tmp/demo-1.0.0-py3-none-any.whl",
        "./vendor/demo-1.0.0-py3-none-any.whl",
        "--index-url https://example.invalid/simple",
    ],
)
def test_non_registry_lines_are_refused(line: str) -> None:
    assert code_of(lambda: w.merge_requirements([[line]])) == "unexpected_export_line"


def test_a_line_without_hashes_is_refused() -> None:
    assert code_of(lambda: w.merge_requirements([["demo==1.0.0"]])) == "missing_hash_coverage"


@pytest.mark.parametrize(
    "line",
    [
        f"demo!=1.0 --hash={digest('demo-1.0')}",
        f"demo>=1.0 --hash={digest('demo-1.0')}",
        f"demo<2.0 --hash={digest('demo-2.0')}",
        f"demo~=1.0 --hash={digest('demo-1.0')}",
        f"demo===1.0 --hash={digest('demo-1.0')}",
        f"demo --hash={digest('demo-1.0')}",
    ],
)
def test_a_non_exact_pin_is_refused(line: str) -> None:
    assert code_of(lambda: w.merge_requirements([[line]])) == "unexpected_export_line"


def test_an_exact_pin_marker_is_preserved_verbatim() -> None:
    line = f'demo==1.0 ; python_version < "3.12" --hash={digest("demo-1.0")}'
    merged = w.merge_requirements([[line]])
    assert merged.splitlines() == [line]


def test_two_versions_of_one_package_are_a_conflict() -> None:
    group = [
        f"demo==1.0 --hash={digest('demo-1.0')}",
        f"demo==2.0 --hash={digest('demo-2.0')}",
    ]
    assert code_of(lambda: w.merge_requirements([group])) == "conflicting_requirement"


def test_normalised_names_are_still_a_conflict() -> None:
    group = [
        f"Foo_Bar==1.0 --hash={digest('foo-bar-1.0')}",
        f"foo-bar==2.0 --hash={digest('foo-bar-2.0')}",
    ]
    assert code_of(lambda: w.merge_requirements([group])) == "conflicting_requirement"


def test_output_is_sorted_and_newline_terminated() -> None:
    zeta = requirement("zeta", "1.0.0")
    alpha = requirement("alpha", "2.0.0")
    merged = w.merge_requirements([[zeta, alpha]])
    assert merged == f"{alpha}\n{zeta}\n"


# --------------------------------------------------------------------------- #
# hash-pinned export and verification
# --------------------------------------------------------------------------- #

EXPORT_HELP = (
    "Usage: uv export [OPTIONS]\n"
    "  --no-hashes  Omit hashes\n"
    "  --no-emit-workspace  Do not emit any workspace members\n"
)
LEGACY_EXPORT_HELP = "Usage: uv export [OPTIONS]\n  --no-hashes  Omit hashes\n"
ALPHA_LINE = requirement("alpha", "1.0.0")
BETA_LINE = requirement("beta", "2.0.0", marker='python_version >= "3.12"')
EXPORT_TEXT = {
    "alpha": f"# generated\nalpha==1.0.0 \\\n    --hash={digest('alpha-1.0.0')}\n",
    "beta": (f'beta==2.0.0 ; python_version >= "3.12" \\\n    --hash={digest("beta-2.0.0")}\n'),
}


def fake_export_run(calls: list[list[str]], *, help_text: str = EXPORT_HELP):  # type: ignore[no-untyped-def]
    def run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(list(cmd))
        if "--help" in cmd:
            return SimpleNamespace(returncode=0, stdout=help_text, stderr="")
        package = cmd[cmd.index("--package") + 1]
        return SimpleNamespace(returncode=0, stdout=EXPORT_TEXT[package], stderr="")

    return run


def test_export_writes_a_hash_pinned_file(tmp_path: Path) -> None:
    calls: list[list[str]] = []
    record = w.export_requirements(
        repo_root=tmp_path,
        out_path=tmp_path / "requirements.txt",
        packages=["alpha", "beta"],
        run=fake_export_run(calls),
    )

    written = (tmp_path / "requirements.txt").read_text()
    assert written == record.text
    assert written.splitlines() == [ALPHA_LINE, BETA_LINE]
    assert written.endswith("\n")
    assert record.sha256 == hashlib.sha256(written.encode()).hexdigest()
    assert set(record.line_digests) == set(written.splitlines())
    w.verify_requirements(written, record)

    export_calls = [cmd for cmd in calls if "--package" in cmd]
    assert len(export_calls) == 2
    for cmd in export_calls:
        assert "--frozen" in cmd
        assert "--no-emit-project" in cmd
        assert "--offline" in cmd
        assert "--no-emit-workspace" in cmd
    assert sum(1 for cmd in calls if "--help" in cmd) == 1


def test_export_without_workspace_flag_support_still_runs(tmp_path: Path) -> None:
    """A uv older than the flag must export cleanly, without it in the command."""
    calls: list[list[str]] = []
    record = w.export_requirements(
        repo_root=tmp_path,
        out_path=tmp_path / "requirements.txt",
        packages=["alpha", "beta"],
        run=fake_export_run(calls, help_text=LEGACY_EXPORT_HELP),
    )

    assert record.text.splitlines() == [ALPHA_LINE, BETA_LINE]
    w.verify_requirements(record.text, record)
    export_calls = [cmd for cmd in calls if "--package" in cmd]
    assert len(export_calls) == 2
    for cmd in export_calls:
        assert "--no-emit-workspace" not in cmd
        assert "--generate-hashes" not in cmd
        assert "--frozen" in cmd
        assert "--offline" in cmd


def test_a_changed_dependency_hash_is_caught(tmp_path: Path) -> None:
    record = w.export_requirements(
        repo_root=tmp_path,
        out_path=tmp_path / "requirements.txt",
        packages=["alpha"],
        run=fake_export_run([]),
    )

    line = record.text.splitlines()[0]
    start = line.index("sha256:") + len("sha256:")
    replacement = "0" if line[start] != "0" else "1"
    altered_line = line[:start] + replacement + line[start + 1 :]
    altered = record.text.replace(line, altered_line)

    assert altered_line != line
    assert code_of(lambda: w.verify_requirements(altered, record)) == "altered_dependency_bytes"


def test_a_removed_line_is_caught(tmp_path: Path) -> None:
    record = w.export_requirements(
        repo_root=tmp_path,
        out_path=tmp_path / "requirements.txt",
        packages=["alpha", "beta"],
        run=fake_export_run([]),
    )
    altered = record.text.splitlines(keepends=True)[1]
    assert code_of(lambda: w.verify_requirements(altered, record)) == "altered_dependency_bytes"


def test_a_lost_hash_is_caught(tmp_path: Path) -> None:
    record = w.export_requirements(
        repo_root=tmp_path,
        out_path=tmp_path / "requirements.txt",
        packages=["alpha"],
        run=fake_export_run([]),
    )
    altered = re.sub(r" --hash=\S+", "", record.text, count=1)
    assert code_of(lambda: w.verify_requirements(altered, record)) == "missing_hash_coverage"


# --------------------------------------------------------------------------- #
# the declared nine, the real repository and the real lock
# --------------------------------------------------------------------------- #

#: The nine workspace wheels the stack image installs, with the extras each is
#: built with. This is the export contract, mirrored from ``STACK_PACKAGES`` in
#: ``scripts/package_r5_image_inputs.py``; the tests below hold both the
#: synthetic build path and the real pyprojects to it.
STACK_MEMBERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("digibase", ()),
    ("digikey", ()),
    ("digitrace", ("tracing",)),
    ("digillm", ()),
    ("digigraph", ("mcp",)),
    ("digifetch", ()),
    ("digibot", ()),
    ("digisearch", ("server", "ingestion", "chroma", "web-search", "embedding-multilingual")),
    ("digivault", ("service",)),
)

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]


def stack_pyproject(name: str, extras: tuple[str, ...]) -> bytes:
    """A minimal but real setuptools project, one module, declared extras."""
    lines = [
        "[build-system]",
        'requires = ["setuptools>=61"]',
        'build-backend = "setuptools.build_meta"',
        "",
        "[project]",
        f'name = "{name}"',
        'version = "0.1.0"',
        'requires-python = ">=3.12"',
    ]
    if extras:
        lines += ["", "[project.optional-dependencies]"]
        lines += [f"{extra.replace('-', '_')} = []" for extra in extras]
    lines += ["", "[tool.setuptools]", f'packages = ["{name}"]', ""]
    return "\n".join(lines).encode()


def nine_member_workspace() -> tuple[dict[str, bytes], list[SimpleNamespace]]:
    files: dict[str, bytes] = {}
    members: list[SimpleNamespace] = []
    for name, extras in STACK_MEMBERS:
        directory = f"packages/{name}"
        files[f"{directory}/pyproject.toml"] = stack_pyproject(name, extras)
        files[f"{directory}/{name}/__init__.py"] = b"VALUE = 1\n"
        members.append(SimpleNamespace(name=name, version="0.1.0", extras=extras, path=directory))
    return files, members


@requires_the_real_backend
def test_builds_the_declared_nine_members(tmp_path: Path) -> None:
    """Nine tiny packages, two real builds each, byte identical across runs.

    ``build_wheels`` already refuses a member whose two passes differ; building
    the whole set a second time proves the artefacts handed over are stable, not
    just the passes inside one call.
    """
    files, members = nine_member_workspace()
    calls: list[list[str]] = []

    def recording_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(list(cmd))
        return subprocess.run(cmd, **kwargs)

    release = SimpleNamespace(commit_time=1_700_000_000)
    first = w.build_wheels(
        release,
        tmp_path / "repo",
        members,
        SimpleNamespace(),
        tmp_path / "dist-1",
        source=TreeSource(files),
        run=recording_run,
    )

    assert [cmd[:2] for cmd in calls] == [["uv", "build"]] * 18
    assert len(first) == 9
    assert [artifact.name for artifact in first] == sorted(name for name, _ in STACK_MEMBERS)
    declared = dict(STACK_MEMBERS)
    for artifact in first:
        assert artifact.path.exists()
        assert artifact.path == tmp_path / "dist-1" / artifact.filename
        assert artifact.version == "0.1.0"
        assert artifact.tag == "py3-none-any"
        assert artifact.extras == tuple(sorted(declared[artifact.name]))

    second = w.build_wheels(
        release,
        tmp_path / "repo",
        members,
        SimpleNamespace(),
        tmp_path / "dist-2",
        source=TreeSource(files),
    )

    assert [artifact.sha256 for artifact in second] == [artifact.sha256 for artifact in first]


def test_member_count_other_than_nine_is_refused(tmp_path: Path) -> None:
    files, member = synthetic_package()

    def never(cmd, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("no build may start when the count is wrong")

    release = SimpleNamespace(commit_time=1_700_000_000)
    for count in (8, 10):
        members = SimpleNamespace(wheels=[member] * count)
        with pytest.raises(w.WheelError) as excinfo:
            w.build_wheels(
                release,
                tmp_path,
                members,
                SimpleNamespace(),
                tmp_path / "dist",
                source=TreeSource(files),
                run=never,
            )
        assert excinfo.value.code == "wheel_count_mismatch"


def test_workspace_declares_the_nine_wheel_members() -> None:
    """Anchor "nine" to the real pyprojects, without importing L2."""
    root = tomllib.loads((WORKSPACE_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = [Path(entry).name for entry in root["tool"]["uv"]["workspace"]["members"]]

    assert len(STACK_MEMBERS) == 9
    assert len({name for name, _ in STACK_MEMBERS}) == 9
    for name, extras in STACK_MEMBERS:
        assert name in declared, name
        project = tomllib.loads(
            (WORKSPACE_ROOT / name / "pyproject.toml").read_text(encoding="utf-8")
        )
        assert project["project"]["name"] == name
        available = project["project"].get("optional-dependencies", {})
        for extra in extras:
            assert extra in available, f"{name} has no {extra} extra"
    # Three members are deliberately not stack wheels: digiquant runs its own
    # image, digiskills and digivoice are not installed by the stack image.
    assert set(declared) - {name for name, _ in STACK_MEMBERS} == {
        "digiquant",
        "digiskills",
        "digivoice",
    }


@requires_the_real_backend
def test_exports_the_real_workspace_lock(tmp_path: Path) -> None:
    """One real package, the real frozen lock, no editable or URL line."""
    record = w.export_requirements(
        repo_root=WORKSPACE_ROOT,
        out_path=tmp_path / "requirements.txt",
        packages=["digisearch"],
    )

    written = (tmp_path / "requirements.txt").read_text(encoding="utf-8")
    lines = written.splitlines()
    assert lines
    assert written == record.text
    for line in lines:
        assert not line.startswith("-"), line
        assert "@ file:" not in line and "@ http" not in line, line
        assert "git+" not in line, line
        assert re.search(r"--hash=sha256:[0-9a-f]{64}", line), line
    assert record.sha256 == hashlib.sha256(written.encode()).hexdigest()
    w.verify_requirements(written, record)

    line = lines[0]
    start = line.index("sha256:") + len("sha256:")
    replacement = "0" if line[start] != "0" else "1"
    altered_line = line[:start] + replacement + line[start + 1 :]
    altered = written.replace(line, altered_line)
    assert altered_line != line
    assert code_of(lambda: w.verify_requirements(altered, record)) == "altered_dependency_bytes"
