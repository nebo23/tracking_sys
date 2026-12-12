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

A form reference (021-A3.0, D-129) is the same row with a reference that Connect issues instead
of one the destination supplies: the tracker asks for a one-time `tsr_` value for Tally, Typeform
or Cal.com, the page places only that value in the tool's hidden field `ts_ref`, and the tool's
signed webhook redeems it once within sixty minutes while attribution consent still holds. The
visitor's subject token never leaves the tracker's request bodies, so it never reaches an address.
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


# Form references (021-A3.0, D-129): Connect issues the value, the tool's hidden field carries it.
# 021-A5: a ManyChat flow carries the reference in its External Request's ts_ref.
FORM_DESTINATIONS = ("tally", "typeform", "cal_com", "clickfunnels", "manychat")
REFERENCE_FIELD = "ts_ref"
REFERENCE_LIFETIME = timedelta(minutes=60)
# Open references per subject and destination; issuing one more deletes the oldest open one.
OPEN_REFERENCES = 10
FORM_REFERENCE = re.compile(r"^tsr_[A-Za-z0-9_-]{43}$")


def form_reference(value: object) -> str | None:
    """The issued reference itself when the value has its exact form, otherwise None."""
    if not isinstance(value, str) or FORM_REFERENCE.fullmatch(value) is None:
        return None
    return value


REFERENCES = {"calendly": calendly_reference} | dict.fromkeys(FORM_DESTINATIONS, form_reference)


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
    already used reference), so the public answer reveals nothing. A form destination's
    reference is issued by Connect (issue_reference), never chosen by the page.
    """
    if destination in FORM_DESTINATIONS:
        return None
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


def issue_reference(
    session: Session,
    source: IngestionSource,
    *,
    subject_token: str,
    destination: str,
    now: datetime,
) -> tuple[str, datetime] | None:
    """Issue a one-time form reference for a browser subject with effective attribution consent.

    The caller holds the client privacy lock and has checked the source again; None answers
    every refusal (unknown or server-issued subject, no attribution grant), so the public answer
    reveals nothing. The raw reference is returned once and only its digest is stored. When the
    subject already holds OPEN_REFERENCES open references for the destination, the oldest one is
    deleted, so a visitor who opens many pages keeps the newest references usable.
    """
    if destination not in FORM_DESTINATIONS:
        return None
    subject = find_subject(session, source.client_id, subject_token)
    if subject is None or subject.issuance_channel != "browser":
        return None
    view = consent_view(session, subject, now)
    if view.states[Purpose.ATTRIBUTION] is not ConsentState.GRANTED:
        return None
    open_ids = session.scalars(
        select(ContinuityHandoff.id)
        .where(
            ContinuityHandoff.client_id == source.client_id,
            ContinuityHandoff.collection_subject_id == subject.id,
            ContinuityHandoff.destination == destination,
            ContinuityHandoff.consumed_at.is_(None),
            ContinuityHandoff.expires_at > now,
        )
        .order_by(ContinuityHandoff.created_at.desc(), ContinuityHandoff.id.desc())
    ).all()
    stale = open_ids[OPEN_REFERENCES - 1 :]
    if stale:
        session.execute(delete(ContinuityHandoff).where(ContinuityHandoff.id.in_(stale)))
    reference = "tsr_" + new_token()
    expires_at = now + REFERENCE_LIFETIME
    session.add(
        ContinuityHandoff(
            id=uuid4(),
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            collection_subject_id=subject.id,
            destination=destination,
            destination_version=DESTINATION_VERSION,
            reference_digest=digest(reference),
            consent_receipt_id=view.latest[Purpose.ATTRIBUTION].id,
            created_at=now,
            expires_at=expires_at,
        )
    )
    session.flush()
    return reference, expires_at


@dataclass(frozen=True)
class Redemption:
    """A redeemed handoff's subject, or the reason none was associated.

    reason: linked, reference_unknown (never issued here, issued for another client or
    destination, deleted by withdrawal or erasure, its source no longer live), reference_used,
    reference_expired or consent_missing (the attribution grant no longer holds).
    """

    subject: CollectionSubject | None
    reason: str


def redeem(
    session: Session,
    client_id: UUID,
    destination: str,
    reference: str,
    now: datetime,
) -> Redemption:
    """Consume the open handoff of a destination's authenticated outcome.

    The caller has authenticated the destination's outcome (the signed webhook of Calendly,
    Tally, Typeform or Cal.com) and holds the client privacy lock, so a withdrawal or an erasure
    either precedes this read (and removed the row) or follows the association. The handoff is
    consumed only when it is open, its source is still live and the subject's attribution grant
    still holds; a consumed, expired or refused reference never associates, and a retry cannot
    rebind it. A refused grant leaves the handoff open, as A2 does.
    """
    canonical = REFERENCES[destination](reference)
    if canonical is None:
        return Redemption(None, "reference_unknown")
    handoff = session.scalar(
        select(ContinuityHandoff)
        .where(
            ContinuityHandoff.client_id == client_id,
            ContinuityHandoff.destination == destination,
            ContinuityHandoff.reference_digest == digest(canonical),
        )
        .with_for_update()
    )
    if handoff is None:
        return Redemption(None, "reference_unknown")
    if handoff.consumed_at is not None:
        return Redemption(None, "reference_used")
    if handoff.expires_at <= now:
        return Redemption(None, "reference_expired")
    if live_source(session, "browser", source_id=handoff.source_id) is None:
        return Redemption(None, "reference_unknown")
    subject = session.scalar(
        select(CollectionSubject)
        .where(CollectionSubject.id == handoff.collection_subject_id)
        .with_for_update(key_share=True)
    )
    if subject is None:
        return Redemption(None, "reference_unknown")
    if consent_view(session, subject, now).states[Purpose.ATTRIBUTION] is not ConsentState.GRANTED:
        return Redemption(None, "consent_missing")
    handoff.consumed_at = now
    session.flush()
    return Redemption(subject, "linked")


def redeem_continuity(
    session: Session,
    client_id: UUID,
    destination: str,
    reference: str,
    now: datetime,
) -> CollectionSubject | None:
    """The subject of a redeemed handoff, or None (redeem without its reason)."""
    return redeem(session, client_id, destination, reference, now).subject


def drop_continuity(session: Session, client_id: UUID, subject_id: UUID) -> int:
    """Delete a subject's handoffs (attribution withdrawal or denial, and erasure)."""
    return session.execute(
        delete(ContinuityHandoff).where(
            ContinuityHandoff.client_id == client_id,
            ContinuityHandoff.collection_subject_id == subject_id,
        )
    ).rowcount
