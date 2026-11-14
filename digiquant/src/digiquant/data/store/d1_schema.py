"""Version-1 shared metadata schema, loaded solely from package resources.

Applying the SQL is an explicit caller operation. The parent workspaces(id)
relation must already exist and foreign keys must be enabled by the executor.
"""

from __future__ import annotations

from hashlib import sha256
from importlib.resources import files


def schema_sql() -> str:
    """Return the exact UTF-8 SQL shipped in this package."""
    return files(__package__).joinpath("d1_schema.sql").read_bytes().decode("utf-8")


def schema_digest() -> str:
    """Identify the artifact by SHA-256 of its packaged bytes, not normalized SQL."""
    return sha256(files(__package__).joinpath("d1_schema.sql").read_bytes()).hexdigest()
