"""Tests for ``scripts/r0_export/inventory.py`` (R0 export, leaf 1).

The inventory is the one primitive every later R0 export artifact is described
with, and R5 re-implements it independently from the golden vectors, so the
interesting behaviour is what it must REFUSE:

* a path that could land outside the destination, or two members that would
  land on the same destination (case folding, implicit directories);
* a path error hidden by ``strip_components`` (the prefix must be checked
  before it is stripped);
* links, devices and other non-regular members;
* a malformed archive reported as a typed error rather than a stray exception;
* an error message that carries file content.

Archives are only ever read in place; no test extracts anything.
"""

from __future__ import annotations

import bz2
import gzip
import hashlib
import io
import json
import lzma
import os
import stat
import struct
import subprocess
import sys
import tarfile
import tracemalloc
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from r0_export import CONTRACT_VERSION
from r0_export import inventory as inv
from r0_export.inventory import (
    ERROR_CODES,
    Entry,
    InventoryError,
    canonical_inventory_json,
    inventory_from_dir,
    inventory_from_tar,
    inventory_from_zip,
    sha256_file,
    tree_digest,
    validate_member_path,
)

pytestmark = pytest.mark.unit

GOLDEN = Path(__file__).parent / "fixtures" / "r0_export" / "inventory_golden.json"
EMPTY_SHA = hashlib.sha256(b"").hexdigest()


# --------------------------------------------------------------------------- #
# builders
# --------------------------------------------------------------------------- #


def write_tree(root: Path, files: dict[str, bytes | tuple[bytes, int]]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for rel, spec in files.items():
        data, mode = spec if isinstance(spec, tuple) else (spec, 0o644)
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(mode)
    return root


@dataclass
class T:
    """One tar member."""

    name: str
    data: bytes = b""
    type: bytes = tarfile.REGTYPE
    mode: int = 0o644
    linkname: str = ""


def make_tar(
    path: Path,
    members: list[T],
    *,
    gz: bool = False,
    fmt: int = tarfile.PAX_FORMAT,
) -> Path:
    with tarfile.open(path, "w:gz" if gz else "w", format=fmt) as tf:
        for m in members:
            info = tarfile.TarInfo(m.name)
            info.type = m.type
            info.mode = m.mode
            info.linkname = m.linkname
            info.mtime = 0
            has_data = m.type == tarfile.REGTYPE and bool(m.data)
            info.size = len(m.data) if has_data else 0
            tf.addfile(info, io.BytesIO(m.data) if has_data else None)
    return path


@dataclass
class Z:
    """One zip member. ``kind`` is the ``st_mode`` file-type bits."""

    name: str
    data: bytes = b""
    mode: int = 0o644
    kind: int = stat.S_IFREG


def make_zip(path: Path, members: list[Z]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for m in members:
            info = zipfile.ZipInfo(m.name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (m.kind | m.mode) << 16
            zf.writestr(info, m.data)
    return path


def tar_files(path: Path, files: dict[str, bytes | tuple[bytes, int]], prefix: str = "") -> Path:
    members = []
    for rel, spec in files.items():
        data, mode = spec if isinstance(spec, tuple) else (spec, 0o644)
        members.append(T(prefix + rel, data, mode=mode))
    return make_tar(path, members, gz=True)


def zip_files(path: Path, files: dict[str, bytes | tuple[bytes, int]]) -> Path:
    members = []
    for rel, spec in files.items():
        data, mode = spec if isinstance(spec, tuple) else (spec, 0o644)
        members.append(Z(rel, data, mode))
    return make_zip(path, members)


def code_of(call: Callable[[], object]) -> str:
    with pytest.raises(InventoryError) as excinfo:
        call()
    return excinfo.value.code


# --------------------------------------------------------------------------- #
# golden vectors
# --------------------------------------------------------------------------- #


def _vectors() -> list[dict]:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))["vectors"]


def _build_vector(root: Path, vector: dict) -> Path:
    files = {
        f["path"]: (f["content_utf8"].encode("utf-8"), int(f["mode"], 8)) for f in vector["files"]
    }
    return write_tree(root, files)


@pytest.mark.parametrize("vector", _vectors(), ids=lambda v: v["name"])
def test_golden_vector_matches_fixture(tmp_path: Path, vector: dict) -> None:
    entries = inventory_from_dir(_build_vector(tmp_path / "t", vector))
    assert canonical_inventory_json(entries) == vector["canonical_json"].encode("utf-8")
    assert not canonical_inventory_json(entries).endswith(b"\n")
    assert tree_digest(entries) == vector["tree_digest"]


def test_plan_golden_digest_is_pinned() -> None:
    """The leaf-1 plan's digest, written down independently of the fixture."""
    first = _vectors()[0]
    assert first["tree_digest"] == (
        "7bed9e07f7a9a5e55cc0967bdd611af9a0ac489690875cdfe30893ac90343394"
    )


def test_golden_vector_orders_by_utf8_bytes_not_utf16() -> None:
    """U+FF5E sorts before U+1F600 in UTF-8 bytes but after it in UTF-16."""
    vector = _vectors()[1]
    paths = [e["path"] for e in json.loads(vector["canonical_json"])]
    assert paths.index("\uff5e.txt") < paths.index("\U0001f600.txt")


def test_golden_vectors_through_every_reader(tmp_path: Path) -> None:
    for vector in _vectors():
        files = {
            f["path"]: (f["content_utf8"].encode("utf-8"), int(f["mode"], 8))
            for f in vector["files"]
        }
        tgz = tar_files(tmp_path / "v.tgz", files, prefix="package/")
        zp = zip_files(tmp_path / "v.zip", files)
        assert tree_digest(inventory_from_tar(tgz, strip_components=1)) == vector["tree_digest"]
        assert tree_digest(inventory_from_zip(zp)) == vector["tree_digest"]


def test_golden_rejected_paths_use_the_documented_codes() -> None:
    cases = json.loads(GOLDEN.read_text(encoding="utf-8"))["rejected_paths"]
    assert cases
    for case in cases:
        assert code_of(lambda p=case["path"]: validate_member_path(p)) == case["code"], case


def test_contract_version_is_one() -> None:
    assert CONTRACT_VERSION == "1"


# --------------------------------------------------------------------------- #
# normalisation
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        (0o600, "0644"),
        (0o640, "0644"),
        (0o664, "0644"),
        (0o444, "0644"),
        (0o700, "0755"),
        (0o750, "0755"),
        (0o775, "0755"),
    ],
)
def test_mode_normalization(tmp_path: Path, mode: int, expected: str) -> None:
    root = write_tree(tmp_path / "t", {"f": (b"x", mode)})
    (entry,) = inventory_from_dir(root)
    assert entry.mode == expected
    tgz = make_tar(tmp_path / "m.tgz", [T("f", b"x", mode=mode)], gz=True)
    assert inventory_from_tar(tgz)[0].mode == expected
    zp = make_zip(tmp_path / "m.zip", [Z("f", b"x", mode=mode)])
    assert inventory_from_zip(zp)[0].mode == expected


def test_execute_only_mode_normalizes_from_archive_metadata(tmp_path: Path) -> None:
    """0100 is owner-execute. Archives record that bit; a directory read must not."""
    tgz = make_tar(tmp_path / "m.tgz", [T("f", b"x", mode=0o100)], gz=True)
    zp = make_zip(tmp_path / "m.zip", [Z("f", b"x", mode=0o100)])
    assert inventory_from_tar(tgz)[0].mode == "0755"
    assert inventory_from_zip(zp)[0].mode == "0755"


def test_unreadable_directory_entry_is_refused_without_metadata_changes(tmp_path: Path) -> None:
    """A mode the process cannot read is an OS error. The inode stays as it was."""
    root = write_tree(tmp_path / "t", {"f": (b"x", 0o644)})
    target = root / "f"
    target.chmod(0o100)
    before = target.stat()
    if os.access(target, os.R_OK):
        # Root and ACL grants can make an execute-only file readable.
        (entry,) = inventory_from_dir(root)
        assert (entry.path, entry.mode, entry.size) == ("f", "0755", 1)
    else:
        with pytest.raises(PermissionError):
            inventory_from_dir(root)
    after = target.stat()
    assert stat.S_IMODE(after.st_mode) == 0o100
    assert after.st_ctime_ns == before.st_ctime_ns
    assert after.st_mtime_ns == before.st_mtime_ns
    assert after.st_ino == before.st_ino


def test_readable_directory_inventory_does_not_touch_file_metadata(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "t", {"f": (b"x", 0o640), "d/g": (b"y", 0o755)})
    before = {path: path.stat() for path in (root / "f", root / "d", root / "d" / "g")}
    entries = inventory_from_dir(root)
    assert [(e.path, e.mode) for e in entries] == [("d/g", "0755"), ("f", "0644")]
    for path, old in before.items():
        now = path.stat()
        assert stat.S_IMODE(now.st_mode) == stat.S_IMODE(old.st_mode)
        assert now.st_ctime_ns == old.st_ctime_ns
        assert now.st_mtime_ns == old.st_mtime_ns
        assert now.st_ino == old.st_ino


def test_zip_without_unix_mode_is_0644(tmp_path: Path) -> None:
    path = tmp_path / "fat.zip"
    with zipfile.ZipFile(path, "w") as zf:
        info = zipfile.ZipInfo("f", date_time=(1980, 1, 1, 0, 0, 0))
        info.create_system = 0
        zf.writestr(info, b"x")
    assert inventory_from_zip(path)[0].mode == "0644"


def test_entry_to_json_keys_and_defaults() -> None:
    entry = Entry(path="a", size=1, sha256="0" * 64, mode="0644")
    assert entry.type == "file"
    assert list(entry.to_json()) == ["mode", "path", "sha256", "size", "type"] or set(
        entry.to_json()
    ) == {"mode", "path", "sha256", "size", "type"}


def test_digest_ignores_walk_order_and_mtime(tmp_path: Path) -> None:
    names = ["a.txt", "b/c.txt", "b/a.txt", "z"]
    one = tmp_path / "one"
    two = tmp_path / "two"
    for i, name in enumerate(names):
        write_tree(one, {name: name.encode()})
        os.utime(one / name, (1_000_000_000 + i, 1_000_000_000 + i))
    for i, name in enumerate(reversed(names)):
        write_tree(two, {name: name.encode()})
        os.utime(two / name, (1_700_000_000 + i, 1_700_000_000 + i))
    assert tree_digest(inventory_from_dir(one)) == tree_digest(inventory_from_dir(two))


def test_digest_ignores_input_order_of_entries() -> None:
    a = Entry("a", 1, "1" * 64, "0644")
    b = Entry("b", 2, "2" * 64, "0755")
    assert canonical_inventory_json([a, b]) == canonical_inventory_json([b, a])


def test_dir_tar_zip_agree_and_hash_transport_bytes(tmp_path: Path) -> None:
    files = {
        "a.txt": b"alpha\n",
        "bin/run.sh": (b"#!/bin/sh\n", 0o755),
        "deep/er/x": b"x",
    }
    root = write_tree(tmp_path / "t", files)
    tgz = tar_files(tmp_path / "p.tgz", files, prefix="package/")
    zp = zip_files(tmp_path / "p.zip", files)
    digest = tree_digest(inventory_from_dir(root))
    assert tree_digest(inventory_from_tar(tgz, strip_components=1)) == digest
    assert tree_digest(inventory_from_zip(zp)) == digest
    for archive in (tgz, zp):
        assert sha256_file(archive) == hashlib.sha256(archive.read_bytes()).hexdigest()
        assert sha256_file(archive) != digest


def test_tar_compression_variants_agree(tmp_path: Path) -> None:
    members = [T("a", b"1"), T("d/b", b"2")]
    plain = make_tar(tmp_path / "p.tar", members)
    gz = make_tar(tmp_path / "p.tgz", members, gz=True)
    assert inventory_from_tar(plain) == inventory_from_tar(gz)


def test_explicit_and_empty_directories_are_not_entries(tmp_path: Path) -> None:
    (tmp_path / "t" / "empty").mkdir(parents=True)
    write_tree(tmp_path / "t", {"d/f": b"x"})
    assert [e.path for e in inventory_from_dir(tmp_path / "t")] == ["d/f"]
    tgz = make_tar(
        tmp_path / "d.tgz",
        [T("d", type=tarfile.DIRTYPE, mode=0o755), T("d/f", b"x"), T("e", type=tarfile.DIRTYPE)],
        gz=True,
    )
    assert [e.path for e in inventory_from_tar(tgz)] == ["d/f"]


def test_empty_file_has_empty_sha(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "t", {"e": b""})
    (entry,) = inventory_from_dir(root)
    assert (entry.size, entry.sha256) == (0, EMPTY_SHA)


def test_path_length_limits(tmp_path: Path) -> None:
    assert code_of(lambda: validate_member_path("x" * 256)) == "invalid_path"
    assert validate_member_path("x" * 255) == "x" * 255
    assert code_of(lambda: validate_member_path("/".join(["a"] * 129))) == "invalid_path"
    assert validate_member_path("/".join(["a"] * 128))
    assert code_of(lambda: validate_member_path("/".join(["a" * 255] * 17))) == "invalid_path"


# --------------------------------------------------------------------------- #
# streaming
# --------------------------------------------------------------------------- #

BIG = 24 * 1024 * 1024


def _peak(call: Callable[[], object]) -> int:
    tracemalloc.start()
    try:
        call()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def test_hashing_streams_instead_of_loading_whole_payloads(tmp_path: Path) -> None:
    payload = b"\x00" * BIG
    expected = hashlib.sha256(payload).hexdigest()
    root = tmp_path / "t"
    root.mkdir()
    (root / "big").write_bytes(payload)
    tgz = make_tar(tmp_path / "b.tar", [T("big", payload)])
    zp = make_zip(tmp_path / "b.zip", [Z("big", payload)])
    limit = BIG // 3

    assert _peak(lambda: inventory_from_dir(root)) < limit
    assert _peak(lambda: inventory_from_tar(tgz)) < limit
    assert _peak(lambda: inventory_from_zip(zp)) < limit
    assert _peak(lambda: sha256_file(tgz)) < limit
    assert inventory_from_dir(root)[0].sha256 == expected
    assert inventory_from_tar(tgz)[0].sha256 == expected
    assert inventory_from_zip(zp)[0].sha256 == expected
    assert sha256_file(root / "big") == expected


# --------------------------------------------------------------------------- #
# paths
# --------------------------------------------------------------------------- #

BAD_PATHS = [
    ("../evil", "path_traversal"),
    ("a/../../b", "path_traversal"),
    ("a/..", "path_traversal"),
    ("..", "path_traversal"),
    ("/etc/x", "absolute_path"),
    ("C:/x", "absolute_path"),
    ("a\\b", "invalid_path"),
    ("a//b", "invalid_path"),
    ("./a", "invalid_path"),
    ("a/./b", "invalid_path"),
    ("a\x01b", "invalid_path"),
    ("e\u0301.txt", "invalid_path"),
]


@pytest.mark.parametrize(("name", "code"), BAD_PATHS)
def test_rejects_bad_paths_in_tar_and_zip(tmp_path: Path, name: str, code: str) -> None:
    tgz = make_tar(tmp_path / "b.tgz", [T(name, b"x")], gz=True)
    assert code_of(lambda: inventory_from_tar(tgz)) == code
    zp = make_zip(tmp_path / "b.zip", [Z(name, b"x")])
    assert code_of(lambda: inventory_from_zip(zp)) == code


def test_rejects_nul_in_zip_member_name(tmp_path: Path) -> None:
    """zipfile truncates ``filename`` at NUL; ``orig_filename`` must be what is checked."""
    path = make_zip(tmp_path / "nul.zip", [Z("aXb", b"x")])
    path.write_bytes(path.read_bytes().replace(b"aXb", b"a\x00b"))
    assert code_of(lambda: inventory_from_zip(path)) == "invalid_path"


def test_rejects_non_utf8_tar_name(tmp_path: Path) -> None:
    path = make_tar(tmp_path / "u.tar", [T("bad\udcffname", b"x")], fmt=tarfile.GNU_FORMAT)
    assert code_of(lambda: inventory_from_tar(path)) == "invalid_path"


def test_rejects_regular_tar_member_with_trailing_slash(tmp_path: Path) -> None:
    path = make_tar(tmp_path / "s.tar", [T("a/", b"x")])
    assert code_of(lambda: inventory_from_tar(path)) == "invalid_path"


def test_rejects_non_ascii_zip_name_without_utf8_flag(tmp_path: Path) -> None:
    """Extractors disagree on the encoding of such a name, so it is not a stable identity."""
    path = tmp_path / "cp437.zip"
    with zipfile.ZipFile(path, "w") as zf:
        # ASCII placeholder, same length as the CP437 name, so the UTF-8 flag
        # stays off and the central-directory offsets stay valid. 0x82 is é.
        info = zipfile.ZipInfo("cafX", date_time=(1980, 1, 1, 0, 0, 0))
        zf.writestr(info, b"x")
    path.write_bytes(path.read_bytes().replace(b"cafX", b"caf\x82"))
    assert code_of(lambda: inventory_from_zip(path)) == "invalid_path"


def test_zip_with_utf8_flag_accepts_non_ascii(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "u.zip", [Z("caf\u00e9.txt", b"x")])
    assert inventory_from_zip(path)[0].path == "caf\u00e9.txt"


def test_rejects_zip_unicode_path_extra_field(tmp_path: Path) -> None:
    """0x7075 lets another extractor see a different name than the one hashed here."""
    path = tmp_path / "up.zip"
    with zipfile.ZipFile(path, "w") as zf:
        info = zipfile.ZipInfo("a", date_time=(1980, 1, 1, 0, 0, 0))
        info.extra = struct.pack("<HHB", 0x7075, 5, 1) + b"\0\0\0\0"
        zf.writestr(info, b"x")
    assert code_of(lambda: inventory_from_zip(path)) == "unsupported_member"


@pytest.mark.parametrize("strip", [0, 1, 2])
@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("../package/x", "path_traversal"),
        ("package/../../x", "path_traversal"),
        ("package/../x", "path_traversal"),
        ("../../package/x", "path_traversal"),
        ("/package/x", "absolute_path"),
        ("package/..", "path_traversal"),
        ("./package/x", "invalid_path"),
        ("package//x", "invalid_path"),
        ("package\\x", "invalid_path"),
        ("pack\x00age/x", "invalid_path"),
    ],
)
def test_path_errors_are_found_before_strip_components(
    tmp_path: Path, strip: int, name: str, code: str
) -> None:
    """A traversal living in the stripped prefix must not disappear with it."""
    tgz = make_tar(tmp_path / "s.tgz", [T("package/ok", b"1"), T(name, b"x")], gz=True)
    assert code_of(lambda: inventory_from_tar(tgz, strip_components=strip)) == code


def test_prefix_traversal_in_a_directory_member_is_rejected(tmp_path: Path) -> None:
    tgz = make_tar(
        tmp_path / "d.tgz",
        [T("../package/", type=tarfile.DIRTYPE), T("../package/x", b"x")],
        gz=True,
    )
    assert code_of(lambda: inventory_from_tar(tgz, strip_components=1)) == "path_traversal"


def test_traversal_named_link_member_is_a_path_error_not_a_link_error(tmp_path: Path) -> None:
    tgz = make_tar(
        tmp_path / "l.tgz",
        [T("../l", type=tarfile.SYMTYPE, linkname="x")],
        gz=True,
    )
    assert code_of(lambda: inventory_from_tar(tgz, strip_components=1)) == "path_traversal"


def test_strip_components_semantics(tmp_path: Path) -> None:
    tgz = make_tar(
        tmp_path / "s.tgz",
        [T("package", type=tarfile.DIRTYPE), T("package/a", b"1"), T("package/d/b", b"2")],
        gz=True,
    )
    assert [e.path for e in inventory_from_tar(tgz, strip_components=1)] == ["a", "d/b"]
    deep = make_tar(tmp_path / "s2.tgz", [T("a", b"1")], gz=True)
    assert code_of(lambda: inventory_from_tar(deep, strip_components=1)) == "invalid_path"
    for bad in (-1, True, 1.5):
        with pytest.raises((ValueError, TypeError)):
            inventory_from_tar(deep, strip_components=bad)  # type: ignore[arg-type]


def test_validate_member_path_returns_valid_paths() -> None:
    assert validate_member_path("a/b.txt") == "a/b.txt"
    assert validate_member_path("caf\u00e9/x") == "caf\u00e9/x"


# --------------------------------------------------------------------------- #
# collisions
# --------------------------------------------------------------------------- #


def test_rejects_duplicate_member_names(tmp_path: Path) -> None:
    tgz = make_tar(tmp_path / "d.tgz", [T("a", b"1"), T("a", b"2")], gz=True)
    assert code_of(lambda: inventory_from_tar(tgz)) == "duplicate_path"
    zp = make_zip(tmp_path / "d.zip", [Z("a", b"1"), Z("a", b"2")])
    assert code_of(lambda: inventory_from_zip(zp)) == "duplicate_path"


@pytest.mark.parametrize(
    ("one", "two"),
    [
        ("A.txt", "a.txt"),
        ("d/A.txt", "d/a.txt"),
        ("\u00df.txt", "ss.txt"),  # casefold("ß") == "ss"
        ("D/x", "d/x"),
    ],
)
def test_rejects_case_and_casefold_collisions(tmp_path: Path, one: str, two: str) -> None:
    tgz = make_tar(tmp_path / "c.tgz", [T(one, b"1"), T(two, b"2")], gz=True)
    assert code_of(lambda: inventory_from_tar(tgz)) == "duplicate_path"
    zp = make_zip(tmp_path / "c.zip", [Z(one, b"1"), Z(two, b"2")])
    assert code_of(lambda: inventory_from_zip(zp)) == "duplicate_path"


@contextmanager
def _directory_with_distinct_casefold_pair(tmp_path: Path) -> Iterator[Path]:
    """A directory that holds both ``ß.txt`` and ``ss.txt`` as two files.

    Python casefold maps U+00DF to ``ss``. A case-insensitive APFS volume
    folds those names into one entry, so the collision is not stored there.
    ext4 and a case-sensitive volume keep both, which is what this checks.
    """
    root = tmp_path / "t"
    root.mkdir()
    (root / "\u00df.txt").write_bytes(b"1")
    try:
        fd = os.open(root / "ss.txt", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        root = None
    else:
        os.write(fd, b"2")
        os.close(fd)
        yield root
        return

    volume = f"r0inv{os.getpid()}"
    image = tmp_path / "cs.dmg"
    subprocess.run(
        [
            "hdiutil",
            "create",
            "-size",
            "8m",
            "-fs",
            "Case-sensitive APFS",
            "-volname",
            volume,
            "-ov",
            str(image),
        ],
        check=True,
        capture_output=True,
    )
    attached = subprocess.run(
        ["hdiutil", "attach", "-nobrowse", str(image)],
        check=True,
        capture_output=True,
        text=True,
    )
    mount = next(
        (
            Path(line.split("\t")[-1].strip())
            for line in attached.stdout.splitlines()
            if "/Volumes/" in line
        ),
        None,
    )
    if mount is None or not mount.is_dir():
        raise RuntimeError("case-sensitive volume did not mount")
    try:
        tree = mount / "t"
        tree.mkdir()
        (tree / "\u00df.txt").write_bytes(b"1")
        (tree / "ss.txt").write_bytes(b"2")
        yield tree
    finally:
        subprocess.run(["hdiutil", "detach", str(mount)], check=False, capture_output=True)


def test_casefold_collision_in_a_real_directory(tmp_path: Path) -> None:
    """Two real directory entries that meet only after casefold."""
    with _directory_with_distinct_casefold_pair(tmp_path) as root:
        names = set(os.listdir(root))
        assert names == {"\u00df.txt", "ss.txt"}
        assert code_of(lambda: inventory_from_dir(root)) == "duplicate_path"


def test_collision_appears_only_after_the_prefix_is_stripped(tmp_path: Path) -> None:
    tgz = make_tar(tmp_path / "p.tgz", [T("package/a", b"1"), T("Package/A", b"2")], gz=True)
    assert code_of(lambda: inventory_from_tar(tgz, strip_components=1)) == "duplicate_path"


@pytest.mark.parametrize(
    "members",
    [
        [("a", b"1"), ("a/b", b"2")],
        [("a/b", b"2"), ("a", b"1")],
        [("x/a", b"1"), ("x/a/b/c", b"2")],
        [("A", b"1"), ("a/b", b"2")],  # implicit directory, case-folded
        [("a/b/c", b"2"), ("A/B", b"1")],
    ],
)
def test_rejects_file_directory_conflicts(tmp_path: Path, members: list[tuple[str, bytes]]) -> None:
    tgz = make_tar(tmp_path / "f.tgz", [T(n, d) for n, d in members], gz=True)
    assert code_of(lambda: inventory_from_tar(tgz)) == "file_type_conflict"
    zp = make_zip(tmp_path / "f.zip", [Z(n, d) for n, d in members])
    assert code_of(lambda: inventory_from_zip(zp)) == "file_type_conflict"


def test_rejects_explicit_directory_member_over_a_file(tmp_path: Path) -> None:
    tgz = make_tar(tmp_path / "e.tgz", [T("a", b"1"), T("a/", type=tarfile.DIRTYPE)], gz=True)
    assert code_of(lambda: inventory_from_tar(tgz)) == "file_type_conflict"
    tgz2 = make_tar(tmp_path / "e2.tgz", [T("a", type=tarfile.DIRTYPE), T("a", b"1")], gz=True)
    assert code_of(lambda: inventory_from_tar(tgz2)) == "file_type_conflict"
    zp = make_zip(
        tmp_path / "e.zip",
        [Z("a", b"1"), Z("a/", kind=stat.S_IFDIR, mode=0o755)],
    )
    assert code_of(lambda: inventory_from_zip(zp)) == "file_type_conflict"


def test_same_directory_member_twice_is_fine(tmp_path: Path) -> None:
    tgz = make_tar(
        tmp_path / "dd.tgz",
        [T("d", type=tarfile.DIRTYPE), T("d", type=tarfile.DIRTYPE), T("d/f", b"x")],
        gz=True,
    )
    assert [e.path for e in inventory_from_tar(tgz)] == ["d/f"]


def test_canonical_json_rejects_colliding_or_invalid_entries() -> None:
    good = Entry("a", 1, "1" * 64, "0644")
    assert code_of(lambda: canonical_inventory_json([good, good])) == "duplicate_path"
    assert (
        code_of(lambda: canonical_inventory_json([good, Entry("A", 1, "2" * 64, "0644")]))
        == "duplicate_path"
    )
    assert (
        code_of(lambda: canonical_inventory_json([good, Entry("a/b", 1, "2" * 64, "0644")]))
        == "file_type_conflict"
    )
    assert (
        code_of(lambda: canonical_inventory_json([Entry("../a", 1, "1" * 64, "0644")]))
        == "path_traversal"
    )
    for bad in (
        Entry("a", 1, "1" * 64, "0600"),
        Entry("a", 1, "1" * 64, "0644", type="symlink"),
        Entry("a", 1, "F" * 64, "0644"),
        Entry("a", 1, "1" * 63, "0644"),
        Entry("a", -1, "1" * 64, "0644"),
        Entry("a", True, "1" * 64, "0644"),  # type: ignore[arg-type]
    ):
        assert code_of(lambda e=bad: canonical_inventory_json([e])) == "invalid_entry"
    assert code_of(lambda: canonical_inventory_json(["nope"])) == "invalid_entry"  # type: ignore[list-item]


def test_canonical_json_of_nothing_is_an_empty_list() -> None:
    assert canonical_inventory_json([]) == b"[]"
    assert tree_digest([]) == hashlib.sha256(b"[]").hexdigest()


# --------------------------------------------------------------------------- #
# links and devices: archives
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("target", "code"),
    [
        ("../../x", "link_escape"),
        ("/etc/passwd", "link_escape"),
        ("..", "link_escape"),
        ("b", "link_unsupported"),
        ("./b", "link_unsupported"),
        ("", "link_unsupported"),
    ],
)
def test_tar_symlinks(tmp_path: Path, target: str, code: str) -> None:
    tgz = make_tar(
        tmp_path / "l.tgz",
        [T("b", b"x"), T("l", type=tarfile.SYMTYPE, linkname=target)],
        gz=True,
    )
    assert code_of(lambda: inventory_from_tar(tgz)) == code


def test_tar_symlink_escape_is_judged_after_the_prefix_is_stripped(tmp_path: Path) -> None:
    tgz = make_tar(
        tmp_path / "l.tgz",
        [T("package/b", b"x"), T("package/l", type=tarfile.SYMTYPE, linkname="../package/b")],
        gz=True,
    )
    assert code_of(lambda: inventory_from_tar(tgz, strip_components=1)) == "link_escape"


def test_tar_nested_symlink_target_resolves_from_its_own_directory(tmp_path: Path) -> None:
    ok = make_tar(
        tmp_path / "o.tgz",
        [T("d/b", b"x"), T("d/l", type=tarfile.SYMTYPE, linkname="../d/b")],
        gz=True,
    )
    assert code_of(lambda: inventory_from_tar(ok)) == "link_unsupported"
    esc = make_tar(
        tmp_path / "e.tgz",
        [T("d/l", type=tarfile.SYMTYPE, linkname="../../b")],
        gz=True,
    )
    assert code_of(lambda: inventory_from_tar(esc)) == "link_escape"


def test_tar_hardlinks_are_unsupported(tmp_path: Path) -> None:
    tgz = make_tar(
        tmp_path / "h.tgz",
        [T("b", b"x"), T("h", type=tarfile.LNKTYPE, linkname="b")],
        gz=True,
    )
    assert code_of(lambda: inventory_from_tar(tgz)) == "link_unsupported"
    esc = make_tar(tmp_path / "h2.tgz", [T("h", type=tarfile.LNKTYPE, linkname="../b")], gz=True)
    assert code_of(lambda: inventory_from_tar(esc)) == "link_escape"


@pytest.mark.parametrize("kind", [tarfile.FIFOTYPE, tarfile.CHRTYPE, tarfile.BLKTYPE])
def test_tar_devices_and_fifos_are_unsupported(tmp_path: Path, kind: bytes) -> None:
    tgz = make_tar(tmp_path / "v.tgz", [T("ok", b"x"), T("dev", type=kind)], gz=True)
    assert code_of(lambda: inventory_from_tar(tgz)) == "device_unsupported"


def test_tar_unknown_member_type_is_unsupported(tmp_path: Path) -> None:
    tgz = make_tar(tmp_path / "z.tgz", [T("odd", b"x", type=b"Z")], gz=True)
    assert code_of(lambda: inventory_from_tar(tgz)) == "unsupported_member"


def test_link_to_a_prefix_directory_is_still_a_link(tmp_path: Path) -> None:
    tgz = make_tar(
        tmp_path / "p.tgz",
        [T("package", type=tarfile.SYMTYPE, linkname="/etc")],
        gz=True,
    )
    assert code_of(lambda: inventory_from_tar(tgz, strip_components=1)) == "link_escape"


# --------------------------------------------------------------------------- #
# links and devices: zip
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("target", "code"),
    [
        ("../../x", "link_escape"),
        ("/etc/passwd", "link_escape"),
        ("b", "link_unsupported"),
    ],
)
def test_zip_symlinks(tmp_path: Path, target: str, code: str) -> None:
    zp = make_zip(
        tmp_path / "l.zip",
        [Z("b", b"x"), Z("l", target.encode(), mode=0o777, kind=stat.S_IFLNK)],
    )
    assert code_of(lambda: inventory_from_zip(zp)) == code


def test_zip_symlink_with_enormous_target_is_unsupported_without_reading_it_all(
    tmp_path: Path,
) -> None:
    zp = make_zip(
        tmp_path / "big.zip",
        [Z("l", b"a" * (1 << 20), mode=0o777, kind=stat.S_IFLNK)],
    )
    assert code_of(lambda: inventory_from_zip(zp)) == "link_unsupported"


@pytest.mark.parametrize("kind", [stat.S_IFIFO, stat.S_IFCHR, stat.S_IFBLK, stat.S_IFSOCK])
def test_zip_special_files_are_unsupported(tmp_path: Path, kind: int) -> None:
    zp = make_zip(tmp_path / "v.zip", [Z("ok", b"x"), Z("dev", kind=kind)])
    assert code_of(lambda: inventory_from_zip(zp)) == "device_unsupported"


def test_zip_directory_typed_member_without_trailing_slash_is_a_directory(
    tmp_path: Path,
) -> None:
    zp = make_zip(
        tmp_path / "d.zip",
        [Z("d", kind=stat.S_IFDIR, mode=0o755), Z("d/f", b"x")],
    )
    assert [e.path for e in inventory_from_zip(zp)] == ["d/f"]


def test_zip_trailing_slash_name_with_regular_mode_is_malformed(tmp_path: Path) -> None:
    zp = make_zip(tmp_path / "d.zip", [Z("d/", b"data", kind=stat.S_IFREG)])
    assert code_of(lambda: inventory_from_zip(zp)) == "malformed_archive"


def test_zip_with_unknown_file_type_is_unsupported(tmp_path: Path) -> None:
    zp = make_zip(tmp_path / "w.zip", [Z("w", kind=0o030000)])
    assert code_of(lambda: inventory_from_zip(zp)) == "unsupported_member"


# --------------------------------------------------------------------------- #
# tar structure: headers, extension records, payload, tails
# --------------------------------------------------------------------------- #


def _tar_block(name: str, size: int = 0, kind: bytes = tarfile.REGTYPE) -> bytes:
    info = tarfile.TarInfo(name)
    info.size = size
    info.type = kind
    info.mtime = 0
    return info.tobuf(format=tarfile.USTAR_FORMAT)


def _corrupt_checksum(block: bytes) -> bytes:
    bad = bytearray(block)
    bad[0] ^= 0x01
    return bytes(bad)


def test_header_shaped_payload_matches_across_directory_tar_and_zip(tmp_path: Path) -> None:
    """A checksum-valid header stored as file bytes is content, not a member name."""
    payload = tarfile.TarInfo("SECRET-MARKER\x00suffix").tobuf()
    assert b"SECRET-MARKER" in payload
    digest = hashlib.sha256(payload).hexdigest()
    root = write_tree(tmp_path / "t", {"payload.bin": payload})
    tgz = tar_files(tmp_path / "p.tgz", {"payload.bin": payload})
    zp = zip_files(tmp_path / "p.zip", {"payload.bin": payload})
    inventories = (
        inventory_from_dir(root),
        inventory_from_tar(tgz),
        inventory_from_zip(zp),
    )
    for entries in inventories:
        assert [(e.path, e.size, e.sha256, e.mode, e.type) for e in entries] == [
            ("payload.bin", len(payload), digest, "0644", "file")
        ]
    assert canonical_inventory_json(inventories[0]) == canonical_inventory_json(inventories[1])
    assert canonical_inventory_json(inventories[1]) == canonical_inventory_json(inventories[2])


def test_gnu_longname_is_the_member_path(tmp_path: Path) -> None:
    name = "a" * 120
    path = make_tar(tmp_path / "long.tar", [T(name, b"xyz")], fmt=tarfile.GNU_FORMAT)
    (entry,) = inventory_from_tar(path)
    assert entry.path == name
    assert entry.size == 3
    assert entry.sha256 == hashlib.sha256(b"xyz").hexdigest()


def test_gnu_longname_with_embedded_nul_is_invalid_path(tmp_path: Path) -> None:
    raw_name = b"a" * 110 + b"\x00hidden"
    header = tarfile.TarInfo("././@LongLink")
    header.type = tarfile.GNUTYPE_LONGNAME
    header.size = len(raw_name)
    header.mtime = 0
    pad = (512 - (len(raw_name) % 512)) % 512
    blob = (
        header.tobuf(format=tarfile.GNU_FORMAT)
        + raw_name
        + (b"\x00" * pad)
        + _tar_block("placeholder")
        + (b"\x00" * 1024)
    )
    path = tmp_path / "long.tar"
    path.write_bytes(blob)
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_tar(path)
    assert excinfo.value.code == "invalid_path"
    assert excinfo.value.path is not None
    assert "\x00" in excinfo.value.path
    assert "hidden" in excinfo.value.path
    assert "a" * 110 in excinfo.value.path


def _pax_member(path: Path, raw: str, override: str | None, data: bytes = b"z") -> Path:
    with tarfile.open(path, "w", format=tarfile.PAX_FORMAT) as tf:
        info = tarfile.TarInfo(raw)
        info.size = len(data)
        info.mtime = 0
        if override is not None:
            info.pax_headers = {"path": override}
        tf.addfile(info, io.BytesIO(data))
    return path


def test_pax_override_does_not_hide_a_raw_traversal(tmp_path: Path) -> None:
    archive = _pax_member(tmp_path / "raw.tar", "../raw", "safe")
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_tar(archive)
    assert (excinfo.value.code, excinfo.value.path) == ("path_traversal", "../raw")


@pytest.mark.parametrize(
    ("override", "code"),
    [("../bad", "path_traversal"), ("a\x00b", "invalid_path")],
)
def test_pax_effective_path_is_validated(tmp_path: Path, override: str, code: str) -> None:
    archive = _pax_member(tmp_path / "eff.tar", "safe", override)
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_tar(archive)
    assert excinfo.value.code == code
    assert excinfo.value.path is not None
    assert override in excinfo.value.path or excinfo.value.path == override


def test_pax_safe_override_of_a_safe_raw_name_is_kept(tmp_path: Path) -> None:
    archive = _pax_member(tmp_path / "ok.tar", "placeholder", "kept/name", b"z")
    (entry,) = inventory_from_tar(archive)
    assert entry.path == "kept/name"
    assert entry.sha256 == hashlib.sha256(b"z").hexdigest()


def _pax_record(key: str, value: str) -> bytes:
    body = f"{key}={value}\n".encode()
    length = len(body) + 2
    while len(str(length)) + 1 + len(body) != length:
        length = len(str(length)) + 1 + len(body)
    return f"{length} ".encode() + body


def _extension(data: bytes, kind: bytes = tarfile.XHDTYPE, size: int | None = None) -> bytes:
    """One extension header plus its padded data block. ``size`` overrides the declared length."""
    declared = len(data) if size is None else size
    info = tarfile.TarInfo("meta")
    info.type = kind
    info.size = declared
    info.mtime = 0
    fmt = tarfile.GNU_FORMAT if declared < 0 else tarfile.USTAR_FORMAT
    pad = bytes((-len(data)) % 512)
    return info.tobuf(format=fmt) + data + pad


def _gnu_longname(payload: bytes, header: bytes) -> bytes:
    info = tarfile.TarInfo("././@LongLink")
    info.type = tarfile.GNUTYPE_LONGNAME
    info.size = len(payload)
    info.mtime = 0
    pad = bytes((-len(payload)) % 512)
    return info.tobuf(format=tarfile.GNU_FORMAT) + payload + pad + header


def test_gnu_longname_does_not_replace_a_raw_traversal(tmp_path: Path) -> None:
    """The ustar header name is checked before the GNU longname replaces it."""
    path = tmp_path / "gnu-raw.tar"
    path.write_bytes(_gnu_longname(b"safe\x00", _tar_block("../raw")) + (b"\x00" * 1024))
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_tar(path)
    assert (excinfo.value.code, excinfo.value.path) == ("path_traversal", "../raw")


def test_gnu_longname_of_110_bytes_is_a_member_path(tmp_path: Path) -> None:
    name = "n" * 110
    path = tmp_path / "gnu-110.tar"
    path.write_bytes(
        _gnu_longname(name.encode() + b"\x00", _tar_block("placeholder")) + (b"\x00" * 1024)
    )
    (entry,) = inventory_from_tar(path)
    assert entry.path == name
    assert entry.size == 0


def test_pax_path_keeps_an_empty_component(tmp_path: Path) -> None:
    archive = _pax_member(tmp_path / "slashes.tar", "a", "bad//", b"z")
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_tar(archive)
    assert excinfo.value.code == "invalid_path"
    assert excinfo.value.path is not None
    assert "bad//" in excinfo.value.path


def test_one_zero_block_does_not_hide_a_nonzero_tail(tmp_path: Path) -> None:
    path = tmp_path / "tail.tar"
    path.write_bytes(_tar_block("a") + (b"\x00" * 512) + (b"x" * 512))
    assert code_of(lambda: inventory_from_tar(path)) == "malformed_archive"
    path.write_bytes(_tar_block("a") + (b"\x00" * 512))
    assert code_of(lambda: inventory_from_tar(path)) == "malformed_archive"


def test_concatenated_member_after_the_end_marker_is_malformed(tmp_path: Path) -> None:
    path = tmp_path / "concat.tar"
    hidden = _tar_block("../hidden") + (b"\x00" * 1024)
    path.write_bytes(_tar_block("a") + (b"\x00" * 1024) + hidden)
    assert code_of(lambda: inventory_from_tar(path)) == "malformed_archive"


def test_zero_padding_after_the_end_marker_is_accepted(tmp_path: Path) -> None:
    path = tmp_path / "pad.tar"
    path.write_bytes(_tar_block("a") + (b"\x00" * 1024) + (b"\x00" * 512 * 8))
    assert [entry.path for entry in inventory_from_tar(path)] == ["a"]


@pytest.mark.parametrize(
    "pack",
    [gzip.compress, bz2.compress, lzma.compress],
    ids=["gzip", "bz2", "xz"],
)
def test_compressed_nonzero_tail_and_concatenated_archive_are_malformed(
    tmp_path: Path, pack: Callable[[bytes], bytes]
) -> None:
    blobs = (
        _tar_block("a") + (b"\x00" * 512) + (b"x" * 512),
        _tar_block("a") + (b"\x00" * 1024) + _tar_block("../hidden") + (b"\x00" * 1024),
    )
    for blob in blobs:
        path = tmp_path / "c.bin"
        path.write_bytes(pack(blob))
        assert code_of(lambda p=path: inventory_from_tar(p)) == "malformed_archive"


def test_pax_record_past_the_declared_size_is_malformed(tmp_path: Path) -> None:
    record = _pax_record("path", "safe")
    path = tmp_path / "bounds.tar"
    path.write_bytes(_extension(record, size=1) + _tar_block("a") + (b"\x00" * 1024))
    assert code_of(lambda: inventory_from_tar(path)) == "malformed_archive"


def test_valid_pax_size_is_the_payload_length(tmp_path: Path) -> None:
    data = b"wxyz"
    path = tmp_path / "sized.tar"
    path.write_bytes(
        _extension(_pax_record("size", "4"))
        + _tar_block("a", size=0)
        + data
        + bytes(508)
        + (b"\x00" * 1024)
    )
    (entry,) = inventory_from_tar(path)
    assert (entry.path, entry.size, entry.sha256) == ("a", 4, hashlib.sha256(data).hexdigest())


def test_pax_non_numeric_size_is_malformed(tmp_path: Path) -> None:
    path = tmp_path / "size.tar"
    path.write_bytes(_extension(_pax_record("size", "no")) + _tar_block("a") + (b"\x00" * 1024))
    assert code_of(lambda: inventory_from_tar(path)) == "malformed_archive"


@pytest.mark.parametrize("field", ["uid", "gid", "mtime", "atime", "ctime"])
def test_pax_non_numeric_metadata_is_malformed(tmp_path: Path, field: str) -> None:
    path = tmp_path / "num.tar"
    path.write_bytes(_extension(_pax_record(field, "no")) + _tar_block("a") + (b"\x00" * 1024))
    assert code_of(lambda: inventory_from_tar(path)) == "malformed_archive"


def test_negative_extension_size_is_malformed(tmp_path: Path) -> None:
    path = tmp_path / "neg.tar"
    path.write_bytes(_extension(b"", size=-1) + _tar_block("a") + (b"\x00" * 1024))
    assert code_of(lambda: inventory_from_tar(path)) == "malformed_archive"


def test_sparse_pax_metadata_is_an_inventory_error(tmp_path: Path) -> None:
    """Sparse metadata is refused before a numeric field is converted."""
    for value in ("no", "1"):
        path = tmp_path / "sparse.tar"
        blob = (
            _extension(_pax_record("GNU.sparse.size", value)) + _tar_block("a") + (b"\x00" * 1024)
        )
        path.write_bytes(blob)
        with pytest.raises(InventoryError) as excinfo:
            inventory_from_tar(path)
        assert excinfo.value.code == "unsupported_member"


def test_gnu_sparse_type_is_an_inventory_error(tmp_path: Path) -> None:
    path = tmp_path / "stype.tar"
    path.write_bytes(_tar_block("a", kind=tarfile.GNUTYPE_SPARSE) + (b"\x00" * 1024))
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_tar(path)
    assert excinfo.value.code == "unsupported_member"


def test_corrupt_later_tar_header_is_malformed(tmp_path: Path) -> None:
    empty = _tar_block("a") + _corrupt_checksum(_tar_block("b")) + (b"\x00" * 1024)
    sized = _tar_block("a", size=5) + b"hello".ljust(512, b"\x00")
    sized += _corrupt_checksum(_tar_block("b")) + (b"\x00" * 1024)
    for blob in (empty, sized):
        path = tmp_path / "bad.tar"
        path.write_bytes(blob)
        assert code_of(lambda p=path: inventory_from_tar(p)) == "malformed_archive"


def test_short_tar_header_tail_is_malformed(tmp_path: Path) -> None:
    path = tmp_path / "short.tar"
    path.write_bytes(_tar_block("a") + (b"\x00" * 100))
    assert code_of(lambda: inventory_from_tar(path)) == "malformed_archive"
    path.write_bytes(_tar_block("a", size=5) + b"hello".ljust(512, b"\x00") + (b"\x00" * 100))
    assert code_of(lambda: inventory_from_tar(path)) == "malformed_archive"


@pytest.mark.parametrize(
    "pack",
    [gzip.compress, bz2.compress, lzma.compress],
    ids=["gzip", "bz2", "xz"],
)
def test_compressed_corrupt_header_and_short_tail_are_malformed(
    tmp_path: Path, pack: Callable[[bytes], bytes]
) -> None:
    blobs = (
        _tar_block("a") + _corrupt_checksum(_tar_block("b")) + (b"\x00" * 1024),
        _tar_block("a") + (b"\x00" * 100),
        _tar_block("a", size=5)
        + b"hello".ljust(512, b"\x00")
        + _corrupt_checksum(_tar_block("later"))
        + (b"\x00" * 1024),
    )
    for blob in blobs:
        path = tmp_path / "c.bin"
        path.write_bytes(pack(blob))
        assert code_of(lambda p=path: inventory_from_tar(p)) == "malformed_archive"


@pytest.mark.parametrize(
    "pack",
    [gzip.compress, bz2.compress, lzma.compress],
    ids=["gzip", "bz2", "xz"],
)
def test_truncated_compression_trailer_is_still_malformed(
    tmp_path: Path, pack: Callable[[bytes], bytes]
) -> None:
    good = _tar_block("a") + (b"\x00" * 1024)
    path = tmp_path / "cut.bin"
    path.write_bytes(pack(good)[:-4])
    assert code_of(lambda: inventory_from_tar(path)) == "malformed_archive"


def test_strip_keeps_a_drive_prefix_on_a_file(tmp_path: Path) -> None:
    tgz = make_tar(tmp_path / "f.tgz", [T("package/C:/x", b"abc")], gz=True)
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_tar(tgz, strip_components=1)
    assert (excinfo.value.code, excinfo.value.path) == ("absolute_path", "C:/x")


def test_strip_keeps_a_drive_prefix_on_a_directory(tmp_path: Path) -> None:
    tgz = make_tar(
        tmp_path / "d.tgz",
        [T("package/C:/d", type=tarfile.DIRTYPE), T("package/C:/d/f", b"abc")],
        gz=True,
    )
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_tar(tgz, strip_components=1)
    assert excinfo.value.code == "absolute_path"
    assert excinfo.value.path == "C:/d"


def test_raw_traversal_wins_over_a_drive_prefix_revealed_by_strip(tmp_path: Path) -> None:
    tgz = make_tar(tmp_path / "t.tgz", [T("../C:/x", b"abc")], gz=True)
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_tar(tgz, strip_components=1)
    assert (excinfo.value.code, excinfo.value.path) == ("path_traversal", "../C:/x")


def test_zip_malformed_utf8_name_is_an_inventory_error(tmp_path: Path) -> None:
    path = tmp_path / "bad.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("x", b"x")
    raw = bytearray(path.read_bytes())
    for sig, flag_off, name_off in ((b"PK\x03\x04", 6, 30), (b"PK\x01\x02", 8, 46)):
        at = raw.index(sig)
        raw[at + flag_off + 1] |= 0x08
        raw[at + name_off] = 0xFF
    path.write_bytes(bytes(raw))
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_zip(path)
    assert excinfo.value.code == "malformed_archive"
    assert excinfo.value.path is None
    assert isinstance(excinfo.value.__cause__, UnicodeDecodeError)
    assert "x" not in str(excinfo.value)


# --------------------------------------------------------------------------- #
# malformed archives
# --------------------------------------------------------------------------- #


def _small_tgz(path: Path) -> Path:
    return make_tar(path, [T("a", os.urandom(4096)), T("b", os.urandom(4096))], gz=True)


def test_malformed_tar_variants(tmp_path: Path) -> None:
    junk = tmp_path / "junk.tar"
    junk.write_bytes(b"this is not an archive" * 100)
    assert code_of(lambda: inventory_from_tar(junk)) == "malformed_archive"

    empty = tmp_path / "empty.tar"
    empty.write_bytes(b"")
    assert code_of(lambda: inventory_from_tar(empty)) == "malformed_archive"

    plain = make_tar(tmp_path / "p.tar", [T("a", b"x" * 5000), T("b", b"y" * 5000)])
    plain.write_bytes(plain.read_bytes()[:3000])  # cut inside member data
    assert code_of(lambda: inventory_from_tar(plain)) == "malformed_archive"

    gz = _small_tgz(tmp_path / "t.tgz")
    gz.write_bytes(gz.read_bytes()[: gz.stat().st_size // 2])  # truncated gzip stream
    assert code_of(lambda: inventory_from_tar(gz)) == "malformed_archive"

    corrupt = _small_tgz(tmp_path / "c.tgz")
    raw = bytearray(corrupt.read_bytes())
    raw[len(raw) // 2] ^= 0xFF
    corrupt.write_bytes(bytes(raw))
    assert code_of(lambda: inventory_from_tar(corrupt)) == "malformed_archive"


def test_malformed_zip_variants(tmp_path: Path) -> None:
    junk = tmp_path / "junk.zip"
    junk.write_bytes(b"PK not a zip at all" * 50)
    assert code_of(lambda: inventory_from_zip(junk)) == "malformed_archive"

    empty = tmp_path / "empty.zip"
    empty.write_bytes(b"")
    assert code_of(lambda: inventory_from_zip(empty)) == "malformed_archive"

    good = make_zip(tmp_path / "g.zip", [Z("a", os.urandom(2000))])
    good.write_bytes(good.read_bytes()[:-10])  # central directory cut off
    assert code_of(lambda: inventory_from_zip(good)) == "malformed_archive"


def test_zip_corrupt_member_data_fails_crc(tmp_path: Path) -> None:
    path = tmp_path / "crc.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as zf:
        zf.writestr(zipfile.ZipInfo("a", date_time=(1980, 1, 1, 0, 0, 0)), b"ABCDEFGH" * 10)
    raw = path.read_bytes()
    path.write_bytes(raw.replace(b"ABCDEFGH", b"ABCDEFGX", 1))
    assert code_of(lambda: inventory_from_zip(path)) == "malformed_archive"


def test_zip_corrupt_deflate_data_is_malformed(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "d.zip", [Z("a", os.urandom(5000) + b"A" * 5000)])
    raw = bytearray(path.read_bytes())
    raw[60] ^= 0xFF
    raw[61] ^= 0xFF
    path.write_bytes(bytes(raw))
    assert code_of(lambda: inventory_from_zip(path)) == "malformed_archive"


def test_zip_encrypted_member_is_unsupported(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "enc.zip", [Z("a", b"secret")])
    raw = bytearray(path.read_bytes())
    # set the "encrypted" general-purpose flag in the local and central headers
    for sig, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        at = raw.index(sig) + offset
        raw[at] |= 0x01
    path.write_bytes(bytes(raw))
    assert code_of(lambda: inventory_from_zip(path)) == "unsupported_member"


def test_zip_unsupported_compression_method_is_malformed(tmp_path: Path) -> None:
    path = make_zip(tmp_path / "m.zip", [Z("a", b"x" * 100)])
    raw = bytearray(path.read_bytes())
    for sig, offset in ((b"PK\x03\x04", 8), (b"PK\x01\x02", 10)):
        at = raw.index(sig) + offset
        raw[at : at + 2] = struct.pack("<H", 99)
    path.write_bytes(bytes(raw))
    assert code_of(lambda: inventory_from_zip(path)) == "malformed_archive"


def test_missing_archive_is_an_os_error_not_a_malformed_archive(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        inventory_from_tar(tmp_path / "nope.tgz")
    with pytest.raises(FileNotFoundError):
        inventory_from_zip(tmp_path / "nope.zip")
    with pytest.raises(FileNotFoundError):
        sha256_file(tmp_path / "nope")


def test_inventory_from_archives_never_extracts(tmp_path: Path) -> None:
    before = {p.name for p in tmp_path.iterdir()}
    tgz = tar_files(tmp_path / "x.tgz", {"a": b"1"})
    zp = zip_files(tmp_path / "x.zip", {"a": b"1"})
    cwd = Path.cwd()
    os.chdir(tmp_path)
    try:
        inventory_from_tar(tgz)
        inventory_from_zip(zp)
    finally:
        os.chdir(cwd)
    assert {p.name for p in tmp_path.iterdir()} - before == {"x.tgz", "x.zip"}


# --------------------------------------------------------------------------- #
# links and devices: real directories
# --------------------------------------------------------------------------- #


def test_dir_symlink_to_an_outside_target_is_an_escape(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "t", {"ok": b"x"})
    (root / "l").symlink_to("../../x")
    assert code_of(lambda: inventory_from_dir(root)) == "link_escape"
    (root / "l").unlink()
    (root / "l").symlink_to(tmp_path)  # absolute
    assert code_of(lambda: inventory_from_dir(root)) == "link_escape"


def test_dir_symlink_inside_the_tree_is_unsupported_even_when_dangling(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "t", {"b": b"x"})
    (root / "l").symlink_to("b")
    assert code_of(lambda: inventory_from_dir(root)) == "link_unsupported"
    (root / "l").unlink()
    (root / "dangling").symlink_to("nowhere")
    assert code_of(lambda: inventory_from_dir(root)) == "link_unsupported"


def test_symlinked_root_is_rejected(tmp_path: Path) -> None:
    real = write_tree(tmp_path / "real", {"a": b"1"})
    link = tmp_path / "link"
    link.symlink_to(real)
    assert code_of(lambda: inventory_from_dir(link)) in {"link_escape", "link_unsupported"}


def test_symlinked_parent_directory_is_rejected_and_not_followed(tmp_path: Path) -> None:
    outside = write_tree(tmp_path / "outside", {"secret.txt": b"SECRET-MARKER-123"})
    root = write_tree(tmp_path / "t", {"ok": b"x"})
    (root / "sub").symlink_to(outside)
    err = pytest.raises(InventoryError, inventory_from_dir, root)
    assert err.value.code == "link_escape"
    assert err.value.path == "sub"
    (root / "sub").unlink()
    write_tree(root, {"real/f": b"1"})
    (root / "sub").symlink_to("real")
    assert code_of(lambda: inventory_from_dir(root)) == "link_unsupported"


def test_root_must_be_a_directory(tmp_path: Path) -> None:
    f = tmp_path / "f"
    f.write_bytes(b"x")
    with pytest.raises(NotADirectoryError):
        inventory_from_dir(f)
    with pytest.raises(FileNotFoundError):
        inventory_from_dir(tmp_path / "missing")


def test_dir_fifo_is_unsupported_without_blocking(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "t", {"ok": b"x"})
    os.mkfifo(root / "pipe")
    assert code_of(lambda: inventory_from_dir(root)) == "device_unsupported"


def test_dir_nested_invalid_names_are_rejected(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "t", {"d/back\\slash": b"x"})
    assert code_of(lambda: inventory_from_dir(root)) == "invalid_path"
    root2 = write_tree(tmp_path / "t2", {"d/ctl\x01": b"x"})
    assert code_of(lambda: inventory_from_dir(root2)) == "invalid_path"


def test_dir_depth_limit(tmp_path: Path) -> None:
    deep = tmp_path / "deep"
    path = deep
    for _ in range(129):
        path = path / "a"
    try:
        path.mkdir(parents=True)
    except OSError:
        pytest.fail("test setup: the platform must allow a 129-deep tree")
    (path / "f").write_bytes(b"x")
    assert code_of(lambda: inventory_from_dir(deep)) == "invalid_path"


# --------------------------------------------------------------------------- #
# directory races: a hostile writer swapping entries while the walk runs
# --------------------------------------------------------------------------- #


def _swap_before_open(
    monkeypatch: pytest.MonkeyPatch, victim_name: str, swap: Callable[[], None]
) -> None:
    real_open = os.open
    done: list[bool] = []

    def spy(path, flags, mode=0o777, *, dir_fd=None):  # type: ignore[no-untyped-def]
        if path == victim_name and dir_fd is not None and not done:
            done.append(True)
            swap()
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(inv.os, "open", spy)


def test_file_swapped_for_a_symlink_after_listing_is_not_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"SECRET-MARKER-123")
    root = write_tree(tmp_path / "t", {"victim.txt": b"innocent"})

    def swap() -> None:
        (root / "victim.txt").unlink()
        (root / "victim.txt").symlink_to(secret)

    _swap_before_open(monkeypatch, "victim.txt", swap)
    err = pytest.raises(InventoryError, inventory_from_dir, root)
    assert err.value.code == "link_escape"
    assert "SECRET" not in str(err.value) + repr(err.value)


def test_directory_swapped_for_a_symlink_after_listing_is_not_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = write_tree(tmp_path / "outside", {"leak": b"SECRET-MARKER-123"})
    root = write_tree(tmp_path / "t", {"sub/f": b"x"})

    def swap() -> None:
        (root / "sub" / "f").unlink()
        (root / "sub").rmdir()
        (root / "sub").symlink_to(outside)

    _swap_before_open(monkeypatch, "sub", swap)
    assert code_of(lambda: inventory_from_dir(root)) == "link_escape"


def test_file_swapped_for_a_fifo_after_listing_does_not_hang(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = write_tree(tmp_path / "t", {"victim.txt": b"x"})

    def swap() -> None:
        (root / "victim.txt").unlink()
        os.mkfifo(root / "victim.txt")

    _swap_before_open(monkeypatch, "victim.txt", swap)
    assert code_of(lambda: inventory_from_dir(root)) == "device_unsupported"


def test_file_swapped_for_a_directory_after_listing_is_a_type_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = write_tree(tmp_path / "t", {"victim.txt": b"x"})

    def swap() -> None:
        (root / "victim.txt").unlink()
        (root / "victim.txt").mkdir()

    _swap_before_open(monkeypatch, "victim.txt", swap)
    assert code_of(lambda: inventory_from_dir(root)) == "file_type_conflict"


def test_dir_walk_leaves_no_descriptors_open(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "t", {f"d{i}/f": b"x" for i in range(20)})
    fd_dir = Path("/dev/fd")
    before = len(list(fd_dir.iterdir()))
    for _ in range(3):
        inventory_from_dir(root)
    assert len(list(fd_dir.iterdir())) == before
    os.mkfifo(root / "pipe")
    with pytest.raises(InventoryError):
        inventory_from_dir(root)
    assert len(list(fd_dir.iterdir())) == before


# --------------------------------------------------------------------------- #
# declared / empty
# --------------------------------------------------------------------------- #


def _all_sources(tmp_path: Path, files: dict[str, bytes]) -> dict[str, Callable[..., list[Entry]]]:
    root = write_tree(tmp_path / "t", files)
    tgz = tar_files(tmp_path / "d.tgz", files)
    zp = zip_files(tmp_path / "d.zip", files)
    return {
        "dir": lambda **kw: inventory_from_dir(root, **kw),
        "tar": lambda **kw: inventory_from_tar(tgz, **kw),
        "zip": lambda **kw: inventory_from_zip(zp, **kw),
    }


@pytest.mark.parametrize("source", ["dir", "tar", "zip"])
def test_declared_rules(tmp_path: Path, source: str) -> None:
    call = _all_sources(tmp_path, {"a": b"1", "b/c": b"2"})[source]
    assert [e.path for e in call(declared=["a", "b/c"])] == ["a", "b/c"]
    assert [e.path for e in call(declared={"a", "b/c"})] == ["a", "b/c"]
    assert code_of(lambda: call(declared=["a"])) == "undeclared_file"
    assert code_of(lambda: call(declared=["a", "b/c", "d"])) == "missing_declared"
    assert code_of(lambda: call(declared=[])) == "undeclared_file"
    with pytest.raises(TypeError):
        call(declared="a")


def test_declared_names_the_offending_path_only(tmp_path: Path) -> None:
    call = _all_sources(tmp_path, {"a": b"1", "extra": b"2"})["dir"]
    err = pytest.raises(InventoryError, call, declared=["a"])
    assert (err.value.code, err.value.path) == ("undeclared_file", "extra")
    err = pytest.raises(InventoryError, call, declared=["a", "extra", "gone"])
    assert (err.value.code, err.value.path) == ("missing_declared", "gone")


def test_undeclared_file_is_refused_before_it_is_hashed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = write_tree(tmp_path / "t", {"a": b"1", "huge": b"2"})
    opened: list[str] = []
    real_open = os.open

    def spy(path, flags, mode=0o777, *, dir_fd=None):  # type: ignore[no-untyped-def]
        opened.append(str(path))
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(inv.os, "open", spy)
    assert code_of(lambda: inventory_from_dir(root, declared=["a"])) == "undeclared_file"
    assert "huge" not in opened


@pytest.mark.parametrize("source", ["dir", "tar", "zip"])
def test_empty_inventory_is_an_error_unless_allowed(tmp_path: Path, source: str) -> None:
    if source == "dir":
        (tmp_path / "e" / "sub").mkdir(parents=True)
        call = lambda **kw: inventory_from_dir(tmp_path / "e", **kw)  # noqa: E731
    elif source == "tar":
        tgz = make_tar(tmp_path / "e.tgz", [T("d", type=tarfile.DIRTYPE)], gz=True)
        call = lambda **kw: inventory_from_tar(tgz, **kw)  # noqa: E731
    else:
        zp = make_zip(tmp_path / "e.zip", [Z("d/", kind=stat.S_IFDIR, mode=0o755)])
        call = lambda **kw: inventory_from_zip(zp, **kw)  # noqa: E731
    assert code_of(lambda: call()) == "empty_inventory"
    assert call(allow_empty=True) == []


def test_empty_declared_set_over_an_empty_tree_is_still_empty_inventory(tmp_path: Path) -> None:
    (tmp_path / "e").mkdir()
    assert code_of(lambda: inventory_from_dir(tmp_path / "e", declared=[])) == "empty_inventory"
    assert inventory_from_dir(tmp_path / "e", declared=[], allow_empty=True) == []


# --------------------------------------------------------------------------- #
# errors
# --------------------------------------------------------------------------- #


def test_error_codes_are_exactly_the_documented_set() -> None:
    assert ERROR_CODES == frozenset(
        {
            "invalid_path",
            "path_traversal",
            "absolute_path",
            "duplicate_path",
            "link_escape",
            "link_unsupported",
            "device_unsupported",
            "file_type_conflict",
            "undeclared_file",
            "missing_declared",
            "empty_inventory",
            "malformed_archive",
            "unsupported_member",
            "invalid_entry",
            "unsupported_platform",
        }
    )


def test_inventory_error_is_a_value_error_with_code_and_path() -> None:
    err = InventoryError("duplicate_path", "a/b")
    assert isinstance(err, ValueError)
    assert (err.code, err.path) == ("duplicate_path", "a/b")
    assert "duplicate_path" in str(err)
    assert InventoryError("empty_inventory").path is None
    with pytest.raises(ValueError):
        InventoryError("not-a-code")


def test_error_message_is_bounded_and_escaped() -> None:
    err = InventoryError("invalid_path", "a\x00b\n" + "x" * 5000)
    assert len(str(err)) < 400
    assert "\n" not in str(err)
    assert "\x00" not in str(err)


def test_error_never_carries_file_content(tmp_path: Path) -> None:
    marker = b"SECRET-MARKER-123"
    root = write_tree(tmp_path / "t", {"bad\\name": marker})
    tgz = make_tar(tmp_path / "s.tgz", [T("../bad", marker)], gz=True)
    zp = make_zip(tmp_path / "s.zip", [Z("a//b", marker)])
    corrupt = tmp_path / "c.zip"
    with zipfile.ZipFile(corrupt, "w", zipfile.ZIP_STORED) as zf:
        zf.writestr(zipfile.ZipInfo("ok", date_time=(1980, 1, 1, 0, 0, 0)), marker)
    corrupt.write_bytes(corrupt.read_bytes().replace(marker, b"SECRET-MARKER-124", 1))
    for call in (
        lambda: inventory_from_dir(root),
        lambda: inventory_from_tar(tgz),
        lambda: inventory_from_zip(zp),
        lambda: inventory_from_zip(corrupt),
    ):
        with pytest.raises(InventoryError) as excinfo:
            call()
        text = str(excinfo.value) + repr(excinfo.value) + repr(excinfo.value.path)
        assert "SECRET" not in text
        assert excinfo.value.code in text


def test_malformed_archive_error_chains_but_does_not_leak_the_archive_path_or_bytes(
    tmp_path: Path,
) -> None:
    junk = tmp_path / "SECRET-MARKER-123.tar"
    junk.write_bytes(b"x" * 2000)
    with pytest.raises(InventoryError) as excinfo:
        inventory_from_tar(junk)
    assert excinfo.value.code == "malformed_archive"
    assert "SECRET" not in str(excinfo.value)
    assert excinfo.value.path is None


# --------------------------------------------------------------------------- #
# sha256_file
# --------------------------------------------------------------------------- #


def test_sha256_file_matches_hashlib_and_refuses_non_regular(tmp_path: Path) -> None:
    f = tmp_path / "f"
    f.write_bytes(b"hello\n")
    assert sha256_file(f) == hashlib.sha256(b"hello\n").hexdigest()
    assert sha256_file(str(f)) == sha256_file(f)
    (tmp_path / "l").symlink_to(f)
    assert code_of(lambda: sha256_file(tmp_path / "l")) == "link_unsupported"
    os.mkfifo(tmp_path / "p")
    assert code_of(lambda: sha256_file(tmp_path / "p")) == "device_unsupported"
    with pytest.raises(IsADirectoryError):
        sha256_file(tmp_path)


def test_module_is_stdlib_only() -> None:
    import ast

    tree = ast.parse(Path(inv.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= set(sys.stdlib_module_names), imported - set(sys.stdlib_module_names)


@pytest.mark.parametrize("field", ["record_length", "size"])
def test_pax_excessive_decimal_is_a_typed_error(tmp_path: Path, field: str) -> None:
    """Python's decimal guard must not escape the archive refusal API."""
    payload = (
        b"0" * 5000 + b"9 path=x\n" if field == "record_length" else _pax_record("size", "0" * 5000)
    )
    path = tmp_path / "long-decimal.tar"
    path.write_bytes(_extension(payload) + _tar_block("a") + bytes(1024))
    with pytest.raises(InventoryError) as caught:
        inventory_from_tar(path)
    assert caught.value.code == "malformed_archive"
    assert caught.value.path is None


# --------------------------------------------------------------------------- #
# tar structure: base-256 size fields on extension headers
# --------------------------------------------------------------------------- #


def _base256(value: int, width: int = 12) -> bytes:
    """A GNU base-256 numeric field: marker byte, then the big-endian magnitude."""
    return b"\x80" + value.to_bytes(width - 1, "big")


def _header_with_size_field(name: str, size_field: bytes, kind: bytes) -> bytes:
    """A checksum-correct 512-byte header whose size field is supplied verbatim."""
    block = bytearray(512)
    raw_name = name.encode()
    block[0 : len(raw_name)] = raw_name
    block[100:108] = b"0000644\x00"
    block[108:116] = b"0000000\x00"
    block[116:124] = b"0000000\x00"
    block[124:136] = size_field
    block[136:148] = b"00000000000\x00"
    block[148:156] = b" " * 8
    block[156:157] = kind
    block[257:263] = b"ustar\x00"
    block[263:265] = b"00"
    block[148:156] = f"{sum(block):06o}\x00 ".encode()
    return bytes(block)


@pytest.mark.parametrize(
    "kind",
    [
        pytest.param(tarfile.GNUTYPE_LONGNAME, id="gnu-longname"),
        pytest.param(tarfile.GNUTYPE_LONGLINK, id="gnu-longlink"),
        pytest.param(tarfile.XHDTYPE, id="pax-extended"),
        pytest.param(tarfile.XGLTYPE, id="pax-global"),
    ],
)
def test_huge_base256_extension_size_is_a_typed_error(tmp_path: Path, kind: bytes) -> None:
    """A 2**70 declared size must short-read, not request the whole field from the stream."""
    crafted = tmp_path / "huge-b256.tar"
    crafted.write_bytes(_header_with_size_field("meta", _base256(2**70), kind) + (b"x" * 16))
    with pytest.raises(InventoryError) as caught:
        inventory_from_tar(crafted)
    assert caught.value.code == "malformed_archive"
    assert caught.value.path is None

    # Control: a plain regular member still inventories.
    plain = tmp_path / "plain.tar"
    plain.write_bytes(_tar_block("plain") + bytes(1024))
    (entry,) = inventory_from_tar(plain)
    assert (entry.path, entry.size) == ("plain", 0)

    # Control: a small base-256 size still inventories, so the encoding path is intact.
    payload = b"xyz"
    small = tmp_path / "small-b256.tar"
    small.write_bytes(
        _header_with_size_field("small-b256", _base256(len(payload)), tarfile.REGTYPE)
        + payload.ljust(512, b"\x00")
        + bytes(1024)
    )
    (encoded,) = inventory_from_tar(small)
    assert (encoded.path, encoded.size) == ("small-b256", 3)
    assert encoded.sha256 == hashlib.sha256(payload).hexdigest()


def test_huge_extension_header_is_processed_without_allocating_its_size(tmp_path: Path) -> None:
    """A regression to whole-payload reads would try to allocate the declared 2**70 bytes."""
    crafted = tmp_path / "huge-b256.tar"
    crafted.write_bytes(
        _header_with_size_field("meta", _base256(2**70), tarfile.XHDTYPE) + (b"x" * 16)
    )

    def attempt() -> None:
        with pytest.raises(InventoryError):
            inventory_from_tar(crafted)

    assert _peak(attempt) < 4 * 1024 * 1024
