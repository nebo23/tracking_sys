"""Stripe payment sources

Revision ID: 0044_stripe_payments
Revises: 0043_gohighlevel_crm
Created: 2026-12-01

Specification 021-A6.1 (D-122 GP-04 and WA-7; specs/021-growth-backlog/fact-sheet-021-a6-1-
stripe.md section 2). payment_sources accepts the provider stripe in the region global without
live integration IDs; a Paymob source keeps its region and its 1 to 20 declared integrations.
payment_source_secrets gains purpose (signing or read, existing rows signing), and a version is
unique per source and purpose: a Stripe source keeps its endpoint signing secret and its read-only
restricted key apart. payment_callback_diagnostics accepts the reasons unsupported_event,
dispute_held and dispute_closed, revenue_evidence the intake stripe, and audit_events the action
payment_source.reconciled.

The runtime role may insert the new column with the rest of the row (its INSERT grant covers the
table); no other grant changes. The downgrade refuses every Stripe source, read secret, Stripe
evidence, diagnostic with a new reason and reconciliation audit event.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0044_stripe_payments"
down_revision: str | Sequence[str] | None = "0043_gohighlevel_crm"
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


M0036 = _load("0036_public_profiles")
PAYMOB_INTEGRATIONS = (
    "cardinality(live_integration_ids) BETWEEN 1 AND 20 "
    "AND array_position(live_integration_ids, NULL) IS NULL "
    "AND 0 < ALL (live_integration_ids)"
)
OLD_PROVIDER = "provider = 'paymob'"
NEW_PROVIDER = "provider IN ('paymob', 'stripe')"
OLD_REGION = "region = 'egypt'"
NEW_REGION = (
    "(provider = 'paymob' AND region = 'egypt') OR (provider = 'stripe' AND region = 'global')"
)
OLD_INTEGRATIONS = PAYMOB_INTEGRATIONS
NEW_INTEGRATIONS = (
    f"(provider = 'paymob' AND {PAYMOB_INTEGRATIONS}) "
    "OR (provider = 'stripe' AND cardinality(live_integration_ids) = 0)"
)
OLD_REASONS = (
    "'authorization', 'failed', 'pending', 'card_token', 'unsupported_state', "
    "'unsupported_currency', 'invalid_time', 'invalid_amount', 'invalid_parent', "
    "'undeclared_integration'"
)
ADDED_REASONS = "'unsupported_event', 'dispute_held', 'dispute_closed'"
NEW_REASONS = f"{OLD_REASONS}, {ADDED_REASONS}"
OLD_INTAKES = "intake IN ('paymob', 'csv_import', 'manual_entry', 'shopify')"
NEW_INTAKES = "intake IN ('paymob', 'csv_import', 'manual_entry', 'shopify', 'stripe')"
PREVIOUS_ACTIONS = M0036.PREVIOUS_ACTIONS + "".join(f", '{item}'" for item in M0036.NEW_ACTIONS)
NEW_ACTIONS = ("payment_source.reconciled",)


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    _swap("payment_sources", "valid_provider", NEW_PROVIDER)
    _swap("payment_sources", "valid_region", NEW_REGION)
    _swap("payment_sources", "valid_live_integrations", NEW_INTEGRATIONS)
    op.add_column(
        "payment_source_secrets",
        sa.Column("purpose", sa.String(16), server_default="signing", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_payment_source_secrets_valid_purpose"),
        "payment_source_secrets",
        "purpose IN ('signing', 'read')",
    )
    op.drop_constraint(
        "uq_payment_source_secrets_version", "payment_source_secrets", type_="unique"
    )
    op.create_unique_constraint(
        "uq_payment_source_secrets_version",
        "payment_source_secrets",
        ["source_id", "purpose", "version"],
    )
    _swap(
        "payment_callback_diagnostics",
        "valid_reason",
        f"reason IS NULL OR reason IN ({NEW_REASONS})",
    )
    _swap("revenue_evidence", "valid_intake", NEW_INTAKES)
    _swap(
        "audit_events",
        "valid_action",
        M0036.M0034._extended("action", PREVIOUS_ACTIONS, NEW_ACTIONS),
    )


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in (
        "payment_sources",
        "payment_source_secrets",
        "payment_callback_diagnostics",
        "revenue_evidence",
        "audit_events",
    ):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stored = (
        "EXISTS (SELECT 1 FROM payment_sources WHERE provider = 'stripe')",
        "EXISTS (SELECT 1 FROM payment_source_secrets WHERE purpose <> 'signing')",
        "EXISTS (SELECT 1 FROM revenue_evidence WHERE intake = 'stripe')",
        f"EXISTS (SELECT 1 FROM payment_callback_diagnostics WHERE reason IN ({ADDED_REASONS}))",
        "EXISTS (SELECT 1 FROM audit_events WHERE action = 'payment_source.reconciled')",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored Stripe state; use a forward fix.")
    _swap("audit_events", "valid_action", f"action IN ({PREVIOUS_ACTIONS})")
    _swap("revenue_evidence", "valid_intake", OLD_INTAKES)
    _swap(
        "payment_callback_diagnostics",
        "valid_reason",
        f"reason IS NULL OR reason IN ({OLD_REASONS})",
    )
    op.drop_constraint(
        "uq_payment_source_secrets_version", "payment_source_secrets", type_="unique"
    )
    op.create_unique_constraint(
        "uq_payment_source_secrets_version", "payment_source_secrets", ["source_id", "version"]
    )
    op.drop_constraint(
        op.f("ck_payment_source_secrets_valid_purpose"), "payment_source_secrets", type_="check"
    )
    op.drop_column("payment_source_secrets", "purpose")
    _swap("payment_sources", "valid_live_integrations", OLD_INTEGRATIONS)
    _swap("payment_sources", "valid_region", OLD_REGION)
    _swap("payment_sources", "valid_provider", OLD_PROVIDER)
