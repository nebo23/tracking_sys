"""Kashier payment sources

Revision ID: 0046_kashier_payments
Revises: 0045_whop_payments
Created: 2026-12-06

Specification 021-A6.3 (D-122 GP-04 and WA-9, D-136; specs/021-growth-backlog/fact-sheet-021-a6-3-
kashier.md section 4). payment_sources accepts the provider kashier in the region egypt without
live integration IDs. A Kashier source is bound to two declared values, because Kashier's events
carry neither:
- a merchant ID in account_ref, 1 to 64 printable characters (the API checks the documented
  MID- shape);
- a mode in environment, test or live.
payment_callback_diagnostics accepts the reasons amount_unit_unconfirmed and unsigned_field.

No revenue evidence intake is added: no Kashier amount posts until the owner confirms its unit
(D-136 (4)). The columns exist since 0045, and the runtime role's grants do not change. The
downgrade refuses every Kashier source and every diagnostic with a new reason.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0046_kashier_payments"
down_revision: str | Sequence[str] | None = "0045_whop_payments"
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


M0045 = _load("0045_whop_payments")
OLD_PROVIDER = M0045.NEW_PROVIDER
NEW_PROVIDER = "provider IN ('paymob', 'stripe', 'whop', 'kashier')"
OLD_REGION = M0045.NEW_REGION
NEW_REGION = (
    "(provider IN ('paymob', 'kashier') AND region = 'egypt') "
    "OR (provider IN ('stripe', 'whop') AND region = 'global')"
)
OLD_INTEGRATIONS = M0045.NEW_INTEGRATIONS
NEW_INTEGRATIONS = (
    f"(provider = 'paymob' AND {M0045.M0044.PAYMOB_INTEGRATIONS}) "
    "OR (provider IN ('stripe', 'whop', 'kashier') AND cardinality(live_integration_ids) = 0)"
)
OLD_BINDING = M0045.BINDING
# The IS NOT NULL terms keep a null value from making the check unknown, which PostgreSQL
# accepts.
NEW_BINDING = (
    "(provider = 'whop' AND account_ref IS NOT NULL AND environment IS NOT NULL "
    "AND account_ref ~ '^biz_[A-Za-z0-9]{1,60}$' AND environment IN ('live', 'sandbox')) "
    "OR (provider = 'kashier' AND account_ref IS NOT NULL AND environment IS NOT NULL "
    "AND account_ref ~ '^[!-~]{1,64}$' AND environment IN ('live', 'test')) "
    "OR (provider NOT IN ('whop', 'kashier') AND account_ref IS NULL AND environment IS NULL)"
)
OLD_REASONS = M0045.NEW_REASONS
ADDED_REASONS = "'amount_unit_unconfirmed', 'unsigned_field'"
NEW_REASONS = f"{OLD_REASONS}, {ADDED_REASONS}"


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    _swap("payment_sources", "valid_provider", NEW_PROVIDER)
    _swap("payment_sources", "valid_region", NEW_REGION)
    _swap("payment_sources", "valid_live_integrations", NEW_INTEGRATIONS)
    _swap("payment_sources", "valid_account_binding", NEW_BINDING)
    _swap(
        "payment_callback_diagnostics",
        "valid_reason",
        f"reason IS NULL OR reason IN ({NEW_REASONS})",
    )


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in ("payment_sources", "payment_callback_diagnostics"):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stored = (
        "EXISTS (SELECT 1 FROM payment_sources WHERE provider = 'kashier')",
        f"EXISTS (SELECT 1 FROM payment_callback_diagnostics WHERE reason IN ({ADDED_REASONS}))",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored Kashier state; use a forward fix.")
    _swap(
        "payment_callback_diagnostics",
        "valid_reason",
        f"reason IS NULL OR reason IN ({OLD_REASONS})",
    )
    _swap("payment_sources", "valid_account_binding", OLD_BINDING)
    _swap("payment_sources", "valid_live_integrations", OLD_INTEGRATIONS)
    _swap("payment_sources", "valid_region", OLD_REGION)
    _swap("payment_sources", "valid_provider", OLD_PROVIDER)
