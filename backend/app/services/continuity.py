"""Installation probes and continuity handoffs (specification 021-A2, D-122: H-01 and GP-03).

A probe (A2.1) shows that one request carrying a one-time capability reached the collector
through an active browser source from a registered Origin. It never calls collection, consent,
identity, integration, ledger, attribution or conversion writers, and a matching Origin and
receipt do not prove website ownership or a trusted browser: an HTTP client can forge an Origin.

A continuity handoff (A2.2) binds a consented subject to one opaque reference at one destination
for five minutes. The first destination is the Calendly embed: the tracker sends the invitee URI
that Calendly's widget posts to the page, and only Calendly's signed webhook for the same
scheduled event and invitee may redeem it (unit A4.1). A handoff never proves a payment, merges
people, grants consent at the destination or copies a browser session.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import CollectionSubject, IngestionSource
from app.models.continuity import ContinuityHandoff, InstallationProbe
from app.privacy.consent import ConsentState, Purpose
from app.security import digest, new_token, now_utc
from app.services.collection import (
    CollectionError,
    consent_view,
    find_subject,
    live_source,
)
from app.services.tenancy import TenancyService

PROBE_LIFETIME = timedelta(minutes=5)
HANDOFF_LIFETIME = timedelta(minutes=5)
OPEN_PROBES_PER_SOURCE = 5
# Ended rows stay readable for an hour (a lost answer can be read again), then the lifecycle job
# deletes them; run at least every 23 hours, it removes them within 24 hours of their end (H-01).
ENDED_GRACE = timedelta(hours=1)
PROTOCOL_VERSION = 1
DESTINATION_VERSION = 1
CAPABILITY = re.compile(r"^ipc_[A-Za-z0-9_-]{43}$")
# An invitee URI of the Calendly widget's calendly.event_scheduled message or of the
# invitee.created webhook. The documented samples differ only by an "api/v2/" path prefix, so a
# reference is the pair of identifiers, never the whole string (fact sheet section 1).
CALENDLY_INVITEE = re.compile(
    r"^https://api[.]calendly[.]com/(?:api/v2/)?scheduled_events/([A-Za-z0-9-]{1,64})"
    r"/invitees/([A-Za-z0-9-]{1,64})$"
)


def clock() -> datetime:
    return now_utc()


def calendly_reference(uri: object) -> str | None:
    """The canonical reference of a Calendly invitee URI, or None when it is not one."""
    if not isinstance(uri, str) or len(uri) > 300:
        return None
    # fullmatch: a pattern's $ alone would also accept a trailing newline.
    match = CALENDLY_INVITEE.fullmatch(uri)
    if match is None:
        return None
    return f"calendly:v{DESTINATION_VERSION}:{match.group(1)}:{match.group(2)}"


REFERENCES = {"calendly": calendly_reference}


@dataclass(frozen=True)
class ProbeView:
    probe: InstallationProbe
    status: str  # pending, received, origin_mismatch or expired


def _view(probe: InstallationProbe, now: datetime) -> ProbeView:
    if probe.outcome is not None:
        return ProbeView(probe, probe.outcome)
    return ProbeView(probe, "expired" if probe.expires_at <= now else "pending")


class ProbeAdmin(TenancyService):
    """Owner and Admin creation and reading of installation probes (H-01)."""

    def create(
        self, agency_id: UUID, client_id: UUID, source_id: UUID, origin: str
    ) -> tuple[ProbeView, str]:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        source = self.session.scalar(
            select(IngestionSource)
            .where(
                IngestionSource.agency_id == agency_id,
                IngestionSource.client_id == client_id,
                IngestionSource.id == source_id,
                IngestionSource.kind == "browser",
            )
            .with_for_update()
        )
        if source is None:
            raise CollectionError("source_not_found", 404)
        if live_source(self.session, "browser", source_id=source.id) is None:
            raise CollectionError("source_unavailable", 409)
        if origin not in (source.allowed_origins or []):
            raise CollectionError("origin_not_registered", 422)
        now = clock()
        open_probes = self.session.scalar(
            select(func.count())
            .select_from(InstallationProbe)
            .where(
                InstallationProbe.source_id == source.id,
                InstallationProbe.consumed_at.is_(None),
                InstallationProbe.expires_at > now,
            )
        )
        if open_probes >= OPEN_PROBES_PER_SOURCE:
            raise CollectionError("probe_limit", 409)
        capability = "ipc_" + new_token()
        probe = InstallationProbe(
            id=uuid4(),
            agency_id=agency_id,
            client_id=client_id,
            source_id=source.id,
            origin=origin,
            capability_digest=digest(capability),
            protocol_version=PROTOCOL_VERSION,
            created_at=now,
            expires_at=now + PROBE_LIFETIME,
        )
        self.session.add(probe)
        self.session.flush()
        return _view(probe, now), capability

    def read(self, agency_id: UUID, client_id: UUID, probe_id: UUID) -> ProbeView:
        self._manager(agency_id)
        self.get_client(agency_id, client_id)
        probe = self.session.scalar(
            select(InstallationProbe).where(
                InstallationProbe.agency_id == agency_id,
                InstallationProbe.client_id == client_id,
                InstallationProbe.id == probe_id,
            )
        )
        if probe is None:
            raise CollectionError("probe_not_found", 404)
        return _view(probe, clock())


def receive_probe(
    session: Session,
    source: IngestionSource,
    origin: str,
    capability: str,
    reported_version: str | None,
) -> str:
    """Consume a probe of this source; returns received or origin_mismatch, or raises.

    The caller has resolved an active browser source and an Origin on its allowed list. A
    capability of another source is unknown here. Only the receipt and the Origin comparison
    are server observations; the reported version stays self-reported.
    """
    probe = session.scalar(
        select(InstallationProbe)
        .where(
            InstallationProbe.source_id == source.id,
            InstallationProbe.capability_digest == digest(capability),
        )
        .with_for_update()
    )
    if probe is None:
        raise CollectionError("probe_unknown", 404)
    if probe.consumed_at is not None:
        raise CollectionError("probe_used", 409)
    now = clock()
    if probe.expires_at <= now:
        raise CollectionError("probe_expired", 410)
    probe.consumed_at = now
    probe.outcome = "received" if origin == probe.origin else "origin_mismatch"
    probe.reported_version = reported_version
    session.flush()
    return probe.outcome


def issue_continuity(
    session: Session,
    source: IngestionSource,
    *,
    subject_token: str,
    destination: str,
    reference: str,
    now: datetime,
) -> datetime | None:
    """Issue a five-minute handoff for a browser subject with effective attribution consent.

    The caller holds the client privacy lock and has checked the source again; None answers
    every refusal (unknown or server-issued subject, no attribution grant, a malformed or
    already used reference), so the public answer reveals nothing.
    """
    canonical = REFERENCES[destination](reference)
    if canonical is None:
        return None
    subject = find_subject(session, source.client_id, subject_token)
    if subject is None or subject.issuance_channel != "browser":
        return None
    view = consent_view(session, subject, now)
    if view.states[Purpose.ATTRIBUTION] is not ConsentState.GRANTED:
        return None
    reference_digest = digest(canonical)
    if session.scalar(
        select(ContinuityHandoff.id).where(
            ContinuityHandoff.client_id == source.client_id,
            ContinuityHandoff.destination == destination,
            ContinuityHandoff.reference_digest == reference_digest,
        )
    ):
        return None
    expires_at = now + HANDOFF_LIFETIME
    session.add(
        ContinuityHandoff(
            id=uuid4(),
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            collection_subject_id=subject.id,
            destination=destination,
            destination_version=DESTINATION_VERSION,
            reference_digest=reference_digest,
            consent_receipt_id=view.latest[Purpose.ATTRIBUTION].id,
            created_at=now,
            expires_at=expires_at,
        )
    )
    session.flush()
    return expires_at


def redeem_continuity(
    session: Session,
    client_id: UUID,
    destination: str,
    reference: str,
    now: datetime,
) -> CollectionSubject | None:
    """Consume the open handoff of a destination's authenticated outcome; its subject or None.

    The caller has authenticated the destination's outcome (for Calendly, the signed webhook of
    unit A4.1) and holds the client privacy lock, so a withdrawal or an erasure either precedes
    this read (and removed the row) or follows the association. The handoff is consumed only
    when it is open, its source is still live and the subject's attribution grant still holds;
    a consumed, expired or refused reference never associates, and a retry cannot rebind it.
    """
    canonical = REFERENCES[destination](reference)
    if canonical is None:
        return None
    handoff = session.scalar(
        select(ContinuityHandoff)
        .where(
            ContinuityHandoff.client_id == client_id,
            ContinuityHandoff.destination == destination,
            ContinuityHandoff.reference_digest == digest(canonical),
        )
        .with_for_update()
    )
    if handoff is None or handoff.consumed_at is not None or handoff.expires_at <= now:
        return None
    if live_source(session, "browser", source_id=handoff.source_id) is None:
        return None
    subject = session.scalar(
        select(CollectionSubject)
        .where(CollectionSubject.id == handoff.collection_subject_id)
        .with_for_update(key_share=True)
    )
    if subject is None:
        return None
    if consent_view(session, subject, now).states[Purpose.ATTRIBUTION] is not ConsentState.GRANTED:
        return None
    handoff.consumed_at = now
    session.flush()
    return subject


def drop_continuity(session: Session, client_id: UUID, subject_id: UUID) -> int:
    """Delete a subject's handoffs (attribution withdrawal or denial, and erasure)."""
    return session.execute(
        delete(ContinuityHandoff).where(
            ContinuityHandoff.client_id == client_id,
            ContinuityHandoff.collection_subject_id == subject_id,
        )
    ).rowcount
