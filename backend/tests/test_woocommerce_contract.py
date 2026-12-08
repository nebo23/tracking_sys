"""WooCommerce contract, mapping, read and live client cases (specification 021-B1.2, D-127 WB-1
and WB-2, D-141 (3)).

Pure cases: the store address rules (with the vectors the frontend shares), the authorize
address and the key delivery, answer parsing and error mapping, read positions and pages, every
row of the fact sheet's mapping table through app.commerce.mapping.decide, the webhook
signature, the live adapter and the StoreClient against loopback TLS servers that only these
tests allow. Nothing contacts a real store; every store, key and amount is synthetic.
"""

import base64
import hashlib
import hmac
import http.server
import json
import re
import socket
import ssl
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

from app.commerce import woocommerce_api as api
from app.commerce.mapping import Parent, decide, fact_of
from app.commerce.profiles import WOOCOMMERCE
from app.connectors.contracts import ErrorKind, ProviderError, WebhookRejected
from app.connectors.woocommerce import StoreClient, WooCommerceProvider
from app.ledger import EvidenceClass, OperationKind
from app.links.verification import VerificationUnavailable

VECTORS = Path(__file__).resolve().parents[2] / "contracts" / "woocommerce-store-addresses.json"
STORE = "https://shop.example.test/store"
KEY = "ck_synthetic0000000000000001"
SECRET = "cs_synthetic0000000000000001"
CREDENTIAL = f"{KEY}:{SECRET}"
STATE = "synthetic-state-000000000000000000000001"
RETURN = "https://connect.example.test:8443/connectors/oauth/callback"
KEYS = "https://connect.example.test:8443/connectors/woocommerce/keys"
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
START = datetime(2026, 12, 1, tzinfo=UTC)


def code(error: ProviderError) -> tuple[ErrorKind, str]:
    return error.kind, error.provider_code


# Addresses ---------------------------------------------------------------------------------


def test_store_addresses_follow_the_vectors_shared_with_the_frontend():
    vectors = json.loads(VECTORS.read_text(encoding="utf-8"))
    for typed, stored in vectors["accepted"]:
        assert api.normalize_address(typed) == stored, typed
        assert api.valid_address(stored) and api.normalize_address(stored) == stored
    for typed in vectors["refused"]:
        assert api.normalize_address(typed) is None, typed
        assert not api.valid_address(typed)
    for value in (None, 7, b"https://shop.example.test", ["https://shop.example.test"]):
        assert api.normalize_address(value) is None
    assert api.normalize_address("https://shop.example.test/" + "a" * 300) is None


def test_store_keys_hosts_and_origins():
    assert api.store_key(STORE) == "shop.example.test/store"
    assert api.address_of("shop.example.test/store") == STORE
    assert api.host_of(STORE) == "shop.example.test"
    assert WOOCOMMERCE.valid_key(api.store_key(STORE))
    assert WOOCOMMERCE.source_account(api.store_key(STORE)) == "woocommerce:shop.example.test/store"
    assert api.origin_of(RETURN) == "https://connect.example.test:8443"


# Authorization -----------------------------------------------------------------------------


def test_the_authorize_address_names_connect_the_read_scope_and_both_routes():
    url = WooCommerceProvider().authorization_url(
        state=STATE, code_challenge=None, redirect_uri=RETURN, scopes=("read",), account=STORE
    )
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == STORE + "/wc-auth/v1/authorize"
    assert parse_qs(parts.query, strict_parsing=True) == {
        "app_name": ["Connect"],
        "scope": ["read"],
        "user_id": [STATE],
        "return_url": [RETURN],
        "callback_url": [KEYS],
    }
    for account in (None, "http://shop.example.test", "https://Shop.example.test", "x"):
        with pytest.raises(ProviderError) as refused:
            WooCommerceProvider().authorization_url(
                state=STATE, code_challenge=None, redirect_uri=RETURN, scopes=(), account=account
            )
        assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_store")


def delivery(**changes: object) -> bytes:
    body = {
        "key_id": 7,
        "user_id": STATE,
        "consumer_key": KEY,
        "consumer_secret": SECRET,
        "key_permissions": "read",
        **changes,
    }
    return json.dumps({name: value for name, value in body.items() if value is not None}).encode()


def test_a_key_delivery_is_exactly_one_well_formed_read_key():
    key = api.parse_key_delivery(delivery())
    assert key is not None
    assert (key.state, key.consumer_key, key.consumer_secret) == (STATE, KEY, SECRET)
    assert key.credential == CREDENTIAL
    assert KEY not in repr(key) and SECRET not in repr(key)
    refused = (
        delivery(key_permissions="read_write"),
        delivery(key_permissions="write"),
        delivery(key_permissions="READ"),
        json.dumps({"user_id": STATE, "consumer_key": KEY, "consumer_secret": SECRET}).encode(),
        delivery(consumer_key="ck_short"),
        delivery(consumer_key="ck_synthetic-000000000000000"),
        delivery(consumer_key="cs_synthetic0000000000000001"),
        delivery(consumer_secret="ck_synthetic0000000000000001"),
        delivery(consumer_secret=12345),
        delivery(user_id="short"),
        delivery(user_id=12345678901234567890),
        delivery(user_id=STATE + "/"),
        b"[]",
        b"key_permissions=read",
        b"\xff\xfe",
        b"",
        delivery(padding="x" * api.MAX_KEYS_BODY),
    )
    for body in refused:
        assert api.parse_key_delivery(body) is None, body[:80]


def test_basic_credentials_come_only_from_a_stored_key():
    expected = "Basic " + base64.b64encode(CREDENTIAL.encode()).decode()
    assert api.basic_auth(CREDENTIAL) == expected
    for credential in (KEY, f"{KEY}:", f":{SECRET}", "ck_x:cs_y", f"{SECRET}:{KEY}", "Bearer t"):
        assert api.basic_auth(credential) is None


@pytest.mark.parametrize(
    ("status", "retry_after", "expected", "wait"),
    [
        (200, None, None, None),
        (204, None, None, None),
        (301, None, (ErrorKind.PERMANENT, "redirect_refused"), None),
        (302, None, (ErrorKind.PERMANENT, "redirect_refused"), None),
        (308, None, (ErrorKind.PERMANENT, "redirect_refused"), None),
        (401, None, (ErrorKind.UNAUTHORIZED, "unauthorized"), None),
        (403, None, (ErrorKind.UNAUTHORIZED, "unauthorized"), None),
        (404, None, (ErrorKind.PERMANENT, "unsupported_store"), None),
        (429, "120", (ErrorKind.RATE_LIMITED, "rate_limited"), 120),
        (429, "soon", (ErrorKind.RATE_LIMITED, "rate_limited"), api.THROTTLE_DEFAULT),
        (429, "99999", (ErrorKind.RATE_LIMITED, "rate_limited"), 3600),
        (408, None, (ErrorKind.RETRYABLE, "store_unavailable"), None),
        (500, None, (ErrorKind.RETRYABLE, "store_unavailable"), None),
        (503, None, (ErrorKind.RETRYABLE, "store_unavailable"), None),
        (400, None, (ErrorKind.PERMANENT, "store_refused"), None),
        (409, None, (ErrorKind.PERMANENT, "store_refused"), None),
    ],
)
def test_http_statuses_map_to_closed_kinds(status, retry_after, expected, wait):
    error = api.http_error(status, retry_after)
    if expected is None:
        assert error is None
        return
    assert error is not None and code(error) == expected
    assert error.retry_after == wait


# Answers and facts -------------------------------------------------------------------------


def wc_order(
    order_id: int = 101,
    *,
    status: str = "processing",
    gateway: object = "stripe",
    total: object = "150.00",
    currency: object = "EGP",
    paid: bool = True,
    modified: str = "2026-12-08T10:00:00",
    refunds: tuple[int, ...] = (),
) -> dict[str, object]:
    return {
        "id": order_id,
        "status": status,
        "currency": currency,
        "total": total,
        "payment_method": gateway,
        "payment_method_title": "Synthetic card",
        "date_created_gmt": "2026-12-08T09:00:00",
        "date_modified_gmt": modified,
        "date_paid_gmt": "2026-12-08T09:30:00" if paid else None,
        "date_completed_gmt": None,
        "customer_id": 42,
        "customer_note": "synthetic note",
        "billing": {"first_name": "Synthetic", "email": "buyer@example.test"},
        "shipping": {"city": "Synthetic city"},
        "line_items": [{"name": "Synthetic item", "quantity": 1}],
        "meta_data": [{"key": "_synthetic", "value": "never kept"}],
        "transaction_id": "txn-synthetic-1",
        "refunds": [{"id": item, "total": "-10.00", "reason": "synthetic"} for item in refunds],
    }


KEY_OF_STORE = api.store_key(STORE)
SALE_ATTRIBUTES = {
    "store",
    "order",
    "order_test",
    "test",
    "gateway",
    "currency",
    "truncated",
    "kind",
    "status",
    "manual",
    "amount",
    "parent",
    "processed_at",
    "refunds",
}


def test_answers_parse_only_the_allow_listed_fields():
    order = api.parse_order(wc_order(refunds=(9, 7, 9)))
    assert order == api.OrderRead(
        id=101,
        status="processing",
        currency="EGP",
        total="150.00",
        paid_at=datetime(2026, 12, 8, 9, 30, tzinfo=UTC),
        created_at=datetime(2026, 12, 8, 9, 0, tzinfo=UTC),
        modified_at=datetime(2026, 12, 8, 10, 0, tzinfo=UTC),
        gateway="stripe",
        refund_ids=(7, 9),
    )
    (sale,) = api.records(order, None, KEY_OF_STORE)
    assert set(sale.attributes) == SALE_ATTRIBUTES
    assert sale.attributes["refunds"] == "woocommerce:refund:7,woocommerce:refund:9"
    assert sale.attributes["processed_at"] == "2026-12-08T09:30:00Z"
    text = repr(sale)
    for kept_nowhere in ("Synthetic card", "buyer@example.test", "txn-synthetic", "never kept"):
        assert kept_nowhere not in text
    assert api.parse_order(wc_order(modified="2026-12-08T12:00:00+02:00")).modified_at == (
        datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
    )
    assert api.parse_order(wc_order(modified="2026-12-08T10:00:00Z")).modified_at == (
        datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
    )
    for gateway in ("", None, 5, "card gateway", "g" * 65, "stripe;drop"):
        assert api.parse_order(wc_order(gateway=gateway)).gateway == api.NO_GATEWAY
    assert api.parse_order(wc_order(currency="EGYPTIAN-POUND")).currency is None
    assert api.parse_order(wc_order(total=150)).total is None
    for broken in (
        {"id": None},
        {"id": True},
        {"id": 0},
        {"id": "101"},
        {"status": None},
        {"date_modified_gmt": None},
        {"date_created_gmt": "yesterday"},
        {"refunds": [{"total": "-1.00"}]},
        {"refunds": ["7"]},
    ):
        with pytest.raises(ProviderError) as refused:
            api.parse_order({**wc_order(), **broken})
        assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_answer")
    for body in ({"orders": []}, None, "[]"):
        with pytest.raises(ProviderError):
            api.parse_orders(body)
    refunds = api.parse_refunds(
        [{"id": 7, "amount": "20.00", "date_created_gmt": "2026-12-08T11:00:00", "reason": "x"}]
    )
    assert refunds == [api.RefundRead(7, "20.00", datetime(2026, 12, 8, 11, 0, tzinfo=UTC))]
    for body in ({}, [{"id": 7}], [{"id": 7, "date_created_gmt": "no"}], [7]):
        with pytest.raises(ProviderError):
            api.parse_refunds(body)


def sale_fact(**changes: object):
    order = api.parse_order(wc_order(**changes))  # type: ignore[arg-type]
    record = api.records(order, None, KEY_OF_STORE)[0]
    return fact_of(record.provider_object_id, record.observed_at, record.attributes, WOOCOMMERCE)


# Every row of the fact sheet's mapping table (section 5), cash on delivery under D-141 (3).
@pytest.mark.parametrize(
    ("changes", "authority", "outcome"),
    [
        ({}, "store", "posted"),
        ({"status": "completed"}, "store", "posted"),
        ({"gateway": "bacs"}, "store", "declared"),
        ({"gateway": "cheque", "status": "completed"}, "store", "declared"),
        ({"gateway": "cod", "status": "completed"}, "store", "posted"),
        ({"gateway": "cod", "status": "processing"}, "store", "pending"),
        ({"gateway": "cod", "status": "processing", "paid": False}, "store", "pending"),
        ({"gateway": "cod", "status": "completed", "paid": False}, "store", "pending"),
        ({"gateway": "cod", "status": "on-hold", "paid": False}, "store", "pending"),
        ({"gateway": "cod", "status": "pending", "paid": False}, "store", "pending"),
        ({"gateway": "cod", "status": "cancelled", "paid": False}, "store", "failed"),
        ({"gateway": "cod", "status": "failed", "paid": False}, "store", "failed"),
        ({"gateway": "cod", "status": "refunded"}, "store", "unsupported"),
        ({"status": "pending", "paid": False}, "store", "pending"),
        ({"status": "on-hold", "paid": False}, "store", "pending"),
        ({"status": "processing", "paid": False}, "store", "pending"),
        ({"status": "failed", "paid": False}, "store", "failed"),
        ({"status": "cancelled", "paid": False}, "store", "failed"),
        ({"status": "cancelled"}, "store", "unsupported"),
        ({"status": "refunded"}, "store", "unsupported"),
        ({"status": "completed", "paid": False}, "store", "unsupported"),
        ({"status": "checkout-draft", "paid": False}, "store", "unsupported"),
        ({"status": "custom-paid"}, "store", "unsupported"),
        ({"gateway": ""}, "store", "unsupported"),
        ({"gateway": None}, "store", "unsupported"),
        ({"gateway": "card gateway"}, "store", "unsupported"),
        ({"gateway": "g" * 65}, "store", "unsupported"),
        ({}, None, "held_authority"),
        ({}, "unassigned", "held_authority"),
        ({}, "other_source", "covered_elsewhere"),
        ({"gateway": "bacs"}, "other_source", "covered_elsewhere"),
        ({"gateway": "cod", "status": "completed"}, None, "held_authority"),
        ({"total": "1000.00", "currency": "JPY"}, "store", "posted"),
        ({"total": "1000.50", "currency": "JPY"}, "store", "invalid_amount"),
        ({"currency": "XYZ"}, "store", "unsupported_currency"),
        ({"currency": None}, "store", "unsupported_currency"),
        ({"total": "150.005"}, "store", "invalid_amount"),
        ({"total": "-5.00"}, "store", "invalid_amount"),
        ({"total": None}, "store", "invalid_amount"),
        ({"total": "0.00"}, "store", "not_money"),
    ],
)
def test_mapping_rows(changes, authority, outcome):
    assert decide(sale_fact(**changes), authority, None).outcome == outcome


def test_postings_carry_their_evidence_terms():
    card = decide(sale_fact(), "store", None)
    assert (card.operation, card.classification) == (
        OperationKind.SALE,
        EvidenceClass.CONFIRMED_CAPTURE,
    )
    assert card.money is not None and (card.money.minor, card.money.currency.code) == (
        15_000,
        "EGP",
    )
    transfer = decide(sale_fact(gateway="bacs"), "store", None)
    assert transfer.classification is EvidenceClass.MANUAL_DECLARATION
    cash = sale_fact(gateway="cod", status="completed")
    assert (cash.manual, cash.processed_at) == (False, datetime(2026, 12, 8, 9, 30, tzinfo=UTC))
    assert decide(cash, "store", None).classification is EvidenceClass.CONFIRMED_CAPTURE
    yen = decide(sale_fact(total="1000.00", currency="JPY"), "store", None)
    assert yen.money is not None and (yen.money.minor, yen.money.currency.code) == (1000, "JPY")
    # An unpaid order is processed at its creation time.
    assert sale_fact(status="pending", paid=False).processed_at == datetime(
        2026, 12, 8, 9, 0, tzinfo=UTC
    )


def refund_fact(gateway: str = "stripe"):
    order = api.parse_order(wc_order(gateway=gateway, refunds=(7,)))
    refund = api.RefundRead(7, "20.00", datetime(2026, 12, 8, 11, 0, tzinfo=UTC))
    _, record = api.records(order, [refund], KEY_OF_STORE)
    assert record.attributes["parent"] == "woocommerce:order:101"
    assert record.observed_at == order.modified_at
    return fact_of(record.provider_object_id, record.observed_at, record.attributes, WOOCOMMERCE)


def test_refunds_follow_their_sale():
    fact = refund_fact()
    assert (fact.ref, fact.kind, fact.status, fact.amount) == (
        "woocommerce:refund:7",
        "refund",
        "success",
        "20.00",
    )
    posted = decide(fact, "store", Parent("sale", "posted", "confirmed_capture"))
    assert (posted.outcome, posted.operation, posted.classification, posted.parent_operation) == (
        "posted",
        OperationKind.REFUND,
        EvidenceClass.CONFIRMED_ADJUSTMENT,
        "woocommerce:order:101",
    )
    assert posted.money is not None and posted.money.minor == 2_000
    declared = decide(
        refund_fact("bacs"), "store", Parent("sale", "declared", "manual_declaration")
    )
    assert (declared.outcome, declared.classification) == (
        "declared",
        EvidenceClass.MANUAL_DECLARATION,
    )
    for parent, outcome in (
        (None, "parent_unresolved"),
        (Parent("sale", "pending", None), "parent_unresolved"),
        (Parent("sale", "unsupported", None), "parent_unresolved"),
        (Parent("sale", "held_authority", None), "held_authority"),
        (Parent("sale", "covered_elsewhere", None), "covered_elsewhere"),
    ):
        assert decide(fact, "store", parent).outcome == outcome


def test_a_trashed_order_becomes_a_deletion_record():
    record = api.deletion_record(api.parse_order(wc_order()), KEY_OF_STORE)
    assert record.provider_object_id == "woocommerce:order:101"
    assert record.attributes == {
        "store": KEY_OF_STORE,
        "order": "woocommerce:order:101",
        "deleted": True,
    }


# Positions ---------------------------------------------------------------------------------


def test_positions_start_inside_the_window_and_round_trip():
    first = api.first_position(None, None, NOW + timedelta(microseconds=900))
    assert (
        first.since,
        first.until,
        first.anchor,
        first.skip,
        first.pages,
        first.phase,
        first.span,
    ) == (
        NOW - timedelta(days=api.CONNECT_DAYS),
        NOW,
        NOW - timedelta(days=api.CONNECT_DAYS),
        0,
        0,
        "orders",
        0,
    )
    clipped = api.first_position(START, NOW + timedelta(days=3), NOW)
    assert (clipped.since, clipped.until) == (START, NOW)
    reversed_window = api.first_position(NOW + timedelta(days=1), None, NOW)
    assert reversed_window.since == reversed_window.until == NOW
    position = api.Position(START, NOW, START + timedelta(hours=1), 3, 2, "trash", 600)
    assert api.decode_position(api.encode_position(position)) == position
    good = api.encode_position(position)
    assert good.startswith("w2|") and good.endswith("|trash|600")
    for cursor in (
        good.replace("w2|", "w1|", 1),
        good.rsplit("|", 1)[0],
        good + "|extra",
        good.replace("|3|", "|-3|"),
        good.replace("|3|", "|\u0663|"),
        good.replace("|trash|", "|deleted|"),
        good.replace("|600", "|-600"),
        good.replace("|600", "|6e2"),
        api.encode_position(api.Position(START, NOW, NOW + timedelta(seconds=1), 0, 0, "orders")),
        api.encode_position(api.Position(START, NOW, START - timedelta(seconds=1), 0, 0, "orders")),
        # Orders of a second are skipped only inside the window.
        api.encode_position(api.Position(START, NOW, NOW, 1, 0, "orders")),
        good.replace("2026-12-01T00:00:00", "yesterday"),
        good + " " * 256,
        "",
    ):
        with pytest.raises(ProviderError) as refused:
            api.decode_position(cursor)
        assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_cursor")


def test_list_queries_read_a_window_of_whole_seconds_and_strict():
    anchor = START + timedelta(hours=1)
    assert api.list_query(api.Position(START, NOW, anchor, 0, 0, "orders")) == {
        "status": "any",
        "orderby": "modified",
        "order": "asc",
        "per_page": "100",
        "offset": "0",
        "modified_after": "2026-12-01T00:59:59",
        "modified_before": "2026-12-08T12:00:00",
        "dates_are_gmt": "true",
    }
    windowed = api.list_query(api.Position(START, NOW, anchor, 0, 0, "orders", 600))
    assert (windowed["modified_after"], windowed["modified_before"]) == (
        "2026-12-01T00:59:59",
        "2026-12-01T01:10:00",
    )
    # A span beyond the run's window stops at its end.
    late = api.Position(START, NOW, NOW - timedelta(seconds=5), 0, 0, "orders", 600)
    assert api.list_query(late)["modified_before"] == "2026-12-08T12:00:00"
    # Orders of the anchor's second already read: that second alone, from that offset.
    second = api.list_query(api.Position(START, NOW, anchor, 4, 0, "orders", 600))
    assert (second["offset"], second["modified_after"], second["modified_before"]) == (
        "4",
        "2026-12-01T00:59:59",
        "2026-12-01T01:00:01",
    )
    assert api.list_query(api.Position(START, NOW, START, 0, 0, "trash"))["status"] == "trash"


def read(order_id: int, modified: datetime) -> api.OrderRead:
    return api.OrderRead(order_id, "processing", "EGP", "1.00", None, START, modified, "stripe", ())


def test_a_list_that_ignores_its_filters_refuses_the_store():
    anchor = START + timedelta(hours=1)
    position = api.Position(START, NOW, anchor, 0, 0, "orders")
    # The order of an answer is not relied on, only its window.
    api.check_order(
        position,
        [
            read(1, anchor + timedelta(seconds=5)),
            read(2, anchor + timedelta(microseconds=500)),
            read(3, anchor),
        ],
    )
    single = api.Position(START, NOW, anchor, 2, 0, "orders")
    api.check_order(single, [read(1, anchor + timedelta(microseconds=999_999))])
    for window, orders in (
        (position, [read(1, anchor - timedelta(seconds=1))]),
        (position, [read(1, NOW)]),
        (
            api.Position(START, NOW, anchor, 0, 0, "orders", 60),
            [read(1, anchor + timedelta(seconds=60))],
        ),
        (single, [read(1, anchor + timedelta(seconds=1))]),
    ):
        with pytest.raises(ProviderError) as refused:
            api.check_order(window, orders)
        assert code(refused.value) == (ErrorKind.PERMANENT, "unsupported_store")


# Pages -------------------------------------------------------------------------------------


class FakeStore:
    """A wc/v3 stand-in with WooCommerce's strict, whole-second date filters.

    With a zone it sorts as WordPress's post storage does: by the local modified time
    (post_modified, then ID) while the filters use UTC (post_modified_gmt).
    """

    def __init__(self, zone: ZoneInfo | None = None) -> None:
        self.orders: dict[int, dict[str, object]] = {}
        self.refunds: dict[int, list[int]] = {}
        self.extra_refunds: dict[int, list[int]] = {}
        self.trashed: set[int] = set()
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.ignore_filters = False
        self.zone = zone

    def sort_time(self, modified: datetime) -> datetime:
        return (
            modified if self.zone is None else modified.astimezone(self.zone).replace(tzinfo=None)
        )

    def put(self, order_id: int, modified: datetime, refunds: tuple[int, ...] = ()) -> None:
        self.orders[order_id] = wc_order(
            order_id, modified=modified.strftime("%Y-%m-%dT%H:%M:%S"), refunds=refunds
        )
        self.refunds[order_id] = list(refunds)

    def get(self, resource: str, query: dict[str, str]) -> object:
        self.calls.append((resource, dict(query)))
        if resource != "orders":
            order_id = int(resource.split("/")[1])
            ids = self.refunds[order_id] + self.extra_refunds.get(order_id, [])
            return [
                {"id": item, "amount": "10.00", "date_created_gmt": "2026-12-08T11:00:00"}
                for item in ids
            ]
        trash = query["status"] == "trash"
        after = api.instant(query["modified_after"])
        before = api.instant(query["modified_before"])
        found = []
        for order_id, order in self.orders.items():
            modified = api.instant(order["date_modified_gmt"])
            assert modified is not None and after is not None and before is not None
            if self.ignore_filters or (
                (order_id in self.trashed) == trash and after < modified < before
            ):
                found.append((modified, order_id, order))
        found.sort(key=lambda item: (self.sort_time(item[0]), item[1]))
        offset = int(query["offset"])
        return [order for _, _, order in found[offset : offset + int(query["per_page"])]]


def page(store: FakeStore, position: api.Position, clock=lambda: 0.0):
    return api.read_page(store.get, position, KEY_OF_STORE, clock)


def run(store: FakeStore, position: api.Position):
    pages = []
    while True:
        current = page(store, position)
        pages.append((position, current))
        if current.next_cursor is None:
            return pages
        position = api.decode_position(current.next_cursor)


def sales(pages) -> list[int]:
    return [
        int(record.provider_object_id.rsplit(":", 1)[1])
        for _, current in pages
        for record in current.records
        if record.attributes.get("kind") == "sale"
    ]


def test_a_run_reads_every_order_once_by_windows_then_the_trash():
    store = FakeStore()
    # Three orders share each second, so a full answer ends inside a second.
    for index in range(250):
        store.put(index + 1, START + timedelta(minutes=1, seconds=index // 3))
    store.put(900, START + timedelta(hours=2))
    store.put(901, START + timedelta(hours=3))
    store.trashed |= {900, 901}
    position = api.first_position(START, NOW, NOW)
    pages = run(store, position)
    # A full answer keeps nothing and shortens the window to the seconds it held completely;
    # a window complete in one answer is read whole.
    assert [(item.phase, item.span, len(current.records)) for item, current in pages] == [
        ("orders", 0, 0),
        ("orders", 93, 99),
        ("orders", 93, 0),
        ("orders", 33, 99),
        ("orders", 33, 52),
        ("orders", 33, 0),
        ("orders", 0, 0),
        ("trash", 0, 2),
    ]
    assert sorted(sales(pages)) == list(range(1, 251))
    deleted = pages[-1][1].records
    assert [record.provider_object_id for record in deleted] == [
        "woocommerce:order:900",
        "woocommerce:order:901",
    ]
    assert all(record.attributes["deleted"] is True for record in deleted)
    for _, current in pages:
        assert current.covered_from == START
        assert current.complete_through == NOW
        assert current.account_attributes == {"store": KEY_OF_STORE}
    assert pages[-1][1].next_cursor is None


def test_an_order_modified_between_pages_is_neither_skipped_nor_lost():
    store = FakeStore()
    for index in range(150):
        store.put(index + 1, START + timedelta(minutes=index))
    position = api.first_position(START, NOW, NOW)
    shortened = page(store, position)
    assert shortened.records == ()
    assert shortened.next_cursor is not None
    first_position = api.decode_position(shortened.next_cursor)
    first = page(store, first_position)
    assert sales([(first_position, first)]) == list(range(1, 100))
    # Order 5 (already read) and order 120 (not yet read) change before the next page. Page
    # numbers would now start one order later and skip order 101; windows of time do not.
    store.put(5, START + timedelta(days=2))
    store.put(120, START + timedelta(days=2, seconds=1))
    assert first.next_cursor is not None
    rest = run(store, api.decode_position(first.next_cursor))
    read_later = sales(rest)
    assert 101 in read_later and 120 in read_later
    assert set(sales([(first_position, first)]) + read_later) == set(range(1, 151))
    assert read_later.count(120) == 1


def test_an_order_older_than_the_anchor_refuses_the_store():
    store = FakeStore()
    store.put(1, START - timedelta(days=1))
    store.put(2, START + timedelta(hours=1))
    store.ignore_filters = True
    with pytest.raises(ProviderError) as refused:
        page(store, api.first_position(START, NOW, NOW))
    assert code(refused.value) == (ErrorKind.PERMANENT, "unsupported_store")


def test_refunds_are_read_per_order_and_only_when_the_order_lists_them():
    store = FakeStore()
    store.put(1, START + timedelta(hours=1), refunds=(7,))
    store.put(2, START + timedelta(hours=2))
    store.extra_refunds[1] = [8]  # created after the order was listed
    current = page(store, api.first_position(START, NOW, NOW))
    assert [record.provider_object_id for record in current.records] == [
        "woocommerce:order:1",
        "woocommerce:refund:7",
        "woocommerce:order:2",
    ]
    assert current.records[0].attributes["refunds"] == "woocommerce:refund:7"
    assert [resource for resource, _ in store.calls] == ["orders", "orders/1/refunds"]
    assert store.calls[1][1] == {"per_page": "100"}


def test_a_page_reads_at_most_twenty_refund_lists():
    store = FakeStore()
    for index in range(25):
        store.put(index + 1, START + timedelta(minutes=index), refunds=(100 + index,))
    position = api.first_position(START, NOW, NOW)
    current = page(store, position)
    assert sales([(position, current)]) == list(range(1, 21))
    assert sum(1 for resource, _ in store.calls if resource.endswith("/refunds")) == 20
    assert current.next_cursor is not None
    following = api.decode_position(current.next_cursor)
    assert (following.phase, following.anchor, following.skip) == (
        "orders",
        START + timedelta(minutes=19),
        1,
    )
    assert sorted(sales(run(store, following))) == list(range(21, 26))


def test_a_page_stops_reading_refunds_after_ninety_seconds():
    store = FakeStore()
    for index in range(3):
        store.put(index + 1, START + timedelta(minutes=index), refunds=(100 + index,))
    ticks = iter([0.0, 0.0, 95.0])
    position = api.first_position(START, NOW, NOW)
    current = page(store, position, clock=lambda: next(ticks))
    # The first order is always read, so every page makes progress.
    assert sales([(position, current)]) == [1]
    assert current.next_cursor is not None
    assert api.decode_position(current.next_cursor).anchor == START


def test_a_run_cut_at_its_request_bound_reports_only_what_it_read():
    store = FakeStore()
    for index in range(1500):
        store.put(index + 1, START + timedelta(seconds=10 + index))
    pages = run(store, api.first_position(START, NOW, NOW))
    phases = [item.phase for item, _ in pages]
    assert api.RUN_PAGES == 15
    assert phases == ["orders"] * 15 + ["trash"]
    # Two full answers kept nothing; thirteen windows of 99 orders were read whole.
    assert sorted(sales(pages)) == list(range(1, 1288))
    cut = START + timedelta(seconds=10 + 1287)
    assert pages[-2][1].complete_through == cut
    assert pages[-1][0].until == cut and pages[-1][1].complete_through == cut
    assert all(current.complete_through == NOW for _, current in pages[:14])


# The one-day overlap reads the last day again, so an hourly run keeps up only with a store
# whose orders change fewer times a day than one run reads (fact sheet section 6). 900 changes
# a day, evenly spread: the run over the day before the watermark and the hour since must read
# past the watermark. It does with 15 requests; 10 would stop 9 orders short of it.
def test_an_hourly_run_keeps_up_with_nine_hundred_changed_orders_a_day():
    store = FakeStore()
    watermark = START + timedelta(days=1)
    since, until = watermark - timedelta(days=1), watermark + timedelta(hours=1)
    count = int((until - since).total_seconds()) // 96
    for index in range(count):
        store.put(index + 1, since + timedelta(seconds=96 * index))
    pages = run(store, api.first_position(since, until, until))
    assert pages[-1][1].complete_through > watermark
    assert sorted(sales(pages)) == list(range(1, count + 1))


def test_a_second_holding_more_than_one_answer_is_read_on_by_offset():
    store = FakeStore()
    second = START + timedelta(hours=1)
    for index in range(150):
        store.put(index + 1, second)
    for index in range(10):
        store.put(200 + index, second + timedelta(minutes=5 + index))
    pages = run(store, api.first_position(START, NOW, NOW))
    assert sorted(sales(pages)) == list(range(1, 151)) + list(range(200, 210))
    singles = [(item.skip, len(current.records)) for item, current in pages if item.span == 1]
    assert singles[:2] == [(0, 100), (100, 50)]
    assert pages[-1][1].complete_through == NOW


# R053-02: a store on WordPress's post storage sorts orders by its local modified time while
# the filters use UTC. Cairo's clocks went back at 2026-10-29 21:00 UTC, so local 23:00 to 24:00
# came twice (+03:00, then +02:00): sorted by local time, the orders of that hour are not in UTC
# order, which neither refuses the store nor hides an order.
CAIRO = ZoneInfo("Africa/Cairo")
BACK = datetime(2026, 10, 29, 21, 0, tzinfo=UTC)


def test_a_store_sorting_by_local_time_is_read_whole_across_its_repeated_hour():
    store = FakeStore(zone=CAIRO)
    # Local 23:10 and 23:40 before the change, 23:05 and 23:30 after it.
    for order_id, minutes in ((1, -50), (2, -20), (3, 5), (4, 30)):
        store.put(order_id, BACK + timedelta(minutes=minutes))
    since, until = BACK - timedelta(hours=2), BACK + timedelta(hours=2)
    pages = run(store, api.first_position(since, until, until))
    assert sorted(sales(pages)) == [1, 2, 3, 4]
    assert pages[-1][1].complete_through == until


def test_an_answer_sorted_by_local_time_hides_no_earlier_order():
    store = FakeStore(zone=CAIRO)
    # 98 orders before the repeated hour, then in local order: 23:02 and 23:03 after the change,
    # and 23:04 before it, which is the earlier of the three in UTC.
    for index in range(98):
        store.put(index + 1, BACK - timedelta(hours=1, minutes=59) + timedelta(seconds=index))
    store.put(99, BACK + timedelta(minutes=2))
    store.put(100, BACK + timedelta(minutes=3))
    store.put(101, BACK - timedelta(minutes=56))
    since, until = BACK - timedelta(hours=3), BACK + timedelta(hours=1)
    pages = run(store, api.first_position(since, until, until))
    assert sorted(sales(pages)) == list(range(1, 102))
    assert pages[-1][1].complete_through == until


def test_a_busy_repeated_hour_is_read_by_halving_windows():
    store = FakeStore(zone=CAIRO)
    # One order every minute of both passes of the repeated hour: 120 orders, interleaved.
    for minute in range(60):
        store.put(minute + 1, BACK - timedelta(hours=1) + timedelta(minutes=minute, seconds=7))
        store.put(minute + 101, BACK + timedelta(minutes=minute, seconds=37))
    since, until = BACK - timedelta(hours=2), BACK + timedelta(hours=2)
    pages = run(store, api.first_position(since, until, until))
    read_orders = sales(pages)
    assert sorted(read_orders) == list(range(1, 61)) + list(range(101, 161))
    assert len(read_orders) == len(set(read_orders))
    assert pages[-1][1].complete_through == until


# Webhooks ----------------------------------------------------------------------------------


def test_webhook_signatures_cover_the_raw_body_under_the_connection_secret():
    body = b'{"id":101,"status":"processing"}'
    secret = "synthetic-webhook-secret-000000000000001"
    header = api.signature(body, secret)
    expected = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()
    assert header == expected
    assert api.verify_signature(body, header, secret)
    sha1 = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha1).digest()).decode()
    for candidate_body, candidate, key in (
        (body + b" ", header, secret),
        (body, header, secret + "x"),
        (body, sha1, secret),
        (body, None, secret),
        (body, "", secret),
        (body, "not base64!", secret),
        (body, header.lower(), secret),
        (body, "A" * 129, secret),
    ):
        assert not api.verify_signature(candidate_body, candidate, key)


def test_only_an_unsigned_webhook_id_body_is_a_ping():
    assert api.is_ping({"Content-Type": "application/x-www-form-urlencoded"}, b"webhook_id=12")
    assert not api.is_ping({"X-WC-Webhook-Signature": "x"}, b"webhook_id=12")
    assert not api.is_ping({"x-wc-webhook-signature": "x"}, b"webhook_id=12")
    for body in (b"webhook_id=0", b"webhook_id=12&x=1", b'{"webhook_id":12}', b""):
        assert not api.is_ping({}, body)


# The live adapter --------------------------------------------------------------------------


class Transport:
    def __init__(self, answers: dict[str, object]) -> None:
        self.answers, self.calls = answers, []

    def __call__(self, address, resource, query, authorization):
        self.calls.append((address, resource, dict(query), authorization))
        answer = self.answers.get(resource if resource == "orders" else "refunds", [])
        if isinstance(answer, ProviderError):
            raise answer
        return answer(query) if callable(answer) else answer


def test_the_live_adapter_uses_the_key_as_basic_credentials_and_contacts_nobody_to_exchange():
    transport = Transport({"orders": [wc_order()]})
    provider = WooCommerceProvider(transport=transport, clock=lambda: NOW)
    grant = provider.exchange(
        code=CREDENTIAL, code_verifier=None, redirect_uri=RETURN, account=STORE
    )
    assert (grant.access_token, grant.refresh_token, grant.scopes) == (CREDENTIAL, None, ("read",))
    assert transport.calls == []
    for bad in ("", KEY, "ck_x:cs_y"):
        with pytest.raises(ProviderError) as refused:
            provider.exchange(code=bad, code_verifier=None, redirect_uri=RETURN, account=STORE)
        assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_grant")
    snapshot = provider.describe_account(CREDENTIAL, STORE)
    assert snapshot.attributes == {"store": KEY_OF_STORE}
    assert transport.calls == [
        (
            STORE,
            "orders",
            {"per_page": "1"},
            "Basic " + base64.b64encode(CREDENTIAL.encode()).decode(),
        )
    ]
    with pytest.raises(ProviderError) as refused:
        provider.describe_account("not-a-key", STORE)
    assert code(refused.value) == (ErrorKind.UNAUTHORIZED, "unauthorized")
    assert len(transport.calls) == 1
    with pytest.raises(ProviderError) as refused:
        provider.refresh("anything", STORE)
    assert code(refused.value) == (ErrorKind.PERMANENT, "refresh_unsupported")
    assert provider.revoke(CREDENTIAL, "access_token", STORE) == "unsupported"
    with pytest.raises(WebhookRejected):
        provider.verify_webhook({}, b"{}", NOW)
    assert provider.confirm_deleted(CREDENTIAL, stream="orders", object_ids=("x",)) == ()
    assert CREDENTIAL not in repr(provider)


def test_the_live_adapter_reads_pages_through_the_shared_contract():
    def orders(query):
        return [] if query["status"] == "trash" else [wc_order(refunds=(7,))]

    refund = {"id": 7, "amount": "20.00", "date_created_gmt": "2026-12-08T11:00:00"}
    transport = Transport({"orders": orders, "refunds": [refund]})
    provider = WooCommerceProvider(transport=transport, clock=lambda: NOW)
    first = provider.fetch_page(CREDENTIAL, stream="orders", since=START, account=STORE)
    assert [record.provider_object_id for record in first.records] == [
        "woocommerce:order:101",
        "woocommerce:refund:7",
    ]
    assert first.next_cursor is not None
    last = provider.fetch_page(CREDENTIAL, stream="orders", cursor=first.next_cursor, account=STORE)
    assert (last.records, last.next_cursor, last.complete_through) == ((), None, NOW)
    with pytest.raises(ProviderError) as refused:
        provider.fetch_page(CREDENTIAL, stream="refunds", account=STORE)
    assert code(refused.value) == (ErrorKind.PERMANENT, "unknown_stream")
    with pytest.raises(ProviderError) as refused:
        provider.fetch_page(CREDENTIAL, stream="orders", account="http://shop.example.test")
    assert code(refused.value) == (ErrorKind.PERMANENT, "invalid_store")
    denied = Transport({"orders": ProviderError(ErrorKind.UNAUTHORIZED, "unauthorized")})
    with pytest.raises(ProviderError) as refused:
        WooCommerceProvider(transport=denied).fetch_page(CREDENTIAL, stream="orders", account=STORE)
    assert refused.value.kind is ErrorKind.UNAUTHORIZED


def test_the_live_adapter_registers_only_when_enabled_and_its_rules_are_current(settings):
    from app.services.connectors import build_providers

    assert "woocommerce" not in build_providers(settings)
    enabled = settings.model_copy(update={"connector_woocommerce_enabled": True})
    live = build_providers(enabled, today=NOW.date())["woocommerce"]
    assert isinstance(live, WooCommerceProvider)
    assert live.capability.scopes == ("read",)
    assert live.capability.key_delivery and live.capability.named_account == "store_url"
    assert live.capability.revocation_scope == "unsupported"
    assert "woocommerce" not in build_providers(enabled, today=datetime(2027, 6, 7).date())


# The StoreClient (WB-2) --------------------------------------------------------------------

HOST = "shop.example.test"


class Resolver:
    def __init__(self, *answers: str, error: bool = False) -> None:
        self.answers, self.error, self.calls = list(answers), error, []

    def addresses(self, name: str, deadline: float) -> list[str]:
        self.calls.append(name)
        if self.error:
            raise VerificationUnavailable()
        return list(self.answers)


ORDER_BODY = json.dumps([wc_order()]).encode()


@pytest.fixture
def store_server(synthetic_pki):
    """Loopback HTTPS stores. The first path segment of a request picks its answer."""

    servers = []

    def start(certificate=None):
        certificate = certificate or synthetic_pki.issue(HOST)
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

            def do_GET(self):  # noqa: N802
                state.requests.append((self.path, dict(self.headers)))
                behaviour = self.path.split("/")[1]
                if behaviour == "ok":
                    self.answer(200, ORDER_BODY, [("Content-Length", str(len(ORDER_BODY)))])
                elif behaviour == "keep":
                    # An HTTP/1.1 answer that leaves the connection open.
                    self.protocol_version = "HTTP/1.1"
                    self.answer(200, ORDER_BODY, [("Content-Length", str(len(ORDER_BODY)))])
                elif behaviour == "redirect":
                    self.answer(302, headers=[("Location", "https://elsewhere.example.test/")])
                elif behaviour == "denied":
                    self.answer(401, b"{}", [("Content-Length", "2")])
                elif behaviour == "large":
                    self.answer(200, b"[" + b" " * 5000 + b"]", [("Content-Length", "5002")])
                elif behaviour == "stream":
                    self.send_response(200)
                    self.end_headers()
                    for _ in range(10):
                        self.wfile.write(b" " * 500)
                        self.wfile.flush()
                elif behaviour == "slow":
                    time.sleep(1.5)
                    self.answer(200, b"[]", [("Content-Length", "2")])
                elif behaviour == "drip":
                    # The status line and headers, a byte at a time (about 3.6 seconds).
                    self.drip(
                        b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nX-Pad: "
                        + b"x" * 24
                        + b"\r\n\r\n[]"
                    )
                elif behaviour == "trailer":
                    # A complete chunked body, then a trailer of many short lines (about 4.1
                    # seconds): http.client reads every trailer line within one read1 call.
                    self.close_connection = True
                    self.wfile.write(
                        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n[]\r\n0\r\n"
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


def client(synthetic_pki, state, *, resolver=None, allowed=None, **kwargs) -> StoreClient:
    return StoreClient(
        resolver=resolver or Resolver("127.0.0.1"),
        address_allowed=allowed or (lambda address: address == "127.0.0.1"),
        port=state.port,
        context_factory=synthetic_pki.context,
        **kwargs,
    )


def refused_with(store_client: StoreClient, address: str) -> tuple[ErrorKind, str]:
    with pytest.raises(ProviderError) as refused:
        store_client.get(address, "orders", {}, "x")
    return code(refused.value)


@pytest.mark.parametrize("behaviour", ["ok", "keep"])
def test_the_client_reads_from_the_checked_address_with_the_store_name(
    synthetic_pki, store_server, behaviour
):
    state = store_server()
    resolver = Resolver("127.0.0.1")
    answer = client(synthetic_pki, state, resolver=resolver).get(
        f"https://{HOST}/{behaviour}", "orders", {"per_page": "1"}, "Basic synthetic"
    )
    assert answer == [wc_order()]
    assert resolver.calls == [HOST]
    assert state.names == [HOST]
    ((path, headers),) = state.requests
    assert path == f"/{behaviour}/wp-json/wc/v3/orders?per_page=1"
    assert headers["Authorization"] == "Basic synthetic"
    assert headers["Host"].split(":")[0] == HOST
    assert headers["Accept"] == "application/json"


def test_the_client_refuses_addresses_before_any_connection(synthetic_pki, store_server):
    state = store_server()
    resolver = Resolver("127.0.0.1")
    for address in (
        f"http://{HOST}/ok",
        f"https://{HOST}:8443/ok",
        f"https://user@{HOST}/ok",
        f"https://{HOST}/ok?x=1",
        "https://127.0.0.1/ok",
        "https://[::1]/ok",
        f"https://{HOST.upper()}/ok",
    ):
        assert refused_with(client(synthetic_pki, state, resolver=resolver), address) == (
            ErrorKind.PERMANENT,
            "invalid_store",
        ), address
    assert resolver.calls == []
    for answers in (
        ("127.0.0.1",),
        ("10.0.0.5",),
        ("169.254.169.254",),
        ("100.64.0.1",),
        ("::ffff:127.0.0.1",),
        ("fd00::1",),
        ("1.1.1.1", "192.168.1.9"),
    ):
        # The real address rule (is_global_address), not the loopback exception of these tests.
        public_only = StoreClient(resolver=Resolver(*answers), port=state.port)
        assert refused_with(public_only, f"https://{HOST}/ok") == (
            ErrorKind.PERMANENT,
            "address_not_allowed",
        ), answers
    for resolver in (Resolver(), Resolver(error=True)):
        assert refused_with(
            client(synthetic_pki, state, resolver=resolver), f"https://{HOST}/ok"
        ) == (ErrorKind.RETRYABLE, "network")
    assert state.requests == [] and state.names == []


@pytest.mark.parametrize(
    ("behaviour", "options", "expected"),
    [
        ("redirect", {}, (ErrorKind.PERMANENT, "redirect_refused")),
        ("denied", {}, (ErrorKind.UNAUTHORIZED, "unauthorized")),
        ("large", {"limit": 1024}, (ErrorKind.PERMANENT, "answer_too_large")),
        ("stream", {"limit": 1024}, (ErrorKind.PERMANENT, "answer_too_large")),
        ("slow", {"seconds": 0.5}, (ErrorKind.RETRYABLE, "timeout")),
        ("garbage", {}, (ErrorKind.PERMANENT, "invalid_answer")),
    ],
)
def test_the_client_bounds_every_answer(synthetic_pki, store_server, behaviour, options, expected):
    state = store_server()
    store_client = client(synthetic_pki, state, **options)
    assert refused_with(store_client, f"https://{HOST}/{behaviour}") == expected
    assert len(state.requests) == 1  # a redirect is never followed


# R053-01: one deadline bounds the whole request. A store that sends its status line and
# headers, or a chunked answer's trailer, a byte at a time is refused when the deadline passes,
# not when the store stops sending.
@pytest.mark.parametrize("behaviour", ["drip", "trailer"])
def test_one_deadline_bounds_an_answer_sent_a_byte_at_a_time(
    synthetic_pki, store_server, behaviour
):
    state = store_server()
    store_client = client(synthetic_pki, state, seconds=0.5)
    started = time.monotonic()
    assert refused_with(store_client, f"https://{HOST}/{behaviour}") == (
        ErrorKind.RETRYABLE,
        "timeout",
    )
    assert time.monotonic() - started < 2.0
    assert len(state.requests) == 1


# R053-01: the TLS handshake waits only for what connecting left of the deadline.
def test_the_handshake_waits_only_for_what_connecting_left(synthetic_pki, monkeypatch):
    # A listener that never accepts: the kernel completes the TCP connection, and the
    # handshake then waits for an answer that never comes.
    listener = socket.create_server(("127.0.0.1", 0))
    connect = socket.create_connection

    def slow_connect(address, timeout=None, *args, **kwargs):
        time.sleep(1.3)
        return connect(address, timeout, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", slow_connect)
    store_client = StoreClient(
        resolver=Resolver("127.0.0.1"),
        address_allowed=lambda address: address == "127.0.0.1",
        port=listener.getsockname()[1],
        context_factory=synthetic_pki.context,
        seconds=1.5,
    )
    started = time.monotonic()
    try:
        assert refused_with(store_client, f"https://{HOST}/ok") == (
            ErrorKind.RETRYABLE,
            "timeout",
        )
        assert time.monotonic() - started < 2.2
    finally:
        listener.close()


def test_the_client_requires_a_trusted_certificate_for_the_store_name(synthetic_pki, store_server):
    for certificate in (
        synthetic_pki.issue("other.example.test"),
        synthetic_pki.issue(HOST, ca=synthetic_pki.untrusted),
    ):
        state = store_server(certificate)
        assert refused_with(client(synthetic_pki, state), f"https://{HOST}/ok") == (
            ErrorKind.PERMANENT,
            "tls_invalid",
        )
        assert state.requests == []


def test_the_live_adapter_reads_through_the_client(synthetic_pki, store_server):
    state = store_server()
    transport = client(synthetic_pki, state).get
    provider = WooCommerceProvider(transport=transport, clock=lambda: NOW)
    snapshot = provider.describe_account(CREDENTIAL, f"https://{HOST}/ok")
    assert snapshot.attributes == {"store": f"{HOST}/ok"}
    ((path, headers),) = state.requests
    assert path == "/ok/wp-json/wc/v3/orders?per_page=1"
    assert headers["Authorization"] == "Basic " + base64.b64encode(CREDENTIAL.encode()).decode()


def test_every_audit_action_fits_its_column():
    # 021-B1.2: a 33-character action name failed only when the database refused it.
    from app.models import AuditEvent

    table = AuditEvent.__table__
    (constraint,) = [item for item in table.constraints if "valid_action" in str(item.name)]
    actions = re.findall(r"'([^']+)'", str(constraint.sqltext))
    assert "connector.webhook_secret_issued" in actions
    assert "connector.webhook_secret_removed" in actions
    width = table.c.action.type.length
    assert [action for action in actions if len(action) > width] == []
