"""Integration sources and booking intake (specification 015-D, D-068 E2 to E5, E9 to E11).

Owner and Admin sessions create, list, rename, disable or re-activate a client's integration
sources and replace their signing secret, each audited in the caller's transaction. A Cal.com
source takes the secret the client set in Cal.com; a signed webhook source receives a secret
issued once by the platform. Secrets are sealed under the D-025 keyring and never returned again.

A verified delivery is recorded under the client's 004 privacy lock, because a booking may be
linked to a collection subject (E4): the lock orders the link with erasure and consent changes.
A link is effective only while the subject's attribution consent is granted (review finding
R003): app.services.collection.record_consent detaches the subject's bookings when that consent
is withdrawn or denied, or granted again after a lapse, and every read below counts a stored
link only while the consent is granted now, which also covers an expiry. The delivery's digest
makes a repeated delivery a no-op, and a booking's state is derived from its minimal events, so
any delivery order gives the same result. Nothing here writes revenue evidence. Nothing here
calls a provider.
"""

import base64
import binascii
import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4, uuid5

from sqlalchemy import (
    ColumnElement,
    Select,
    String,
    and_,
    any_,
    bindparam,
    func,
    or_,
    select,
    true,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY, distinct_on, insert
from sqlalchemy.orm import Session

from app.advertising.currencies import decimal_text
from app.collection.contract import Rejected, verify_webhook
from app.config import Settings
from app.integrations.bookings import (
    FORM_REFERENCE,
    REFERENCE_FIELD,
    Event,
    Invalid,
    Unsupported,
    derive_state,
    parse_calcom,
    parse_calendly,
)
from app.integrations.bookings import parse_contract as parse_booking_contract
from app.integrations.deals import parse_deal
from app.models import (
    Agency,
    Booking,
    BookingEvent,
    ClientWorkspace,
    CollectionSubject,
    ConnectorConnection,
    CrmDeal,
    CrmStageRule,
    IntegrationDelivery,
    IntegrationSource,
    IntegrationSourceSecret,
    StoredConsentRecord,
)
from app.models.integrations import COUNTED_OUTCOMES, REFUSAL_OUTCOMES, REFUSAL_REASONS
from app.privacy.consent import ConsentState, Purpose
from app.privacy.deletion import keyed_identifier
from app.privacy.providers import feature_allowed, rule
from app.privacy.token_secrets import LocalKeyring, SealedSecret, SecretContext, open_secret, seal
from app.security import new_token
from app.services.collection import consent_view, find_subject, lock_client, require_token_keys
from app.services.identity import matching_key
from app.services.revenue import client_ledger
from app.services.tenancy import AccessDenied, TenancyService

SECRET_OVERLAP = timedelta(hours=24)
CLIENT_SECRET = re.compile(r"[!-~]{16,256}")
PUBLIC_KEY = re.compile(r"isk_[A-Za-z0-9_-]{43}")
CALCOM_SIGNATURE = re.compile(r"(?:sha256=)?([0-9a-fA-F]{64})")
CALLBACKS = {
    "cal_com": "/integrations/cal-com/{key}",
    "signed_webhook": "/integrations/webhook/{key}",
    "tally": "/integrations/tally/{key}",
    "typeform": "/integrations/typeform/{key}",
    "clickfunnels": "/integrations/clickfunnels/{key}",
    "calendly": "/integrations/calendly/{key}",
    # 021-A4.2: HighLevel configures one webhook URL per app, so every HighLevel source shares
    # this app-level route; an event reaches a source by its locationId.
    "gohighlevel": "/integrations/gohighlevel/webhook",
    # 021-A5: a ManyChat flow's External Request, with the source's key in X-Connect-Key.
    "manychat": "/integrations/manychat/{key}",
}
Kind = Literal[
    "cal_com",
    "signed_webhook",
    "tally",
    "typeform",
    "clickfunnels",
    "calendly",
    "gohighlevel",
    "manychat",
]
# 021-A4.2: the kinds that belong to an intake connection of the connector runtime.
CONNECTED_KINDS = frozenset({"typeform", "calendly", "gohighlevel"})


class IntegrationError(Exception):
    """An integration failure with a fixed public code; it never carries a secret or payload."""

    def __init__(self, code: str, status: int) -> None:
        self.code, self.status = code, status
        super().__init__(code)


class Unverifiable(ValueError):
    """The delivery cannot be verified; the route answers 401 and stores nothing."""


# Whether a source kind may be used today (E11): its setting is on and, for Cal.com, the
# calcom.webhooks rule is current. The signed webhook contract is the project's own, with no
# provider terms, so its setting alone decides.
def kind_allowed(settings: Settings, kind: str, today: date) -> bool:
    if kind == "cal_com":
        return (
            settings.integrations_calcom_enabled
            and feature_allowed(rule("calcom.webhooks"), today).allowed
        )
    if kind == "signed_webhook":
        return settings.integrations_webhook_enabled
    if kind == "tally":
        return (
            settings.integrations_tally_enabled
            and feature_allowed(rule("tally.webhooks"), today).allowed
        )
    # 021-A3.2: Typeform sources come from a forms connection, live (its switch and rule) or the
    # synthetic stand-in of development and tests.
    # 021-A3.3: ClickFunnels opt-ins, signed with the endpoint's secret; nothing calls
    # ClickFunnels.
    if kind == "clickfunnels":
        return (
            settings.integrations_clickfunnels_enabled
            and feature_allowed(rule("clickfunnels.webhooks"), today).allowed
        )
    # 021-A4.1: Calendly sources come from a bookings connection, live or the stand-in.
    if kind == "calendly":
        return settings.connector_synthetic_state is not None or (
            settings.connector_calendly_enabled
            and feature_allowed(rule("calendly.webhooks"), today).allowed
        )
    if kind == "typeform":
        return settings.connector_synthetic_state is not None or (
            settings.connector_typeform_enabled
            and feature_allowed(rule("typeform.webhooks"), today).allowed
        )
    # 021-A4.2: HighLevel sources come from a CRM connection, live or the stand-in.
    if kind == "gohighlevel":
        return settings.connector_synthetic_state is not None or gohighlevel_live(settings, today)
    # 021-A5: ManyChat External Requests, keyed by a key Connect issues; nothing calls
    # ManyChat. The rule stays stale until ManyChat's article is read (fact sheet section 2),
    # and the synthetic stand-in does not open it.
    if kind == "manychat":
        return (
            settings.integrations_manychat_enabled
            and feature_allowed(rule("manychat.external_request"), today).allowed
        )
    return False


# Whether the live HighLevel connector may receive today: its switch and its webhook rule.
def gohighlevel_live(settings: Settings, today: date) -> bool:
    return (
        settings.connector_gohighlevel_enabled
        and feature_allowed(rule("gohighlevel.webhooks"), today).allowed
    )


def require_kind(settings: Settings, kind: str, today: date) -> None:
    if not kind_allowed(settings, kind, today):
        raise IntegrationError("integration_unavailable", 503)


def callback_path(source: IntegrationSource) -> str:
    return CALLBACKS[source.kind].format(key=source.public_key)


def _context(source: IntegrationSource, secret_id: UUID, version: int) -> SecretContext:
    return SecretContext(
        source.agency_id, source.client_id, source.id, secret_id, "integration_signing", version
    )


def _store_secret(
    session: Session, keyring: LocalKeyring, source: IntegrationSource, raw: str, version: int
) -> None:
    secret_id = uuid4()
    sealed = seal(keyring, raw, _context(source, secret_id, version))
    session.add(
        IntegrationSourceSecret(
            id=secret_id,
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            version=version,
            kek_id=sealed.kek_id,
            wrap_nonce=sealed.wrap_nonce,
            wrapped_dek=sealed.wrapped_dek,
            nonce=sealed.nonce,
            ciphertext=sealed.ciphertext,
        )
    )


def _client_secret(kind: str, value: str | None) -> str | None:
    if kind in {"cal_com", "tally", "clickfunnels"}:
        if not isinstance(value, str) or not CLIENT_SECRET.fullmatch(value):
            raise ValueError("A signing secret must be 16-256 printable characters, no spaces.")
        return value
    if value is not None:
        raise ValueError("This source receives a secret issued by the platform.")
    return None


# The secret Connect issues for a source that takes none from the client: a ManyChat source's
# key (021-A5), sent by the flow in X-Connect-Key, or a signing secret otherwise.
def _issued_secret(kind: str) -> str:
    return ("mck_" if kind == "manychat" else "whsec_") + new_token()


# Owner/Admin administration of integration sources (E10); audited in the caller's transaction.
# W4 (D-138 4.9): the deliveries of one source in the last DELIVERY_DAYS, the retention of
# integration_deliveries. Only verified deliveries leave a row, and a repeat leaves none.
DELIVERY_DAYS = 30


@dataclass(frozen=True)
class SourceDeliveryCounts:
    # Every outcome of COUNTED_OUTCOMES with its count, 0 included.
    counts: dict[str, int]
    # (outcome, reason, count) for every refusal with a reason of REFUSAL_REASONS, sorted.
    reasons: tuple[tuple[str, str, int], ...]


class IntegrationAdmin(TenancyService):
    def __init__(self, session: Session, actor_user_id: UUID, settings: Settings) -> None:
        super().__init__(session, actor_user_id)
        self.settings = settings
        self.registered_secret: str | None = None

    def _now(self) -> datetime:
        return self.session.scalar(select(func.clock_timestamp()))

    def _source(self, agency_id: UUID, client_id: UUID, source_id: UUID) -> IntegrationSource:
        item = self.session.scalar(
            select(IntegrationSource)
            .where(
                IntegrationSource.agency_id == agency_id,
                IntegrationSource.client_id == client_id,
                IntegrationSource.id == source_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if item is None:
            raise AccessDenied()
        return item

    # Create a source; a signed webhook source returns its issued secret once.
    def create(
        self,
        agency_id: UUID,
        client_id: UUID,
        *,
        kind: str,
        name: str,
        secret: str | None,
        form_id: str | None = None,
        connection_id: UUID | None = None,
        funnel_id: str | None = None,
    ) -> tuple[IntegrationSource, str | None]:
        actor = self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        if kind not in CALLBACKS:
            raise ValueError("Unsupported integration kind.")
        raw = _client_secret(kind, secret)
        # 021-A3.1 and A3.2: a Tally or Typeform source is bound to one form; a Typeform source
        # also to the forms connection whose account holds the form; other kinds take neither.
        # 021-A3.3: a ClickFunnels source is bound to its workspace (form_id carries the
        # workspace ID) and, optionally, to one funnel.
        pattern = {"tally": TALLY_FORM, "typeform": TYPEFORM_FORM, "clickfunnels": CF_ID}.get(kind)
        if (pattern is not None) != (form_id is not None) or (
            pattern is not None and form_id is not None and not pattern.fullmatch(form_id)
        ):
            raise ValueError("A form source needs its form ID; other sources take none.")
        if (kind in CONNECTED_KINDS) != (connection_id is not None):
            raise ValueError(
                "A Typeform, Calendly or HighLevel source needs its connection; others take none."
            )
        if funnel_id is not None and (kind != "clickfunnels" or not CF_ID.fullmatch(funnel_id)):
            raise ValueError("Only a ClickFunnels source takes a funnel ID, of 1 to 19 digits.")
        require_kind(self.settings, kind, self._now().date())
        if kind == "calendly":
            assert connection_id is not None
            self._calendly_free(connection_id, None)
        if kind == "gohighlevel":
            # 021-A4.2: the source receives the events of its connection's location, which no
            # other active HighLevel source of the platform may receive.
            assert connection_id is not None
            form_id = self._crm_location(agency_id, client_id, connection_id)
            self._location_free(form_id, None)
        keyring = require_token_keys(self.settings)
        source = IntegrationSource(
            id=uuid4(),
            agency_id=agency_id,
            client_id=client_id,
            kind=kind,
            name=self._name(name),
            status="active",
            public_key="isk_" + new_token(),
            provider_ref=form_id,
            provider_scope=funnel_id,
            connection_id=connection_id,
            created_by_membership_id=actor.id,
        )
        self.session.add(source)
        self.session.flush()
        issued = None
        # 021-A4.2: HighLevel signs with its own published key, so its source holds no secret.
        if kind != "gohighlevel":
            if raw is None:
                raw = issued = _issued_secret(kind)
            _store_secret(self.session, keyring, source, raw, 1)
        self._audit(agency_id, "integration.created", "integration_source", source.id, client_id)
        # 021-A3.2: Connect registers the webhook itself with its own secret, which it never
        # shows; the caller registers it last (app.services.typeform_forms.register_webhook).
        if kind in {"typeform", "calendly"}:
            self.registered_secret, issued = raw, None
        return source, issued

    # 021-A4.1: one active Calendly source per connection, since each would receive every
    # booking of the same Calendly user (a partial unique index backs this check).
    def _calendly_free(self, connection_id: UUID, source_id: UUID | None) -> None:
        taken = self.session.scalar(
            select(IntegrationSource.id).where(
                IntegrationSource.connection_id == connection_id,
                IntegrationSource.kind == "calendly",
                IntegrationSource.status == "active",
                IntegrationSource.id != source_id if source_id is not None else true(),
            )
        )
        if taken is not None:
            raise IntegrationError("source_exists", 409)

    # 021-A4.2: the location of an active CRM connection of the client; its sources receive that
    # location's events.
    def _crm_location(self, agency_id: UUID, client_id: UUID, connection_id: UUID) -> str:
        from app.models.connectors import CRM_PROVIDERS

        connection = self.session.scalar(
            select(ConnectorConnection).where(
                ConnectorConnection.agency_id == agency_id,
                ConnectorConnection.client_id == client_id,
                ConnectorConnection.id == connection_id,
            )
        )
        if connection is None or connection.provider not in CRM_PROVIDERS:
            raise IntegrationError("connection_not_found", 404)
        if connection.status != "active" or not GHL_LOCATION.fullmatch(
            connection.external_account_id or ""
        ):
            raise IntegrationError("connection_inactive", 409)
        return connection.external_account_id

    # 021-A4.2: one active HighLevel source per location in the whole platform, since one
    # app-level URL receives every location's events (a partial unique index backs this check).
    # The answer says only that the location is taken, never by whom.
    def _location_free(self, location: str, source_id: UUID | None) -> None:
        taken = self.session.scalar(
            select(IntegrationSource.id).where(
                IntegrationSource.provider_ref == location,
                IntegrationSource.kind == "gohighlevel",
                IntegrationSource.status == "active",
                IntegrationSource.id != source_id if source_id is not None else true(),
            )
        )
        if taken is not None:
            raise IntegrationError("source_exists", 409)

    # The counts of one source's verified deliveries of the last DELIVERY_DAYS, by outcome and
    # refusal reason, for its agency's Owners and Admins: no identifier, digest, time or payload.
    # A plain read: no lock, no audit, no provider call.
    def delivery_counts(
        self, agency_id: UUID, client_id: UUID, source_id: UUID
    ) -> SourceDeliveryCounts:
        self._manager(agency_id)
        self.get_client(agency_id, client_id)
        source = self.session.scalar(
            select(IntegrationSource.id).where(
                IntegrationSource.agency_id == agency_id,
                IntegrationSource.client_id == client_id,
                IntegrationSource.id == source_id,
            )
        )
        if source is None:
            raise AccessDenied()
        cutoff = self._now() - timedelta(days=DELIVERY_DAYS)
        rows = self.session.execute(
            select(IntegrationDelivery.outcome, IntegrationDelivery.reason, func.count())
            .where(
                IntegrationDelivery.agency_id == agency_id,
                IntegrationDelivery.client_id == client_id,
                IntegrationDelivery.source_id == source_id,
                IntegrationDelivery.received_at >= cutoff,
                IntegrationDelivery.outcome.in_(COUNTED_OUTCOMES),
            )
            .group_by(IntegrationDelivery.outcome, IntegrationDelivery.reason)
        ).all()
        counts = dict.fromkeys(COUNTED_OUTCOMES, 0)
        reasons: list[tuple[str, str, int]] = []
        for outcome, reason, count in rows:
            counts[outcome] += count
            if outcome in REFUSAL_OUTCOMES and reason in REFUSAL_REASONS:
                reasons.append((outcome, reason, count))
        return SourceDeliveryCounts(counts, tuple(sorted(reasons)))

    def list(self, agency_id: UUID, client_id: UUID) -> list[IntegrationSource]:
        self._manager(agency_id)
        self.get_client(agency_id, client_id)
        return list(
            self.session.scalars(
                select(IntegrationSource)
                .where(
                    IntegrationSource.agency_id == agency_id,
                    IntegrationSource.client_id == client_id,
                )
                .order_by(IntegrationSource.created_at, IntegrationSource.id)
                .limit(100)
            )
        )

    # A new signing secret version; the previous versions stay valid for SECRET_OVERLAP. A Cal.com
    # source takes the client's new secret; a signed webhook source returns a new issued one.
    def replace_secret(
        self, agency_id: UUID, client_id: UUID, source_id: UUID, secret: str | None
    ) -> tuple[IntegrationSource, str | None]:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        source = self._source(agency_id, client_id, source_id)
        if source.kind in CONNECTED_KINDS:
            # The secret was registered with the webhook by Connect, or (HighLevel) the provider
            # signs with its own key; it is not replaced by hand.
            raise IntegrationError("secret_managed", 409)
        raw = _client_secret(source.kind, secret)
        keyring = require_token_keys(self.settings)
        now = self._now()
        versions = list(
            self.session.scalars(
                select(IntegrationSourceSecret).where(
                    IntegrationSourceSecret.source_id == source.id
                )
            )
        )
        for item in versions:
            if item.retires_at is None:
                item.retires_at = now + SECRET_OVERLAP
        issued = None
        if raw is None:
            raw = issued = _issued_secret(source.kind)
        _store_secret(
            self.session, keyring, source, raw, max((v.version for v in versions), default=0) + 1
        )
        source.updated_at = now
        self._audit(
            agency_id, "integration.secret_replaced", "integration_source", source.id, client_id
        )
        return source, issued

    def update(
        self,
        agency_id: UUID,
        client_id: UUID,
        source_id: UUID,
        *,
        name: str | None = None,
        status: str | None = None,
    ) -> IntegrationSource:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        source = self._source(agency_id, client_id, source_id)
        if status is not None and status not in {"active", "disabled"}:
            raise ValueError("Invalid source status.")
        now = self._now()
        if status == "active" and source.status != "active":
            require_kind(self.settings, source.kind, now.date())
            # 021-A3.2: a Typeform source turned on again registers its webhook again, with a new
            # secret version (the caller registers it last); 021-A4.1: so does a Calendly source,
            # while no other Calendly source of its connection is active.
            if source.kind == "calendly":
                assert source.connection_id is not None
                self._calendly_free(source.connection_id, source.id)
            # 021-A4.2: a HighLevel source turned on again needs its connection to be active and
            # its location to be free of any other active source.
            if source.kind == "gohighlevel":
                assert source.connection_id is not None and source.provider_ref is not None
                if self._crm_location(agency_id, client_id, source.connection_id) != (
                    source.provider_ref
                ):
                    raise IntegrationError("connection_inactive", 409)
                self._location_free(source.provider_ref, source.id)
            if source.kind in {"typeform", "calendly"}:
                keyring = require_token_keys(self.settings)
                versions = list(
                    self.session.scalars(
                        select(IntegrationSourceSecret).where(
                            IntegrationSourceSecret.source_id == source.id
                        )
                    )
                )
                for item in versions:
                    if item.retires_at is None:
                        item.retires_at = now + SECRET_OVERLAP
                self.registered_secret = "whsec_" + new_token()
                version = max((item.version for item in versions), default=0) + 1
                _store_secret(self.session, keyring, source, self.registered_secret, version)
        if name is not None:
            source.name = self._name(name)
        if status is not None:
            source.status = status
        source.updated_at = now
        self._audit(agency_id, "integration.updated", "integration_source", source.id, client_id)
        return source


# The active source of an active client and agency behind a public key and kind, or None.
def live_source(session: Session, kind: str, public_key: str) -> IntegrationSource | None:
    if not PUBLIC_KEY.fullmatch(public_key):
        return None
    return session.scalar(
        select(IntegrationSource)
        .join(
            ClientWorkspace,
            (ClientWorkspace.agency_id == IntegrationSource.agency_id)
            & (ClientWorkspace.id == IntegrationSource.client_id),
        )
        .join(Agency, Agency.id == IntegrationSource.agency_id)
        .where(
            IntegrationSource.public_key == public_key,
            IntegrationSource.kind == kind,
            IntegrationSource.status == "active",
            ClientWorkspace.status == "active",
            Agency.status == "active",
        )
        .execution_options(populate_existing=True)
    )


# Every secret version of a source still valid at now; no version is dropped by a count limit.
def live_secrets(
    session: Session, settings: Settings, source: IntegrationSource, now: datetime
) -> list[str]:
    keyring = require_token_keys(settings)
    rows = session.scalars(
        select(IntegrationSourceSecret)
        .where(
            IntegrationSourceSecret.source_id == source.id,
            (IntegrationSourceSecret.retires_at.is_(None))
            | (IntegrationSourceSecret.retires_at > now),
        )
        .order_by(IntegrationSourceSecret.version.desc())
    )
    return [
        open_secret(
            keyring,
            SealedSecret(row.kek_id, row.wrap_nonce, row.wrapped_dek, row.nonce, row.ciphertext),
            _context(source, row.id, row.version),
        )
        for row in rows
    ]


def parse_object(body: bytes) -> Mapping[str, Any]:
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError) as error:
        raise Unverifiable("invalid_body") from error
    if not isinstance(payload, dict):
        raise Unverifiable("invalid_body")
    return payload


# Cal.com signs the payload with HMAC-SHA256 under the client's secret (W-1); the hexadecimal
# encoding over the raw body is read here and is unverified until a live check. Every live secret
# is tried in constant time.
def verify_calcom(body: bytes, header: str | None, secrets: list[str]) -> Mapping[str, Any]:
    match = CALCOM_SIGNATURE.fullmatch(header or "")
    if match is None:
        raise Unverifiable("missing_signature")
    expected = match.group(1).lower().encode()
    matched = False
    for secret in secrets:
        computed = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest().encode()
        matched = hmac.compare_digest(computed, expected) | matched
    if not matched:
        raise Unverifiable("invalid_signature")
    return parse_object(body)


# The signed webhook contract uses the 004 signature (t=<unix>,v1=<hex HMAC-SHA256 of "t.body">)
# within its five-minute window.
def verify_signed(
    body: bytes, header: str | None, secrets: list[str], now: datetime
) -> Mapping[str, Any]:
    try:
        verify_webhook(header, body, secrets, now)
    except Rejected as rejection:
        raise Unverifiable(rejection.reason) from rejection
    return parse_object(body)


def body_digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _delivered(session: Session, source: IntegrationSource, digest: str) -> bool:
    return (
        session.scalar(
            select(IntegrationDelivery.id).where(
                IntegrationDelivery.source_id == source.id,
                IntegrationDelivery.delivery_digest == digest,
            )
        )
        is not None
    )


def _record(
    session: Session,
    source: IntegrationSource,
    digest: str,
    received: datetime,
    outcome: str,
    reason: str | None,
    basis: str | None = None,
) -> str:
    session.execute(
        insert(IntegrationDelivery)
        .values(
            id=uuid4(),
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            delivery_digest=digest,
            received_at=received,
            outcome=outcome,
            reason=reason,
            signature_basis=basis,
        )
        .on_conflict_do_nothing(constraint="uq_integration_deliveries_digest")
    )
    return outcome


def _link(session: Session, booking: Booking, token: str, received: datetime) -> str:
    subject = find_subject(session, booking.client_id, token)
    if subject is None:
        return "subject_unknown"
    if consent_view(session, subject, received).states[Purpose.ATTRIBUTION] is not (
        ConsentState.GRANTED
    ):
        return "consent_missing"
    booking.subject_id, booking.linked_at = subject.id, received
    return "linked"


# A Cal.com booking's one-time form reference (021-A3.0, D-129): the first event of the booking
# that carries it redeems it, in this transaction, while attribution consent still holds.
def _link_reference(
    session: Session, booking: Booking, destination: str, reference: str, received: datetime
) -> str:
    from app.services.continuity import redeem

    redemption = redeem(session, booking.client_id, destination, reference, received)
    if redemption.subject is not None:
        booking.subject_id, booking.linked_at = redemption.subject.id, received
    return redemption.reason


# The subjects of one client whose attribution consent is granted at `now`: the latest
# attribution record per subject, by receipt time and then ID exactly as
# app.privacy.consent.current_state orders them, is a grant that has not expired (R003).
def granted_subjects(client_id: UUID, now: datetime) -> Select:
    latest = (
        select(
            StoredConsentRecord.subject_id,
            StoredConsentRecord.state,
            StoredConsentRecord.expires_at,
        )
        .where(
            StoredConsentRecord.client_id == client_id,
            StoredConsentRecord.purpose == Purpose.ATTRIBUTION.value,
        )
        .ext(distinct_on(StoredConsentRecord.subject_id))
        .order_by(
            StoredConsentRecord.subject_id,
            StoredConsentRecord.received_at.desc(),
            StoredConsentRecord.id.desc(),
        )
        .subquery()
    )
    return select(latest.c.subject_id).where(
        latest.c.state == ConsentState.GRANTED.value,
        or_(latest.c.expires_at.is_(None), latest.c.expires_at > now),
    )


# Whether one subject's attribution consent is granted at `now` (the 003 evaluation).
def _granted(session: Session, subject_id: UUID, now: datetime) -> bool:
    subject = session.get(CollectionSubject, subject_id)
    return (
        subject is not None
        and consent_view(session, subject, now).states[Purpose.ATTRIBUTION] is ConsentState.GRANTED
    )


# Whether a booking's stored link is effective now: its subject's attribution is granted.
def effective_link(client_id: UUID, now: datetime) -> ColumnElement[bool]:
    return and_(
        Booking.subject_id.is_not(None), Booking.subject_id.in_(granted_subjects(client_id, now))
    )


# A booking ID belongs to the source that delivered it: a chain is found, extended and merged only
# among that source's events (review finding R006). Two signed webhook sources of one client may
# reuse the same local ID, and a reschedule or cancellation from one never reaches the other.
def _apply_booking(
    session: Session, source: IntegrationSource, event: Event, received: datetime
) -> str | None:
    refs = {event.ref} | ({event.previous_ref} if event.previous_ref else set())
    chains = set(
        session.scalars(
            select(BookingEvent.booking_id).where(
                BookingEvent.source_id == source.id,
                BookingEvent.ref.in_(refs),
            )
        )
    ) | set(
        session.scalars(
            select(BookingEvent.booking_id).where(
                BookingEvent.source_id == source.id,
                BookingEvent.previous_ref.in_(refs),
            )
        )
    )
    merged = False
    if chains:
        # A later event can connect two chains, for example a cancellation received before its
        # booking's creation; the events of the later chains move into the earliest one.
        found = sorted(
            (session.get(Booking, item, with_for_update=True) for item in chains),
            key=lambda row: (row.first_received_at, str(row.id)),
        )
        booking = found[0]
        for other in found[1:]:
            session.execute(
                update(BookingEvent)
                .where(BookingEvent.booking_id == other.id)
                .values(booking_id=booking.id)
            )
            # A link moves with the merged events only while it is effective (R003).
            if (
                booking.subject_id is None
                and other.subject_id is not None
                and _granted(session, other.subject_id, received)
            ):
                booking.subject_id, booking.linked_at = other.subject_id, other.linked_at
            other.subject_id = other.linked_at = None
            other.status, other.reschedule_count, other.updated_at = "merged", 0, received
            merged = True
        session.flush()
    else:
        booking = Booking(
            id=uuid4(),
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            provider=source.kind,
            status="requested",
            reschedule_count=0,
            first_received_at=received,
            updated_at=received,
        )
        session.add(booking)
        session.flush()
    session.execute(
        insert(BookingEvent)
        .values(
            id=uuid4(),
            agency_id=source.agency_id,
            client_id=source.client_id,
            booking_id=booking.id,
            source_id=source.id,
            provider=source.kind,
            kind=event.kind,
            ref=event.ref,
            previous_ref=event.previous_ref,
            event_type_ref=event.event_type_ref,
            occurred_at=event.occurred_at,
            start_at=event.start_at,
            end_at=event.end_at,
        )
        .on_conflict_do_nothing(constraint="uq_booking_events_event")
    )
    rows = session.scalars(select(BookingEvent).where(BookingEvent.booking_id == booking.id))
    state = derive_state(
        Event(
            row.kind,
            row.ref,
            row.previous_ref,
            row.event_type_ref,
            row.occurred_at,
            row.start_at,
            row.end_at,
        )
        for row in rows
    )
    booking.status = state.status
    booking.event_type_ref = state.event_type_ref
    booking.start_at, booking.end_at = state.start_at, state.end_at
    booking.reschedule_count = state.reschedule_count
    booking.updated_at = received
    reason = "merged" if merged else None
    if event.subject_token is not None and booking.subject_id is None:
        reason = _link(session, booking, event.subject_token, received)
    elif event.reference is not None and booking.subject_id is None:
        reason = _link_reference(session, booking, source.kind, event.reference, received)
    session.flush()
    return reason


# Record one verified booking delivery of a source: a repeated delivery is a no-op, an
# unsupported event or unreadable booking stores nothing but its diagnostic row.
def receive_booking(
    session: Session, source: IntegrationSource, payload: Mapping[str, Any], digest: str
) -> str:
    received = lock_client(session, source.client_id)
    if _delivered(session, source, digest):
        return "duplicate"
    try:
        parser = {"cal_com": parse_calcom, "calendly": parse_calendly}.get(
            source.kind, parse_booking_contract
        )
        event = parser(payload)
    except Unsupported:
        return _record(session, source, digest, received, "ignored", "unsupported_event")
    except Invalid:
        return _record(session, source, digest, received, "invalid", "invalid_booking")
    reason = _apply_booking(session, source, event, received)
    return _record(session, source, digest, received, "applied", reason)


# Bookings of one client for client:read readers (E10): totals by status and the newest bookings.
# A booking counts as linked only while its subject's attribution consent is granted now (R003).
def bookings_view(session: Session, agency_id: UUID, client_id: UUID) -> dict[str, Any]:
    now = session.scalar(select(func.clock_timestamp()))
    linked_now = effective_link(client_id, now)
    scope = (
        Booking.agency_id == agency_id,
        Booking.client_id == client_id,
        Booking.status != "merged",
    )
    totals = dict.fromkeys(("requested", "scheduled", "cancelled", "rejected", "completed"), 0)
    for status, number in session.execute(
        select(Booking.status, func.count()).where(*scope).group_by(Booking.status)
    ):
        totals[status] = number
    linked = session.scalar(select(func.count()).select_from(Booking).where(*scope, linked_now))
    rows = session.execute(
        select(Booking, linked_now.label("linked"))
        .where(*scope)
        .order_by(Booking.updated_at.desc(), Booking.id)
        .limit(500)
    )
    return {
        "totals": {**totals, "linked": linked},
        "bookings": [
            {
                "id": row.id,
                "provider": row.provider,
                "status": row.status,
                "event_type_ref": row.event_type_ref,
                "start_at": row.start_at,
                "end_at": row.end_at,
                "reschedule_count": row.reschedule_count,
                "linked": bool(effective),
                "updated_at": row.updated_at,
            }
            for row, effective in rows
        ],
    }


# --- CRM stage changes (E5, E6) -------------------------------------------------------------


# Total orders of the parts of a deal change: the occurrence time first, then the values, so two
# changes at the same instant resolve the same way in any delivery order (R007).
def _stage_key(occurred_at: datetime, stage: str, pipeline: str, previous: str | None) -> tuple:
    return (occurred_at, stage, pipeline, previous or "")


# W4 (D-138 4.9): a deal is kept by a keyed digest of its ID under the client's matching key, in
# its own domain, so the plain ID is never stored and the card-number rule does not apply to it.
# The key depends only on the matching key, the client and the ID: a rewrap of the keyring keeps
# the matching key's bytes, so one deal keeps one key for its whole retention. The caller holds the
# client's privacy lock, under which matching_key creates the key on first use.
DEAL_DOMAIN = "crm_deal:v1"


def deal_key(
    session: Session, keyring: LocalKeyring, source: IntegrationSource, deal_id: str
) -> str:
    secret = matching_key(session, keyring, source.agency_id, source.client_id, create=True)
    assert secret is not None
    return keyed_identifier(secret, DEAL_DOMAIN, source.client_id, "deal", deal_id).hex()


# The deal of a source by its key, locked. A row stored before 0047 holds the plain ID instead: it
# takes the key here, under the client lock and its row lock, so the deal stays one deal. A row
# that receives nothing more keeps its plain ID until tracking_lifecycle deletes it (E9).
def locked_deal(
    session: Session, source: IntegrationSource, key: str, deal_id: str
) -> CrmDeal | None:
    deal = session.scalar(
        select(CrmDeal)
        .where(CrmDeal.source_id == source.id, CrmDeal.deal_key == key)
        .with_for_update()
    )
    if deal is not None:
        return deal
    deal = session.scalar(
        select(CrmDeal)
        .where(CrmDeal.source_id == source.id, CrmDeal.deal_ref == deal_id)
        .with_for_update()
    )
    if deal is not None:
        deal.deal_key, deal.deal_ref = key, None
        session.flush()
    return deal


# Record one verified deal stage change: a repeated delivery is a no-op. A change is a partial
# update (review finding R007): it always carries the stage, and optionally the amount with its
# currency and a payment reference. Each part keeps the value of the change with the latest
# occurrence time that supplied it (ties broken by the value), and an omitted part keeps the
# latest supplied value, so every delivery order of the same changes ends in the same deal
# (T-58). The amount and its currency always move together. A stage change never writes revenue
# evidence (E6).
def receive_deal(
    session: Session,
    source: IntegrationSource,
    payload: Mapping[str, Any],
    digest: str,
    keyring: LocalKeyring,
) -> str:
    received = lock_client(session, source.client_id)
    if _delivered(session, source, digest):
        return "duplicate"
    try:
        change = parse_deal(payload)
    except Unsupported:
        return _record(session, source, digest, received, "ignored", "unsupported_event")
    except Invalid:
        return _record(session, source, digest, received, "invalid", "invalid_deal")
    key = deal_key(session, keyring, source, change.deal_ref)
    deal = locked_deal(session, source, key, change.deal_ref)
    incoming = _stage_key(change.occurred_at, change.stage, change.pipeline, change.previous_stage)
    changed = False
    if deal is None:
        deal = CrmDeal(
            id=uuid4(),
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            deal_key=key,
            first_received_at=received,
        )
        session.add(deal)
    if deal.stage_at is None or incoming > _stage_key(
        deal.stage_at, deal.stage, deal.pipeline, deal.previous_stage
    ):
        deal.pipeline, deal.stage, deal.previous_stage = (
            change.pipeline,
            change.stage,
            change.previous_stage,
        )
        deal.stage_at = change.occurred_at
        changed = True
    amount = change.amount
    if amount is not None and (
        deal.amount_at is None
        or (change.occurred_at, amount.currency.code, amount.minor)
        > (deal.amount_at, deal.currency, deal.amount_minor)
    ):
        deal.amount_minor = amount.minor
        deal.currency = amount.currency.code
        deal.currency_exponent = amount.currency.exponent
        deal.amount_at = change.occurred_at
        changed = True
    reference = change.payment_reference
    if reference is not None and (
        deal.payment_reference_at is None
        or (change.occurred_at, reference) > (deal.payment_reference_at, deal.payment_reference)
    ):
        deal.payment_reference, deal.payment_reference_at = reference, change.occurred_at
        changed = True
    if changed:
        deal.updated_at = received
        session.flush()
    return _record(session, source, digest, received, "applied", None)


def _rule_text(value: str) -> str:
    value = value.strip() if isinstance(value, str) else ""
    if not 1 <= len(value) <= 128 or not value.isprintable():
        raise ValueError("A pipeline or stage name has 1-128 printable characters.")
    return value


# Owner/Admin administration of won and lost stage rules (E6); audited.
class CrmRuleAdmin(TenancyService):
    def create(
        self, agency_id: UUID, client_id: UUID, *, pipeline: str, stage: str, outcome: str
    ) -> CrmStageRule:
        actor = self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        if outcome not in {"won", "lost"}:
            raise ValueError("A stage rule is won or lost.")
        item = CrmStageRule(
            id=uuid4(),
            agency_id=agency_id,
            client_id=client_id,
            pipeline=_rule_text(pipeline),
            stage=_rule_text(stage),
            outcome=outcome,
            status="active",
            created_by_membership_id=actor.id,
        )
        self.session.add(item)
        self.session.flush()
        self._audit(agency_id, "crm_rule.created", "crm_rule", item.id, client_id)
        return item

    def list(self, agency_id: UUID, client_id: UUID) -> list[CrmStageRule]:
        self._manager(agency_id)
        self.get_client(agency_id, client_id)
        return list(
            self.session.scalars(
                select(CrmStageRule)
                .where(CrmStageRule.agency_id == agency_id, CrmStageRule.client_id == client_id)
                .order_by(CrmStageRule.pipeline, CrmStageRule.stage)
                .limit(500)
            )
        )

    def update(
        self,
        agency_id: UUID,
        client_id: UUID,
        rule_id: UUID,
        *,
        outcome: str | None = None,
        status: str | None = None,
    ) -> CrmStageRule:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        item = self.session.scalar(
            select(CrmStageRule)
            .where(
                CrmStageRule.agency_id == agency_id,
                CrmStageRule.client_id == client_id,
                CrmStageRule.id == rule_id,
            )
            .with_for_update()
        )
        if item is None:
            raise AccessDenied()
        if outcome is not None and outcome not in {"won", "lost"}:
            raise ValueError("A stage rule is won or lost.")
        if status is not None and status not in {"active", "disabled"}:
            raise ValueError("Invalid rule status.")
        if outcome is not None:
            item.outcome = outcome
        if status is not None:
            item.status = status
        item.updated_at = self.session.scalar(select(func.clock_timestamp()))
        self._audit(agency_id, "crm_rule.updated", "crm_rule", item.id, client_id)
        return item


DEAL_PAGE = 500


def deal_cursor(row: CrmDeal) -> str:
    text = f"{row.first_received_at.isoformat()}|{row.id}"
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


# The position after which the next page starts: (first_received_at, id) of the last deal of
# the previous page. Anything else is refused as a validation failure.
def parse_deal_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        text = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        moment, identifier = text.split("|")
        position = datetime.fromisoformat(moment), UUID(identifier)
    except (ValueError, UnicodeDecodeError, binascii.Error) as error:
        raise ValueError("invalid_cursor") from error
    if position[0].tzinfo is None:
        raise ValueError("invalid_cursor")
    return position


def _deal_status(outcome: str | None, verified: bool) -> str:
    if outcome is None:
        return "open"
    if outcome == "lost":
        return "lost"
    return "won_verified" if verified else "won_unverified"


# A client's deals (E6, E10). The status comes from the active rules: no rule is open, a lost rule
# is lost, and a won rule is won_verified only when the payment reference matches a verified
# ledger sale of the same client, otherwise won_unverified. Amounts and the linked sale are
# returned only to finance:read readers. The totals cover every deal of the client; the detail
# rows are one page in a stable order (newest first received, then ID), and next_after is the
# complete cursor of the following page (review finding R008).
def deals_view(
    session: Session,
    agency_id: UUID,
    client_id: UUID,
    *,
    include_amounts: bool,
    after: str | None = None,
    limit: int = DEAL_PAGE,
) -> dict[str, Any]:
    if not 1 <= limit <= DEAL_PAGE:
        raise ValueError("invalid_limit")
    rules = {
        (row.pipeline, row.stage): row.outcome
        for row in session.scalars(
            select(CrmStageRule).where(
                CrmStageRule.agency_id == agency_id,
                CrmStageRule.client_id == client_id,
                CrmStageRule.status == "active",
            )
        )
    }
    scope = (CrmDeal.agency_id == agency_id, CrmDeal.client_id == client_id)
    referenced = session.scalar(
        select(CrmDeal.id).where(*scope, CrmDeal.payment_reference.is_not(None)).limit(1)
    )
    sales: list[str] = []
    if referenced is not None:
        ledger = client_ledger(session, agency_id, client_id)
        sales = sorted({item.operation_id for item in ledger.calculation.transactions})
    verified = CrmDeal.payment_reference == any_(bindparam("sales", sales, type_=ARRAY(String)))
    flags = (
        select(CrmDeal.pipeline, CrmDeal.stage, func.coalesce(verified, False).label("matched"))
        .where(*scope)
        .subquery()
    )
    totals = dict.fromkeys(("open", "won_verified", "won_unverified", "lost"), 0)
    for pipeline, stage, matched, number in session.execute(
        select(flags.c.pipeline, flags.c.stage, flags.c.matched, func.count()).group_by(
            flags.c.pipeline, flags.c.stage, flags.c.matched
        )
    ):
        totals[_deal_status(rules.get((pipeline, stage)), bool(matched))] += number
    query = select(CrmDeal).where(*scope)
    if after is not None:
        moment, identifier = parse_deal_cursor(after)
        query = query.where(tuple_(CrmDeal.first_received_at, CrmDeal.id) < (moment, identifier))
    rows = list(
        session.scalars(
            query.order_by(CrmDeal.first_received_at.desc(), CrmDeal.id.desc()).limit(limit + 1)
        )
    )
    following = deal_cursor(rows[limit - 1]) if len(rows) > limit else None
    known = set(sales)
    deals = []
    for row in rows[:limit]:
        status = _deal_status(rules.get((row.pipeline, row.stage)), row.payment_reference in known)
        item: dict[str, Any] = {
            "id": row.id,
            "pipeline": row.pipeline,
            "stage": row.stage,
            "previous_stage": row.previous_stage,
            "stage_at": row.stage_at,
            "status": status,
        }
        if include_amounts:
            item["amount"] = (
                decimal_text(row.amount_minor, row.currency_exponent)
                if row.amount_minor is not None
                else None
            )
            item["currency"] = row.currency
            item["linked_sale"] = row.payment_reference if status == "won_verified" else None
        deals.append(item)
    return {
        "totals": totals,
        "deals": deals,
        "has_more": following is not None,
        "next_after": following,
    }


# ---------------------------------------------------------------------------------------------
# Tally form submissions (specification 021-A3.1, D-122: GP-02 and WA-1).

TALLY_SIGNATURE = re.compile(r"[A-Za-z0-9+/]{43}=")
TALLY_FORM = re.compile(r"[A-Za-z0-9]{3,32}")
TYPEFORM_FORM = re.compile(r"[A-Za-z0-9]{1,32}")
TALLY_SUBMISSION = re.compile(r"[A-Za-z0-9_-]{1,64}")
# Event IDs of Tally leads: one per source and submission, so a retry is the same event.
TALLY_EVENT_NAMESPACE = UUID("6f1d4a52-2c43-5b6e-9a51-3c1e0b8d7f21")


class _JsFloat(float):
    """A JSON number parsed as a float, rendered as JavaScript's JSON.stringify renders it."""


def _js_number(value: float) -> str:
    if value != value or value in (float("inf"), float("-inf")):
        return "null"
    if value.is_integer() and abs(value) < 1e21:
        return str(int(value))
    text = repr(value)
    if "e" in text:
        mantissa, exponent = text.split("e")
        sign = "-" if exponent.startswith("-") else "+"
        text = f"{mantissa}e{sign}{int(exponent.lstrip('+-'))}"
    return text


def _js_json(value: Any) -> str:
    """Compact JSON as JavaScript's JSON.stringify writes a parsed value: key order kept, no
    spaces, non-ASCII characters unescaped and numbers in JavaScript's shortest form."""
    if isinstance(value, dict):
        return "{" + ",".join(f"{_js_json(str(k))}:{_js_json(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ",".join(_js_json(item) for item in value) + "]"
    if isinstance(value, bool) or value is None:
        return json.dumps(value)
    if isinstance(value, float):
        return _js_number(value)
    if isinstance(value, int):
        return str(value)
    return json.dumps(value, ensure_ascii=False)


def tally_canonical(body: bytes) -> bytes:
    """The bytes Tally's documented example signs: JSON.stringify of the parsed body.

    A body that cannot be re-serialized (a lone surrogate that UTF-8 cannot encode, or nesting
    deeper than the serializer can follow) is an unreadable body, never a server error (R031-02).
    """
    try:
        payload = json.loads(body, parse_float=_JsFloat)
        return _js_json(payload).encode("utf-8")
    except (ValueError, RecursionError) as error:
        raise Unverifiable("invalid_body") from error


# Tally signs with HMAC-SHA256 under the form owner's signing secret, base64 encoded, in the
# Tally-Signature header (fact sheet 021-A3.1 section 1). Its example signs JSON.stringify of the
# parsed body, so the raw body is tried first and that re-serialization second (WA-1); the basis
# that matched is recorded. Every live secret is tried in constant time.
def verify_tally(
    body: bytes, header: str | None, secrets: list[str]
) -> tuple[Mapping[str, Any], str]:
    if header is None or not TALLY_SIGNATURE.fullmatch(header):
        raise Unverifiable("missing_signature")
    expected = header.encode()
    payload = parse_object(body)
    for basis in ("raw", "canonical"):
        # The re-serialization is computed only when the raw body did not match (R031-02).
        signed = body if basis == "raw" else tally_canonical(body)
        matched = False
        for secret in secrets:
            computed = base64.b64encode(hmac.new(secret.encode(), signed, hashlib.sha256).digest())
            matched = hmac.compare_digest(computed, expected) | matched
        if matched:
            return payload, basis
    raise Unverifiable("invalid_signature")


def _tally_submission(payload: Mapping[str, Any]) -> tuple[str, str, datetime, str | None]:
    """The form ID, submission ID, creation time and hidden ts_ref of a FORM_RESPONSE.

    Only these are read; answers, files, PDF links and every other field are ignored and never
    stored. ts_ref is the one-time form reference that the tracker issued (021-A3.0, D-129); a
    subject token in any field is never read, because Tally fills hidden fields from an address.
    Raises Unsupported for another event type and Invalid for an unreadable submission.
    """
    if payload.get("eventType") != "FORM_RESPONSE":
        raise Unsupported("unsupported_event")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise Invalid("invalid_submission")
    form_id, submission_id = data.get("formId"), data.get("submissionId")
    created = data.get("createdAt")
    if not (isinstance(form_id, str) and TALLY_FORM.fullmatch(form_id)):
        raise Invalid("invalid_submission")
    if not (isinstance(submission_id, str) and TALLY_SUBMISSION.fullmatch(submission_id)):
        raise Invalid("invalid_submission")
    try:
        occurred = datetime.fromisoformat(created) if isinstance(created, str) else None
    except ValueError:
        occurred = None
    if occurred is None or occurred.tzinfo is None:
        raise Invalid("invalid_submission")
    reference = None
    fields = data.get("fields")
    if isinstance(fields, list):
        for field in fields:
            if (
                isinstance(field, dict)
                and field.get("type") == "HIDDEN_FIELDS"
                and field.get("label") == REFERENCE_FIELD
                and isinstance(field.get("value"), str)
                and FORM_REFERENCE.fullmatch(field["value"])
            ):
                reference = field["value"]
                break
    return form_id, submission_id, occurred, reference


def tally_digest(submission_id: str) -> str:
    return hashlib.sha256(f"tally:v1:{submission_id}".encode()).hexdigest()


# Record one verified Tally delivery. A repeated submission is a no-op (its digest is keyed by
# the submission ID, not the body); a submission of another form is refused and recorded; a
# submission whose hidden ts_ref redeems an open form reference of a subject with attribution
# consent becomes one trusted lead_signal event of the client (004 admission: consent,
# tombstones and replays are checked there), in the same transaction as the redemption. The
# reference and the answers are never stored. Nothing calls Tally.
def receive_tally(
    session: Session,
    settings: Settings,
    source: IntegrationSource,
    payload: Mapping[str, Any],
    basis: str,
    delivery: str,
) -> str:
    received = lock_client(session, source.client_id)
    try:
        form_id, submission_id, occurred, reference = _tally_submission(payload)
    except Unsupported:
        return _record(session, source, delivery, received, "ignored", "unsupported_event", basis)
    except Invalid:
        return _record(session, source, delivery, received, "invalid", "invalid_submission", basis)
    digest = tally_digest(submission_id)
    if _delivered(session, source, digest):
        return "duplicate"
    if form_id != source.provider_ref:
        return _record(session, source, digest, received, "invalid", "form_mismatch", basis)
    event_id = uuid5(TALLY_EVENT_NAMESPACE, f"{source.id}:{submission_id}")
    return _form_lead(
        session, settings, source, reference, occurred, event_id, digest, received, basis
    )


# The lead of one verified form submission of the bound form (021-A3.0 to A3.2): its hidden
# ts_ref redeems the one-time form reference of the source's tool in this transaction, and a
# redeemed subject gets one trusted lead_signal event from the integration source (004
# admission: consent, tombstones and replays are checked there). The reference is never stored.
def _form_lead(
    session: Session,
    settings: Settings,
    source: IntegrationSource,
    reference: str | None,
    occurred: datetime,
    event_id: UUID,
    digest: str,
    received: datetime,
    basis: str | None,
) -> str:
    from app.collection.contract import ResolvedEnvelope
    from app.services.collection import Channel, admit
    from app.services.continuity import redeem

    if reference is None:
        return _record(session, source, digest, received, "applied", "reference_missing", basis)
    _require_live(session, source)
    redemption = redeem(session, source.client_id, source.kind, reference, received)
    if redemption.subject is None:
        return _record(session, source, digest, received, "applied", redemption.reason, basis)
    envelope = ResolvedEnvelope(
        schema_version=1,
        event_id=event_id,
        event_type="lead_signal",
        occurred_at=occurred,
        payload={"action": "form_submitted"},
    )
    result = admit(
        session,
        settings,
        source.agency_id,
        source.client_id,
        Channel("webhook", integration_source_id=source.id),
        envelope,
        recheck=lambda: _require_live(session, source),
        subject=redemption.subject,
    )
    if result.outcome in {"accepted", "duplicate", "upgraded"}:
        outcome, reason = "applied", "linked"
    elif result.outcome == "suppressed":
        outcome, reason = "applied", "consent_missing"
    elif result.reason in {"unknown_subject", "subject_deleted"}:
        outcome, reason = "applied", "subject_unknown"
    else:
        outcome, reason = "invalid", "invalid_submission"
    return _record(session, source, digest, received, outcome, reason, basis)


TYPEFORM_SIGNATURE = re.compile(r"sha256=([A-Za-z0-9+/]{43}=)")
TYPEFORM_TOKEN = re.compile(r"[A-Za-z0-9_-]{1,64}")
# Event IDs of Typeform leads: one per source and response token, so a retry is the same event.
TYPEFORM_EVENT_NAMESPACE = UUID("3b9e2c71-8d40-5a1f-b6e2-7c45d0a9e813")


# Typeform signs the raw body: Typeform-Signature is sha256= and the base64 HMAC-SHA256 under the
# secret Connect registered with the webhook (fact sheet 021-A3.2 section 1). Every live secret
# is tried in constant time.
def verify_typeform(body: bytes, header: str | None, secrets: list[str]) -> Mapping[str, Any]:
    match = TYPEFORM_SIGNATURE.fullmatch(header) if header is not None else None
    if match is None:
        raise Unverifiable("missing_signature")
    expected = match.group(1).encode()
    matched = False
    for secret in secrets:
        computed = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest())
        matched = hmac.compare_digest(computed, expected) | matched
    if not matched:
        raise Unverifiable("invalid_signature")
    return parse_object(body)


def _typeform_submission(payload: Mapping[str, Any]) -> tuple[str, str, datetime, str | None]:
    """The form ID, response token, submission time and hidden ts_ref of a form_response.

    Only these are read; answers, the definition, variables and every other field are ignored
    and never stored. Raises Unsupported for another event type and Invalid for an unreadable
    response.
    """
    if payload.get("event_type") != "form_response":
        raise Unsupported("unsupported_event")
    data = payload.get("form_response")
    if not isinstance(data, dict):
        raise Invalid("invalid_submission")
    form_id, token, submitted = data.get("form_id"), data.get("token"), data.get("submitted_at")
    if not (isinstance(form_id, str) and TYPEFORM_FORM.fullmatch(form_id)):
        raise Invalid("invalid_submission")
    if not (isinstance(token, str) and TYPEFORM_TOKEN.fullmatch(token)):
        raise Invalid("invalid_submission")
    try:
        occurred = (
            datetime.fromisoformat(submitted.replace("Z", "+00:00"))
            if isinstance(submitted, str)
            else None
        )
    except ValueError:
        occurred = None
    if occurred is None or occurred.tzinfo is None:
        raise Invalid("invalid_submission")
    hidden = data.get("hidden")
    value = hidden.get(REFERENCE_FIELD) if isinstance(hidden, dict) else None
    reference = value if isinstance(value, str) and FORM_REFERENCE.fullmatch(value) else None
    return form_id, token, occurred, reference


def typeform_digest(token: str) -> str:
    return hashlib.sha256(f"typeform:v1:{token}".encode()).hexdigest()


# Record one verified Typeform delivery, as for Tally: a repeated response is a no-op (its
# digest is keyed by the response token), a response of another form is refused and recorded,
# and a response whose hidden ts_ref redeems an open reference becomes one trusted lead. Nothing
# calls Typeform here.
def receive_typeform(
    session: Session,
    settings: Settings,
    source: IntegrationSource,
    payload: Mapping[str, Any],
    delivery: str,
) -> str:
    received = lock_client(session, source.client_id)
    try:
        form_id, token, occurred, reference = _typeform_submission(payload)
    except Unsupported:
        return _record(session, source, delivery, received, "ignored", "unsupported_event", "raw")
    except Invalid:
        return _record(session, source, delivery, received, "invalid", "invalid_submission", "raw")
    digest = typeform_digest(token)
    if _delivered(session, source, digest):
        return "duplicate"
    if form_id != source.provider_ref:
        return _record(session, source, digest, received, "invalid", "form_mismatch", "raw")
    event_id = uuid5(TYPEFORM_EVENT_NAMESPACE, f"{source.id}:{token}")
    return _form_lead(
        session, settings, source, reference, occurred, event_id, digest, received, "raw"
    )


CF_ID = re.compile(r"[0-9]{1,19}")
# 021-A4.2: a HighLevel location ID, the provider_ref of a HighLevel source.
GHL_LOCATION = re.compile(r"[A-Za-z0-9]{1,64}")
CF_SIGNATURE = re.compile(r"[0-9a-fA-F]{64}")
CF_TIMESTAMP = re.compile(r"[0-9]{1,12}")
CF_TOLERANCE = 600
CF_REFERENCE_FIELD = "ts_ref"
# Event IDs of ClickFunnels leads: one per source and form submission.
CF_EVENT_NAMESPACE = UUID("9d0f6c2a-5b31-5e47-8a2c-41f7e3b6d085")


def _cf_header(headers: Mapping[str, str], name: str) -> str | None:
    return next((value for key, value in headers.items() if key.lower() == name), None)


# ClickFunnels signs "timestamp.raw body" with HMAC-SHA256, hex, under the endpoint's
# webhook_secret, in X-Webhook-ClickFunnels-Signature with X-Webhook-ClickFunnels-Timestamp; a
# timestamp more than 600 seconds from Connect's clock is refused (fact sheet 021-A3.3 section 1).
# Every live secret is tried in constant time.
def verify_clickfunnels(
    body: bytes, headers: Mapping[str, str], secrets: list[str], now: datetime
) -> Mapping[str, Any]:
    signature = _cf_header(headers, "x-webhook-clickfunnels-signature")
    stamp = _cf_header(headers, "x-webhook-clickfunnels-timestamp")
    if signature is None or stamp is None:
        raise Unverifiable("missing_signature")
    if not CF_SIGNATURE.fullmatch(signature) or not CF_TIMESTAMP.fullmatch(stamp):
        raise Unverifiable("missing_signature")
    if abs(int(now.timestamp()) - int(stamp)) > CF_TOLERANCE:
        raise Unverifiable("stale_signature")
    signed = stamp.encode() + b"." + body
    expected = signature.lower().encode()
    matched = False
    for secret in secrets:
        computed = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest().encode()
        matched = hmac.compare_digest(computed, expected) | matched
    if not matched:
        raise Unverifiable("invalid_signature")
    return parse_object(body)


def _cf_id(value: Any) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        value = str(value)
    return value if isinstance(value, str) and CF_ID.fullmatch(value) else None


def _cf_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not 10 <= len(value) <= 40:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


@dataclass(frozen=True)
class CfSubmission:
    submission_id: str
    workspace_id: str
    funnel_id: str | None
    occurred_at: datetime
    reference: str | None


def _clickfunnels_submission(payload: Mapping[str, Any]) -> CfSubmission:
    """The submission ID, workspace, funnel, time and hidden ts_ref of form_submission.created.

    Only these are read; the contact, the other inputs and every other field are ignored and
    never stored. Raises Unsupported for another event type and Invalid for an unreadable one.
    """
    if payload.get("event_type") != "form_submission.created":
        raise Unsupported("unsupported_event")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise Invalid("invalid_submission")
    submission = _cf_id(data.get("id")) or _cf_id(payload.get("subject_id"))
    workspace = _cf_id(data.get("workspace_id")) or _cf_id(payload.get("workspace_id"))
    occurred = _cf_time(data.get("created_at")) or _cf_time(payload.get("created_at"))
    if submission is None or workspace is None or occurred is None:
        raise Invalid("invalid_submission")
    inputs = data.get("data")
    value = inputs.get(CF_REFERENCE_FIELD) if isinstance(inputs, dict) else None
    reference = value if isinstance(value, str) and FORM_REFERENCE.fullmatch(value) else None
    return CfSubmission(
        submission, workspace, _cf_id(payload.get("funnel_id")), occurred, reference
    )


def clickfunnels_digest(workspace_id: str, submission_id: str) -> str:
    return hashlib.sha256(f"clickfunnels:v1:{workspace_id}:{submission_id}".encode()).hexdigest()


# Record one verified ClickFunnels delivery (021-A3.3, WA-3): a repeated submission is a no-op
# whatever its event ID (the digest is keyed by the workspace and the submission ID), a
# submission of another workspace, or of another or no funnel when the source names one, is
# refused and recorded, and a submission whose hidden ts_ref redeems an open reference becomes
# one trusted lead. Nothing calls ClickFunnels.
def receive_clickfunnels(
    session: Session,
    settings: Settings,
    source: IntegrationSource,
    payload: Mapping[str, Any],
    delivery: str,
) -> str:
    received = lock_client(session, source.client_id)
    try:
        found = _clickfunnels_submission(payload)
    except Unsupported:
        return _record(session, source, delivery, received, "ignored", "unsupported_event", "raw")
    except Invalid:
        return _record(session, source, delivery, received, "invalid", "invalid_submission", "raw")
    digest = clickfunnels_digest(found.workspace_id, found.submission_id)
    if _delivered(session, source, digest):
        return "duplicate"
    if found.workspace_id != source.provider_ref or (
        source.provider_scope is not None and found.funnel_id != source.provider_scope
    ):
        return _record(session, source, digest, received, "invalid", "form_mismatch", "raw")
    event_id = uuid5(CF_EVENT_NAMESPACE, f"{source.id}:{found.submission_id}")
    return _form_lead(
        session,
        settings,
        source,
        found.reference,
        found.occurred_at,
        event_id,
        digest,
        received,
        "raw",
    )


CALENDLY_SIGNATURE = re.compile(r"t=([0-9]{1,12}),v1=([0-9a-f]{64})")
CALENDLY_TOLERANCE = 180


# Calendly signs t + "." + the body with HMAC-SHA256, hex, in Calendly-Webhook-Signature as
# t=<seconds>,v1=<digest> (fact sheet 021-A4.1 section 1). Its Ruby example signs the raw body and
# its Node example JSON.stringify of the parsed body, so the raw body is tried first and that
# re-serialization second. The window is the documented example's 180 seconds. Every key is
# tried in constant time: the subscription's own key and, when configured, the app's key.
def verify_calendly(
    body: bytes, header: str | None, secrets: list[str], now: datetime
) -> Mapping[str, Any]:
    match = CALENDLY_SIGNATURE.fullmatch(header) if header is not None else None
    if match is None:
        raise Unverifiable("missing_signature")
    stamp, expected = match.group(1), match.group(2).encode()
    if abs(int(now.timestamp()) - int(stamp)) > CALENDLY_TOLERANCE:
        raise Unverifiable("stale_signature")
    payload = parse_object(body)
    for basis in ("raw", "canonical"):
        signed = body if basis == "raw" else tally_canonical(body)
        message = stamp.encode() + b"." + signed
        matched = False
        for secret in secrets:
            computed = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest().encode()
            matched = hmac.compare_digest(computed, expected) | matched
        if matched:
            return payload
    raise Unverifiable("invalid_signature")


CALENDLY_USER = re.compile(r"https://api[.]calendly[.]com/users/([A-Za-z0-9-]{1,64})")


# Record one verified Calendly delivery as a booking event of the source (015-D store): the
# subscription's creator must be the connected user, else the delivery is refused and recorded;
# the booking links a visitor only through the embed's continuity handoff (021-A2.2).
def receive_calendly(
    session: Session, source: IntegrationSource, payload: Mapping[str, Any], digest: str
) -> str:
    connection = (
        session.get(ConnectorConnection, source.connection_id) if source.connection_id else None
    )
    creator = payload.get("created_by")
    match = CALENDLY_USER.fullmatch(creator) if isinstance(creator, str) else None
    if connection is None or match is None or match.group(1) != connection.external_account_id:
        received = lock_client(session, source.client_id)
        if _delivered(session, source, digest):
            return "duplicate"
        return _record(session, source, digest, received, "invalid", "form_mismatch")
    return receive_booking(session, source, payload, digest)


def _require_live(session: Session, source: IntegrationSource) -> None:
    if live_source(session, source.kind, source.public_key) is None:
        raise IntegrationError("integration_unavailable", 503)
