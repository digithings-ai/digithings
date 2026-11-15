"""Dry-run product import. Counts only, and a temp SQLite apply."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from digikey.product_identity import IdentityConflict, attach_identity, put_membership, put_user
from digikey.store.errors import UniqueViolation

_COUNT_FIELDS = (
    "core_users",
    "twelvex_users",
    "shared_user_ids",
    "shared_email_count",
    "linked_by_email",
    "core_identities",
    "twelvex_identities",
    "identity_conflicts",
    "core_memberships",
    "unresolved_memberships",
    "core_workspaces",
    "stripe_customer_ids",
    "stripe_subscription_ids",
    "workspaces_status_active",
    "fx_hub_grant_rows",
    "fx_hub_grants_linked",
)

_USER_COLUMNS = ("id", "email", "email_confirmed_at")
_IDENTITY_COLUMNS = ("provider_id", "user_id", "provider")
_MEMBER_COLUMNS = ("workspace_id", "user_id", "role")
_WORKSPACE_COLUMNS = (
    "id",
    "stripe_customer_id",
    "stripe_subscription_id",
    "subscription_status",
)


@dataclass(frozen=True)
class ImportReport:
    """Count fields only. Render never includes a dump value."""

    core_users: int
    twelvex_users: int
    shared_user_ids: int
    shared_email_count: int
    linked_by_email: int
    core_identities: int
    twelvex_identities: int
    identity_conflicts: int
    core_memberships: int
    unresolved_memberships: int
    core_workspaces: int
    stripe_customer_ids: int
    stripe_subscription_ids: int
    workspaces_status_active: int
    fx_hub_grant_rows: int
    fx_hub_grants_linked: int

    def render(self) -> str:
        return "\n".join(f"{name}={getattr(self, name)}" for name in _COUNT_FIELDS)


@dataclass(frozen=True)
class _User:
    user_id: str
    email_hash: str | None
    email_verified: bool


@dataclass(frozen=True)
class _Identity:
    provider: str
    provider_subject: str
    user_id: str


@dataclass(frozen=True)
class _Membership:
    workspace_id: str
    user_id: str
    role: str


@dataclass(frozen=True)
class _Workspace:
    workspace_id: str
    stripe_customer_id: str | None
    stripe_subscription_id: str | None
    subscription_status: str | None


@dataclass
class _Dump:
    users: list[_User]
    identities: list[_Identity]
    memberships: list[_Membership]
    workspaces: list[_Workspace]
    grant_rows: int


class _SqliteProductStore:
    """sqlite3 store for put_user, attach_identity, and put_membership."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def insert_product_user(self, fields: dict[str, object]) -> None:
        self._insert(
            "INSERT INTO digikey_product_users "
            "(project, user_id, email_verified, created_at) VALUES (?, ?, ?, ?)",
            (
                fields["project"],
                fields["user_id"],
                1 if fields["email_verified"] else 0,
                _now(),
            ),
        )

    def insert_provider_identity(self, fields: dict[str, object]) -> None:
        self._insert(
            "INSERT INTO digikey_provider_identities "
            "(project, provider, provider_subject, user_id) VALUES (?, ?, ?, ?)",
            (
                fields["project"],
                fields["provider"],
                fields["provider_subject"],
                fields["user_id"],
            ),
        )

    def insert_membership(self, fields: dict[str, object]) -> None:
        self._insert(
            "INSERT INTO digikey_memberships (project, workspace_id, user_id, role) "
            "VALUES (?, ?, ?, ?)",
            (
                fields["project"],
                fields["workspace_id"],
                fields["user_id"],
                fields["role"],
            ),
        )

    def insert_stripe_customer(self, project: str, workspace_id: str, customer_id: str) -> None:
        self._insert(
            "INSERT INTO digikey_import_stripe_customers "
            "(project, workspace_id, stripe_customer_id) VALUES (?, ?, ?)",
            (project, workspace_id, customer_id),
        )

    def _insert(self, sql: str, params: tuple[object, ...]) -> None:
        try:
            self._connection.execute(sql, params)
        except sqlite3.IntegrityError as exc:
            raise UniqueViolation("import row already exists") from exc


def dry_run_product_import(core_sql: Path, twelvex_sql: Path) -> ImportReport:
    """Count the two dumps. Nothing is written."""
    return _report(_read_dump(Path(core_sql)), _read_dump(Path(twelvex_sql)))


def apply_product_import(
    core_sql: Path, twelvex_sql: Path, *, sqlite_path: Path | str
) -> ImportReport:
    """Apply allowlisted rows to one temp sqlite file and return the same counts."""
    target = _temp_sqlite(sqlite_path)
    core = _read_dump(Path(core_sql))
    twelve = _read_dump(Path(twelvex_sql))
    connection = sqlite3.connect(target)
    try:
        _create_schema(connection)
        store = _SqliteProductStore(connection)
        _write_dump(store, "core", core)
        _write_dump(store, "twelve-x", twelve)
        connection.commit()
    finally:
        connection.close()
    return _report(core, twelve)


def _temp_sqlite(sqlite_path: Path | str) -> Path:
    raw = sqlite_path if isinstance(sqlite_path, str) else os.fspath(sqlite_path)
    lowered = raw.strip().lower()
    if lowered.startswith(("d1:", "postgres:", "postgresql:")):
        raise ValueError("sqlite_path must be a local temp sqlite file")
    path = Path(raw)
    if path.suffix != ".sqlite":
        raise ValueError("sqlite_path must use the .sqlite suffix")
    resolved = path.resolve()
    if resolved.suffix != ".sqlite":
        raise ValueError("sqlite_path must use the .sqlite suffix")
    temp_root = Path(tempfile.gettempdir()).resolve()
    try:
        resolved.relative_to(temp_root)
    except ValueError as exc:
        raise ValueError("sqlite_path must stay inside the temp directory") from exc
    return resolved


def _report(core: _Dump, twelve: _Dump) -> ImportReport:
    core_ids = {row.user_id for row in core.users}
    twelve_ids = {row.user_id for row in twelve.users}
    core_emails = {row.email_hash for row in core.users if row.email_hash}
    twelve_emails = {row.email_hash for row in twelve.users if row.email_hash}
    return ImportReport(
        core_users=len(core.users),
        twelvex_users=len(twelve.users),
        shared_user_ids=len(core_ids & twelve_ids),
        shared_email_count=len(core_emails & twelve_emails),
        linked_by_email=0,
        core_identities=len(core.identities),
        twelvex_identities=len(twelve.identities),
        identity_conflicts=_conflicts(core) + _conflicts(twelve),
        core_memberships=len(core.memberships),
        unresolved_memberships=_unresolved(core) + _unresolved(twelve),
        core_workspaces=len(core.workspaces),
        stripe_customer_ids=_present(core, "customer") + _present(twelve, "customer"),
        stripe_subscription_ids=_present(core, "subscription") + _present(twelve, "subscription"),
        workspaces_status_active=_active(core) + _active(twelve),
        fx_hub_grant_rows=core.grant_rows + twelve.grant_rows,
        fx_hub_grants_linked=0,
    )


def _conflicts(dump: _Dump) -> int:
    seen: set[tuple[str, str]] = set()
    conflicts = 0
    for row in dump.identities:
        key = (row.provider, row.provider_subject)
        if key in seen:
            conflicts += 1
            continue
        seen.add(key)
    return conflicts


def _unresolved(dump: _Dump) -> int:
    user_ids = {row.user_id for row in dump.users}
    return sum(1 for row in dump.memberships if row.user_id not in user_ids)


def _present(dump: _Dump, kind: str) -> int:
    count = 0
    for row in dump.workspaces:
        value = row.stripe_customer_id if kind == "customer" else row.stripe_subscription_id
        if value:
            count += 1
    return count


def _active(dump: _Dump) -> int:
    return sum(1 for row in dump.workspaces if row.subscription_status == "active")


def _write_dump(store: _SqliteProductStore, project: str, dump: _Dump) -> None:
    user_ids = {row.user_id for row in dump.users}
    for row in dump.users:
        put_user(store, project=project, user_id=row.user_id, email_verified=row.email_verified)
    for row in dump.identities:
        try:
            attach_identity(
                store,
                project=project,
                provider=row.provider,
                provider_subject=row.provider_subject,
                user_id=row.user_id,
            )
        except IdentityConflict:
            continue
    for row in dump.memberships:
        if row.user_id not in user_ids:
            continue
        put_membership(
            store,
            project=project,
            workspace_id=row.workspace_id,
            user_id=row.user_id,
            role=row.role,
        )
    for row in dump.workspaces:
        if not row.stripe_customer_id:
            continue
        store.insert_stripe_customer(project, row.workspace_id, row.stripe_customer_id)


def _create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS digikey_product_users (
          project TEXT NOT NULL,
          user_id TEXT NOT NULL,
          email_verified INTEGER NOT NULL,
          created_at TEXT NOT NULL,
          PRIMARY KEY (project, user_id)
        );
        CREATE TABLE IF NOT EXISTS digikey_provider_identities (
          project TEXT NOT NULL,
          provider TEXT NOT NULL,
          provider_subject TEXT NOT NULL,
          user_id TEXT NOT NULL,
          PRIMARY KEY (project, provider, provider_subject)
        );
        CREATE TABLE IF NOT EXISTS digikey_memberships (
          project TEXT NOT NULL,
          workspace_id TEXT NOT NULL,
          user_id TEXT NOT NULL,
          role TEXT NOT NULL,
          PRIMARY KEY (project, workspace_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS digikey_import_stripe_customers (
          project TEXT NOT NULL,
          workspace_id TEXT NOT NULL,
          stripe_customer_id TEXT NOT NULL,
          PRIMARY KEY (project, workspace_id)
        );
        """
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_dump(path: Path) -> _Dump:
    users: list[_User] = []
    identities: list[_Identity] = []
    memberships: list[_Membership] = []
    workspaces: list[_Workspace] = []
    grant_rows = 0
    current: str | None = None
    indexes: dict[str, int] | None = None
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if current is None:
                header = _copy_header(line)
                if header is None:
                    continue
                table, columns = header
                if table == "public.fx_hub_grants":
                    current = table
                    indexes = None
                    continue
                wanted = _wanted_columns(table)
                if wanted is None:
                    current = "__skip__"
                    continue
                missing = [name for name in wanted if name not in columns]
                if missing:
                    raise ValueError(f"{table} is missing {missing[0]}")
                current = table
                indexes = {name: columns.index(name) for name in wanted}
                continue
            if line.rstrip("\r\n") == r"\.":
                current = None
                indexes = None
                continue
            if current == "__skip__" or current == "public.fx_hub_grants":
                if current == "public.fx_hub_grants":
                    grant_rows += 1
                continue
            raw = {name: _unescape(value) for name, value in _columns(line, indexes or {}).items()}
            if current == "auth.users":
                user = _user_from(raw)
                if user is not None:
                    users.append(user)
            elif current == "auth.identities":
                identity = _identity_from(raw)
                if identity is not None:
                    identities.append(identity)
            elif current == "public.workspace_members":
                membership = _membership_from(raw)
                if membership is not None:
                    memberships.append(membership)
            elif current == "public.workspaces":
                workspace = _workspace_from(raw)
                if workspace is not None:
                    workspaces.append(workspace)
    return _Dump(users, identities, memberships, workspaces, grant_rows)


def _wanted_columns(table: str) -> tuple[str, ...] | None:
    if table == "auth.users":
        return _USER_COLUMNS
    if table == "auth.identities":
        return _IDENTITY_COLUMNS
    if table == "public.workspace_members":
        return _MEMBER_COLUMNS
    if table == "public.workspaces":
        return _WORKSPACE_COLUMNS
    return None


def _copy_header(line: str) -> tuple[str, list[str]] | None:
    if not line.startswith("COPY "):
        return None
    rest = line[len("COPY ") :].rstrip("\r\n")
    marker = ") FROM stdin;"
    if not rest.endswith(marker):
        return None
    open_paren = rest.find(" (")
    if open_paren < 0:
        return None
    table = rest[:open_paren].replace('"', "")
    column_text = rest[open_paren + 2 : -len(marker)]
    columns = [part.strip().strip('"') for part in column_text.split(",")]
    return table, columns


def _columns(line: str, indexes: dict[str, int]) -> dict[str, str]:
    wanted = {index: name for name, index in indexes.items()}
    if not wanted:
        return {}
    max_index = max(wanted)
    found: dict[str, str] = {}
    text = line[:-1] if line.endswith("\n") else line
    if text.endswith("\r"):
        text = text[:-1]
    column = 0
    index = 0
    start = 0
    length = len(text)
    while index <= length:
        if index == length or text[index] == "\t":
            if column in wanted:
                found[wanted[column]] = text[start:index]
            column += 1
            start = index + 1
            if column > max_index:
                break
        elif text[index] == "\\":
            index += 1
        index += 1
    return found


def _unescape(raw: str) -> str | None:
    if raw == r"\N":
        return None
    if "\\" not in raw:
        return raw
    chars: list[str] = []
    index = 0
    while index < len(raw):
        if raw[index] == "\\" and index + 1 < len(raw):
            chars.append(
                {
                    "\\": "\\",
                    "t": "\t",
                    "n": "\n",
                    "r": "\r",
                    "b": "\b",
                    "f": "\f",
                    "v": "\v",
                }.get(raw[index + 1], raw[index + 1])
            )
            index += 2
            continue
        chars.append(raw[index])
        index += 1
    return "".join(chars)


def _email_hash(email: str | None) -> str | None:
    if not email:
        return None
    return hashlib.sha256(email.encode("utf-8")).hexdigest()


def _user_from(raw: dict[str, str | None]) -> _User | None:
    user_id = raw.get("id")
    if not user_id:
        return None
    email = raw.get("email")
    verified = raw.get("email_confirmed_at") is not None
    return _User(user_id=user_id, email_hash=_email_hash(email), email_verified=verified)


def _identity_from(raw: dict[str, str | None]) -> _Identity | None:
    provider = raw.get("provider")
    subject = raw.get("provider_id")
    user_id = raw.get("user_id")
    if not provider or not subject or not user_id:
        return None
    return _Identity(provider=provider, provider_subject=subject, user_id=user_id)


def _membership_from(raw: dict[str, str | None]) -> _Membership | None:
    workspace_id = raw.get("workspace_id")
    user_id = raw.get("user_id")
    role = raw.get("role")
    if not workspace_id or not user_id or not role:
        return None
    return _Membership(workspace_id=workspace_id, user_id=user_id, role=role)


def _workspace_from(raw: dict[str, str | None]) -> _Workspace | None:
    workspace_id = raw.get("id")
    if not workspace_id:
        return None
    return _Workspace(
        workspace_id=workspace_id,
        stripe_customer_id=raw.get("stripe_customer_id"),
        stripe_subscription_id=raw.get("stripe_subscription_id"),
        subscription_status=raw.get("subscription_status"),
    )
