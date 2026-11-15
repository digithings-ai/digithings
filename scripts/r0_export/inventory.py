"""Normalized file inventory, tree digest and archive hash (build-input contract v1).

Every R0 export artifact is described by the same three things, computed here
and nowhere else:

* an **inventory** of regular files (``Entry``: ``mode``, ``path``, ``sha256``,
  ``size``, ``type``) read from a directory, a tar archive or a zip archive;
* a **tree digest**, the SHA-256 of the canonical inventory JSON;
* an **archive hash**, the SHA-256 of the transport bytes (``sha256_file``),
  kept separate from the tree digest.

Normative algorithm (R5 re-implements this independently from the golden
vectors in ``tests/scripts/fixtures/r0_export/inventory_golden.json``; it must
not import this module):

1. Sort entries by ``path``, comparing the UTF-8 bytes of the path.
2. Serialize the list of entries with
   ``json.dumps(list, sort_keys=True, separators=(",", ":"), ensure_ascii=False)``,
   encode as UTF-8, and add no trailing newline.
3. ``tree_digest`` is the lowercase hex SHA-256 of those bytes.

PM-accepted vocabulary for the golden vectors (R5 still confirms it on its
own; the contract at ``private/lanes/digithings-51-contract-v1.md`` stays
authoritative and only says "relative path, type, normalized mode, size and
SHA-256"):

* ``type`` is ``"file"`` and nothing else. Symlinks, hardlinks, devices, FIFOs
  and sockets are rejected, never recorded. Directories carry no entry.
* ``mode`` is the string ``"0644"``, or ``"0755"`` when the owner-execute bit is
  set. Every other permission bit, owner, group and timestamp is ignored.
* ``size`` is the byte count of the content; ``sha256`` its lowercase hex digest.

Path rules, applied to every member before anything else. For an archive the
raw name is checked first, at the header or extension record that actually
holds it (the ustar name and prefix, a GNU longname, or the name those
replace), before a PAX path overrides it and before ``strip_components``
removes a prefix. A traversal in the raw name therefore cannot disappear
behind a safe override or a stripped prefix. The nonempty path that remains
after the strip is checked again, so a drive prefix that was not at the start
of the raw name is still ``absolute_path``.

* relative, ``/``-separated, valid UTF-8, NFC;
* no empty, ``.`` or ``..`` component, no backslash, no control character
  (Unicode category ``Cc``, which includes NUL), no leading ``/`` and no
  Windows drive prefix such as ``C:``;
* at most 255 UTF-8 bytes per component, 4095 per path, 128 components.

Two members collide when their paths are equal after per-component NFC
``casefold()``; that is ``duplicate_path``. A path that is a file in one member
and a directory (explicit, or implied by another member's parents) in another
is ``file_type_conflict``. Both are decided on the casefolded key so a
case-insensitive destination cannot merge two members.

``declared`` (optional) is the exact set of allowed paths: a file outside it is
``undeclared_file`` (checked before the file is hashed) and a declared path that
did not occur is ``missing_declared``. An empty result is ``empty_inventory``
unless ``allow_empty``.

What this module does and does not promise:

* Archives are read in place and never extracted. Member data is hashed in
  chunks; no payload is held whole in memory. Tar headers are checked only at
  header and extension boundaries, so file bytes are never treated as a name.
  A zero block ends the archive; a later bad checksum or a short header is
  ``malformed_archive``. gzip, bzip2 and xz trailers are still checked.
* Member count, aggregate expanded size, PAX/GNU extension size and trailer
  drain are *not* bounded. A numeric budget is an open integration decision
  for untrusted archives; this module does not invent one. Compressed
  transport size is not that budget.
* Directory spelling aliases are an open decision too. ``A/x`` and ``a/y`` are
  different file paths and are both kept. Case-distinct directory spellings
  are not refused here.
* ``inventory_from_dir`` does not change mode, owner or timestamps. A file the
  process cannot read raises ``PermissionError`` and is left untouched. The
  walk uses directory descriptors: the root and each directory are opened with
  ``O_NOFOLLOW``, entries are examined relative to the open descriptor, each
  file is opened with ``O_NOFOLLOW`` and ``O_NONBLOCK`` and its type is
  checked with ``fstat`` on the descriptor. A symlink, FIFO or directory
  swapped in after the listing is therefore refused, not followed. This is
  **not** an atomic snapshot: a regular file that is rewritten while it is
  hashed yields the digest of whatever was read, and the ancestors *above*
  ``root`` are resolved normally (only the final component of ``root`` is
  refused if it is a symlink). Callers that need a stable result must stop
  writers first.
* Windows reserved device names and trailing dots or spaces are not checked.
* Errors carry a code and the offending member path, never file content.
"""

from __future__ import annotations

import bz2
import errno
import gzip
import hashlib
import json
import lzma
import os
import posixpath
import re
import stat
import struct
import tarfile
import unicodedata
import zipfile
import zlib
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

ERROR_CODES = frozenset(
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
        # Added beyond the leaf-1 plan: every one is a way a real input fails
        # that the plan's list has no honest name for.
        "malformed_archive",
        "unsupported_member",
        "invalid_entry",
        "unsupported_platform",
    }
)

_CHUNK = 1 << 20
_MAX_COMPONENT_BYTES = 255
_MAX_PATH_BYTES = 4095
_MAX_COMPONENTS = 128
_MAX_ZIP_LINK_TARGET = 4096
_ZIP_FLAG_ENCRYPTED = 0x1
_ZIP_FLAG_UTF8 = 0x800
_ZIP_EXTRA_UNICODE_PATH = 0x7075
_DRIVE = re.compile(r"[A-Za-z]:")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_MODES = frozenset({"0644", "0755"})

_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)

# Evaluated once at import: tests (and callers) may wrap ``os.open`` afterwards.
_DESCRIPTOR_WALK = (
    hasattr(os, "O_DIRECTORY")
    and hasattr(os, "O_NOFOLLOW")
    and os.open in os.supports_dir_fd
    and os.stat in os.supports_dir_fd
    and os.readlink in os.supports_dir_fd
    and os.listdir in os.supports_fd
)

# Everything a damaged or hostile archive can make the standard readers raise.
# OSError covers gzip/bz2 stream errors; ValueError is deliberately absent so an
# InventoryError is never swallowed.
_ARCHIVE_ERRORS = (
    tarfile.TarError,
    zipfile.BadZipFile,
    EOFError,
    zlib.error,
    lzma.LZMAError,
    NotImplementedError,
    RuntimeError,
    struct.error,
    OSError,
)


class InventoryError(ValueError):
    """An input was refused. ``code`` is one of ``ERROR_CODES``.

    ``path`` is the offending member path (never file content) or ``None``.
    """

    code: str
    path: str | None

    def __init__(self, code: str, path: str | None = None) -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"unknown inventory error code: {code!r}")
        self.code = code
        self.path = path
        super().__init__(code if path is None else f"{code}: {_bounded(path)}")


def _bounded(text: str) -> str:
    """Printable, single-line and short, whatever the member name contained."""
    shown = ascii(text)
    return shown if len(shown) <= 200 else shown[:200] + "..."


@dataclass(frozen=True)
class Entry:
    path: str  # relative POSIX, NFC
    size: int
    sha256: str  # lowercase hex of the file bytes
    mode: str  # "0644" or "0755"
    type: str = "file"

    def to_json(self) -> dict[str, str | int]:
        return {
            "mode": self.mode,
            "path": self.path,
            "sha256": self.sha256,
            "size": self.size,
            "type": self.type,
        }


def validate_member_path(path: str) -> str:
    """Return ``path`` if it is a safe relative member path, else raise.

    The error code says what is wrong: ``absolute_path`` for a leading ``/`` or a
    drive prefix, ``path_traversal`` for any ``..`` component, ``invalid_path``
    for everything else.
    """
    if not isinstance(path, str):
        raise InventoryError("invalid_path")
    if path.startswith("/") or _DRIVE.match(path):
        raise InventoryError("absolute_path", path)
    parts = path.split("/")
    if ".." in parts:
        raise InventoryError("path_traversal", path)
    if any(part in ("", ".") for part in parts):
        raise InventoryError("invalid_path", path)
    if "\\" in path or any(unicodedata.category(ch) == "Cc" for ch in path):
        raise InventoryError("invalid_path", path)
    try:
        encoded = path.encode("utf-8")
        widest = max(len(part.encode("utf-8")) for part in parts)
    except UnicodeEncodeError:
        raise InventoryError("invalid_path", path) from None
    if unicodedata.normalize("NFC", path) != path:
        raise InventoryError("invalid_path", path)
    if len(encoded) > _MAX_PATH_BYTES or widest > _MAX_COMPONENT_BYTES:
        raise InventoryError("invalid_path", path)
    if len(parts) > _MAX_COMPONENTS:
        raise InventoryError("invalid_path", path)
    return path


def _fold(part: str) -> str:
    return unicodedata.normalize("NFC", part.casefold())


def _utf8_key(path: str) -> bytes:
    return path.encode("utf-8", "surrogateescape")


class _Collector:
    """Collision, declaration and emptiness rules shared by every reader."""

    def __init__(self, declared: Collection[str] | None) -> None:
        if isinstance(declared, str | bytes):
            raise TypeError("declared must be a collection of paths, not a string")
        self._declared = None if declared is None else frozenset(declared)
        self._files: set[str] = set()
        self._dirs: set[str] = set()
        self._seen: set[str] = set()
        self.entries: list[Entry] = []

    @staticmethod
    def _keys(path: str) -> list[str]:
        """Casefolded keys of every prefix of ``path``, shortest first."""
        keys: list[str] = []
        current = ""
        for part in path.split("/"):
            current = f"{current}/{_fold(part)}" if current else _fold(part)
            keys.append(current)
        return keys

    def note_dir(self, path: str) -> None:
        keys = self._keys(path)
        if any(key in self._files for key in keys):
            raise InventoryError("file_type_conflict", path)
        self._dirs.update(keys)

    def claim_file(self, path: str) -> None:
        keys = self._keys(path)
        if keys[-1] in self._files:
            raise InventoryError("duplicate_path", path)
        if keys[-1] in self._dirs or any(key in self._files for key in keys[:-1]):
            raise InventoryError("file_type_conflict", path)
        if self._declared is not None and path not in self._declared:
            raise InventoryError("undeclared_file", path)
        self._files.add(keys[-1])
        self._dirs.update(keys[:-1])
        self._seen.add(path)

    def add(self, entry: Entry) -> None:
        self.entries.append(entry)

    def finish(self, allow_empty: bool) -> list[Entry]:
        if self._declared is not None:
            missing = sorted(self._declared - self._seen, key=_utf8_key)
            if missing:
                raise InventoryError("missing_declared", missing[0])
        if not self.entries and not allow_empty:
            raise InventoryError("empty_inventory")
        return sorted(self.entries, key=lambda e: _utf8_key(e.path))


def _stream_hash(fh) -> tuple[int, str]:  # type: ignore[no-untyped-def]
    digest = hashlib.sha256()
    size = 0
    while chunk := fh.read(_CHUNK):
        digest.update(chunk)
        size += len(chunk)
    return size, digest.hexdigest()


def _normalized_mode(mode: int) -> str:
    return "0755" if mode & 0o100 else "0644"


def _link_error(location: str, target: str, report: str | None) -> InventoryError:
    """Classify a link at ``location`` (relative to the inventory root) to ``target``.

    A link is never recorded; this only decides whether it also points outside.
    """
    if not target or "\x00" in target:
        return InventoryError("link_unsupported", report)
    target = target.replace("\\", "/")
    if target.startswith("/") or _DRIVE.match(target):
        return InventoryError("link_escape", report)
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(location), target))
    if joined == ".." or joined.startswith("../") or joined.startswith("/"):
        return InventoryError("link_escape", report)
    return InventoryError("link_unsupported", report)


def _special_error(mode: int, report: str | None) -> InventoryError:
    if stat.S_ISFIFO(mode) or stat.S_ISCHR(mode) or stat.S_ISBLK(mode) or stat.S_ISSOCK(mode):
        return InventoryError("device_unsupported", report)
    if stat.S_ISDIR(mode):
        return InventoryError("file_type_conflict", report)
    return InventoryError("unsupported_member", report)


def _check_strip(strip_components: int) -> None:
    if isinstance(strip_components, bool) or not isinstance(strip_components, int):
        raise TypeError("strip_components must be an int")
    if strip_components < 0:
        raise ValueError("strip_components must not be negative")


def _unterminated(field: bytes) -> bytes:
    """Drop trailing NUL padding. A NUL with bytes after it stays in the field."""
    end = len(field)
    while end and field[end - 1] == 0:
        end -= 1
    return field[:end]


def _decode_name(raw: bytes, encoding: str, errors: str) -> str:
    return raw.decode(encoding, errors)


def _structural_name(buf: bytes, encoding: str, errors: str) -> str:
    """Name stored in this 512-byte header, before PAX replaces it.

    Trailing slashes are removed only for the header types tar itself treats as
    directories. A regular member named ``a/`` stays ``a/`` and fails the path
    rules. Embedded NULs are kept so they fail those rules too.
    """
    name = _unterminated(buf[0:100])
    prefix = _unterminated(buf[345:500])
    kind = buf[156:157]
    if prefix and kind not in tarfile.GNU_TYPES:
        raw = prefix + b"/" + name
    else:
        raw = name
    text = _decode_name(raw, encoding, errors)
    if kind in (tarfile.DIRTYPE, tarfile.AREGTYPE) and text.endswith("/"):
        text = text.rstrip("/")
    return text


class _Member(tarfile.TarInfo):
    """A tar member plus the name it had before an override."""

    __slots__ = ("header_name", "header_linkname")

    header_name: str
    header_linkname: str

    @classmethod
    def frombuf(cls, buf: bytes, encoding: str, errors: str) -> _Member:
        obj = super().frombuf(buf, encoding, errors)
        if len(buf) == tarfile.BLOCKSIZE:
            obj.header_name = _structural_name(buf, encoding, errors)
            obj.header_linkname = _decode_name(_unterminated(buf[157:257]), encoding, errors)
        return obj

    def _proc_gnulong(self, tar_file: tarfile.TarFile) -> tarfile.TarInfo:
        """Apply a GNU long name or link target, including bytes after a NUL."""
        buf = tar_file.fileobj.read(self._block(self.size))
        try:
            nxt = self.fromtarfile(tar_file)
        except tarfile.HeaderError as exc:
            raise tarfile.SubsequentHeaderError(str(exc)) from None
        nxt.offset = self.offset
        text = _decode_name(_unterminated(buf[: self.size]), tar_file.encoding, tar_file.errors)
        if self.type == tarfile.GNUTYPE_LONGNAME:
            if "\0" not in text and nxt.isdir():
                text = text.rstrip("/")
            nxt.name = text
            nxt.header_name = text
        elif self.type == tarfile.GNUTYPE_LONGLINK:
            nxt.linkname = text
            nxt.header_linkname = text
        return nxt


class _StrictTar(tarfile.TarFile):
    """Tar reader that does not treat a damaged later header as the end."""

    def next(self) -> tarfile.TarInfo | None:
        self._check("ra")
        if self.firstmember is not None:
            member = self.firstmember
            self.firstmember = None
            return member
        if self.offset != self.fileobj.tell():
            if self.offset == 0:
                return None
            self.fileobj.seek(self.offset - 1)
            if not self.fileobj.read(1):
                raise tarfile.ReadError("unexpected end of data")
        try:
            tarinfo = self.tarinfo.fromtarfile(self)
        except tarfile.EOFHeaderError:
            self._loaded = True
            return None
        except tarfile.HeaderError as exc:
            raise tarfile.ReadError(str(exc)) from None
        self.members.append(tarinfo)
        return tarinfo


def _tar_stream(raw):  # type: ignore[no-untyped-def]
    """Decompress for ``tarfile``'s stream reader, which only sees tar bytes."""
    magic = raw.read(6)
    raw.seek(0)
    if magic[:2] == b"\x1f\x8b":
        return gzip.GzipFile(fileobj=raw)
    if magic[:3] == b"BZh":
        return bz2.BZ2File(raw)
    if magic == b"\xfd7zXZ\x00":
        return lzma.LZMAFile(raw)
    return raw


def _drain(stream) -> None:  # type: ignore[no-untyped-def]
    """Read the rest of a compressed stream so its trailer checksum is checked."""
    while stream.read(_CHUNK):
        pass


# --------------------------------------------------------------------------- #
# tar
# --------------------------------------------------------------------------- #


def inventory_from_tar(
    archive: Path,
    *,
    strip_components: int = 0,
    declared: Collection[str] | None = None,
    allow_empty: bool = False,
) -> list[Entry]:
    """Inventory a ``.tar``/``.tgz`` in place (never extracted).

    ``strip_components`` drops that many leading components of every member name,
    like ``tar --strip-components``, but only after the full raw name has passed
    the path rules.
    """
    _check_strip(strip_components)
    collector = _Collector(declared)
    # A file whose whole name is a stripped prefix is invalid, but that error
    # must not hide a traversal in a later member: the raw name is checked first.
    vanished: str | None = None
    with open(archive, "rb") as raw:
        stream = _tar_stream(raw)
        try:
            try:
                with _StrictTar(fileobj=stream, mode="r", tarinfo=_Member) as tf:
                    for member in tf:
                        gone = _tar_member(tf, member, strip_components, collector)
                        if gone is not None and vanished is None:
                            vanished = gone
                    _drain(stream)
            except InventoryError:
                raise
            except UnicodeDecodeError as exc:
                raise InventoryError("malformed_archive") from exc
            except _ARCHIVE_ERRORS as exc:
                raise InventoryError("malformed_archive") from exc
        finally:
            if stream is not raw:
                try:
                    stream.close()
                except OSError:
                    pass
    if vanished is not None:
        raise InventoryError("invalid_path", vanished)
    return collector.finish(allow_empty)


def _raw_member_name(member: tarfile.TarInfo) -> str:
    raw = getattr(member, "header_name", None)
    return member.name if raw is None else raw


def _refuse_link(member: tarfile.TarInfo, location: str, report: str) -> None:
    """Refuse a link. A raw target that escapes or contains NUL wins over a PAX one."""
    raw_target = getattr(member, "header_linkname", member.linkname)
    if raw_target != member.linkname and (
        "\x00" in raw_target or _link_error(location, raw_target, report).code == "link_escape"
    ):
        raise _link_error(location, raw_target, report)
    raise _link_error(location, member.linkname, report)


def _tar_member(
    tf: tarfile.TarFile,
    member: tarfile.TarInfo,
    strip: int,
    collector: _Collector,
) -> str | None:
    raw_name = _raw_member_name(member)
    validate_member_path(raw_name)  # before an override or a stripped prefix
    effective = member.name
    if effective != raw_name:
        validate_member_path(effective)
    kept = "/".join(effective.split("/")[strip:])
    if kept:
        validate_member_path(kept)

    if member.issparse():
        raise InventoryError("unsupported_member", effective)
    if member.isdir():
        if kept:
            collector.note_dir(kept)
        return None
    if member.issym():
        _refuse_link(member, kept, effective)
    if member.islnk():
        _refuse_link(member, "", effective)
    if member.isfifo() or member.ischr() or member.isblk():
        raise InventoryError("device_unsupported", effective)
    if not member.isreg():
        raise InventoryError("unsupported_member", effective)

    if not kept:
        return effective
    collector.claim_file(kept)
    fh = tf.extractfile(member)
    if fh is None:  # pragma: no cover - isreg() members always have a file object
        raise InventoryError("unsupported_member", effective)
    with fh:
        size, digest = _stream_hash(fh)
    if size != member.size:
        raise InventoryError("malformed_archive")
    collector.add(Entry(path=kept, size=size, sha256=digest, mode=_normalized_mode(member.mode)))
    return None


# --------------------------------------------------------------------------- #
# zip
# --------------------------------------------------------------------------- #


def inventory_from_zip(
    archive: Path,
    *,
    declared: Collection[str] | None = None,
    allow_empty: bool = False,
) -> list[Entry]:
    """Inventory a zip (a wheel) in place (never extracted)."""
    collector = _Collector(declared)
    with open(archive, "rb") as raw:
        try:
            with zipfile.ZipFile(raw) as zf:
                for info in zf.infolist():
                    _zip_member(zf, info, collector)
        except InventoryError:
            raise
        except UnicodeDecodeError as exc:
            raise InventoryError("malformed_archive") from exc
        except _ARCHIVE_ERRORS as exc:
            raise InventoryError("malformed_archive") from exc
    return collector.finish(allow_empty)


def _has_unicode_path_extra(extra: bytes) -> bool:
    at = 0
    while at + 4 <= len(extra):
        header_id, size = struct.unpack_from("<HH", extra, at)
        if header_id == _ZIP_EXTRA_UNICODE_PATH:
            return True
        at += 4 + size
    return False


def _zip_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo, collector: _Collector) -> None:
    # ``orig_filename`` keeps what is on disk; ``filename`` is cut at the first NUL.
    name = info.orig_filename
    named_dir = name.endswith("/")
    path = name[:-1] if named_dir else name
    validate_member_path(path)

    if not info.flag_bits & _ZIP_FLAG_UTF8 and not name.isascii():
        raise InventoryError("invalid_path", name)  # extractors disagree on the encoding
    if info.flag_bits & _ZIP_FLAG_ENCRYPTED or _has_unicode_path_extra(info.extra):
        raise InventoryError("unsupported_member", name)

    unix_mode = info.external_attr >> 16 if info.create_system == 3 else 0
    kind = stat.S_IFMT(unix_mode)

    if named_dir or kind == stat.S_IFDIR:
        if kind not in (0, stat.S_IFDIR) or info.file_size:
            raise InventoryError("malformed_archive")
        collector.note_dir(path)
        return
    if kind == stat.S_IFLNK:
        with zf.open(info) as fh:
            target = fh.read(_MAX_ZIP_LINK_TARGET + 1)
        if len(target) > _MAX_ZIP_LINK_TARGET:
            raise InventoryError("link_unsupported", name)
        try:
            text = target.decode("utf-8")
        except UnicodeDecodeError:
            raise InventoryError("link_unsupported", name) from None
        raise _link_error(path, text, name)
    if kind in (stat.S_IFIFO, stat.S_IFCHR, stat.S_IFBLK, stat.S_IFSOCK):
        raise InventoryError("device_unsupported", name)
    if kind not in (0, stat.S_IFREG):
        raise InventoryError("unsupported_member", name)

    collector.claim_file(path)
    with zf.open(info) as fh:  # the CRC is verified when the stream ends
        size, digest = _stream_hash(fh)
    if size != info.file_size:
        raise InventoryError("malformed_archive")
    collector.add(Entry(path=path, size=size, sha256=digest, mode=_normalized_mode(unix_mode)))


# --------------------------------------------------------------------------- #
# directory
# --------------------------------------------------------------------------- #


def inventory_from_dir(
    root: Path,
    *,
    declared: Collection[str] | None = None,
    allow_empty: bool = False,
) -> list[Entry]:
    """Inventory a directory tree without ever following a link.

    See the module docstring for exactly what the descriptor-relative walk does
    and does not guarantee against a concurrent writer.
    """
    if not _DESCRIPTOR_WALK:
        raise InventoryError("unsupported_platform")
    collector = _Collector(declared)
    root_fd = _open_dir(os.fspath(root), None, "", None)
    try:
        _walk(root_fd, "", collector)
    finally:
        os.close(root_fd)
    return collector.finish(allow_empty)


def _open_failure(
    exc: OSError, name: str, dir_fd: int | None, location: str, report: str | None, want_dir: bool
) -> BaseException:
    """What to raise when an ``O_NOFOLLOW`` open failed: a typed refusal if the
    entry is a link, a special file or the wrong type, else the original error."""
    try:
        mode = os.stat(name, dir_fd=dir_fd, follow_symlinks=False).st_mode
        if stat.S_ISLNK(mode):
            return _link_error(location, os.readlink(name, dir_fd=dir_fd), report)
    except OSError:
        return exc
    if report is None:  # the root itself: a plain OSError says it best
        return exc
    if want_dir and stat.S_ISREG(mode):
        return InventoryError("file_type_conflict", report)
    return _special_error(mode, report)


def _open_dir(name: str, dir_fd: int | None, location: str, report: str | None) -> int:
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | _CLOEXEC
    try:
        return os.open(name, flags, dir_fd=dir_fd)
    except OSError as exc:
        failure = _open_failure(exc, name, dir_fd, location, report, want_dir=True)
        if failure is exc:
            raise
        raise failure from exc


def _hash_file(name: str, dir_fd: int, rel: str) -> tuple[int, str, str]:
    flags = os.O_RDONLY | os.O_NOFOLLOW | _NONBLOCK | _CLOEXEC
    try:
        fd = os.open(name, flags, dir_fd=dir_fd)
    except PermissionError:
        raise
    except OSError as exc:
        failure = _open_failure(exc, name, dir_fd, rel, rel, want_dir=False)
        if failure is exc:
            raise
        raise failure from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise _special_error(st.st_mode, rel)
        fh = os.fdopen(fd, "rb")
        fd = -1  # the file object owns it now
        with fh:
            size, digest = _stream_hash(fh)
    finally:
        if fd >= 0:
            os.close(fd)
    return size, digest, _normalized_mode(st.st_mode)


def _walk(dir_fd: int, prefix: str, collector: _Collector) -> None:
    for name in sorted(os.listdir(dir_fd), key=_utf8_key):
        rel = prefix + name
        validate_member_path(rel)
        mode = os.stat(name, dir_fd=dir_fd, follow_symlinks=False).st_mode
        if stat.S_ISDIR(mode):
            collector.note_dir(rel)
            child = _open_dir(name, dir_fd, rel, rel)
            try:
                _walk(child, rel + "/", collector)
            finally:
                os.close(child)
        elif stat.S_ISREG(mode):
            collector.claim_file(rel)
            size, digest, file_mode = _hash_file(name, dir_fd, rel)
            collector.add(Entry(path=rel, size=size, sha256=digest, mode=file_mode))
        elif stat.S_ISLNK(mode):
            raise _link_error(rel, os.readlink(name, dir_fd=dir_fd), rel)
        else:
            raise _special_error(mode, rel)


# --------------------------------------------------------------------------- #
# canonical JSON, digests
# --------------------------------------------------------------------------- #


def _check_entry(entry: object) -> Entry:
    if not isinstance(entry, Entry):
        raise InventoryError("invalid_entry")
    validate_member_path(entry.path)
    if (
        entry.type != "file"
        or entry.mode not in _MODES
        or not isinstance(entry.sha256, str)
        or not _SHA256.fullmatch(entry.sha256)
        or isinstance(entry.size, bool)
        or not isinstance(entry.size, int)
        or entry.size < 0
    ):
        raise InventoryError("invalid_entry", entry.path)
    return entry


def canonical_inventory_json(entries: Sequence[Entry]) -> bytes:
    """The canonical inventory bytes: sorted, compact, UTF-8, no trailing newline.

    Entries are validated first, so a hand-built list cannot smuggle in a path
    or a collision the readers would have refused.
    """
    checked = sorted((_check_entry(e) for e in entries), key=lambda e: _utf8_key(e.path))
    collector = _Collector(None)
    for entry in checked:
        collector.claim_file(entry.path)
    document = [entry.to_json() for entry in checked]
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def tree_digest(entries: Sequence[Entry]) -> str:
    """Lowercase hex SHA-256 of ``canonical_inventory_json(entries)``."""
    return hashlib.sha256(canonical_inventory_json(entries)).hexdigest()


def sha256_file(path: Path) -> str:
    """Lowercase hex SHA-256 of a file's bytes (the transport/archive hash), streamed.

    The final path component must be a regular file, not a symlink, FIFO or device.
    """
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | _NONBLOCK | _CLOEXEC
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)):
            raise InventoryError("link_unsupported") from exc
        raise
    try:
        mode = os.fstat(fd).st_mode
        if stat.S_ISDIR(mode):
            raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), os.fspath(path))
        if not stat.S_ISREG(mode):
            raise _special_error(mode, None)
        fh = os.fdopen(fd, "rb")
        fd = -1
        with fh:
            return _stream_hash(fh)[1]
    finally:
        if fd >= 0:
            os.close(fd)
