"""Dry-run product import counts, and a temp SQLite apply."""

from __future__ import annotations

import ast
import shutil
import sqlite3
import tempfile
from pathlib import Path

import pytest
from digikey.product_import import apply_product_import, dry_run_product_import

pytestmark = pytest.mark.unit

FIXTURE = Path(__file__).parent / "fixtures" / "product_import_min.sql"
PHASE0_CORE = (
    Path.home() / ".local/share/digithings/supabase-exit/2026-11-13/rwagjbkvxkdwqmouagad/data.sql"
)
PHASE0_TWELVE = (
    Path.home() / ".local/share/digithings/supabase-exit/2026-11-13/lfghjucjrsabiqwxerxv/data.sql"
)
SENTINELS = (
    "@",
    "cus_",
    "user-core-shared",
    "user-twelvex-shared",
    "user-missing",
    "subj-repeat-sentinel",
    "subj-core-google",
    "shared@example.test",
    "secret-hash",
    "token-should-not-leak",
)


def _project_dumps(tmp_path: Path) -> tuple[Path, Path]:
    text = FIXTURE.read_text(encoding="utf-8")
    marker = "-- project: twelve-x"
    core_text, twelve_text = text.split(marker, 1)
    core = tmp_path / "core.sql"
    twelve = tmp_path / "twelve.sql"
    core.write_text(core_text, encoding="utf-8")
    twelve.write_text(marker + twelve_text, encoding="utf-8")
    return core, twelve


def _assert_render_is_counts(text: str) -> None:
    for needle in SENTINELS:
        if needle in text:
            raise AssertionError("render includes a value that is not a count")


def test_synthetic_report_does_not_link_email(tmp_path):
    core, twelvex = _project_dumps(tmp_path)
    report = dry_run_product_import(core, twelvex)
    assert report.linked_by_email == 0
    assert report.shared_email_count == 1
    assert report.shared_user_ids == 0
    assert report.unresolved_memberships == 1
    assert report.identity_conflicts == 1
    assert report.fx_hub_grants_linked == 0
    assert report.fx_hub_grant_rows == 1
    assert report.core_users == 3
    assert report.twelvex_users == 1
    assert report.core_memberships == 2
    assert report.stripe_customer_ids == 1
    assert report.stripe_subscription_ids == 0
    text = report.render()
    assert "@" not in text
    assert "cus_" not in text
    _assert_render_is_counts(text)


def test_apply_refuses_a_path_outside_temp(tmp_path):
    core, twelvex = _project_dumps(tmp_path)
    outside = Path("/tmp-not-used/nope.sqlite")
    with pytest.raises(ValueError):
        apply_product_import(core, twelvex, sqlite_path=outside)
    assert not outside.exists()


@pytest.mark.parametrize(
    "sqlite_path",
    [
        "d1://bucket/name",
        "postgres://db.example/app",
        "postgresql://db.example/app",
    ],
)
def test_apply_refuses_remote_targets(tmp_path, sqlite_path):
    core, twelvex = _project_dumps(tmp_path)
    with pytest.raises(ValueError):
        apply_product_import(core, twelvex, sqlite_path=sqlite_path)


def test_apply_refuses_a_wrong_suffix_inside_temp(tmp_path):
    core, twelvex = _project_dumps(tmp_path)
    inside = Path(tempfile.gettempdir()) / "digikey-product-import-refuse.db"
    with pytest.raises(ValueError):
        apply_product_import(core, twelvex, sqlite_path=inside)
    assert not inside.exists()


def test_apply_refuses_a_sqlite_symlink_to_a_db_file(tmp_path):
    core, twelvex = _project_dumps(tmp_path)
    directory = Path(tempfile.mkdtemp())
    target = directory / "digikey.db"
    alias = directory / "import.sqlite"
    alias.symlink_to(target)
    try:
        with pytest.raises(ValueError):
            apply_product_import(core, twelvex, sqlite_path=alias)
        assert not target.exists()
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def test_apply_keeps_two_users_and_the_first_subject(tmp_path):
    core, twelvex = _project_dumps(tmp_path)
    directory = Path(tempfile.mkdtemp())
    target = directory / "import.sqlite"
    try:
        dry = dry_run_product_import(core, twelvex)
        applied = apply_product_import(core, twelvex, sqlite_path=target)
        assert applied == dry
        assert applied.linked_by_email == 0
        _assert_render_is_counts(applied.render())
        with sqlite3.connect(target) as connection:
            users = connection.execute(
                "SELECT project, user_id, email_verified FROM digikey_product_users "
                "ORDER BY project, user_id"
            ).fetchall()
            identity = connection.execute(
                "SELECT user_id FROM digikey_provider_identities "
                "WHERE project = ? AND provider = ? AND provider_subject = ?",
                ("core", "github", "subj-repeat-sentinel"),
            ).fetchall()
            members = connection.execute(
                "SELECT workspace_id, user_id, role FROM digikey_memberships"
            ).fetchall()
            stripe = connection.execute(
                "SELECT project, workspace_id, stripe_customer_id "
                "FROM digikey_import_stripe_customers"
            ).fetchall()
            columns = {
                table: [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]
                for table in (
                    "digikey_product_users",
                    "digikey_provider_identities",
                    "digikey_memberships",
                    "digikey_import_stripe_customers",
                )
            }
        assert users == [
            ("core", "user-core-only", 1),
            ("core", "user-core-shared", 1),
            ("core", "user-core-unverified", 0),
            ("twelve-x", "user-twelvex-shared", 1),
        ]
        assert identity == [("user-core-only",)]
        assert members == [("ws-known", "user-core-shared", "owner")]
        assert stripe == [("core", "ws-known", "cus_synthetic")]
        for names in columns.values():
            assert "email" not in names
            assert "encrypted_password" not in names
            assert "confirmation_token" not in names
            assert "stripe_subscription_id" not in names
    finally:
        if target.exists():
            target.unlink()
        directory.rmdir()


def test_import_source_does_not_open_live_stores():
    import digikey.product_import as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    assert "digikey.db" not in imported
    assert "DIGIKEY_DATABASE_URL" not in source
    assert "d1://" not in source
    assert "postgres://" not in source


def test_phase0_counts_when_dump_present():
    core = PHASE0_CORE
    twelve = PHASE0_TWELVE
    if not core.is_file() or not twelve.is_file():
        pytest.skip("phase 0 dump is not on this machine")
    report = dry_run_product_import(core, twelve)
    assert report.core_users == 8
    assert report.twelvex_users == 2
    assert report.shared_user_ids == 0
    assert report.shared_email_count == 2
    assert report.linked_by_email == 0
    assert report.core_identities == 9
    assert report.twelvex_identities == 2
    assert report.identity_conflicts == 0
    assert report.core_memberships == 10
    assert report.unresolved_memberships == 2
    assert report.core_workspaces == 12
    assert report.stripe_customer_ids == 0
    assert report.stripe_subscription_ids == 0
    assert report.workspaces_status_active == 1
    assert report.fx_hub_grant_rows == 4
    assert report.fx_hub_grants_linked == 0
    _assert_render_is_counts(report.render())
