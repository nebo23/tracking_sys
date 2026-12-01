"""ClickFunnels opt-in form sources

Revision ID: 0041_clickfunnels_forms
Revises: 0040_typeform_forms
Created: 2026-12-01

Specification 021-A3.3 (D-122 WA-3; specs/021-growth-backlog/fact-sheet-021-a3-3-clickfunnels.md
section 2). integration_sources accepts the kind clickfunnels: a ClickFunnels source is bound to
its workspace (provider_ref, the workspace ID of 1 to 19 digits) and may name one funnel
(provider_scope, a new column, ClickFunnels only). continuity_handoffs accepts the destination
clickfunnels, so the one-time form reference of 021-A3.0 also links ClickFunnels opt-ins.

No table, grant or purge step changes. The downgrade refuses every ClickFunnels source and every
stored ClickFunnels reference.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

revision: str = "0041_clickfunnels_forms"
down_revision: str | Sequence[str] | None = "0040_typeform_forms"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "'cal_com', 'signed_webhook', 'tally', 'typeform'"
NEW_KINDS = OLD_KINDS + ", 'clickfunnels'"
TALLY_FORM = "^[A-Za-z0-9]{3,32}$"
TYPEFORM_FORM = "^[A-Za-z0-9]{1,32}$"
CF_ID = "^[0-9]{1,19}$"
OLD_PROVIDER_REF = (
    "(kind IN ('tally', 'typeform')) = (provider_ref IS NOT NULL) "
    f"AND (kind <> 'tally' OR provider_ref ~ '{TALLY_FORM}') "
    f"AND (kind <> 'typeform' OR provider_ref ~ '{TYPEFORM_FORM}')"
)
NEW_PROVIDER_REF = (
    "(kind IN ('tally', 'typeform', 'clickfunnels')) = (provider_ref IS NOT NULL) "
    f"AND (kind <> 'tally' OR provider_ref ~ '{TALLY_FORM}') "
    f"AND (kind <> 'typeform' OR provider_ref ~ '{TYPEFORM_FORM}') "
    f"AND (kind <> 'clickfunnels' OR provider_ref ~ '{CF_ID}')"
)
OLD_DESTINATIONS = "'calendly', 'tally', 'typeform', 'cal_com'"
NEW_DESTINATIONS = OLD_DESTINATIONS + ", 'clickfunnels'"


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    _swap("integration_sources", "valid_kind", f"kind IN ({NEW_KINDS})")
    _swap("integration_sources", "valid_provider_ref", NEW_PROVIDER_REF)
    op.add_column(
        "integration_sources", sa.Column("provider_scope", sa.String(length=32), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_integration_sources_valid_provider_scope"),
        "integration_sources",
        f"provider_scope IS NULL OR (kind = 'clickfunnels' AND provider_scope ~ '{CF_ID}')",
    )
    _swap("continuity_handoffs", "valid_destination", f"destination IN ({NEW_DESTINATIONS})")


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in ("integration_sources", "continuity_handoffs"):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stored = (
        "EXISTS (SELECT 1 FROM integration_sources WHERE kind = 'clickfunnels' "
        "OR provider_scope IS NOT NULL)",
        "EXISTS (SELECT 1 FROM continuity_handoffs WHERE destination = 'clickfunnels')",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored ClickFunnels state; use a forward fix.")
    _swap("continuity_handoffs", "valid_destination", f"destination IN ({OLD_DESTINATIONS})")
    op.drop_constraint(
        op.f("ck_integration_sources_valid_provider_scope"), "integration_sources", type_="check"
    )
    op.drop_column("integration_sources", "provider_scope")
    _swap("integration_sources", "valid_provider_ref", OLD_PROVIDER_REF)
    _swap("integration_sources", "valid_kind", f"kind IN ({OLD_KINDS})")
