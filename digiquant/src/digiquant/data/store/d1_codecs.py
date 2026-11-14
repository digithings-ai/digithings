"""Strict schema-aware values for shared D1/SQLite metadata.

JSON_NULL represents a top-level JSON null; None always means SQL NULL.
Decoded date/UUID/timestamp columns remain normalized strings for existing
mapping consumers. BLOBs remain bytes; the later transport owns wire arrays
and projected hex decoding. No optional database/serializer imports occur here.
"""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, date, datetime
from enum import Enum
from typing import TypeAlias
from uuid import UUID

SQLValue: TypeAlias = None | str | int | float | bytes
Row: TypeAlias = dict[str, SQLValue]


class _JSONNull(Enum):
    VALUE = "json-null"


JSON_NULL = _JSONNull.VALUE
_SAFE_INTEGER = 2**53 - 1
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})")
# Explicit source columns only. A trailing ? permits SQL NULL; defaults remain
# SQL/caller responsibilities, never silently supplied by encode/decode.
_COLUMNS: dict[str, dict[str, str]] = {
    "documents": dict(
        id="uuid",
        date="date",
        title="text",
        doc_type="text?",
        phase="int32?",
        category="text?",
        segment="text?",
        sector="text?",
        run_type="text?",
        document_key="text",
        content="text?",
        payload="json?",
        workspace_id="uuid",
    ),
    "daily_snapshots": dict(
        id="uuid",
        date="date",
        run_type="text",
        baseline_date="date?",
        created_at="timestamp?",
        updated_at="timestamp?",
        snapshot="json?",
        digest_markdown="text?",
    ),
    "archive_objects": dict(
        id="integer",
        source_table="text",
        source_key="object",
        r2_key="text",
        sha256="text",
        size="integer",
        owner="text",
        archived_at="timestamp",
        status="text",
    ),
    "checkpoints": dict(
        thread_id="text",
        checkpoint_ns="text",
        checkpoint_id="text",
        parent_checkpoint_id="text?",
        type="text?",
        checkpoint="object",
        metadata="object",
    ),
    "checkpoint_blobs": dict(
        thread_id="text",
        checkpoint_ns="text",
        channel="text",
        version="text",
        type="text",
        blob="blob?",
    ),
    "checkpoint_writes": dict(
        thread_id="text",
        checkpoint_ns="text",
        checkpoint_id="text",
        task_id="text",
        idx="int32",
        channel="text",
        type="text?",
        blob="blob?",
        task_path="text",
    ),
    "checkpoint_thread_owners": dict(thread_id="text", workspace_id="uuid"),
    "archive_key_claims": dict(
        r2_key="text",
        workspace_id="uuid",
        source_table="text",
        source_key="object",
        sha256="text",
        size="integer",
        state="text",
    ),
}


def _kind(table: str, column: str) -> str:
    try:
        return _COLUMNS[table][column]
    except KeyError:
        raise ValueError("unsupported metadata table or column") from None


def _json_value(value: object) -> None:
    """Reject lossy JSON coercions recursively before serialization."""
    if value is None or type(value) in (str, bool):
        return
    if type(value) is int and -_SAFE_INTEGER <= value <= _SAFE_INTEGER:
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is list:
        for item in value:
            _json_value(item)
        return
    if type(value) is dict and all(type(key) is str for key in value):
        for item in value.values():
            _json_value(item)
        return
    raise ValueError("unsupported or unsafe JSON value")


def _timestamp(value: object) -> str:
    if isinstance(value, str):
        if not _TIMESTAMP.fullmatch(value):
            raise ValueError("timestamp requires offset and at most six fractional digits")
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    if value.utcoffset().total_seconds() % 60:
        raise ValueError("timestamp offset must use whole minutes")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def encode_column(table: str, column: str, value: object) -> SQLValue:
    """Normalize a known column without coercion, defaults, or I/O.

    SQL domain CHECKs remain authoritative for enumerations. Integers obey
    the JavaScript transport range (int32 for phase/idx); exact decimals must
    be supplied as strings inside JSON, never Decimal or default=str.
    """
    kind = _kind(table, column)
    if value is None:
        if kind.endswith("?"):
            return None
        raise ValueError("SQL NULL is not allowed for this column")
    kind = kind.rstrip("?")
    if kind in ("json", "object"):
        plain = None if value is JSON_NULL else value
        if kind == "object" and type(plain) is not dict:
            raise ValueError("JSON column requires an object")
        _json_value(plain)
        return json.dumps(
            plain, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )
    if kind in ("integer", "int32"):
        low, high = (-(2**31), 2**31 - 1) if kind == "int32" else (-_SAFE_INTEGER, _SAFE_INTEGER)
        if type(value) is not int or not low <= value <= high:
            raise ValueError("integer outside supported transport range")
        return value
    if kind == "blob":
        if not isinstance(value, bytes):
            raise TypeError("BLOB must be bytes")
        return value
    if kind == "uuid":
        if not isinstance(value, (str, UUID)):
            raise TypeError("UUID must be text or UUID")
        return str(UUID(str(value)))
    if kind == "date":
        if type(value) is date:
            return value.isoformat()
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("date must be YYYY-MM-DD")
        return date.fromisoformat(value).isoformat()
    if kind == "timestamp":
        return _timestamp(value)
    if not isinstance(value, str):
        raise TypeError("text column must be a string")
    return value


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON property")
        result[key] = value
    return result


def decode_row(table: str, row: Row) -> dict[str, object]:
    """Decode a complete row or known-column projection, rejecting corruption."""
    if table not in _COLUMNS:
        raise ValueError("unsupported metadata table")
    result: dict[str, object] = {}
    for column, value in row.items():
        kind = _kind(table, column)
        if value is not None and kind.rstrip("?") in ("json", "object"):
            if not isinstance(value, str):
                raise TypeError("stored JSON must be text")
            plain = json.loads(value, object_pairs_hook=_unique_object)
            # Validate decoded numerics/shapes just as strictly as new writes.
            encode_column(table, column, JSON_NULL if plain is None else plain)
            result[column] = JSON_NULL if plain is None else plain
        else:
            result[column] = encode_column(table, column, value)
    return result
