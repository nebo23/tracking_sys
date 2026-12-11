"""Integration sources, deliveries and bookings (specification 015-D, D-068 E2 to E5, E9, E10).

An integration source belongs to one client: a Cal.com source verifies Cal.com's signature with
the secret the client set in Cal.com, and a signed webhook source verifies the 004 signature with
a secret the platform issued. Both secrets are sealed under the D-025 keyring. Each verified
delivery leaves one row in integration_deliveries (a digest of the body, its receipt time and a
closed outcome), which also makes a repeated delivery a no-op; tracking_lifecycle deletes them
after 30 days. A booking is one chain of provider booking IDs: a reschedule adds an ID to the
chain, and the booking's state is derived from its minimal events, so every delivery order gives
the same result. A booking is never revenue. It references a 004 collection subject only through
identifier evidence with attribution consent (E4); erasing the subject clears the reference. No
table holds a name, email, phone, answer, note, meeting link or token (E3). tracking_lifecycle
deletes bookings 395 days after their last update (E9). Reference queries below are manual
read-only diagnostics for an authorized operator; replace the synthetic literals before use.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

CLIENT_FK = (["agency_id", "client_id"], ["client_workspaces.agency_id", "client_workspaces.id"])
SOURCE_FK = (
    ["agency_id", "client_id", "source_id"],
    [
        "integration_sources.agency_id",
        "integration_sources.client_id",
        "integration_sources.id",
    ],
)
KINDS = (
    "cal_com",
    "signed_webhook",
    "tally",
    "typeform",
    "clickfunnels",
    "calendly",
    "gohighlevel",
    # 021-A5 (0051): a ManyChat flow's External Request, keyed by the source's own key.
    "manychat",
)
# The kinds whose deliveries are bookings (015-D; Calendly from 021-A4.1, 0042; HighLevel
# appointments from 021-A4.2, 0043).
BOOKING_PROVIDERS = ("cal_com", "signed_webhook", "calendly", "gohighlevel")
PUBLIC_KEY = "^isk_[A-Za-z0-9_-]{43}$"
TALLY_FORM = "^[A-Za-z0-9]{3,32}$"
TYPEFORM_FORM = "^[A-Za-z0-9]{1,32}$"
CF_ID = "^[0-9]{1,19}$"
# 021-A4.1: the UUID of the Calendly webhook subscription Connect created.
CALENDLY_RESOURCE = "^[A-Za-z0-9-]{1,64}$"
# 021-A4.2: the HighLevel location (sub-account) a source receives the events of.
GHL_LOCATION = "^[A-Za-z0-9]{1,64}$"
DELIVERY_OUTCOMES = ("applied", "duplicate", "ignored", "invalid")
DELIVERY_REASONS = (
    "unsupported_event",
    "invalid_booking",
    "invalid_deal",
    "merged",
    "subject_unknown",
    "consent_missing",
    "linked",
    "form_mismatch",
    "invalid_submission",
    # 021-A3.0 (D-129): the one-time form reference of a hidden ts_ref field.
    "reference_missing",
    "reference_unknown",
    "reference_used",
    "reference_expired",
    # 021-A4.2 (0043): the read-through of a HighLevel event found no object, read an object of
    # another location or could not read with the location's token; an UNINSTALL turned the
    # source off.
    "object_missing",
    "location_mismatch",
    "read_failed",
    "uninstalled",
)
# W4 (D-138 4.9): the reasons the current paths give a delivery recorded as ignored or invalid,
# which the delivery counts of a source list. The reasons of applied deliveries describe what was
# stored, not a refusal. This adds no database value.
COUNTED_OUTCOMES = ("applied", "ignored", "invalid")
REFUSAL_OUTCOMES = ("ignored", "invalid")
REFUSAL_REASONS = (
    "unsupported_event",
    "invalid_booking",
    "invalid_deal",
    "invalid_submission",
    "form_mismatch",
    "read_failed",
    "object_missing",
    "location_mismatch",
)
# "merged" marks a chain whose events moved into an earlier chain; reads never show it.
BOOKING_STATUSES = ("requested", "scheduled", "cancelled", "rejected", "completed", "merged")
EVENT_KINDS = ("requested", "created", "rescheduled", "cancelled", "rejected", "completed")


def _values(items: tuple[str, ...]) -> str:
    return ", ".join(f"'{item}'" for item in items)


# One client's integration source: its kind, name, status and the public key of its callback URL.
# SELECT id, kind, name, status, created_at FROM public.integration_sources
# WHERE client_id = '00000000-0000-0000-0000-000000000003'::uuid ORDER BY created_at LIMIT 100;
class IntegrationSource(Base):
    __tablename__ = "integration_sources"
    __table_args__ = (
        ForeignKeyConstraint(*CLIENT_FK),
        ForeignKeyConstraint(
            ["agency_id", "created_by_membership_id"],
            ["agency_memberships.agency_id", "agency_memberships.id"],
        ),
        UniqueConstraint("agency_id", "client_id", "id", name="uq_integration_sources_scope"),
        UniqueConstraint("public_key", name="uq_integration_sources_public_key"),
        Index("ix_integration_sources_agency_client", "agency_id", "client_id"),
        CheckConstraint(f"kind IN ({_values(KINDS)})", name="valid_kind"),
        CheckConstraint("status IN ('active', 'disabled')", name="valid_status"),
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="valid_name"),
        CheckConstraint(f"public_key ~ '{PUBLIC_KEY}'", name="valid_public_key"),
        # 021-A3.1 (0038) and 021-A3.2 (0040): a Tally or Typeform source is bound to one form
        # ID; other kinds have none.
        # 021-A4.1 (0042): a Calendly source keeps the UUID of the subscription Connect created,
        # set in the transaction that creates the source.
        # 021-A4.2 (0043): a HighLevel source keeps its connection's location ID; only a Calendly
        # source's value may change afterwards (a trigger, A4.1 review O-1).
        CheckConstraint(
            "(kind = 'calendly' "
            "OR (kind IN ('tally', 'typeform', 'clickfunnels', 'gohighlevel')) "
            "= (provider_ref IS NOT NULL)) "
            f"AND (kind <> 'tally' OR provider_ref ~ '{TALLY_FORM}') "
            f"AND (kind <> 'typeform' OR provider_ref ~ '{TYPEFORM_FORM}') "
            f"AND (kind <> 'clickfunnels' OR provider_ref ~ '{CF_ID}') "
            "AND (kind <> 'calendly' OR provider_ref IS NULL "
            f"OR provider_ref ~ '{CALENDLY_RESOURCE}') "
            f"AND (kind <> 'gohighlevel' OR provider_ref ~ '{GHL_LOCATION}')",
            name="valid_provider_ref",
        ),
        # 021-A3.3 (0041): a ClickFunnels source may name one funnel; no other kind has one.
        CheckConstraint(
            f"provider_scope IS NULL OR (kind = 'clickfunnels' AND provider_scope ~ '{CF_ID}')",
            name="valid_provider_scope",
        ),
        # 021-A3.2 (0040): a Typeform source belongs to the forms connection on whose form Connect
        # registered its webhook; no other kind has a connection.
        ForeignKeyConstraint(
            ["agency_id", "client_id", "connection_id"],
            [
                "connector_connections.agency_id",
                "connector_connections.client_id",
                "connector_connections.id",
            ],
            name="fk_integration_sources_connection",
        ),
        Index(
            "ix_integration_sources_connection",
            "connection_id",
            postgresql_where=text("connection_id IS NOT NULL"),
        ),
        # 021-A4.1 (0042): a Calendly source belongs to the bookings connection on whose user
        # Connect created its subscription, and only one active Calendly source has a connection.
        # 021-A4.2 (0043): a HighLevel source belongs to the CRM connection of its location.
        CheckConstraint(
            "(kind IN ('typeform', 'calendly', 'gohighlevel')) = (connection_id IS NOT NULL)",
            name="valid_connection",
        ),
        Index(
            "uq_integration_sources_calendly_connection",
            "connection_id",
            unique=True,
            postgresql_where=text("kind = 'calendly' AND status = 'active'"),
        ),
        # 021-A4.2 (0043): one app-level URL receives every location's events, so a location has
        # at most one active HighLevel source in the whole platform.
        Index(
            "uq_integration_sources_gohighlevel_location",
            "provider_ref",
            unique=True,
            postgresql_where=text("kind = 'gohighlevel' AND status = 'active'"),
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    public_key: Mapped[str] = mapped_column(String(64))
    provider_ref: Mapped[str | None] = mapped_column(String(64))
    connection_id: Mapped[UUID | None] = mapped_column(Uuid)
    # 021-A3.3: the ClickFunnels funnel a source accepts, when it names one.
    provider_scope: Mapped[str | None] = mapped_column(String(32))
    created_by_membership_id: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# Sealed signing secret versions of one source (kind integration_signing); a replaced version
# stays valid until retires_at, 24 hours later.
class IntegrationSourceSecret(Base):
    __tablename__ = "integration_source_secrets"
    __table_args__ = (
        ForeignKeyConstraint(*SOURCE_FK),
        UniqueConstraint("source_id", "version", name="uq_integration_source_secrets_version"),
        CheckConstraint("version >= 1", name="positive_version"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    source_id: Mapped[UUID] = mapped_column(Uuid)
    version: Mapped[int] = mapped_column(Integer)
    kek_id: Mapped[str] = mapped_column(String(32))
    wrap_nonce: Mapped[bytes] = mapped_column(LargeBinary)
    wrapped_dek: Mapped[bytes] = mapped_column(LargeBinary)
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    retires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# One verified delivery of one source: a SHA-256 of the body (unique per source, which makes a
# redelivery a no-op), the receipt time and a closed outcome and reason. Deleted after 30 days.
# SELECT received_at, outcome, reason FROM public.integration_deliveries
# WHERE source_id = '00000000-0000-0000-0000-000000000009'::uuid
# ORDER BY received_at DESC LIMIT 100;
class IntegrationDelivery(Base):
    __tablename__ = "integration_deliveries"
    __table_args__ = (
        ForeignKeyConstraint(*SOURCE_FK),
        UniqueConstraint("source_id", "delivery_digest", name="uq_integration_deliveries_digest"),
        Index("ix_integration_deliveries_received_at", "received_at"),
        CheckConstraint(f"outcome IN ({_values(DELIVERY_OUTCOMES)})", name="valid_outcome"),
        CheckConstraint(
            f"reason IS NULL OR reason IN ({_values(DELIVERY_REASONS)})", name="valid_reason"
        ),
        CheckConstraint("delivery_digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
        CheckConstraint(
            "signature_basis IS NULL OR signature_basis IN ('raw', 'canonical')",
            name="valid_signature_basis",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    source_id: Mapped[UUID] = mapped_column(Uuid)
    delivery_digest: Mapped[str] = mapped_column(String(64))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(32))
    # 021-A3.1 (WA-1): which form of a Tally body matched its signature.
    signature_basis: Mapped[str | None] = mapped_column(String(16))


# One referral of a ManyChat source (021-A5, D-138 (3), D-143): a keyed digest of the flow's
# event_key, unique per source, which makes every repeat of that key a duplicate for as long
# as the row is kept, the receipt time and only the flow, campaign, content and ad ID that the
# flow sent. No subscriber, contact, message or token, and never a person (D-068). Deleted
# 395 days after receipt (WA-12).
# SELECT received_at, flow, campaign, content, ad_id FROM public.manychat_referrals
# WHERE client_id = '00000000-0000-0000-0000-000000000003'::uuid
# ORDER BY received_at DESC LIMIT 100;
class ManychatReferral(Base):
    __tablename__ = "manychat_referrals"
    __table_args__ = (
        ForeignKeyConstraint(*SOURCE_FK),
        UniqueConstraint("source_id", "event_digest", name="uq_manychat_referrals_event"),
        Index("ix_manychat_referrals_client_received", "client_id", "received_at"),
        Index("ix_manychat_referrals_received_at", "received_at"),
        CheckConstraint("event_digest ~ '^[0-9a-f]{64}$'", name="valid_digest"),
        CheckConstraint(
            "(flow IS NULL OR length(flow) BETWEEN 1 AND 100) "
            "AND (campaign IS NULL OR length(campaign) BETWEEN 1 AND 100) "
            "AND (content IS NULL OR length(content) BETWEEN 1 AND 100)",
            name="valid_labels",
        ),
        CheckConstraint("ad_id IS NULL OR ad_id ~ '^[1-9][0-9]{0,31}$'", name="valid_ad_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    source_id: Mapped[UUID] = mapped_column(Uuid)
    event_digest: Mapped[str] = mapped_column(String(64))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    flow: Mapped[str | None] = mapped_column(String(100))
    campaign: Mapped[str | None] = mapped_column(String(100))
    content: Mapped[str | None] = mapped_column(String(100))
    ad_id: Mapped[str | None] = mapped_column(String(32))


# One booking chain of one source of one client, with the state derived from its events. The
# provider's booking IDs are scoped to the source that delivered them (review finding R006).
# SELECT id, provider, status, start_at, reschedule_count, subject_id IS NOT NULL AS linked
# FROM public.bookings WHERE client_id = '00000000-0000-0000-0000-000000000003'::uuid
# ORDER BY updated_at DESC LIMIT 100;
class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        ForeignKeyConstraint(*CLIENT_FK),
        ForeignKeyConstraint(*SOURCE_FK),
        UniqueConstraint("agency_id", "client_id", "id", name="uq_bookings_scope"),
        Index("ix_bookings_client_updated", "client_id", "updated_at"),
        CheckConstraint(f"provider IN ({_values(BOOKING_PROVIDERS)})", name="valid_provider"),
        CheckConstraint(f"status IN ({_values(BOOKING_STATUSES)})", name="valid_status"),
        CheckConstraint("reschedule_count >= 0", name="valid_reschedules"),
        CheckConstraint("(subject_id IS NULL) = (linked_at IS NULL)", name="valid_link"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    source_id: Mapped[UUID] = mapped_column(Uuid)
    provider: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    event_type_ref: Mapped[str | None] = mapped_column(String(128))
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reschedule_count: Mapped[int] = mapped_column(Integer, server_default="0")
    subject_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("collection_subjects.id", ondelete="SET NULL")
    )
    linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# One minimal event of one booking chain: its kind, the provider booking ID it concerns, the
# previous ID of a reschedule, its occurrence time and the schedule it carried.
class BookingEvent(Base):
    __tablename__ = "booking_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["agency_id", "client_id", "booking_id"],
            ["bookings.agency_id", "bookings.client_id", "bookings.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(*SOURCE_FK),
        UniqueConstraint(
            "booking_id", "kind", "ref", "occurred_at", name="uq_booking_events_event"
        ),
        Index("ix_booking_events_source_ref", "source_id", "ref"),
        Index("ix_booking_events_source_previous", "source_id", "previous_ref"),
        CheckConstraint(f"kind IN ({_values(EVENT_KINDS)})", name="valid_kind"),
        CheckConstraint(f"provider IN ({_values(BOOKING_PROVIDERS)})", name="valid_provider"),
        CheckConstraint(
            "(kind = 'rescheduled') = (previous_ref IS NOT NULL) "
            "AND (previous_ref IS NULL OR previous_ref <> ref)",
            name="valid_reschedule",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    booking_id: Mapped[UUID] = mapped_column(Uuid)
    source_id: Mapped[UUID] = mapped_column(Uuid)
    provider: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(16))
    ref: Mapped[str] = mapped_column(String(128))
    previous_ref: Mapped[str | None] = mapped_column(String(128))
    event_type_ref: Mapped[str | None] = mapped_column(String(128))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
