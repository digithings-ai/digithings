"""Repopulate Redis jti blocklist from durable ``jti_issued`` rows (ADR-0007).

After Redis restarts empty, revoked keys' live JTIs must be rewritten from Postgres/SQLite.
"""

from __future__ import annotations

import logging
import time

from sqlalchemy import or_, select

from digikey import blocklist
from digikey.db_schema import ApiKeyRow, JtiIssuedRow

logger = logging.getLogger(__name__)


def rehydrate_blocklist_from_db(session_factory) -> int:
    """Push all live JTIs for revoked principals into Redis.

    Covers both revoked API keys (via ``ApiKeyRow.revoked_at``) and revoked BFF
    subjects (via ``JtiIssuedRow.revoked_at``, written by the subject revoke
    endpoint). Returns the number of entries written. No-op when blocklist Redis
    is unset.

    ``session_factory`` may be the SQLAlchemy sessionmaker factory existing
    callers pass, or a durable store with ``list_rehydrate_jtis``. The predicate
    is the same either way: a live ``exp`` whose key or jti row is revoked.
    """
    if not blocklist.is_configured():
        return 0
    now_ts = int(time.time())
    if hasattr(session_factory, "list_rehydrate_jtis"):
        rows = session_factory.list_rehydrate_jtis(now_ts)
        entries = [(str(row["jti"]), int(row["exp"]) - now_ts) for row in rows]
        if not entries:
            return 0
        written = blocklist.write_blocklist_bulk(entries)
        logger.info(
            "blocklist rehydrate: wrote %s jti entries from %s revoked-key rows",
            written,
            len(entries),
        )
        return written
    sf = session_factory()
    with sf() as session:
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
    entries = [(str(jti), int(exp) - now_ts) for jti, exp in rows]
    if not entries:
        return 0
    written = blocklist.write_blocklist_bulk(entries)
    logger.info(
        "blocklist rehydrate: wrote %s jti entries from %s revoked-key rows", written, len(entries)
    )
    return written
