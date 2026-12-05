"""Stripe payments: signature, events, mapping and bounded reads (specification 021-A6.1).

GP-04 and WA-7 (D-122); facts from Stripe's official pages read on 2026-12-01
(specs/021-growth-backlog/fact-sheet-021-a6-1-stripe.md). Nothing here logs a body, key or answer.

verify() checks Stripe-Signature: a t within TOLERANCE of Connect's clock and a v1 that is the hex
HMAC-SHA256 of "t.raw body" under one of the source's live signing secrets, compared in constant
time; v0 and the debug entries are ignored. Stripe signs the whole body, so every field of a
verified event is trusted. map_event() and map_object() turn a charge, refund or dispute into one
007-A posting or a closed outcome:
- a test-mode object (livemode false) posts nothing (GP-04);
- a captured, paid and succeeded charge is one sale of its captured amount;
- a succeeded refund adjusts its own charge;
- a dispute is held until it closes, and only a lost dispute posts, as a chargeback of its charge.
The posting's delivery ID is the object ID with a digest of the posted state, never the event ID,
so a repeated event, Stripe's rare second event for one change and the same object read back
store nothing new. Customers, payment methods, billing details, metadata and descriptions are
never read.

StripeReader lists the charges, refunds and disputes created in a window with a restricted key
(GET /v1/charges, /v1/refunds, /v1/disputes; 100 a page, starting_after), a bounded number of
pages each.
"""

import hashlib
import hmac
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from app.advertising.currencies import EXPONENTS
from app.ledger import Currency, EvidenceClass, Money, OperationKind
from app.payments.paymob import Mapped, Posting

API = "https://api.stripe.com"
API_VERSION = "2026-11-18.endive"
TOLERANCE = 300
TIMEOUT = 20
PAGE = 100
SOURCE_ACCOUNT = "stripe"
SIGNING_SECRET = re.compile(r"whsec_[!-~]{16,250}")
READ_KEY = re.compile(r"rk_(test|live)_[A-Za-z0-9]{10,240}")
OBJECT_ID = re.compile(r"[A-Za-z0-9_]{1,128}")
EVENT_ID = re.compile(r"evt_[A-Za-z0-9]{1,124}")
TIMESTAMP = re.compile(r"[0-9]{1,12}")
SIGNATURE = re.compile(r"[0-9a-f]{64}")
# Stripe's amounts are in the currency's minor unit; for ISK and UGX the minor unit is not the
# ISO one ("the decimal amount is always 00"), and three-decimal currencies are not documented on
# the page read, so only the ISO zero- and two-decimal currencies other than those two are taken.
UNEVEN = frozenset({"ISK", "UGX"})
CHARGE_EVENTS = frozenset({"charge.succeeded", "charge.captured"})
REFUND_EVENTS = frozenset({"refund.created", "refund.updated", "refund.failed"})
DISPUTE_EVENTS = frozenset({"charge.dispute.created", "charge.dispute.closed"})
# The events the setup steps ask the merchant to send.
EVENTS = (*sorted(CHARGE_EVENTS), *sorted(REFUND_EVENTS), *sorted(DISPUTE_EVENTS))
DISPUTE_CLOSED = frozenset({"won", "warning_closed", "prevented"})
Resource = Literal["charges", "refunds", "disputes"]


class Unverifiable(ValueError):
    """The delivery cannot be verified; the route answers 401 and stores nothing."""


class ReadRefused(Exception):
    """Stripe refused the restricted key (401 or 403)."""


class ReadUnavailable(Exception):
    """Stripe throttled the read or did not answer; nothing was stored from this page on."""


@dataclass(frozen=True)
class StripeEvent:
    event_id: str
    type: str
    livemode: bool
    item: Mapping[str, Any]
    delivery_digest: str


def _header(value: str | None) -> tuple[str, list[str]]:
    if not value:
        raise Unverifiable("missing_signature")
    stamp, signatures = None, []
    for element in value.split(","):
        key, _, item = element.strip().partition("=")
        if key == "t" and stamp is None:
            stamp = item
        elif key == "v1":
            signatures.append(item)
    if stamp is None or not TIMESTAMP.fullmatch(stamp) or not signatures:
        raise Unverifiable("missing_signature")
    return stamp, signatures


# Verify one delivery and return its event. The timestamp is checked after a signature matched,
# as Stripe's steps say; every secret and every v1 entry is compared.
def verify(body: bytes, header: str | None, secrets: Iterable[str], now: datetime) -> StripeEvent:
    stamp, signatures = _header(header)
    matched = False
    for secret in secrets:
        expected = hmac.new(
            secret.encode(), stamp.encode() + b"." + body, hashlib.sha256
        ).hexdigest()
        for signature in signatures:
            if SIGNATURE.fullmatch(signature):
                matched = hmac.compare_digest(expected, signature) | matched
    if not matched:
        raise Unverifiable("invalid_signature")
    if abs(int(now.timestamp()) - int(stamp)) > TOLERANCE:
        raise Unverifiable("stale_signature")
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError) as error:
        raise Unverifiable("invalid_body") from error
    if not isinstance(payload, dict):
        raise Unverifiable("invalid_body")
    data = payload.get("data")
    item = data.get("object") if isinstance(data, dict) else None
    event_id, kind = payload.get("id"), payload.get("type")
    if (
        not isinstance(item, dict)
        or not (isinstance(event_id, str) and EVENT_ID.fullmatch(event_id))
        or not isinstance(kind, str)
        or not isinstance(payload.get("livemode"), bool)
    ):
        raise Unverifiable("invalid_body")
    digest = hashlib.sha256(f"stripe:v1:{event_id}".encode()).hexdigest()
    return StripeEvent(event_id, kind, payload["livemode"], item, digest)


def _id(value: Any) -> str | None:
    return value if isinstance(value, str) and OBJECT_ID.fullmatch(value) else None


def _money(amount: Any, code: Any) -> Money | None:
    if isinstance(amount, bool) or not isinstance(amount, int) or not 0 < amount < 2**63:
        return None
    if not isinstance(code, str) or code != code.lower() or len(code) != 3:
        return None
    upper = code.upper()
    exponent = EXPONENTS.get(upper)
    if exponent not in (0, 2) or upper in UNEVEN:
        return None
    return Money(amount, Currency(upper, exponent))


# Why an amount could not be read: its currency is not taken, or the amount itself is not usable.
def _amount_reason(code: Any) -> str:
    return "invalid_amount" if _money(1, code) is not None else "unsupported_currency"


def _time(value: Any) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value < 10**11:
        return None
    return datetime.fromtimestamp(value, UTC)


def delivery_id(operation_id: str, state: dict[str, Any]) -> str:
    canonical = json.dumps(state, sort_keys=True, separators=(",", ":"))
    return f"stripe:{operation_id}:{hashlib.sha256(canonical.encode()).hexdigest()[:32]}"


def _posting(
    kind: OperationKind,
    operation: str,
    money: Money,
    effective: datetime,
    parent: str | None,
    charge: str,
) -> Mapped:
    classification = (
        EvidenceClass.CONFIRMED_CAPTURE
        if kind is OperationKind.SALE
        else EvidenceClass.CONFIRMED_ADJUSTMENT
    )
    state = {
        "kind": kind.value,
        "classification": classification.value,
        "minor": money.minor,
        "currency": money.currency.code,
        "exponent": money.currency.exponent,
        "effective_at": effective.isoformat(timespec="microseconds"),
        "parent": parent,
    }
    return Mapped(
        "stored",
        None,
        Posting(
            delivery_id(operation, state),
            SOURCE_ACCOUNT,
            operation,
            kind,
            classification,
            money,
            effective,
            parent,
            None,
            f"stripe:{charge}",
        ),
    )


def map_charge(item: Mapping[str, Any]) -> Mapped:
    if item.get("livemode") is not True:
        return Mapped("test_mode", None)
    charge = _id(item.get("id"))
    if charge is None:
        return Mapped("unmapped", "unsupported_state")
    status = item.get("status")
    if status == "pending":
        return Mapped("not_posted", "pending")
    if status != "succeeded" or item.get("paid") is not True:
        return Mapped("not_posted", "failed")
    if item.get("captured") is not True:
        return Mapped("not_posted", "authorization")
    money = _money(item.get("amount_captured"), item.get("currency"))
    effective = _time(item.get("created"))
    if money is None:
        return Mapped("unmapped", _amount_reason(item.get("currency")))
    if effective is None:
        return Mapped("unmapped", "invalid_time")
    return _posting(OperationKind.SALE, charge, money, effective, None, charge)


# A refund object carries no livemode of its own: the caller sets it from the event or the key.
def map_refund(item: Mapping[str, Any]) -> Mapped:
    if item.get("livemode") is not True:
        return Mapped("test_mode", None)
    refund, charge = _id(item.get("id")), _id(item.get("charge"))
    if refund is None or charge is None or refund == charge:
        return Mapped("unmapped", "invalid_parent")
    status = item.get("status")
    if status in ("pending", "requires_action"):
        return Mapped("not_posted", "pending")
    if status != "succeeded":
        return Mapped("not_posted", "failed")
    money = _money(item.get("amount"), item.get("currency"))
    effective = _time(item.get("created"))
    if money is None:
        return Mapped("unmapped", _amount_reason(item.get("currency")))
    if effective is None:
        return Mapped("unmapped", "invalid_time")
    return _posting(OperationKind.REFUND, refund, money, effective, charge, charge)


def map_dispute(item: Mapping[str, Any]) -> Mapped:
    if item.get("livemode") is not True:
        return Mapped("test_mode", None)
    dispute, charge = _id(item.get("id")), _id(item.get("charge"))
    if dispute is None or charge is None or dispute == charge:
        return Mapped("unmapped", "invalid_parent")
    status = item.get("status")
    if status in DISPUTE_CLOSED:
        return Mapped("not_posted", "dispute_closed")
    if status != "lost":
        return Mapped("not_posted", "dispute_held")
    money = _money(item.get("amount"), item.get("currency"))
    effective = _time(item.get("created"))
    if money is None:
        return Mapped("unmapped", _amount_reason(item.get("currency")))
    if effective is None:
        return Mapped("unmapped", "invalid_time")
    return _posting(OperationKind.CHARGEBACK, dispute, money, effective, charge, charge)


MAPPERS: dict[Resource, Callable[[Mapping[str, Any]], Mapped]] = {
    "charges": map_charge,
    "refunds": map_refund,
    "disputes": map_dispute,
}


# One verified event: test mode first, then its object by the event's type. The event's
# livemode decides for every object, since a refund object carries none of its own.
def map_event(event: StripeEvent) -> Mapped:
    if not event.livemode:
        return Mapped("test_mode", None)
    item = {**event.item, "livemode": True}
    if event.type in CHARGE_EVENTS:
        return map_charge(item)
    if event.type in REFUND_EVENTS:
        return map_refund(item)
    if event.type in DISPUTE_EVENTS:
        return map_dispute(item)
    return Mapped("unmapped", "unsupported_event")


@dataclass
class Reply:
    status: int
    body: object
    headers: Mapping[str, str] = field(default_factory=dict)


# Send one request. A network failure is ReadUnavailable and carries neither URL nor answer.
def http_send(
    method: str,
    url: str,
    headers: Mapping[str, str],
    body: bytes | None,
    timeout: float = TIMEOUT,
) -> Reply:
    request = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ReadUnavailable() from None
    try:
        parsed = json.loads(raw or b"{}")
    except ValueError:
        parsed = {}
    return Reply(status, parsed)


Transport = Callable[[str, str, Mapping[str, str], bytes | None], Reply]


@dataclass(frozen=True)
class Page:
    items: list[Mapping[str, Any]]
    truncated: bool


class StripeReader:
    """Lists one resource's objects created since a moment, read-only, a bounded number of pages."""

    def __init__(self, key: str, *, transport: Transport | None = None, pages: int = 10) -> None:
        self._key, self._transport, self._pages = key, transport, pages

    def __repr__(self) -> str:
        return "StripeReader()"

    def _get(self, path: str, query: Mapping[str, str]) -> Reply:
        headers = {
            "Authorization": f"Bearer {self._key}",
            "Stripe-Version": API_VERSION,
            "Accept": "application/json",
        }
        url = f"{API}{path}?{urllib.parse.urlencode(query)}"
        return (self._transport or http_send)("GET", url, headers, None)

    def list(self, resource: Resource, since: datetime) -> Page:
        items: list[Mapping[str, Any]] = []
        after: str | None = None
        for _ in range(self._pages):
            query = {"limit": str(PAGE), "created[gte]": str(int(since.timestamp()))}
            if after is not None:
                query["starting_after"] = after
            reply = self._get(f"/v1/{resource}", query)
            if reply.status in (401, 403):
                raise ReadRefused()
            if reply.status >= 400:
                raise ReadUnavailable()
            body = reply.body if isinstance(reply.body, dict) else {}
            data = body.get("data")
            if not isinstance(data, list):
                raise ReadUnavailable()
            page = [item for item in data if isinstance(item, dict)]
            items.extend(page)
            last = _id(page[-1].get("id")) if page else None
            if body.get("has_more") is not True or last is None:
                return Page(items, False)
            after = last
        return Page(items, True)


def objects(reader: StripeReader, since: datetime) -> Iterator[tuple[Resource, Page]]:
    for resource in ("charges", "refunds", "disputes"):
        yield resource, reader.list(resource, since)
