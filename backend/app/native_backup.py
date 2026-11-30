"""Back up the native tracking_sys and verify the backup: python -m app.native_backup.

From backend, with the project environment, before every native upgrade (D-120, D-121):

    ..\\.venv\\Scripts\\python.exe -m app.native_backup

It connects as the migrator role of the ignored .env (the role that owns the schema), reads the
recorded migration revision and the tables of the public schema, and writes a custom-format
pg_dump to local-data/backups/<database>-<revision>-<UTC time>.dump. It then verifies the file:
pg_restore must read its whole table of contents, which must hold the definition and the data
of every table of the database, alembic_version included. It prints the file, its size, the
revision and the number of tables, never a setting value; the password reaches pg_dump only
through its environment (PGPASSWORD). It reads the database and never changes it.

The PostgreSQL client programs are taken from --pg-bin, then from PATH, then from the default
PostgreSQL 18 installation folder on Windows.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import PROJECT_ROOT, MigrationSettings
from app.database import create_database_engine

BACKUP_DIRECTORY = PROJECT_ROOT / "local-data" / "backups"
DEFAULT_PG_BIN = Path("C:/Program Files/PostgreSQL/18/bin")
TOOL_SECONDS = 1800
# A table of contents line, for example "212; 1259 16402 TABLE public agencies tracking_migrator"
# or "3371; 0 16402 TABLE DATA public agencies tracking_migrator".
TOC_LINE = re.compile(r"^\d+; \d+ \d+ (TABLE DATA|TABLE) public (\S+) ")
REVISION = re.compile(r"^[0-9A-Za-z_]+$")


class Refusal(Exception):
    """A reason not to back up or not to call a backup verified. It never holds a value."""


@dataclass(frozen=True)
class Snapshot:
    revision: str
    tables: tuple[str, ...]


def _reasons(error: ValidationError) -> str:
    reasons = set()
    for item in error.errors(include_url=False, include_input=False, include_context=False):
        where = ".".join(str(part) for part in item["loc"])
        message = str(item["msg"]).removeprefix("Value error, ")
        reasons.add(f"{where}: {message}" if where else message)
    return "; ".join(sorted(reasons))


def load_settings() -> MigrationSettings:
    try:
        return MigrationSettings()
    except ValidationError as error:
        raise Refusal("the migrator settings in .env are not valid: " + _reasons(error)) from None


def find_tool(name: str, pg_bin: Path | None) -> Path:
    executable = name + (".exe" if sys.platform == "win32" else "")
    candidates = []
    if pg_bin is not None:
        candidates.append(pg_bin / executable)
    found = shutil.which(name)
    if found:
        candidates.append(Path(found))
    candidates.append(DEFAULT_PG_BIN / executable)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise Refusal(
        f"{name} was not found: pass --pg-bin with the bin folder of the PostgreSQL installation."
    )


def read_database(settings: MigrationSettings) -> Snapshot:
    engine = create_database_engine(settings, pool_size=1)
    try:
        with engine.connect() as connection:
            revisions = sorted(
                connection.execute(text("SELECT version_num FROM alembic_version")).scalars()
            )
            tables = tuple(
                connection.execute(
                    text(
                        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                        "ORDER BY tablename"
                    )
                ).scalars()
            )
    except SQLAlchemyError:
        raise Refusal(
            "the database cannot be read as the migrator with the settings in .env."
        ) from None
    finally:
        engine.dispose()
    if len(revisions) != 1 or not REVISION.fullmatch(revisions[0]):
        raise Refusal("the database does not record exactly one migration revision.")
    return Snapshot(revisions[0], tables)


def target_path(settings: MigrationSettings, revision: str, now: datetime) -> Path:
    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    return BACKUP_DIRECTORY / f"{settings.database_name}-{revision}-{stamp}.dump"


def _last_line(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1] if lines else "no message"


def dump(pg_dump: Path, settings: MigrationSettings, target: Path, run: Callable = subprocess.run):
    environment = {key: value for key, value in os.environ.items() if not key.startswith("PG")} | {
        "PGPASSWORD": settings.database_password.get_secret_value()
    }
    result = run(
        [
            str(pg_dump),
            "--format=custom",
            "--no-password",
            f"--host={settings.database_host}",
            f"--port={settings.database_port}",
            f"--username={settings.database_user}",
            f"--file={target}",
            settings.database_name,
        ],
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=TOOL_SECONDS,
        check=False,
    )
    if result.returncode != 0:
        # pg_dump names the problem; its messages never contain the password.
        raise Refusal(f"pg_dump failed: {_last_line(result.stderr)}")


def table_of_contents(
    pg_restore: Path, target: Path, run: Callable = subprocess.run
) -> set[tuple[str, str]]:
    result = run(
        [str(pg_restore), "--list", str(target)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=TOOL_SECONDS,
        check=False,
    )
    if result.returncode != 0:
        raise Refusal(f"pg_restore cannot read the backup: {_last_line(result.stderr)}")
    entries = set()
    for line in result.stdout.splitlines():
        match = TOC_LINE.match(line)
        if match:
            entries.add((match.group(1), match.group(2)))
    return entries


# The tables whose definition or data the table of contents lacks, in name order.
def missing(entries: set[tuple[str, str]], tables: Sequence[str]) -> list[str]:
    return [
        name
        for name in sorted({*tables, "alembic_version"})
        if ("TABLE", name) not in entries or ("TABLE DATA", name) not in entries
    ]


def backup(
    settings: MigrationSettings,
    pg_bin: Path | None,
    *,
    read: Callable[[MigrationSettings], Snapshot] | None = None,
    run: Callable | None = None,
    now: datetime | None = None,
) -> tuple[Path, Snapshot]:
    read = read or read_database
    run = run or subprocess.run
    pg_dump = find_tool("pg_dump", pg_bin)
    pg_restore = find_tool("pg_restore", pg_bin)
    snapshot = read(settings)
    target = target_path(settings, snapshot.revision, now or datetime.now(UTC))
    if target.exists():
        raise Refusal("a backup with the same name exists: wait a second and run it again.")
    target.parent.mkdir(parents=True, exist_ok=True)
    dump(pg_dump, settings, target, run)
    if not target.is_file() or target.stat().st_size == 0:
        raise Refusal("pg_dump reported success but wrote no file.")
    absent = missing(table_of_contents(pg_restore, target, run), snapshot.tables)
    if absent:
        raise Refusal(
            f"the backup {target.name} is not complete: it lacks {', '.join(absent)}. Do not "
            "upgrade; keep the file for inspection and run the backup again."
        )
    return target, snapshot


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.native_backup",
        description="Back up the database of .env as the migrator and verify the backup.",
    )
    parser.add_argument("--pg-bin", type=Path, help="the bin folder of PostgreSQL")
    arguments = parser.parse_args(argv)
    try:
        target, snapshot = backup(load_settings(), arguments.pg_bin)
    except Refusal as refusal:
        print(f"Not verified: {refusal}", file=sys.stderr)
        return 2
    shown = target.relative_to(PROJECT_ROOT) if target.is_relative_to(PROJECT_ROOT) else target
    print(f"Backup written and verified: {shown}")
    print(f"  Size        {target.stat().st_size:,} bytes")
    print(f"  Revision    {snapshot.revision}")
    print(f"  Tables      {len(snapshot.tables)}, each with its definition and data")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
