"""Installation probes and continuity handoffs (specification 021-A2, D-122: H-01 and GP-03).

Both tables hold short-lived digests only. A probe proves that one request carrying a one-time
capability reached the collector through an active browser source from a registered Origin; it
writes nothing else. A continuity handoff binds a consented collection subject to an opaque
destination reference (the first destination is the Calendly embed) for five minutes, until the
destination's own authenticated outcome redeems it. Neither table stores a raw capability, token,
reference, subject token, IP address, user agent, page address or form content.
Reference queries below are manual read-only diagnostics for an authorized operator; replace
the synthetic literals before use. Digests are omitted.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

HEX64 = "~ '^[0-9a-f]{64}$'"
CLIENT_FK = (["agency_id", "client_id"], ["client_workspaces.agency_id", "client_workspaces.id"])
PROBE_STATES = ("received", "origin_mismatch")
DESTINATIONS = ("calendly",)
VERSION = "^[0-9]{1,3}[.][0-9]{1,3}[.][0-9]{1,3}$"


# One installation probe of a browser source (H-01): created by an Owner or Admin for one
# registered origin, open for five minutes and consumed by its first request. Ended rows are
# deleted by the lifecycle job (app.services.lifecycle).
# SELECT id, source_id, origin, created_at, expires_at, consumed_at, outcome, reported_version
# FROM public.installation_probes
# WHERE client_id = '00000000-0000-0000-0000-000000000003'::uuid
# ORDER BY created_at DESC LIMIT 20;
class InstallationProbe(Base):
    __tablename__ = "installation_probes"
    __table_args__ = (
        ForeignKeyConstraint(*CLIENT_FK),
        ForeignKeyConstraint(
            ["agency_id", "client_id", "source_id"],
            ["ingestion_sources.agency_id", "ingestion_sources.client_id", "ingestion_sources.id"],
            name="fk_installation_probes_source",
            ondelete="CASCADE",
        ),
        UniqueConstraint("capability_digest", name="uq_installation_probes_capability"),
        Index("ix_installation_probes_source", "source_id", "expires_at"),
        Index("ix_installation_probes_ended", "expires_at"),
        CheckConstraint(f"capability_digest {HEX64}", name="capability_digest"),
        CheckConstraint("protocol_version = 1", name="protocol_version"),
        CheckConstraint("expires_at > created_at", name="window"),
        CheckConstraint("(consumed_at IS NULL) = (outcome IS NULL)", name="consumed_with_outcome"),
        CheckConstraint(
            "outcome IS NULL OR outcome IN ('received', 'origin_mismatch')", name="valid_outcome"
        ),
        CheckConstraint(
            f"reported_version IS NULL OR reported_version ~ '{VERSION}'", name="valid_version"
        ),
        CheckConstraint("origin ~ '^https?://[^/?#@]+$'", name="valid_origin"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    source_id: Mapped[UUID] = mapped_column(Uuid)
    origin: Mapped[str] = mapped_column(String(200))
    capability_digest: Mapped[str] = mapped_column(String(64))
    protocol_version: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(16))
    # Self-reported by the page's tracker; never a server-verified claim.
    reported_version: Mapped[str | None] = mapped_column(String(11))


# One destination-bound continuity handoff (GP-03): a consented subject's opaque reference at
# one destination, open for five minutes (Calendly) or sixty minutes (a form reference that
# Connect issued for Tally, Typeform or Cal.com, 021-A3.0, D-129) and consumed once by the
# destination's authenticated outcome. Withdrawal of attribution and erasure delete the
# subject's rows; ended rows are deleted by the lifecycle job.
# SELECT id, source_id, destination, created_at, expires_at, consumed_at
# FROM public.continuity_handoffs
# WHERE client_id = '00000000-0000-0000-0000-000000000003'::uuid
# ORDER BY created_at DESC LIMIT 20;
class ContinuityHandoff(Base):
    __tablename__ = "continuity_handoffs"
    __table_args__ = (
        ForeignKeyConstraint(*CLIENT_FK),
        ForeignKeyConstraint(
            ["agency_id", "client_id", "source_id"],
            ["ingestion_sources.agency_id", "ingestion_sources.client_id", "ingestion_sources.id"],
            name="fk_continuity_handoffs_source",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["agency_id", "client_id", "collection_subject_id"],
            [
                "collection_subjects.agency_id",
                "collection_subjects.client_id",
                "collection_subjects.id",
            ],
            name="fk_continuity_handoffs_subject",
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "client_id", "destination", "reference_digest", name="uq_continuity_handoffs_reference"
        ),
        Index("ix_continuity_handoffs_subject", "collection_subject_id"),
        Index("ix_continuity_handoffs_ended", "expires_at"),
        CheckConstraint(f"reference_digest {HEX64}", name="reference_digest"),
        CheckConstraint(
            "destination IN ('calendly', 'tally', 'typeform', 'cal_com', 'clickfunnels', "
            "'manychat')",
            name="valid_destination",
        ),
        CheckConstraint("destination_version = 1", name="destination_version"),
        CheckConstraint("expires_at > created_at", name="window"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    source_id: Mapped[UUID] = mapped_column(Uuid)
    collection_subject_id: Mapped[UUID] = mapped_column(Uuid)
    destination: Mapped[str] = mapped_column(String(16))
    destination_version: Mapped[int] = mapped_column(SmallInteger)
    reference_digest: Mapped[str] = mapped_column(String(64))
    # The attribution grant record in force when the handoff was issued.
    consent_receipt_id: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
