"""Store commerce facts, payment gateway authority and compliance requests (specification
021-B1.1, D-118).

A Shopify store is a 009 connection. Each transaction its orders carry is kept as one minimal
fact per connection (identifiers, kind, status, gateway, manual and test flags, amount and
currency, times, parent and the outcome of the mapping), never with a customer, address,
email, phone, name, note, line item or payment detail (SH-4). A fact names the evidence row it
posted, if any. Each payment gateway seen on a store has one authority row: unassigned (held),
the store (Shopify posts it) or another connected source (Shopify posts nothing); the first
posting locks it (GP-04). Compliance requests keep the store, the request time and, for a data
request, the listed order IDs until the operator completes it; no customer field. Disconnect
erases a store's facts and authorities with its evidence (SH-7). 021-B2.1 adds Salla orders,
which are recorded with their Salla status (source_status) and the outcome unconfirmed while
posting is gated (D-141 (4)). Reference queries below are
manual read-only diagnostics for an authorized operator; replace the synthetic literals before
use.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

CONNECTION_FK = (
    ["agency_id", "client_id", "connection_id"],
    [
        "connector_connections.agency_id",
        "connector_connections.client_id",
        "connector_connections.id",
    ],
)
# Compliance requests are Shopify's (021-B1.1); other store providers send none.
PRIVACY_PROVIDERS = ("synthetic_shopify", "shopify")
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
    # 021-B2.1 (D-141 (4)): a fact of a gated store that may be money; nothing posts.
    "unconfirmed",
)
AUTHORITIES = ("unassigned", "store", "other_source")
TOPICS = ("customers_data_request", "customers_redact", "shop_redact")
REQUEST_OUTCOMES = ("pending", "completed", "applied", "no_data")
REFERENCE = "^gid://shopify/[A-Za-z]+/[1-9][0-9]{0,19}$"
# 021-B1.2: a WooCommerce order (sale) and refund (fact sheet section 5).
WOO_ORDER = "^woocommerce:order:[1-9][0-9]{0,19}$"
WOO_FACT = "^woocommerce:(order|refund):[1-9][0-9]{0,19}$"
# 021-B2.1: a Salla order (fact sheet section 7) and the twelve documented status slugs
# (section 2); a merchant's custom status is stored as null, never as its free text.
SALLA_ORDER = "^salla:order:[1-9][0-9]{0,19}$"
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
# 021-B2.2: a Zid order (fact sheet section 7) and the four documented payment statuses; any
# other status is stored as null.
ZID_ORDER = "^zid:order:[1-9][0-9]{0,19}$"
ZID_STATUSES = ("pending", "paid", "refunded", "voided")


def _values(items: tuple[str, ...]) -> str:
    return ", ".join(f"'{item}'" for item in items)


# One transaction of one store order, as last read, with the outcome of its mapping (section 5.2
# of the B1.1 entry review). evidence_id names the evidence row it posted.
# SELECT order_ref, transaction_ref, kind, status, gateway, manual_gateway, test, currency,
#        amount_minor, outcome, processed_at, last_read_at
# FROM public.commerce_transactions
# WHERE connection_id = '00000000-0000-0000-0000-000000000009'::uuid
# ORDER BY processed_at DESC, transaction_ref LIMIT 100;
class CommerceTransaction(Base):
    __tablename__ = "commerce_transactions"
    __table_args__ = (
        ForeignKeyConstraint(*CONNECTION_FK),
        ForeignKeyConstraint(
            ["agency_id", "client_id", "evidence_id"],
            ["revenue_evidence.agency_id", "revenue_evidence.client_id", "revenue_evidence.id"],
            name="fk_commerce_transactions_evidence",
        ),
        UniqueConstraint("connection_id", "transaction_ref", name="uq_commerce_transactions_ref"),
        Index("ix_commerce_transactions_gateway", "connection_id", "gateway", "outcome"),
        Index("ix_commerce_transactions_last_read", "last_read_at"),
        CheckConstraint(f"kind IN ({_values(KINDS)})", name="valid_kind"),
        CheckConstraint(f"status IN ({_values(STATUSES)})", name="valid_status"),
        CheckConstraint(f"outcome IN ({_values(OUTCOMES)})", name="valid_outcome"),
        CheckConstraint(
            f"(order_ref ~ '{REFERENCE}' AND transaction_ref ~ '{REFERENCE}' "
            f"AND (parent_ref IS NULL OR parent_ref ~ '{REFERENCE}')) "
            f"OR (order_ref ~ '{WOO_ORDER}' AND transaction_ref ~ '{WOO_FACT}' "
            f"AND (parent_ref IS NULL OR parent_ref ~ '{WOO_ORDER}')) "
            f"OR (order_ref ~ '{SALLA_ORDER}' AND transaction_ref ~ '{SALLA_ORDER}' "
            f"AND (parent_ref IS NULL OR parent_ref ~ '{SALLA_ORDER}')) "
            f"OR (order_ref ~ '{ZID_ORDER}' AND transaction_ref ~ '{ZID_ORDER}' "
            f"AND (parent_ref IS NULL OR parent_ref ~ '{ZID_ORDER}'))",
            name="valid_references",
        ),
        CheckConstraint(
            "source_status IS NULL "
            f"OR source_status IN ({_values((*SALLA_STATUSES, *ZID_STATUSES))})",
            name="valid_source_status",
        ),
        CheckConstraint("length(gateway) BETWEEN 1 AND 64", name="valid_gateway"),
        CheckConstraint(
            "(currency IS NULL OR currency ~ '^[A-Z]{3}$') "
            "AND (currency_exponent IS NULL OR currency_exponent BETWEEN 0 AND 8) "
            "AND (amount_minor IS NULL OR (amount_minor >= 0 AND currency_exponent IS NOT NULL))",
            name="valid_amount",
        ),
        CheckConstraint(
            "(outcome IN ('posted', 'declared')) = (evidence_id IS NOT NULL)",
            name="posted_evidence",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    connection_id: Mapped[UUID] = mapped_column(Uuid)
    order_ref: Mapped[str] = mapped_column(String(64))
    transaction_ref: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24))
    gateway: Mapped[str] = mapped_column(String(64))
    manual_gateway: Mapped[bool] = mapped_column(Boolean)
    test: Mapped[bool] = mapped_column(Boolean)
    currency: Mapped[str | None] = mapped_column(String(3))
    currency_exponent: Mapped[int | None] = mapped_column(SmallInteger)
    amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    parent_ref: Mapped[str | None] = mapped_column(String(64))
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    order_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(String(24))
    evidence_id: Mapped[UUID | None] = mapped_column(Uuid)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_read_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # 021-B1.2: when the store deleted the fact (a deleted refund, a trashed order) after
    # Connect read it. Its evidence, if any, stays (D-138 4.3); it never posts afterwards.
    source_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 021-B2.1: the Salla status slug of the order, one of the twelve documented ones, or null;
    # 021-B2.2: the Zid payment status, one of the four documented ones, or null.
    source_status: Mapped[str | None] = mapped_column(String(40))


# One payment gateway of one store connection and its financial authority (GP-04, D-118 A1).
# posted_at is set by the first posting and locks the authority.
# SELECT gateway, authority, payment_source_id, manual_gateway, first_seen_at, decided_at,
#        overlap_confirmed_at, posted_at
# FROM public.commerce_gateways
# WHERE connection_id = '00000000-0000-0000-0000-000000000009'::uuid
# ORDER BY gateway LIMIT 100;
class CommerceGateway(Base):
    __tablename__ = "commerce_gateways"
    __table_args__ = (
        ForeignKeyConstraint(*CONNECTION_FK),
        ForeignKeyConstraint(
            ["agency_id", "client_id", "payment_source_id"],
            ["payment_sources.agency_id", "payment_sources.client_id", "payment_sources.id"],
            name="fk_commerce_gateways_payment_source",
        ),
        ForeignKeyConstraint(
            ["agency_id", "decided_by_membership_id"],
            ["agency_memberships.agency_id", "agency_memberships.id"],
            name="fk_commerce_gateways_decided_by",
        ),
        UniqueConstraint("connection_id", "gateway", name="uq_commerce_gateways_gateway"),
        Index("ix_commerce_gateways_client", "agency_id", "client_id", "authority"),
        CheckConstraint(f"authority IN ({_values(AUTHORITIES)})", name="valid_authority"),
        CheckConstraint("length(gateway) BETWEEN 1 AND 64", name="valid_gateway"),
        CheckConstraint(
            "(authority = 'unassigned') = (decided_at IS NULL) "
            "AND (decided_at IS NULL) = (decided_by_membership_id IS NULL) "
            "AND (payment_source_id IS NULL OR authority = 'other_source') "
            "AND (posted_at IS NULL OR authority = 'store') "
            "AND (overlap_confirmed_at IS NULL OR authority = 'store')",
            name="valid_decision",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    connection_id: Mapped[UUID] = mapped_column(Uuid)
    gateway: Mapped[str] = mapped_column(String(64))
    authority: Mapped[str] = mapped_column(String(16), server_default="unassigned")
    payment_source_id: Mapped[UUID | None] = mapped_column(Uuid)
    manual_gateway: Mapped[bool] = mapped_column(Boolean, server_default="false")
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_membership_id: Mapped[UUID | None] = mapped_column(Uuid)
    overlap_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# One verified compliance notification (customers/data_request, customers/redact, shop/redact).
# It keeps no customer field: the store connection, if found, a digest of Shopify's reference,
# the order count and, for a data request, the order IDs until the operator completes it.
# SELECT topic, received_at, orders_count, outcome, completed_at
# FROM public.commerce_privacy_requests
# WHERE received_at >= now() - interval '30 days'
# ORDER BY received_at DESC LIMIT 100;
class CommercePrivacyRequest(Base):
    __tablename__ = "commerce_privacy_requests"
    __table_args__ = (
        ForeignKeyConstraint(
            ["agency_id", "client_id", "connection_id"],
            [
                "connector_connections.agency_id",
                "connector_connections.client_id",
                "connector_connections.id",
            ],
            name="fk_commerce_privacy_requests_connection",
        ),
        UniqueConstraint("provider", "reference_digest", name="uq_commerce_privacy_requests_ref"),
        Index("ix_commerce_privacy_requests_received", "received_at"),
        CheckConstraint(f"provider IN ({_values(PRIVACY_PROVIDERS)})", name="valid_provider"),
        CheckConstraint(f"topic IN ({_values(TOPICS)})", name="valid_topic"),
        CheckConstraint(f"outcome IN ({_values(REQUEST_OUTCOMES)})", name="valid_outcome"),
        CheckConstraint("reference_digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
        CheckConstraint(
            "orders_count >= 0 AND cardinality(order_refs) <= orders_count "
            "AND array_position(order_refs, NULL) IS NULL",
            name="valid_orders",
        ),
        CheckConstraint(
            "(agency_id IS NULL) = (client_id IS NULL) AND (client_id IS NULL) = "
            "(connection_id IS NULL)",
            name="valid_scope",
        ),
        CheckConstraint(
            "(outcome = 'pending') = (completed_at IS NULL) "
            "AND (outcome = 'pending' OR cardinality(order_refs) = 0)",
            name="valid_completion",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    provider: Mapped[str] = mapped_column(String(32))
    topic: Mapped[str] = mapped_column(String(32))
    agency_id: Mapped[UUID | None] = mapped_column(Uuid)
    client_id: Mapped[UUID | None] = mapped_column(Uuid)
    connection_id: Mapped[UUID | None] = mapped_column(Uuid)
    reference_digest: Mapped[str] = mapped_column(String(64))
    orders_count: Mapped[int] = mapped_column(Integer, server_default="0")
    order_refs: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)), server_default=text("'{}'::varchar[]")
    )
    outcome: Mapped[str] = mapped_column(String(16), server_default="pending")
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
