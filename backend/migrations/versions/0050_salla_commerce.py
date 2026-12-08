"""Salla store connections

Revision ID: 0050_salla_commerce
Revises: 0049_woocommerce_commerce
Created: 2026-12-08

Specification 021-B2.1 (D-127 GP-04, WB-3 and WB-10; D-141 (4);
specs/021-growth-backlog/fact-sheet-021-b2-1-salla.md section 7):

1. The connector providers gain salla and synthetic_salla on the tables whose provider is
   checked.
2. commerce_transactions accepts Salla order references (one family per row).
3. commerce_transactions accepts the outcome unconfirmed: a fact of a gated store that may be
   money, which posts nothing.
4. commerce_transactions records the Salla status slug of a fact (source_status), one of the
   twelve documented slugs or null, which the runtime role may update.
5. The live-store index keeps one connection that is not disconnected per Salla store ID.
6. revenue_evidence accepts the intake salla, and erase_commerce_connection erases Salla stores
   with the evidence of that intake, so the gate can open later without another migration.

The downgrade refuses every stored Salla connection, request, delivery, deletion request, usage
record, fact, unconfirmed outcome, source status and evidence row, and restores the 0049
erasure function.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0050_salla_commerce"
down_revision: str | Sequence[str] | None = "0049_woocommerce_commerce"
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


M0035 = _load("0035_shopify_commerce")
M0049 = _load("0049_woocommerce_commerce")
STORES = ("synthetic_salla", "salla")
LIVE_STORES = (*M0049.LIVE_STORES, *STORES)
CHECKED = M0049.CHECKED
UNCHECKED = M0049.UNCHECKED
OLD_PROVIDERS = M0049.NEW_PROVIDERS
NEW_PROVIDERS = OLD_PROVIDERS[:-1] + ", 'synthetic_salla', 'salla')"
OLD_INTAKES = M0049.NEW_INTAKES
NEW_INTAKES = OLD_INTAKES[:-1] + ", 'salla')"
TRANSACTIONS = M0035.TRANSACTIONS
OLD_OUTCOMES = M0035.OUTCOMES
NEW_OUTCOMES = (*OLD_OUTCOMES, "unconfirmed")
SALLA_ORDER = "^salla:order:[1-9][0-9]{0,19}$"
OLD_REFERENCES = M0049.NEW_REFERENCES
NEW_REFERENCES = (
    f"({OLD_REFERENCES}) OR (order_ref ~ '{SALLA_ORDER}' AND transaction_ref ~ '{SALLA_ORDER}' "
    f"AND (parent_ref IS NULL OR parent_ref ~ '{SALLA_ORDER}'))"
)
SALLA_STATUSES = (
    "payment_pending",
    "waiting_for_payment_confirmation",
    "payment_failed",
    "in_progress",
    "under_review",
    "completed",
    "delivering",
    "delivered",
    "shipped",
    "canceled",
    "restored",
    "restoring",
)
RUNTIME_GRANTS = (f"GRANT UPDATE (source_status) ON {TRANSACTIONS} TO tracking_app",)
# The 0049 erasure with the Salla providers and intake (PL/pgSQL parses each statement only
# when it runs; the erasure tests run every one of them for each store kind).
ERASE = M0049.ERASE.replace(
    f"v_conn.provider NOT IN ({M0035._values(M0049.LIVE_STORES)})",
    f"v_conn.provider NOT IN ({M0035._values(LIVE_STORES)})",
).replace(
    "AND intake IN ('shopify', 'woocommerce') AND intake_id = p_connection",
    "AND intake IN ('shopify', 'woocommerce', 'salla') AND intake_id = p_connection",
)
assert ERASE != M0049.ERASE and ERASE.count("'salla'") == 2


def _values(items: tuple[str, ...]) -> str:
    return ", ".join(f"'{item}'" for item in items)


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def _live_store_index(providers: tuple[str, ...]) -> None:
    op.create_index(
        "uq_connector_connections_live_store",
        "connector_connections",
        ["provider", "external_account_id"],
        unique=True,
        postgresql_where=sa.text(
            f"status <> 'disconnected' AND provider IN ({_values(providers)})"
        ),
    )


def upgrade() -> None:
    for table in CHECKED:
        _swap(table, "valid_provider", NEW_PROVIDERS)
    _swap(TRANSACTIONS, "valid_references", NEW_REFERENCES)
    _swap(TRANSACTIONS, "valid_outcome", f"outcome IN ({_values(NEW_OUTCOMES)})")
    op.add_column(TRANSACTIONS, sa.Column("source_status", sa.String(40)))
    op.create_check_constraint(
        op.f(f"ck_{TRANSACTIONS}_valid_source_status"),
        TRANSACTIONS,
        f"source_status IS NULL OR source_status IN ({_values(SALLA_STATUSES)})",
    )
    op.drop_index("uq_connector_connections_live_store", table_name="connector_connections")
    _live_store_index(LIVE_STORES)
    _swap("revenue_evidence", "valid_intake", NEW_INTAKES)
    op.execute(ERASE)
    for statement in RUNTIME_GRANTS:
        op.execute(statement)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in (*CHECKED, *UNCHECKED, TRANSACTIONS, "revenue_evidence"):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stores = _values(STORES)
    stored = (
        *(
            f"EXISTS (SELECT 1 FROM {table} WHERE provider IN ({stores}))"
            for table in (*CHECKED, *UNCHECKED)
        ),
        f"EXISTS (SELECT 1 FROM {TRANSACTIONS} WHERE transaction_ref LIKE 'salla:%' "
        "OR outcome = 'unconfirmed' OR source_status IS NOT NULL)",
        "EXISTS (SELECT 1 FROM revenue_evidence WHERE intake = 'salla')",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored Salla state; use a forward fix.")
    for statement in RUNTIME_GRANTS:
        op.execute(statement.replace("GRANT", "REVOKE", 1).replace(" TO ", " FROM "))
    op.execute(M0049.ERASE)
    _swap("revenue_evidence", "valid_intake", OLD_INTAKES)
    op.drop_index("uq_connector_connections_live_store", table_name="connector_connections")
    _live_store_index(M0049.LIVE_STORES)
    op.drop_constraint(op.f(f"ck_{TRANSACTIONS}_valid_source_status"), TRANSACTIONS, type_="check")
    op.drop_column(TRANSACTIONS, "source_status")
    _swap(TRANSACTIONS, "valid_outcome", f"outcome IN ({_values(OLD_OUTCOMES)})")
    _swap(TRANSACTIONS, "valid_references", OLD_REFERENCES)
    for table in CHECKED:
        _swap(table, "valid_provider", OLD_PROVIDERS)
