"""HighLevel CRM sources (specification 021-A4.2, D-122 WA-5, D-133 (1)).

An Owner or Admin connects a HighLevel sub-account (a location) through the connector runtime (a
CRM connection that reads no stream) and adds a HighLevel source for it. HighLevel configures one
webhook URL per app, so every location that installed the owner's app delivers to one app-level
route; an event reaches the location's one active source in Connect (a partial unique index), and
no other client. An event for a location without an active source is answered and nothing is
stored, so HighLevel does not retry it.

HighLevel's opportunity and appointment events carry no change time and no ID, so an old event
sent again could otherwise move a deal back. Each signed event is therefore a signal (D-133 (1)):
Connect reads the current opportunity or appointment with the location's own token and records
that state at the moment the read started, and a read never replaces the state of a later read.
A temporary provider failure answers 503, so HighLevel sends the event again.
- An opportunity is a CRM deal (015-D): its pipeline ID, and as its stage its won, lost or
  abandoned status, or its pipeline stage ID while it is open, so an Owner's or Admin's won-stage
  rule applies; the monetary value is never stored (no currency) and a deal is never revenue.
- An appointment is a booking (015-D): new, confirmed and noshow are scheduled, cancelled and
  invalid are cancelled, showed is completed, and an appointment that no longer exists is
  cancelled. No visitor is linked: HighLevel offers no handoff and the contact is never read.
- An UNINSTALL turns the location's source off and asks for a reconnect of its connection.
No contact, name, note, address, assigned user or amount is read into Connect, and the access
token is read and refreshed in a transaction of its own (app.services.typeform_forms).
"""

import base64
import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal, cast

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy import Engine, exists, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.connectors import gohighlevel, synthetic_gohighlevel
from app.connectors.contracts import ConnectorProvider, ErrorKind, ProviderError
from app.connectors.gohighlevel import CrmApi, identifier
from app.integrations.bookings import Event
from app.models import (
    Agency,
    BookingEvent,
    ClientWorkspace,
    ConnectorConnection,
    CrmDeal,
    IntegrationSource,
)
from app.models.connectors import CRM_PROVIDERS
from app.privacy.token_secrets import LocalKeyring
from app.services.collection import lock_client, require_token_keys
from app.services.integrations import (
    IntegrationError,
    Unverifiable,
    _apply_booking,
    _record,
    deal_key,
    gohighlevel_live,
    locked_deal,
    parse_object,
    tally_canonical,
)
from app.services.typeform_forms import connection_token

SIGNATURE = re.compile(r"[A-Za-z0-9+/]{86}==")
OPPORTUNITY_EVENTS = frozenset(
    {"OpportunityCreate", "OpportunityStageUpdate", "OpportunityStatusUpdate"}
)
# HighLevel's Update and Delete examples still say AppointmentCreate; the read decides.
APPOINTMENT_EVENTS = frozenset({"AppointmentCreate", "AppointmentUpdate", "AppointmentDelete"})
TERMINAL = frozenset({"won", "lost", "abandoned"})
# The 015-D booking event of each appointmentStatus; the store has no no-show status, so a no-show
# keeps the booking scheduled.
APPOINTMENT_KINDS = {
    "new": "created",
    "confirmed": "created",
    "noshow": "created",
    "cancelled": "cancelled",
    "invalid": "cancelled",
    "showed": "completed",
}
Outcome = Literal["applied", "ignored", "invalid", "unrouted"]


@dataclass(frozen=True)
class Signal:
    kind: Literal["opportunity", "appointment", "uninstall", "other"]
    location: str | None
    object_id: str | None


# The keys a delivery may be signed with today: HighLevel's published key while the live
# connector may receive, and the stand-in's key while the synthetic providers are configured.
# Each key names the provider whose connections it may reach.
def signing_keys(settings: Settings, today: date) -> list[tuple[str, Ed25519PublicKey]]:
    keys: list[tuple[str, Ed25519PublicKey]] = []
    if gohighlevel_live(settings, today):
        keys.append(("gohighlevel", gohighlevel.public_key()))
    if settings.connector_synthetic_state is not None:
        keys.append(("synthetic_gohighlevel", synthetic_gohighlevel.public_key()))
    return keys


# X-GHL-Signature is the base64 Ed25519 signature of the body. HighLevel's guide does not say
# whether the raw body or a re-serialization is signed and its example verifies
# JSON.stringify(req.body), so the raw body is tried first and that re-serialization second
# (as for Tally, WA-1). The answer names the provider of the key that verified it and the basis.
def verify_gohighlevel(
    body: bytes, header: str | None, keys: list[tuple[str, Ed25519PublicKey]]
) -> tuple[Mapping[str, Any], str, str]:
    if header is None or not SIGNATURE.fullmatch(header):
        raise Unverifiable("missing_signature")
    signature = base64.b64decode(header)
    payload = parse_object(body)
    for basis in ("raw", "canonical"):
        signed = body if basis == "raw" else tally_canonical(body)
        for provider, key in keys:
            try:
                key.verify(signature, signed)
            except InvalidSignature:
                continue
            return payload, provider, basis
    raise Unverifiable("invalid_signature")


def signal_of(payload: Mapping[str, Any]) -> Signal:
    kind, location = payload.get("type"), identifier(payload.get("locationId"))
    if kind in OPPORTUNITY_EVENTS:
        return Signal("opportunity", location, identifier(payload.get("id")))
    if kind in APPOINTMENT_EVENTS:
        item = payload.get("appointment")
        found = identifier(item.get("id")) if isinstance(item, Mapping) else None
        return Signal("appointment", location, found)
    if kind == "UNINSTALL":
        return Signal("uninstall", location, None)
    return Signal("other", location, None)


# The active HighLevel source of a location, of an active client and agency, whose connection is
# of the provider whose key verified the delivery; None when the location has none.
def route(session: Session, location: str, provider: str) -> IntegrationSource | None:
    return session.scalar(
        select(IntegrationSource)
        .join(
            ClientWorkspace,
            (ClientWorkspace.agency_id == IntegrationSource.agency_id)
            & (ClientWorkspace.id == IntegrationSource.client_id),
        )
        .join(Agency, Agency.id == IntegrationSource.agency_id)
        .join(
            ConnectorConnection,
            (ConnectorConnection.agency_id == IntegrationSource.agency_id)
            & (ConnectorConnection.client_id == IntegrationSource.client_id)
            & (ConnectorConnection.id == IntegrationSource.connection_id),
        )
        .where(
            IntegrationSource.kind == "gohighlevel",
            IntegrationSource.provider_ref == location,
            IntegrationSource.status == "active",
            ClientWorkspace.status == "active",
            Agency.status == "active",
            ConnectorConnection.provider == provider,
        )
        .execution_options(populate_existing=True)
    )


# A delivery row per signal: the body together with the moment its read started, so a repeated
# event reads the current state again instead of being dropped as a duplicate.
def delivery_digest(body: bytes, ticket: datetime) -> str:
    return hashlib.sha256(
        b"gohighlevel:v1:" + ticket.isoformat().encode() + b"\n" + body
    ).hexdigest()


def _clock(session: Session) -> datetime:
    return session.scalar(select(func.clock_timestamp()))


class ReadFailed(Exception):
    """The location's token could not read the object; the event is recorded as read_failed."""


# Read one object with the source's connection, in transactions of their own. A temporary
# failure answers 503 (HighLevel retries); a refused or lost authorization is ReadFailed (an
# authorization that can no longer be refreshed is marked for a reconnect by connection_token).
def _read(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    source: IntegrationSource,
    signal: Signal,
    now: datetime,
) -> object | None:
    assert source.connection_id is not None and signal.object_id is not None
    try:
        provider, token = connection_token(
            engine,
            settings,
            registry,
            source.agency_id,
            source.client_id,
            source.connection_id,
            now,
            providers=CRM_PROVIDERS,
        )
    except IntegrationError as error:
        if error.status == 503:
            raise
        raise ReadFailed() from None
    api = cast(CrmApi, provider)
    try:
        if signal.kind == "opportunity":
            return api.opportunity(token, signal.object_id)
        return api.appointment(token, signal.object_id)
    except ProviderError as error:
        if error.kind in (ErrorKind.RETRYABLE, ErrorKind.RATE_LIMITED):
            raise IntegrationError("provider_unavailable", 503) from None
        raise ReadFailed() from None


# Record the read opportunity as the source's deal: the state of a later read is never replaced
# by the state of an earlier one (stage_at is the moment the read started). The deal is kept by the
# keyed digest of the opportunity ID (W4, D-138 4.9), as the signed webhook keeps its deals.
def _apply_deal(
    session: Session,
    keyring: LocalKeyring,
    source: IntegrationSource,
    found: gohighlevel.Opportunity,
    ticket: datetime,
    received: datetime,
) -> None:
    stage = found.status if found.status in TERMINAL else found.stage_id
    key = deal_key(session, keyring, source, found.opportunity_id)
    deal = locked_deal(session, source, key, found.opportunity_id)
    if deal is None:
        deal = CrmDeal(
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            deal_key=key,
            first_received_at=received,
        )
        session.add(deal)
    elif deal.stage_at >= ticket:
        return
    if deal.stage is not None and deal.stage != stage:
        deal.previous_stage = deal.stage
    deal.pipeline, deal.stage, deal.stage_at = found.pipeline_id, stage, ticket
    deal.updated_at = received
    session.flush()


def _known_booking(session: Session, source: IntegrationSource, ref: str) -> bool:
    return bool(
        session.scalar(
            select(exists().where(BookingEvent.source_id == source.id, BookingEvent.ref == ref))
        )
    )


# Turn the location's source off and ask for a reconnect of its connection (UNINSTALL).
def _uninstall(session: Session, source: IntegrationSource, received: datetime) -> None:
    from app.services.connectors import _locked_connection, _mark_reconnect_required

    source.status, source.updated_at = "disabled", received
    if source.connection_id is not None:
        connection = _locked_connection(session, source.connection_id)
        if connection is not None:
            _mark_reconnect_required(
                session, connection, connection.generation, "provider_revoked", received
            )


# Record one verified HighLevel event. Answers how it was recorded, or "unrouted" when the
# event's location has no active source of the verifying provider (nothing is stored).
def receive_gohighlevel(
    session: Session,
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    payload: Mapping[str, Any],
    provider: str,
    basis: str,
    body: bytes,
    now: datetime,
) -> Outcome:
    signal = signal_of(payload)
    routed = route(session, signal.location, provider) if signal.location else None
    if routed is None:
        return "unrouted"
    source = routed
    ticket = _clock(session)
    digest = delivery_digest(body, ticket)

    def record(outcome: Outcome, reason: str | None) -> Outcome:
        received = lock_client(session, source.client_id)
        _record(session, source, digest, received, outcome, reason, basis)
        return outcome

    if signal.kind == "other":
        return record("ignored", "unsupported_event")
    if signal.kind == "uninstall":
        received = lock_client(session, source.client_id)
        _uninstall(session, source, received)
        _record(session, source, digest, received, "applied", "uninstalled", basis)
        return "applied"
    unreadable = "invalid_deal" if signal.kind == "opportunity" else "invalid_booking"
    if signal.object_id is None:
        return record("invalid", unreadable)
    try:
        found = _read(engine, settings, registry, source, signal, now)
    except ReadFailed:
        return record("ignored", "read_failed")
    if signal.kind == "opportunity":
        opportunity = cast(gohighlevel.Opportunity | None, found)
        if opportunity is None:
            return record("ignored", "object_missing")
        if opportunity.location_id not in (None, source.provider_ref):
            return record("invalid", "location_mismatch")
        if opportunity.status not in gohighlevel.OPPORTUNITY_STATUSES:
            return record("invalid", unreadable)
        keyring = require_token_keys(settings)
        received = lock_client(session, source.client_id)
        _apply_deal(session, keyring, source, opportunity, ticket, received)
        _record(session, source, digest, received, "applied", None, basis)
        return "applied"
    appointment = cast(gohighlevel.Appointment | None, found)
    received = lock_client(session, source.client_id)
    if appointment is None:
        # A deleted appointment cancels its booking; one never seen before stores nothing.
        if not _known_booking(session, source, signal.object_id):
            _record(session, source, digest, received, "ignored", "object_missing", basis)
            return "ignored"
        event = Event("cancelled", signal.object_id, None, None, ticket, None, None)
    else:
        if appointment.location_id not in (None, source.provider_ref):
            _record(session, source, digest, received, "invalid", "location_mismatch", basis)
            return "invalid"
        if appointment.status not in APPOINTMENT_KINDS:
            _record(session, source, digest, received, "invalid", unreadable, basis)
            return "invalid"
        event = Event(
            APPOINTMENT_KINDS[appointment.status],
            appointment.appointment_id,
            None,
            appointment.calendar_id,
            ticket,
            appointment.start_at,
            appointment.end_at,
        )
    reason = _apply_booking(session, source, event, received)
    _record(session, source, digest, received, "applied", reason, basis)
    return "applied"
