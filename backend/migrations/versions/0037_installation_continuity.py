"""Installation probes and destination-bound continuity handoffs

Revision ID: 0037_installation_continuity
Revises: 0036_public_profiles
Created: 2026-11-30

Specification 021-A2 (D-122: H-01 and GP-03; specs/021-growth-backlog/design-021-a2-hybrid.md
section 7). New tables: installation_probes (a one-use, five-minute probe of a browser source for
one registered origin) and continuity_handoffs (a consented subject's five-minute, one-use
reference at one destination, first the Calendly embed). Both keep digests and bounded states
only. Deleting a source deletes its probes and handoffs; deleting a collection subject deletes its
handoffs.

purge_agency_batch deletes the new tables first and is otherwise the function of 0036, which the
downgrade restores.

tracking_app reads and writes the new tables. tracking_lifecycle deletes their rows one hour after
they end (H-01: within 24 hours). The downgrade refuses every stored probe or handoff.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0037_installation_continuity"
down_revision: str | Sequence[str] | None = "0036_public_profiles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The step list of 0036 and the purge function generator of 0034, reused unchanged so that the
# downgrade restores exactly the function of 0036. A merged migration is never edited.
_SPEC = importlib.util.spec_from_file_location(
    "migration_0036_public_profiles", Path(__file__).with_name("0036_public_profiles.py")
)
assert _SPEC is not None and _SPEC.loader is not None
M0036 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(M0036)
M0034 = M0036.M0034

PROBES = "installation_probes"
HANDOFFS = "continuity_handoffs"
TABLES = (PROBES, HANDOFFS)
HEX64 = "~ '^[0-9a-f]{64}$'"
VERSION = "^[0-9]{1,3}[.][0-9]{1,3}[.][0-9]{1,3}$"

AGENCY = "agency_id = p_agency"
PURGE_0037 = tuple((table, AGENCY) for table in TABLES) + M0036.PURGE_0036

RUNTIME_GRANTS = (f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TABLES)} TO tracking_app",)
LIFECYCLE_GRANTS = (
    f"GRANT SELECT (id, consumed_at, expires_at) ON {PROBES} TO tracking_lifecycle",
    f"GRANT DELETE ON {PROBES} TO tracking_lifecycle",
    f"GRANT SELECT (id, consumed_at, expires_at) ON {HANDOFFS} TO tracking_lifecycle",
    f"GRANT DELETE ON {HANDOFFS} TO tracking_lifecycle",
)


def _client(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["agency_id", "client_id"],
        ["client_workspaces.agency_id", "client_workspaces.id"],
        name=op.f(f"fk_{table}_agency_id_client_workspaces"),
    )


def _source(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["agency_id", "client_id", "source_id"],
        ["ingestion_sources.agency_id", "ingestion_sources.client_id", "ingestion_sources.id"],
        name=f"fk_{table}_source",
        ondelete="CASCADE",
    )


def _probes() -> None:
    op.create_table(
        PROBES,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("origin", sa.String(length=200), nullable=False),
        sa.Column("capability_digest", sa.String(length=64), nullable=False),
        sa.Column("protocol_version", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(length=16), nullable=True),
        sa.Column("reported_version", sa.String(length=11), nullable=True),
        sa.CheckConstraint(
            f"capability_digest {HEX64}", name=op.f(f"ck_{PROBES}_capability_digest")
        ),
        sa.CheckConstraint("protocol_version = 1", name=op.f(f"ck_{PROBES}_protocol_version")),
        sa.CheckConstraint("expires_at > created_at", name=op.f(f"ck_{PROBES}_window")),
        sa.CheckConstraint(
            "(consumed_at IS NULL) = (outcome IS NULL)",
            name=op.f(f"ck_{PROBES}_consumed_with_outcome"),
        ),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN ('received', 'origin_mismatch')",
            name=op.f(f"ck_{PROBES}_valid_outcome"),
        ),
        sa.CheckConstraint(
            f"reported_version IS NULL OR reported_version ~ '{VERSION}'",
            name=op.f(f"ck_{PROBES}_valid_version"),
        ),
        sa.CheckConstraint(
            "origin ~ '^https?://[^/?#@]+$'", name=op.f(f"ck_{PROBES}_valid_origin")
        ),
        _client(PROBES),
        _source(PROBES),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{PROBES}")),
        sa.UniqueConstraint("capability_digest", name="uq_installation_probes_capability"),
    )
    op.create_index("ix_installation_probes_source", PROBES, ["source_id", "expires_at"])
    op.create_index("ix_installation_probes_ended", PROBES, ["expires_at"])


def _handoffs() -> None:
    op.create_table(
        HANDOFFS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("collection_subject_id", sa.Uuid(), nullable=False),
        sa.Column("destination", sa.String(length=16), nullable=False),
        sa.Column("destination_version", sa.SmallInteger(), nullable=False),
        sa.Column("reference_digest", sa.String(length=64), nullable=False),
        sa.Column("consent_receipt_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            f"reference_digest {HEX64}", name=op.f(f"ck_{HANDOFFS}_reference_digest")
        ),
        sa.CheckConstraint(
            "destination IN ('calendly')", name=op.f(f"ck_{HANDOFFS}_valid_destination")
        ),
        sa.CheckConstraint(
            "destination_version = 1", name=op.f(f"ck_{HANDOFFS}_destination_version")
        ),
        sa.CheckConstraint("expires_at > created_at", name=op.f(f"ck_{HANDOFFS}_window")),
        _client(HANDOFFS),
        _source(HANDOFFS),
        sa.ForeignKeyConstraint(
            ["agency_id", "client_id", "collection_subject_id"],
            [
                "collection_subjects.agency_id",
                "collection_subjects.client_id",
                "collection_subjects.id",
            ],
            name="fk_continuity_handoffs_subject",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{HANDOFFS}")),
        sa.UniqueConstraint(
            "client_id", "destination", "reference_digest", name="uq_continuity_handoffs_reference"
        ),
    )
    op.create_index("ix_continuity_handoffs_subject", HANDOFFS, ["collection_subject_id"])
    op.create_index("ix_continuity_handoffs_ended", HANDOFFS, ["expires_at"])


def upgrade() -> None:
    _probes()
    _handoffs()
    op.execute(M0034._function(PURGE_0037, billing=True))
    for statement in RUNTIME_GRANTS + LIFECYCLE_GRANTS:
        op.execute(statement)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in TABLES:
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stored = " OR ".join(f"EXISTS (SELECT 1 FROM {table})" for table in TABLES)
    if connection.execute(sa.text("SELECT " + stored)).scalar_one():
        raise RuntimeError("Refuse to remove stored probes or continuity handoffs.")
    for statement in LIFECYCLE_GRANTS:
        op.execute(statement.replace("GRANT", "REVOKE", 1).replace(" TO ", " FROM "))
    op.execute(M0034._function(M0036.PURGE_0036, billing=True))
    for table in TABLES:
        op.drop_table(table)
