"""SQLAlchemy adapter. SQLite behaviour stays, including the non-atomic bump."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError

from digikey.db_schema import (
    ApiKeyRow,
    JtiIssuedRow,
    LicenseRow,
    MembershipRow,
    ProductSessionRow,
    ProductUserRow,
    ProviderIdentityRow,
    utcnow,
)
from digikey.profile_pointer import (
    bump_profile_version,
    create_profile_pointer,
    get_profile_pointer,
)
from digikey.store.errors import NotFound, StoreUnavailable, UniqueViolation


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _json_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return list(value)
    if isinstance(value, str):
        parsed = json.loads(value)
        return list(parsed) if isinstance(parsed, list) else []
    return list(value)


def _json_list_or_none(value: Any) -> list[Any] | None:
    if value is None:
        return None
    return _json_list(value)


def _api_key_dict(row: ApiKeyRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "key_hash": row.key_hash,
        "key_prefix": row.key_prefix,
        "tenant_slug": row.tenant_slug,
        "project_id": row.project_id,
        "project_config_ref": row.project_config_ref,
        "scopes": _json_list(row.scopes),
        "kind": row.kind,
        "label": row.label,
        "created_at": _aware(row.created_at),
        "revoked_at": _aware(row.revoked_at),
    }


def _jti_dict(row: JtiIssuedRow) -> dict[str, Any]:
    return {
        "jti": row.jti,
        "api_key_id": row.api_key_id,
        "subject": row.subject,
        "exp": int(row.exp),
        "issued_at": _aware(row.issued_at),
        "revoked_at": _aware(row.revoked_at),
    }


def _license_dict(row: LicenseRow) -> dict[str, Any]:
    return {
        "license_id": row.license_id,
        "customer_slug": row.customer_slug,
        "hosts": _json_list(row.hosts),
        "services": _json_list_or_none(row.services),
        "issued_at": _aware(row.issued_at),
        "expires_at": int(row.expires_at),
        "revoked_at": _aware(row.revoked_at),
        "label": row.label,
        "terms_version": row.terms_version,
    }


def _blank_to_none(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _raise_integrity(exc: IntegrityError) -> None:
    message = str(exc.orig) if getattr(exc, "orig", None) is not None else str(exc)
    if "UNIQUE" in message.upper():
        raise UniqueViolation(message) from exc
    raise StoreUnavailable(message) from exc


def _product_session_dict(row: ProductSessionRow) -> dict[str, Any]:
    return {
        "session_id": row.session_id,
        "project": row.project,
        "user_id": row.user_id,
        "refresh_hash": row.refresh_hash,
        "access_jti": row.access_jti,
        "access_exp": row.access_exp,
        "family_id": row.family_id,
        "refresh_exp": int(row.refresh_exp),
        "used_at": _aware(row.used_at),
        "revoked_at": _aware(row.revoked_at),
    }


class SqlAlchemyStore:
    """The existing engine. One session per call. Bump stays select, add one, flush."""

    def init(self) -> None:
        from digikey.db import init_sqlalchemy

        init_sqlalchemy()

    def _session(self):
        from digikey.db import session_factory

        return session_factory()()

    def insert_api_key(self, fields: dict[str, Any]) -> dict[str, Any]:
        created_at = fields.get("created_at") or utcnow()
        row = ApiKeyRow(
            id=(fields.get("id") or str(uuid.uuid4())),
            key_hash=fields["key_hash"],
            key_prefix=fields["key_prefix"],
            tenant_slug=fields["tenant_slug"],
            project_id=fields.get("project_id"),
            project_config_ref=fields.get("project_config_ref"),
            scopes=list(fields.get("scopes") or []),
            kind=fields.get("kind") or "standard",
            label=fields.get("label"),
            created_at=created_at,
            revoked_at=fields.get("revoked_at"),
        )
        with self._session() as session:
            session.add(row)
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                _raise_integrity(exc)
            session.refresh(row)
            return _api_key_dict(row)

    def get_api_key(self, key_id: str) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.get(ApiKeyRow, key_id)
            return _api_key_dict(row) if row is not None else None

    def find_api_keys_by_prefix(self, prefix: str) -> list[dict[str, Any]]:
        with self._session() as session:
            rows = session.scalars(select(ApiKeyRow).where(ApiKeyRow.key_prefix == prefix))
            return [_api_key_dict(row) for row in rows]

    def find_live_api_key_by_label(self, label: str) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.scalar(
                select(ApiKeyRow).where(
                    ApiKeyRow.label == label,
                    ApiKeyRow.revoked_at.is_(None),
                )
            )
            return _api_key_dict(row) if row is not None else None

    def set_api_key_revoked_at(self, key_id: str, revoked_at: datetime) -> None:
        with self._session() as session:
            row = session.get(ApiKeyRow, key_id)
            if row is None:
                raise NotFound(f"key not found: {key_id}")
            row.revoked_at = revoked_at
            session.commit()

    def get_profile_pointer(self, subject: str) -> dict[str, Any] | None:
        with self._session() as session:
            pointer = get_profile_pointer(session, subject)
            return pointer.model_dump() if pointer is not None else None

    def create_profile_pointer(
        self,
        *,
        subject: str,
        tenant_slug: str,
        profile_id: str | None = None,
    ) -> dict[str, Any]:
        with self._session() as session:
            try:
                pointer = create_profile_pointer(
                    session,
                    subject=subject,
                    tenant_slug=tenant_slug,
                    profile_id=profile_id,
                )
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise ValueError(f"profile pointer already exists for subject={subject!r}") from exc
            return pointer.model_dump()

    def bump_profile_version(self, subject: str) -> dict[str, Any]:
        with self._session() as session:
            pointer = bump_profile_version(session, subject)
            session.commit()
            return pointer.model_dump()

    def insert_jti(self, fields: dict[str, Any]) -> None:
        row = JtiIssuedRow(
            jti=fields["jti"],
            api_key_id=fields.get("api_key_id"),
            subject=fields.get("subject"),
            exp=int(fields["exp"]),
            issued_at=fields.get("issued_at") or utcnow(),
        )
        with self._session() as session:
            session.add(row)
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                _raise_integrity(exc)

    def get_jti(self, jti: str) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.get(JtiIssuedRow, jti)
            return _jti_dict(row) if row is not None else None

    def list_live_jtis_for_key(self, api_key_id: str, now_ts: int) -> list[dict[str, Any]]:
        with self._session() as session:
            rows = session.scalars(
                select(JtiIssuedRow).where(
                    JtiIssuedRow.api_key_id == api_key_id,
                    JtiIssuedRow.exp > now_ts,
                )
            )
            return [{"jti": row.jti, "exp": int(row.exp)} for row in rows]

    def list_live_jtis_for_subject(self, subject: str, now_ts: int) -> list[dict[str, Any]]:
        with self._session() as session:
            rows = session.scalars(
                select(JtiIssuedRow).where(
                    JtiIssuedRow.subject == subject,
                    JtiIssuedRow.revoked_at.is_(None),
                    JtiIssuedRow.exp > now_ts,
                )
            )
            return [{"jti": row.jti, "exp": int(row.exp)} for row in rows]

    def mark_jtis_revoked(self, jtis: list[str], revoked_at: datetime) -> None:
        if not jtis:
            return
        with self._session() as session:
            session.execute(
                update(JtiIssuedRow).where(JtiIssuedRow.jti.in_(jtis)).values(revoked_at=revoked_at)
            )
            session.commit()

    def list_rehydrate_jtis(self, now_ts: int) -> list[dict[str, Any]]:
        with self._session() as session:
            rows = session.execute(
                select(JtiIssuedRow.jti, JtiIssuedRow.exp)
                .outerjoin(ApiKeyRow, JtiIssuedRow.api_key_id == ApiKeyRow.id)
                .where(
                    or_(
                        ApiKeyRow.revoked_at.is_not(None),
                        JtiIssuedRow.revoked_at.is_not(None),
                    ),
                    JtiIssuedRow.exp > now_ts,
                )
            ).all()
        return [{"jti": str(jti), "exp": int(exp)} for jti, exp in rows]

    def insert_license(self, fields: dict[str, Any]) -> dict[str, Any]:
        services = fields.get("services")
        row = LicenseRow(
            license_id=fields["license_id"],
            customer_slug=fields["customer_slug"],
            hosts=list(fields.get("hosts") or []),
            services=list(services) if services is not None else None,
            issued_at=fields.get("issued_at") or utcnow(),
            expires_at=int(fields["expires_at"]),
            label=_blank_to_none(fields.get("label")),
            terms_version=_blank_to_none(fields.get("terms_version")),
        )
        with self._session() as session:
            session.add(row)
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                _raise_integrity(exc)
            session.refresh(row)
            return _license_dict(row)

    def get_license(self, license_id: str) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.get(LicenseRow, license_id)
            return _license_dict(row) if row is not None else None

    def heartbeat_license(self, license_id: str) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.execute(
                select(
                    LicenseRow.license_id,
                    LicenseRow.customer_slug,
                    LicenseRow.expires_at,
                    LicenseRow.revoked_at,
                ).where(LicenseRow.license_id == license_id)
            ).first()
        if row is None:
            return None
        return {
            "license_id": row.license_id,
            "customer_slug": row.customer_slug,
            "expires_at": int(row.expires_at),
            "revoked_at": _aware(row.revoked_at),
        }

    def revoke_license(self, license_id: str) -> bool:
        with self._session() as session:
            row = session.get(LicenseRow, license_id)
            if row is None:
                raise NotFound(f"license not found: {license_id}")
            if row.revoked_at is not None:
                return True
            row.revoked_at = utcnow()
            session.commit()
            return False

    def insert_product_user(self, fields: dict[str, Any]) -> None:
        with self._session() as session:
            session.add(
                ProductUserRow(
                    project=fields["project"],
                    user_id=fields["user_id"],
                    email_verified=fields["email_verified"],
                    created_at=fields.get("created_at") or utcnow(),
                )
            )
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                _raise_integrity(exc)

    def insert_provider_identity(self, fields: dict[str, Any]) -> None:
        with self._session() as session:
            session.add(
                ProviderIdentityRow(
                    project=fields["project"],
                    provider=fields["provider"],
                    provider_subject=fields["provider_subject"],
                    user_id=fields["user_id"],
                )
            )
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                _raise_integrity(exc)

    def insert_membership(self, fields: dict[str, Any]) -> None:
        with self._session() as session:
            session.add(
                MembershipRow(
                    project=fields["project"],
                    workspace_id=fields["workspace_id"],
                    user_id=fields["user_id"],
                    role=fields["role"],
                )
            )
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                _raise_integrity(exc)

    def get_provider_identity(
        self, project: str, provider: str, provider_subject: str
    ) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.get(ProviderIdentityRow, (project, provider, provider_subject))
            if row is None:
                return None
            return {
                "project": row.project,
                "provider": row.provider,
                "provider_subject": row.provider_subject,
                "user_id": row.user_id,
            }

    def list_product_user_ids(self, project: str) -> list[str]:
        with self._session() as session:
            return list(
                session.scalars(
                    select(ProductUserRow.user_id)
                    .where(ProductUserRow.project == project)
                    .order_by(ProductUserRow.user_id)
                )
            )

    def get_membership(
        self, project: str, workspace_id: str, user_id: str
    ) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.get(MembershipRow, (project, workspace_id, user_id))
            if row is None:
                return None
            return {
                "project": row.project,
                "workspace_id": row.workspace_id,
                "user_id": row.user_id,
                "role": row.role,
            }

    def get_product_user(self, project: str, user_id: str) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.get(ProductUserRow, (project, user_id))
            return {"project": row.project, "user_id": row.user_id} if row else None

    def insert_product_session(self, fields: dict[str, Any]) -> None:
        with self._session() as session:
            session.add(ProductSessionRow(**fields))
            session.commit()

    def get_product_session(self, session_id: str) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.get(ProductSessionRow, session_id)
            return _product_session_dict(row) if row else None

    def find_product_session(self, refresh_hash: str) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.scalar(
                select(ProductSessionRow).where(ProductSessionRow.refresh_hash == refresh_hash)
            )
            return _product_session_dict(row) if row else None

    def rotate_product_session(
        self, session_id: str, fields: dict[str, Any], used_at: datetime
    ) -> bool:
        now_ts = int(used_at.timestamp())
        with self._session() as session:
            changed = session.execute(
                update(ProductSessionRow)
                .where(
                    ProductSessionRow.session_id == session_id,
                    ProductSessionRow.used_at.is_(None),
                    ProductSessionRow.revoked_at.is_(None),
                    ProductSessionRow.refresh_exp > now_ts,
                )
                .values(used_at=used_at)
            )
            if changed.rowcount != 1:
                session.rollback()
                return False
            session.add(ProductSessionRow(**fields))
            session.commit()
            return True

    def set_product_session_revoked_at(self, session_id: str, revoked_at: datetime) -> None:
        with self._session() as session:
            session.execute(
                update(ProductSessionRow)
                .where(ProductSessionRow.session_id == session_id)
                .values(revoked_at=revoked_at)
            )
            session.commit()

    def revoke_product_session_family(self, family_id: str, revoked_at: datetime) -> list[str]:
        with self._session() as session:
            session.execute(
                update(ProductSessionRow)
                .where(
                    ProductSessionRow.family_id == family_id,
                    ProductSessionRow.revoked_at.is_(None),
                )
                .values(revoked_at=revoked_at)
            )
            rows = session.scalars(
                select(ProductSessionRow).where(ProductSessionRow.family_id == family_id)
            ).all()
            jtis = [row.access_jti for row in rows]
            session.commit()
            return jtis
