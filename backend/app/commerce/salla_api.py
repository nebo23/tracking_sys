"""The Salla Merchant API contract (specification 021-B2.1, D-127 and D-141 (4)).

Shared by the live adapter (app.connectors.salla) and its synthetic twin
(app.connectors.synthetic_salla), following the fact sheet
(specs/021-growth-backlog/fact-sheet-021-b2-1-salla.md, Salla's pages read 2026-12-06 and
2026-12-08):

- Authorization is OAuth 2.0 Custom Mode (D-141 (4)): accounts.salla.sa/oauth2/auth with
  Connect's one-time state and the scope offline_access; the app's own scopes are set in the
  Partners portal, and the grant must hold orders.read and offline_access. After the exchange,
  GET /store/info gives the store's ID, which binds the connection, its name and its type.
- Access tokens are treated as valid for 7 days (half the documented 14, because the expiry
  field is ambiguous); refresh tokens are single-use, so each refresh runs under the
  connection's claim.
- Orders are read from GET /orders in pages of 30, in sequence (section 4). The hourly pass
  lists by updated_at-desc and reads the details of each page's last order (the probe), since a
  listed order carries no update time; a backfill lists by created_at-desc within its window.
- Posting is gated (D-141 (4)): every order becomes one sale fact whose outcome is unconfirmed
  (or test_mode for a demo or development store, unsupported or unsupported_currency for the
  explicit cases), and no amount is kept, because the unit of Salla's amounts is not confirmed.
- Webhooks are verified with the hex HMAC-SHA256 of the raw body under the app's webhook secret
  (the Signature strategy); a delivery only brings a read forward.

Nothing here keeps a customer, an item, a note, a transaction reference or the owner's contact
details, and nothing logs a URL, token or answer.
"""

import hashlib
import hmac
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.connectors.contracts import (
    ErrorKind,
    ProviderError,
    ProviderPage,
    ProviderRecord,
    WebhookDelivery,
    WebhookRejected,
)

ADAPTER_VERSION = "salla-admin-v2-1"
API_BASE = "https://api.salla.dev/admin/v2"
AUTHORIZE_URL = "https://accounts.salla.sa/oauth2/auth"
TOKEN_URL = "https://accounts.salla.sa/oauth2/token"
REQUEST_SCOPE = "offline_access"
# The scopes a grant must hold (section 7): the read-only orders scope and refresh tokens.
SCOPES = ("offline_access", "orders.read")
ACCESS_DAYS = 7
# A refresh token "lasts for 1 month" (section 1): the shortest month.
REFRESH_DAYS = 28
PAGE_ORDERS = 30
RUN_PAGES = 50
RESTARTS = 2
PASS_WINDOW = timedelta(minutes=14)
FLOOR_MARGIN = timedelta(minutes=30)
CONNECT_DAYS = 60
HISTORY_DAYS = 395
REQUEST_SECONDS = 30
PACE_SECONDS = 1.0
MAX_ANSWER = 4 * 1024 * 1024
MAX_WEBHOOK_BODY = 524_288
THROTTLE_DEFAULT = 60
CURSOR_VERSION = "s1"
STATUSES = frozenset(
    {
        "payment_pending",
        "waiting_for_payment_confirmation",
        "payment_failed",
        "in_progress",
        "under_review",
        "completed",
        "delivering",
        "delivered",
        "shipped",
        "canceled",
        "restored",
        "restoring",
    }
)
INSTALLMENT_METHODS = frozenset({"tamara_installment", "tabby_installment"})
# Cash on delivery and bank transfers are manual methods (GP-04's manual gateways).
MANUAL_METHODS = frozenset({"cod", "bank"})
STORE_TYPES = frozenset({"demo", "development", "live"})
TEST_TYPES = frozenset({"demo", "development"})
NO_GATEWAY = "none"
GATEWAY = re.compile(r"[A-Za-z0-9_.-]{1,64}")
STORE_ID = re.compile(r"[1-9][0-9]{0,19}")
ZONE = re.compile(r"[A-Za-z][A-Za-z0-9_+-]{0,31}(/[A-Za-z0-9_+-]{1,32}){0,2}")
OFFSET = re.compile(r"([+-])([01][0-9]|2[0-3]):([0-5][0-9])")
EVENT = re.compile(r"[a-z][a-z0-9_.]{0,63}")
TOKEN = re.compile(r"[\x21-\x7e]{1,4096}")
DATE_FORMATS = ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S")


# One HTTP answer: its status, its parsed JSON body (None when it has none or is not JSON) and
# its headers with lower-cased names. The live sender and the synthetic stand-in both give it.
@dataclass(frozen=True, repr=False)
class Reply:
    status: int
    body: object
    headers: Mapping[str, str] = field(default_factory=dict)

    def __repr__(self) -> str:
        return f"Reply(status={self.status})"


# A header's whole number: ASCII digits only and at most `size` of them, or None. A header
# such as "\u00b2" (superscript two, a digit to str.isdigit) or thousands of digits is not a
# number, and int() would raise on it outside the reader's closed errors (B2.1 merge review
# R054-01).
def header_number(value: str | None, size: int = 9) -> int | None:
    if value is None or not 1 <= len(value) <= size or not value.isascii() or not value.isdigit():
        return None
    return int(value)


def http_error(status: int, retry_after: str | None = None) -> ProviderError | None:
    if 200 <= status < 300:
        return None
    if 300 <= status < 400:
        return ProviderError(ErrorKind.PERMANENT, "redirect_refused")
    # A revoked or uninstalled app, or a missing scope (fact sheet section 4).
    if status in (401, 403):
        return ProviderError(ErrorKind.UNAUTHORIZED, "unauthorized")
    if status == 404:
        return ProviderError(ErrorKind.PERMANENT, "not_found")
    if status == 429:
        seconds = header_number(retry_after)
        wait = seconds if seconds is not None else THROTTLE_DEFAULT
        return ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", retry_after=min(wait, 3600))
    if status >= 500 or status == 408:
        return ProviderError(ErrorKind.RETRYABLE, "store_unavailable")
    return ProviderError(ErrorKind.PERMANENT, "store_refused")


def authorize_url(client_id: str, *, state: str, redirect_uri: str) -> str:
    query = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": REQUEST_SCOPE,
        "state": state,
    }
    return f"{AUTHORIZE_URL}?{urlencode(query)}"


# A token answer: its tokens and the granted scopes. The expiry fields are not read (section 1).
@dataclass(frozen=True, repr=False)
class TokenAnswer:
    access_token: str
    refresh_token: str | None
    scopes: tuple[str, ...]

    def __repr__(self) -> str:
        return f"TokenAnswer(scopes={self.scopes!r})"


# Salla's scope string, separated by spaces, plus signs or commas (the callback documents
# "{app-scopes}+offline_access").
def parse_scopes(value: object) -> tuple[str, ...]:
    if not isinstance(value, str) or len(value) > 2048:
        return ()
    parts = re.split(r"[\s+,]+", value)
    return tuple(sorted({part for part in parts if re.fullmatch(r"[a-z][a-z0-9_.]{0,63}", part)}))


def parse_token(body: object) -> TokenAnswer:
    if not isinstance(body, dict):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    assert isinstance(data, dict)
    access, refresh = data.get("access_token"), data.get("refresh_token")
    if not isinstance(access, str) or TOKEN.fullmatch(access) is None:
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    if refresh is not None and (not isinstance(refresh, str) or TOKEN.fullmatch(refresh) is None):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    return TokenAnswer(access, refresh, parse_scopes(data.get("scope")))


# The token endpoint's refusals: a refused client is permanent, anything else about the grant
# (a used, expired or revoked refresh token, a bad code) needs a new authorization.
def token_error(status: int, body: object, retry_after: str | None) -> ProviderError | None:
    if status in (400, 401) and isinstance(body, dict):
        code = body.get("error")
        if code in ("invalid_client", "unauthorized_client"):
            return ProviderError(ErrorKind.PERMANENT, "client_rejected")
        return ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")
    return http_error(status, retry_after)


# The store a token belongs to (GET /store/info): its ID, name and type. The owner's contact
# details and the domain are not read.
@dataclass(frozen=True)
class StoreInfo:
    store_id: str
    name: str | None
    kind: str | None


def parse_store(body: object) -> StoreInfo:
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    raw = data.get("id")
    store_id = str(raw) if isinstance(raw, int) and not isinstance(raw, bool) else raw
    if not isinstance(store_id, str) or STORE_ID.fullmatch(store_id) is None:
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    name = data.get("name")
    kind = data.get("type")
    return StoreInfo(
        store_id,
        name.strip()[:200] or None if isinstance(name, str) else None,
        kind if isinstance(kind, str) and kind in STORE_TYPES else None,
    )


# The instants that one Salla date names (D-142). A local time inside an hour that its zone
# repeats when the clocks go back names two, fold 0 (the earlier) and fold 1 (the later); any
# other time names one, and both fields hold it.
@dataclass(frozen=True)
class When:
    earliest: datetime
    latest: datetime


# A Salla date ({date, timezone_type, timezone}) in UTC. A named zone (type 3) or an exact UTC
# offset (type 1) is used; anything else gives the date no place in time, so the answer is
# refused rather than read with a guessed zone (section 5).
def parse_when(value: object) -> When:
    if not isinstance(value, dict):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    text, kind, zone = value.get("date"), value.get("timezone_type"), value.get("timezone")
    if not isinstance(text, str) or len(text) > 32 or not isinstance(zone, str):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    wall: datetime | None = None
    for form in DATE_FORMATS:
        try:
            wall = datetime.strptime(text, form)
            break
        except ValueError:
            continue
    if wall is None:
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    offset = OFFSET.fullmatch(zone)
    if kind == 1 and offset is not None:
        sign = 1 if offset.group(1) == "+" else -1
        delta = timedelta(hours=int(offset.group(2)), minutes=int(offset.group(3)))
        try:
            moment = wall.replace(tzinfo=timezone(sign * delta)).astimezone(UTC)
        except OverflowError:
            # A date at the edge of the calendar has no instant in UTC (R054-01).
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer") from None
        return When(moment, moment)
    if kind == 3 and ZONE.fullmatch(zone) is not None:
        try:
            place = ZoneInfo(zone)
            first = wall.replace(tzinfo=place, fold=0).astimezone(UTC)
            second = wall.replace(tzinfo=place, fold=1).astimezone(UTC)
        except (ZoneInfoNotFoundError, ValueError, OSError, OverflowError):
            pass
        else:
            # Inside a repeated hour fold 1 is the later instant. Inside an hour that the zone
            # skips when its clocks go forward it would be an earlier one, but no real instant
            # is written as such a time, so fold 0 alone is kept, as before.
            return When(first, second if second > first else first)
    raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")


# The earliest instant of a Salla date: the one a fact keeps.
def parse_time(value: object) -> datetime:
    return parse_when(value).earliest


def _identifier(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value < 10**20:
        return None
    return value


def order_ref(order_id: int) -> str:
    return f"salla:order:{order_id}"


# One listed order, with only the allow-listed fields. slug is one of the twelve documented
# status slugs, or None for any other (a merchant's custom status), whose text is never kept.
# created_at is the earliest instant of its creation time; created_later is the later instant
# when that local time lies in a repeated hour (D-142), and None otherwise.
@dataclass(frozen=True)
class OrderRead:
    id: int
    slug: str | None
    method: str
    currency: str | None
    created_at: datetime
    created_later: datetime | None = None

    @property
    def ref(self) -> str:
        return order_ref(self.id)

    @property
    def created_latest(self) -> datetime:
        return self.created_later if self.created_later is not None else self.created_at


def _currency(value: object) -> str | None:
    if isinstance(value, str) and len(value) == 3 and value.isascii() and value.isupper():
        return value
    return None


def parse_order(item: object) -> OrderRead:
    if not isinstance(item, dict):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    order_id = _identifier(item.get("id"))
    if order_id is None:
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    status = item.get("status")
    slug = status.get("slug") if isinstance(status, dict) else None
    method = item.get("payment_method")
    total = item.get("total")
    currency = _currency(total.get("currency")) if isinstance(total, dict) else None
    created = parse_when(item.get("date"))
    return OrderRead(
        id=order_id,
        slug=slug if isinstance(slug, str) and slug in STATUSES else None,
        method=method if isinstance(method, str) and GATEWAY.fullmatch(method) else NO_GATEWAY,
        currency=currency if currency is not None else _currency(item.get("currency")),
        created_at=created.earliest,
        created_later=created.latest if created.latest != created.earliest else None,
    )


# One list answer: its orders and pagination. An empty answer without pagination is accepted,
# because Salla answers an out-of-sequence page with an empty response (section 4).
@dataclass(frozen=True)
class Listing:
    orders: tuple[OrderRead, ...]
    current: int | None
    pages: int | None


def _count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < 10**9:
        return None
    return value


def parse_listing(body: object) -> Listing:
    if not isinstance(body, dict):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    data = body.get("data")
    if data is None or data == {}:
        data = []
    if not isinstance(data, list) or len(data) > 100:
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    pagination = body.get("pagination")
    if not isinstance(pagination, dict):
        if data:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
        return Listing((), None, None)
    current, pages = _count(pagination.get("currentPage")), _count(pagination.get("totalPages"))
    count = _count(pagination.get("count"))
    if current is None or pages is None or (count is not None and count != len(data)):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    return Listing(tuple(parse_order(item) for item in data), current, pages)


# The update time of one order from its details (GET /orders/{id}?format=light), with both
# instants when it lies in a repeated hour (D-142).
def parse_updated(body: object, order_id: int) -> When:
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict) or _identifier(data.get("id")) != order_id:
        raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
    return parse_when(data.get("updated_at"))


def iso(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def instant(value: object) -> datetime | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


# The sale fact of one order while posting is gated (D-141 (4)). Its status says only whether
# the order is an explicit unsupported case ("other"); the paid signal is unknown ("unknown").
# A demo or development store's facts are test facts. No amount is kept.
def record(order: OrderRead, key: str, kind: str | None, updated: datetime) -> ProviderRecord:
    supported = (
        order.slug is not None
        and order.method != NO_GATEWAY
        and order.method not in INSTALLMENT_METHODS
    )
    return ProviderRecord(
        provider_object_id=order.ref,
        observed_at=updated,
        attributes={
            "store_id": key,
            "order": order.ref,
            "order_test": kind in TEST_TYPES,
            "test": False,
            "kind": "sale",
            "status": "unknown" if supported else "other",
            "gateway": order.method,
            "manual": order.method in MANUAL_METHODS,
            "amount": None,
            "currency": order.currency,
            "parent": None,
            "processed_at": iso(order.created_at),
            "truncated": False,
            "source_status": order.slug,
        },
    )


# The creation-time span of one backfill page (section 4): every order created strictly between
# its newest and oldest orders is on the page, so a stored order in that span that the page does
# not list was deleted at the source. Only a backfill page carries one.
def span_record(newest: OrderRead, oldest: OrderRead, key: str) -> ProviderRecord:
    return ProviderRecord(
        provider_object_id=f"salla:span:{newest.id}:{oldest.id}",
        observed_at=newest.created_at,
        attributes={
            "store_id": key,
            "span": True,
            "from": iso(oldest.created_at),
            "to": iso(newest.created_at),
        },
    )


# Where a pass stands: its mode ("updates" for an hourly pass, "created" for a backfill), its
# window (since and until; an hourly pass has no until and, on its first run, no since), its
# start, the next page, how often it restarted, the store it reads (ID and type, read once per
# pass), and the latest instant of the previous page's last time (the probe of an hourly pass,
# the oldest creation of a backfill), against which the next page's order is checked (D-142).
@dataclass(frozen=True)
class Position:
    mode: str
    since: datetime | None
    until: datetime | None
    started: datetime
    page: int
    restarts: int
    store_id: str
    kind: str | None
    last: datetime | None


def first_position(
    since: datetime | None, until: datetime | None, now: datetime, store: StoreInfo
) -> Position:
    mode = "created" if until is not None else "updates"
    if mode == "created" and (since is None or since >= until):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_window")
    return Position(mode, since, until, now, 1, 0, store.store_id, store.kind, None)


def _text(value: datetime | None) -> str:
    return iso(value) if value is not None else ""


def encode_position(position: Position) -> str:
    return "|".join(
        (
            CURSOR_VERSION,
            position.mode,
            _text(position.since),
            _text(position.until),
            iso(position.started),
            str(position.page),
            str(position.restarts),
            position.store_id,
            position.kind or "",
            _text(position.last),
        )
    )


def decode_position(cursor: str) -> Position:
    parts = cursor.split("|")
    if len(cursor) > 256 or len(parts) != 10 or parts[0] != CURSOR_VERSION:
        raise ProviderError(ErrorKind.PERMANENT, "invalid_cursor")
    mode, since, until, started, page, restarts, store_id, kind, last = parts[1:]
    texts = (since, until, started, last)
    times = [instant(item) if item else None for item in texts]
    if (
        mode not in ("updates", "created")
        or any(item and value is None for item, value in zip(texts, times, strict=True))
        or times[2] is None
        or not (page.isascii() and page.isdigit() and 1 <= int(page) <= RUN_PAGES + 1)
        or not (restarts.isascii() and restarts.isdigit() and int(restarts) <= RESTARTS)
        or STORE_ID.fullmatch(store_id) is None
        or (kind and kind not in STORE_TYPES)
        or (mode == "created") != (times[1] is not None)
        or (mode == "created" and (times[0] is None or times[0] >= times[1]))
    ):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_cursor")
    return Position(
        mode,
        times[0],
        times[1],
        times[2],
        int(page),
        int(restarts),
        store_id,
        kind or None,
        times[3],
    )


def list_query(position: Position) -> dict[str, str]:
    query = {"page": str(position.page), "per_page": str(PAGE_ORDERS)}
    if position.mode == "updates":
        query["sort_by"] = "updated_at-desc"
        return query
    assert position.since is not None and position.until is not None
    # The zone of from_date and to_date is not stated: one day wider on each side (section 4).
    query["sort_by"] = "created_at-desc"
    query["from_date"] = (position.since - timedelta(days=1)).astimezone(UTC).date().isoformat()
    query["to_date"] = (position.until + timedelta(days=1)).astimezone(UTC).date().isoformat()
    return query


def store_attributes(position: Position) -> dict[str, str | None]:
    return {"store_id": position.store_id, "store_type": position.kind}


# One read of the Merchant API: a resource under /admin/v2 ("orders", "orders/12") and its
# query, answered with the parsed JSON body; an HTTP failure raises its ProviderError.
Get = Callable[[str, Mapping[str, str]], object]


def _page(
    position: Position,
    records: Iterable[ProviderRecord],
    following: Position | None,
    covered_from: datetime | None,
    complete_through: datetime | None,
) -> ProviderPage:
    return ProviderPage(
        records=tuple(records),
        next_cursor=encode_position(following) if following is not None else None,
        covered_from=covered_from,
        complete_through=complete_through,
        account_attributes=store_attributes(position),
    )


# Start the pass again at page 1, after the 15-minute window passed or the sequence was lost;
# a pass restarts at most RESTARTS times (section 4).
def _restart(position: Position, now: datetime) -> ProviderPage:
    if position.restarts >= RESTARTS:
        raise ProviderError(ErrorKind.PERMANENT, "pagination_expired")
    following = replace(position, started=now, page=1, restarts=position.restarts + 1, last=None)
    return _page(position, (), following, None, None)


# The list's end: an empty page, or the last page that the pagination names.
def _ended(listing: Listing) -> bool:
    if not listing.orders:
        return True
    return (
        listing.current is not None
        and listing.pages is not None
        and listing.current >= listing.pages
    )


def floor_of(position: Position) -> datetime:
    if position.since is None:
        return position.started - timedelta(days=CONNECT_DAYS)
    return position.since - FLOOR_MARGIN


def _updates(get: Get, position: Position, listing: Listing, now: datetime) -> ProviderPage:
    floor = floor_of(position)
    probe: When | None = None
    records: list[ProviderRecord] = []
    if listing.orders:
        last = listing.orders[-1]
        try:
            probe = parse_updated(get(f"orders/{last.id}", {"format": "light"}), last.id)
        except ProviderError as error:
            # The probed order was deleted after the list was read: the list is stale.
            if error.provider_code == "not_found":
                return _restart(position, now)
            raise
        # The probed order was updated after the pass started (the list may be Salla's
        # 15-minute copy): its time says nothing about the page, so the pass starts again.
        # D-142: the restart rule uses the earliest instant, the order check refuses only a
        # probe whose earliest instant is later than the previous probe's latest, and the
        # facts keep the earliest; the floor, the coverage and the cursor use the latest.
        if probe.earliest > position.started:
            return _restart(position, now)
        if position.last is not None and probe.earliest > position.last:
            raise ProviderError(ErrorKind.PERMANENT, "unsupported_order")
        records = [
            record(order, position.store_id, position.kind, probe.earliest)
            for order in listing.orders
        ]
    if _ended(listing) or (probe is not None and probe.latest < floor):
        return _page(position, records, None, floor, position.started)
    assert probe is not None
    if position.page >= RUN_PAGES and position.since is None:
        # A first pass has no watermark, so it ends complete at its bound and covers the orders
        # updated after its deepest probe (orders updated at that second may follow).
        covered = probe.latest + timedelta(seconds=1)
        return _page(position, records, None, covered, position.started)
    # A later pass beyond its bound fails at the next call (backlog_too_large).
    following = replace(position, page=position.page + 1, last=probe.latest)
    return _page(position, records, following, None, None)


def _created(position: Position, listing: Listing) -> ProviderPage:
    assert position.since is not None and position.until is not None
    # D-142: an order is refused only when its earliest instant is later than the previous
    # order's latest; an order that either instant puts inside the window is kept, and its fact
    # keeps the earliest; the window's end and the cursor use the latest instant.
    previous = position.last
    for order in listing.orders:
        if previous is not None and order.created_at > previous:
            raise ProviderError(ErrorKind.PERMANENT, "unsupported_order")
        previous = order.created_latest
    kept = [
        order
        for order in listing.orders
        if order.created_latest >= position.since and order.created_at < position.until
    ]
    records = [record(order, position.store_id, position.kind, order.created_at) for order in kept]
    # A stored order keeps its earliest instant, so next to a bound in a repeated hour it could
    # lie on either side of it: such a page claims no span (D-142).
    if len(kept) >= 2 and kept[0].created_later is None and kept[-1].created_later is None:
        records.append(span_record(kept[0], kept[-1], position.store_id))
    oldest = listing.orders[-1].created_latest if listing.orders else None
    if _ended(listing) or (oldest is not None and oldest < position.since):
        return _page(position, records, None, position.since, None)
    assert oldest is not None
    if position.page >= RUN_PAGES:
        # A backfill ends where it stopped: it covers the orders created after its oldest order
        # (orders created at that second may follow), and another backfill continues from there.
        # A bound reached before any order of the window (the widened dates' margin alone holds
        # more pages) would repeat the same pages at every backfill, so it fails instead.
        end = oldest + timedelta(seconds=1)
        if end >= position.until:
            raise ProviderError(ErrorKind.PERMANENT, "backlog_too_large")
        return _page(position, records, None, end, None)
    following = replace(position, page=position.page + 1, last=oldest)
    return _page(position, records, following, None, None)


# One page of a pass (section 4), shared by the live adapter and the synthetic twin: one list
# page and, for an hourly pass, the probe of its last order. now is the adapter's clock.
def read_page(get: Get, position: Position, now: datetime) -> ProviderPage:
    if position.page > RUN_PAGES:
        raise ProviderError(ErrorKind.PERMANENT, "backlog_too_large")
    if now - position.started > PASS_WINDOW:
        return _restart(position, now)
    listing = parse_listing(get("orders", list_query(position)))
    if listing.current not in (None, position.page) or (not listing.orders and position.page > 1):
        return _restart(position, now)
    if position.mode == "updates":
        return _updates(get, position, listing, now)
    return _created(position, listing)


def signature(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _header(headers: Mapping[str, str], name: str) -> str | None:
    found = [value for key, value in headers.items() if key.lower() == name]
    return found[0] if len(found) == 1 else None


# Verify a delivery of the Signature strategy over the exact raw body (section 3). Its event ID
# is the digest of that body, so a retried or replayed body is a duplicate; it names the store
# (merchant) it concerns. The Token strategy and an unsigned body are refused.
def verify_webhook(
    headers: Mapping[str, str], body: bytes, secrets_: Sequence[str]
) -> WebhookDelivery:
    if len(body) > MAX_WEBHOOK_BODY:
        raise WebhookRejected("invalid_delivery")
    strategy = _header(headers, "x-salla-security-strategy")
    given = _header(headers, "x-salla-signature")
    if (
        strategy is None
        or strategy.strip().lower() != "signature"
        or given is None
        or re.fullmatch(r"[0-9a-fA-F]{64}", given) is None
    ):
        raise WebhookRejected("signature_invalid")
    if not any(
        hmac.compare_digest(given.lower(), signature(body, secret)) for secret in secrets_ if secret
    ):
        raise WebhookRejected("signature_invalid")
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise WebhookRejected("invalid_delivery") from None
    merchant = _identifier(data.get("merchant")) if isinstance(data, dict) else None
    if merchant is None:
        raise WebhookRejected("invalid_delivery")
    assert isinstance(data, dict)
    event = data.get("event")
    return WebhookDelivery(
        event_id="salla:" + hashlib.sha256(body).hexdigest(),
        external_account_id=str(merchant),
        topic=event if isinstance(event, str) and EVENT.fullmatch(event) else None,
    )


__all__ = [
    "ADAPTER_VERSION",
    "Listing",
    "OrderRead",
    "Position",
    "Reply",
    "StoreInfo",
    "TokenAnswer",
    "When",
    "authorize_url",
    "decode_position",
    "encode_position",
    "first_position",
    "header_number",
    "http_error",
    "parse_listing",
    "parse_order",
    "parse_store",
    "parse_time",
    "parse_token",
    "parse_updated",
    "parse_when",
    "read_page",
    "record",
    "span_record",
    "token_error",
    "verify_webhook",
]
