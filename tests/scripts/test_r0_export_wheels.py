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
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from r0_export import inventory as inv
from r0_export import wheels as w

pytestmark = pytest.mark.unit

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


def test_output_is_sorted_and_newline_terminated() -> None:
    zeta = requirement("zeta", "1.0.0")
    alpha = requirement("alpha", "2.0.0")
    merged = w.merge_requirements([[zeta, alpha]])
    assert merged == f"{alpha}\n{zeta}\n"


# --------------------------------------------------------------------------- #
# hash-pinned export and verification
# --------------------------------------------------------------------------- #

EXPORT_HELP = "Usage: uv export [OPTIONS]\n  --no-hashes  Omit hashes\n"
ALPHA_LINE = requirement("alpha", "1.0.0")
BETA_LINE = requirement("beta", "2.0.0", marker='python_version >= "3.12"')
EXPORT_TEXT = {
    "alpha": f"# generated\nalpha==1.0.0 \\\n    --hash={digest('alpha-1.0.0')}\n",
    "beta": (f'beta==2.0.0 ; python_version >= "3.12" \\\n    --hash={digest("beta-2.0.0")}\n'),
}


def fake_export_run(calls: list[list[str]]):  # type: ignore[no-untyped-def]
    def run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(list(cmd))
        if "--help" in cmd:
            return SimpleNamespace(returncode=0, stdout=EXPORT_HELP, stderr="")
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
# waits on L2/L3/L4 — written last, skipped until those modules merge
# --------------------------------------------------------------------------- #


@pytest.mark.skip(reason="waits on L2/L3/L4")
def test_builds_the_real_nine_members(tmp_path: Path) -> None: ...


@pytest.mark.skip(reason="waits on L2/L3/L4")
def test_uses_the_real_toolchain_lock(tmp_path: Path) -> None: ...


@pytest.mark.skip(reason="waits on L2/L3/L4")
def test_reads_a_real_signed_release(tmp_path: Path) -> None: ...


@pytest.mark.skip(reason="waits on L2/L3/L4")
def test_exports_the_real_workspace_lock(tmp_path: Path) -> None: ...
