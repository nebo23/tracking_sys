"""ManyChat External Requests and their referrals (specification 021-A5, D-138 (3), D-143).

A ManyChat source is an integration source of the kind manychat. Connect issues its key (mck_
and 43 characters) once, seals it under the D-025 keyring and never shows it again; a replaced
key stays valid for 24 hours. A flow's External Request carries the key in X-Connect-Key and a
JSON object built by the flow's author. Nothing proves that ManyChat or Meta originated a
request: the key proves only that the sender holds it, so the source is labelled a custom sender.

The intake reads only event_key (the flow's stable reference of one referral), flow, campaign,
content, ad_id and ts_ref. Every repeat of an event_key is a duplicate for as long as its
referral row is kept (395 days, WA-12), because the row is unique per source and keyed digest of
the event_key, and the client's privacy lock orders concurrent repeats. A referral never names a
person (D-068); it becomes a lead only through a one-time form reference (021-A3.0, D-129) of a
visitor with attribution consent, through the same 004 admission as Tally and ClickFunnels.
Nothing here calls ManyChat, reads its API or sends a message.
"""

import hmac
import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4, uuid5

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import Settings
from app.integrations.bookings import FORM_REFERENCE, Invalid
from app.models import IntegrationSource, ManychatReferral
from app.privacy.collection import contains_card_number
from app.security import keyed_digest
from app.services.collection import lock_client
from app.services.integrations import Unverifiable, _form_lead, _record

KEY_PREFIX = "mck_"
KEY = re.compile(r"mck_[A-Za-z0-9_-]{43}")
KEY_HEADER = "x-connect-key"
EVENT_KEY_MAX = 128
LABEL_MAX = 100
AD_ID = re.compile(r"[1-9][0-9]{0,31}")
# The same personal-data guards as other free text the platform accepts (002 declarations, 015
# deals): an email address, or a phone number in international form.
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_PHONE = re.compile(r"\+\s*\d(?:[\s().-]*\d){7,14}")
DIGEST_PURPOSE = "manychat-event"
MANYCHAT_EVENT_NAMESPACE = UUID("5c2e8f14-7a93-5d06-b1c4-2e9f6a0d3b57")
REPORT_DAYS = 92
REPORT_GROUPS = 500


@dataclass(frozen=True)
class Referral:
    # The flow's stable reference; held for the request only and stored as a keyed digest.
    event_key: str
    flow: str | None
    campaign: str | None
    content: str | None
    ad_id: str | None
    # The one-time form reference of a visitor (D-129), or None.
    reference: str | None


def verify_key(header: str | None, keys: list[str]) -> None:
    """Accept the request only when its key equals one of the source's live keys.

    Every live key is compared in constant time, and a missing, malformed or wrong key raises
    Unverifiable, which the route answers with the same 401 as an unknown source.
    """
    if header is None or KEY.fullmatch(header) is None:
        raise Unverifiable("missing_key")
    offered = header.encode()
    matched = False
    for key in keys:
        matched = hmac.compare_digest(key.encode(), offered) | matched
    if not matched:
        raise Unverifiable("invalid_key")


def _absent(value: Any) -> bool:
    # A flow may insert an empty value for a field without one; it counts as absent.
    return value is None or value == ""


def _event_key(value: Any) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    # Never checked against the email, phone or card rules: the flow chooses its own reference,
    # which is kept only as a keyed digest.
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= EVENT_KEY_MAX
        or not value.isprintable()
        or any(character.isspace() for character in value)
    ):
        raise Invalid("invalid_submission")
    return value


def _label(value: Any) -> str | None:
    if _absent(value):
        return None
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= LABEL_MAX
        or value != value.strip()
        or not value.isprintable()
        or _EMAIL.search(value)
        or _PHONE.search(value)
        or contains_card_number(value)
    ):
        raise Invalid("invalid_submission")
    return value


def _ad_id(value: Any) -> str | None:
    if _absent(value):
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    # Never checked against the card rule: a 16-digit ad ID can pass the Luhn check.
    if not isinstance(value, str) or AD_ID.fullmatch(value) is None:
        raise Invalid("invalid_submission")
    return value


def parse_referral(body: bytes) -> Referral:
    """The referral fields of one verified request; every other field is ignored.

    Raises Invalid when the body is not a JSON object, event_key is missing or malformed, or an
    optional field has another type or shape. A ts_ref that is not an issued form reference is
    treated as absent, as for the form tools (D-129): a token is never read from it.
    """
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError) as error:
        raise Invalid("invalid_submission") from error
    if not isinstance(payload, dict):
        raise Invalid("invalid_submission")
    value = payload.get("ts_ref")
    return Referral(
        event_key=_event_key(payload.get("event_key")),
        flow=_label(payload.get("flow")),
        campaign=_label(payload.get("campaign")),
        content=_label(payload.get("content")),
        ad_id=_ad_id(payload.get("ad_id")),
        reference=value if isinstance(value, str) and FORM_REFERENCE.fullmatch(value) else None,
    )


def event_digest(settings: Settings, source_id: UUID, event_key: str) -> str:
    """The keyed digest of one event_key of one source; it cannot be reversed to the key."""
    return keyed_digest(settings, DIGEST_PURPOSE, f"{source_id}:{event_key}")


def receive_manychat(
    session: Session,
    settings: Settings,
    source: IntegrationSource,
    body: bytes,
    delivery: str,
) -> str:
    """Record one verified request under the client's privacy lock and return its outcome.

    An unreadable request is recorded as invalid under the digest of its body, so a corrected
    request with the same event_key is accepted once later, while an identical one counts once.
    A readable request inserts its referral; when the source already holds that event_key the
    request is a duplicate and stores nothing, whatever its body and however long ago the first
    delivery row was deleted. A new referral with a redeemable ts_ref becomes one trusted
    lead_signal whose event ID is derived from the digest, so a retry never makes a second lead.
    """
    received = lock_client(session, source.client_id)
    try:
        referral = parse_referral(body)
    except Invalid:
        return _record(session, source, delivery, received, "invalid", "invalid_submission")
    digest = event_digest(settings, source.id, referral.event_key)
    inserted = session.scalar(
        insert(ManychatReferral)
        .values(
            id=uuid4(),
            agency_id=source.agency_id,
            client_id=source.client_id,
            source_id=source.id,
            event_digest=digest,
            received_at=received,
            flow=referral.flow,
            campaign=referral.campaign,
            content=referral.content,
            ad_id=referral.ad_id,
        )
        .on_conflict_do_nothing(constraint="uq_manychat_referrals_event")
        .returning(ManychatReferral.id)
    )
    if inserted is None:
        return "duplicate"
    event_id = uuid5(MANYCHAT_EVENT_NAMESPACE, f"{source.id}:{digest}")
    return _form_lead(
        session, settings, source, referral.reference, received, event_id, digest, received, None
    )


def referrals_view(
    session: Session, agency_id: UUID, client_id: UUID, since: date, until: date
) -> dict[str, Any]:
    """A client's ManyChat referrals over UTC days since..until (until excluded, 1 to 92 days)."""
    if until <= since or (until - since) > timedelta(days=REPORT_DAYS):
        raise ValueError("Use a range of 1 to 92 days.")
    start = datetime(since.year, since.month, since.day, tzinfo=UTC)
    end = datetime(until.year, until.month, until.day, tzinfo=UTC)
    scope = (
        ManychatReferral.agency_id == agency_id,
        ManychatReferral.client_id == client_id,
        ManychatReferral.received_at >= start,
        ManychatReferral.received_at < end,
    )
    total = session.scalar(select(func.count()).select_from(ManychatReferral).where(*scope))
    columns = (
        ManychatReferral.flow,
        ManychatReferral.campaign,
        ManychatReferral.content,
        ManychatReferral.ad_id,
    )
    rows = session.execute(
        select(*columns, func.count())
        .where(*scope)
        .group_by(*columns)
        .order_by(func.count().desc(), *(column.asc().nulls_first() for column in columns))
        .limit(REPORT_GROUPS + 1)
    ).all()
    return {
        "since": since,
        "until": until,
        "total": total,
        "groups": [
            {"flow": flow, "campaign": campaign, "content": content, "ad_id": ad, "referrals": n}
            for flow, campaign, content, ad, n in rows[:REPORT_GROUPS]
        ],
        "truncated": len(rows) > REPORT_GROUPS,
    }
