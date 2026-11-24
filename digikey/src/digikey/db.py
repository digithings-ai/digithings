"""Database engine and session."""

from __future__ import annotations

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from digikey.db_migrate import upgrade_jti_issued_table, upgrade_licenses_table
from digikey.db_schema import Base

_engine = None
_session_factory: sessionmaker[Session] | None = None


def _normalize_postgres_driver(url: str) -> str:
    """Route a bare ``postgresql://`` URL to psycopg 3.

    digikey ships ``psycopg[binary]`` (v3) only, while SQLAlchemy's bare
    ``postgresql://`` dialect defaults to psycopg2 — an operator pasting the URL
    their provider hands them (Supabase, libpq) would otherwise hit
    ``No module named 'psycopg2'`` at engine creation (#4080).
    """
    scheme, sep, rest = url.partition("://")
    if sep and scheme.lower() in {"postgres", "postgresql"}:
        return f"postgresql+psycopg://{rest}"
    return url


def database_url() -> str:
    """Resolve the key-store URL, failing loud when it is unset.

    There is deliberately no SQLite fallback: the Cloudflare Container's ``/data``
    is ephemeral, so inventing one silently loses every issued key and the JWT
    revocation state with it (#4080).

    ``d1://<database_id>`` is the D1 backend. It is returned before any Postgres
    driver rewrite so this path never selects psycopg. A ``postgresql://`` or
    ``postgres://`` URL stays on SQLAlchemy; it is not a D1 cutover.
    """
    url = (os.environ.get("DIGIKEY_DATABASE_URL") or "").strip()
    if not url:
        raise RuntimeError("DIGIKEY_DATABASE_URL is not set")
    if url.startswith("d1://"):
        return url
    return _normalize_postgres_driver(url)


def get_engine():
    global _engine
    url = database_url()
    if url.startswith("d1://"):
        raise RuntimeError("d1:// does not use a SQLAlchemy engine")
    if _engine is None:
        connect_args = {}
        if url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
        _engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    return _engine


def session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False, autoflush=False)
    return _session_factory


def init_sqlalchemy() -> None:
    """Apply the SQLAlchemy schema. Not used for ``d1://``."""
    engine = get_engine()
    # Upgrade existing tables *before* ``create_all``. ``create_all`` never
    # alters an existing table, and worse, it would recreate an empty
    # ``digikey_jti_issued`` if an interrupted rebuild left the copied data in
    # the working table. Persistent SQLite volumes from before #3917 still have
    # the old shape, which rehydrate/revoke reference.
    upgrade_jti_issued_table(engine)
    # Same reason: a persistent volume can hold a ``digikey_licenses`` table from
    # before REF-4290 with no ``terms_version`` column, which the first
    # ``license-mint`` would then fail on. No-op when the table is absent (a
    # fresh install — ``create_all`` creates it complete) or already upgraded.
    upgrade_licenses_table(engine)
    Base.metadata.create_all(bind=engine)


def init_db() -> None:
    """Apply the schema for the one configured backend."""
    if database_url().startswith("d1://"):
        # Local import: store() calls back into database_url, not init_db.
        from digikey.store import store as open_store

        open_store().init()
        return
    init_sqlalchemy()
