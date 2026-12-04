"""Whop payment sources

Revision ID: 0045_whop_payments
Revises: 0044_stripe_payments
Created: 2026-12-04

Specification 021-A6.2 (D-122 GP-04 and WA-8; specs/021-growth-backlog/fact-sheet-021-a6-2-
whop.md section 2). payment_sources accepts the provider whop in the region global without live
integration IDs. It also gains two columns, both required for a Whop source and empty for every
other source:
- account_ref, the receiving business (biz_);
- environment, live or sandbox.
payment_callback_diagnostics accepts the reason account_mismatch, and revenue_evidence the intake
whop.

The runtime role inserts the new columns with the rest of the row: its SELECT and INSERT grants
cover the whole table. Neither column is ever updated, so its column-limited UPDATE grant does
not change. The downgrade refuses every Whop source, every piece of Whop evidence and every
diagnostic with the new reason.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0045_whop_payments"
down_revision: str | Sequence[str] | None = "0044_stripe_payments"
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


M0044 = _load("0044_stripe_payments")
OLD_PROVIDER = M0044.NEW_PROVIDER
NEW_PROVIDER = "provider IN ('paymob', 'stripe', 'whop')"
OLD_REGION = M0044.NEW_REGION
NEW_REGION = (
    "(provider = 'paymob' AND region = 'egypt') "
    "OR (provider IN ('stripe', 'whop') AND region = 'global')"
)
OLD_INTEGRATIONS = M0044.NEW_INTEGRATIONS
NEW_INTEGRATIONS = (
    f"(provider = 'paymob' AND {M0044.PAYMOB_INTEGRATIONS}) "
    "OR (provider IN ('stripe', 'whop') AND cardinality(live_integration_ids) = 0)"
)
# The IS NOT NULL terms keep a null value from making the check unknown, which PostgreSQL
# accepts.
BINDING = (
    "(provider = 'whop' AND account_ref IS NOT NULL AND environment IS NOT NULL "
    "AND account_ref ~ '^biz_[A-Za-z0-9]{1,60}$' AND environment IN ('live', 'sandbox')) "
    "OR (provider <> 'whop' AND account_ref IS NULL AND environment IS NULL)"
)
OLD_REASONS = M0044.NEW_REASONS
ADDED_REASONS = "'account_mismatch'"
NEW_REASONS = f"{OLD_REASONS}, {ADDED_REASONS}"
OLD_INTAKES = M0044.NEW_INTAKES
NEW_INTAKES = "intake IN ('paymob', 'csv_import', 'manual_entry', 'shopify', 'stripe', 'whop')"


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    _swap("payment_sources", "valid_provider", NEW_PROVIDER)
    _swap("payment_sources", "valid_region", NEW_REGION)
    _swap("payment_sources", "valid_live_integrations", NEW_INTEGRATIONS)
    op.add_column("payment_sources", sa.Column("account_ref", sa.String(64), nullable=True))
    op.add_column("payment_sources", sa.Column("environment", sa.String(16), nullable=True))
    op.create_check_constraint(
        op.f("ck_payment_sources_valid_account_binding"), "payment_sources", BINDING
    )
    _swap(
        "payment_callback_diagnostics",
        "valid_reason",
        f"reason IS NULL OR reason IN ({NEW_REASONS})",
    )
    _swap("revenue_evidence", "valid_intake", NEW_INTAKES)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in ("payment_sources", "payment_callback_diagnostics", "revenue_evidence"):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stored = (
        "EXISTS (SELECT 1 FROM payment_sources WHERE provider = 'whop')",
        "EXISTS (SELECT 1 FROM revenue_evidence WHERE intake = 'whop')",
        f"EXISTS (SELECT 1 FROM payment_callback_diagnostics WHERE reason IN ({ADDED_REASONS}))",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored Whop state; use a forward fix.")
    _swap("revenue_evidence", "valid_intake", OLD_INTAKES)
    _swap(
        "payment_callback_diagnostics",
        "valid_reason",
        f"reason IS NULL OR reason IN ({OLD_REASONS})",
    )
    op.drop_constraint(
        op.f("ck_payment_sources_valid_account_binding"), "payment_sources", type_="check"
    )
    op.drop_column("payment_sources", "environment")
    op.drop_column("payment_sources", "account_ref")
    _swap("payment_sources", "valid_live_integrations", OLD_INTEGRATIONS)
    _swap("payment_sources", "valid_region", OLD_REGION)
    _swap("payment_sources", "valid_provider", OLD_PROVIDER)
