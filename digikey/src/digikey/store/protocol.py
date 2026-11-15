"""Mapping-shaped durable store for the four digikey tables.

Callers pass and receive dicts, the same shape ``license_heartbeat.get_license_row``
already returns. Adapters do not leak SQLAlchemy rows or D1 envelopes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol


class DurableStore(Protocol):
    def init(self) -> None:
        """Apply the schema. Idempotent."""

    def insert_api_key(self, fields: dict[str, Any]) -> dict[str, Any]:
        """Insert one API key row. The raw key is not a field."""

    def get_api_key(self, key_id: str) -> dict[str, Any] | None:
        """Fetch one key by id, or None."""

    def find_api_keys_by_prefix(self, prefix: str) -> list[dict[str, Any]]:
        """Every key row with this prefix. Security-critical on D1."""

    def find_live_api_key_by_label(self, label: str) -> dict[str, Any] | None:
        """One non-revoked key with this label, or None."""

    def set_api_key_revoked_at(self, key_id: str, revoked_at: datetime) -> None:
        """Persist ``revoked_at``. The caller writes Redis first."""

    def get_profile_pointer(self, subject: str) -> dict[str, Any] | None:
        """Active pointer, or None. Security-critical on the BFF exchange."""

    def create_profile_pointer(
        self,
        *,
        subject: str,
        tenant_slug: str,
        profile_id: str | None = None,
    ) -> dict[str, Any]:
        """Insert version 1. Raises ``ValueError`` when the subject exists."""

    def bump_profile_version(self, subject: str) -> dict[str, Any]:
        """Select, add one, write. A lost update stays a lost update."""

    def insert_jti(self, fields: dict[str, Any]) -> None:
        """Insert one issued-jti row. Raises ``UniqueViolation`` on conflict."""

    def get_jti(self, jti: str) -> dict[str, Any] | None:
        """Fetch one jti row. Security-critical on the duplicate-jti retry."""

    def list_live_jtis_for_key(self, api_key_id: str, now_ts: int) -> list[dict[str, Any]]:
        """Live (``exp > now_ts``) jtis for a key. Security-critical."""

    def list_live_jtis_for_subject(self, subject: str, now_ts: int) -> list[dict[str, Any]]:
        """Live, not-yet-revoked jtis for a BFF subject. Security-critical."""

    def mark_jtis_revoked(self, jtis: list[str], revoked_at: datetime) -> None:
        """Set ``revoked_at`` on these jti rows. No-op when ``jtis`` is empty."""

    def list_rehydrate_jtis(self, now_ts: int) -> list[dict[str, Any]]:
        """Live jtis whose key or own ``revoked_at`` is set. ``{jti, exp}``."""

    def insert_license(self, fields: dict[str, Any]) -> dict[str, Any]:
        """Append-only mint. ``services is None`` stays NULL."""

    def get_license(self, license_id: str) -> dict[str, Any] | None:
        """Full license row, or None. Not the heartbeat reader."""

    def heartbeat_license(self, license_id: str) -> dict[str, Any] | None:
        """The four heartbeat columns, or None. Security-critical."""

    def revoke_license(self, license_id: str) -> bool:
        """Set ``revoked_at``. True when already revoked. ``NotFound`` when missing."""

    def insert_product_user(self, fields: dict[str, Any]) -> None:
        """Insert a project-scoped user; duplicate keys raise UniqueViolation."""

    def insert_provider_identity(self, fields: dict[str, Any]) -> None:
        """Insert a subject link; duplicate keys raise UniqueViolation."""

    def get_provider_identity(
        self, project: str, provider: str, provider_subject: str
    ) -> dict[str, Any] | None:
        """Exact project/provider/subject link, or None. Security-critical."""

    def list_product_user_ids(self, project: str) -> list[str]:
        """Sorted original ids for this project only."""

    def insert_membership(self, fields: dict[str, Any]) -> None:
        """Insert a project/workspace/user role; duplicate keys raise UniqueViolation."""

    def get_membership(
        self, project: str, workspace_id: str, user_id: str
    ) -> dict[str, Any] | None:
        """Exact membership, or None. Security-critical."""

    def get_product_user(self, project: str, user_id: str) -> dict[str, Any] | None:
        """Exact project/user lookup, or None. Security-critical."""

    def insert_product_session(self, fields: dict[str, Any]) -> None:
        """Insert a session containing only the refresh hash."""

    def get_product_session(self, session_id: str) -> dict[str, Any] | None:
        """Fetch one session by id."""

    def find_product_session(self, refresh_hash: str) -> dict[str, Any] | None:
        """Find a refresh hash using a primary read."""

    def rotate_product_session(
        self, session_id: str, fields: dict[str, Any], used_at: datetime
    ) -> bool:
        """Consume an active, unexpired row and insert its successor. False on replay."""

    def set_product_session_revoked_at(self, session_id: str, revoked_at: datetime) -> None:
        """Disable refresh for this session."""

    def revoke_product_session_family(self, family_id: str, revoked_at: datetime) -> list[str]:
        """Revoke every session in this rotation family and return their access JTIs."""
