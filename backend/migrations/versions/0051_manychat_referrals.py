"""ManyChat External Request sources and their referrals

Revision ID: 0051_manychat_referrals
Revises: 0050_salla_commerce
Created: 2026-12-11

Specification 021-A5 (D-138 (3), D-143 (1); specs/021-growth-backlog/fact-sheet-021-a5-manychat.md
section 3). integration_sources accepts the kind manychat: a source whose key Connect issues and
seals, with no form, connection or provider reference. The new table manychat_referrals keeps one
row per referral: a keyed digest of the flow's event_key, unique per source, the receipt time and
only the flow, campaign, content and ad ID the flow sent; never a subscriber, contact, message or
token. continuity_handoffs accepts the destination manychat, so the one-time form reference of
021-A3.0 (D-129) also links a ManyChat referral to a consented visitor.

purge_agency_batch deletes manychat_referrals first and is otherwise the function of 0038, which
the downgrade restores. tracking_app reads and inserts referrals; tracking_lifecycle deletes them
395 days after receipt (WA-12). The downgrade refuses every ManyChat source, referral and stored
ManyChat reference.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0051_manychat_referrals"
down_revision: str | Sequence[str] | None = "0050_salla_commerce"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# The lists of earlier migrations, reused unchanged. A merged migration is never edited.
def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        f"migration_{name}", Path(__file__).with_name(f"{name}.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M0038 = _load("0038_tally_forms")
M0041 = _load("0041_clickfunnels_forms")
M0043 = _load("0043_gohighlevel_crm")
M0034 = M0038.M0034

TABLE = "manychat_referrals"
OLD_KINDS = M0043.NEW_KINDS
NEW_KINDS = OLD_KINDS + ", 'manychat'"
OLD_DESTINATIONS = M0041.NEW_DESTINATIONS
NEW_DESTINATIONS = OLD_DESTINATIONS + ", 'manychat'"
LABELS = (
    "(flow IS NULL OR length(flow) BETWEEN 1 AND 100) "
    "AND (campaign IS NULL OR length(campaign) BETWEEN 1 AND 100) "
    "AND (content IS NULL OR length(content) BETWEEN 1 AND 100)"
)

AGENCY = "agency_id = p_agency"
PURGE_0051 = ((TABLE, AGENCY),) + M0038.PURGE_0038

RUNTIME_GRANTS = (f"GRANT SELECT, INSERT ON {TABLE} TO tracking_app",)
LIFECYCLE_GRANTS = (
    f"GRANT SELECT (id, received_at) ON {TABLE} TO tracking_lifecycle",
    f"GRANT DELETE ON {TABLE} TO tracking_lifecycle",
)


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    _swap("integration_sources", "valid_kind", f"kind IN ({NEW_KINDS})")
    _swap("continuity_handoffs", "valid_destination", f"destination IN ({NEW_DESTINATIONS})")
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("event_digest", sa.String(length=64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("flow", sa.String(length=100), nullable=True),
        sa.Column("campaign", sa.String(length=100), nullable=True),
        sa.Column("content", sa.String(length=100), nullable=True),
        sa.Column("ad_id", sa.String(length=32), nullable=True),
        sa.CheckConstraint(
            "event_digest ~ '^[0-9a-f]{64}$'", name=op.f(f"ck_{TABLE}_valid_digest")
        ),
        sa.CheckConstraint(LABELS, name=op.f(f"ck_{TABLE}_valid_labels")),
        sa.CheckConstraint(
            "ad_id IS NULL OR ad_id ~ '^[1-9][0-9]{0,31}$'", name=op.f(f"ck_{TABLE}_valid_ad_id")
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "client_id", "source_id"],
            [
                "integration_sources.agency_id",
                "integration_sources.client_id",
                "integration_sources.id",
            ],
            name=op.f(f"fk_{TABLE}_agency_id_integration_sources"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("source_id", "event_digest", name="uq_manychat_referrals_event"),
    )
    op.create_index("ix_manychat_referrals_client_received", TABLE, ["client_id", "received_at"])
    op.create_index("ix_manychat_referrals_received_at", TABLE, ["received_at"])
    op.execute(M0034._function(PURGE_0051, billing=True))
    for statement in RUNTIME_GRANTS + LIFECYCLE_GRANTS:
        op.execute(statement)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in ("integration_sources", "continuity_handoffs", TABLE):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stored = (
        "EXISTS (SELECT 1 FROM integration_sources WHERE kind = 'manychat')",
        "EXISTS (SELECT 1 FROM continuity_handoffs WHERE destination = 'manychat')",
        f"EXISTS (SELECT 1 FROM {TABLE})",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored ManyChat state; use a forward fix.")
    for statement in LIFECYCLE_GRANTS + RUNTIME_GRANTS:
        op.execute(statement.replace("GRANT", "REVOKE", 1).replace(" TO ", " FROM "))
    op.execute(M0034._function(M0038.PURGE_0038, billing=True))
    op.drop_table(TABLE)
    _swap("continuity_handoffs", "valid_destination", f"destination IN ({OLD_DESTINATIONS})")
    _swap("integration_sources", "valid_kind", f"kind IN ({OLD_KINDS})")
