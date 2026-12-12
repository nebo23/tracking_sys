"""The Zid Merchant API contract (specification 021-B2.2, D-127 WB-4, WB-9 and WB-10, D-145).

Shared by the live adapter (app.connectors.zid) and its synthetic twin
(app.connectors.synthetic_zid), following the fact sheet
(specs/021-growth-backlog/fact-sheet-021-b2-2-zid.md, Zid's pages read 2026-12-09 and
2026-12-12):

- Authorization is the OAuth 2.0 code grant for confidential clients, without PKCE and without
  a scope parameter: the app's scopes are set in the Partner Dashboard, and the token answer
  names none. Connect proves the two it needs with a read of the store and one of the orders.
- Every call carries two tokens: the authorization (a JWT) as the bearer token, and the store's
  manager token in X-Manager-Token. pack_tokens keeps them together as one access token, so they
  are always sealed, rotated and destroyed as a pair.
- Orders are read in time windows of Connect's own bounds, never by trusting a page number of a
  list that may change (section 4). A window is complete when its first page is short; a full
  window is split in half; a one-second window that is still full is read page by page until two
  readings agree.
- Zid's dates carry no zone (section 5). Each is held as the instants it can name: read as UTC,
  and read in the store's own zone, both folds of a repeated hour included (D-142). A fact keeps
  the earliest. An order that no reading puts inside its window fails the run.
- Posting is gated (D-145): every order becomes one sale fact whose outcome is unconfirmed (or
  unsupported or unsupported_currency), and no amount is kept, because which amount and currency
  is the sale is not stated.

Nothing here keeps a customer, an item, a note, a transaction reference, a visit's source or the
store's contact details, and nothing logs a URL, token or answer. Every value read from an answer
is checked here, so an unusual one raises the run's own ProviderError and never another exception
(R054-01).
"""

import hashlib
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.commerce.salla_api import header_number, iso
from app.connectors.contracts import ErrorKind, ProviderError, ProviderPage, ProviderRecord

ADAPTER_VERSION = "zid-merchant-v1-1"
API_BASE = "https://api.zid.sa/v1"
AUTHORIZE_URL = "https://oauth.zid.sa/oauth/authorize"
TOKEN_URL = "https://oauth.zid.sa/oauth/token"
STORE_RESOURCE = "managers/account/store"
ORDERS_RESOURCE = "managers/store/orders"
# The read-only scopes of the app in the Partner Dashboard (section 1), proved by a probe.
SCOPES = ("orders.read", "third_store_details_read")
REFRESH_DAYS = 365
# A refresh token is renewed at this age, or the pair this long before the authorization ends.
REFRESH_AFTER_DAYS = 300
REFRESH_AHEAD_DAYS = 30
MAX_EXPIRES = 20 * 365 * 86400
PAGE_ORDERS = 100
RUN_READS = 50
SCAN_PAGES = 200
SCAN_READINGS = 4
OVERLAP = timedelta(minutes=30)
FIRST_READ = timedelta(hours=24)
MARGIN = timedelta(seconds=1)
HISTORY_DAYS = 395
PACE_SECONDS = 1.2
THROTTLE_DEFAULT = 60
THROTTLE_MAX = 3600
CURSOR_VERSION = "z1"
STATUSES = frozenset({"pending", "paid", "refunded", "voided"})
# The 44 documented payment method codes (section 2).
METHODS = frozenset(
    {
        "hyperpay",
        "payfort",
        "payfort_fort",
        "payfort_fort_sadad",
        "payfort_visa_master_mada",
        "paytabs",
        "gate2play",
        "gate2play_visa_master_mada",
        "moyasar",
        "moyasar_visa_master_mada",
        "zidpay",
        "payment_link.zidpay",
        "zid_sadad",
        "tap",
        "tap_visa_master_mada",
        "pp_standard",
        "tamara",
        "tabby",
        "mispay",
        "emkan",
        "madfu",
        "zid_cod",
        "cod",
        "zid_cop",
        "zid_bank_transfer",
        "bank_transfer",
        "pos",
        "pos-cash",
        "pos-terminal",
        "pos-cc",
        "pos-nearpay",
        "pos-split",
        "pos-terminal-surepay",
        "pos-pm",
        "pos-tamara",
        "pos-tabby",
        "pos-payment-link",
        "free_checkout",
        "prepaid_stcpay",
        "prepaid_mazeed",
        "prepaid_amazon",
        "prepaid_trendyol",
        "prepaid_import",
        "prepaid_subscription",
    }
)
# Cash on delivery and bank transfers are manual methods (GP-04's manual gateways). How cash on
# pickup and the POS methods count is part of the owner's check (ZD-2).
MANUAL_METHODS = frozenset({"zid_cod", "cod", "zid_bank_transfer", "bank_transfer"})
# A 403 whose cause only the merchant can settle in Zid (section 4).
CONSENT_CODES = frozenset({"APP_PERMISSIONS_PENDING_APPROVAL", "APP_PERMISSION_REMOVED"})
SESSION_INVALID = "ERROR_SESSION_INVALID"
GATEWAY = re.compile(r"[A-Za-z0-9_.-]{1,64}")
STORE_ID = re.compile(r"[1-9][0-9]{0,19}")
ZONE = re.compile(r"[A-Za-z][A-Za-z0-9_+-]{0,31}(/[A-Za-z0-9_+-]{1,32}){0,2}")
CURRENCY = re.compile(r"[A-Z]{3}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")
TOKEN = re.compile(r"[\x21-\x7e]{1,8192}")


def _invalid(code: str = "invalid_answer") -> ProviderError:
    return ProviderError(ErrorKind.PERMANENT, code)


# The code of Zid's error envelope ({"status": "error", "message": {"code": ...}}), or None. The
# description, whose language depends on a header, is never read.
def message_code(body: object) -> str | None:
    message = body.get("message") if isinstance(body, dict) else None
    code = message.get("code") if isinstance(message, dict) else None
    return code if isinstance(code, str) and len(code) <= 64 else None


# An API refusal in runtime terms (sections 4 and 7). A 401 is refreshed once by the runtime; a
# second one, a consent refusal and a store Zid no longer finds ask for reconnection.
def http_error(
    status: int, body: object = None, retry_after: str | None = None
) -> ProviderError | None:
    if 200 <= status < 300:
        return None
    if 300 <= status < 400:
        return _invalid("redirect_refused")
    code = message_code(body)
    if status == 401:
        return ProviderError(
            ErrorKind.UNAUTHORIZED, "scopes_missing" if code is None else "session_invalid"
        )
    if status == 403:
        if code in CONSENT_CODES:
            return ProviderError(ErrorKind.UNAUTHORIZED, "consent_required")
        # The merchant's account state (an inactive subscription, a store not ready).
        return ProviderError(ErrorKind.RETRYABLE, "store_unavailable")
    if status == 404:
        if code == SESSION_INVALID:
            return ProviderError(ErrorKind.UNAUTHORIZED, "store_not_found")
        return _invalid("not_found")
    if status == 422:
        return _invalid("invalid_request")
    if status == 429:
        seconds = header_number(retry_after)
        wait = seconds if seconds is not None and seconds <= THROTTLE_MAX else THROTTLE_DEFAULT
        return ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", retry_after=wait)
    if status >= 500 or status == 408:
        return ProviderError(ErrorKind.RETRYABLE, "store_unavailable")
    return _invalid("store_refused")


# The token endpoint refuses in two shapes, Zid's envelope and an RFC 6749 body, and neither
# tells a used code or token from another cause without the description: every 4xx other than a
# throttle needs a new authorization, and a 5xx is retried (section 4).
def token_error(status: int, body: object, retry_after: str | None) -> ProviderError | None:
    if 400 <= status < 500 and status not in (408, 429):
        return ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")
    return http_error(status, body, retry_after)


def authorize_url(client_id: str, *, state: str, redirect_uri: str) -> str:
    query = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "state": state,
    }
    return f"{AUTHORIZE_URL}?{urlencode(query)}"


# The bearer authorization and the manager token as one access token, and back. Neither holds a
# space, so the pair splits exactly.
def pack_tokens(authorization: str, manager: str) -> str:
    return f"{authorization} {manager}"


def unpack_tokens(access_token: str) -> tuple[str, str]:
    parts = access_token.split(" ")
    if len(parts) != 2 or any(TOKEN.fullmatch(part) is None for part in parts):
        raise ProviderError(ErrorKind.UNAUTHORIZED, "session_invalid")
    return parts[0], parts[1]


# A token answer: the pair, the new refresh token and the seconds the authorization lasts.
@dataclass(frozen=True, repr=False)
class TokenAnswer:
    authorization: str
    manager: str
    refresh: str
    expires_in: int

    def __repr__(self) -> str:
        return f"TokenAnswer(expires_in={self.expires_in})"


def parse_token(body: object) -> TokenAnswer:
    if not isinstance(body, dict):
        raise _invalid()
    values = [body.get(name) for name in ("authorization", "access_token", "refresh_token")]
    seconds = body.get("expires_in")
    if (
        not all(isinstance(value, str) and TOKEN.fullmatch(value) for value in values)
        or isinstance(seconds, bool)
        or not isinstance(seconds, int)
        or not 1 <= seconds <= MAX_EXPIRES
    ):
        raise _invalid()
    return TokenAnswer(str(values[0]), str(values[1]), str(values[2]), seconds)


# The store a token pair belongs to: its ID, title and zone name. Its phone, email and URL are
# not read. The zone is checked where a pass uses it (place_of).
@dataclass(frozen=True)
class StoreInfo:
    store_id: str
    title: str | None
    zone: str | None


def parse_store(body: object) -> StoreInfo:
    data = body.get("store") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        raise _invalid()
    raw = data.get("id")
    if isinstance(raw, bool) or not isinstance(raw, int) or not 1 <= raw < 10**20:
        raise _invalid()
    title, zone = data.get("title"), data.get("timezone")
    return StoreInfo(
        str(raw),
        title.strip()[:200] or None if isinstance(title, str) else None,
        zone if isinstance(zone, str) and ZONE.fullmatch(zone) else None,
    )


# The zone of a store, or the run's failure when its name is not a known IANA one (section 5).
def place_of(zone: str | None) -> ZoneInfo:
    if zone is None or ZONE.fullmatch(zone) is None:
        raise _invalid()
    try:
        return ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise _invalid() from None


# The instants one of Zid's zoneless dates can name, earliest first (section 5): the time read
# as UTC and read in the store's zone, both folds when the zone repeats that hour (D-142).
def instants(value: object, place: ZoneInfo) -> tuple[datetime, ...]:
    if not isinstance(value, str) or DATE.fullmatch(value) is None:
        raise _invalid()
    try:
        wall = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        first = wall.replace(tzinfo=place, fold=0).astimezone(UTC)
        second = wall.replace(tzinfo=place, fold=1).astimezone(UTC)
    except (ValueError, OverflowError):
        raise _invalid() from None
    named = {wall.replace(tzinfo=UTC), first}
    # Inside an hour the zone skips, fold 1 would be an earlier instant that no clock showed.
    if second > first:
        named.add(second)
    return tuple(sorted(named))


def order_ref(order_id: int) -> str:
    return f"zid:order:{order_id}"


# One listed order, with only the allow-listed fields. status is one of the four documented
# payment statuses, or None for another, whose text is never kept. currency is None when Zid
# states none, which the API documents as possible.
@dataclass(frozen=True)
class OrderRead:
    id: int
    status: str | None
    method: str
    currency: str | None
    created: tuple[datetime, ...]
    updated: tuple[datetime, ...]

    @property
    def ref(self) -> str:
        return order_ref(self.id)


# The payment method code: payment.method is documented both as an object with a code and, in
# the examples, as the code itself.
def _method(item: Mapping[str, object]) -> str:
    payment = item.get("payment")
    method = payment.get("method") if isinstance(payment, dict) else None
    code = method.get("code") if isinstance(method, dict) else method
    if not isinstance(code, str) or GATEWAY.fullmatch(code) is None:
        raise _invalid()
    return code


def parse_order(item: object, store_id: str, place: ZoneInfo) -> OrderRead:
    if not isinstance(item, dict):
        raise _invalid()
    order_id, status, currency = item.get("id"), item.get("payment_status"), None
    if isinstance(order_id, bool) or not isinstance(order_id, int) or not 1 <= order_id < 10**20:
        raise _invalid()
    # An order of another store never enters this one's facts.
    if item.get("store_id") != int(store_id):
        raise _invalid("store_mismatch")
    if not isinstance(status, str) or not 1 <= len(status) <= 64:
        raise _invalid()
    if item.get("currency_code") is not None:
        currency = item["currency_code"]
        if not isinstance(currency, str) or CURRENCY.fullmatch(currency) is None:
            raise _invalid()
    return OrderRead(
        order_id,
        status if status in STATUSES else None,
        _method(item),
        currency,
        instants(item.get("created_at"), place),
        instants(item.get("updated_at"), place),
    )


# The orders of one list answer. The two counts decide nothing, since their scope is not stated,
# but a count smaller than the page contradicts it (section 4).
def parse_listing(body: object, store_id: str, place: ZoneInfo) -> tuple[OrderRead, ...]:
    data = body.get("orders") if isinstance(body, dict) else None
    if not isinstance(data, list) or len(data) > PAGE_ORDERS:
        raise _invalid()
    assert isinstance(body, dict)
    for name in ("grand_total", "total_order_count"):
        count = body.get(name)
        if isinstance(count, int) and not isinstance(count, bool) and count < len(data):
            raise _invalid()
    return tuple(parse_order(item, store_id, place) for item in data)


# The one-order list read that proves the orders scope at connect time; only its shape is read.
PROBE_QUERY = {"page": "1", "per_page": "1", "payload_type": "simple"}


def parse_probe(body: object) -> None:
    if not isinstance(body, dict) or not isinstance(body.get("orders"), list):
        raise _invalid()


# The sale fact of one order while posting is gated (D-145). Its status says only whether the
# order is an explicit unsupported case ("other"); the paid signal is unknown ("unknown"). No
# amount is kept.
def record(order: OrderRead, key: str) -> ProviderRecord:
    supported = order.status is not None and order.method in METHODS
    return ProviderRecord(
        provider_object_id=order.ref,
        observed_at=order.updated[0],
        attributes={
            "store_id": key,
            "order": order.ref,
            "order_test": False,
            "test": False,
            "kind": "sale",
            "status": "unknown" if supported else "other",
            "gateway": order.method,
            "manual": order.method in MANUAL_METHODS,
            "amount": None,
            "currency": order.currency,
            "parent": None,
            "processed_at": iso(order.created[0]),
            "truncated": False,
            "source_status": order.status,
        },
    )


# The page-by-page reading of a one-second window that holds a page of orders or more: the page
# to read next, which reading this is, the order-independent tally of the IDs it listed so far,
# and the whole tally of the reading before it.
@dataclass(frozen=True)
class Scan:
    page: int
    reading: int
    tally: int
    previous: int | None


# Where a pass stands. mode "updates" (an hourly pass) reads upwards from floor: every window
# below edge is complete. mode "created" (a backfill) reads downwards from ceiling: every window
# above edge is complete, so a backfill that stops at its bound still covers one unbroken span.
# since is the watermark an hourly pass started from (None on the first), width the next window's
# length in seconds, reads the list reads of this run.
@dataclass(frozen=True)
class Position:
    mode: str
    since: datetime | None
    floor: datetime
    ceiling: datetime
    edge: datetime
    width: int
    reads: int
    store_id: str
    zone: str
    scan: Scan | None = None


def _second(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(microsecond=0)


def _seconds(span: timedelta) -> int:
    return max(1, int(span.total_seconds()))


def first_position(
    since: datetime | None, until: datetime | None, now: datetime, store: StoreInfo
) -> Position:
    place = place_of(store.zone)
    if until is not None:
        if since is None or since >= until:
            raise _invalid("invalid_window")
        ceiling = _second(until)
        if ceiling < until:
            ceiling += timedelta(seconds=1)
        floor, edge, mode, mark = _second(since), ceiling, "created", None
    else:
        ceiling, mark = _second(now), _second(since) if since is not None else None
        floor = (mark - OVERLAP) if mark is not None else ceiling - FIRST_READ
        edge, mode = floor, "updates"
    return Position(
        mode, mark, floor, ceiling, edge, _seconds(ceiling - floor), 0, store.store_id, place.key
    )


def _epoch(value: datetime | None) -> str:
    return str(int(value.timestamp())) if value is not None else ""


def encode_position(position: Position) -> str:
    scan = position.scan
    return "|".join(
        (
            CURSOR_VERSION,
            position.mode,
            _epoch(position.since),
            _epoch(position.floor),
            _epoch(position.ceiling),
            _epoch(position.edge),
            str(position.width),
            str(position.reads),
            position.store_id,
            position.zone,
            *(
                (
                    str(scan.page),
                    str(scan.reading),
                    str(scan.tally),
                    str(scan.previous) if scan.previous is not None else "",
                )
                if scan is not None
                else ("", "", "", "")
            ),
        )
    )


def _whole(text: str, size: int = 12) -> int:
    value = header_number(text, size)
    if value is None:
        raise _invalid("invalid_cursor")
    return value


def decode_position(cursor: str) -> Position:
    parts = cursor.split("|")
    if len(cursor) > 512 or len(parts) != 14 or parts[0] != CURSOR_VERSION:
        raise _invalid("invalid_cursor")
    mode, since, floor, ceiling, edge, width, reads, store_id, zone = parts[1:10]
    page, reading, tally, previous = parts[10:]
    try:
        times = [
            datetime.fromtimestamp(_whole(text), UTC) if text else None
            for text in (since, floor, ceiling, edge)
        ]
    except (OverflowError, OSError, ValueError):
        raise _invalid("invalid_cursor") from None
    mark, low, high, at = times
    if (
        mode not in ("updates", "created")
        or low is None
        or high is None
        or at is None
        or not low <= at <= high
        or STORE_ID.fullmatch(store_id) is None
        or ZONE.fullmatch(zone) is None
    ):
        raise _invalid("invalid_cursor")
    scan = None
    if page:
        scan = Scan(
            _whole(page),
            _whole(reading),
            _whole(tally, 20),
            _whole(previous, 20) if previous else None,
        )
        if not (1 <= scan.page <= SCAN_PAGES and 1 <= scan.reading <= SCAN_READINGS):
            raise _invalid("invalid_cursor")
    return Position(
        mode, mark, low, high, at, max(1, _whole(width)), _whole(reads), store_id, zone, scan
    )


# The window the position reads next: upwards from its edge, or downwards for a backfill.
def window(position: Position) -> tuple[datetime, datetime]:
    span = timedelta(seconds=position.width)
    if position.mode == "created":
        return max(position.edge - span, position.floor), position.edge
    return position.edge, min(position.edge + span, position.ceiling)


def _bound(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000+0000")


# The list query of a window (section 4). Both bounds are one second wider, because whether they
# are inclusive is not stated; an order read twice is absorbed by its reference.
def list_query(position: Position) -> dict[str, str]:
    start, stop = window(position)
    return {
        "page": str(position.scan.page if position.scan is not None else 1),
        "per_page": str(PAGE_ORDERS),
        "payload_type": "simple",
        "date_attribute": "created_at" if position.mode == "created" else "updated_at",
        "date_from": _bound(start - MARGIN),
        "date_to": _bound(stop + MARGIN),
        "order_by": "created_at",
        "sort_by": "asc",
    }


# An order-independent tally of the IDs a reading lists.
def _tally(total: int, orders: Iterable[OrderRead]) -> int:
    for order in orders:
        digest = hashlib.sha256(str(order.id).encode()).digest()
        total = (total + int.from_bytes(digest[:8], "big")) % 2**64
    return total


# Every listed order must lie inside its window by one of its readings. This is how a filter that
# honours only the date, ignores the bounds, or uses a zone other than UTC and the store's is
# caught on the first read instead of being trusted (section 4).
def _check_window(position: Position, orders: Iterable[OrderRead]) -> None:
    start, stop = window(position)
    for order in orders:
        named = order.created if position.mode == "created" else order.updated
        if not any(start - MARGIN <= moment <= stop + MARGIN for moment in named):
            raise _invalid("unsupported_filter")


def _records(position: Position, orders: Iterable[OrderRead]) -> tuple[ProviderRecord, ...]:
    if position.mode == "created":
        orders = [
            order
            for order in orders
            if any(position.floor <= moment < position.ceiling for moment in order.created)
        ]
    return tuple(record(order, position.store_id) for order in orders)


def _ended(position: Position) -> bool:
    if position.mode == "created":
        return position.edge <= position.floor
    return position.edge >= position.ceiling


# Whether a run that stops here leaves the stream further than it found it. The overlap below
# the watermark is always read whole, whatever the bound: stopping inside it would repeat it at
# every run and never move.
def _progressed(position: Position) -> bool:
    if position.mode == "created":
        return position.edge < position.ceiling
    return position.edge > (position.since if position.since is not None else position.floor)


def _page(position: Position, records: tuple[ProviderRecord, ...]) -> ProviderPage:
    attributes = {"store_id": position.store_id}
    over = position.scan is None and position.reads >= RUN_READS and _progressed(position)
    if not _ended(position) and not over:
        return ProviderPage(records, encode_position(position), None, None, None, attributes)
    # A run that stops at its bound covers the windows it completed; the next one goes on.
    if position.mode == "created":
        return ProviderPage(records, None, position.edge, None, None, attributes)
    return ProviderPage(records, None, position.floor, position.edge, None, attributes)


# The window is complete: move past it. The next one is twice as long when this one held less
# than half a page.
def _advance(position: Position, listed: int) -> Position:
    start, stop = window(position)
    width = _seconds(stop - start) if position.scan is None else 1
    if listed < PAGE_ORDERS // 2:
        width = min(width * 2, _seconds(position.ceiling - position.floor))
    edge = start if position.mode == "created" else stop
    return replace(position, edge=edge, width=width, scan=None)


# The end of one reading of a one-second window: complete when its first page was short or the
# reading before it listed the same orders, otherwise read once more, at most SCAN_READINGS
# times in all (an order updated again leaves the past window and shifts its pages).
def _reread(position: Position, scan: Scan, tally: int, listed: int) -> Position:
    if scan.page == 1 or scan.previous == tally:
        return _advance(position, PAGE_ORDERS if scan.page > 1 else listed)
    if scan.reading >= SCAN_READINGS:
        raise _invalid("pagination_unstable")
    return replace(position, scan=Scan(1, scan.reading + 1, 0, tally))


# One read of the Merchant API: a resource under /v1 and its query, answered with the parsed JSON
# body; an HTTP failure raises its ProviderError.
Get = Callable[[str, Mapping[str, str]], object]


# One list read of a pass (section 4), shared by the live adapter and the synthetic twin.
def read_page(get: Get, position: Position) -> ProviderPage:
    if _ended(position):
        return _page(position, ())
    place = place_of(position.zone)
    orders = parse_listing(get(ORDERS_RESOURCE, list_query(position)), position.store_id, place)
    _check_window(position, orders)
    read = replace(position, reads=position.reads + 1)
    full, scan = len(orders) >= PAGE_ORDERS, position.scan
    if scan is None:
        start, stop = window(position)
        span = _seconds(stop - start)
        if not full:
            return _page(_advance(read, len(orders)), _records(position, orders))
        if span > 1:
            # Too many orders for one page: read the window in halves. Its orders are read again
            # there, so nothing of this page is kept.
            return _page(replace(read, width=(span + 1) // 2), ())
        scan = Scan(1, 1, 0, None)
    tally = _tally(scan.tally, orders)
    if full:
        if scan.page >= SCAN_PAGES:
            raise _invalid("backlog_too_large")
        following = replace(read, width=1, scan=replace(scan, page=scan.page + 1, tally=tally))
    else:
        following = _reread(replace(read, scan=scan), scan, tally, len(orders))
    return _page(following, _records(position, orders))


__all__ = [
    "ADAPTER_VERSION",
    "METHODS",
    "OrderRead",
    "PROBE_QUERY",
    "Position",
    "SCOPES",
    "STATUSES",
    "Scan",
    "StoreInfo",
    "TokenAnswer",
    "authorize_url",
    "decode_position",
    "encode_position",
    "first_position",
    "http_error",
    "instants",
    "list_query",
    "message_code",
    "order_ref",
    "pack_tokens",
    "parse_listing",
    "parse_order",
    "parse_probe",
    "parse_store",
    "parse_token",
    "place_of",
    "read_page",
    "record",
    "token_error",
    "unpack_tokens",
    "window",
]
