"""Product-only RS256 sessions with single-use, hash-only refresh credentials."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey

from digikey.jwt_verify import JwtVerificationError
from digikey.models import TokenClaims
from digikey.product_contract import PRODUCT_AUDIENCE, PRODUCT_PRINCIPAL, product_issuer
from digikey.product_identity import _check_project
from digikey.store.protocol import DurableStore


class RefreshReplay(Exception):
    """A consumed refresh credential cannot issue another session."""


class UnknownSession(Exception):
    """The user or active session does not exist."""


# Each refresh credential expires this long after it is issued. A successor gets a new window.
REFRESH_TTL_SEC = 30 * 24 * 60 * 60


@dataclass(frozen=True)
class ProductSession:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    session_id: str
    access_exp: int


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _prepare(
    private_key: RSAPrivateKey,
    *,
    kid: str,
    project: str,
    user_id: str,
    now: datetime,
    family_id: str | None = None,
) -> tuple[ProductSession, dict[str, Any]]:
    iat = int(now.timestamp())
    exp = iat + 900
    refresh_exp = iat + REFRESH_TTL_SEC
    jti = uuid.uuid4().hex
    token = jwt.encode(
        {
            "sub": user_id,
            "iss": product_issuer(),
            "aud": PRODUCT_AUDIENCE,
            "iat": iat,
            "exp": exp,
            "jti": jti,
            "principal_kind": PRODUCT_PRINCIPAL,
            "project": project,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": kid},
    )
    session_id = uuid.uuid4().hex
    result = ProductSession(str(token), secrets.token_urlsafe(32), session_id, exp)
    return result, {
        "session_id": session_id,
        "project": project,
        "user_id": user_id,
        "refresh_hash": _hash(result.refresh_token),
        "access_jti": jti,
        "access_exp": exp,
        "family_id": family_id or session_id,
        "refresh_exp": refresh_exp,
    }


def _record_jti(store: DurableStore, row: dict[str, Any]) -> None:
    store.insert_jti(
        {
            "jti": row["access_jti"],
            "api_key_id": None,
            "subject": f"{row['project']}:{row['user_id']}",
            "exp": row["access_exp"],
        }
    )


def issue_product_session(
    store: DurableStore,
    private_key: RSAPrivateKey,
    *,
    kid: str,
    project: str,
    user_id: str,
    now: datetime | None = None,
) -> ProductSession:
    """Issue only for an existing user in this project."""
    _check_project(project)
    if store.get_product_user(project, user_id) is None:
        raise UnknownSession("unknown product user")
    result, row = _prepare(
        private_key,
        kid=kid,
        project=project,
        user_id=user_id,
        now=now or datetime.now(timezone.utc),
    )
    store.insert_product_session(row)
    _record_jti(store, row)
    return result


def refresh_product_session(
    store: DurableStore,
    private_key: RSAPrivateKey,
    *,
    kid: str,
    refresh_token: str,
    now: datetime | None = None,
) -> ProductSession:
    """Consume the old credential and insert its successor atomically."""
    timestamp = now or datetime.now(timezone.utc)
    old = store.find_product_session(_hash(refresh_token))
    if old is None or old["revoked_at"] is not None:
        raise UnknownSession("unknown or revoked product session")
    if old["used_at"] is not None:
        # Reuse of a consumed credential revokes the whole rotation family.
        _revoke_family(store, str(old["family_id"]), timestamp)
        raise RefreshReplay("refresh credential already consumed")
    if int(old["refresh_exp"]) <= int(timestamp.timestamp()):
        raise UnknownSession("expired product session")
    if store.get_product_user(old["project"], old["user_id"]) is None:
        raise UnknownSession("unknown product user")
    result, row = _prepare(
        private_key,
        kid=kid,
        project=old["project"],
        user_id=old["user_id"],
        now=timestamp,
        family_id=str(old["family_id"]),
    )
    if not store.rotate_product_session(old["session_id"], row, timestamp):
        # The first read can miss a consume that wins the race. Re-read and,
        # when the credential was used, revoke the family the winner extended.
        current = store.find_product_session(_hash(refresh_token))
        if current is not None and current["used_at"] is not None:
            _revoke_family(store, str(current["family_id"]), timestamp)
            raise RefreshReplay("refresh credential no longer active")
        raise UnknownSession("unknown or revoked product session")
    _record_jti(store, row)
    # Rotation commits before this insert. A loser can revoke the family in
    # that gap and miss this JTI, so a revoked session cannot keep a live JTI.
    stored = store.get_product_session(result.session_id)
    if stored is not None and stored["revoked_at"] is not None:
        store.mark_jtis_revoked([row["access_jti"]], stored["revoked_at"])
    return result


def _revoke_family(store: DurableStore, family_id: str, revoked_at: datetime) -> None:
    jtis = store.revoke_product_session_family(family_id, revoked_at)
    store.mark_jtis_revoked(list(jtis), revoked_at)


def revoke_product_session(
    store: DurableStore,
    *,
    session_id: str,
    now: datetime | None = None,
) -> None:
    """Revoke this session and only its access JTI; decoding remains stateless."""
    row = store.get_product_session(session_id)
    if row is None:
        raise UnknownSession("unknown product session")
    timestamp = now or datetime.now(timezone.utc)
    store.set_product_session_revoked_at(session_id, timestamp)
    store.mark_jtis_revoked([row["access_jti"]], timestamp)


def decode_product_token(token: str, *, public_key: RSAPublicKey) -> TokenClaims:
    """Verify the product contract independently of the machine verifier."""
    try:
        payload = jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience=PRODUCT_AUDIENCE,
            issuer=product_issuer(),
            options={
                "require": ["sub", "iss", "aud", "iat", "exp", "jti", "principal_kind", "project"],
                "strict_aud": True,
            },
        )
        if payload["principal_kind"] != PRODUCT_PRINCIPAL:
            raise JwtVerificationError("invalid product principal")
        _check_project(payload["project"])
        return TokenClaims(
            sub=payload["sub"],
            iss=payload["iss"],
            aud=payload["aud"],
            exp=payload["exp"],
            jti=payload["jti"],
            principal_kind=PRODUCT_PRINCIPAL,
            raw=payload,
        )
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise JwtVerificationError("invalid product token") from exc
