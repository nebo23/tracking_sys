"""Salla contract, gate, reader and live client cases (specification 021-B2.1, D-127 WB-3,
D-141 (4)).

Pure cases: the authorize address, token and store answers, dates, orders and lists, the gated
outcome of every fact, the webhook signature over the raw body, read positions and the reader's
bounds through a scripted Merchant API, the live adapter's pacing and rate limits through a
recorded transport, and the SallaClient against loopback TLS servers that only these tests
allow. Nothing contacts Salla; every store, token and order is synthetic.
"""

import hashlib
import http.server
import json
import socket
import ssl
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, parse_qsl, urlsplit
from zoneinfo import ZoneInfo

import pytest
from pydantic import SecretStr, ValidationError

from app.commerce import salla_api as api
from app.commerce.mapping import fact_of, gated
from app.commerce.profiles import SALLA
from app.config import Settings
from app.connectors.contracts import ErrorKind, ProviderError, WebhookRejected
from app.connectors.salla import SallaClient, SallaProvider
from app.services.connectors import build_providers

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
STORE_ID = "1305146709"
STORE = api.StoreInfo(STORE_ID, "Kit Salla Store", "live")
CLIENT_ID = "kit-salla-client"
CLIENT_SECRET = "kit-salla-client-secret"
WEBHOOK_SECRET = "kit-salla-webhook-secret"
STATE = "synthetic-state-000000000000000000000001"
REDIRECT = "https://localhost/connectors/oauth/callback"


def code(error: ProviderError) -> tuple[ErrorKind, str]:
    return error.kind, error.provider_code


# Salla-shaped answers ----------------------------------------------------------------------


def salla_date(moment: datetime, zone: str = "Asia/Riyadh") -> dict[str, object]:
    local = moment.astimezone(ZoneInfo(zone))
    return {
        "date": local.strftime("%Y-%m-%d %H:%M:%S.000000"),
        "timezone_type": 3,
        "timezone": zone,
    }


def salla_order(
    order_id: int,
    created: datetime,
    *,
    slug: object = "completed",
    method: object = "credit_card",
    currency: object = "SAR",
    zone: str = "Asia/Riyadh",
) -> dict[str, object]:
    return {
        "id": order_id,
        "reference_id": order_id + 1000,
        "status": {"id": 1, "name": "Synthetic status", "slug": slug},
        "payment_method": method,
        "total": {"amount": 115, "currency": currency},
        "date": salla_date(created, zone),
        "customer": {"first_name": "Synthetic", "email": "buyer@example.invalid"},
        "items": [{"name": "Synthetic item"}],
    }


def listing(orders: list[dict], current: int, pages: int) -> dict[str, object]:
    return {
        "status": 200,
        "success": True,
        "data": orders,
        "pagination": {
            "count": len(orders),
            "total": pages * 30,
            "perPage": 30,
            "currentPage": current,
            "totalPages": pages,
        },
    }


def details(order_id: int, updated: datetime, zone: str = "Asia/Riyadh") -> dict[str, object]:
    return {
        "status": 200,
        "success": True,
        "data": {"id": order_id, "updated_at": salla_date(updated, zone)},
    }


# Authorization and tokens ------------------------------------------------------------------


def test_the_authorize_address_is_custom_mode_with_connects_state():
    url = api.authorize_url(CLIENT_ID, state=STATE, redirect_uri=REDIRECT)
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == api.AUTHORIZE_URL
    assert parse_qs(parts.query) == {
        "client_id": [CLIENT_ID],
        "response_type": ["code"],
        "redirect_uri": [REDIRECT],
        "scope": ["offline_access"],
        "state": [STATE],
    }
    provider = SallaProvider(CLIENT_ID, CLIENT_SECRET, WEBHOOK_SECRET, transport=Wire())
    assert (
        provider.authorization_url(
            state=STATE, code_challenge="ignored", redirect_uri=REDIRECT, scopes=api.SCOPES
        )
        == url
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("orders.read offline_access", ("offline_access", "orders.read")),
        ("orders.read+offline_access", ("offline_access", "orders.read")),
        ("orders.read,offline_access,orders.read", ("offline_access", "orders.read")),
        ("Orders.Read offline_access <script>", ("offline_access",)),
        (None, ()),
        (["orders.read"], ()),
        ("x" * 2049, ()),
    ],
)
def test_scopes_are_parsed_from_any_documented_separator(value, expected):
    assert api.parse_scopes(value) == expected


def test_token_answers_keep_only_their_tokens_and_scopes():
    flat = api.parse_token(
        {"access_token": "at-1", "refresh_token": "rt-1", "scope": "orders.read offline_access"}
    )
    wrapped = api.parse_token({"data": {"access_token": "at-1", "refresh_token": "rt-1"}})
    assert (flat.access_token, flat.refresh_token) == ("at-1", "rt-1")
    assert flat.scopes == ("offline_access", "orders.read") and wrapped.scopes == ()
    assert "at-1" not in repr(flat) and "rt-1" not in repr(flat)
    for body in (
        None,
        {"access_token": ""},
        {"access_token": "has space"},
        {"access_token": "at-1", "refresh_token": 7},
        {"data": {"refresh_token": "rt-1"}},
    ):
        with pytest.raises(ProviderError) as refused:
            api.parse_token(body)
        assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_answer"), body


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (401, {"error": "invalid_client"}, (ErrorKind.PERMANENT, "client_rejected")),
        (400, {"error": "unauthorized_client"}, (ErrorKind.PERMANENT, "client_rejected")),
        (400, {"error": "invalid_grant"}, (ErrorKind.UNAUTHORIZED, "invalid_grant")),
        (401, {"error": "invalid_request"}, (ErrorKind.UNAUTHORIZED, "invalid_grant")),
        (429, None, (ErrorKind.RATE_LIMITED, "rate_limited")),
        (503, None, (ErrorKind.RETRYABLE, "store_unavailable")),
        (400, None, (ErrorKind.PERMANENT, "store_refused")),
    ],
)
def test_token_refusals_map_to_closed_kinds(status, body, expected):
    error = api.token_error(status, body, None)
    assert error is not None and code(error) == expected
    assert api.token_error(200, {"access_token": "a"}, None) is None


@pytest.mark.parametrize(
    ("status", "retry_after", "expected", "wait"),
    [
        (302, None, (ErrorKind.PERMANENT, "redirect_refused"), None),
        (401, None, (ErrorKind.UNAUTHORIZED, "unauthorized"), None),
        (403, None, (ErrorKind.UNAUTHORIZED, "unauthorized"), None),
        (404, None, (ErrorKind.PERMANENT, "not_found"), None),
        (429, "7", (ErrorKind.RATE_LIMITED, "rate_limited"), 7),
        (429, None, (ErrorKind.RATE_LIMITED, "rate_limited"), api.THROTTLE_DEFAULT),
        (429, "99999", (ErrorKind.RATE_LIMITED, "rate_limited"), 3600),
        (408, None, (ErrorKind.RETRYABLE, "store_unavailable"), None),
        (500, None, (ErrorKind.RETRYABLE, "store_unavailable"), None),
        (422, None, (ErrorKind.PERMANENT, "store_refused"), None),
    ],
)
def test_http_statuses_map_to_closed_kinds(status, retry_after, expected, wait):
    error = api.http_error(status, retry_after)
    assert error is not None and code(error) == expected
    assert error.retry_after == wait
    assert api.http_error(200) is None and api.http_error(204) is None


# Store, dates, orders and lists -----------------------------------------------------------


def test_the_store_answer_gives_only_its_id_name_and_type():
    info = api.parse_store(
        {
            "data": {
                "id": 1305146709,
                "name": "  Kit Store  ",
                "type": "demo",
                "email": "owner@example.invalid",
                "domain": "https://kit.example.invalid",
            }
        }
    )
    assert info == api.StoreInfo("1305146709", "Kit Store", "demo")
    assert api.parse_store({"data": {"id": "42", "name": "", "type": "other"}}) == api.StoreInfo(
        "42", None, None
    )
    assert api.parse_store({"data": {"id": 42, "name": "n" * 300}}).name == "n" * 200
    for body in (None, {"data": []}, {"data": {"id": True}}, {"data": {"id": "042"}}, {}):
        with pytest.raises(ProviderError) as refused:
            api.parse_store(body)
        assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_answer"), body


def test_dates_need_a_named_zone_or_an_exact_offset():
    riyadh = {"date": "2026-12-08 15:00:00.000000", "timezone_type": 3, "timezone": "Asia/Riyadh"}
    assert api.parse_time(riyadh) == NOW
    assert api.parse_time({**riyadh, "date": "2026-12-08 15:00:00"}) == NOW
    offset = {"date": "2026-12-08 14:00:00.000000", "timezone_type": 1, "timezone": "+02:00"}
    assert api.parse_time(offset) == NOW
    for value in (
        {**riyadh, "timezone_type": 2, "timezone": "AST"},
        {**riyadh, "timezone": "Mars/Olympus"},
        {**riyadh, "timezone": "../../etc/passwd"},
        {**offset, "timezone": "+25:00"},
        {**riyadh, "date": "08/12/2026"},
        {**riyadh, "date": "2" * 40},
        "2026-12-08T12:00:00Z",
        None,
    ):
        with pytest.raises(ProviderError) as refused:
            api.parse_time(value)
        assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_answer"), value


def test_orders_keep_only_the_allow_listed_fields():
    order = api.parse_order(salla_order(218100001, NOW))
    assert order == api.OrderRead(218100001, "completed", "credit_card", "SAR", NOW)
    assert order.ref == "salla:order:218100001"
    # A merchant's custom status keeps no text; an odd method is no gateway.
    custom = api.parse_order(salla_order(2, NOW, slug="my custom status", method="pay me!"))
    assert (custom.slug, custom.method) == (None, api.NO_GATEWAY)
    # The currency comes from the total, else from the order.
    item = salla_order(3, NOW, currency=None)
    assert api.parse_order(item).currency is None
    assert api.parse_order({**item, "currency": "EGP"}).currency == "EGP"
    assert api.parse_order(salla_order(4, NOW, currency="sar")).currency is None
    for item in (None, {**salla_order(5, NOW), "id": "5"}, {**salla_order(5, NOW), "id": 0}):
        with pytest.raises(ProviderError):
            api.parse_order(item)


def test_lists_accept_an_empty_answer_and_refuse_a_malformed_one():
    assert api.parse_listing({"data": []}) == api.Listing((), None, None)
    assert api.parse_listing({"data": {}, "status": 200}) == api.Listing((), None, None)
    page = api.parse_listing(listing([salla_order(9, NOW)], 2, 3))
    assert (len(page.orders), page.current, page.pages) == (1, 2, 3)
    wrong_count = listing([salla_order(9, NOW)], 1, 1)
    wrong_count["pagination"]["count"] = 2  # type: ignore[index]
    for body in (
        None,
        {"data": [salla_order(9, NOW)]},
        {"data": "x", "pagination": {}},
        listing([salla_order(9, NOW)] * 101, 1, 1),
        wrong_count,
        {**listing([], 1, 1), "pagination": {"currentPage": -1, "totalPages": 1}},
    ):
        with pytest.raises(ProviderError) as refused:
            api.parse_listing(body)
        assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_answer")


# The gate (SA-2): nothing posts -------------------------------------------------------------


def gated_outcome(order: api.OrderRead, kind: str | None = "live") -> str:
    made = api.record(order, STORE_ID, kind, NOW)
    return gated(fact_of(made.provider_object_id, made.observed_at, made.attributes, SALLA)).outcome


def test_every_order_is_recorded_without_an_amount_and_posts_nothing():
    order = api.OrderRead(7, "completed", "credit_card", "SAR", NOW - timedelta(days=1))
    made = api.record(order, STORE_ID, "live", NOW)
    assert made.provider_object_id == "salla:order:7" and made.observed_at == NOW
    assert made.attributes["amount"] is None and made.attributes["status"] == "unknown"
    assert made.attributes["source_status"] == "completed"
    assert made.attributes["processed_at"] == api.iso(order.created_at)
    assert gated_outcome(order) == "unconfirmed"
    assert gated_outcome(replace(order, method="cod")) == "unconfirmed"
    # A demo or development store's orders are test facts.
    assert gated_outcome(order, "demo") == "test_mode"
    assert gated_outcome(order, "development") == "test_mode"
    # The explicit unsupported cases: a custom status, no gateway, an installment method.
    assert gated_outcome(replace(order, slug=None)) == "unsupported"
    assert gated_outcome(replace(order, method=api.NO_GATEWAY)) == "unsupported"
    assert gated_outcome(replace(order, method="tabby_installment")) == "unsupported"
    assert gated_outcome(replace(order, currency="ZZZ")) == "unsupported_currency"
    assert gated_outcome(replace(order, currency=None)) == "unsupported_currency"


def test_a_backfill_span_names_the_oldest_and_newest_creation():
    newest = api.OrderRead(9, "completed", "cod", "SAR", NOW)
    oldest = api.OrderRead(3, "completed", "cod", "SAR", NOW - timedelta(hours=5))
    span = api.span_record(newest, oldest, STORE_ID)
    assert span.provider_object_id == "salla:span:9:3"
    assert span.attributes == {
        "store_id": STORE_ID,
        "span": True,
        "from": api.iso(oldest.created_at),
        "to": api.iso(NOW),
    }


# Webhooks ----------------------------------------------------------------------------------

BODY = b'{"event":"order.updated","merchant":1305146709,"created_at":"x","data":{"id":7}}'


def signed(body: bytes = BODY, secret: str = WEBHOOK_SECRET, **extra: str) -> dict[str, str]:
    return {
        "X-Salla-Security-Strategy": "Signature",
        "X-Salla-Signature": api.signature(body, secret),
        **extra,
    }


def test_a_delivery_is_verified_over_its_raw_body():
    delivery = api.verify_webhook(signed(), BODY, ["older-secret", WEBHOOK_SECRET])
    assert delivery.event_id == "salla:" + hashlib.sha256(BODY).hexdigest()
    assert (delivery.external_account_id, delivery.topic) == (STORE_ID, "order.updated")
    upper = {**signed(), "X-Salla-Signature": signed()["X-Salla-Signature"].upper()}
    assert api.verify_webhook(upper, BODY, [WEBHOOK_SECRET]).event_id == delivery.event_id
    # The same body again is the same event: the runtime counts it as a duplicate.
    assert api.verify_webhook(signed(), BODY, [WEBHOOK_SECRET]) == delivery
    odd = BODY.replace(b"order.updated", b"Order Updated!")
    assert api.verify_webhook(signed(odd), odd, [WEBHOOK_SECRET]).topic is None


def test_a_reserialized_or_otherwise_changed_body_is_refused():
    reserialized = json.dumps(json.loads(BODY)).encode()
    assert reserialized != BODY
    for headers, body in (
        (signed(), reserialized),
        (signed(), BODY + b" "),
        (signed(secret="another-secret"), BODY),
        # An empty configured secret never verifies a body signed with an empty key.
        (signed(secret=""), BODY),
    ):
        with pytest.raises(WebhookRejected) as refused:
            api.verify_webhook(headers, body, ["", WEBHOOK_SECRET])
        assert refused.value.reason == "signature_invalid"


def test_the_token_strategy_and_unsigned_deliveries_are_refused():
    for headers in (
        {"X-Salla-Security-Strategy": "Token", "Authorization": f"Bearer {WEBHOOK_SECRET}"},
        # A delivery of the Token strategy is refused even with a valid signature.
        {
            "X-Salla-Security-Strategy": "Token",
            "X-Salla-Signature": api.signature(BODY, WEBHOOK_SECRET),
        },
        {"X-Salla-Signature": api.signature(BODY, WEBHOOK_SECRET)},
        {"X-Salla-Security-Strategy": "Signature"},
        {**signed(), "X-Salla-Signature": "z" * 64},
        # Two copies of the signature header, whatever their case, are refused.
        {**signed(), "x-salla-signature": api.signature(BODY, WEBHOOK_SECRET)},
    ):
        with pytest.raises(WebhookRejected) as refused:
            api.verify_webhook(headers, BODY, [WEBHOOK_SECRET])
        assert refused.value.reason == "signature_invalid", headers


def test_a_signed_body_without_a_store_or_too_large_is_refused():
    for body in (
        b"not json",
        b'{"event":"order.updated"}',
        b'{"event":"order.updated","merchant":"1305146709"}',
        b'{"event":"order.updated","merchant":true}',
        b"[1]",
        b" " * (api.MAX_WEBHOOK_BODY + 1),
    ):
        with pytest.raises(WebhookRejected) as refused:
            api.verify_webhook(signed(body), body, [WEBHOOK_SECRET])
        assert refused.value.reason == "invalid_delivery", body[:40]


# Positions ---------------------------------------------------------------------------------


def test_positions_round_trip_and_refuse_tampering():
    hourly = api.first_position(None, None, NOW, STORE)
    since, until = NOW - timedelta(days=10), NOW - timedelta(days=5)
    backfill = replace(api.first_position(since, until, NOW, STORE), page=4, restarts=1, last=since)
    for position in (hourly, backfill):
        assert api.decode_position(api.encode_position(position)) == position
    assert (hourly.mode, hourly.page, hourly.restarts, hourly.last) == ("updates", 1, 0, None)
    assert backfill.mode == "created"
    with pytest.raises(ProviderError) as refused:
        api.first_position(until, since, NOW, STORE)
    assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_window")
    good = api.encode_position(backfill).split("|")
    for index, value in (
        (0, "s0"),
        (1, "both"),
        (2, ""),
        (3, "not-a-time"),
        (4, ""),
        (5, "0"),
        (5, str(api.RUN_PAGES + 2)),
        (5, "٣"),
        (6, str(api.RESTARTS + 1)),
        (7, "0123"),
        (8, "real"),
    ):
        tampered = "|".join(good[:index] + [value] + good[index + 1 :])
        with pytest.raises(ProviderError) as refused:
            api.decode_position(tampered)
        assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_cursor"), (index, value)
    for cursor in ("|".join(good + ["x"]), "x" * 257, ""):
        with pytest.raises(ProviderError):
            api.decode_position(cursor)


def test_list_queries_follow_the_pass_mode():
    hourly = api.first_position(None, None, NOW, STORE)
    assert api.list_query(replace(hourly, page=3)) == {
        "page": "3",
        "per_page": "30",
        "sort_by": "updated_at-desc",
    }
    backfill = api.first_position(
        datetime(2026, 11, 1, 3, tzinfo=UTC), datetime(2026, 11, 20, tzinfo=UTC), NOW, STORE
    )
    # The zone of from_date and to_date is not stated: one day wider on each side.
    assert api.list_query(backfill) == {
        "page": "1",
        "per_page": "30",
        "sort_by": "created_at-desc",
        "from_date": "2026-10-31",
        "to_date": "2026-11-21",
    }


# The reader (section 4) --------------------------------------------------------------------


class Script:
    """A Merchant API answering list pages and order details from fixed tables."""

    def __init__(
        self, pages: dict[int, dict], updated: dict[int, datetime], zone: str = "Asia/Riyadh"
    ) -> None:
        self.pages, self.updated, self.zone, self.calls = pages, updated, zone, []

    def __call__(self, resource: str, query) -> object:
        self.calls.append((resource, dict(query)))
        if resource == "orders":
            return self.pages.get(int(query["page"]), {"data": []})
        order_id = int(resource.split("/")[1])
        assert dict(query) == {"format": "light"}
        if order_id not in self.updated:
            raise ProviderError(ErrorKind.PERMANENT, "not_found")
        return details(order_id, self.updated[order_id], self.zone)


def orders_between(first: int, count: int, created: datetime) -> list[dict]:
    return [
        salla_order(first - index, created - timedelta(minutes=index)) for index in range(count)
    ]


def test_an_hourly_pass_reads_its_pages_in_sequence_with_one_probe_each():
    script = Script(
        {
            1: listing(orders_between(60, 30, NOW), 1, 2),
            2: listing(orders_between(30, 10, NOW), 2, 2),
        },
        {31: NOW - timedelta(minutes=30), 21: NOW - timedelta(minutes=40)},
    )
    position = api.first_position(None, None, NOW, STORE)
    first = api.read_page(script, position, NOW)
    assert len(first.records) == 30 and {r.observed_at for r in first.records} == {
        NOW - timedelta(minutes=30)
    }
    assert first.covered_from is None and first.complete_through is None
    assert first.account_attributes == {"store_id": STORE_ID, "store_type": "live"}
    following = api.decode_position(first.next_cursor or "")
    assert (following.page, following.last) == (2, NOW - timedelta(minutes=30))
    later = NOW + timedelta(seconds=2)
    last = api.read_page(script, following, later)
    assert len(last.records) == 10 and last.next_cursor is None
    assert last.covered_from == NOW - timedelta(days=api.CONNECT_DAYS)
    assert last.complete_through == NOW
    assert script.calls == [
        ("orders", {"page": "1", "per_page": "30", "sort_by": "updated_at-desc"}),
        ("orders/31", {"format": "light"}),
        ("orders", {"page": "2", "per_page": "30", "sort_by": "updated_at-desc"}),
        ("orders/21", {"format": "light"}),
    ]


def test_a_probe_newer_than_the_pass_start_restarts_the_pass():
    # The list may be Salla's 15-minute copy: an order updated after the pass started says
    # nothing about the page, so the pass starts again at page 1 (advisor item 3).
    script = Script(
        {1: listing(orders_between(60, 30, NOW), 1, 2)}, {31: NOW + timedelta(minutes=5)}
    )
    position = api.first_position(None, None, NOW, STORE)
    later = NOW + timedelta(minutes=6)
    page = api.read_page(script, position, later)
    assert page.records == () and page.covered_from is None
    restarted = api.decode_position(page.next_cursor or "")
    assert (restarted.page, restarted.restarts, restarted.started, restarted.last) == (
        1,
        1,
        later,
        None,
    )
    # Once a pass has restarted RESTARTS times, it fails and the next run starts afresh.
    with pytest.raises(ProviderError) as refused:
        api.read_page(script, replace(position, restarts=api.RESTARTS), later)
    assert code(refused.value) == (ErrorKind.PERMANENT, "pagination_expired")


def test_a_later_page_whose_probe_is_newer_than_the_previous_one_is_refused():
    script = Script(
        {2: listing(orders_between(30, 30, NOW), 2, 3)}, {1: NOW - timedelta(minutes=20)}
    )
    position = replace(
        api.first_position(None, None, NOW, STORE), page=2, last=NOW - timedelta(minutes=40)
    )
    with pytest.raises(ProviderError) as refused:
        api.read_page(script, position, NOW + timedelta(seconds=1))
    assert code(refused.value) == (ErrorKind.PERMANENT, "unsupported_order")


@pytest.mark.parametrize(
    ("answer", "now"),
    [
        # The probed order was deleted after the list was read.
        (listing(orders_between(60, 30, NOW), 1, 2), NOW),
        # The pass window passed (no request is made).
        (None, NOW + api.PASS_WINDOW + timedelta(seconds=1)),
        # The answer is another page than the one asked for.
        (listing(orders_between(60, 30, NOW), 2, 2), NOW),
    ],
)
def test_a_stale_listing_restarts_the_pass(answer, now):
    script = Script({1: answer} if answer is not None else {}, {})
    page = api.read_page(script, api.first_position(None, None, NOW, STORE), now)
    assert page.records == ()
    assert api.decode_position(page.next_cursor or "").restarts == 1
    if answer is None:
        assert script.calls == []


def test_an_empty_later_page_restarts_the_pass():
    script = Script({}, {})
    position = replace(api.first_position(None, None, NOW, STORE), page=2, last=NOW)
    page = api.read_page(script, position, NOW)
    assert api.decode_position(page.next_cursor or "").page == 1


def test_a_first_pass_ends_complete_at_its_bound():
    probe = NOW - timedelta(days=2)
    script = Script(
        {api.RUN_PAGES: listing(orders_between(30, 30, NOW), api.RUN_PAGES, 60)}, {1: probe}
    )
    position = replace(api.first_position(None, None, NOW, STORE), page=api.RUN_PAGES, last=probe)
    page = api.read_page(script, position, NOW)
    assert page.next_cursor is None
    assert (page.covered_from, page.complete_through) == (probe + timedelta(seconds=1), NOW)


def test_a_later_pass_beyond_its_bound_fails_and_a_probe_below_its_floor_ends_it():
    since = NOW - timedelta(days=1)
    probe = NOW - timedelta(hours=2)
    base = replace(
        api.first_position(None, None, NOW, STORE), since=since, page=api.RUN_PAGES, last=probe
    )
    script = Script(
        {api.RUN_PAGES: listing(orders_between(30, 30, NOW), api.RUN_PAGES, 60)}, {1: probe}
    )
    following = api.decode_position(api.read_page(script, base, NOW).next_cursor or "")
    assert following.page == api.RUN_PAGES + 1
    with pytest.raises(ProviderError) as refused:
        api.read_page(script, following, NOW)
    assert code(refused.value) == (ErrorKind.PERMANENT, "backlog_too_large")
    # A probe older than the watermark less its margin ends the pass.
    recent = replace(base, since=NOW - timedelta(hours=1), page=1, last=None)
    script = Script({1: listing(orders_between(30, 30, NOW), 1, 9)}, {1: probe})
    page = api.read_page(script, recent, NOW)
    assert page.next_cursor is None and len(page.records) == 30
    assert (page.covered_from, page.complete_through) == (
        NOW - timedelta(hours=1) - api.FLOOR_MARGIN,
        NOW,
    )


def test_a_backfill_keeps_its_window_and_states_its_span():
    since, until = NOW - timedelta(days=10), NOW - timedelta(days=5)
    orders = [
        salla_order(40, until + timedelta(hours=2)),  # inside the widened dates only
        salla_order(39, until - timedelta(hours=1)),
        salla_order(38, until - timedelta(hours=2)),
        salla_order(37, since + timedelta(hours=1)),
        salla_order(36, since - timedelta(hours=1)),  # older than the window
    ]
    script = Script({1: listing(orders, 1, 1)}, {})
    page = api.read_page(script, api.first_position(since, until, NOW, STORE), NOW)
    ids = [record.provider_object_id for record in page.records]
    assert ids == ["salla:order:39", "salla:order:38", "salla:order:37", "salla:span:39:37"]
    assert page.next_cursor is None and page.covered_from == since
    assert page.complete_through is None
    assert script.calls[0][1]["sort_by"] == "created_at-desc"
    assert all(call[0] == "orders" for call in script.calls)  # a backfill reads no details


def test_a_backfill_refuses_a_list_out_of_creation_order():
    since, until = NOW - timedelta(days=10), NOW - timedelta(days=5)
    orders = [
        salla_order(39, until - timedelta(hours=2)),
        salla_order(38, until - timedelta(hours=1)),
    ]
    script = Script({1: listing(orders, 1, 2), 2: listing(orders[:1], 2, 2)}, {})
    with pytest.raises(ProviderError) as refused:
        api.read_page(script, api.first_position(since, until, NOW, STORE), NOW)
    assert code(refused.value) == (ErrorKind.PERMANENT, "unsupported_order")
    later = replace(
        api.first_position(since, until, NOW, STORE), page=2, last=until - timedelta(hours=3)
    )
    with pytest.raises(ProviderError) as refused:
        api.read_page(script, later, NOW)
    assert code(refused.value) == (ErrorKind.PERMANENT, "unsupported_order")


def test_a_backfill_ends_where_its_bound_stops_it_or_fails_without_progress():
    since, until = NOW - timedelta(days=10), NOW - timedelta(days=5)
    start = replace(api.first_position(since, until, NOW, STORE), page=api.RUN_PAGES)
    oldest = since + timedelta(days=2)
    orders = [salla_order(9, oldest + timedelta(hours=1)), salla_order(8, oldest)]
    page = api.read_page(
        Script({api.RUN_PAGES: listing(orders, api.RUN_PAGES, 80)}, {}), start, NOW
    )
    assert page.next_cursor is None
    assert page.covered_from == oldest + timedelta(seconds=1)
    # A bound reached inside the widened dates' margin alone would repeat itself at every
    # backfill, so it fails (advisor item 4).
    margin = [salla_order(9, until + timedelta(hours=3)), salla_order(8, until)]
    with pytest.raises(ProviderError) as refused:
        api.read_page(Script({api.RUN_PAGES: listing(margin, api.RUN_PAGES, 80)}, {}), start, NOW)
    assert code(refused.value) == (ErrorKind.PERMANENT, "backlog_too_large")


# A zone whose clocks go back (D-142) --------------------------------------------------------
#
# Salla's dates are wall times with a named zone. Cairo's clocks went back at 2026-10-30 00:00
# local (21:00 UTC), so 23:00 to 24:00 local on 2026-10-29 happened twice: at 20:00 to 21:00 UTC
# and again at 21:00 to 22:00 UTC. A wall time of that hour names both instants. The order check
# refuses an order only when its earliest instant is later than the previous one's latest; the
# floor, the coverage and the cursor use the latest instant and the restart rule the earliest;
# a fact keeps the earliest, and a backfill keeps an order that either instant puts in its
# window. Every case below fails at ffd75b5, where only the first instant was read, except three
# that state rules which did not change: the restart rule, the refusal of an order certainly
# newer than the previous one, and the span of a page whose bounds name one instant.

CAIRO = "Africa/Cairo"
SECOND_PASS = datetime(2026, 10, 29, 21, 50, tzinfo=UTC)  # 23:50 local, after the change
FIRST_PASS = datetime(2026, 10, 29, 20, 55, tzinfo=UTC)  # 23:55 local, before it
HOUR = timedelta(hours=1)
# The two instants that each wall time of the hour names: (earliest, latest).
READINGS = {
    SECOND_PASS: (SECOND_PASS - HOUR, SECOND_PASS),
    FIRST_PASS: (FIRST_PASS, FIRST_PASS + HOUR),
}


def test_a_time_inside_a_repeated_hour_names_both_instants():
    repeated = api.parse_when(salla_date(SECOND_PASS, CAIRO))
    assert (repeated.earliest, repeated.latest) == (SECOND_PASS - HOUR, SECOND_PASS)
    assert api.parse_time(salla_date(SECOND_PASS, CAIRO)) == SECOND_PASS - HOUR
    # Any other time names one instant: Riyadh, Cairo outside the hour, an exact offset, and a
    # time that Cairo skips when its clocks go forward (2026-04-24 00:30 local), read as fold 0.
    for value, moment in (
        (salla_date(SECOND_PASS), SECOND_PASS),
        (salla_date(SECOND_PASS + 2 * HOUR, CAIRO), SECOND_PASS + 2 * HOUR),
        ({"date": "2026-10-29 23:50:00", "timezone_type": 1, "timezone": "+02:00"}, SECOND_PASS),
        (
            {"date": "2026-04-24 00:30:00.000000", "timezone_type": 3, "timezone": CAIRO},
            datetime(2026, 4, 23, 22, 30, tzinfo=UTC),
        ),
    ):
        when = api.parse_when(value)
        assert (when.earliest, when.latest) == (moment, moment), value
    # The two readings of Cairo's hour fall on the same local and UTC day.
    assert repeated.earliest.date() == repeated.latest.date() == SECOND_PASS.date()


def cairo_order(order_id: int, created: datetime) -> dict[str, object]:
    return salla_order(order_id, created, zone=CAIRO)


@pytest.mark.parametrize("by_instant", [True, False])
def test_an_hourly_pass_across_a_repeated_hour(by_instant):
    # Probes on the two passes of the hour, listed by the true instant or by local time.
    upper, lower = (SECOND_PASS, FIRST_PASS) if by_instant else (FIRST_PASS, SECOND_PASS)
    script = Script(
        {
            1: listing(orders_between(60, 30, NOW), 1, 2),
            2: listing(orders_between(30, 30, NOW), 2, 2),
        },
        {31: upper, 1: lower},
        CAIRO,
    )
    first = api.read_page(script, api.first_position(None, None, NOW, STORE), NOW)
    # A fact keeps the earliest instant, and the cursor the probe's latest.
    assert {record.observed_at for record in first.records} == {READINGS[upper][0]}
    following = api.decode_position(first.next_cursor or "")
    assert following.last == READINGS[upper][1]
    last = api.read_page(script, following, NOW + timedelta(seconds=2))
    assert {record.observed_at for record in last.records} == {READINGS[lower][0]}
    assert last.next_cursor is None and last.complete_through == NOW


def test_an_hourly_pass_ends_only_below_its_floor_by_the_latest_instant():
    # A later pass whose floor (its watermark less 30 minutes) is 21:00 UTC: the probe's first
    # reading (20:50) is below it, its second (21:50) is not, so the pass reads on.
    since = datetime(2026, 10, 29, 21, 30, tzinfo=UTC)
    script = Script({1: listing(orders_between(60, 30, NOW), 1, 2)}, {31: SECOND_PASS}, CAIRO)
    position = replace(api.first_position(None, None, NOW, STORE), since=since)
    page = api.read_page(script, position, NOW)
    assert page.next_cursor is not None and page.covered_from is None


def test_a_first_pass_ended_by_its_bound_covers_from_the_latest_instant():
    script = Script(
        {api.RUN_PAGES: listing(orders_between(30, 30, NOW), api.RUN_PAGES, 80)},
        {1: SECOND_PASS},
        CAIRO,
    )
    position = replace(
        api.first_position(None, None, NOW, STORE), page=api.RUN_PAGES, last=NOW - HOUR
    )
    page = api.read_page(script, position, NOW)
    assert page.next_cursor is None
    assert page.covered_from == SECOND_PASS + timedelta(seconds=1)


def test_the_restart_rule_uses_the_earliest_instant():
    # A pass that started at 21:10 UTC: a probe at 23:30 local names 20:30 and 21:30 UTC. It may
    # be older than the pass, so it is read, not taken for Salla's cached copy.
    started = datetime(2026, 10, 29, 21, 10, tzinfo=UTC)
    probe = datetime(2026, 10, 29, 21, 30, tzinfo=UTC)
    script = Script({1: listing(orders_between(60, 30, started), 1, 1)}, {31: probe}, CAIRO)
    position = api.first_position(None, None, started, STORE)
    page = api.read_page(script, position, started + timedelta(minutes=1))
    assert len(page.records) == 30 and page.complete_through == started
    assert {record.observed_at for record in page.records} == {probe - HOUR}


BACKFILL_SINCE = datetime(2026, 10, 28, tzinfo=UTC)
BACKFILL_UNTIL = datetime(2026, 10, 31, tzinfo=UTC)
EARLIEST = datetime(2026, 10, 29, 20, 40, tzinfo=UTC)  # 23:40 local, before the change


@pytest.mark.parametrize("by_instant", [True, False])
def test_a_backfill_across_a_repeated_hour(by_instant):
    sequence = (
        [(3, SECOND_PASS), (2, FIRST_PASS)] if by_instant else [(2, FIRST_PASS), (3, SECOND_PASS)]
    )
    orders = [cairo_order(order_id, created) for order_id, created in sequence]
    orders.append(cairo_order(1, EARLIEST))
    script = Script({1: listing(orders, 1, 2)}, {})
    page = api.read_page(
        script, api.first_position(BACKFILL_SINCE, BACKFILL_UNTIL, NOW, STORE), NOW
    )
    created = {record.provider_object_id: record.observed_at for record in page.records}
    # Facts keep the earliest instant; the page's bounds lie in the hour, so it carries no span.
    assert created == {
        "salla:order:3": SECOND_PASS - HOUR,
        "salla:order:2": FIRST_PASS,
        "salla:order:1": EARLIEST,
    }
    following = api.decode_position(page.next_cursor or "")
    assert following.last == EARLIEST + HOUR


def test_a_backfill_still_refuses_an_order_certainly_newer_than_the_previous_one():
    # 23:10 local names 20:10 and 21:10 UTC; an order listed below it at 00:30 local the next
    # day (22:30 UTC) is newer than both.
    orders = [
        cairo_order(2, datetime(2026, 10, 29, 21, 10, tzinfo=UTC)),
        cairo_order(1, datetime(2026, 10, 29, 22, 30, tzinfo=UTC)),
    ]
    script = Script({1: listing(orders, 1, 1)}, {})
    with pytest.raises(ProviderError) as refused:
        api.read_page(script, api.first_position(BACKFILL_SINCE, BACKFILL_UNTIL, NOW, STORE), NOW)
    assert code(refused.value) == (ErrorKind.PERMANENT, "unsupported_order")


def test_a_backfill_ends_below_its_window_only_by_the_latest_instant():
    # A window from 21:00 UTC: an oldest order at 23:50 local (20:50 or 21:50 UTC) may be inside
    # it, so the backfill keeps it and reads the next page.
    since = datetime(2026, 10, 29, 21, tzinfo=UTC)
    orders = [cairo_order(4, BACKFILL_UNTIL - HOUR), cairo_order(3, SECOND_PASS)]
    script = Script({1: listing(orders, 1, 2)}, {})
    page = api.read_page(script, api.first_position(since, BACKFILL_UNTIL, NOW, STORE), NOW)
    assert page.next_cursor is not None and page.covered_from is None
    # The order is kept, with its earliest instant, though that reading is before the window.
    kept = {record.provider_object_id: record.observed_at for record in page.records}
    assert kept["salla:order:3"] == SECOND_PASS - HOUR


def test_a_backfill_ended_by_its_bound_covers_from_the_latest_instant():
    start = replace(
        api.first_position(BACKFILL_SINCE, BACKFILL_UNTIL, NOW, STORE), page=api.RUN_PAGES
    )
    orders = [cairo_order(9, BACKFILL_UNTIL - HOUR), cairo_order(8, SECOND_PASS)]
    page = api.read_page(
        Script({api.RUN_PAGES: listing(orders, api.RUN_PAGES, 80)}, {}), start, NOW
    )
    assert page.next_cursor is None
    assert page.covered_from == SECOND_PASS + timedelta(seconds=1)


def test_a_backfill_page_keeps_its_span_when_its_bounds_name_one_instant():
    # Bounds outside the hour keep the span, even with an order of the hour between them.
    orders = [
        cairo_order(3, datetime(2026, 10, 29, 23, tzinfo=UTC)),
        cairo_order(2, SECOND_PASS),
        cairo_order(1, datetime(2026, 10, 29, 19, tzinfo=UTC)),
    ]
    page = api.read_page(
        Script({1: listing(orders, 1, 1)}, {}),
        api.first_position(BACKFILL_SINCE, BACKFILL_UNTIL, NOW, STORE),
        NOW,
    )
    spans = [r for r in page.records if r.attributes.get("span") is True]
    assert [r.provider_object_id for r in spans] == ["salla:span:3:1"]


def test_a_backfill_keeps_an_order_whose_earliest_instant_is_before_its_window_end():
    # A window that ends at 21:30 UTC: 23:55 local names 20:55 and 21:55 UTC, so the order may
    # be inside it and is kept, with its earliest instant; 01:00 local the next day (23:00 UTC)
    # is after the window. The newest kept order lies in the hour, so the page has no span.
    until = datetime(2026, 10, 29, 21, 30, tzinfo=UTC)
    before = (datetime(2026, 10, 29, 19, tzinfo=UTC), datetime(2026, 10, 29, 18, tzinfo=UTC))
    orders = [
        cairo_order(4, datetime(2026, 10, 29, 23, tzinfo=UTC)),
        cairo_order(3, FIRST_PASS),
        cairo_order(2, before[0]),
        cairo_order(1, before[1]),
    ]
    page = api.read_page(
        Script({1: listing(orders, 1, 2)}, {}),
        api.first_position(BACKFILL_SINCE, until, NOW, STORE),
        NOW,
    )
    assert {record.provider_object_id: record.observed_at for record in page.records} == {
        "salla:order:3": FIRST_PASS,
        "salla:order:2": before[0],
        "salla:order:1": before[1],
    }


def test_a_backfill_page_has_no_span_when_its_oldest_order_lies_in_the_hour():
    newest = datetime(2026, 10, 29, 23, tzinfo=UTC)
    orders = [cairo_order(2, newest), cairo_order(1, SECOND_PASS)]
    page = api.read_page(
        Script({1: listing(orders, 1, 2)}, {}),
        api.first_position(BACKFILL_SINCE, BACKFILL_UNTIL, NOW, STORE),
        NOW,
    )
    assert {record.provider_object_id: record.observed_at for record in page.records} == {
        "salla:order:2": newest,
        "salla:order:1": SECOND_PASS - HOUR,
    }


# The live adapter --------------------------------------------------------------------------


class Wire:
    """A recorded transport answering from a queue."""

    def __init__(self, *replies: api.Reply) -> None:
        self.replies, self.sent = list(replies), []

    def queue(self, *replies: api.Reply) -> None:
        self.replies.extend(replies)

    def __call__(self, method, url, headers, body) -> api.Reply:
        self.sent.append((method, url, dict(headers), body))
        return self.replies.pop(0)


def token_reply(access: str = "at-1", refresh: str | None = "rt-1") -> api.Reply:
    body = {"access_token": access, "token_type": "bearer", "expires": 1209600}
    if refresh is not None:
        body["refresh_token"] = refresh
    body["scope"] = "orders.read offline_access"
    return api.Reply(200, body)


def store_reply(**headers: str) -> api.Reply:
    data = {"id": int(STORE_ID), "name": "Kit Salla Store", "type": "demo"}
    return api.Reply(200, {"status": 200, "success": True, "data": data}, headers)


class Ticks:
    def __init__(self) -> None:
        self.value, self.paused = 100.0, []

    def __call__(self) -> float:
        return self.value

    def pause(self, seconds: float) -> None:
        self.paused.append(seconds)


def adapter(wire: Wire, ticks: Ticks | None = None) -> SallaProvider:
    ticks = ticks or Ticks()
    return SallaProvider(
        CLIENT_ID,
        CLIENT_SECRET,
        WEBHOOK_SECRET,
        transport=wire,
        clock=lambda: NOW,
        monotonic=ticks,
        pause=ticks.pause,
    )


def test_the_exchange_posts_the_code_then_reads_the_store():
    wire = Wire(token_reply(), store_reply())
    grant = adapter(wire).exchange(code="kit-code", code_verifier=None, redirect_uri=REDIRECT)
    assert (grant.access_token, grant.refresh_token) == ("at-1", "rt-1")
    assert grant.scopes == ("offline_access", "orders.read")
    assert (grant.external_account_id, grant.account_label, grant.account_kind) == (
        STORE_ID,
        "Kit Salla Store",
        "demo",
    )
    assert grant.access_expires_at == NOW + timedelta(days=api.ACCESS_DAYS)
    assert grant.refresh_expires_at == NOW + timedelta(days=api.REFRESH_DAYS)
    (method, url, headers, body), (read, address, auth, nothing) = wire.sent
    assert (method, url) == ("POST", api.TOKEN_URL)
    assert headers["Content-Type"] == "application/x-www-form-urlencoded"
    assert dict(parse_qsl(body.decode())) == {
        "grant_type": "authorization_code",
        "code": "kit-code",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "redirect_uri": REDIRECT,
        "scope": "offline_access",
    }
    assert (read, address, nothing) == ("GET", f"{api.API_BASE}/store/info", None)
    assert auth["Authorization"] == "Bearer at-1"


def test_a_refresh_names_no_store_and_needs_a_new_refresh_token():
    wire = Wire(token_reply("at-2", "rt-2"))
    renewed = adapter(wire).refresh("rt-1")
    assert (renewed.access_token, renewed.refresh_token, renewed.external_account_id) == (
        "at-2",
        "rt-2",
        "",
    )
    assert dict(parse_qsl(wire.sent[0][3].decode())) == {
        "grant_type": "refresh_token",
        "refresh_token": "rt-1",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    }
    for reply, expected in (
        (token_reply(refresh=None), (ErrorKind.PERMANENT, "invalid_answer")),
        (api.Reply(400, {"error": "invalid_grant"}), (ErrorKind.UNAUTHORIZED, "invalid_grant")),
        (api.Reply(401, {"error": "invalid_client"}), (ErrorKind.PERMANENT, "client_rejected")),
    ):
        with pytest.raises(ProviderError) as refused:
            adapter(Wire(reply)).refresh("rt-1")
        assert code(refused.value) == expected


def test_the_adapter_revokes_nothing_names_no_account_and_hides_its_secrets():
    provider = adapter(Wire())
    assert provider.revoke("at-1", "access_token") == "unsupported"
    with pytest.raises(ProviderError):
        provider.describe_account("at-1", STORE_ID)
    assert repr(provider) == "SallaProvider()"
    assert repr(api.Reply(200, {"access_token": "at-1"})) == "Reply(status=200)"
    capability = provider.capability
    assert (capability.named_account, capability.pkce, capability.revocation_scope) == (
        None,
        None,
        "unsupported",
    )
    assert capability.scopes == ("offline_access", "orders.read") and capability.require_all_scopes
    (spec,) = capability.stream_specs()
    assert (spec.name, spec.interval_hours, spec.history_days, spec.storage) == (
        "orders",
        1,
        395,
        "commerce",
    )
    assert provider.verify_webhook(signed(), BODY, NOW).external_account_id == STORE_ID
    with pytest.raises(ProviderError) as refused:
        provider.fetch_page("at-1", stream="refunds")
    assert code(refused.value) == (ErrorKind.PERMANENT, "unknown_stream")


def test_reads_are_paced_one_second_apart():
    ticks = Ticks()
    wire = Wire(
        store_reply(), api.Reply(200, listing([salla_order(1, NOW - timedelta(hours=1))], 1, 1))
    )
    wire.queue(api.Reply(200, details(1, NOW - timedelta(minutes=30))))
    page = adapter(wire, ticks).fetch_page("at-1", stream="orders")
    assert len(page.records) == 1 and page.next_cursor is None
    assert ticks.paused == [api.PACE_SECONDS, api.PACE_SECONDS]
    assert [urlsplit(sent[1]).path for sent in wire.sent] == [
        "/admin/v2/store/info",
        "/admin/v2/orders",
        "/admin/v2/orders/1",
    ]
    assert all(sent[2]["Authorization"] == "Bearer at-1" for sent in wire.sent)


def test_an_exhausted_allowance_defers_the_tokens_next_read():
    ticks = Ticks()
    wire = Wire(store_reply(**{"x-ratelimit-remaining": "0", "retry-after": "30"}))
    provider = adapter(wire, ticks)
    with pytest.raises(ProviderError) as refused:
        provider.fetch_page("at-1", stream="orders")
    assert code(refused.value) == (ErrorKind.RATE_LIMITED, "rate_limited")
    assert refused.value.retry_after == 30 and len(wire.sent) == 1
    # Another token is not held back.
    wire.queue(store_reply(), api.Reply(200, listing([], 1, 1)))
    assert provider.fetch_page("at-2", stream="orders").next_cursor is None
    # After the wait the token reads again.
    ticks.value += 31
    wire.queue(store_reply(), api.Reply(200, listing([], 1, 1)))
    assert provider.fetch_page("at-1", stream="orders").records == ()


@pytest.mark.parametrize(
    ("headers", "wait"),
    [
        ({"x-ratelimit-reset": str(int(NOW.timestamp()) + 90)}, 90),
        ({"x-ratelimit-reset": str(int(NOW.timestamp()) + 10**6)}, 3600),
        ({"x-ratelimit-reset": str(int(NOW.timestamp()) - 50)}, 1),
        ({"x-ratelimit-reset": "soon"}, api.THROTTLE_DEFAULT),
        ({}, api.THROTTLE_DEFAULT),
        # R054-01: more digits than int() reads raised a ValueError out of the adapter.
        ({"retry-after": "9" * 5000}, api.THROTTLE_DEFAULT),
        ({"x-ratelimit-reset": "9" * 5000}, api.THROTTLE_DEFAULT),
    ],
)
def test_the_reset_time_bounds_the_wait(headers, wait):
    ticks = Ticks()
    provider = adapter(Wire(store_reply(**{"x-ratelimit-remaining": "0", **headers})), ticks)
    with pytest.raises(ProviderError) as refused:
        provider.fetch_page("at-1", stream="orders")
    assert refused.value.retry_after == wait


def test_a_rate_limit_a_bad_token_and_a_bad_answer_fail_closed():
    with pytest.raises(ProviderError) as refused:
        adapter(Wire(api.Reply(429, None, {"retry-after": "7"}))).fetch_page(
            "at-1", stream="orders"
        )
    assert code(refused.value) == (ErrorKind.RATE_LIMITED, "rate_limited")
    assert refused.value.retry_after == 7
    wire = Wire()
    with pytest.raises(ProviderError) as refused:
        adapter(wire).fetch_page("has space", stream="orders")
    assert code(refused.value) == (ErrorKind.UNAUTHORIZED, "unauthorized") and wire.sent == []
    with pytest.raises(ProviderError) as refused:
        adapter(Wire(api.Reply(200, None))).fetch_page("at-1", stream="orders")
    assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_answer")
    with pytest.raises(ProviderError) as refused:
        adapter(Wire(api.Reply(401, None))).fetch_page("at-1", stream="orders")
    assert code(refused.value) == (ErrorKind.UNAUTHORIZED, "unauthorized")


# B2.1 merge review R054-01: an unusual answer is read as unknown or refused with a closed
# error, so its run fails and the connector worker's pass goes on. At the reviewed head each of
# these raised a TypeError, an OverflowError or a ValueError out of the adapter.
EDGE_DATES = (
    {"date": "0001-01-01 00:00:00.000000", "timezone_type": 3, "timezone": "Asia/Riyadh"},
    {"date": "0001-01-01 00:00:00.000000", "timezone_type": 1, "timezone": "+03:00"},
    {"date": "9999-12-31 23:00:00.000000", "timezone_type": 1, "timezone": "-03:00"},
    {"date": "9999-12-31 23:00:00.000000", "timezone_type": 3, "timezone": "America/Sao_Paulo"},
)


def test_a_status_slug_that_is_not_text_is_unknown():
    item = salla_order(1, NOW - timedelta(hours=1), slug=["completed"])
    assert api.parse_order(item).slug is None
    assert api.parse_order({**item, "status": {"slug": {"completed": True}}}).slug is None
    wire = Wire(
        store_reply(),
        api.Reply(200, listing([item], 1, 1)),
        api.Reply(200, details(1, NOW - timedelta(minutes=30))),
    )
    (only,) = adapter(wire).fetch_page("at-1", stream="orders").records
    assert (only.attributes["status"], only.attributes["source_status"]) == ("other", None)


def test_a_store_type_that_is_not_text_is_unknown():
    for kind in (["demo"], {"live": 1}):
        body = {"data": {"id": int(STORE_ID), "name": "Kit", "type": kind}}
        assert api.parse_store(body) == api.StoreInfo(STORE_ID, "Kit", None)
    wire = Wire(
        api.Reply(200, {"data": {"id": int(STORE_ID), "name": "Kit", "type": ["demo"]}}),
        api.Reply(200, listing([], 1, 1)),
    )
    page = adapter(wire).fetch_page("at-1", stream="orders")
    assert page.account_attributes == {"store_id": STORE_ID, "store_type": None}


@pytest.mark.parametrize("date", EDGE_DATES)
def test_a_date_at_the_calendars_edge_is_an_invalid_answer(date):
    with pytest.raises(ProviderError) as refused:
        api.parse_when(date)
    assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_answer")
    item = {**salla_order(1, NOW - timedelta(hours=1)), "date": date}
    with pytest.raises(ProviderError) as refused:
        adapter(Wire(store_reply(), api.Reply(200, listing([item], 1, 1)))).fetch_page(
            "at-1", stream="orders"
        )
    assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_answer")
    wire = Wire(
        store_reply(),
        api.Reply(200, listing([salla_order(1, NOW - timedelta(hours=1))], 1, 1)),
        api.Reply(200, {"data": {"id": 1, "updated_at": date}}),
    )
    with pytest.raises(ProviderError) as refused:
        adapter(wire).fetch_page("at-1", stream="orders")
    assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_answer")


@pytest.mark.parametrize("value", ["\u00b2", "9" * 5000])
def test_a_retry_after_that_is_not_a_short_ascii_number_waits_the_default(value):
    error = api.http_error(429, value)
    assert error is not None and code(error) == (ErrorKind.RATE_LIMITED, "rate_limited")
    assert error.retry_after == api.THROTTLE_DEFAULT
    with pytest.raises(ProviderError) as refused:
        adapter(Wire(api.Reply(429, None, {"retry-after": value}))).fetch_page(
            "at-1", stream="orders"
        )
    assert code(refused.value) == (ErrorKind.RATE_LIMITED, "rate_limited")
    assert refused.value.retry_after == api.THROTTLE_DEFAULT


def test_a_header_number_is_short_and_ascii():
    assert api.header_number("30") == 30 and api.header_number("0") == 0
    assert api.header_number("9" * 9) == 10**9 - 1 and api.header_number("9" * 10) is None
    assert api.header_number("9" * 12, 12) == 10**12 - 1
    for value in (None, "", " 30", "3.5", "-1", "\u00b2", "\u0663", "9" * 5000):
        assert api.header_number(value) is None, value


def test_the_live_adapter_registers_only_when_enabled_and_its_rules_are_current(settings):
    assert "salla" not in build_providers(settings)
    enabled = settings.model_copy(
        update={
            "connector_salla_enabled": True,
            "salla_client_id": CLIENT_ID,
            "salla_client_secret": SecretStr(CLIENT_SECRET),
            "salla_webhook_secret": SecretStr(WEBHOOK_SECRET),
        }
    )
    live = build_providers(enabled, today=NOW.date())["salla"]
    assert isinstance(live, SallaProvider)
    assert "salla" not in build_providers(enabled, today=datetime(2027, 6, 7).date())


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"salla_client_id": CLIENT_ID, "salla_client_secret": "short"},
        {"salla_client_id": " padded ", "salla_client_secret": CLIENT_SECRET},
        {"salla_client_id": "x" * 129, "salla_client_secret": CLIENT_SECRET},
        {"salla_client_id": CLIENT_ID, "salla_client_secret": CLIENT_SECRET},
    ],
)
def test_an_enabled_adapter_needs_its_client_and_both_secrets(settings, changes):
    base = settings.model_dump() | {"connector_salla_enabled": True, "cookie_secure": False}
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **(base | changes))


# The SallaClient (section 6) ---------------------------------------------------------------

STORE_BODY = json.dumps({"data": {"id": int(STORE_ID), "name": "Kit", "type": "demo"}}).encode()


@pytest.fixture
def salla_server(synthetic_pki):
    """Loopback HTTPS servers for one Salla host. The segment after /admin/v2/ (or the token
    path) picks the answer."""

    servers = []

    def start(host: str, certificate=None):
        certificate = certificate or synthetic_pki.issue(host)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate.cert, certificate.key)
        state = SimpleNamespace(names=[], requests=[])

        def remember(_connection, name, _context):
            state.names.append(name)

        context.sni_callback = remember

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                return None

            def answer(self, status, body=b"", headers=()):
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def drip(self, data):
                # One byte every 50 ms, each in time for any single read's timeout.
                self.close_connection = True
                try:
                    for index in range(len(data)):
                        self.wfile.write(data[index : index + 1])
                        time.sleep(0.05)
                except OSError:
                    return  # the client gave up

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                state.requests.append((self.path, dict(self.headers), self.rfile.read(length)))
                body = json.dumps({"access_token": "at-9", "refresh_token": "rt-9"}).encode()
                self.answer(200, body, [("Content-Length", str(len(body)))])

            def do_GET(self):  # noqa: N802
                state.requests.append((self.path, dict(self.headers), b""))
                behaviour = urlsplit(self.path).path.split("/")[3]
                if behaviour in ("ok", "store"):
                    self.answer(
                        200,
                        STORE_BODY,
                        [
                            ("Content-Length", str(len(STORE_BODY))),
                            ("X-RateLimit-Remaining", "59"),
                        ],
                    )
                elif behaviour == "redirect":
                    self.answer(302, headers=[("Location", "https://elsewhere.example.test/")])
                elif behaviour == "large":
                    self.answer(200, b"{" + b" " * 5000 + b"}", [("Content-Length", "5002")])
                elif behaviour == "superscript":
                    # A length that str.isdigit accepts and int() refuses (R054-01): no length.
                    self.close_connection = True
                    self.answer(200, STORE_BODY, [("Content-Length", "\u00b2")])
                elif behaviour == "digits":
                    # More digits than int() reads (R054-01): more than any limit.
                    self.close_connection = True
                    self.answer(200, STORE_BODY, [("Content-Length", "9" * 5000)])
                elif behaviour == "stream":
                    self.send_response(200)
                    self.end_headers()
                    for _ in range(10):
                        self.wfile.write(b" " * 500)
                        self.wfile.flush()
                elif behaviour == "slow":
                    time.sleep(1.5)
                    self.answer(200, b"{}", [("Content-Length", "2")])
                elif behaviour == "drip":
                    # The status line and headers, a byte at a time (about 3.6 seconds).
                    self.drip(
                        b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nX-Pad: "
                        + b"x" * 24
                        + b"\r\n\r\n{}"
                    )
                elif behaviour == "trailer":
                    # A complete chunked body, then a trailer of many short lines (about 4.1
                    # seconds): http.client reads every trailer line within one read1 call.
                    self.close_connection = True
                    self.wfile.write(
                        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n"
                    )
                    self.drip(b"X-Pad: 1\r\n" * 8 + b"\r\n")
                else:
                    self.answer(200, b"not json", [("Content-Length", "8")])

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        thread.start()
        servers.append(server)
        state.port = server.server_address[1]
        return state

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def salla_client(synthetic_pki, state, **options) -> SallaClient:
    return SallaClient(
        connect_to="127.0.0.1",
        port=state.port,
        context_factory=synthetic_pki.context,
        **options,
    )


API = "https://api.salla.dev/admin/v2"


def test_the_client_reads_and_posts_to_salla_hosts_only(synthetic_pki, salla_server):
    state = salla_server("api.salla.dev")
    reply = salla_client(synthetic_pki, state).send(
        "GET", f"{API}/ok?page=1", {"Authorization": "Bearer at-1"}, None
    )
    assert (reply.status, reply.body) == (200, json.loads(STORE_BODY))
    assert reply.headers["x-ratelimit-remaining"] == "59"
    ((path, headers, _),) = state.requests
    assert path == "/admin/v2/ok?page=1" and state.names == ["api.salla.dev"]
    assert headers["Authorization"] == "Bearer at-1"
    assert headers["User-Agent"] == "Connect-Salla/1"
    assert headers["Host"].split(":")[0] == "api.salla.dev"
    accounts = salla_server("accounts.salla.sa")
    form = b"grant_type=refresh_token&refresh_token=rt-1"
    answered = salla_client(synthetic_pki, accounts).send(
        "POST", api.TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, form
    )
    assert answered.body == {"access_token": "at-9", "refresh_token": "rt-9"}
    ((path, headers, body),) = accounts.requests
    assert (path, body) == ("/oauth2/token", form)


def test_the_client_refuses_other_addresses_before_any_connection(synthetic_pki, salla_server):
    state = salla_server("api.salla.dev")
    for address in (
        "http://api.salla.dev/admin/v2/ok",
        "https://api.salla.dev:8443/admin/v2/ok",
        "https://user@api.salla.dev/admin/v2/ok",
        "https://API.SALLA.DEV/admin/v2/ok",
        "https://api.salla.dev.example.test/admin/v2/ok",
        "https://salla.sa/admin/v2/ok",
        "https://api.salla.dev/admin/v2/ok#fragment",
    ):
        with pytest.raises(ProviderError) as refused:
            salla_client(synthetic_pki, state).send("GET", address, {}, None)
        assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_address"), address
    assert state.requests == [] and state.names == []


@pytest.mark.parametrize(
    ("behaviour", "options", "expected"),
    [
        ("large", {"limit": 1024}, (ErrorKind.PERMANENT, "answer_too_large")),
        ("stream", {"limit": 1024}, (ErrorKind.PERMANENT, "answer_too_large")),
        ("slow", {"seconds": 0.5}, (ErrorKind.RETRYABLE, "timeout")),
    ],
)
def test_the_client_bounds_every_answer(synthetic_pki, salla_server, behaviour, options, expected):
    state = salla_server("api.salla.dev")
    with pytest.raises(ProviderError) as refused:
        salla_client(synthetic_pki, state, **options).send("GET", f"{API}/{behaviour}", {}, None)
    assert code(refused.value) == expected
    assert len(state.requests) == 1


# B2.1 merge review R054-01: a Content-Length that is not a short ASCII number raised a
# ValueError out of the client; one that is not a number is no length, and one of more than
# nine digits is more than the limit.
def test_the_client_reads_an_odd_content_length_without_raising(synthetic_pki, salla_server):
    state = salla_server("api.salla.dev")
    reply = salla_client(synthetic_pki, state).send("GET", f"{API}/superscript", {}, None)
    assert (reply.status, reply.body) == (200, json.loads(STORE_BODY))
    with pytest.raises(ProviderError) as refused:
        salla_client(synthetic_pki, state).send("GET", f"{API}/digits", {}, None)
    assert code(refused.value) == (ErrorKind.PERMANENT, "answer_too_large")
    assert len(state.requests) == 2


# One deadline bounds the whole request (the R053-01 analogue of the B1.2 merge review). An
# answer whose status line and headers, or whose chunked trailer, arrive a byte at a time is
# refused when the deadline passes, not when Salla stops sending.
@pytest.mark.parametrize("behaviour", ["drip", "trailer"])
def test_one_deadline_bounds_an_answer_sent_a_byte_at_a_time(
    synthetic_pki, salla_server, behaviour
):
    state = salla_server("api.salla.dev")
    started = time.monotonic()
    with pytest.raises(ProviderError) as refused:
        salla_client(synthetic_pki, state, seconds=0.5).send("GET", f"{API}/{behaviour}", {}, None)
    assert code(refused.value) == (ErrorKind.RETRYABLE, "timeout")
    assert time.monotonic() - started < 2.0
    assert len(state.requests) == 1


# The TLS handshake waits only for what connecting left of the deadline, on the loopback path
# and on the live path, which connects to Salla's host by its name.
@pytest.mark.parametrize("connect_to", ["127.0.0.1", None])
def test_the_handshake_waits_only_for_what_connecting_left(synthetic_pki, monkeypatch, connect_to):
    # A listener that never accepts: the kernel completes the TCP connection, and the
    # handshake then waits for an answer that never comes.
    listener = socket.create_server(("127.0.0.1", 0))
    connect = socket.create_connection
    reached = []

    def slow_connect(address, timeout=None, *args, **kwargs):
        reached.append(address[0])
        time.sleep(1.3)
        return connect(("127.0.0.1", address[1]), timeout, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", slow_connect)
    client = SallaClient(
        connect_to=connect_to,
        port=listener.getsockname()[1],
        context_factory=synthetic_pki.context,
        seconds=1.5,
    )
    started = time.monotonic()
    try:
        with pytest.raises(ProviderError) as refused:
            client.send("GET", f"{API}/ok", {}, None)
        assert code(refused.value) == (ErrorKind.RETRYABLE, "timeout")
        assert time.monotonic() - started < 2.2
        assert reached == [connect_to or "api.salla.dev"]
    finally:
        listener.close()


def test_the_client_follows_no_redirect_and_reads_no_garbage(synthetic_pki, salla_server):
    state = salla_server("api.salla.dev")
    moved = salla_client(synthetic_pki, state).send("GET", f"{API}/redirect", {}, None)
    assert moved.status == 302 and len(state.requests) == 1
    assert code(api.http_error(moved.status)) == (ErrorKind.PERMANENT, "redirect_refused")
    garbage = salla_client(synthetic_pki, state).send("GET", f"{API}/garbage", {}, None)
    assert (garbage.status, garbage.body) == (200, None)


def test_the_client_requires_a_trusted_certificate_for_the_salla_host(synthetic_pki, salla_server):
    for certificate in (
        synthetic_pki.issue("other.example.test"),
        synthetic_pki.issue("api.salla.dev", ca=synthetic_pki.untrusted),
    ):
        state = salla_server("api.salla.dev", certificate)
        with pytest.raises(ProviderError) as refused:
            salla_client(synthetic_pki, state).send("GET", f"{API}/ok", {}, None)
        assert code(refused.value) == (ErrorKind.PERMANENT, "tls_invalid")
        assert state.requests == []


def test_the_live_adapter_reads_through_the_client(synthetic_pki, salla_server):
    state = salla_server("api.salla.dev")
    client = salla_client(synthetic_pki, state)
    provider = SallaProvider(
        CLIENT_ID, CLIENT_SECRET, WEBHOOK_SECRET, transport=client.send, clock=lambda: NOW
    )
    assert api.parse_store(provider._get("at-1", "store/info", {})).store_id == STORE_ID
    ((path, headers, _),) = state.requests
    assert path == "/admin/v2/store/info"
    assert headers["Authorization"] == "Bearer at-1"
