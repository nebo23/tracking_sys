"""Tally form sources and trusted leads from integration sources

Revision ID: 0038_tally_forms
Revises: 0037_installation_continuity
Created: 2026-11-30

Specification 021-A3.1 (D-122: GP-02 and WA-1; specs/021-growth-backlog/fact-sheet-021-a3-1-tally.md
section 2). integration_sources accepts the kind tally and gains provider_ref, the Tally form ID
that a Tally source is bound to (required for tally, absent for the other kinds).
integration_deliveries gains signature_basis (whether the raw body or Tally's re-serialized JSON
matched the signature) and the reasons form_mismatch and invalid_submission. collected_events
gains integration_source_id: a trusted webhook event comes either from a 004 webhook source
(source_id) or from an integration source (integration_source_id), never both; a partial index
serves the foreign key.

purge_agency_batch deletes collected_events before the integration source steps, because events
now reference integration sources, and is otherwise the function of 0037, which the downgrade
restores. The downgrade refuses every tally source, provider reference, signature basis, new
reason and event from an integration source.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0038_tally_forms"
down_revision: str | Sequence[str] | None = "0037_installation_continuity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The step list of 0037 and the purge function generator of 0034, reused unchanged so that the
# downgrade restores exactly the function of 0037. A merged migration is never edited.
_SPEC = importlib.util.spec_from_file_location(
    "migration_0037_installation_continuity",
    Path(__file__).with_name("0037_installation_continuity.py"),
)
assert _SPEC is not None and _SPEC.loader is not None
M0037 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(M0037)
M0034 = M0037.M0034

OLD_KINDS = "'cal_com', 'signed_webhook'"
NEW_KINDS = "'cal_com', 'signed_webhook', 'tally'"
OLD_REASONS = (
    "'unsupported_event', 'invalid_booking', 'invalid_deal', 'merged', "
    "'subject_unknown', 'consent_missing', 'linked'"
)
NEW_REASONS = OLD_REASONS + ", 'form_mismatch', 'invalid_submission'"
# A Tally form ID as it appears in a form's address and in data.formId.
TALLY_FORM = "^[A-Za-z0-9]{3,32}$"
OLD_CHANNEL = (
    "(channel = 'server' AND credential_id IS NOT NULL AND source_id IS NULL "
    "AND trust_rank = 2) OR (channel = 'webhook' AND source_id IS NOT NULL "
    "AND credential_id IS NULL AND trust_rank = 2) OR (channel = 'browser' "
    "AND source_id IS NOT NULL AND credential_id IS NULL AND trust_rank = 1)"
)
NEW_CHANNEL = (
    "(channel = 'server' AND credential_id IS NOT NULL AND source_id IS NULL "
    "AND integration_source_id IS NULL AND trust_rank = 2) OR (channel = 'webhook' "
    "AND credential_id IS NULL AND (source_id IS NULL) <> (integration_source_id IS NULL) "
    "AND trust_rank = 2) OR (channel = 'browser' AND source_id IS NOT NULL "
    "AND credential_id IS NULL AND integration_source_id IS NULL AND trust_rank = 1)"
)

# The purge steps of 0037 with collected_events moved before the integration source steps.
EVENTS = next(step for step in M0037.PURGE_0037 if step[0] == "collected_events")
_REST = tuple(step for step in M0037.PURGE_0037 if step[0] != "collected_events")
_AT = next(index for index, step in enumerate(_REST) if step[0] == "booking_events")
PURGE_0038 = _REST[:_AT] + (EVENTS,) + _REST[_AT:]


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    op.add_column(
        "integration_sources", sa.Column("provider_ref", sa.String(length=64), nullable=True)
    )
    _swap("integration_sources", "valid_kind", f"kind IN ({NEW_KINDS})")
    op.create_check_constraint(
        op.f("ck_integration_sources_valid_provider_ref"),
        "integration_sources",
        f"(kind = 'tally') = (provider_ref IS NOT NULL) "
        f"AND (provider_ref IS NULL OR provider_ref ~ '{TALLY_FORM}')",
    )
    op.add_column(
        "integration_deliveries",
        sa.Column("signature_basis", sa.String(length=16), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_integration_deliveries_valid_signature_basis"),
        "integration_deliveries",
        "signature_basis IS NULL OR signature_basis IN ('raw', 'canonical')",
    )
    _swap("integration_deliveries", "valid_reason", f"reason IS NULL OR reason IN ({NEW_REASONS})")
    op.add_column("collected_events", sa.Column("integration_source_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_collected_events_integration_source",
        "collected_events",
        "integration_sources",
        ["agency_id", "client_id", "integration_source_id"],
        ["agency_id", "client_id", "id"],
    )
    op.create_index(
        "ix_collected_events_integration_source",
        "collected_events",
        ["integration_source_id"],
        postgresql_where=sa.text("integration_source_id IS NOT NULL"),
    )
    _swap("collected_events", "valid_channel", NEW_CHANNEL)
    op.execute(M0034._function(PURGE_0038, billing=True))


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in ("integration_sources", "integration_deliveries", "collected_events"):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stored = (
        "EXISTS (SELECT 1 FROM integration_sources WHERE kind = 'tally' "
        "OR provider_ref IS NOT NULL)",
        "EXISTS (SELECT 1 FROM integration_deliveries WHERE signature_basis IS NOT NULL "
        "OR reason IN ('form_mismatch', 'invalid_submission'))",
        "EXISTS (SELECT 1 FROM collected_events WHERE integration_source_id IS NOT NULL)",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored Tally sources or leads; use a forward fix.")
    op.execute(M0034._function(M0037.PURGE_0037, billing=True))
    _swap("collected_events", "valid_channel", OLD_CHANNEL)
    op.drop_index("ix_collected_events_integration_source", table_name="collected_events")
    op.drop_constraint(
        "fk_collected_events_integration_source", "collected_events", type_="foreignkey"
    )
    op.drop_column("collected_events", "integration_source_id")
    _swap("integration_deliveries", "valid_reason", f"reason IS NULL OR reason IN ({OLD_REASONS})")
    op.drop_constraint(
        op.f("ck_integration_deliveries_valid_signature_basis"),
        "integration_deliveries",
        type_="check",
    )
    op.drop_column("integration_deliveries", "signature_basis")
    op.drop_constraint(
        op.f("ck_integration_sources_valid_provider_ref"), "integration_sources", type_="check"
    )
    _swap("integration_sources", "valid_kind", f"kind IN ({OLD_KINDS})")
    op.drop_column("integration_sources", "provider_ref")
