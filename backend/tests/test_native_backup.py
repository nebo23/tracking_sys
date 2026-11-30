"""The native backup command (D-120, D-121): python -m app.native_backup."""

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app import native_backup
from app.config import MigrationSettings
from app.native_backup import Refusal, Snapshot, backup, missing, table_of_contents

PASSWORD = "synthetic-migrator-secret-7Qx"
TABLES = ("agencies", "alembic_version", "users")
LISTING = """;
; Archive created at 2026-11-29 20:00:00 UTC
;     dbname: tracking_sys
;
; Selected TOC Entries:
;
215; 1259 16385 TABLE public agencies tracking_migrator
216; 1259 16390 TABLE public alembic_version tracking_migrator
217; 1259 16395 TABLE public users tracking_migrator
218; 1259 16399 SEQUENCE public users_id_seq tracking_migrator
3420; 0 16385 TABLE DATA public agencies tracking_migrator
3421; 0 16390 TABLE DATA public alembic_version tracking_migrator
3422; 0 16395 TABLE DATA public users tracking_migrator
3500; 2606 16400 CONSTRAINT public users users_pkey tracking_migrator
"""


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> MigrationSettings:
    for name in list(os.environ):
        if name.startswith(("TRACKING_", "PG")):
            monkeypatch.delenv(name)
    return MigrationSettings(_env_file=None, TRACKING_MIGRATION_PASSWORD=PASSWORD)


@pytest.fixture
def tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "bin"
    folder.mkdir()
    suffix = ".exe" if native_backup.sys.platform == "win32" else ""
    for name in ("pg_dump", "pg_restore"):
        (folder / (name + suffix)).write_bytes(b"")
    monkeypatch.setattr(native_backup, "BACKUP_DIRECTORY", tmp_path / "backups")
    return folder


class FakeTools:
    """pg_dump writes a file; pg_restore lists the given table of contents."""

    def __init__(self, listing: str = LISTING, dump_code: int = 0, dump_error: str = "") -> None:
        self.listing = listing
        self.dump_code = dump_code
        self.dump_error = dump_error
        self.calls: list[tuple[list[str], dict | None]] = []

    def __call__(self, command, **kwargs):
        self.calls.append((list(command), kwargs.get("env")))
        if "pg_dump" in Path(command[0]).name:
            if self.dump_code == 0:
                target = next(item for item in command if item.startswith("--file="))
                Path(target.removeprefix("--file=")).write_bytes(b"PGDMP synthetic")
            return subprocess.CompletedProcess(command, self.dump_code, "", self.dump_error)
        return subprocess.CompletedProcess(command, 0, self.listing, "")


def _read(settings: MigrationSettings) -> Snapshot:
    return Snapshot("0035_shopify_commerce", TABLES)


NOW = datetime(2026, 11, 29, 20, 0, 0, tzinfo=UTC)


def test_a_complete_backup_is_verified_and_named_after_its_revision(settings, tools) -> None:
    fake = FakeTools()
    target, snapshot = backup(settings, tools, read=_read, run=fake, now=NOW)
    assert target.name == "tracking_sys-0035_shopify_commerce-20261129T200000Z.dump"
    assert target.read_bytes() == b"PGDMP synthetic"
    assert snapshot.tables == TABLES
    dump_command, dump_env = fake.calls[0]
    assert "--format=custom" in dump_command and "--no-password" in dump_command
    assert "--username=tracking_migrator" in dump_command and dump_command[-1] == "tracking_sys"
    restore_command, _ = fake.calls[1]
    assert restore_command[1:] == ["--list", str(target)]


def test_the_password_reaches_pg_dump_only_through_its_environment(settings, tools) -> None:
    fake = FakeTools()
    backup(settings, tools, read=_read, run=fake, now=NOW)
    for command, _ in fake.calls:
        assert all(PASSWORD not in item for item in command)
    assert fake.calls[0][1]["PGPASSWORD"] == PASSWORD
    assert fake.calls[1][1] is None


def test_a_backup_that_lacks_a_table_or_its_data_is_not_verified(settings, tools) -> None:
    without_users_data = LISTING.replace(
        "3422; 0 16395 TABLE DATA public users tracking_migrator\n", ""
    )
    with pytest.raises(Refusal, match="lacks users. Do not upgrade"):
        backup(settings, tools, read=_read, run=FakeTools(without_users_data), now=NOW)
    without_version = LISTING.replace(
        "216; 1259 16390 TABLE public alembic_version tracking_migrator\n", ""
    )
    later = datetime(2026, 11, 29, 20, 0, 1, tzinfo=UTC)
    with pytest.raises(Refusal, match="lacks alembic_version"):
        backup(settings, tools, read=_read, run=FakeTools(without_version), now=later)


def test_a_failed_dump_reports_pg_dump_s_last_line_without_the_password(settings, tools) -> None:
    fake = FakeTools(dump_code=1, dump_error="pg_dump: error: connection failed\nFATAL: no\n")
    with pytest.raises(Refusal) as refusal:
        backup(settings, tools, read=_read, run=fake, now=NOW)
    assert str(refusal.value) == "pg_dump failed: FATAL: no"
    assert PASSWORD not in str(refusal.value)
    assert len(fake.calls) == 1


def test_a_dump_that_writes_nothing_is_not_verified(settings, tools) -> None:
    def silent(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, "", "")

    with pytest.raises(Refusal, match="wrote no file"):
        backup(settings, tools, read=_read, run=silent, now=NOW)


def test_an_existing_backup_name_is_never_overwritten(settings, tools) -> None:
    backup(settings, tools, read=_read, run=FakeTools(), now=NOW)
    with pytest.raises(Refusal, match="same name exists"):
        backup(settings, tools, read=_read, run=FakeTools(), now=NOW)


def test_missing_programs_are_refused(settings, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(native_backup, "DEFAULT_PG_BIN", tmp_path / "none")
    monkeypatch.setattr(native_backup.shutil, "which", lambda name: None)
    with pytest.raises(Refusal, match="pg_dump was not found"):
        backup(settings, tmp_path / "empty", read=_read, run=FakeTools(), now=NOW)


def test_the_table_of_contents_lists_tables_and_their_data() -> None:
    entries = table_of_contents(
        Path("pg_restore"),
        Path("x.dump"),
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, LISTING, ""),
    )
    assert ("TABLE", "users") in entries and ("TABLE DATA", "users") in entries
    assert not any(name == "users_id_seq" for _, name in entries)
    assert missing(entries, ("agencies", "users", "audit_events")) == ["audit_events"]


def test_an_unreadable_backup_is_refused() -> None:
    def broken(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", "pg_restore: error: not an archive\n")

    with pytest.raises(Refusal, match="cannot read the backup: pg_restore: error: not an archive"):
        table_of_contents(Path("pg_restore"), Path("x.dump"), broken)


def test_invalid_settings_name_the_setting_without_its_value(monkeypatch) -> None:
    for name in list(os.environ):
        if name.startswith("TRACKING_"):
            monkeypatch.delenv(name)
    monkeypatch.setattr(
        native_backup, "MigrationSettings", lambda: MigrationSettings(_env_file=None)
    )
    with pytest.raises(Refusal, match="TRACKING_MIGRATION_PASSWORD"):
        native_backup.load_settings()


def test_the_command_prints_the_file_and_counts_but_no_value(
    settings, tools, monkeypatch, capsys
) -> None:
    monkeypatch.setattr(native_backup, "load_settings", lambda: settings)
    monkeypatch.setattr(native_backup, "read_database", _read)
    monkeypatch.setattr(native_backup.subprocess, "run", FakeTools())
    assert native_backup.main(["--pg-bin", str(tools)]) == 0
    printed = capsys.readouterr()
    assert "Backup written and verified" in printed.out
    assert "0035_shopify_commerce" in printed.out and "Tables      3," in printed.out
    assert PASSWORD not in printed.out + printed.err
