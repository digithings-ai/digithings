"""Composition root for the one digikey durable store.

``DIGIKEY_DATABASE_URL`` picks the backend. ``d1://<database_id>`` selects D1.
This module reads ``DIGIKEY_D1_API_TOKEN`` only in that case, and only that
name. The adapter never reads the environment.
"""

from __future__ import annotations

import os
from collections.abc import Callable

from digikey.store.protocol import DurableStore

_TOKEN_ENV = "DIGIKEY_D1_API_TOKEN"
_ACCOUNT_ENV = "DIGIKEY_D1_ACCOUNT_ID"


def store(
    *,
    http_post: Callable[..., tuple[int, str]] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> DurableStore:
    """Open the store for the current ``DIGIKEY_DATABASE_URL``."""
    from digikey.db import database_url

    url = database_url()
    if url.startswith("d1://"):
        token = (os.environ.get(_TOKEN_ENV) or "").strip()
        if not token:
            raise RuntimeError("DIGIKEY_D1_API_TOKEN is not set")
        account_id = (os.environ.get(_ACCOUNT_ENV) or "").strip()
        if not account_id:
            raise RuntimeError("DIGIKEY_D1_ACCOUNT_ID is not set")
        database_id = url[len("d1://") :].strip().strip("/")
        if not database_id or "/" in database_id:
            raise RuntimeError("DIGIKEY_DATABASE_URL d1:// database id is invalid")
        from digikey.store.d1_store import D1Store

        return D1Store(
            database_id,
            account_id=account_id,
            api_token=token,
            http_post=http_post,
            sleep=sleep,
        )
    from digikey.store.sqlalchemy_store import SqlAlchemyStore

    return SqlAlchemyStore()
