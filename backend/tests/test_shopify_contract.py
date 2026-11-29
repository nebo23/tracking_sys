"""Shopify contract, mapping and live adapter cases (specification 021-B1.1, D-118).

Pure cases: the callback and webhook signatures, answer parsing and error mapping, read
positions, the GP-04 transaction mapping and the live adapter over an in-memory transport.
Nothing contacts Shopify; every store, token and amount is synthetic.
"""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest

from app.commerce import shopify_api as api
from app.commerce.mapping import Fact, Parent, decide
from app.connectors.contracts import ErrorKind, ProviderError, WebhookRejected
from app.connectors.shopify import Reply, ShopifyProvider
from app.connectors.synthetic_shopify import capability, orders_page
from app.ledger import EvidenceClass, OperationKind
from tests.shopify_admin import (
    SHOP,
    FakeShopify,
    order,
    orders_reply,
    shop_reply,
    token_reply,
    transaction,
)

SECRET = "synthetic-shopify-secret-0001"
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def signed_query(**values: str) -> list[tuple[str, str]]:
    items = list(values.items())
    message = "&".join(f"{key}={value}" for key, value in sorted(items))
    digest = hmac.new(SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()
    return [*items, ("hmac", digest)]


CALLBACK = {"code": "abc", "host": "aG9zdA", "shop": SHOP, "state": "s1", "timestamp": "1"}


def test_callback_hmac_is_verified_before_anything_else():
    good = signed_query(**CALLBACK)
    api.verify_callback(good, [SECRET], SHOP)
    upper = [(key, value.upper() if key == "hmac" else value) for key, value in good]
    api.verify_callback(upper, [SECRET], SHOP)  # hexadecimal case does not matter
    tampered = [(key, "abd" if key == "code" else value) for key, value in good]
    cases = (
        tampered,
        [item for item in good if item[0] != "hmac"],
        signed_query(**{**CALLBACK, "shop": "other-store.myshopify.com"}),
        [*good, ("state", "again")],
        signed_query(**{**CALLBACK, "shop": "Evil.example.com"}),
    )
    for query in cases:
        with pytest.raises(api.CallbackRejected):
            api.verify_callback(query, [SECRET], SHOP)
    with pytest.raises(api.CallbackRejected):
        api.verify_callback(good, ["another-secret-000000"], SHOP)
    with pytest.raises(api.CallbackRejected):
        api.verify_callback(good, [SECRET], "other-store.myshopify.com")


def test_store_names_follow_the_anchored_pattern():
    assert api.valid_shop("connect-test.myshopify.com")
    for value in (
        "connect-test.myshopify.com.evil.test",
        "-store.myshopify.com",
        "store.myshopify.co",
        "store.myshopify.com/admin",
        "STORE.myshopify.com",
        "x" * 120 + ".myshopify.com",
    ):
        assert not api.valid_shop(value), value


def headers(topic: str, body: bytes, *, secret: str = SECRET, shop: str = SHOP) -> dict[str, str]:
    digest = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()
    return {
        "x-shopify-topic": topic,
        "x-shopify-hmac-sha256": digest,
        "x-shopify-shop-domain": shop,
        "x-shopify-webhook-id": "b54557e4-bdd9-4b37-8a5f-bf7d70bcd043",
    }


def test_webhook_hmac_covers_the_raw_body():
    body = b'{"id":820982911946154508}'
    delivery = api.verify_webhook(headers("orders/updated", body), body, [SECRET])
    assert (delivery.topic, delivery.external_account_id, delivery.orders) == (
        "orders/updated",
        SHOP,
        (),
    )
    assert delivery.event_id == "b54557e4-bdd9-4b37-8a5f-bf7d70bcd043"
    for broken in (
        {**headers("orders/updated", body), "x-shopify-hmac-sha256": "bm90LWEtZGlnZXN0"},
        headers("orders/updated", body, secret="another-secret-000000"),
        {key: value for key, value in headers("orders/updated", body).items() if "hmac" not in key},
        {**headers("orders/updated", body), "x-shopify-hmac-sha256": "%%%"},
    ):
        with pytest.raises(WebhookRejected) as refused:
            api.verify_webhook(broken, body, [SECRET])
        assert refused.value.reason == "signature_invalid"
    with pytest.raises(WebhookRejected):
        api.verify_webhook(headers("orders/updated", body), body + b" ", [SECRET])
    missing = {k: v for k, v in headers("orders/updated", body).items() if k != "x-shopify-topic"}
    with pytest.raises(WebhookRejected) as refused:
        api.verify_webhook(missing, body, [SECRET])
    assert refused.value.reason == "invalid_delivery"


def test_compliance_payloads_yield_only_the_store_orders_and_reference():
    body = json.dumps(
        {
            "shop_id": 954889,
            "shop_domain": SHOP,
            "orders_requested": [299938, 280263],
            "customer": {"id": 191167, "email": "john@example.com", "phone": "555-625-1199"},
            "data_request": {"id": 9999},
        }
    ).encode()
    delivery = api.verify_webhook(headers("customers/data_request", body), body, [SECRET])
    assert delivery.orders == ("gid://shopify/Order/299938", "gid://shopify/Order/280263")
    assert delivery.reference == "gid://shopify/DataRequest/9999"
    assert "john" not in repr(delivery) and "555" not in repr(delivery)
    redact = json.dumps({"shop_id": 1, "shop_domain": SHOP, "orders_to_redact": [5]}).encode()
    assert api.verify_webhook(headers("customers/redact", redact), redact, [SECRET]).orders == (
        "gid://shopify/Order/5",
    )
    elsewhere = json.dumps({"shop_id": 1, "shop_domain": "other.myshopify.com"}).encode()
    with pytest.raises(WebhookRejected):
        api.verify_webhook(headers("shop/redact", elsewhere), elsewhere, [SECRET])


def test_graphql_errors_and_http_statuses_map_to_closed_kinds():
    throttled = {
        "errors": [{"message": "Throttled", "extensions": {"code": "THROTTLED"}}],
        "extensions": {
            "cost": {
                "requestedQueryCost": 811,
                "throttleStatus": {"currentlyAvailable": 11.0, "restoreRate": 100.0},
            }
        },
    }
    error = api.graphql_error(throttled)
    assert error is not None and (error.kind, error.retry_after) == (ErrorKind.RATE_LIMITED, 8)
    denied = {"errors": [{"extensions": {"code": "ACCESS_DENIED"}}]}
    assert api.graphql_error(denied).kind is ErrorKind.FORBIDDEN  # type: ignore[union-attr]
    internal = {"errors": [{"extensions": {"code": "INTERNAL_SERVER_ERROR"}}]}
    assert api.graphql_error(internal).kind is ErrorKind.RETRYABLE  # type: ignore[union-attr]
    assert api.graphql_error({"data": {}}) is None
    expected = {
        401: ErrorKind.UNAUTHORIZED,
        402: ErrorKind.RETRYABLE,
        403: ErrorKind.FORBIDDEN,
        404: ErrorKind.PERMANENT,
        423: ErrorKind.RETRYABLE,
        429: ErrorKind.RATE_LIMITED,
        503: ErrorKind.RETRYABLE,
    }
    for status, kind in expected.items():
        assert api.http_error(status).kind is kind  # type: ignore[union-attr]
    assert api.http_error(402).provider_code == "store_unavailable"  # type: ignore[union-attr]


def test_orders_answers_parse_only_allow_listed_fields():
    reply = orders_reply(
        [order(1, [transaction(11), transaction(12, kind="REFUND", parent=11, amount="20.00")])]
    )
    page = api.parse_orders(reply.body)  # type: ignore[arg-type]
    assert page.shop_id == "1000000001" and not page.has_next
    first, refund = page.orders[0].transactions
    assert (first.kind, first.status, first.amount, first.currency) == (
        "sale",
        "success",
        "100.00",
        "EGP",
    )
    assert refund.parent_ref == "gid://shopify/OrderTransaction/11"
    weird = orders_reply([order(2, [transaction(21, kind="NEWKIND", status="LATER")])])
    (only,) = api.parse_orders(weird.body).orders[0].transactions  # type: ignore[arg-type]
    assert (only.kind, only.status) == ("other", "other")
    broken = orders_reply([{"id": "not-a-gid", "updatedAt": "x", "transactions": []}])
    with pytest.raises(ProviderError) as refused:
        api.parse_orders(broken.body)  # type: ignore[arg-type]
    assert refused.value.provider_code == "invalid_answer"


def test_positions_round_trip_and_refuse_anything_else():
    start = api.first_position(None, None, NOW)
    assert start.since == NOW - timedelta(days=api.CONNECT_DAYS) and start.until == NOW
    moved = api.Position(start.since, start.until, start.anchor, 30, "eyJsYXN0IjoxfQ")
    assert api.decode_position(api.encode_position(moved)) == moved
    for cursor in ("v1|x", "v2|a|b|c|0|-", api.encode_position(moved).replace("|30|", "|x|")):
        with pytest.raises(ProviderError):
            api.decode_position(cursor)


def test_pages_reanchor_before_the_pagination_cap_and_replace_truncated_orders():
    position = api.Position(NOW - timedelta(days=10), NOW, NOW - timedelta(days=10), 23_999, "c")
    many = [transaction(100 + index) for index in range(api.PAGE_TRANSACTIONS)]
    page = api.parse_orders(orders_reply([order(9, many)], more=True).body)  # type: ignore[arg-type]
    full = order(9, many + [transaction(200, kind="REFUND", parent=100, amount="5.00")])
    reread = api.parse_order({"data": {"order": full}})
    result = orders_page(page, position, {"gid://shopify/Order/9": reread})
    assert len(result.records) == api.PAGE_TRANSACTIONS + 1
    following = api.decode_position(result.next_cursor or "")
    assert (following.count, following.after) == (0, None)
    assert following.anchor == page.orders[0].updated_at
    assert result.account_attributes == {"shop_id": "1000000001"}


def fact(**changes) -> Fact:
    values = dict(
        ref="gid://shopify/OrderTransaction/1",
        shop_id="1000000001",
        order_ref="gid://shopify/Order/1",
        order_updated_at=NOW,
        order_test=False,
        kind="sale",
        status="success",
        test=False,
        gateway="shopify_payments",
        manual=False,
        amount="100.00",
        currency="USD",
        parent_ref=None,
        processed_at=NOW,
        truncated=False,
    )
    values.update(changes)
    return Fact(**values)


POSTED_SALE = Parent("sale", "posted", "confirmed_capture")


@pytest.mark.parametrize(
    ("changes", "authority", "parent", "outcome"),
    [
        ({"truncated": True}, "store", None, "transactions_truncated"),
        ({"test": True}, "store", None, "test_mode"),
        ({"order_test": True}, "store", None, "test_mode"),
        ({"status": "pending"}, "store", None, "pending"),
        ({"status": "awaiting_response"}, "store", None, "pending"),
        ({"status": "failure"}, "store", None, "failed"),
        ({"status": "other"}, "store", None, "unsupported"),
        ({"kind": "authorization"}, "store", None, "not_money"),
        ({"kind": "suggested_refund"}, "store", None, "not_money"),
        ({"kind": "other"}, "store", None, "unsupported"),
        ({"gateway": "gift_card"}, "store", None, "stored_value"),
        ({}, "unassigned", None, "held_authority"),
        ({}, None, None, "held_authority"),
        ({}, "other_source", None, "covered_elsewhere"),
        ({"manual": True}, "store", None, "declared"),
        ({}, "store", None, "posted"),
        ({"kind": "capture"}, "store", None, "posted"),
        ({"currency": "EGP", "amount": "1500.50"}, "store", None, "posted"),
        ({"currency": "EUR", "amount": "19.99"}, "store", None, "posted"),
        ({"currency": "BHD", "amount": "12.345"}, "store", None, "posted"),
        ({"currency": "BHD", "amount": "12.3456"}, "store", None, "invalid_amount"),
        ({"amount": "100.001"}, "store", None, "invalid_amount"),
        ({"currency": "XYZ"}, "store", None, "unsupported_currency"),
        ({"amount": "0.00"}, "store", None, "not_money"),
        (
            {"kind": "refund", "parent_ref": "gid://shopify/OrderTransaction/9"},
            "store",
            None,
            "parent_unresolved",
        ),
        (
            {"kind": "refund", "parent_ref": "gid://shopify/OrderTransaction/9"},
            "store",
            Parent("authorization", "not_money", None),
            "parent_unresolved",
        ),
        (
            {"kind": "void", "parent_ref": "gid://shopify/OrderTransaction/9"},
            "store",
            Parent("authorization", "not_money", None),
            "not_money",
        ),
        (
            {"kind": "refund", "parent_ref": "gid://shopify/OrderTransaction/9"},
            "store",
            Parent("sale", "held_authority", None),
            "held_authority",
        ),
        (
            {"kind": "refund", "parent_ref": "gid://shopify/OrderTransaction/9"},
            "other_source",
            Parent("sale", "covered_elsewhere", None),
            "covered_elsewhere",
        ),
        (
            {"kind": "refund", "parent_ref": "gid://shopify/OrderTransaction/9"},
            "store",
            Parent("sale", "pending", None),
            "parent_unresolved",
        ),
    ],
)
def test_mapping_rules(changes, authority, parent, outcome):
    assert decide(fact(**changes), authority, parent).outcome == outcome


def test_postings_carry_their_evidence_terms():
    sale = decide(fact(), "store", None)
    assert (sale.operation, sale.classification, sale.money.minor) == (  # type: ignore[union-attr]
        OperationKind.SALE,
        EvidenceClass.CONFIRMED_CAPTURE,
        10_000,
    )
    cash = decide(fact(manual=True, gateway="Cash on Delivery (COD)"), "store", None)
    assert cash.classification is EvidenceClass.MANUAL_DECLARATION
    parent = "gid://shopify/OrderTransaction/9"
    refund = decide(fact(kind="refund", parent_ref=parent, amount="20.00"), "store", POSTED_SALE)
    assert (refund.operation, refund.classification, refund.parent_operation) == (
        OperationKind.REFUND,
        EvidenceClass.CONFIRMED_ADJUSTMENT,
        parent,
    )
    void = decide(fact(kind="void", parent_ref=parent), "store", POSTED_SALE)
    assert (void.outcome, void.reason) == ("posted", "void")
    change = decide(
        fact(kind="change", parent_ref=parent, amount="5.00"),
        "store",
        Parent("sale", "declared", "manual_declaration"),
    )
    assert (change.classification, change.reason) == (EvidenceClass.MANUAL_DECLARATION, "change")
    three = decide(fact(amount="12.345", currency="BHD"), "store", None)
    assert three.money is not None and three.money.minor == 12_345


def provider(fake: FakeShopify, all_orders: bool = False) -> ShopifyProvider:
    return ShopifyProvider(
        "connectclient0001", SECRET, all_orders=all_orders, transport=fake, clock=lambda: NOW
    )


def test_live_adapter_authorizes_and_exchanges_per_store():
    fake = FakeShopify()
    live = provider(fake)
    url = live.authorization_url(
        state="s",
        code_challenge=None,
        redirect_uri="https://api.test/cb",
        scopes=("read_orders",),
        account=SHOP,
    )
    assert url.startswith(f"https://{SHOP}/admin/oauth/authorize?client_id=connectclient0001")
    assert "grant_options" not in url and "scope=read_orders" in url
    fake.queue(token_reply())
    grant = live.exchange(code="abc", code_verifier=None, redirect_uri="x", account=SHOP)
    request = fake.requests[-1]
    assert request.url == f"https://{SHOP}/admin/oauth/access_token"
    assert request.form()["expiring"] == "1" and request.form()["code"] == "abc"
    assert grant.access_expires_at == NOW + timedelta(hours=1)
    assert grant.refresh_expires_at == NOW + timedelta(days=90)
    assert grant.external_account_id == SHOP and grant.scopes == ("read_orders",)
    fake.queue(token_reply("shpat_synthetic_access_2", "shprt_synthetic_2"))
    rotated = live.refresh("shprt_synthetic_1", SHOP)
    assert rotated.refresh_token == "shprt_synthetic_2"
    assert fake.requests[-1].form()["grant_type"] == "refresh_token"
    assert capability("shopify", api.ADAPTER_VERSION, True).scopes == (
        "read_orders",
        "read_all_orders",
    )
    assert live.capability.scopes == ("read_orders",)
    with pytest.raises(ProviderError):
        live.authorization_url(
            state="s", code_challenge=None, redirect_uri="x", scopes=(), account="evil.test"
        )


def test_live_adapter_reads_with_the_pinned_version_and_rereads_full_orders():
    fake = FakeShopify()
    live = provider(fake)
    many = [transaction(300 + index) for index in range(api.PAGE_TRANSACTIONS)]
    fake.queue(
        orders_reply([order(30, many)]),
        Reply(200, {"data": {"order": order(30, many + [transaction(400)])}}),
    )
    page = live.fetch_page("shpat_token", stream="orders", account=SHOP)
    first, second = fake.requests
    assert first.url == f"https://{SHOP}/admin/api/2026-10/graphql.json"
    assert first.headers["X-Shopify-Access-Token"] == "shpat_token"
    assert "updated_at:>=" in first.graphql()["variables"]["query"]  # type: ignore[index]
    assert second.graphql()["variables"] == {"id": "gid://shopify/Order/30"}
    assert len(page.records) == api.PAGE_TRANSACTIONS + 1
    assert page.covered_from == NOW - timedelta(days=60) and page.complete_through == NOW
    for field in ("customer", "email", "phone", "shippingAddress", "lineItems", "note"):
        assert field not in first.graphql()["query"]  # type: ignore[operator]
    fake.queue(shop_reply())
    snapshot = live.describe_account("shpat_token", SHOP)
    assert (snapshot.account_id, snapshot.kind, snapshot.day_zone) == (
        SHOP,
        "development",
        "Africa/Cairo",
    )
    fake.queue(Reply(402, {}))
    with pytest.raises(ProviderError) as refused:
        live.fetch_page("shpat_token", stream="orders", account=SHOP)
    assert (refused.value.kind, refused.value.provider_code) == (
        ErrorKind.RETRYABLE,
        "store_unavailable",
    )


def test_live_revocation_uninstalls_with_a_fresh_token():
    fake = FakeShopify()
    live = provider(fake)
    fake.queue(
        token_reply("shpat_fresh", "shprt_next"),
        Reply(
            200,
            {"data": {"appUninstall": {"app": {"id": "gid://shopify/App/1"}, "userErrors": []}}},
        ),
    )
    assert live.revoke("shprt_old", "refresh_token", SHOP) == "done"
    assert fake.requests[-1].headers["X-Shopify-Access-Token"] == "shpat_fresh"
    assert "appUninstall" in fake.requests[-1].graphql()["query"]  # type: ignore[operator]
    fake.queue(Reply(400, {"error": "invalid_grant"}))
    assert live.revoke("shprt_gone", "refresh_token", SHOP) == "done"
    fake.queue(Reply(401, {}))
    assert live.revoke("shpat_gone", "access_token", SHOP) == "done"
    fake.queue(Reply(503, {}))
    with pytest.raises(ProviderError):
        live.revoke("shpat_any", "access_token", SHOP)


def test_the_live_adapter_registers_only_when_enabled_and_configured(settings):
    from pydantic import SecretStr, ValidationError

    from app.config import Settings
    from app.services.connectors import build_providers

    base = {"database_password": "synthetic", "_env_file": None}
    with pytest.raises(ValidationError):
        Settings(**base, connector_shopify_enabled=True)
    with pytest.raises(ValidationError):
        Settings(
            **base,
            connector_shopify_enabled=True,
            shopify_client_id="client id",
            shopify_client_secret=SecretStr("short"),
        )
    assert "shopify" not in build_providers(settings)
    enabled = settings.model_copy(
        update={
            "connector_shopify_enabled": True,
            "shopify_client_id": "connectclient0001",
            "shopify_client_secret": SecretStr(SECRET),
        }
    )
    live = build_providers(enabled, today=NOW.date())["shopify"]
    assert live.capability.scopes == ("read_orders",)
    assert live.capability.history_limited(("read_orders",))
    assert live.capability.history_limit("orders", ("read_orders",)) == 60
    approved = enabled.model_copy(update={"shopify_all_orders_approved": True})
    full = build_providers(approved, today=NOW.date())["shopify"]
    assert full.capability.scopes == ("read_orders", "read_all_orders")
    assert full.capability.history_limit("orders", full.capability.scopes) == 730
    # The rules are reviewed before the pinned 2026-10 version's end of support.
    assert "shopify" not in build_providers(enabled, today=datetime(2027, 10, 1).date())


def test_a_window_that_cannot_move_past_the_pagination_cap_fails_instead_of_looping():
    # Shopify orders by updatedAt with one-second precision: if 24,000 orders share the anchor's
    # instant, re-anchoring cannot progress, so the read fails as permanent and is reported.
    anchor = datetime(2026, 11, 20, 11, 0, tzinfo=UTC)
    position = api.Position(anchor - timedelta(days=1), NOW, anchor, 23_999, "c")
    page = api.parse_orders(orders_reply([order(9, [transaction(100)])], more=True).body)  # type: ignore[arg-type]
    assert page.orders[0].updated_at == anchor
    with pytest.raises(ProviderError) as refused:
        orders_page(page, position, {})
    assert (refused.value.kind, refused.value.provider_code) == (
        ErrorKind.PERMANENT,
        "window_too_large",
    )
