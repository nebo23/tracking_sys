"""Shopify stores: commerce facts, payment gateway authority, compliance requests and erasure

Revision ID: 0035_shopify_commerce
Revises: 0034_saas_billing
Created: 2026-11-29

Specification 021-B1.1 (D-118; specs/021-growth-backlog/entry-review-021-b1-1-shopify.md
section 8.2). The connector provider checks accept synthetic_shopify and shopify, and a partial
unique index keeps a store live in only one connection of the whole platform. A pending
authorization's requested_account widens from 32 to 128 characters, for a store's name of up to
114 (found by the browser journey). revenue_evidence accepts the intake shopify. audit_events
accepts the gateway authority and overlap confirmation actions (D-118 A1) and the
commerce_gateway resource.

New tables: commerce_transactions (one minimal fact per store transaction, with the outcome of
its mapping and the evidence row it posted), commerce_gateways (one financial authority per
payment gateway of a store connection) and commerce_privacy_requests (verified compliance
notifications, without customer fields).

erase_commerce_connection(uuid) erases a disconnecting store connection's facts, gateways and
evidence, every ledger row of its client (the ledger is rebuilt from the remaining evidence
under a new generation), the reconciliation actions that name the erased evidence, the
attribution conversions of the store's sales with their runs, allocations and credit changes,
and the sale associations of those sales (SH-7). It refuses any connection that is not a
commerce connection in disconnecting. purge_agency_batch deletes the new tables first and is
otherwise the function of 0034, which the downgrade restores.

tracking_app reads and inserts the new tables and updates only their mutable columns; it
deletes none of them directly and may execute the erasure function. tracking_lifecycle deletes
facts and requests past their retention. The downgrade refuses every Shopify row.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision: str = "0035_shopify_commerce"
down_revision: str | Sequence[str] | None = "0034_saas_billing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The purge function generator and step list of 0034, reused unchanged so that the downgrade
# restores exactly that function. A merged migration is never edited.
_SPEC = importlib.util.spec_from_file_location(
    "migration_0034_saas_billing", Path(__file__).with_name("0034_saas_billing.py")
)
assert _SPEC is not None and _SPEC.loader is not None
M0034 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(M0034)

TRANSACTIONS = "commerce_transactions"
GATEWAYS = "commerce_gateways"
REQUESTS = "commerce_privacy_requests"
TABLES = (REQUESTS, TRANSACTIONS, GATEWAYS)
FUNCTION = "erase_commerce_connection(uuid)"
COMMERCE = ("synthetic_shopify", "shopify")

CHECKED = ("connector_connections", "connector_webhook_deliveries", "connector_deletion_requests")
UNCHECKED = ("connector_oauth_transactions", "connector_usage_records")
PROVIDERS = (
    "provider IN ('synthetic', 'synthetic_instagram', 'instagram', 'synthetic_youtube', "
    "'youtube', 'synthetic_meta_ads', 'synthetic_meta_capi', 'meta_ads', 'meta_capi'"
)
OLD_PROVIDERS = PROVIDERS + ")"
NEW_PROVIDERS = PROVIDERS + ", 'synthetic_shopify', 'shopify')"
OLD_INTAKES = "intake IN ('paymob', 'csv_import', 'manual_entry')"
NEW_INTAKES = "intake IN ('paymob', 'csv_import', 'manual_entry', 'shopify')"
NEW_ACTIONS = (
    "commerce_gateway.updated",
    "commerce_gateway.no_overlap",
    "payment_source.overlap_confirmed",
)
NEW_RESOURCES = ("commerce_gateway",)
# The lists of 0034 after its upgrade (its previous lists plus its new values).
PREVIOUS_ACTIONS = M0034.PREVIOUS_ACTIONS + "".join(f", '{item}'" for item in M0034.NEW_ACTIONS)
PREVIOUS_RESOURCES = M0034.PREVIOUS_RESOURCES + "".join(
    f", '{item}'" for item in M0034.NEW_RESOURCES
)

KINDS = (
    "authorization",
    "capture",
    "sale",
    "void",
    "refund",
    "change",
    "emv_authorization",
    "suggested_refund",
    "other",
)
STATUSES = ("success", "pending", "awaiting_response", "unknown", "failure", "error", "other")
OUTCOMES = (
    "posted",
    "declared",
    "held_authority",
    "covered_elsewhere",
    "stored_value",
    "test_mode",
    "not_money",
    "pending",
    "failed",
    "parent_unresolved",
    "invalid_amount",
    "unsupported_currency",
    "unsupported",
    "transactions_truncated",
)
AUTHORITIES = ("unassigned", "store", "other_source")
TOPICS = ("customers_data_request", "customers_redact", "shop_redact")
REQUEST_OUTCOMES = ("pending", "completed", "applied", "no_data")
REFERENCE = "^gid://shopify/[A-Za-z]+/[1-9][0-9]{0,19}$"

# The purge steps of 0034 with the commerce tables first: their rows reference evidence,
# payment sources and connections, which later steps delete.
AGENCY = "agency_id = p_agency"
PURGE_0035 = (
    (REQUESTS, AGENCY),
    (TRANSACTIONS, AGENCY),
    (GATEWAYS, AGENCY),
    *M0034.PURGE_0034,
)

RUNTIME_GRANTS = (
    f"GRANT SELECT, INSERT ON {', '.join(TABLES)} TO tracking_app",
    "GRANT UPDATE (order_ref, kind, status, gateway, manual_gateway, test, currency, "
    "currency_exponent, amount_minor, parent_ref, processed_at, order_updated_at, outcome, "
    f"evidence_id, last_read_at) ON {TRANSACTIONS} TO tracking_app",
    "GRANT UPDATE (authority, payment_source_id, manual_gateway, decided_at, "
    "decided_by_membership_id, overlap_confirmed_at, posted_at, updated_at) "
    f"ON {GATEWAYS} TO tracking_app",
    f"GRANT UPDATE (order_refs, outcome, completed_at) ON {REQUESTS} TO tracking_app",
)
LIFECYCLE_GRANTS = (
    f"GRANT SELECT (id, last_read_at) ON {TRANSACTIONS} TO tracking_lifecycle",
    f"GRANT DELETE ON {TRANSACTIONS} TO tracking_lifecycle",
    f"GRANT SELECT (id, received_at) ON {REQUESTS} TO tracking_lifecycle",
    f"GRANT DELETE ON {REQUESTS} TO tracking_lifecycle",
)


def _values(items: Sequence[str]) -> str:
    return ", ".join(f"'{item}'" for item in items)


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def _time(name: str, *, nullable: bool = False, default: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.text("now()") if default else None,
    )


def _connection_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["agency_id", "client_id", "connection_id"],
        [
            "connector_connections.agency_id",
            "connector_connections.client_id",
            "connector_connections.id",
        ],
        name=op.f(f"fk_{table}_agency_id_connector_connections"),
    )


def _transactions() -> None:
    table = TRANSACTIONS
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("order_ref", sa.String(64), nullable=False),
        sa.Column("transaction_ref", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("gateway", sa.String(64), nullable=False),
        sa.Column("manual_gateway", sa.Boolean(), nullable=False),
        sa.Column("test", sa.Boolean(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=True),
        sa.Column("currency_exponent", sa.SmallInteger(), nullable=True),
        sa.Column("amount_minor", sa.BigInteger(), nullable=True),
        sa.Column("parent_ref", sa.String(64), nullable=True),
        _time("processed_at"),
        _time("order_updated_at"),
        sa.Column("outcome", sa.String(24), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        _time("first_seen_at", default=True),
        _time("last_read_at", default=True),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _connection_fk(table),
        sa.ForeignKeyConstraint(
            ["agency_id", "client_id", "evidence_id"],
            ["revenue_evidence.agency_id", "revenue_evidence.client_id", "revenue_evidence.id"],
            name="fk_commerce_transactions_evidence",
        ),
        sa.UniqueConstraint(
            "connection_id", "transaction_ref", name="uq_commerce_transactions_ref"
        ),
        _check(table, "valid_kind", f"kind IN ({_values(KINDS)})"),
        _check(table, "valid_status", f"status IN ({_values(STATUSES)})"),
        _check(table, "valid_outcome", f"outcome IN ({_values(OUTCOMES)})"),
        _check(
            table,
            "valid_references",
            f"order_ref ~ '{REFERENCE}' AND transaction_ref ~ '{REFERENCE}' "
            f"AND (parent_ref IS NULL OR parent_ref ~ '{REFERENCE}')",
        ),
        _check(table, "valid_gateway", "length(gateway) BETWEEN 1 AND 64"),
        _check(
            table,
            "valid_amount",
            "(currency IS NULL OR currency ~ '^[A-Z]{3}$') "
            "AND (currency_exponent IS NULL OR currency_exponent BETWEEN 0 AND 8) "
            "AND (amount_minor IS NULL OR (amount_minor >= 0 AND currency_exponent IS NOT NULL))",
        ),
        _check(
            table,
            "posted_evidence",
            "(outcome IN ('posted', 'declared')) = (evidence_id IS NOT NULL)",
        ),
    )
    op.create_index(
        "ix_commerce_transactions_gateway", table, ["connection_id", "gateway", "outcome"]
    )
    op.create_index("ix_commerce_transactions_last_read", table, ["last_read_at"])


def _gateways() -> None:
    table = GATEWAYS
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("gateway", sa.String(64), nullable=False),
        sa.Column("authority", sa.String(16), server_default="unassigned", nullable=False),
        sa.Column("payment_source_id", sa.Uuid(), nullable=True),
        sa.Column("manual_gateway", sa.Boolean(), server_default="false", nullable=False),
        _time("first_seen_at", default=True),
        _time("decided_at", nullable=True),
        sa.Column("decided_by_membership_id", sa.Uuid(), nullable=True),
        _time("overlap_confirmed_at", nullable=True),
        _time("posted_at", nullable=True),
        _time("updated_at", default=True),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        _connection_fk(table),
        sa.ForeignKeyConstraint(
            ["agency_id", "client_id", "payment_source_id"],
            ["payment_sources.agency_id", "payment_sources.client_id", "payment_sources.id"],
            name="fk_commerce_gateways_payment_source",
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "decided_by_membership_id"],
            ["agency_memberships.agency_id", "agency_memberships.id"],
            name="fk_commerce_gateways_decided_by",
        ),
        sa.UniqueConstraint("connection_id", "gateway", name="uq_commerce_gateways_gateway"),
        _check(table, "valid_authority", f"authority IN ({_values(AUTHORITIES)})"),
        _check(table, "valid_gateway", "length(gateway) BETWEEN 1 AND 64"),
        _check(
            table,
            "valid_decision",
            "(authority = 'unassigned') = (decided_at IS NULL) "
            "AND (decided_at IS NULL) = (decided_by_membership_id IS NULL) "
            "AND (payment_source_id IS NULL OR authority = 'other_source') "
            "AND (posted_at IS NULL OR authority = 'store') "
            "AND (overlap_confirmed_at IS NULL OR authority = 'store')",
        ),
    )
    op.create_index("ix_commerce_gateways_client", table, ["agency_id", "client_id", "authority"])


def _requests() -> None:
    table = REQUESTS
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("topic", sa.String(32), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=True),
        sa.Column("client_id", sa.Uuid(), nullable=True),
        sa.Column("connection_id", sa.Uuid(), nullable=True),
        sa.Column("reference_digest", sa.String(64), nullable=False),
        sa.Column("orders_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "order_refs",
            postgresql.ARRAY(sa.String(64)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
        sa.Column("outcome", sa.String(16), server_default="pending", nullable=False),
        _time("received_at", default=True),
        _time("completed_at", nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.ForeignKeyConstraint(
            ["agency_id", "client_id", "connection_id"],
            [
                "connector_connections.agency_id",
                "connector_connections.client_id",
                "connector_connections.id",
            ],
            name="fk_commerce_privacy_requests_connection",
        ),
        sa.UniqueConstraint(
            "provider", "reference_digest", name="uq_commerce_privacy_requests_ref"
        ),
        _check(table, "valid_provider", f"provider IN ({_values(COMMERCE)})"),
        _check(table, "valid_topic", f"topic IN ({_values(TOPICS)})"),
        _check(table, "valid_outcome", f"outcome IN ({_values(REQUEST_OUTCOMES)})"),
        _check(table, "valid_digest", "reference_digest ~ '^[0-9a-f]{64}$'"),
        _check(
            table,
            "valid_orders",
            "orders_count >= 0 AND cardinality(order_refs) <= orders_count "
            "AND array_position(order_refs, NULL) IS NULL",
        ),
        _check(
            table,
            "valid_scope",
            "(agency_id IS NULL) = (client_id IS NULL) AND (client_id IS NULL) = "
            "(connection_id IS NULL)",
        ),
        _check(
            table,
            "valid_completion",
            "(outcome = 'pending') = (completed_at IS NULL) "
            "AND (outcome = 'pending' OR cardinality(order_refs) = 0)",
        ),
    )
    op.create_index("ix_commerce_privacy_requests_received", table, ["received_at"])


# SH-7 (D-118): erase one disconnecting store connection. The caller holds the client revenue
# lock. Every statement below runs in every test that erases a store with evidence
# (PL/pgSQL parses a statement only when it runs).
ERASE = f"""
CREATE OR REPLACE FUNCTION public.{FUNCTION.split("(")[0]}(p_connection uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_conn public.connector_connections%ROWTYPE;
    v_evidence uuid[];
    v_sources text[];
    v_conversions uuid[];
    v_runs uuid[];
    v_count integer;
    v_deleted jsonb := '{{}}'::jsonb;
BEGIN
    SELECT * INTO v_conn FROM public.connector_connections WHERE id = p_connection FOR UPDATE;
    IF NOT FOUND OR v_conn.provider NOT IN ({_values(COMMERCE)})
            OR v_conn.status <> 'disconnecting' THEN
        RAISE EXCEPTION 'erasure_refused' USING ERRCODE = 'P0001';
    END IF;
    v_evidence := ARRAY(
        SELECT id FROM public.revenue_evidence
        WHERE agency_id = v_conn.agency_id AND client_id = v_conn.client_id
          AND intake = 'shopify' AND intake_id = p_connection);
    v_sources := ARRAY(
        SELECT DISTINCT source_account_id FROM public.revenue_evidence
        WHERE id = ANY (v_evidence));
    DELETE FROM public.{TRANSACTIONS} WHERE connection_id = p_connection;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_deleted := v_deleted || jsonb_build_object('{TRANSACTIONS}', v_count);
    DELETE FROM public.{GATEWAYS} WHERE connection_id = p_connection;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_deleted := v_deleted || jsonb_build_object('{GATEWAYS}', v_count);
    IF cardinality(v_evidence) > 0 THEN
        v_conversions := ARRAY(
            SELECT id FROM public.attribution_conversions
            WHERE client_id = v_conn.client_id AND kind = 'sale'
              AND source_account_id = ANY (v_sources));
        v_runs := ARRAY(
            SELECT id FROM public.attribution_runs
            WHERE client_id = v_conn.client_id AND conversion_id = ANY (v_conversions));
        DELETE FROM public.attribution_credit_changes WHERE run_id = ANY (v_runs);
        DELETE FROM public.attribution_allocations WHERE run_id = ANY (v_runs);
        DELETE FROM public.attribution_runs WHERE id = ANY (v_runs);
        DELETE FROM public.attribution_conversions WHERE id = ANY (v_conversions);
        GET DIAGNOSTICS v_count = ROW_COUNT;
        v_deleted := v_deleted || jsonb_build_object('attribution_conversions', v_count);
        DELETE FROM public.revenue_identity_bindings
        WHERE client_id = v_conn.client_id AND source_account_id = ANY (v_sources);
        DELETE FROM public.ledger_reconciliation_actions
        WHERE client_id = v_conn.client_id AND evidence_ids && v_evidence;
        DELETE FROM public.ledger_movements WHERE client_id = v_conn.client_id;
        DELETE FROM public.ledger_transactions WHERE client_id = v_conn.client_id;
        DELETE FROM public.ledger_receipts WHERE client_id = v_conn.client_id;
        DELETE FROM public.revenue_evidence WHERE id = ANY (v_evidence);
        GET DIAGNOSTICS v_count = ROW_COUNT;
        v_deleted := v_deleted || jsonb_build_object('revenue_evidence', v_count);
        UPDATE public.ledger_projection_state SET generation = generation + 1,
            staging_generation = NULL, status = 'ready', last_evidence_sequence = 0,
            receipt_ordinal = 0, movement_sequence = 0,
            receipt_digest = decode(repeat('00', 32), 'hex'), last_received_at = NULL,
            financial_revision = 0, updated_at = now()
        WHERE client_id = v_conn.client_id;
    END IF;
    RETURN jsonb_build_object('deleted', v_deleted, 'rebuild', cardinality(v_evidence) > 0);
END;
$$
"""


def upgrade() -> None:
    for table in CHECKED:
        _swap(table, "valid_provider", NEW_PROVIDERS)
    op.create_index(
        "uq_connector_connections_live_store",
        "connector_connections",
        ["provider", "external_account_id"],
        unique=True,
        postgresql_where=sa.text(
            "status <> 'disconnected' AND provider IN ('synthetic_shopify', 'shopify')"
        ),
    )
    # A store's name is up to 114 characters (fact sheet section 1); the pending authorization
    # names it, where 014 kept an ad account or dataset number of at most 24.
    op.alter_column(
        "connector_oauth_transactions",
        "requested_account",
        type_=sa.String(length=128),
        existing_type=sa.String(length=32),
        existing_nullable=True,
    )
    _swap("revenue_evidence", "valid_intake", NEW_INTAKES)
    _swap("audit_events", "valid_action", M0034._extended("action", PREVIOUS_ACTIONS, NEW_ACTIONS))
    _swap(
        "audit_events",
        "valid_resource",
        M0034._extended("resource_type", PREVIOUS_RESOURCES, NEW_RESOURCES),
    )
    _transactions()
    _gateways()
    _requests()
    op.execute(ERASE)
    op.execute(f"REVOKE ALL ON FUNCTION public.{FUNCTION} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION public.{FUNCTION} TO tracking_app")
    op.execute(M0034._function(PURGE_0035, billing=True))
    for statement in RUNTIME_GRANTS + LIFECYCLE_GRANTS:
        op.execute(statement)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    locked = (*CHECKED, *UNCHECKED, "revenue_evidence", "audit_events", *TABLES)
    for table in locked:
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    providers = _values(COMMERCE)
    actions = _values(NEW_ACTIONS)
    resources = _values(NEW_RESOURCES)
    stored = (
        *(f"EXISTS (SELECT 1 FROM {table})" for table in TABLES),
        *(
            f"EXISTS (SELECT 1 FROM {table} WHERE provider IN ({providers}))"
            for table in (*CHECKED, *UNCHECKED)
        ),
        "EXISTS (SELECT 1 FROM revenue_evidence WHERE intake = 'shopify')",
        f"EXISTS (SELECT 1 FROM audit_events WHERE action IN ({actions}) "
        f"OR resource_type IN ({resources}))",
    )
    populated = connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one()
    if populated:
        raise RuntimeError("Refuse to remove stored Shopify state; use a forward fix.")
    for statement in LIFECYCLE_GRANTS:
        op.execute(statement.replace("GRANT", "REVOKE", 1).replace(" TO ", " FROM "))
    op.execute(M0034._function(M0034.PURGE_0034, billing=True))
    op.execute(f"DROP FUNCTION public.{FUNCTION}")
    for table in TABLES:
        op.drop_table(table)
    _swap("audit_events", "valid_resource", f"resource_type IN ({PREVIOUS_RESOURCES})")
    _swap("audit_events", "valid_action", f"action IN ({PREVIOUS_ACTIONS})")
    _swap("revenue_evidence", "valid_intake", OLD_INTAKES)
    op.drop_index("uq_connector_connections_live_store", table_name="connector_connections")
    # No store authorization is left (checked above); the other accounts fit in 32 characters.
    op.alter_column(
        "connector_oauth_transactions",
        "requested_account",
        type_=sa.String(length=32),
        existing_type=sa.String(length=128),
        existing_nullable=True,
    )
    for table in CHECKED:
        _swap(table, "valid_provider", OLD_PROVIDERS)
