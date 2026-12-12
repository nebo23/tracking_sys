"""Zid contract, gate, reader and live adapter cases (specification 021-B2.2, D-127 and D-145).

Pure cases: the authorize address, token and store answers, refusals, zoneless dates, orders and
lists, the gated outcome of every fact, read positions, the windowed reader through an in-memory
Merchant API, and the live adapter through a recorded transport. Nothing contacts Zid; every
store, token and order is synthetic.
"""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, parse_qsl, urlsplit
from zoneinfo import ZoneInfo

import pytest
from pydantic import SecretStr, ValidationError

from app.commerce import zid_api as api
from app.commerce.mapping import fact_of, gated
from app.commerce.profiles import ZID
from app.commerce.salla_api import Reply
from app.config import Settings
from app.connectors.contracts import ErrorKind, ProviderError, WebhookRejected
from app.connectors.zid import ZidClient, ZidProvider
from app.services.connectors import build_providers

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
STORE_ID = "556677"
RIYADH, CAIRO = ZoneInfo("Asia/Riyadh"), ZoneInfo("Africa/Cairo")
STORE = api.StoreInfo(STORE_ID, "Kit Zid Store", "Asia/Riyadh")
CLIENT_ID, CLIENT_SECRET = "kit-zid-client", "kit-zid-client-secret"
REDIRECT = "https://localhost/connectors/oauth/callback"
STATE = "synthetic-state-000000000000000000000001"
TOKENS = {
    "token_type": "Bearer",
    "expires_in": 94_608_000,
    "authorization": "kit.jwt.authorization",
    "access_token": "kit-manager-token",
    "refresh_token": "kit-refresh-token",
}


def code(error: ProviderError) -> tuple[ErrorKind, str]:
    return error.kind, error.provider_code


def refused(call, *args, **kwargs) -> tuple[ErrorKind, str]:
    with pytest.raises(ProviderError) as raised:
        call(*args, **kwargs)
    return code(raised.value)


INVALID = (ErrorKind.PERMANENT, "invalid_answer")


def wall(moment: datetime, zone: ZoneInfo | None = RIYADH) -> str:
    return moment.astimezone(zone or UTC).strftime("%Y-%m-%d %H:%M:%S")


def order(number: int, updated: datetime, created: datetime | None = None, **values):
    item = {
        "id": number,
        "store_id": int(STORE_ID),
        "code": f"KIT{number}",
        "currency_code": "SAR",
        "payment_status": "paid",
        "payment": {"method": {"code": "zidpay"}},
        "order_total": "124.15",
        "transaction_reference": "kit-reference",
        "customer": {"name": "Synthetic Buyer"},
        "created_at": wall(created or updated),
        "updated_at": wall(updated),
    }
    return {**item, **values}


# An in-memory Merchant API: orders as (number, created, updated), filtered by an inclusive
# instant window, sorted by creation time and cut into pages by number.
class Merchant:
    def __init__(self, orders=(), *, zone: ZoneInfo | None = RIYADH, day_only: bool = False):
        self.orders = list(orders)
        self.zone, self.day_only = zone, day_only
        self.queries: list[dict[str, str]] = []
        self.before = lambda: None

    def get(self, resource, query):
        assert resource == api.ORDERS_RESOURCE
        self.before()
        self.queries.append(dict(query))
        start, stop = (
            datetime.strptime(query[name], "%Y-%m-%dT%H:%M:%S.%f%z")
            for name in ("date_from", "date_to")
        )
        if self.day_only:
            start = start.replace(hour=0, minute=0, second=0)
            stop = stop.replace(hour=23, minute=59, second=59)
        at = 1 if query["date_attribute"] == "created_at" else 2
        found = sorted(
            (row for row in self.orders if start <= row[at] <= stop),
            key=lambda row: (row[1], row[0]),
        )
        size, page = int(query["per_page"]), int(query["page"])
        chunk = found[(page - 1) * size : page * size]
        return {
            "status": "object",
            "orders": [
                order(
                    number,
                    updated,
                    created,
                    created_at=wall(created, self.zone),
                    updated_at=wall(updated, self.zone),
                )
                for number, created, updated in chunk
            ],
            "grand_total": len(found),
        }


# A whole run: pages from a position until the run's last page.
def run(merchant, since=None, until=None, now=NOW, store=STORE, limit=2000):
    position = api.first_position(since, until, now, store)
    seen: dict[str, int] = {}
    for _ in range(limit):
        page = api.read_page(merchant.get, position)
        for item in page.records:
            seen[item.provider_object_id] = seen.get(item.provider_object_id, 0) + 1
        assert page.account_attributes == {"store_id": store.store_id}
        if page.next_cursor is None:
            return {int(ref.removeprefix("zid:order:")) for ref in seen}, page
        assert len(page.next_cursor) <= 512
        position = api.decode_position(page.next_cursor)
    raise AssertionError("The run did not end.")


# The hourly passes after a watermark, until one of them reaches the present.
def passes(merchant, since):
    seen: set[int] = set()
    runs = 0
    while since < NOW:
        found, page = run(merchant, since)
        assert page.complete_through > since
        seen, since, runs = seen | found, page.complete_through, runs + 1
    return seen, runs


# Authorization and tokens --------------------------------------------------------------------


def test_the_authorize_address_carries_connects_state_and_no_scope_or_challenge():
    url = api.authorize_url(CLIENT_ID, state=STATE, redirect_uri=REDIRECT)
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://oauth.zid.sa/oauth/authorize"
    assert {key: value[0] for key, value in parse_qs(parts.query).items()} == {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT,
        "response_type": "code",
        "state": STATE,
    }


def test_a_token_answer_keeps_its_pair_its_refresh_token_and_its_seconds():
    answer = api.parse_token({**TOKENS, "extra": "ignored"})
    assert (answer.authorization, answer.manager, answer.refresh, answer.expires_in) == (
        "kit.jwt.authorization",
        "kit-manager-token",
        "kit-refresh-token",
        94_608_000,
    )
    assert "kit" not in repr(answer)
    pair = api.pack_tokens(answer.authorization, answer.manager)
    assert api.unpack_tokens(pair) == ("kit.jwt.authorization", "kit-manager-token")
    for broken in ("one-token", "a b c", "", " x", "ث y"):
        assert refused(api.unpack_tokens, broken) == (ErrorKind.UNAUTHORIZED, "session_invalid")


@pytest.mark.parametrize(
    "changes",
    [
        {"authorization": None},
        {"access_token": ""},
        {"access_token": "two tokens"},
        {"refresh_token": 7},
        {"refresh_token": "سر"},
        {"authorization": "x" * 8193},
        {"expires_in": "94608000"},
        {"expires_in": True},
        {"expires_in": 0},
        {"expires_in": 10**30},
        {"expires_in": 1.5},
    ],
)
def test_an_unusual_token_answer_is_refused(changes):
    assert refused(api.parse_token, {**TOKENS, **changes}) == INVALID


def test_a_token_answer_that_is_no_object_is_refused():
    for body in (None, [], "x", 3):
        assert refused(api.parse_token, body) == INVALID


def envelope(value: str | None):
    return {"status": "error", "message": {"code": value, "description": "انتهت الجلسة"}}


# Zid refuses a refresh in two shapes and never says which cause in a code: every 4xx asks for
# a new authorization, and nothing reads the description.
@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, TOKENS, None),
        (400, envelope(None), (ErrorKind.UNAUTHORIZED, "invalid_grant")),
        (400, {"error": "invalid_request"}, (ErrorKind.UNAUTHORIZED, "invalid_grant")),
        (401, None, (ErrorKind.UNAUTHORIZED, "invalid_grant")),
        (422, envelope("ERROR_POPUP_OK"), (ErrorKind.UNAUTHORIZED, "invalid_grant")),
        (429, envelope("MSG_HIDDEN"), (ErrorKind.RATE_LIMITED, "rate_limited")),
        (500, envelope("MSG_HIDDEN"), (ErrorKind.RETRYABLE, "store_unavailable")),
        (503, None, (ErrorKind.RETRYABLE, "store_unavailable")),
    ],
)
def test_token_refusals_map_to_closed_kinds(status, body, expected):
    error = api.token_error(status, body, None)
    assert (code(error) if error is not None else None) == expected


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (204, None, None),
        (302, None, (ErrorKind.PERMANENT, "redirect_refused")),
        (401, envelope("ERROR_SESSION_INVALID"), (ErrorKind.UNAUTHORIZED, "session_invalid")),
        (401, envelope(None), (ErrorKind.UNAUTHORIZED, "scopes_missing")),
        (
            403,
            envelope("APP_PERMISSIONS_PENDING_APPROVAL"),
            (ErrorKind.UNAUTHORIZED, "consent_required"),
        ),
        (403, envelope("APP_PERMISSION_REMOVED"), (ErrorKind.UNAUTHORIZED, "consent_required")),
        (403, envelope("SUBSCRIPTION"), (ErrorKind.RETRYABLE, "store_unavailable")),
        (403, "not json", (ErrorKind.RETRYABLE, "store_unavailable")),
        (404, envelope("ERROR_SESSION_INVALID"), (ErrorKind.UNAUTHORIZED, "store_not_found")),
        (404, None, (ErrorKind.PERMANENT, "not_found")),
        (422, envelope("ERROR_POPUP_OK"), (ErrorKind.PERMANENT, "invalid_request")),
        (418, None, (ErrorKind.PERMANENT, "store_refused")),
        (500, envelope("MSG_HIDDEN"), (ErrorKind.RETRYABLE, "store_unavailable")),
    ],
)
def test_http_statuses_map_to_closed_kinds(status, body, expected):
    error = api.http_error(status, body)
    assert (code(error) if error is not None else None) == expected


# R054-01: a Retry-After that is not a whole number of seconds from 0 to 3,600 waits the
# documented window instead of failing the worker.
@pytest.mark.parametrize(
    ("value", "wait"),
    [
        ("0", 0),
        ("30", 30),
        ("3600", 3600),
        ("3601", 60),
        ("-5", 60),
        ("1.5", 60),
        ("²", 60),
        ("9" * 5000, 60),
        ("Wed, 21 Oct 2026 07:28:00 GMT", 60),
        ("", 60),
        (None, 60),
    ],
)
def test_a_retry_after_is_bounded(value, wait):
    error = api.http_error(429, envelope("MSG_HIDDEN"), value)
    assert error is not None and (error.kind, error.retry_after) == (ErrorKind.RATE_LIMITED, wait)


# The store, dates and orders -----------------------------------------------------------------


def test_the_store_answer_gives_only_its_id_title_and_zone():
    store = {
        "id": 556677,
        "title": " Kit Zid Store ",
        "timezone": "Asia/Riyadh",
        "email": "owner@example.invalid",
        "phone": "+966500000000",
    }
    assert api.parse_store({"store": store}) == STORE
    assert api.parse_store({"store": {"id": 5, "title": 3, "timezone": ["x"]}}) == (
        api.StoreInfo("5", None, None)
    )
    for body in (
        None,
        {},
        {"store": []},
        {"store": {**store, "id": "556677"}},
        {"store": {**store, "id": True}},
        {"store": {**store, "id": 0}},
        {"store": {**store, "id": 10**20}},
    ):
        assert refused(api.parse_store, body) == INVALID


@pytest.mark.parametrize("zone", [None, "", "Mars/Olympus", "../etc/passwd", "America", "توقيت"])
def test_a_zone_that_is_no_known_name_fails_the_run(zone):
    assert refused(api.place_of, zone) == INVALID
    assert refused(api.first_position, None, None, NOW, api.StoreInfo("5", None, zone)) == INVALID


def test_a_date_names_its_instants_in_utc_and_in_the_stores_zone():
    assert api.instants("2026-12-12 15:00:00", RIYADH) == (
        datetime(2026, 12, 12, 12, tzinfo=UTC),
        datetime(2026, 12, 12, 15, tzinfo=UTC),
    )
    # Cairo's clocks went back from midnight to 23:00 on 2026-10-29: 23:30 happened twice
    # (D-142), and with UTC the date names three instants.
    assert api.instants("2026-10-29 23:30:00", CAIRO) == (
        datetime(2026, 10, 29, 20, 30, tzinfo=UTC),
        datetime(2026, 10, 29, 21, 30, tzinfo=UTC),
        datetime(2026, 10, 29, 23, 30, tzinfo=UTC),
    )
    # A skipped hour names no second local instant, and a store on UTC names one.
    assert len(api.instants("2026-04-24 00:30:00", CAIRO)) == 2
    assert len(api.instants("2026-12-12 15:00:00", ZoneInfo("UTC"))) == 1


@pytest.mark.parametrize(
    "value",
    [
        None,
        7,
        "",
        "2026-12-12",
        "2026-12-12T15:00:00Z",
        "2026-13-12 15:00:00",
        "2026-02-30 15:00:00",
        "0001-01-01 00:00:00",
        "٢٠٢٦-١٢-١٢ ١٥:٠٠:٠٠",
        "2026-12-12 15:00:00 ",
    ],
)
def test_an_unusual_date_is_an_invalid_answer(value):
    assert refused(api.instants, value, RIYADH) == INVALID


def test_an_order_keeps_only_the_allow_listed_fields():
    read = api.parse_order(order(7, NOW, NOW - timedelta(days=1)), STORE_ID, RIYADH)
    assert (read.ref, read.status, read.method, read.currency) == (
        "zid:order:7",
        "paid",
        "zidpay",
        "SAR",
    )
    assert read.updated == (NOW, NOW + timedelta(hours=3))
    # The examples of the documentation show the method as a bare code.
    bare = api.parse_order(order(7, NOW, payment={"method": "zid_cod"}), STORE_ID, RIYADH)
    assert bare.method == "zid_cod"
    # Zid documents a currency it does not state.
    assert api.parse_order(order(7, NOW, currency_code=None), STORE_ID, RIYADH).currency is None
    kept = api.record(read, STORE_ID)
    assert kept.observed_at == NOW
    assert kept.attributes == {
        "store_id": STORE_ID,
        "order": "zid:order:7",
        "order_test": False,
        "test": False,
        "kind": "sale",
        "status": "unknown",
        "gateway": "zidpay",
        "manual": False,
        "amount": None,
        "currency": "SAR",
        "parent": None,
        "processed_at": "2026-12-11T12:00:00Z",
        "truncated": False,
        "source_status": "paid",
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"id": None},
        {"id": "7"},
        {"id": True},
        {"id": -1},
        {"id": 10**20},
        {"payment_status": None},
        {"payment_status": ["paid"]},
        {"payment_status": ""},
        {"payment_status": "x" * 65},
        {"payment": None},
        {"payment": {"method": None}},
        {"payment": {"method": {"code": 4}}},
        {"payment": {"method": {"code": "two words"}}},
        {"payment": {"method": {"code": "x" * 65}}},
        {"payment": {"method": {"code": "بطاقة"}}},
        {"currency_code": "sar"},
        {"currency_code": 682},
        {"currency_code": "ريال"},
        {"created_at": None},
        {"updated_at": "soon"},
    ],
)
def test_a_value_that_cannot_be_stored_is_an_invalid_answer(changes):
    item = {**order(7, NOW), **changes}
    assert refused(api.parse_order, item, STORE_ID, RIYADH) == INVALID


def test_an_order_of_another_store_fails_the_run():
    expected = (ErrorKind.PERMANENT, "store_mismatch")
    for other in (999, None, STORE_ID):
        item = order(7, NOW, store_id=other)
        assert refused(api.parse_order, item, STORE_ID, RIYADH) == expected


def outcome(**changes) -> str:
    read = api.parse_order(order(7, NOW, **changes), STORE_ID, RIYADH)
    item = api.record(read, STORE_ID)
    return gated(fact_of(item.provider_object_id, item.observed_at, item.attributes, ZID)).outcome


# D-145: whatever an order says, nothing posts; only the explicit unsupported cases differ.
def test_every_order_is_recorded_without_posting():
    for status in sorted(api.STATUSES):
        assert outcome(payment_status=status) == "unconfirmed"
    for method in sorted(api.METHODS):
        assert outcome(payment={"method": {"code": method}}) == "unconfirmed"
    assert outcome(payment_status="partially_refunded") == "unsupported"
    assert outcome(payment={"method": {"code": "new_gateway"}}) == "unsupported"
    assert outcome(currency_code="ZZZ") == "unsupported_currency"
    assert outcome(currency_code=None) == "unsupported_currency"
    assert len(api.METHODS) == 44
    assert ZID.gated and ZID.bound_account


def test_a_list_is_bounded_and_agrees_with_its_counts():
    items = [order(number, NOW) for number in range(1, 4)]

    def listing(body):
        return api.parse_listing(body, STORE_ID, RIYADH)

    assert len(listing({"orders": items, "grand_total": 3, "total_order_count": 517})) == 3
    # The counts' scope is not stated, so a larger or an unusual one decides nothing.
    assert len(listing({"orders": items, "grand_total": "many", "total_order_count": None})) == 3
    assert listing({"orders": []}) == ()
    for body in (
        None,
        [],
        {"orders": None},
        {"orders": {}},
        {"orders": [None]},
        {"orders": items, "grand_total": 2},
        {"orders": items, "total_order_count": 0},
        {"orders": [order(number, NOW) for number in range(1, 102)]},
    ):
        assert refused(listing, body) == INVALID


# Positions and windows -----------------------------------------------------------------------


def test_a_first_pass_reads_a_day_and_a_later_one_overlaps_its_watermark():
    first = api.first_position(None, None, NOW.replace(microsecond=9), STORE)
    assert (first.floor, first.ceiling, first.edge) == (NOW - timedelta(days=1), NOW, first.floor)
    since = NOW - timedelta(hours=1)
    later = api.first_position(since, None, NOW, STORE)
    assert (later.floor, later.since) == (since - timedelta(minutes=30), since)
    assert api.list_query(later) == {
        "page": "1",
        "per_page": "100",
        "payload_type": "simple",
        "date_attribute": "updated_at",
        "date_from": "2026-12-12T10:29:59.000+0000",
        "date_to": "2026-12-12T12:00:01.000+0000",
        "order_by": "created_at",
        "sort_by": "asc",
    }
    backfill = api.first_position(NOW - timedelta(days=30), NOW, NOW, STORE)
    assert (backfill.mode, backfill.edge) == ("created", NOW)
    assert api.list_query(backfill)["date_attribute"] == "created_at"
    for since, until in ((None, NOW), (NOW, NOW)):
        assert refused(api.first_position, since, until, NOW, STORE) == (
            ErrorKind.PERMANENT,
            "invalid_window",
        )


def test_positions_round_trip_and_refuse_tampering():
    start = api.first_position(NOW - timedelta(hours=1), None, NOW, STORE)
    scan = api.Scan(3, 2, 2**64 - 1, 5)
    for position in (start, api.replace(start, width=1, reads=7, scan=scan)):
        assert api.decode_position(api.encode_position(position)) == position
    good = api.encode_position(start).split("|")
    expected = (ErrorKind.PERMANENT, "invalid_cursor")
    changes = {
        0: "s1",
        1: "sideways",
        3: "",
        4: "x",
        5: str(int(good[4]) + 1),
        6: "²",
        7: "-1",
        8: "0",
        9: "../zone",
        10: "999",
    }
    for index, value in changes.items():
        broken = [*good]
        broken[index] = value
        assert refused(api.decode_position, "|".join(broken)) == expected, index
    assert refused(api.decode_position, "|".join(good[:-1])) == expected
    assert refused(api.decode_position, "z1|" + "9" * 600) == expected


# The reader ----------------------------------------------------------------------------------


def spread(count: int, start: datetime, stop: datetime, first: int = 1):
    step = (stop - start) / count
    moments = [(start + step * index).replace(microsecond=0) for index in range(count)]
    return [(first + index, at, at) for index, at in enumerate(moments)]


@pytest.mark.parametrize("zone", [RIYADH, None])
def test_an_hourly_pass_splits_full_windows_and_reads_every_order(zone):
    since = NOW - timedelta(hours=6)
    merchant = Merchant(spread(730, since, NOW), zone=zone)
    seen, page = run(merchant, since)
    assert seen == set(range(1, 731))
    assert (page.covered_from, page.complete_through) == (since - timedelta(minutes=30), NOW)
    # Every request asked for a first page: a window is read again in halves, never by a page
    # number of a list that can change.
    assert {query["page"] for query in merchant.queries} == {"1"}
    assert len(merchant.queries) <= 30


def test_a_quiet_store_costs_one_read():
    merchant = Merchant()
    seen, page = run(merchant, NOW - timedelta(hours=1))
    assert (seen, len(merchant.queries)) == (set(), 1)
    assert page.complete_through == NOW


def test_an_order_updated_during_the_pass_is_left_to_the_next_one():
    since = NOW - timedelta(hours=2)
    merchant = Merchant(spread(150, since, NOW))
    moved = []

    def before():
        # After the first read, an order the pass has not reached yet is updated.
        if len(merchant.queries) == 1 and not moved:
            number, created, _ = merchant.orders[149]
            merchant.orders[149] = (number, created, NOW + timedelta(minutes=5))
            moved.append(number)

    merchant.before = before
    seen, page = run(merchant, since)
    assert seen == set(range(1, 150)) and page.complete_through == NOW
    again, _ = run(merchant, page.complete_through, now=NOW + timedelta(hours=1))
    assert 150 in again


# A run ends at its bound with the windows it completed; the next one goes on from there, and
# nothing is skipped.
def test_a_backlog_continues_in_the_next_runs():
    since = NOW - timedelta(hours=24)
    merchant = Merchant(spread(9_000, since, NOW))
    _, page = run(merchant, since)
    assert len(merchant.queries) == api.RUN_READS and page.complete_through < NOW
    seen, runs = passes(merchant, since)
    assert seen == set(range(1, 9_001)) and runs > 1


# The overlap below the watermark is read whole whatever the bound: a run that stopped inside it
# would repeat it for ever.
def test_a_busy_overlap_never_stops_the_stream():
    since = NOW - timedelta(minutes=40)
    merchant = Merchant(spread(8_000, since - timedelta(minutes=30), NOW))
    _, page = run(merchant, since)
    assert len(merchant.queries) > api.RUN_READS
    assert page.complete_through > since


def test_a_cut_run_resumes_at_its_first_incomplete_window():
    since = NOW - timedelta(hours=6)
    merchant = Merchant(spread(400, since, NOW))
    position = api.first_position(since, None, NOW, STORE)
    while not position.reads or position.edge == position.floor:
        position = api.decode_position(api.read_page(merchant.get, position).next_cursor)
    edge = position.edge
    limited = ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", retry_after=30)

    def failing(resource, query):
        raise limited

    with pytest.raises(ProviderError):
        api.read_page(failing, position)
    merchant.queries.clear()
    api.read_page(merchant.get, api.decode_position(api.encode_position(position)))
    assert merchant.queries[0]["date_from"] == api.list_query(position)["date_from"]
    assert position.edge == edge


def bulk(count: int, at: datetime, first: int = 1):
    return [(first + index, at - timedelta(days=5, seconds=index), at) for index in range(count)]


def test_a_full_second_is_read_page_by_page_until_two_readings_agree():
    at = NOW - timedelta(minutes=20)
    merchant = Merchant(bulk(250, at) + spread(5, NOW - timedelta(minutes=10), NOW, 900))
    seen, _ = passes(merchant, NOW - timedelta(hours=1))
    assert seen == {*range(1, 251), *range(900, 905)}
    pages = [query["page"] for query in merchant.queries if query["page"] != "1"]
    # Every second whose widened window holds the bulk change is read twice, in three pages.
    assert pages.count("2") == pages.count("3") and len(pages) >= 4


def test_a_second_whose_readings_never_agree_fails_the_run():
    at = NOW - timedelta(minutes=20)
    merchant = Merchant(bulk(250, at))

    def before():
        # At every later page another order of the second is updated again and leaves it.
        if len(merchant.orders) > 150 and merchant.queries[-1:] != []:
            if merchant.queries[-1]["page"] == "2":
                merchant.orders.pop()

    merchant.before = before
    assert refused(run, merchant, NOW - timedelta(hours=1)) == (
        ErrorKind.PERMANENT,
        "pagination_unstable",
    )


def test_a_second_that_empties_below_a_page_is_complete():
    at = NOW - timedelta(minutes=20)
    merchant = Merchant(bulk(120, at))

    def before():
        if merchant.queries and merchant.queries[-1]["page"] == "2":
            merchant.orders = [(n, c, NOW + timedelta(hours=1)) for n, c, _ in merchant.orders]

    merchant.before = before
    seen, page = run(merchant, NOW - timedelta(hours=1))
    assert seen == set(range(1, 121)) and page.complete_through == NOW


# A filter that honours only the date lists orders outside the window by every reading.
def test_a_filter_that_honours_only_the_date_is_caught():
    merchant = Merchant(spread(3, NOW - timedelta(hours=11), NOW - timedelta(hours=9)))
    merchant.day_only = True
    assert refused(run, merchant, NOW - timedelta(hours=1)) == (
        ErrorKind.PERMANENT,
        "unsupported_filter",
    )


def test_a_pass_across_a_repeated_hour_keeps_the_earliest_instant():
    store = api.StoreInfo(STORE_ID, None, "Africa/Cairo")
    # 23:30 on 2026-10-29 happened twice in Cairo: at 20:30 and at 21:30 UTC.
    later = datetime(2026, 10, 29, 21, 30, tzinfo=UTC)
    merchant = Merchant([(1, later, later)], zone=CAIRO)
    now = datetime(2026, 10, 29, 22, 0, tzinfo=UTC)
    position = api.first_position(now - timedelta(minutes=15), None, now, store)
    page = api.read_page(merchant.get, position)
    assert [item.observed_at for item in page.records] == [later - timedelta(hours=1)]
    # Coverage moves by Connect's own bounds, never by a date of the answer.
    assert page.complete_through == now


def test_a_backfill_reads_downwards_and_covers_one_unbroken_span():
    until, since = NOW - timedelta(days=2), NOW - timedelta(days=62)
    merchant = Merchant(
        [
            *spread(6_000, since, until),
            *spread(50, until + timedelta(minutes=1), NOW, 7_000),
            *spread(50, since - timedelta(days=3), since - timedelta(minutes=1), 8_000),
        ],
        zone=None,
    )
    seen, page = run(merchant, since, until)
    assert page.complete_through is None and since < page.covered_from < until
    created = {number: at for number, at, _ in merchant.orders}
    below = {number for number in range(1, 6_001) if created[number] >= page.covered_from}
    # Every order of the covered span was read, and none above the window.
    assert below <= seen and seen <= set(range(1, 6_001))
    while page.covered_from > since:
        found, page = run(merchant, since, page.covered_from)
        seen |= found
    assert set(range(1, 6_001)) <= seen and page.covered_from == since


def test_a_backfill_keeps_an_order_by_any_of_its_readings():
    until, since = NOW - timedelta(days=1), NOW - timedelta(days=3)
    # Written in Riyadh's time, the first order reads as after the window in UTC; the second is
    # one second above it, inside the margin alone.
    edge = until - timedelta(hours=1)
    merchant = Merchant([(1, edge, edge)])
    seen, _ = run(merchant, since, until)
    assert seen == {1}
    merchant = Merchant([(2, until, until)], zone=None)
    assert run(merchant, since, until, store=api.StoreInfo(STORE_ID, None, "UTC"))[0] == set()


# The live adapter ----------------------------------------------------------------------------


class Wire:
    def __init__(self, *answers):
        self.answers, self.sent = list(answers), []

    def send(self, method, url, headers, body):
        self.sent.append((method, url, dict(headers), dict(parse_qsl((body or b"").decode()))))
        return self.answers.pop(0)


def adapter(wire, **options):
    options.setdefault("pause", lambda seconds: None)
    return ZidProvider(
        CLIENT_ID, CLIENT_SECRET, REDIRECT, transport=wire.send, clock=lambda: NOW, **options
    )


STORE_ANSWER = Reply(
    200, {"store": {"id": 556677, "title": "Kit Zid Store", "timezone": "Asia/Riyadh"}}
)


def test_the_exchange_sends_the_code_once_then_proves_both_scopes():
    wire = Wire(Reply(200, TOKENS), STORE_ANSWER, Reply(200, {"orders": [{"any": 1}]}))
    grant = adapter(wire).exchange(code="kit-code", code_verifier=None, redirect_uri=REDIRECT)
    assert (grant.external_account_id, grant.account_label, grant.account_kind) == (
        STORE_ID,
        "Kit Zid Store",
        None,
    )
    assert set(grant.scopes) == set(api.SCOPES)
    assert grant.access_expires_at == NOW + timedelta(seconds=94_608_000)
    assert grant.refresh_expires_at == NOW + timedelta(days=365)
    assert "kit" not in repr(grant).replace(STORE_ID, "")
    method, url, _, form = wire.sent[0]
    assert (method, url) == ("POST", "https://oauth.zid.sa/oauth/token")
    assert form == {
        "grant_type": "authorization_code",
        "code": "kit-code",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "redirect_uri": REDIRECT,
    }
    assert [item[1] for item in wire.sent[1:]] == [
        "https://api.zid.sa/v1/managers/account/store",
        "https://api.zid.sa/v1/managers/store/orders?page=1&per_page=1&payload_type=simple",
    ]
    for _, _, headers, _ in wire.sent[1:]:
        assert headers == {
            "Authorization": "Bearer kit.jwt.authorization",
            "X-Manager-Token": "kit-manager-token",
            "Accept": "application/json",
            "Accept-Language": "en",
        }


@pytest.mark.parametrize(
    "answer",
    [Reply(401, envelope(None)), Reply(403, envelope("APP_PERMISSIONS_PENDING_APPROVAL"))],
)
def test_a_refused_probe_leaves_its_scope_out_of_the_grant(answer):
    def exchanged(*answers):
        provider = adapter(Wire(Reply(200, TOKENS), *answers))
        return provider.exchange(code="kit-code", code_verifier=None, redirect_uri=REDIRECT)

    assert exchanged(answer).scopes == ()
    assert exchanged(STORE_ANSWER, answer).scopes == ("third_store_details_read",)
    for status, kind in ((503, ErrorKind.RETRYABLE), (422, ErrorKind.PERMANENT)):
        with pytest.raises(ProviderError) as raised:
            exchanged(STORE_ANSWER, Reply(status, envelope("MSG_HIDDEN")))
        assert raised.value.kind is kind


def test_a_refresh_rotates_the_three_tokens_together():
    rotated = {**TOKENS, "authorization": "j2", "access_token": "m2", "refresh_token": "r2"}
    wire = Wire(Reply(200, rotated), Reply(400, envelope(None)))
    provider = adapter(wire)
    grant = provider.refresh("kit-refresh-token")
    assert (grant.access_token, grant.refresh_token) == ("j2 m2", "r2")
    assert wire.sent[0][3] == {
        "grant_type": "refresh_token",
        "refresh_token": "kit-refresh-token",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "redirect_uri": REDIRECT,
    }
    assert refused(provider.refresh, "r2") == (ErrorKind.UNAUTHORIZED, "invalid_grant")


def test_a_pass_reads_the_store_once_and_paces_its_requests():
    ticks, pauses = [100.0], []

    def pause(seconds):
        pauses.append(round(seconds, 3))
        ticks[0] += seconds

    items = [order(number, NOW - timedelta(minutes=number % 50)) for number in range(1, 101)]
    wire = Wire(STORE_ANSWER, Reply(200, {"orders": items}), Reply(200, {"orders": []}))
    provider = adapter(wire, monotonic=lambda: ticks[0], pause=pause)
    pair = api.pack_tokens("j", "m")
    first = provider.fetch_page(pair, stream="orders", since=NOW - timedelta(hours=1))
    assert first.records == () and first.next_cursor is not None
    provider.fetch_page(pair, stream="orders", cursor=first.next_cursor)
    assert pauses == [1.2, 1.2]
    resources = [urlsplit(item[1]).path for item in wire.sent]
    assert resources == ["/v1/managers/account/store", *["/v1/managers/store/orders"] * 2]


def test_the_adapter_refuses_what_it_does_not_offer():
    provider = adapter(Wire())
    assert provider.revoke("token", "access_token") == "unsupported"
    assert "kit" not in repr(provider)
    assert refused(provider.fetch_page, "a b", stream="other")[1] == "unknown_stream"
    assert refused(provider.fetch_page, "one", stream="orders") == (
        ErrorKind.UNAUTHORIZED,
        "session_invalid",
    )
    assert refused(provider.describe_account, "a b", "x")[1] == "no_named_account"
    with pytest.raises(WebhookRejected):
        provider.verify_webhook({}, b"{}", NOW)
    capability = provider.capability
    assert not capability.webhooks and capability.revocation_scope == "unsupported"
    assert capability.refresh_ahead_seconds == 30 * 86400
    assert capability.authorization_check_days == 300


@pytest.mark.parametrize(
    "url",
    [
        "http://api.zid.sa/v1/managers/store/orders",
        "https://api.zid.sa.example.invalid/v1",
        "https://api.salla.dev/admin/v2/orders",
        "https://user@api.zid.sa/v1",
        "https://api.zid.sa:8443/v1",
        "https://api.zid.sa/v1#part",
    ],
)
def test_the_client_sends_only_to_zids_two_hosts(url, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A connection was opened.")

    monkeypatch.setattr("app.connectors.salla.DeadlineConnection", refuse)
    assert refused(ZidClient().send, "GET", url, {}, None) == (
        ErrorKind.PERMANENT,
        "invalid_address",
    )


# Settings and registration -------------------------------------------------------------------

ENABLED = {
    "connector_zid_enabled": True,
    "zid_client_id": CLIENT_ID,
    "zid_client_secret": SecretStr(CLIENT_SECRET),
}


def test_the_live_adapter_registers_only_when_enabled_and_its_rule_is_current(settings):
    today = datetime(2026, 12, 12, tzinfo=UTC).date()
    assert "zid" not in build_providers(settings, today)
    enabled = settings.model_copy(update=ENABLED)
    assert isinstance(build_providers(enabled, today)["zid"], ZidProvider)
    # After the review date of zid.merchant_api the adapter leaves the registry.
    assert "zid" not in build_providers(enabled, datetime(2027, 6, 10, tzinfo=UTC).date())


@pytest.mark.parametrize(
    "changes",
    [
        {"zid_client_id": ""},
        {"zid_client_id": " spaced "},
        {"zid_client_id": "x" * 129},
        {"zid_client_secret": SecretStr("")},
        {"zid_client_secret": SecretStr("short")},
        {"zid_client_secret": SecretStr("سر-غير-صالح")},
    ],
)
def test_an_enabled_adapter_needs_its_client_and_secret(settings, changes):
    values = {**settings.model_dump(), **ENABLED}
    Settings(_env_file=None, **values)
    with pytest.raises(ValidationError, match="Zid connector requires"):
        Settings(_env_file=None, **{**values, **changes})


# ZD-1: the owner's own development store only, so no customer account may be opened to it.
def test_customer_access_can_never_name_zid(settings):
    values = {**settings.model_dump(), "connector_customer_access": ("zid",)}
    with pytest.raises(ValidationError, match="cannot name zid"):
        Settings(_env_file=None, **values)
