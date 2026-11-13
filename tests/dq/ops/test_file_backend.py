"""``FileBackend`` object contract, path-safety and config selection (#32).

One contract suite runs against the filesystem backend and a mocked
``R2Backend`` (fake boto3 client injected via ``_client``; no network).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest
from digiquant.data.prices.r2_history import is_missing_object_error
from digiquant.ops.checkpoint_archive import (
    ArchiveVerifyError,
    FileBackend,
    R2Backend,
    StorageBackend,
    UnsafeKeyError,
    compress_payload,
    maybe_archive_store,
    resolve_payload,
)

pytestmark = pytest.mark.unit


class _FakeClientError(Exception):
    """Same ``response`` shape as botocore's ``ClientError``."""

    def __init__(self, code: str, status: int) -> None:
        super().__init__(code)
        self.response = {
            "Error": {"Code": code},
            "ResponseMetadata": {"HTTPStatusCode": status},
        }


class _FakePaginator:
    PAGE = 1000

    def __init__(self, objects: dict[str, bytes]) -> None:
        self._objects = objects

    def paginate(self, Bucket: str, Prefix: str):
        keys = sorted(k for k in self._objects if k.startswith(Prefix))
        for i in range(0, max(len(keys), 1), self.PAGE):
            chunk = keys[i : i + self.PAGE]
            yield {"Contents": [{"Key": k} for k in chunk]} if chunk else {}


class _FakeS3:
    """Minimal boto3 S3 client: the four calls ``R2Backend`` makes."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def upload_fileobj(self, fileobj: Any, bucket: str, key: str) -> None:
        self.objects[key] = fileobj.read()

    def download_fileobj(self, bucket: str, key: str, fileobj: Any) -> None:
        if key not in self.objects:
            raise _FakeClientError("404", 404)
        fileobj.write(self.objects[key])

    def delete_object(self, Bucket: str, Key: str) -> None:
        self.objects.pop(Key, None)  # S3 delete is idempotent

    def get_paginator(self, name: str) -> _FakePaginator:
        assert name == "list_objects_v2"
        return _FakePaginator(self.objects)


@pytest.fixture(params=["file", "r2"])
def backend(request: pytest.FixtureRequest, tmp_path: Path) -> StorageBackend:
    if request.param == "file":
        return FileBackend(tmp_path / "root")
    return R2Backend("https://x", "bkt", "a", "s", _client=_FakeS3())


# --- shared contract -------------------------------------------------------


def test_round_trip_arbitrary_bytes(backend: StorageBackend) -> None:
    data = bytes(range(256)) * 5 + b"\x00\xff"
    backend.put("documents/ws/a.json.zst", data)
    assert backend.get("documents/ws/a.json.zst") == data


def test_empty_object_round_trip(backend: StorageBackend) -> None:
    backend.put("k", b"")
    assert backend.get("k") == b""


def test_overwrite_replaces(backend: StorageBackend) -> None:
    backend.put("k/a", b"one-long-value")
    backend.put("k/a", b"two")
    assert backend.get("k/a") == b"two"


def test_missing_key_is_classified_missing(backend: StorageBackend) -> None:
    with pytest.raises(Exception) as ei:
        backend.get("nope/x")
    assert is_missing_object_error(ei.value)


def test_delete_then_get_is_missing(backend: StorageBackend) -> None:
    backend.put("a/b", b"x")
    backend.delete("a/b")
    with pytest.raises(Exception) as ei:
        backend.get("a/b")
    assert is_missing_object_error(ei.value)


def test_delete_missing_key_is_noop(backend: StorageBackend) -> None:
    backend.delete("never/was")  # S3 semantics: idempotent
    backend.put("a", b"1")
    backend.delete("a")
    backend.delete("a")


def test_list_keys_prefix_sorted_nested(backend: StorageBackend) -> None:
    for k in ["documents/b/2", "documents/a/1", "documents/a/sub/9", "checkpoints/z", "top"]:
        backend.put(k, b"x")
    assert backend.list_keys("documents/") == [
        "documents/a/1",
        "documents/a/sub/9",
        "documents/b/2",
    ]
    assert backend.list_keys("documents/a/") == ["documents/a/1", "documents/a/sub/9"]
    assert backend.list_keys("") == sorted(
        ["documents/b/2", "documents/a/1", "documents/a/sub/9", "checkpoints/z", "top"]
    )
    assert backend.list_keys("zzz") == []


def test_list_keys_partial_segment_prefix_is_string_prefix(backend: StorageBackend) -> None:
    for k in ["documents/abc/x", "documents/abd/y", "documents/xyz/z", "documents/ab"]:
        backend.put(k, b"x")
    assert backend.list_keys("documents/ab") == [
        "documents/ab",
        "documents/abc/x",
        "documents/abd/y",
    ]
    assert backend.list_keys("documents/abc") == ["documents/abc/x"]
    assert backend.list_keys("docum") == sorted(
        ["documents/abc/x", "documents/abd/y", "documents/xyz/z", "documents/ab"]
    )


def test_list_keys_many_objects_beyond_one_page(backend: StorageBackend) -> None:
    keys = [f"market-data/p/{i:05d}" for i in range(2300)]
    for k in keys:
        backend.put(k, b"")
    assert backend.list_keys("market-data/p/") == keys


# --- atomic replacement ----------------------------------------------------


def test_put_is_atomic_replace_via_same_dir_temp(tmp_path: Path, monkeypatch) -> None:
    fb = FileBackend(tmp_path)
    fb.put("d/k", b"old")
    seen: dict[str, Any] = {}
    real_replace = os.replace

    def spy(src: Any, dst: Any, **kw: Any) -> None:
        # Mid-replace the live key still holds the complete old bytes, and the
        # temp sits beside the target (same filesystem => atomic rename).
        seen["old"] = fb.get("d/k")
        seen["src_dir_fd"] = kw.get("src_dir_fd")
        seen["dst_dir_fd"] = kw.get("dst_dir_fd")
        seen["tmp"] = src
        real_replace(src, dst, **kw)

    monkeypatch.setattr(os, "replace", spy)
    fb.put("d/k", b"new-bytes")
    assert seen["old"] == b"old"
    assert seen["src_dir_fd"] == seen["dst_dir_fd"] is not None
    assert fb.get("d/k") == b"new-bytes"


def test_put_fsyncs_file_before_replace(tmp_path: Path, monkeypatch) -> None:
    order: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (order.append("fsync"), real_fsync(fd))[1])
    monkeypatch.setattr(
        os, "replace", lambda *a, **k: (order.append("replace"), real_replace(*a, **k))[1]
    )
    FileBackend(tmp_path).put("k", b"v")
    assert order.index("fsync") < order.index("replace")


def test_failed_put_leaves_old_value_and_no_temp(tmp_path: Path, monkeypatch) -> None:
    fb = FileBackend(tmp_path)
    fb.put("d/k", b"old")

    def boom(*a: Any, **k: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        fb.put("d/k", b"new")
    monkeypatch.undo()
    assert fb.get("d/k") == b"old"
    assert sorted(p.name for p in (tmp_path / "d").iterdir()) == ["k"]


def test_temp_files_are_never_listed(tmp_path: Path) -> None:
    fb = FileBackend(tmp_path)
    fb.put("d/k", b"v")
    (tmp_path / "d" / ".filebackend-tmp-deadbeef").write_bytes(b"partial")
    assert fb.list_keys("") == ["d/k"]
    with pytest.raises(UnsafeKeyError):
        fb.put("d/.filebackend-tmp-x", b"v")


# --- path safety -----------------------------------------------------------

BAD_KEYS = [
    "../x",
    "a/../../x",
    "a/..",
    "..",
    ".",
    "a/./b",
    "/abs/key",
    "a//b",
    "a/",
    "",
    "a\\b",
    "a\x00b",
    "..\\x",
]


@pytest.mark.parametrize("key", BAD_KEYS)
def test_bad_keys_rejected_on_every_op(tmp_path: Path, key: str) -> None:
    root = tmp_path / "root"
    root.mkdir()
    fb = FileBackend(root)
    for op in (
        lambda: fb.put(key, b"x"),
        lambda: fb.get(key),
        lambda: fb.delete(key),
    ):
        with pytest.raises(UnsafeKeyError):
            op()
    assert list(root.iterdir()) == []
    assert [p.name for p in tmp_path.iterdir()] == ["root"]


def test_unsafe_key_error_is_value_error() -> None:
    assert issubclass(UnsafeKeyError, ValueError)


@pytest.mark.parametrize("prefix", ["../", "a/../b", "/abs", "a\\b", "a\x00", "a//b", ".."])
def test_bad_list_prefixes_rejected(tmp_path: Path, prefix: str) -> None:
    with pytest.raises(UnsafeKeyError):
        FileBackend(tmp_path).list_keys(prefix)


@pytest.fixture
def escape(tmp_path: Path) -> tuple[FileBackend, Path, Path]:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret").write_bytes(b"secret")
    return FileBackend(root), root, outside


def test_symlinked_parent_dir_blocks_all_ops(escape) -> None:
    fb, root, outside = escape
    (root / "documents").symlink_to(outside, target_is_directory=True)
    with pytest.raises(UnsafeKeyError):
        fb.get("documents/secret")
    with pytest.raises(UnsafeKeyError):
        fb.put("documents/new", b"pwned")
    with pytest.raises(UnsafeKeyError):
        fb.delete("documents/secret")
    assert not (outside / "new").exists()
    assert (outside / "secret").read_bytes() == b"secret"
    assert list(outside.iterdir()) == [outside / "secret"]


def test_symlinked_nested_parent_blocks(escape) -> None:
    fb, root, outside = escape
    (root / "a").mkdir()
    (root / "a" / "b").symlink_to(outside, target_is_directory=True)
    with pytest.raises(UnsafeKeyError):
        fb.put("a/b/c/d", b"x")
    assert list(outside.iterdir()) == [outside / "secret"]


def test_symlinked_file_blocks_read_write_delete(escape) -> None:
    fb, root, outside = escape
    (root / "k").symlink_to(outside / "secret")
    with pytest.raises(UnsafeKeyError):
        fb.get("k")
    with pytest.raises(UnsafeKeyError):
        fb.put("k", b"overwrite")
    with pytest.raises(UnsafeKeyError):
        fb.delete("k")
    assert (outside / "secret").read_bytes() == b"secret"
    assert (root / "k").is_symlink()


def test_dangling_symlink_file_put_does_not_create_target(escape) -> None:
    fb, root, outside = escape
    (root / "k").symlink_to(outside / "newfile")
    with pytest.raises(UnsafeKeyError):
        fb.put("k", b"x")
    assert not (outside / "newfile").exists()


def test_list_keys_does_not_follow_symlinks(escape) -> None:
    fb, root, outside = escape
    fb.put("real/k", b"v")
    (root / "linkdir").symlink_to(outside, target_is_directory=True)
    (root / "linkfile").symlink_to(outside / "secret")
    assert fb.list_keys("") == ["real/k"]
    assert fb.list_keys("linkdir/") == []


def test_symlinked_root_is_resolved_not_escape(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    fb = FileBackend(link)
    fb.put("k", b"v")
    assert (real / "k").read_bytes() == b"v"


def test_missing_root_reads_empty_and_does_not_create(tmp_path: Path) -> None:
    fb = FileBackend(tmp_path / "absent")
    assert fb.list_keys("") == []
    with pytest.raises(FileNotFoundError):
        fb.get("k")
    fb.delete("k")
    assert not (tmp_path / "absent").exists()


# --- checksum parity & archiver verify -------------------------------------


def test_checksum_parity_with_r2(tmp_path: Path) -> None:
    blob = compress_payload(b'{"a": 1}' * 100)
    fb = FileBackend(tmp_path)
    r2 = R2Backend("https://x", "b", "a", "s", _client=_FakeS3())
    for s in (fb, r2):
        s.put("checkpoints/t/blob.zst", blob)
    assert fb.get("checkpoints/t/blob.zst") == r2.get("checkpoints/t/blob.zst") == blob
    assert (tmp_path / "checkpoints/t/blob.zst").read_bytes() == blob  # no re-encoding
    assert (
        hashlib.sha256(fb.get("checkpoints/t/blob.zst")).hexdigest()
        == hashlib.sha256(r2.get("checkpoints/t/blob.zst")).hexdigest()
    )


class _PointerClient:
    def __init__(self, row: dict[str, Any]) -> None:
        self.row = row

    def table(self, _name: str) -> _PointerClient:
        return self

    def select(self, *_a: Any) -> _PointerClient:
        return self

    def eq(self, *_a: Any) -> _PointerClient:
        return self

    def limit(self, *_a: Any) -> _PointerClient:
        return self

    def execute(self) -> Any:
        class R:
            data = [self.row]

        return R()


def test_resolve_payload_verifies_sha256_with_file_backend(tmp_path: Path) -> None:
    raw = b"payload-bytes" * 50
    blob = compress_payload(raw)
    fb = FileBackend(tmp_path)
    fb.put("checkpoints/t/k", blob)
    good = {"r2_key": "checkpoints/t/k", "sha256": hashlib.sha256(blob).hexdigest()}
    assert resolve_payload(_PointerClient(good), fb, "checkpoint_blobs", {"thread_id": "t"}) == raw
    bad = {**good, "sha256": "0" * 64}
    with pytest.raises(ArchiveVerifyError):
        resolve_payload(_PointerClient(bad), fb, "checkpoint_blobs", {"thread_id": "t"})
    gone = {**good, "r2_key": "checkpoints/t/missing"}
    from digiquant.ops.checkpoint_archive import ArchiveNotFoundError

    with pytest.raises(ArchiveNotFoundError):
        resolve_payload(_PointerClient(gone), fb, "checkpoint_blobs", {"thread_id": "t"})


# --- configuration ---------------------------------------------------------

_R2_VARS = ("R2_ACCOUNT_ID", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")


def _clear(monkeypatch: pytest.MonkeyPatch) -> None:
    for v in (*_R2_VARS, "ARCHIVE_BACKEND", "ARCHIVE_FILE_ROOT"):
        monkeypatch.delenv(v, raising=False)


def test_default_unset_is_unchanged_r2(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear(monkeypatch)
    assert maybe_archive_store(None) is None  # no R2 creds, no file selection
    for v, val in zip(_R2_VARS, ("acct", "bkt", "ak", "sk"), strict=True):
        monkeypatch.setenv(v, val)
    store = maybe_archive_store(None)
    assert store == R2Backend(
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        bucket="bkt",
        access_key="ak",
        secret_key="sk",
    )
    monkeypatch.setenv("ARCHIVE_BACKEND", "r2")
    assert maybe_archive_store(None) == store


def test_file_selected_by_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("ARCHIVE_BACKEND", "file")
    monkeypatch.setenv("ARCHIVE_FILE_ROOT", str(tmp_path))
    store = maybe_archive_store(None)
    assert isinstance(store, FileBackend)
    assert store.root == tmp_path.resolve()


def test_file_wins_over_r2_creds_and_explicit_store_wins(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for v in _R2_VARS:
        monkeypatch.setenv(v, "x")
    monkeypatch.setenv("ARCHIVE_BACKEND", "file")
    monkeypatch.setenv("ARCHIVE_FILE_ROOT", str(tmp_path))
    assert isinstance(maybe_archive_store(None), FileBackend)
    explicit = FileBackend(tmp_path / "other")
    assert maybe_archive_store(explicit) is explicit


@pytest.mark.parametrize(
    "backend_val,root", [("file", None), ("file", " "), ("s3", None), ("bogus", "/tmp")]
)
def test_misconfig_is_loud_in_builder_and_soft_on_read_path(
    monkeypatch: pytest.MonkeyPatch, backend_val: str, root: str | None
) -> None:
    from digiquant.ops.checkpoint_archive import archive_store_from_env

    _clear(monkeypatch)
    monkeypatch.setenv("ARCHIVE_BACKEND", backend_val)
    if root is not None:
        monkeypatch.setenv("ARCHIVE_FILE_ROOT", root)
    with pytest.raises(ValueError):
        archive_store_from_env()
    assert maybe_archive_store(None) is None


# --- Phase 0 mirror (local only) -------------------------------------------

_MIRROR_ENV = "DIGI_ARCHIVE_MIRROR"
_INDEX_ENV = "DIGI_ARCHIVE_MIRROR_INDEX"
_DEFAULT_MIRROR = Path("~/.local/share/digithings/r2-mirror/digithings-archive").expanduser()
_DEFAULT_INDEX = Path(
    "~/.local/share/digithings/supabase-exit/2026-11-13/mirror-index.jsonl"
).expanduser()


@pytest.mark.integration
def test_phase0_mirror_reads_and_verifies_sha256() -> None:
    mirror = Path(os.environ.get(_MIRROR_ENV) or _DEFAULT_MIRROR)
    index = Path(os.environ.get(_INDEX_ENV) or _DEFAULT_INDEX)
    if not mirror.is_dir() or not index.is_file():
        pytest.skip(f"Phase 0 mirror absent (set {_MIRROR_ENV}/{_INDEX_ENV}): {mirror}")
    rows = [json.loads(line) for line in index.read_text().splitlines() if line.strip()]
    rows = [r for r in rows if r.get("status") == "downloaded" and r["size"] <= 5_000_000]
    assert rows, "mirror index has no small downloaded objects"
    step = max(len(rows) // 8, 1)
    sample = rows[::step][:8]
    fb = FileBackend(mirror)  # read-only use: get/list_keys only
    for r in sample:
        data = fb.get(r["key"])
        assert len(data) == r["size"], r["key"]
        assert hashlib.sha256(data).hexdigest() == r["sha256"], r["key"]
    top = sample[0]["key"].split("/", 1)[0] + "/"
    assert sample[0]["key"] in fb.list_keys(top)
