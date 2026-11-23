"""Tests for ``scripts/r0_export/toolchain.py`` (R0 export, leaf 4).

An export is only reproducible if every tool that produced it is identified.
The interesting behaviour is therefore what must be REFUSED:

* a tool whose version is not the pin (exit 1);
* a tool whose executable digest is not the pin (exit 1);
* a tool the lock names but the host does not provide (exit 2);
* a platform the lock does not cover (exit 2);
* a builder reference that is a tag, not a digest (exit 1).

The happy path uses fake executables built here, never the host's real
toolchain, so the suite passes on any machine and on CI.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tomllib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from r0_export import toolchain as tc

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
LOCK_FILE = REPO_ROOT / "config" / "r0-export-toolchain.json"

EXPECTED_CODES = frozenset(
    {
        "toolchain_invalid",
        "unsupported_platform",
        "missing_tool",
        "version_mismatch",
        "digest_mismatch",
        "builder_not_pinned",
    }
)


def _fake_tool(directory: Path, name: str, version: str) -> Path:
    """A POSIX script that prints ``<name> <version>`` and nothing else."""
    path = directory / name
    path.write_text(f"#!/bin/sh\necho '{name} {version}'\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _lock_for(platform: str, tools: dict[str, tuple[Path, str]]) -> dict:
    return {
        "schema": "r0-export-toolchain/1",
        "platforms": {
            platform: {
                "tools": {
                    name: {"version": version, "sha256": _digest(path)}
                    for name, (path, version) in tools.items()
                },
                "builder": {"kind": "host"},
            }
        },
    }


def _which_from(mapping: dict[str, Path]):
    return lambda name: str(mapping[name]) if name in mapping else None


def test_error_codes_are_exactly_the_declared_set() -> None:
    assert tc.ERROR_CODES == EXPECTED_CODES


def test_fake_tools_matching_the_lock_pass_and_are_recorded(tmp_path: Path) -> None:
    py = _fake_tool(tmp_path, "python3", "3.12.11")
    uv = _fake_tool(tmp_path, "uv", "0.10.2")
    lock = _lock_for("test-linux-x86_64", {"python3": (py, "3.12.11"), "uv": (uv, "0.10.2")})

    chain = tc.verify_toolchain(
        lock,
        platform="test-linux-x86_64",
        which=_which_from({"python3": py, "uv": uv}),
    )

    assert chain.platform == "test-linux-x86_64"
    assert [tool.name for tool in chain.tools] == ["python3", "uv"]
    recorded = chain.tool("python3")
    assert recorded.version == "3.12.11"
    assert recorded.sha256 == _digest(py)
    assert recorded.path == str(py)
    assert chain.builder == {"kind": "host"}
    # The recorded chain is what the contract carries, so it must serialise.
    assert json.loads(json.dumps(chain.as_json()))["tools"][0]["sha256"] == _digest(py)


def test_version_mismatch_exits_1(tmp_path: Path) -> None:
    py = _fake_tool(tmp_path, "python3", "3.12.10")
    lock = _lock_for("test-linux-x86_64", {"python3": (py, "3.12.11")})

    with pytest.raises(tc.ToolchainError) as caught:
        tc.verify_toolchain(lock, platform="test-linux-x86_64", which=_which_from({"python3": py}))

    assert caught.value.code == "version_mismatch"
    assert caught.value.exit_code == 1


def test_digest_mismatch_exits_1(tmp_path: Path) -> None:
    py = _fake_tool(tmp_path, "python3", "3.12.11")
    lock = _lock_for("test-linux-x86_64", {"python3": (py, "3.12.11")})
    lock["platforms"]["test-linux-x86_64"]["tools"]["python3"]["sha256"] = "0" * 64

    with pytest.raises(tc.ToolchainError) as caught:
        tc.verify_toolchain(lock, platform="test-linux-x86_64", which=_which_from({"python3": py}))

    assert caught.value.code == "digest_mismatch"
    assert caught.value.exit_code == 1


def test_missing_tool_exits_2(tmp_path: Path) -> None:
    py = _fake_tool(tmp_path, "python3", "3.12.11")
    lock = _lock_for("test-linux-x86_64", {"python3": (py, "3.12.11")})

    with pytest.raises(tc.ToolchainError) as caught:
        tc.verify_toolchain(lock, platform="test-linux-x86_64", which=_which_from({}))

    assert caught.value.code == "missing_tool"
    assert caught.value.exit_code == 2


def test_unsupported_platform_exits_2(tmp_path: Path) -> None:
    py = _fake_tool(tmp_path, "python3", "3.12.11")
    lock = _lock_for("test-linux-x86_64", {"python3": (py, "3.12.11")})

    with pytest.raises(tc.ToolchainError) as caught:
        tc.verify_toolchain(lock, platform="plan9-sparc", which=_which_from({"python3": py}))

    assert caught.value.code == "unsupported_platform"
    assert caught.value.exit_code == 2


def test_builder_tag_reference_is_refused(tmp_path: Path) -> None:
    py = _fake_tool(tmp_path, "python3", "3.12.11")
    lock = _lock_for("test-linux-x86_64", {"python3": (py, "3.12.11")})
    lock["platforms"]["test-linux-x86_64"]["builder"] = {"kind": "image", "ref": "python:3.12"}

    with pytest.raises(tc.ToolchainError) as caught:
        tc.verify_toolchain(lock, platform="test-linux-x86_64", which=_which_from({"python3": py}))

    assert caught.value.code == "builder_not_pinned"
    assert caught.value.exit_code == 1


def test_builder_digest_is_accepted(tmp_path: Path) -> None:
    py = _fake_tool(tmp_path, "python3", "3.12.11")
    lock = _lock_for("test-linux-x86_64", {"python3": (py, "3.12.11")})
    digest = "sha256:" + "a" * 64
    lock["platforms"]["test-linux-x86_64"]["builder"] = {"kind": "image", "ref": digest}

    chain = tc.verify_toolchain(
        lock, platform="test-linux-x86_64", which=_which_from({"python3": py})
    )

    assert chain.builder == {"kind": "image", "ref": digest}


def test_unset_builder_records_host(tmp_path: Path) -> None:
    py = _fake_tool(tmp_path, "python3", "3.12.11")
    lock = _lock_for("test-linux-x86_64", {"python3": (py, "3.12.11")})
    del lock["platforms"]["test-linux-x86_64"]["builder"]

    chain = tc.verify_toolchain(
        lock, platform="test-linux-x86_64", which=_which_from({"python3": py})
    )

    assert chain.builder == {"kind": "host"}


def test_v_prefixed_version_output_matches_the_pin(tmp_path: Path) -> None:
    """``node`` prints ``v26.10.0``; the pin is ``26.10.0`` and both are the same."""
    path = tmp_path / "node"
    path.write_text("#!/bin/sh\necho 'v26.10.0'\n", encoding="utf-8")
    path.chmod(0o755)
    lock = _lock_for("test-linux-x86_64", {"node": (path, "26.10.0")})

    chain = tc.verify_toolchain(
        lock, platform="test-linux-x86_64", which=_which_from({"node": path})
    )

    assert chain.tool("node").version == "26.10.0"


def test_builder_env_digest_is_recorded(tmp_path: Path) -> None:
    py = _fake_tool(tmp_path, "python3", "3.12.11")
    lock = _lock_for("test-linux-x86_64", {"python3": (py, "3.12.11")})
    digest = "sha256:" + "b" * 64

    chain = tc.verify_toolchain(
        lock,
        platform="test-linux-x86_64",
        which=_which_from({"python3": py}),
        env={tc.BUILDER_ENV: digest},
    )

    assert chain.builder == {"kind": "image", "ref": digest}


def test_builder_env_tag_is_refused(tmp_path: Path) -> None:
    py = _fake_tool(tmp_path, "python3", "3.12.11")
    lock = _lock_for("test-linux-x86_64", {"python3": (py, "3.12.11")})

    with pytest.raises(tc.ToolchainError) as caught:
        tc.verify_toolchain(
            lock,
            platform="test-linux-x86_64",
            which=_which_from({"python3": py}),
            env={tc.BUILDER_ENV: "ubuntu:24.04"},
        )

    assert caught.value.code == "builder_not_pinned"
    assert caught.value.exit_code == 1


def test_current_platform_has_an_os_and_an_arch() -> None:
    value = tc.current_platform()
    os_name, _, arch = value.partition("-")
    assert os_name and arch and " " not in value


def test_committed_lock_entries_are_well_formed() -> None:
    """Every declared platform must be complete; no host assumption here.

    A CI host's platform has no entry on purpose until its digests are read
    from that builder, and ``verify_toolchain`` refuses it with exit 2.
    """
    lock = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
    assert lock["schema"] == "r0-export-toolchain/1"
    assert lock["platforms"], "the committed lock must pin at least one platform"
    for platform, entry in lock["platforms"].items():
        assert platform == f"{platform.partition('-')[0]}-{platform.partition('-')[2]}"
        assert entry["tools"], platform
        for name, pin in entry["tools"].items():
            assert name
            assert pin["version"]
            assert len(pin["sha256"]) == 64
        if entry.get("builder", {"kind": "host"})["kind"] == "image":
            assert tc._DIGEST.fullmatch(entry["builder"]["ref"]), platform


def test_committed_lock_pins_darwin_arm64() -> None:
    lock = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
    assert "darwin-arm64" in lock["platforms"]


def test_lock_setuptools_equals_the_uv_lock_pin() -> None:
    lock = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
    with (REPO_ROOT / "uv.lock").open("rb") as handle:
        uv_lock = tomllib.load(handle)
    pinned = {
        package["name"]: package["version"]
        for package in uv_lock.get("package", [])
        if package.get("name") in {"setuptools", "wheel"}
    }
    backends = lock["python_backends"]
    assert backends["setuptools"] == pinned["setuptools"]
    # ``wheel`` is not in uv.lock, so the lock itself carries the exact pin.
    assert isinstance(backends["wheel"], str) and backends["wheel"][0].isdigit()
