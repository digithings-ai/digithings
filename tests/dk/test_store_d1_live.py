"""Opt-in miniflare round trip. Not cloud D1 proof.

Skipped unless ``DIGIKEY_D1_LIVE=1``. This file does not start cloud D1 and
does not install wrangler. ``wrangler d1 execute --local`` is miniflare.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("DIGIKEY_D1_LIVE") != "1",
    reason="DIGIKEY_D1_LIVE is not 1; miniflare is opt-in and is not cloud proof",
)


def test_local_miniflare_accepts_a_hex_jti(tmp_path: Path) -> None:
    wrangler = shutil.which("wrangler")
    if wrangler is None:
        pytest.skip("wrangler is not installed")
    jti = uuid.uuid4().hex
    assert len(jti) == 32
    config = tmp_path / "wrangler.toml"
    config.write_text(
        "\n".join(
            [
                'name = "digikey-d1-live"',
                'compatibility_date = "2024-11-01"',
                "[[d1_databases]]",
                'binding = "DB"',
                'database_name = "digikey-live"',
                'database_id = "00000000-0000-0000-0000-000000000001"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    create = (
        "CREATE TABLE IF NOT EXISTS digikey_jti_issued ("
        "jti TEXT PRIMARY KEY NOT NULL, exp INTEGER NOT NULL);"
    )
    insert = f"INSERT INTO digikey_jti_issued (jti, exp) VALUES ('{jti}', 1700000000);"
    for sql in (create, insert):
        completed = subprocess.run(
            [
                wrangler,
                "d1",
                "execute",
                "digikey-live",
                "--local",
                "--config",
                str(config),
                "--command",
                sql,
            ],
            cwd=tmp_path,
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stderr
    assert "--remote" not in " ".join(completed.args)
