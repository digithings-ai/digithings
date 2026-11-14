"""Store failures the callers map onto HTTP status codes.

``StoreUnavailable`` is fail-closed: the caller must not treat it as an empty
row. ``UniqueViolation`` is a constraint conflict, not a transport failure.
``NotFound`` is a missing id, distinct from a revoked row.
"""

from __future__ import annotations


class StoreError(Exception):
    """Base for durable-store failures."""


class StoreUnavailable(StoreError):
    """The store could not answer. Callers fail closed (HTTP 503)."""


class UniqueViolation(StoreError):
    """An insert collided with a unique key."""


class NotFound(StoreError):
    """The id is not in the store."""
