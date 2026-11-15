"""D1 adapter over the REST query API. The adapter does not read the environment."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from digikey.db_schema import utcnow
from digikey.store.d1_http import D1HttpClient, HttpPost, SleepFn
from digikey.store.errors import NotFound, UniqueViolation

_SCHEMA_PATH = Path(__file__).with_name("d1_schema.sql")
# D1 allows 100 bound parameters per statement. revoked_at uses one of them.
_D1_MAX_BOUND_PARAMETERS = 100
_JTI_REVOKE_CHUNK = _D1_MAX_BOUND_PARAMETERS - 1

_API_KEY_COLUMNS = (
    "id, key_hash, key_prefix, tenant_slug, project_id, project_config_ref, "
    "scopes, kind, label, created_at, revoked_at"
)
_JTI_COLUMNS = "jti, api_key_id, subject, exp, issued_at, revoked_at"
_LICENSE_COLUMNS = (
    "license_id, customer_slug, hosts, services, issued_at, expires_at, "
    "revoked_at, label, terms_version"
)


def _aware(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value)
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _json_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return list(value)
    parsed = json.loads(value)
    return list(parsed) if isinstance(parsed, list) else []


def _blank_to_none(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _json_list_or_none(value: Any) -> list[Any] | None:
    if value is None:
        return None
    if isinstance(value, list):
        return list(value)
    parsed = json.loads(value)
    return list(parsed) if isinstance(parsed, list) else []


def _split_sql(sql: str) -> list[str]:
    parts: list[str] = []
    for chunk in sql.split(";"):
        lines = [line.split("--", 1)[0].strip() for line in chunk.splitlines()]
        statement = " ".join(line for line in lines if line).strip()
        if statement:
            parts.append(statement)
    return parts


def _api_key_dict(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "key_hash": row["key_hash"],
        "key_prefix": row["key_prefix"],
        "tenant_slug": row["tenant_slug"],
        "project_id": row.get("project_id"),
        "project_config_ref": row.get("project_config_ref"),
        "scopes": _json_list(row.get("scopes")),
        "kind": row["kind"],
        "label": row.get("label"),
        "created_at": _aware(row.get("created_at")),
        "revoked_at": _aware(row.get("revoked_at")),
    }


def _jti_dict(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "jti": row["jti"],
        "api_key_id": row.get("api_key_id"),
        "subject": row.get("subject"),
        "exp": int(row["exp"]),
        "issued_at": _aware(row.get("issued_at")),
        "revoked_at": _aware(row.get("revoked_at")),
    }


def _license_dict(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "license_id": row["license_id"],
        "customer_slug": row["customer_slug"],
        "hosts": _json_list(row.get("hosts")),
        "services": _json_list_or_none(row.get("services")),
        "issued_at": _aware(row.get("issued_at")),
        "expires_at": int(row["expires_at"]),
        "revoked_at": _aware(row.get("revoked_at")),
        "label": row.get("label"),
        "terms_version": row.get("terms_version"),
    }


_PRODUCT_SESSION_FIELDS = (
    "session_id",
    "project",
    "user_id",
    "refresh_hash",
    "access_jti",
    "access_exp",
    "family_id",
    "refresh_exp",
)


def _product_session_dict(row: dict[str, Any]) -> dict[str, Any]:
    return {
        **row,
        "refresh_exp": int(row["refresh_exp"]),
        "used_at": _aware(row.get("used_at")),
        "revoked_at": _aware(row.get("revoked_at")),
    }


class D1Store:
    """Four digikey tables over D1's query API."""

    def __init__(
        self,
        database_id: str,
        *,
        account_id: str,
        api_token: str,
        http_post: HttpPost | None = None,
        sleep: SleepFn | None = None,
    ) -> None:
        self.database_id = database_id
        self._http = D1HttpClient(
            database_id,
            account_id=account_id,
            api_token=api_token,
            http_post=http_post,
            sleep=sleep,
        )

    def __repr__(self) -> str:
        return f"D1Store(database_id={self.database_id!r})"

    def init(self) -> None:
        statements = [(sql, []) for sql in _split_sql(_SCHEMA_PATH.read_text(encoding="utf-8"))]
        self._http.execute_batch(statements, operation="init_schema")

    def insert_api_key(self, fields: dict[str, Any]) -> dict[str, Any]:
        key_id = fields.get("id") or str(uuid.uuid4())
        created_at = fields.get("created_at") or utcnow()
        self._http.query(
            f"INSERT INTO digikey_api_keys ({_API_KEY_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                key_id,
                fields["key_hash"],
                fields["key_prefix"],
                fields["tenant_slug"],
                fields.get("project_id"),
                fields.get("project_config_ref"),
                json.dumps(list(fields.get("scopes") or [])),
                fields.get("kind") or "standard",
                fields.get("label"),
                created_at,
                fields.get("revoked_at"),
            ],
            operation="insert_api_key",
        )
        loaded = self.get_api_key(key_id)
        if loaded is None:
            raise NotFound(f"key not found after insert: {key_id}")
        return loaded

    def get_api_key(self, key_id: str) -> dict[str, Any] | None:
        rows = self._http.query(
            f"SELECT {_API_KEY_COLUMNS} FROM digikey_api_keys WHERE id = ?",
            [key_id],
            operation="get_api_key",
            require_primary=True,
        )
        return _api_key_dict(rows[0]) if rows else None

    def find_api_keys_by_prefix(self, prefix: str) -> list[dict[str, Any]]:
        rows = self._http.query(
            f"SELECT {_API_KEY_COLUMNS} FROM digikey_api_keys WHERE key_prefix = ?",
            [prefix],
            operation="find_api_keys_by_prefix",
            require_primary=True,
        )
        return [_api_key_dict(row) for row in rows]

    def find_live_api_key_by_label(self, label: str) -> dict[str, Any] | None:
        rows = self._http.query(
            f"SELECT {_API_KEY_COLUMNS} FROM digikey_api_keys "
            "WHERE label = ? AND revoked_at IS NULL",
            [label],
            operation="find_live_api_key_by_label",
            require_primary=True,
        )
        return _api_key_dict(rows[0]) if rows else None

    def set_api_key_revoked_at(self, key_id: str, revoked_at: datetime) -> None:
        existing = self.get_api_key(key_id)
        if existing is None:
            raise NotFound(f"key not found: {key_id}")
        self._http.query(
            "UPDATE digikey_api_keys SET revoked_at = ? WHERE id = ?",
            [revoked_at, key_id],
            operation="set_api_key_revoked_at",
        )

    def get_profile_pointer(self, subject: str) -> dict[str, Any] | None:
        subj = subject.strip()
        if not subj:
            return None
        rows = self._http.query(
            "SELECT id, subject, tenant_slug, profile_version FROM digikey_user_profile_pointers "
            "WHERE subject = ? AND deleted_at IS NULL",
            [subj],
            operation="get_profile_pointer",
            require_primary=True,
        )
        if not rows:
            return None
        row = rows[0]
        return {
            "profile_id": row["id"],
            "profile_version": int(row["profile_version"]),
            "subject": row["subject"],
            "tenant_slug": row["tenant_slug"],
        }

    def create_profile_pointer(
        self,
        *,
        subject: str,
        tenant_slug: str,
        profile_id: str | None = None,
    ) -> dict[str, Any]:
        subj = subject.strip()
        tenant = tenant_slug.strip()
        if not subj or not tenant:
            raise ValueError("subject and tenant_slug are required")
        if self.get_profile_pointer(subj) is not None:
            raise ValueError(f"profile pointer already exists for subject={subj!r}")
        pointer_id = (profile_id or str(uuid.uuid4())).strip()
        now = utcnow()
        try:
            self._http.query(
                "INSERT INTO digikey_user_profile_pointers ("
                "id, subject, tenant_slug, profile_version, created_at, updated_at, deleted_at"
                ") VALUES (?, ?, ?, ?, ?, ?, NULL)",
                [pointer_id, subj, tenant, 1, now, now],
                operation="create_profile_pointer",
            )
        except UniqueViolation as exc:
            raise ValueError(f"profile pointer already exists for subject={subj!r}") from exc
        loaded = self.get_profile_pointer(subj)
        if loaded is None:
            raise NotFound(f"profile pointer missing after insert: {subj}")
        return loaded

    def bump_profile_version(self, subject: str) -> dict[str, Any]:
        # Lost update on purpose: read the integer, add one in Python, write that
        # value. Two overlapping bumps can both store the same next integer.
        current = self.get_profile_pointer(subject)
        if current is None:
            raise ValueError(f"no profile pointer for subject={subject.strip()!r}")
        nxt = int(current["profile_version"]) + 1
        self._http.query(
            "UPDATE digikey_user_profile_pointers SET profile_version = ?, updated_at = ? "
            "WHERE subject = ? AND deleted_at IS NULL",
            [nxt, utcnow(), subject.strip()],
            operation="bump_profile_version",
        )
        loaded = self.get_profile_pointer(subject)
        if loaded is None:
            raise ValueError(f"no profile pointer for subject={subject.strip()!r}")
        return loaded

    def insert_jti(self, fields: dict[str, Any]) -> None:
        self._http.query(
            f"INSERT INTO digikey_jti_issued ({_JTI_COLUMNS}) VALUES (?, ?, ?, ?, ?, NULL)",
            [
                fields["jti"],
                fields.get("api_key_id"),
                fields.get("subject"),
                int(fields["exp"]),
                fields.get("issued_at") or utcnow(),
            ],
            operation="insert_jti",
        )

    def get_jti(self, jti: str) -> dict[str, Any] | None:
        rows = self._http.query(
            f"SELECT {_JTI_COLUMNS} FROM digikey_jti_issued WHERE jti = ?",
            [jti],
            operation="get_jti",
            require_primary=True,
        )
        return _jti_dict(rows[0]) if rows else None

    def list_live_jtis_for_key(self, api_key_id: str, now_ts: int) -> list[dict[str, Any]]:
        rows = self._http.query(
            "SELECT jti, exp FROM digikey_jti_issued WHERE api_key_id = ? AND exp > ?",
            [api_key_id, now_ts],
            operation="list_live_jtis_for_key",
            require_primary=True,
        )
        return [{"jti": row["jti"], "exp": int(row["exp"])} for row in rows]

    def list_live_jtis_for_subject(self, subject: str, now_ts: int) -> list[dict[str, Any]]:
        rows = self._http.query(
            "SELECT jti, exp FROM digikey_jti_issued "
            "WHERE subject = ? AND revoked_at IS NULL AND exp > ?",
            [subject, now_ts],
            operation="list_live_jtis_for_subject",
            require_primary=True,
        )
        return [{"jti": row["jti"], "exp": int(row["exp"])} for row in rows]

    def mark_jtis_revoked(self, jtis: list[str], revoked_at: datetime) -> None:
        if not jtis:
            return
        statements: list[tuple[str, list[Any]]] = []
        for start in range(0, len(jtis), _JTI_REVOKE_CHUNK):
            chunk = jtis[start : start + _JTI_REVOKE_CHUNK]
            placeholders = ", ".join("?" for _ in chunk)
            statements.append(
                (
                    f"UPDATE digikey_jti_issued SET revoked_at = ? WHERE jti IN ({placeholders})",
                    [revoked_at, *chunk],
                )
            )
        self._http.execute_batch(statements, operation="mark_jtis_revoked")

    def list_rehydrate_jtis(self, now_ts: int) -> list[dict[str, Any]]:
        rows = self._http.query(
            "SELECT j.jti AS jti, j.exp AS exp FROM digikey_jti_issued j "
            "LEFT JOIN digikey_api_keys k ON j.api_key_id = k.id "
            "WHERE (k.revoked_at IS NOT NULL OR j.revoked_at IS NOT NULL) AND j.exp > ?",
            [now_ts],
            operation="list_rehydrate_jtis",
            require_primary=True,
        )
        return [{"jti": str(row["jti"]), "exp": int(row["exp"])} for row in rows]

    def insert_license(self, fields: dict[str, Any]) -> dict[str, Any]:
        services = fields.get("services")
        services_param = None if services is None else json.dumps(list(services))
        label = fields.get("label")
        self._http.query(
            f"INSERT INTO digikey_licenses ({_LICENSE_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?)",
            [
                fields["license_id"],
                fields["customer_slug"],
                json.dumps(list(fields.get("hosts") or [])),
                services_param,
                fields.get("issued_at") or utcnow(),
                int(fields["expires_at"]),
                _blank_to_none(label),
                _blank_to_none(fields.get("terms_version")),
            ],
            operation="insert_license",
        )
        loaded = self.get_license(fields["license_id"])
        if loaded is None:
            raise NotFound(f"license missing after insert: {fields['license_id']}")
        return loaded

    def get_license(self, license_id: str) -> dict[str, Any] | None:
        rows = self._http.query(
            f"SELECT {_LICENSE_COLUMNS} FROM digikey_licenses WHERE license_id = ?",
            [license_id],
            operation="get_license",
            require_primary=True,
        )
        return _license_dict(rows[0]) if rows else None

    def heartbeat_license(self, license_id: str) -> dict[str, Any] | None:
        rows = self._http.query(
            "SELECT license_id, customer_slug, expires_at, revoked_at "
            "FROM digikey_licenses WHERE license_id = ?",
            [license_id],
            operation="heartbeat_license",
            require_primary=True,
        )
        if not rows:
            return None
        row = rows[0]
        return {
            "license_id": row["license_id"],
            "customer_slug": row["customer_slug"],
            "expires_at": int(row["expires_at"]),
            "revoked_at": _aware(row.get("revoked_at")),
        }

    def revoke_license(self, license_id: str) -> bool:
        rows = self._http.query(
            "SELECT license_id, revoked_at FROM digikey_licenses WHERE license_id = ?",
            [license_id],
            operation="revoke_license_read",
            require_primary=True,
        )
        if not rows:
            raise NotFound(f"license not found: {license_id}")
        if rows[0].get("revoked_at") is not None:
            return True
        self._http.query(
            "UPDATE digikey_licenses SET revoked_at = ? WHERE license_id = ?",
            [utcnow(), license_id],
            operation="revoke_license",
        )
        return False

    def insert_product_user(self, fields: dict[str, Any]) -> None:
        self._http.query(
            "INSERT INTO digikey_product_users (project, user_id, email_verified, created_at) "
            "VALUES (?, ?, ?, ?)",
            [
                fields["project"],
                fields["user_id"],
                fields["email_verified"],
                fields.get("created_at") or utcnow(),
            ],
            operation="insert_product_user",
        )

    def insert_provider_identity(self, fields: dict[str, Any]) -> None:
        self._http.query(
            "INSERT INTO digikey_provider_identities (project, provider, provider_subject, user_id) "
            "VALUES (?, ?, ?, ?)",
            [fields["project"], fields["provider"], fields["provider_subject"], fields["user_id"]],
            operation="insert_provider_identity",
        )

    def insert_membership(self, fields: dict[str, Any]) -> None:
        self._http.query(
            "INSERT INTO digikey_memberships (project, workspace_id, user_id, role) "
            "VALUES (?, ?, ?, ?)",
            [fields["project"], fields["workspace_id"], fields["user_id"], fields["role"]],
            operation="insert_membership",
        )

    def get_provider_identity(
        self, project: str, provider: str, provider_subject: str
    ) -> dict[str, Any] | None:
        rows = self._http.query(
            "SELECT project, provider, provider_subject, user_id FROM digikey_provider_identities "
            "WHERE project = ? AND provider = ? AND provider_subject = ?",
            [project, provider, provider_subject],
            operation="get_provider_identity",
            require_primary=True,
        )
        return rows[0] if rows else None

    def list_product_user_ids(self, project: str) -> list[str]:
        rows = self._http.query(
            "SELECT user_id FROM digikey_product_users WHERE project = ? ORDER BY user_id",
            [project],
            operation="list_product_user_ids",
            require_primary=True,
        )
        return [row["user_id"] for row in rows]

    def get_membership(
        self, project: str, workspace_id: str, user_id: str
    ) -> dict[str, Any] | None:
        rows = self._http.query(
            "SELECT project, workspace_id, user_id, role FROM digikey_memberships "
            "WHERE project = ? AND workspace_id = ? AND user_id = ?",
            [project, workspace_id, user_id],
            operation="get_membership",
            require_primary=True,
        )
        return rows[0] if rows else None

    def get_product_user(self, project: str, user_id: str) -> dict[str, Any] | None:
        rows = self._http.query(
            "SELECT project, user_id FROM digikey_product_users WHERE project = ? AND user_id = ?",
            [project, user_id],
            operation="get_product_user",
            require_primary=True,
        )
        return rows[0] if rows else None

    def insert_product_session(self, fields: dict[str, Any]) -> None:
        self._http.query(
            "INSERT INTO digikey_product_sessions "
            "(session_id, project, user_id, refresh_hash, access_jti, access_exp, "
            "family_id, refresh_exp) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [fields[name] for name in _PRODUCT_SESSION_FIELDS],
            operation="insert_product_session",
        )

    def get_product_session(self, session_id: str) -> dict[str, Any] | None:
        rows = self._http.query(
            "SELECT * FROM digikey_product_sessions WHERE session_id = ?",
            [session_id],
            operation="get_product_session",
            require_primary=True,
        )
        return _product_session_dict(rows[0]) if rows else None

    def find_product_session(self, refresh_hash: str) -> dict[str, Any] | None:
        rows = self._http.query(
            "SELECT * FROM digikey_product_sessions WHERE refresh_hash = ?",
            [refresh_hash],
            operation="find_product_session",
            require_primary=True,
        )
        return _product_session_dict(rows[0]) if rows else None

    def rotate_product_session(
        self, session_id: str, fields: dict[str, Any], used_at: datetime
    ) -> bool:
        # D1 executes a batch transactionally. Insert only while the old row is
        # active and unexpired, then consume it only if this batch inserted its successor.
        now_ts = int(used_at.timestamp())
        self._http.execute_batch(
            [
                (
                    "INSERT INTO digikey_product_sessions "
                    "(session_id, project, user_id, refresh_hash, access_jti, access_exp, "
                    "family_id, refresh_exp) "
                    "SELECT ?, ?, ?, ?, ?, ?, ?, ? FROM digikey_product_sessions "
                    "WHERE session_id = ? AND used_at IS NULL AND revoked_at IS NULL "
                    "AND refresh_exp > ?",
                    [*[fields[name] for name in _PRODUCT_SESSION_FIELDS], session_id, now_ts],
                ),
                (
                    "UPDATE digikey_product_sessions SET used_at = ? WHERE session_id = ? "
                    "AND used_at IS NULL AND revoked_at IS NULL AND refresh_exp > ? "
                    "AND EXISTS (SELECT 1 FROM digikey_product_sessions WHERE session_id = ?)",
                    [used_at, session_id, now_ts, fields["session_id"]],
                ),
            ],
            operation="rotate_product_session",
        )
        return self.get_product_session(fields["session_id"]) is not None

    def set_product_session_revoked_at(self, session_id: str, revoked_at: datetime) -> None:
        self._http.query(
            "UPDATE digikey_product_sessions SET revoked_at = ? WHERE session_id = ?",
            [revoked_at, session_id],
            operation="set_product_session_revoked_at",
        )

    def revoke_product_session_family(self, family_id: str, revoked_at: datetime) -> list[str]:
        self._http.query(
            "UPDATE digikey_product_sessions SET revoked_at = ? "
            "WHERE family_id = ? AND revoked_at IS NULL",
            [revoked_at, family_id],
            operation="revoke_product_session_family",
        )
        rows = self._http.query(
            "SELECT access_jti FROM digikey_product_sessions WHERE family_id = ?",
            [family_id],
            operation="revoke_product_session_family",
            require_primary=True,
        )
        return [row["access_jti"] for row in rows]
