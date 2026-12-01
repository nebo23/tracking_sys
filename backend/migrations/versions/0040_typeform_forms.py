"""Typeform forms connections and form sources

Revision ID: 0040_typeform_forms
Revises: 0039_form_references
Created: 2026-12-01

Specification 021-A3.2 (D-122 WA-2; specs/021-growth-backlog/fact-sheet-021-a3-2-typeform.md
section 2). The connector providers gain typeform and synthetic_typeform on the tables whose
provider is checked. integration_sources accepts the kind typeform: a Typeform source is bound to
one form (provider_ref, the form ID) of one forms connection (connection_id, required for
typeform and absent for every other kind), on which Connect registered the source's webhook. A
partial index serves the new foreign key.

No purge step changes: purge_agency_batch already deletes integration_sources before
connector_connections. The downgrade refuses every Typeform source and every stored typeform
connection, transaction, delivery, deletion request or usage record.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0040_typeform_forms"
down_revision: str | Sequence[str] | None = "0039_form_references"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The provider lists of 0036, reused unchanged. A merged migration is never edited.
_SPEC = importlib.util.spec_from_file_location(
    "migration_0036_public_profiles", Path(__file__).with_name("0036_public_profiles.py")
)
assert _SPEC is not None and _SPEC.loader is not None
M0036 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(M0036)

FORMS = ("synthetic_typeform", "typeform")
CHECKED = M0036.CHECKED
UNCHECKED = M0036.UNCHECKED
OLD_PROVIDERS = M0036.NEW_PROVIDERS
NEW_PROVIDERS = OLD_PROVIDERS[:-1] + ", 'synthetic_typeform', 'typeform')"
OLD_KINDS = "'cal_com', 'signed_webhook', 'tally'"
NEW_KINDS = "'cal_com', 'signed_webhook', 'tally', 'typeform'"
TALLY_FORM = "^[A-Za-z0-9]{3,32}$"
TYPEFORM_FORM = "^[A-Za-z0-9]{1,32}$"
OLD_PROVIDER_REF = (
    "(kind = 'tally') = (provider_ref IS NOT NULL) "
    f"AND (provider_ref IS NULL OR provider_ref ~ '{TALLY_FORM}')"
)
NEW_PROVIDER_REF = (
    "(kind IN ('tally', 'typeform')) = (provider_ref IS NOT NULL) "
    f"AND (kind <> 'tally' OR provider_ref ~ '{TALLY_FORM}') "
    f"AND (kind <> 'typeform' OR provider_ref ~ '{TYPEFORM_FORM}')"
)


def _values(items: tuple[str, ...]) -> str:
    return ", ".join(f"'{item}'" for item in items)


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    for table in CHECKED:
        _swap(table, "valid_provider", NEW_PROVIDERS)
    _swap("integration_sources", "valid_kind", f"kind IN ({NEW_KINDS})")
    _swap("integration_sources", "valid_provider_ref", NEW_PROVIDER_REF)
    op.add_column("integration_sources", sa.Column("connection_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_integration_sources_connection",
        "integration_sources",
        "connector_connections",
        ["agency_id", "client_id", "connection_id"],
        ["agency_id", "client_id", "id"],
    )
    op.create_index(
        "ix_integration_sources_connection",
        "integration_sources",
        ["connection_id"],
        postgresql_where=sa.text("connection_id IS NOT NULL"),
    )
    op.create_check_constraint(
        op.f("ck_integration_sources_valid_connection"),
        "integration_sources",
        "(kind = 'typeform') = (connection_id IS NOT NULL)",
    )


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in (*CHECKED, *UNCHECKED, "integration_sources"):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    forms = _values(FORMS)
    stored = (
        "EXISTS (SELECT 1 FROM integration_sources WHERE kind = 'typeform' "
        "OR connection_id IS NOT NULL)",
        *(
            f"EXISTS (SELECT 1 FROM {table} WHERE provider IN ({forms}))"
            for table in (*CHECKED, *UNCHECKED)
        ),
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored Typeform state; use a forward fix.")
    op.drop_constraint(
        op.f("ck_integration_sources_valid_connection"), "integration_sources", type_="check"
    )
    op.drop_index("ix_integration_sources_connection", table_name="integration_sources")
    op.drop_constraint(
        "fk_integration_sources_connection", "integration_sources", type_="foreignkey"
    )
    op.drop_column("integration_sources", "connection_id")
    _swap("integration_sources", "valid_provider_ref", OLD_PROVIDER_REF)
    _swap("integration_sources", "valid_kind", f"kind IN ({OLD_KINDS})")
    for table in CHECKED:
        _swap(table, "valid_provider", OLD_PROVIDERS)
