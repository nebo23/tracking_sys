"""Zid store connections

Revision ID: 0052_zid_commerce
Revises: 0051_manychat_referrals
Created: 2026-12-12

Specification 021-B2.2 (D-127 GP-04, WB-4 and WB-10; D-145;
specs/021-growth-backlog/fact-sheet-021-b2-2-zid.md section 7). Constraint changes only; no
column, table or grant:

1. The connector providers gain zid and synthetic_zid on the tables whose provider is checked.
2. commerce_transactions accepts Zid order references (one family per row).
3. commerce_transactions accepts Zid's four payment statuses as the source status of a fact.
4. The live-store index keeps one connection that is not disconnected per Zid store ID.
5. revenue_evidence accepts the intake zid, and erase_commerce_connection erases Zid stores with
   the evidence of that intake, so the gate can open later without another migration.

Migration 0051 changed none of these, so each starts from its definition in 0050. The downgrade
refuses every stored Zid connection, request, delivery, deletion request, usage record, fact and
evidence row, and restores the 0050 erasure function.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0052_zid_commerce"
down_revision: str | Sequence[str] | None = "0051_manychat_referrals"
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


M0050 = _load("0050_salla_commerce")
STORES = ("synthetic_zid", "zid")
LIVE_STORES = (*M0050.LIVE_STORES, *STORES)
CHECKED = M0050.CHECKED
UNCHECKED = M0050.UNCHECKED
OLD_PROVIDERS = M0050.NEW_PROVIDERS
NEW_PROVIDERS = OLD_PROVIDERS[:-1] + ", 'synthetic_zid', 'zid')"
OLD_INTAKES = M0050.NEW_INTAKES
NEW_INTAKES = OLD_INTAKES[:-1] + ", 'zid')"
TRANSACTIONS = M0050.TRANSACTIONS
ZID_ORDER = "^zid:order:[1-9][0-9]{0,19}$"
OLD_REFERENCES = M0050.NEW_REFERENCES
NEW_REFERENCES = (
    f"({OLD_REFERENCES}) OR (order_ref ~ '{ZID_ORDER}' AND transaction_ref ~ '{ZID_ORDER}' "
    f"AND (parent_ref IS NULL OR parent_ref ~ '{ZID_ORDER}'))"
)
OLD_STATUSES = M0050.SALLA_STATUSES
NEW_STATUSES = (*OLD_STATUSES, "pending", "paid", "refunded", "voided")
# The 0050 erasure with the Zid providers and intake (PL/pgSQL parses each statement only when
# it runs; the erasure tests run every one of them for each store kind).
ERASE = M0050.ERASE.replace(
    f"v_conn.provider NOT IN ({M0050._values(M0050.LIVE_STORES)})",
    f"v_conn.provider NOT IN ({M0050._values(LIVE_STORES)})",
).replace(
    "AND intake IN ('shopify', 'woocommerce', 'salla') AND intake_id = p_connection",
    "AND intake IN ('shopify', 'woocommerce', 'salla', 'zid') AND intake_id = p_connection",
)
assert ERASE != M0050.ERASE and ERASE.count("'zid'") == 2


def _statuses(values: tuple[str, ...]) -> str:
    return f"source_status IS NULL OR source_status IN ({M0050._values(values)})"


def upgrade() -> None:
    for table in CHECKED:
        M0050._swap(table, "valid_provider", NEW_PROVIDERS)
    M0050._swap(TRANSACTIONS, "valid_references", NEW_REFERENCES)
    M0050._swap(TRANSACTIONS, "valid_source_status", _statuses(NEW_STATUSES))
    op.drop_index("uq_connector_connections_live_store", table_name="connector_connections")
    M0050._live_store_index(LIVE_STORES)
    M0050._swap("revenue_evidence", "valid_intake", NEW_INTAKES)
    op.execute(ERASE)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in (*CHECKED, *UNCHECKED, TRANSACTIONS, "revenue_evidence"):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stores = M0050._values(STORES)
    stored = (
        *(
            f"EXISTS (SELECT 1 FROM {table} WHERE provider IN ({stores}))"
            for table in (*CHECKED, *UNCHECKED)
        ),
        f"EXISTS (SELECT 1 FROM {TRANSACTIONS} WHERE transaction_ref LIKE 'zid:%')",
        "EXISTS (SELECT 1 FROM revenue_evidence WHERE intake = 'zid')",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored Zid state; use a forward fix.")
    op.execute(M0050.ERASE)
    M0050._swap("revenue_evidence", "valid_intake", OLD_INTAKES)
    op.drop_index("uq_connector_connections_live_store", table_name="connector_connections")
    M0050._live_store_index(M0050.LIVE_STORES)
    M0050._swap(TRANSACTIONS, "valid_source_status", _statuses(OLD_STATUSES))
    M0050._swap(TRANSACTIONS, "valid_references", OLD_REFERENCES)
    for table in CHECKED:
        M0050._swap(table, "valid_provider", OLD_PROVIDERS)
