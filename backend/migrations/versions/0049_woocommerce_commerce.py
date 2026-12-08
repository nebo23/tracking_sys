"""WooCommerce store connections

Revision ID: 0049_woocommerce_commerce
Revises: 0048_kept_funnel_reports
Created: 2026-12-08

Specification 021-B1.2 (D-127 GP-04, WB-1 as amended, WB-2, WB-10; D-141 (3);
specs/021-growth-backlog/fact-sheet-021-b1-2-woocommerce.md section 7):

- The connector providers gain woocommerce and synthetic_woocommerce on the tables whose
  provider is checked, and the live-store index keeps one active connection per store for them
  too.
- connector_token_secrets accepts the kind webhook_signing (a connection's WooCommerce webhook
  secret).
- connector_oauth_transactions holds the key WooCommerce posts for a request until the browser
  returns: five sealed-material columns, all null or all set, which the runtime role may update
  and nothing else.
- commerce_transactions accepts WooCommerce references (one family per row) and records when a
  fact was deleted at the store (source_deleted_at); revenue_evidence accepts the intake
  woocommerce.
- audit_events accepts the webhook secret actions.
- erase_commerce_connection erases WooCommerce stores too, with the evidence of the
  connection's own intake.

The downgrade refuses every stored WooCommerce connection, request, delivery, deletion request,
usage record, webhook secret, held key, fact, evidence row and audit event, and restores the
0035 erasure function.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0049_woocommerce_commerce"
down_revision: str | Sequence[str] | None = "0048_kept_funnel_reports"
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
M0043 = _load("0043_gohighlevel_crm")
M0044 = _load("0044_stripe_payments")
M0045 = _load("0045_whop_payments")
STORES = ("synthetic_woocommerce", "woocommerce")
LIVE_STORES = ("synthetic_shopify", "shopify", *STORES)
CHECKED = M0043.CHECKED
UNCHECKED = M0043.UNCHECKED
OLD_PROVIDERS = M0043.NEW_PROVIDERS
NEW_PROVIDERS = OLD_PROVIDERS[:-1] + ", 'synthetic_woocommerce', 'woocommerce')"
OLD_KINDS = "kind IN ('access_token', 'refresh_token')"
NEW_KINDS = "kind IN ('access_token', 'refresh_token', 'webhook_signing')"
OLD_INTAKES = M0045.NEW_INTAKES
NEW_INTAKES = OLD_INTAKES[:-1] + ", 'woocommerce')"
PREVIOUS_ACTIONS = M0044.PREVIOUS_ACTIONS + "".join(f", '{item}'" for item in M0044.NEW_ACTIONS)
NEW_ACTIONS = ("connector.webhook_secret_replaced", "connector.webhook_secret_removed")
TRANSACTIONS = M0035.TRANSACTIONS
GID = M0035.REFERENCE
WOO_ORDER = "^woocommerce:order:[1-9][0-9]{0,19}$"
WOO_FACT = "^woocommerce:(order|refund):[1-9][0-9]{0,19}$"
OLD_REFERENCES = (
    f"order_ref ~ '{GID}' AND transaction_ref ~ '{GID}' "
    f"AND (parent_ref IS NULL OR parent_ref ~ '{GID}')"
)
NEW_REFERENCES = (
    f"({OLD_REFERENCES}) OR (order_ref ~ '{WOO_ORDER}' AND transaction_ref ~ '{WOO_FACT}' "
    f"AND (parent_ref IS NULL OR parent_ref ~ '{WOO_ORDER}'))"
)
OAUTH = "connector_oauth_transactions"
HELD = ("held_kek_id", "held_wrap_nonce", "held_wrapped_dek", "held_nonce", "held_ciphertext")
HELD_STATE = (
    "("
    + " AND ".join(f"{name} IS NULL" for name in HELD)
    + ") OR ("
    + " AND ".join(f"{name} IS NOT NULL" for name in HELD)
    + ")"
)
RUNTIME_GRANTS = (
    f"GRANT UPDATE ({', '.join(HELD)}) ON {OAUTH} TO tracking_app",
    f"GRANT UPDATE (source_deleted_at) ON {TRANSACTIONS} TO tracking_app",
)
# The 0035 erasure with the WooCommerce providers and intake (PL/pgSQL parses each statement
# only when it runs; the erasure tests run every one of them for both store kinds).
ERASE = M0035.ERASE.replace(
    f"v_conn.provider NOT IN ({M0035._values(M0035.COMMERCE)})",
    f"v_conn.provider NOT IN ({M0035._values(LIVE_STORES)})",
).replace(
    "AND intake = 'shopify' AND intake_id = p_connection",
    "AND intake IN ('shopify', 'woocommerce') AND intake_id = p_connection",
)
assert ERASE != M0035.ERASE and ERASE.count("'woocommerce'") == 2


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
    op.drop_index("uq_connector_connections_live_store", table_name="connector_connections")
    _live_store_index(LIVE_STORES)
    _swap("connector_token_secrets", "valid_kind", NEW_KINDS)
    op.add_column(OAUTH, sa.Column("held_kek_id", sa.String(32)))
    for name in HELD[1:]:
        op.add_column(OAUTH, sa.Column(name, sa.LargeBinary()))
    op.create_check_constraint(op.f(f"ck_{OAUTH}_held_key"), OAUTH, HELD_STATE)
    _swap(TRANSACTIONS, "valid_references", NEW_REFERENCES)
    op.add_column(TRANSACTIONS, sa.Column("source_deleted_at", sa.DateTime(timezone=True)))
    _swap("revenue_evidence", "valid_intake", NEW_INTAKES)
    _swap("audit_events", "valid_action", f"action IN ({PREVIOUS_ACTIONS}, {_values(NEW_ACTIONS)})")
    op.execute(ERASE)
    for statement in RUNTIME_GRANTS:
        op.execute(statement)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in (
        *CHECKED,
        *UNCHECKED,
        "connector_token_secrets",
        TRANSACTIONS,
        "revenue_evidence",
        "audit_events",
    ):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stores = _values(STORES)
    stored = (
        *(
            f"EXISTS (SELECT 1 FROM {table} WHERE provider IN ({stores}))"
            for table in (*CHECKED, *UNCHECKED)
        ),
        "EXISTS (SELECT 1 FROM connector_token_secrets WHERE kind = 'webhook_signing')",
        f"EXISTS (SELECT 1 FROM {OAUTH} WHERE held_kek_id IS NOT NULL)",
        f"EXISTS (SELECT 1 FROM {TRANSACTIONS} WHERE transaction_ref LIKE 'woocommerce:%' "
        "OR source_deleted_at IS NOT NULL)",
        "EXISTS (SELECT 1 FROM revenue_evidence WHERE intake = 'woocommerce')",
        f"EXISTS (SELECT 1 FROM audit_events WHERE action IN ({_values(NEW_ACTIONS)}))",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored WooCommerce state; use a forward fix.")
    for statement in RUNTIME_GRANTS:
        op.execute(statement.replace("GRANT", "REVOKE", 1).replace(" TO ", " FROM "))
    op.execute(M0035.ERASE)
    _swap("audit_events", "valid_action", f"action IN ({PREVIOUS_ACTIONS})")
    _swap("revenue_evidence", "valid_intake", OLD_INTAKES)
    op.drop_column(TRANSACTIONS, "source_deleted_at")
    _swap(TRANSACTIONS, "valid_references", OLD_REFERENCES)
    op.drop_constraint(op.f(f"ck_{OAUTH}_held_key"), OAUTH, type_="check")
    for name in reversed(HELD):
        op.drop_column(OAUTH, name)
    _swap("connector_token_secrets", "valid_kind", OLD_KINDS)
    op.drop_index("uq_connector_connections_live_store", table_name="connector_connections")
    _live_store_index(M0035.COMMERCE)
    for table in CHECKED:
        _swap(table, "valid_provider", OLD_PROVIDERS)
