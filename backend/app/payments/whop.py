"""Whop payments: Standard Webhooks signature, events, mapping and bounded reads (021-A6.2).

GP-04 and WA-8 (D-122). The facts come from Whop's official pages, read on 2026-12-01 and again on
2026-12-04 (specs/021-growth-backlog/fact-sheet-021-a6-2-whop.md). Nothing here logs a body,
secret, key or answer.

verify() checks the Standard Webhooks headers Whop sends:
- a webhook-id;
- a numeric webhook-timestamp within TOLERANCE of Connect's clock;
- a webhook-signature holding at least one "v1,<base64>" entry. The entry must equal the
  HMAC-SHA256 of "webhook-id.webhook-timestamp.raw body" under one of the source's live ws_
  secrets, used exactly as Whop gives it (its text is the key), compared in constant time.
  Several space-separated entries are accepted, as when a secret rolls.
Whop signs the whole body, so every field of a verified event is trusted.

map_event() turns a verified event into one 007-A posting or a closed outcome:
- No Whop event says that it comes from the sandbox, so the source's environment decides: every
  event of a sandbox source is test_mode and posts nothing (WA-8).
- The event's account must be the source's business, or nothing posts (account_mismatch). That
  is account_id, or company_id for a webhook pinned before 2026-08-14. A payment's own
  account_id must be the source's business too.
- payment.succeeded with status paid is one sale of its total, converted exactly from its
  decimal string. Other payment events and states post nothing.
- A succeeded refund adjusts its own payment.
- A dispute is held until it closes. Only a lost dispute posts: a chargeback of the disputed
  amount against its payment.
- Membership events and every other type never post money (unsupported_event).
The posting's delivery ID is the object ID with a digest of the posted state, never the
webhook-id. So a retry, a second event for one change and the same payment read back store
nothing new. Buyers, emails, memberships, products, plans, shipping addresses, payment methods,
fees and metadata are never read.

WhopReader lists the payments created since a moment with the Account API key on the source's
environment's host: GET /payments with first=100 and after=page_info.end_cursor, for a bounded
number of pages. It shares the HTTP plumbing and read errors of app.payments.stripe.
"""

import base64
import hashlib
import hmac
import json
import re
import urllib.parse
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from app.advertising.currencies import EXPONENTS
from app.ledger import Currency, EvidenceClass, Money, OperationKind
from app.payments.paymob import Mapped, Posting
from app.payments.stripe import Page, ReadRefused, ReadUnavailable, Reply, Transport, http_send

Environment = Literal["live", "sandbox"]
ENVIRONMENTS: tuple[Environment, ...] = ("live", "sandbox")
HOSTS: dict[str, str] = {
    "live": "https://api.whop.com/api/v1",
    "sandbox": "https://sandbox-api.whop.com/api/v1",
}
TOLERANCE = 300
PAGE = 100
MAX_SIGNATURE_HEADER = 2048
# The Standard Webhooks headers Whop sends with every delivery.
HEADERS = ("webhook-id", "webhook-timestamp", "webhook-signature")
MAX_CURSOR = 512
SOURCE_ACCOUNT = "whop"
SIGNING_SECRET = re.compile(r"ws_[!-~]{8,250}")
API_KEY = re.compile(r"[!-~]{16,512}")
BUSINESS = re.compile(r"biz_[A-Za-z0-9]{1,60}")
PAYMENT_ID = re.compile(r"pay_[A-Za-z0-9_-]{1,120}")
REFUND_ID = re.compile(r"rf_[A-Za-z0-9_-]{1,120}")
DISPUTE_ID = re.compile(r"dspt_[A-Za-z0-9_-]{1,120}")
MESSAGE_ID = re.compile(r"[!-~]{1,256}")
TIMESTAMP = re.compile(r"[0-9]{1,12}")
SIGNATURE = re.compile(r"[A-Za-z0-9+/]{43}=")
DECIMAL = re.compile(r"[0-9]{1,24}(\.[0-9]{1,24})?")
# A payment event other than payment.succeeded never posts; its reason.
PAYMENT_EVENTS: dict[str, str | None] = {
    "payment.succeeded": None,
    "payment.created": "pending",
    "payment.pending": "pending",
    "payment.requires_action": "pending",
    "payment.authorized": "authorization",
    "payment.failed": "failed",
    "payment.canceled": "failed",
}
REFUND_EVENTS = frozenset({"refund.created", "refund.updated"})
DISPUTE_EVENTS = frozenset({"dispute.created", "dispute.updated"})
# The events the setup steps ask the merchant to send.
EVENTS = ("payment.succeeded", *sorted(REFUND_EVENTS), *sorted(DISPUTE_EVENTS))
PAYMENT_PENDING = frozenset({"draft", "open", "pending"})
PAYMENT_FAILED = frozenset({"void", "uncollectible", "unresolved"})
REFUND_PENDING = frozenset({"pending", "requires_action"})
REFUND_FAILED = frozenset({"failed", "canceled"})
DISPUTE_CLOSED = frozenset({"won", "warning_closed", "prevented"})


class Unverifiable(ValueError):
    """The delivery cannot be verified; the route answers 401 and stores nothing."""


@dataclass(frozen=True)
class WhopEvent:
    message_id: str
    type: str
    # The receiving business of the envelope: account_id, or company_id for an older pin.
    account: str | None
    item: Mapping[str, Any]
    delivery_digest: str


def _signatures(value: str | None) -> list[str]:
    if not value or len(value) > MAX_SIGNATURE_HEADER:
        raise Unverifiable("missing_signature")
    found = []
    for entry in value.split(" "):
        version, separator, signature = entry.partition(",")
        if separator and version == "v1":
            found.append(signature)
    if not found:
        raise Unverifiable("missing_signature")
    return found


# Verify one delivery and return its event. The timestamp is checked after a signature matched,
# as for Stripe; every secret and every v1 entry is compared.
def verify(
    body: bytes, headers: Mapping[str, str | None], secrets: Iterable[str], now: datetime
) -> WhopEvent:
    message_id, stamp = headers.get("webhook-id"), headers.get("webhook-timestamp")
    if not isinstance(message_id, str) or not MESSAGE_ID.fullmatch(message_id):
        raise Unverifiable("missing_signature")
    if not isinstance(stamp, str) or not TIMESTAMP.fullmatch(stamp):
        raise Unverifiable("missing_signature")
    signatures = _signatures(headers.get("webhook-signature"))
    signed = message_id.encode() + b"." + stamp.encode() + b"." + body
    matched = False
    for secret in secrets:
        digest = hmac.new(secret.encode(), signed, hashlib.sha256).digest()
        expected = base64.b64encode(digest).decode()
        for signature in signatures:
            if SIGNATURE.fullmatch(signature):
                matched = hmac.compare_digest(expected, signature) | matched
    if not matched:
        raise Unverifiable("invalid_signature")
    if abs(int(now.timestamp()) - int(stamp)) > TOLERANCE:
        raise Unverifiable("stale_signature")
    try:
        # Exact decimals: a dispute's amount is a JSON number in whole units.
        payload = json.loads(body, parse_float=Decimal)
    except (ValueError, UnicodeDecodeError, RecursionError) as error:
        raise Unverifiable("invalid_body") from error
    if not isinstance(payload, dict):
        raise Unverifiable("invalid_body")
    kind, item = payload.get("type"), payload.get("data")
    if not isinstance(kind, str) or not isinstance(item, dict):
        raise Unverifiable("invalid_body")
    account = payload.get("account_id", payload.get("company_id"))
    digest = hashlib.sha256(f"whop:v1:{message_id}".encode()).hexdigest()
    return WhopEvent(message_id, kind, account if isinstance(account, str) else None, item, digest)


def _id(value: Any, pattern: re.Pattern[str]) -> str | None:
    return value if isinstance(value, str) and pattern.fullmatch(value) else None


# The ISO zero- and two-decimal currencies only (WA-8); Whop's codes are lowercase.
def _currency(code: Any) -> Currency | None:
    if not isinstance(code, str) or code != code.lower() or len(code) != 3:
        return None
    exponent = EXPONENTS.get(code.upper())
    if exponent not in (0, 2):
        return None
    return Currency(code.upper(), exponent)


# An exact amount in major units as minor units, or None: a decimal string of a money object, or
# a JSON number (parsed as Decimal) of a dispute. Nothing is rounded.
def _minor(value: Any, currency: Currency, *, number: bool) -> int | None:
    if number:
        if isinstance(value, bool) or not isinstance(value, int | Decimal | float):
            return None
        try:
            amount = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
        except InvalidOperation:
            return None
    else:
        if not isinstance(value, str) or not DECIMAL.fullmatch(value):
            return None
        amount = Decimal(value)
    if not amount.is_finite():
        return None
    if amount <= 0 or amount.adjusted() + currency.exponent > 18:
        return None
    # Decimal arithmetic rounds to the active context. Inspect the coefficient directly
    # so sub-minor digits cannot disappear, even on a long input.
    digits = amount.as_tuple().digits
    shift = int(amount.as_tuple().exponent) + currency.exponent
    if shift < 0:
        if -shift >= len(digits) or any(digits[shift:]):
            return None
        digits = digits[:shift]
    minor = int("".join(map(str, digits))) * 10 ** max(shift, 0)
    return minor if 0 < minor < 2**63 else None


# A Whop money object (amount as an exact decimal string, currency, decimals) as Money, or the
# reason it cannot be read. Its decimals must agree with the currency's exponent.
def _money(value: Any) -> tuple[Money | None, str]:
    if not isinstance(value, Mapping):
        return None, "invalid_amount"
    currency = _currency(value.get("currency"))
    if currency is None:
        return None, "unsupported_currency"
    decimals = value.get("decimals")
    if isinstance(decimals, bool) or decimals != currency.exponent:
        return None, "invalid_amount"
    minor = _minor(value.get("amount"), currency, number=False)
    if minor is None:
        return None, "invalid_amount"
    return Money(minor, currency), ""


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not 10 <= len(value) <= 40:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return moment.astimezone(UTC)


def delivery_id(operation_id: str, state: dict[str, Any]) -> str:
    canonical = json.dumps(state, sort_keys=True, separators=(",", ":"))
    return f"whop:{operation_id}:{hashlib.sha256(canonical.encode()).hexdigest()[:32]}"


def _posting(
    kind: OperationKind,
    operation: str,
    money: Money,
    effective: datetime,
    parent: str | None,
    payment: str,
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
            f"whop:{payment}",
        ),
    )


# A payment of the source's business: paid is one sale of its total, effective when the money was
# collected (paid_at, or created_at when Whop gives no paid_at).
def map_payment(item: Mapping[str, Any], business: str) -> Mapped:
    payment = _id(item.get("id"), PAYMENT_ID)
    if payment is None:
        return Mapped("unmapped", "unsupported_state")
    if item.get("account_id") != business:
        return Mapped("unmapped", "account_mismatch")
    status = item.get("status")
    if status == "authorized":
        return Mapped("not_posted", "authorization")
    if status in PAYMENT_PENDING:
        return Mapped("not_posted", "pending")
    if status in PAYMENT_FAILED:
        return Mapped("not_posted", "failed")
    if status != "paid":
        return Mapped("unmapped", "unsupported_state")
    money, reason = _money(item.get("total"))
    if money is None:
        return Mapped("unmapped", reason)
    paid = item.get("paid_at")
    effective = _time(paid if paid is not None else item.get("created_at"))
    if effective is None:
        return Mapped("unmapped", "invalid_time")
    return _posting(OperationKind.SALE, payment, money, effective, None, payment)


def map_refund(item: Mapping[str, Any]) -> Mapped:
    refund, payment = _id(item.get("id"), REFUND_ID), _id(item.get("payment_id"), PAYMENT_ID)
    if refund is None or payment is None:
        return Mapped("unmapped", "invalid_parent")
    status = item.get("status")
    if status in REFUND_PENDING:
        return Mapped("not_posted", "pending")
    if status in REFUND_FAILED:
        return Mapped("not_posted", "failed")
    if status != "succeeded":
        return Mapped("unmapped", "unsupported_state")
    money, reason = _money(item.get("amount"))
    if money is None:
        return Mapped("unmapped", reason)
    effective = _time(item.get("created_at"))
    if effective is None:
        return Mapped("unmapped", "invalid_time")
    return _posting(OperationKind.REFUND, refund, money, effective, payment, payment)


def map_dispute(item: Mapping[str, Any]) -> Mapped:
    dispute = _id(item.get("id"), DISPUTE_ID)
    parent = item.get("payment")
    payment = _id(parent.get("id"), PAYMENT_ID) if isinstance(parent, Mapping) else None
    if dispute is None or payment is None:
        return Mapped("unmapped", "invalid_parent")
    status = item.get("status")
    if status in DISPUTE_CLOSED:
        return Mapped("not_posted", "dispute_closed")
    if status != "lost":
        return Mapped("not_posted", "dispute_held")
    currency = _currency(item.get("currency"))
    if currency is None:
        return Mapped("unmapped", "unsupported_currency")
    # The disputed amount is a number in whole units of its currency.
    minor = _minor(item.get("amount"), currency, number=True)
    if minor is None:
        return Mapped("unmapped", "invalid_amount")
    effective = _time(item.get("created_at"))
    if effective is None:
        return Mapped("unmapped", "invalid_time")
    return _posting(
        OperationKind.CHARGEBACK, dispute, Money(minor, currency), effective, payment, payment
    )


# One verified event of a source bound to `business` in `environment`: the sandbox first, then
# the binding, then the object by the event's type.
def map_event(event: WhopEvent, business: str, environment: str) -> Mapped:
    if environment != "live":
        return Mapped("test_mode", None)
    if event.account != business:
        return Mapped("unmapped", "account_mismatch")
    if event.type in PAYMENT_EVENTS:
        reason = PAYMENT_EVENTS[event.type]
        return map_payment(event.item, business) if reason is None else Mapped("not_posted", reason)
    if event.type in REFUND_EVENTS:
        return map_refund(event.item)
    if event.type in DISPUTE_EVENTS:
        return map_dispute(event.item)
    return Mapped("unmapped", "unsupported_event")


# A payment read back with the source's key, mapped as payment.succeeded (WA-8).
def map_read(item: Mapping[str, Any], business: str, environment: str) -> Mapped:
    if environment != "live":
        return Mapped("test_mode", None)
    return map_payment(item, business)


class WhopReader:
    """Lists the payments created since a moment, read-only, a bounded number of pages."""

    def __init__(
        self,
        key: str,
        environment: str,
        *,
        transport: Transport | None = None,
        pages: int = 10,
    ) -> None:
        self._key, self._host = key, HOSTS[environment]
        self._transport, self._pages = transport, pages

    def __repr__(self) -> str:
        return "WhopReader()"

    def _get(self, path: str, query: Mapping[str, str]) -> Reply:
        headers = {
            "Authorization": f"Bearer {self._key}",
            "Accept": "application/json",
            "Api-Version-Date": "2026-08-14",
        }
        url = f"{self._host}{path}?{urllib.parse.urlencode(query)}"
        return (self._transport or http_send)("GET", url, headers, None)

    def confirms_payment(self, payment: str, business: str) -> bool:
        reply = self._get(f"/payments/{payment}", {})
        if reply.status == 404:
            return False
        if reply.status != 200 or not isinstance(reply.body, dict):
            raise ReadUnavailable()
        return reply.body.get("id") == payment and reply.body.get("account_id") == business

    def payments(self, since: datetime) -> Page:
        items: list[Mapping[str, Any]] = []
        after: str | None = None
        created_after = since.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
        for _ in range(self._pages):
            query = {"first": str(PAGE), "created_after": created_after}
            if after is not None:
                query["after"] = after
            reply = self._get("/payments", query)
            if reply.status in (401, 403):
                raise ReadRefused()
            if reply.status >= 400:
                raise ReadUnavailable()
            body = reply.body if isinstance(reply.body, dict) else {}
            data = body.get("data")
            if not isinstance(data, list):
                raise ReadUnavailable()
            items.extend(item for item in data if isinstance(item, dict))
            info = body.get("page_info")
            info = info if isinstance(info, dict) else {}
            cursor = info.get("end_cursor")
            if info.get("has_next_page") is False:
                return Page(items, False)
            if info.get("has_next_page") is not True or not isinstance(cursor, str):
                return Page(items, True)
            if not 0 < len(cursor) <= MAX_CURSOR or cursor == after:
                return Page(items, True)
            after = cursor
        return Page(items, True)
