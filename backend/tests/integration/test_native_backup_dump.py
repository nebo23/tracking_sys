"""The native backup command against a real database (D-120, D-121).

python -m app.native_backup runs pg_dump and pg_restore. This case runs them against the
disposable database at head and checks that the table of contents of a real archive holds the
definition and the data of every table, so the verification cannot pass on a format it misreads.
It needs the PostgreSQL client programs; without them it is skipped, which is not a pass.
"""

from pathlib import Path

import pytest
from sqlalchemy import text

from app import native_backup
from app.config import MigrationSettings

pytestmark = pytest.mark.integration


def _programs() -> Path | None:
    try:
        return native_backup.find_tool("pg_dump", None).parent
    except native_backup.Refusal:
        return None


@pytest.mark.skipif(_programs() is None, reason="pg_dump and pg_restore are not installed.")
def test_a_real_archive_of_the_migrated_database_is_verified(db, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(native_backup, "BACKUP_DIRECTORY", tmp_path)
    with db.migration.connect() as connection:
        tables = set(
            connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            ).scalars()
        )
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    target, snapshot = native_backup.backup(MigrationSettings(), _programs())
    assert target.parent == tmp_path and target.stat().st_size > 0
    assert snapshot.revision == revision
    assert set(snapshot.tables) == tables
    assert target.name.startswith(f"tracking_foundation_test-{revision}-")

    entries = native_backup.table_of_contents(native_backup.find_tool("pg_restore", None), target)
    assert native_backup.missing(entries, sorted(tables)) == []
    # A table that the archive does not hold is reported, so the check is not vacuous.
    assert native_backup.missing(entries, ["absent_table"]) == ["absent_table"]
