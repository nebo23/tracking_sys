"""The WooCommerce REST API contract (specification 021-B1.2, D-127 and D-141 (3)).

Shared by the live adapter (app.connectors.woocommerce) and its synthetic twin
(app.connectors.synthetic_woocommerce), following the fact sheet
(specs/021-growth-backlog/fact-sheet-021-b1-2-woocommerce.md, sources read 2026-12-06 and
2026-12-08):

- A store is named by its HTTPS address, normalized to https://host[/path]; the store key of its
  facts and evidence is the address without the scheme.
- Authorization is WooCommerce's /wc-auth/v1/authorize with scope read: the store posts the key
  to Connect's key route, and the browser returns with success and user_id (Connect's state).
  The key is used as HTTP Basic credentials over HTTPS only.
- Orders are read from wc/v3 by modified time, anchored on the last modified time read (the
  date filters are strict, at whole seconds, and the list is ordered by modified time and ID),
  never by page number. Refunds are read per order; the trash is read once per run.
- Only the allow-listed fields become facts: the order ID, status, currency, total, payment and
  modified times and the payment method as the gateway key; the refund ID, order, amount and
  time. Nothing else of an order is kept (no customer, address, line item or metadata).
- A WooCommerce state becomes a fact's kind, status and manual flag here, so that
  app.commerce.mapping.decide applies unchanged (section 5): processing or completed with a
  payment time succeeds, bank transfers and cheques as declared revenue; cash on delivery
  succeeds only when completed with a payment time (D-141 (3)); pending, on-hold and unpaid
  processing wait; failed and unpaid cancelled fail; any other status, and an order without a
  usable payment method, is unsupported.
- Webhooks are verified with the base64 HMAC-SHA256 of the raw body under the connection's own
  secret; they only bring a read forward.
"""

import base64
import binascii
import hashlib
import hmac
import ipaddress
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode, urlsplit

from app.connectors.contracts import ErrorKind, ProviderError, ProviderPage, ProviderRecord

ADAPTER_VERSION = "woocommerce-wc-v3-1"
API_PATH = "/wp-json/wc/v3"
AUTHORIZE_PATH = "/wc-auth/v1/authorize"
KEYS_PATH = "/connectors/woocommerce/keys"
APP_NAME = "Connect"
SCOPE = "read"
PAGE_ORDERS = 100
PAGE_REFUNDS = 100
REFUND_READS = 20
PAGE_SECONDS = 90.0
RUN_PAGES = 10
REQUEST_SECONDS = 30.0
MAX_ANSWER = 4 * 1024 * 1024
MAX_KEYS_BODY = 4096
MAX_WEBHOOK_BODY = 524_288
CONNECT_DAYS = 60
HISTORY_DAYS = 395
CURSOR_VERSION = "w1"
THROTTLE_DEFAULT = 60
PAID_STATUSES = frozenset({"processing", "completed"})
WAITING_STATUSES = frozenset({"pending", "on-hold", "processing"})
MANUAL_GATEWAYS = frozenset({"bacs", "cheque"})
CASH_ON_DELIVERY = "cod"
NO_GATEWAY = "none"
TOPICS = frozenset({"order.created", "order.updated", "order.deleted", "order.restored"})
GATEWAY = re.compile(r"[A-Za-z0-9_.-]{1,64}")
KEY = re.compile(r"ck_[A-Za-z0-9]{20,64}")
SECRET = re.compile(r"cs_[A-Za-z0-9]{20,64}")
STATE = re.compile(r"[A-Za-z0-9_-]{16,128}")
LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
SEGMENT = re.compile(r"[A-Za-z0-9._~-]{1,64}")
ADDRESS = re.compile(
    r"https://(?=.{1,120}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+"
    r"(/[A-Za-z0-9._~-]{1,64})*"
)


# The store address a person entered, as https://host[/path] in lower-case host, or None when
# it is not one (WB-2): HTTPS on the default port, a DNS name with at least two labels and a
# top-level label that is not all digits (no address literal), no user information, query or
# fragment, and a path of plain segments without dot segments or percent-encoding.
def normalize_address(value: object) -> str | None:
    if not isinstance(value, str) or not value.isascii() or len(value) > 256:
        return None
    text = value.strip()
    if any(char in text for char in "?#@\\%") or any(ord(char) <= 32 for char in text):
        return None
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() != "https" or port not in (None, 443) or parts.hostname is None:
        return None
    host = parts.hostname.lower().rstrip(".")
    labels = host.split(".")
    if len(labels) < 2 or not all(LABEL.fullmatch(label) for label in labels):
        return None
    if labels[-1].isdigit() or _is_address(host):
        return None
    segments = [segment for segment in parts.path.split("/") if segment]
    if any(segment in (".", "..") or not SEGMENT.fullmatch(segment) for segment in segments):
        return None
    address = "https://" + host + "".join(f"/{segment}" for segment in segments)
    return address if ADDRESS.fullmatch(address) else None


def _is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


# A stored address: exactly the normalized form, so the account check of a connect request and
# the adapter's own check agree (an address literal or a dot segment fits ADDRESS's shape).
def valid_address(value: object) -> bool:
    return isinstance(value, str) and normalize_address(value) == value


# The store key of a normalized address: its host and path, without the scheme.
def store_key(address: str) -> str:
    return address.removeprefix("https://")


def address_of(key: str) -> str:
    return "https://" + key


def host_of(address: str) -> str:
    return store_key(address).split("/", 1)[0]


# The origin of Connect's callback address (scheme, host and port), where the key route lives.
def origin_of(redirect_uri: str) -> str:
    parts = urlsplit(redirect_uri)
    return f"{parts.scheme}://{parts.netloc}"


def authorize_url(base: str, *, state: str, return_url: str, callback_url: str) -> str:
    query = {
        "app_name": APP_NAME,
        "scope": SCOPE,
        "user_id": state,
        "return_url": return_url,
        "callback_url": callback_url,
    }
    return f"{base}{AUTHORIZE_PATH}?{urlencode(query)}"


# The key WooCommerce posts to the key route (fact sheet section 1).
@dataclass(frozen=True, repr=False)
class KeyDelivery:
    state: str
    consumer_key: str
    consumer_secret: str

    def __repr__(self) -> str:
        return "KeyDelivery()"

    @property
    def credential(self) -> str:
        return f"{self.consumer_key}:{self.consumer_secret}"


# A delivered key, or None when the body is not exactly one: JSON with user_id (Connect's
# state), a ck_ and a cs_ value and the read permission.
def parse_key_delivery(body: bytes) -> KeyDelivery | None:
    if len(body) > MAX_KEYS_BODY:
        return None
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    state, key, secret = data.get("user_id"), data.get("consumer_key"), data.get("consumer_secret")
    if (
        data.get("key_permissions") != SCOPE
        or not isinstance(state, str)
        or STATE.fullmatch(state) is None
        or not isinstance(key, str)
        or KEY.fullmatch(key) is None
        or not isinstance(secret, str)
        or SECRET.fullmatch(secret) is None
    ):
        return None
    return KeyDelivery(state, key, secret)


# The HTTP Basic credentials of a stored key ("ck_...:cs_..."), or None for anything else.
def basic_auth(credential: str) -> str | None:
    key, _, secret = credential.partition(":")
    if KEY.fullmatch(key) is None or SECRET.fullmatch(secret) is None:
        return None
    return "Basic " + base64.b64encode(credential.encode()).decode()


def http_error(status: int, retry_after: str | None = None) -> ProviderError | None:
    if 200 <= status < 300:
        return None
    if 300 <= status < 400:
        return ProviderError(ErrorKind.PERMANENT, "redirect_refused")
    # A revoked key, a deleted user or a user without the capability (fact sheet section 4).
    if status in (401, 403):
        return ProviderError(ErrorKind.UNAUTHORIZED, "unauthorized")
    if status == 404:
        return ProviderError(ErrorKind.PERMANENT, "unsupported_store")
    if status == 429:
        wait = int(retry_after) if retry_after and retry_after.isdigit() else THROTTLE_DEFAULT
        return ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", retry_after=min(wait, 3600))
    if status >= 500 or status == 408:
        return ProviderError(ErrorKind.RETRYABLE, "store_unavailable")
    return ProviderError(ErrorKind.PERMANENT, "store_refused")


def instant(value: object) -> datetime | None:
    # WooCommerce's _gmt fields carry no zone ("2026-12-08T10:00:00"): they are UTC.
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def iso(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S")


def _whole(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(microsecond=0)


def _identifier(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value < 10**20:
        return None
    return value


def order_ref(order_id: int) -> str:
    return f"woocommerce:order:{order_id}"


def refund_ref(refund_id: int) -> str:
    return f"woocommerce:refund:{refund_id}"


# One order as read, with only the allow-listed fields.
@dataclass(frozen=True)
class OrderRead:
    id: int
    status: str
    currency: str | None
    total: str | None
    paid_at: datetime | None
    created_at: datetime
    modified_at: datetime
    gateway: str
    refund_ids: tuple[int, ...]

    @property
    def ref(self) -> str:
        return order_ref(self.id)


@dataclass(frozen=True)
class RefundRead:
    id: int
    amount: str | None
    created_at: datetime


def _money_text(value: object) -> str | None:
    return value if isinstance(value, str) and 1 <= len(value) <= 32 else None


# One order of a list or a single read; a record without an ID, a status or its times is not
# an order and refuses the page (the store answers something else).
def parse_order(item: object) -> OrderRead:
    if not isinstance(item, dict):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    order_id = _identifier(item.get("id"))
    status = item.get("status")
    created, modified = (
        instant(item.get("date_created_gmt")),
        instant(item.get("date_modified_gmt")),
    )
    if order_id is None or not isinstance(status, str) or created is None or modified is None:
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    method = item.get("payment_method")
    gateway = method if isinstance(method, str) and GATEWAY.fullmatch(method) else NO_GATEWAY
    currency = item.get("currency")
    refunds = item.get("refunds")
    refund_ids: list[int] = []
    for refund in refunds if isinstance(refunds, list) else []:
        refund_id = _identifier(refund.get("id")) if isinstance(refund, dict) else None
        if refund_id is None:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
        refund_ids.append(refund_id)
    return OrderRead(
        id=order_id,
        status=status[:24],
        currency=currency if isinstance(currency, str) and len(currency) <= 8 else None,
        total=_money_text(item.get("total")),
        paid_at=instant(item.get("date_paid_gmt")),
        created_at=created,
        modified_at=modified,
        gateway=gateway,
        refund_ids=tuple(sorted(set(refund_ids))),
    )


def parse_orders(body: object) -> list[OrderRead]:
    if not isinstance(body, list):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    return [parse_order(item) for item in body]


def parse_refunds(body: object) -> list[RefundRead]:
    if not isinstance(body, list):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    found = []
    for item in body:
        refund_id = _identifier(item.get("id")) if isinstance(item, dict) else None
        created = instant(item.get("date_created_gmt")) if isinstance(item, dict) else None
        if refund_id is None or created is None:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
        found.append(RefundRead(refund_id, _money_text(item.get("amount")), created))
    return found


# The fact status and manual flag of an order (section 5; D-141 (3) for cash on delivery).
def sale_state(order: OrderRead) -> tuple[str, bool]:
    if order.gateway == NO_GATEWAY:
        return "other", False
    paid = order.paid_at is not None
    cod = order.gateway == CASH_ON_DELIVERY
    manual = order.gateway in MANUAL_GATEWAYS
    # A cash-on-delivery order is paid only once completed with a payment time (D-141 (3)).
    if order.status in PAID_STATUSES and paid and (not cod or order.status == "completed"):
        return "success", manual
    if order.status in WAITING_STATUSES or (cod and order.status == "completed"):
        return "pending", manual
    if order.status == "failed" or (order.status == "cancelled" and not paid):
        return "failure", manual
    return "other", manual


def _record(
    ref: str, observed: datetime, key: str, order: OrderRead, **values: str | bool | None
) -> ProviderRecord:
    return ProviderRecord(
        provider_object_id=ref,
        observed_at=observed,
        attributes={
            "store": key,
            "order": order.ref,
            "order_test": False,
            "test": False,
            "gateway": order.gateway,
            "currency": order.currency,
            "truncated": False,
            **values,
        },
    )


# The facts of one order: its sale and, when its refunds were read, one refund fact each. The
# sale names the order's current refunds (from the order itself, read or not), so a stored
# refund the store deleted is found.
def records(
    order: OrderRead, refunds: Sequence[RefundRead] | None, key: str
) -> list[ProviderRecord]:
    status, manual = sale_state(order)
    processed = order.paid_at if order.paid_at is not None else order.created_at
    found = [
        _record(
            order.ref,
            order.modified_at,
            key,
            order,
            kind="sale",
            status=status,
            manual=manual,
            amount=order.total,
            parent=None,
            processed_at=_iso_z(processed),
            refunds=",".join(refund_ref(item) for item in order.refund_ids),
        )
    ]
    for refund in refunds or ():
        found.append(
            _record(
                refund_ref(refund.id),
                order.modified_at,
                key,
                order,
                kind="refund",
                status="success",
                manual=manual,
                amount=refund.amount,
                parent=order.ref,
                processed_at=_iso_z(refund.created_at),
            )
        )
    return found


# A trashed order: its facts are marked deleted at the source (section 4).
def deletion_record(order: OrderRead, key: str) -> ProviderRecord:
    return ProviderRecord(
        provider_object_id=order.ref,
        observed_at=order.modified_at,
        attributes={"store": key, "order": order.ref, "deleted": True},
    )


def _iso_z(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# Where a run's read stands: its window (since, until), the anchor (the last modified time
# read, whole seconds) and how many orders read at that second to skip, the order pages read in
# this run, and the phase (the orders, then the trash).
@dataclass(frozen=True)
class Position:
    since: datetime
    until: datetime
    anchor: datetime
    skip: int
    pages: int
    phase: str


def first_position(since: datetime | None, until: datetime | None, now: datetime) -> Position:
    end = _whole(min(until, now) if until is not None else now)
    start = _whole(since if since is not None else now - timedelta(days=CONNECT_DAYS))
    start = min(start, end)
    return Position(start, end, start, 0, 0, "orders")


def encode_position(position: Position) -> str:
    return "|".join(
        (
            CURSOR_VERSION,
            iso(position.since),
            iso(position.until),
            iso(position.anchor),
            str(position.skip),
            str(position.pages),
            position.phase,
        )
    )


def decode_position(cursor: str) -> Position:
    parts = cursor.split("|")
    if len(parts) != 7 or parts[0] != CURSOR_VERSION or len(cursor) > 256:
        raise ProviderError(ErrorKind.PERMANENT, "invalid_cursor")
    since, until, anchor = (instant(item) for item in parts[1:4])
    skip, pages, phase = parts[4], parts[5], parts[6]
    if (
        since is None
        or until is None
        or anchor is None
        or not (skip.isascii() and skip.isdigit() and pages.isascii() and pages.isdigit())
        or phase not in ("orders", "trash")
        or not since <= anchor <= until
    ):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_cursor")
    return Position(since, until, anchor, int(skip), int(pages), phase)


# The list query of a position: orders modified after one second before the anchor (strict,
# so the anchor's own second is included) and before the window's end, in modified then ID
# order, skipping the orders already read at the anchor's second.
def list_query(position: Position) -> dict[str, str]:
    return {
        "status": "any" if position.phase == "orders" else "trash",
        "orderby": "modified",
        "order": "asc",
        "per_page": str(PAGE_ORDERS),
        "offset": str(position.skip),
        "modified_after": iso(position.anchor - timedelta(seconds=1)),
        "modified_before": iso(position.until),
        "dates_are_gmt": "true",
    }


# Check that a list honours its query: every order inside the window, in modified order. A
# store that ignores the filters (an older WooCommerce) would otherwise move the watermark past
# orders it never sent.
def check_order(position: Position, orders: Sequence[OrderRead]) -> None:
    previous = position.anchor
    for order in orders:
        modified = _whole(order.modified_at)
        if modified < previous or modified >= position.until:
            raise ProviderError(ErrorKind.PERMANENT, "unsupported_store")
        previous = modified


# The position after the given orders were read completely (in list order).
def advance(position: Position, read: Sequence[OrderRead]) -> Position:
    if not read:
        return position
    anchor = _whole(read[-1].modified_at)
    same = sum(1 for order in read if _whole(order.modified_at) == anchor)
    skip = position.skip + same if anchor == position.anchor else same
    return Position(position.since, position.until, anchor, skip, position.pages, position.phase)


# One read of the store's REST API: a resource under wc/v3 ("orders", "orders/12/refunds") and
# its query, answered with the parsed JSON body; an HTTP failure raises its ProviderError.
Get = Callable[[str, Mapping[str, str]], object]


def refunds_query() -> dict[str, str]:
    return {"per_page": str(PAGE_REFUNDS)}


# One page of a run (sections 4 and 6), shared by the live adapter and the synthetic twin.
# Orders: one anchored list of up to 100 orders, then the refunds of each order that lists
# any, at most REFUND_READS reads within PAGE_SECONDS; the page ends at the last order whose
# refunds were all read. A refund is kept only when its order lists it, so a refund created
# between the two reads waits for the order's next read. After RUN_PAGES order pages the run
# ends at the last fully read order: the window's end becomes that order's second, which the
# last page reports as complete. Then the trash of the same window is read, anchored the same
# way, at most RUN_PAGES pages, and every trashed order becomes a deletion record. clock is a
# monotonic clock in seconds.
def read_page(get: Get, position: Position, key: str, clock: Callable[[], float]) -> ProviderPage:
    started = clock()
    orders = parse_orders(get("orders", list_query(position)))
    check_order(position, orders)
    found: list[ProviderRecord] = []
    read: list[OrderRead] = []
    if position.phase == "orders":
        reads = 0
        for order in orders:
            refunds = None
            if order.refund_ids:
                spent = clock() - started
                if read and (reads >= REFUND_READS or spent >= PAGE_SECONDS):
                    break
                listed = set(order.refund_ids)
                refunds = [
                    item
                    for item in parse_refunds(get(f"orders/{order.id}/refunds", refunds_query()))
                    if item.id in listed
                ]
                reads += 1
            found.extend(records(order, refunds, key))
            read.append(order)
    else:
        found = [deletion_record(order, key) for order in orders]
        read = list(orders)
    following = replace(advance(position, read), pages=position.pages + 1)
    more = len(read) < len(orders) or len(orders) == PAGE_ORDERS
    following_position: Position | None
    if more and following.pages < RUN_PAGES:
        following_position = following
    elif position.phase == "orders":
        # The run ends here: a run cut short covers only what it fully read.
        until = following.anchor if more else position.until
        following_position = Position(position.since, until, position.since, 0, 0, "trash")
    else:
        following_position = None
    return ProviderPage(
        records=tuple(found),
        next_cursor=(
            encode_position(following_position) if following_position is not None else None
        ),
        covered_from=position.since,
        complete_through=(
            following_position.until if following_position is not None else position.until
        ),
        account_attributes={"store": key},
    )


def signature(body: bytes, secret: str) -> str:
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


def verify_signature(body: bytes, header: str | None, secret: str) -> bool:
    if not header or len(header) > 128:
        return False
    try:
        given = base64.b64decode(header, validate=True)
    except (binascii.Error, ValueError):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).digest()
    return hmac.compare_digest(given, expected)


# The unsigned ping WooCommerce sends when a webhook is first saved as active.
def is_ping(headers: Mapping[str, str], body: bytes) -> bool:
    if any(name.lower() == "x-wc-webhook-signature" for name in headers):
        return False
    return re.fullmatch(rb"webhook_id=[1-9][0-9]{0,19}", body) is not None


__all__ = [
    "ADAPTER_VERSION",
    "KeyDelivery",
    "OrderRead",
    "Position",
    "RefundRead",
    "advance",
    "authorize_url",
    "basic_auth",
    "check_order",
    "decode_position",
    "deletion_record",
    "encode_position",
    "first_position",
    "http_error",
    "is_ping",
    "list_query",
    "normalize_address",
    "parse_key_delivery",
    "parse_orders",
    "parse_refunds",
    "read_page",
    "records",
    "sale_state",
    "store_key",
    "verify_signature",
]
