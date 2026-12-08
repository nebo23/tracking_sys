"""WooCommerce stores end to end on disposable PostgreSQL (specification 021-B1.2, D-127 WB-1,
D-141 (3)).

Synthetic fixture: agency A connects the store https://shop.example.test/store to client A1
through the WooCommerce-shaped twin, which keeps its stores, keys, orders and refunds in a SQLite
file shared with the API. The store's server posts its key to the key route from a client
without a session; the browser returns to the callback. A Shopify store (the B1.1 twin) and
Paymob sources (the 015 synthetic signed callbacks) share the client where a case needs them.
Nothing contacts WooCommerce, Shopify or Paymob, and every identity, store, key and amount is
synthetic.
"""

import base64
import hashlib
import hmac
import json
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import BACKEND_ROOT
from app.connectors.synthetic_shopify import SyntheticShopifyProvider
from app.connectors.synthetic_woocommerce import SyntheticWooCommerceProvider
from app.models import (
    AuditEvent,
    CommerceGateway,
    CommerceTransaction,
    ConnectorConnection,
    ConnectorOAuthTransaction,
    ConnectorSyncRun,
    ConnectorTokenSecret,
    LedgerProjectionState,
    RevenueEvidence,
)
from app.security import digest, now_utc
from app.services.connectors import process_connectors
from tests.paymob_callbacks import LIVE_INTEGRATION, TEST_SECRET, sale, signed

pytestmark = pytest.mark.integration

STORE = "https://shop.example.test/store"
OTHER_STORE = "https://other.example.test"
STORE_KEY = "shop.example.test/store"
SHOP = "connect-test.myshopify.com"
KEYS_PATH = "/connectors/woocommerce/keys"


@pytest.fixture
def lab(authenticated_world, api, tmp_path):
    w = authenticated_world
    state = tmp_path / "synthetic-provider.sqlite3"
    config = api.config.model_copy(
        update={"connector_synthetic_state": state, "payments_paymob_enabled": True}
    )
    store = SyntheticWooCommerceProvider(
        state.with_name(state.stem + "-woocommerce" + state.suffix)
    )
    store.define_store(STORE, name="Connect Test Woo")
    store.define_store(OTHER_STORE, name="Other Woo")
    shopify = SyntheticShopifyProvider(state.with_name(state.stem + "-shopify" + state.suffix))
    shopify.define_shop(SHOP, shop_id="1000000001", name="Connect Test Store")
    # The store's own server: no session, no Origin.
    server = api.new_client(config)
    server.headers.pop("Origin", None)
    clients: dict[str, object] = {}

    def browser(name, settings=None):
        key = f"{name}:{id(settings)}"
        if key not in clients:
            client = api.new_client(settings or config)
            api.login(client, f"{name}@example.test")
            clients[key] = client
        return clients[key]

    def start(name, agency, client_id, account=STORE, provider="synthetic_woocommerce"):
        response = browser(name).post(
            f"/agencies/{agency}/clients/{client_id}/connections",
            json={"provider": provider, "account": account},
        )
        assert response.status_code == 200, response.text
        return response.json()["authorization_url"]

    def deliver(approval=None, body=None):
        if approval is not None:
            assert urlsplit(approval.callback_url).path == KEYS_PATH
        return server.post(
            KEYS_PATH,
            content=body if body is not None else approval.body,
            headers={"Content-Type": "application/json"},
        )

    def callback(name, items):
        response = browser(name).get(
            "/connectors/oauth/callback", params=items, follow_redirects=False
        )
        assert response.status_code == 303
        location = response.headers["location"]
        return {key: value[0] for key, value in parse_qs(urlsplit(location).query).items()}

    def back(name, return_url):
        return callback(name, {k: v[0] for k, v in parse_qs(urlsplit(return_url).query).items()})

    def connect(name, agency, client_id, account=STORE):
        approval = store.approve(start(name, agency, client_id, account))
        delivered = deliver(approval)
        assert delivered.status_code == 200 and delivered.json() == {"result": "accepted"}
        result = back(name, approval.return_url)
        assert result.get("result") == "connected", result
        return UUID(result["connection_id"])

    def connect_shopify(name="owner_a"):
        url = start(name, w.a, w.a1, SHOP, "synthetic_shopify")
        result = callback(name, shopify.approve(url))
        assert result.get("result") == "connected", result
        return UUID(result["connection_id"])

    def worker(schedule=False):
        return process_connectors(
            w.db.runtime,
            config,
            {"synthetic_woocommerce": store, "synthetic_shopify": shopify},
            schedule=schedule,
        )

    def drain():
        results = []
        for _ in range(12):
            result = worker()
            results.append(result)
            if not result["sync"] and not result["teardown"]:
                return results
        raise AssertionError(results)

    def base(connection_id, agency=None, client_id=None):
        return f"/agencies/{agency or w.a}/clients/{client_id or w.a1}/connections/{connection_id}"

    def sync(connection_id):
        assert browser("owner_a").post(base(connection_id) + "/sync").status_code == 202
        return drain()

    def summary(connection_id, name="owner_a", agency=None, client_id=None):
        return browser(name).get(base(connection_id, agency, client_id) + "/commerce")

    def gateway(connection_id, name, authority, user="owner_a", **extra):
        return browser(user).put(
            base(connection_id) + "/commerce/gateways",
            json={"gateway": name, "authority": authority, **extra},
        )

    def rows(connection_id):
        with Session(w.db.migration) as session:
            return {
                row.transaction_ref.removeprefix("woocommerce:"): row
                for row in session.scalars(
                    select(CommerceTransaction).where(
                        CommerceTransaction.connection_id == connection_id
                    )
                )
            }

    def facts(connection_id):
        return {ref: row.outcome for ref, row in rows(connection_id).items()}

    def deleted(connection_id):
        return {ref for ref, row in rows(connection_id).items() if row.source_deleted_at}

    def evidence(intake=None):
        with Session(w.db.migration) as session:
            query = select(RevenueEvidence).where(RevenueEvidence.client_id == w.a1)
            if intake is not None:
                query = query.where(RevenueEvidence.intake == intake)
            return list(session.scalars(query.order_by(RevenueEvidence.sequence)))

    def revenue():
        response = browser("owner_a").get(f"/agencies/{w.a}/clients/{w.a1}/revenue")
        assert response.status_code == 200, response.text
        return response.json()

    def verified(report, currency):
        for item in report["verified"]["totals"]:
            if item["currency"] == currency:
                return item
        return None

    def request_row(url):
        state_value = parse_qs(urlsplit(url).query)["user_id"][0]
        with Session(w.db.migration) as session:
            return session.scalar(
                select(ConnectorOAuthTransaction).where(
                    ConnectorOAuthTransaction.state_digest == digest(state_value)
                )
            )

    def order(number, *, minutes_ago=60, paid=True, **values):
        moment = now_utc() - timedelta(minutes=minutes_ago)
        values.setdefault("status", "processing")
        values.setdefault("total", "100.00")
        return store.add_order(
            STORE, number, modified_at=moment, paid_at=moment if paid else None, **values
        )

    def secret(connection_id, user="owner_a"):
        return browser(user).put(base(connection_id) + "/woocommerce/webhook-secret")

    def webhook(connection_id, body, key, topic="order.updated", headers=None):
        sent = store.webhook_headers(topic, body, key, STORE) if headers is None else headers
        return server.post(
            f"/connectors/webhooks/woocommerce/{connection_id}",
            content=body,
            headers={**sent, "Content-Type": "application/json"},
        )

    def queued(connection_id):
        with Session(w.db.migration) as session:
            return session.scalar(
                select(func.count())
                .select_from(ConnectorSyncRun)
                .where(
                    ConnectorSyncRun.connection_id == connection_id,
                    ConnectorSyncRun.status.in_(("queued", "running")),
                )
            )

    def paymob_source(**extra):
        return browser("owner_a").post(
            f"/agencies/{w.a}/clients/{w.a1}/payment-sources",
            json={
                "provider": "paymob",
                "region": "egypt",
                "name": "Synthetic Paymob",
                "hmac_secret": TEST_SECRET,
                "live_integration_ids": [LIVE_INTEGRATION],
                **extra,
            },
        )

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        store=store,
        shopify=shopify,
        server=server,
        browser=browser,
        start=start,
        deliver=deliver,
        callback=callback,
        back=back,
        connect=connect,
        connect_shopify=connect_shopify,
        worker=worker,
        drain=drain,
        base=base,
        sync=sync,
        summary=summary,
        gateway=gateway,
        rows=rows,
        facts=facts,
        deleted=deleted,
        evidence=evidence,
        revenue=revenue,
        verified=verified,
        request_row=request_row,
        order=order,
        secret=secret,
        webhook=webhook,
        queued=queued,
        paymob_source=paymob_source,
    )


def key_body(state_value: str, **changes: object) -> bytes:
    return json.dumps(
        {
            "key_id": 3,
            "user_id": state_value,
            "consumer_key": "ck_" + "1" * 40,
            "consumer_secret": "cs_" + "2" * 40,
            "key_permissions": "read",
            **changes,
        }
    ).encode()


def held(row) -> bool:
    values = (
        row.held_kek_id,
        row.held_wrap_nonce,
        row.held_wrapped_dek,
        row.held_nonce,
        row.held_ciphertext,
    )
    assert all(value is None for value in values) or all(value is not None for value in values)
    return row.held_kek_id is not None


def test_store_sales_post_once_through_the_ledger(lab):
    w = lab.w
    lab.order(11, gateway="stripe")
    lab.store.add_refund(
        STORE, 11, 1101, amount="20.00", created_at=now_utc() - timedelta(minutes=50)
    )
    lab.order(12, gateway="bacs", total="50.00")
    lab.order(13, gateway="cod", status="completed", total="70.00")
    lab.order(14, gateway="cod", total="30.00")  # processing with a payment time (D-141 (3))
    lab.order(15, gateway="stripe", status="pending", paid=False)
    lab.order(16, gateway="stripe", status="failed", paid=False)
    lab.order(17, gateway="stripe", status="refunded")
    lab.store.add_refund(
        STORE, 17, 1701, amount="100.00", created_at=now_utc() - timedelta(minutes=40)
    )
    lab.order(18, gateway=None)
    lab.order(19, gateway="stripe", total="1000.00", currency="JPY")
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert lab.facts(connection) == {
        "order:11": "held_authority",
        "refund:1101": "held_authority",
        "order:12": "held_authority",
        "order:13": "held_authority",
        "order:14": "pending",
        "order:15": "pending",
        "order:16": "failed",
        "order:17": "unsupported",
        "refund:1701": "parent_unresolved",
        "order:18": "unsupported",
        "order:19": "held_authority",
    }
    assert lab.evidence() == []
    for name in ("stripe", "bacs", "cod"):
        response = lab.gateway(connection, name, "store")
        assert response.status_code == 200, response.text
    lab.drain()
    outcomes = lab.facts(connection)
    assert {ref: outcomes[ref] for ref in ("order:11", "refund:1101", "order:12", "order:13")} == {
        "order:11": "posted",
        "refund:1101": "posted",
        "order:12": "declared",
        "order:13": "posted",
    }
    assert (outcomes["order:14"], outcomes["order:19"]) == ("pending", "posted")
    rows = lab.evidence()
    assert {(row.kind, row.classification, row.amount_minor, row.currency) for row in rows} == {
        ("sale", "confirmed_capture", 10_000, "EGP"),
        ("refund", "confirmed_adjustment", 2_000, "EGP"),
        ("sale", "manual_declaration", 5_000, "EGP"),
        ("sale", "confirmed_capture", 7_000, "EGP"),
        ("sale", "confirmed_capture", 1_000, "JPY"),
    }
    assert {(row.intake, row.source_account_id) for row in rows} == {
        ("woocommerce", f"woocommerce:{STORE_KEY}")
    }
    report = lab.revenue()
    egp = lab.verified(report, "EGP")
    assert (egp["captured"], egp["refunded"], egp["net"]) == ("170.00", "20.00", "150.00")
    assert lab.verified(report, "JPY")["captured"] == "1000"
    assert report["declared"]["totals"][0]["sales"] == "50.00"
    shown = lab.summary(connection).json()
    assert (shown["deleted_at_source"], shown["webhook"]) == (0, {"secret_set": False})
    # Cash on delivery posts once, as a confirmed capture, when completed (D-141 (3)).
    lab.store.update_order(
        STORE, 14, status="completed", modified_at=now_utc() - timedelta(seconds=5)
    )
    # A later status of a posted sale changes nothing by itself.
    lab.store.update_order(
        STORE, 11, status="cancelled", modified_at=now_utc() - timedelta(seconds=5)
    )
    lab.sync(connection)
    assert lab.facts(connection)["order:14"] == "posted"
    assert lab.facts(connection)["order:11"] == "posted"
    after = lab.evidence()
    assert len(after) == len(rows) + 1
    assert (after[-1].classification, after[-1].amount_minor) == ("confirmed_capture", 3_000)
    # A second complete read stores nothing twice.
    lab.sync(connection)
    assert len(lab.evidence()) == len(after)
    # Reads are anchored on the modified time, never by page number.
    orders = [query for resource, query in lab.store.rest_reads() if resource == "orders"]
    listed = [query for query in orders if "orderby" in query]
    assert listed and all(
        (query["orderby"], query["order"], query["dates_are_gmt"]) == ("modified", "asc", "true")
        and "page" not in query
        and "modified_after" in query
        for query in listed
    )
    assert {query["status"] for query in listed} == {"any", "trash"}


def test_the_key_route_holds_one_read_key_per_request(lab):
    w = lab.w
    url = lab.start("owner_a", w.a, w.a1, "https://Shop.Example.TEST/store/")
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert parts.path.endswith(f"/{STORE_KEY}/wc-auth/v1/authorize")
    assert {name: values[0] for name, values in query.items()} == {
        "app_name": "Connect",
        "scope": "read",
        "user_id": query["user_id"][0],
        "return_url": lab.config.connector_redirect_uri,
        "callback_url": "http://127.0.0.1:8000" + KEYS_PATH,
    }
    assert lab.request_row(url).requested_account == STORE
    state_value = query["user_id"][0]
    refusals = (
        lab.store.approve(url, permissions="read_write").body,
        lab.store.approve(url, permissions="write").body,
        key_body(state_value, consumer_key="ck_short"),
        key_body(state_value, consumer_secret="not-a-secret-0000000000000"),
        key_body("unknown-state-000000000000000000000001"),
        b"not json",
        b"{}",
    )
    for body in refusals:
        refused = lab.deliver(body=body)
        assert (refused.status_code, refused.json()) == (400, {"error": "invalid_key"})
    assert not held(lab.request_row(url))
    approval = lab.store.approve(url)
    accepted = lab.deliver(approval)
    assert (accepted.status_code, accepted.json()) == (200, {"result": "accepted"})
    assert held(lab.request_row(url))
    # One key per request: the same body again, or a second key, is refused.
    assert lab.deliver(approval).status_code == 400
    assert lab.deliver(lab.store.approve(url)).status_code == 400
    # Another provider's request never holds a key, and the key route does not consume it. (It
    # starts in another browser: a browser's binding cookie names its latest request.)
    shop_url = lab.start("admin", w.a, w.a1, SHOP, "synthetic_shopify")
    shop_state = parse_qs(urlsplit(shop_url).query)["state"][0]
    assert lab.deliver(body=key_body(shop_state)).status_code == 400
    assert lab.callback("admin", lab.shopify.approve(shop_url)).get("result") == "connected"
    # The browser returns: the held key becomes the connection's access token.
    result = lab.back("owner_a", approval.return_url)
    assert result.get("result") == "connected", result
    connection = UUID(result["connection_id"])
    row = lab.request_row(url)
    assert row.consumed_at is not None and not held(row)
    with Session(lab.w.db.migration) as session:
        stored = session.get(ConnectorConnection, connection)
        assert (stored.provider, stored.external_account_id) == ("synthetic_woocommerce", STORE)
        tokens = session.scalars(
            select(ConnectorTokenSecret.kind).where(
                ConnectorTokenSecret.connection_id == connection,
                ConnectorTokenSecret.status == "active",
            )
        ).all()
        assert tokens == ["access_token"]
    assert ("orders", {"per_page": "1"}) in lab.store.rest_reads()
    # A key delivered after the request was used is refused.
    assert lab.deliver(lab.store.approve(url)).status_code == 400
    # An expired request takes no key.
    later = lab.start("owner_a", w.a, w.a2)
    with Session(lab.w.db.migration) as session, session.begin():
        session.execute(
            text(
                "UPDATE connector_oauth_transactions SET expires_at = now() - interval '1 second' "
                "WHERE state_digest = :d"
            ),
            {"d": digest(parse_qs(urlsplit(later).query)["user_id"][0])},
        )
    assert lab.deliver(lab.store.approve(later)).status_code == 400
    assert not held(lab.request_row(later))


def test_a_refused_unbound_or_keyless_return_destroys_the_request(lab):
    w = lab.w
    # Another session returns with the delivered key: the request is used up and the key is
    # destroyed before the callback answers.
    url = lab.start("owner_a", w.a, w.a1)
    approval = lab.store.approve(url)
    assert lab.deliver(approval).status_code == 200
    assert lab.back("admin", approval.return_url) == {"error": "connection_failed"}
    row = lab.request_row(url)
    assert row.consumed_at is not None and not held(row)
    assert lab.back("owner_a", approval.return_url) == {"error": "connection_failed"}
    # The store's owner refuses: no key, the request is cancelled.
    refused_url = lab.start("owner_a", w.a, w.a1)
    refusal = lab.store.approve(refused_url, approved=False)
    assert refusal.body is None
    assert lab.back("owner_a", refusal.return_url) == {"error": "connection_cancelled"}
    assert lab.request_row(refused_url).consumed_at is not None
    # The browser returns before any key arrived: the request fails, and a late key is refused.
    keyless_url = lab.start("owner_a", w.a, w.a1)
    keyless = lab.store.approve(keyless_url)
    assert lab.back("owner_a", keyless.return_url) == {"error": "connection_failed"}
    assert lab.request_row(keyless_url).consumed_at is not None
    assert lab.deliver(keyless).status_code == 400
    # The browser never returns: the worker destroys the held key once the request expires.
    lost_url = lab.start("owner_a", w.a, w.a1)
    assert lab.deliver(lab.store.approve(lost_url)).status_code == 200
    assert "held_keys" not in lab.worker()
    assert held(lab.request_row(lost_url))
    with Session(lab.w.db.migration) as session, session.begin():
        session.execute(
            text(
                "UPDATE connector_oauth_transactions SET expires_at = now() - interval '1 second' "
                "WHERE state_digest = :d"
            ),
            {"d": digest(parse_qs(urlsplit(lost_url).query)["user_id"][0])},
        )
    assert lab.worker()["held_keys"] == {"expired": 1}
    assert not held(lab.request_row(lost_url))
    with Session(lab.w.db.migration) as session:
        assert session.scalar(select(func.count()).select_from(ConnectorConnection)) == 0


def test_the_return_shape_must_match_the_request(lab):
    w = lab.w
    # A key request through code and state fails and is used up.
    url = lab.start("owner_a", w.a, w.a1)
    approval = lab.store.approve(url)
    assert lab.deliver(approval).status_code == 200
    state_value = parse_qs(urlsplit(url).query)["user_id"][0]
    assert lab.callback("owner_a", {"code": "x", "state": state_value}) == {
        "error": "connection_failed"
    }
    row = lab.request_row(url)
    assert row.consumed_at is not None and not held(row)
    # Mixed or malformed delivery returns fail without completing anything.
    for items in (
        {"success": "1"},
        {"success": "2", "user_id": state_value},
        {"success": "1", "user_id": state_value, "code": "x"},
        {"success": "1", "user_id": state_value, "state": state_value},
    ):
        assert lab.callback("owner_a", items) == {"error": "connection_failed"}
    # A code request returned in the key shape is refused and not used up.
    shop_url = lab.start("owner_a", w.a, w.a1, SHOP, "synthetic_shopify")
    shop_state = parse_qs(urlsplit(shop_url).query)["state"][0]
    assert lab.callback("owner_a", {"success": "1", "user_id": shop_state}) == {
        "error": "connection_failed"
    }
    with Session(w.db.migration) as session:
        shop_request = session.scalar(
            select(ConnectorOAuthTransaction).where(
                ConnectorOAuthTransaction.state_digest == digest(shop_state)
            )
        )
        assert shop_request.provider == "synthetic_shopify"
        assert shop_request.consumed_at is None


def test_store_deletions_are_marked_and_never_post(lab):
    w = lab.w
    lab.order(31, gateway="stripe", total="80.00", minutes_ago=90)
    lab.store.add_refund(
        STORE, 31, 3101, amount="10.00", created_at=now_utc() - timedelta(minutes=80)
    )
    # A second refund of the same order, which the store keeps: only the deleted one is marked.
    lab.store.add_refund(
        STORE, 31, 3102, amount="5.00", created_at=now_utc() - timedelta(minutes=75)
    )
    lab.order(33, gateway="stripe", total="60.00", minutes_ago=90)
    lab.order(32, gateway="paypal", total="40.00", minutes_ago=90)
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert lab.gateway(connection, "stripe", "store").status_code == 200
    lab.drain()
    assert lab.facts(connection) == {
        "order:31": "posted",
        "refund:3101": "posted",
        "refund:3102": "posted",
        "order:33": "posted",
        "order:32": "held_authority",
    }
    before = [(row.kind, row.amount_minor) for row in lab.evidence()]
    with Session(w.db.migration) as session:
        generation = session.get(LedgerProjectionState, w.a1).generation
    # A refund deleted in the store (its order stays) and an order sent to the trash, after
    # Connect posted them.
    lab.store.delete_refund(STORE, 3101, modified_at=now_utc() - timedelta(seconds=30))
    lab.store.trash_order(STORE, 33, modified_at=now_utc() - timedelta(seconds=20))
    # A held order sent to the trash before its gateway had authority.
    lab.store.trash_order(STORE, 32, modified_at=now_utc() - timedelta(seconds=20))
    lab.sync(connection)
    assert lab.deleted(connection) == {"refund:3101", "order:33", "order:32"}
    assert [(row.kind, row.amount_minor) for row in lab.evidence()] == before
    with Session(w.db.migration) as session:
        assert session.get(LedgerProjectionState, w.a1).generation == generation
    assert lab.summary(connection).json()["deleted_at_source"] == 3
    # Giving the trashed order's gateway authority posts nothing.
    assert lab.gateway(connection, "paypal", "store").status_code == 200
    lab.drain()
    assert lab.facts(connection)["order:32"] == "held_authority"
    assert len(lab.evidence()) == len(before)
    # Restored from the trash, it is read again, its mark is cleared and it posts.
    lab.store.trash_order(STORE, 32, trashed=False, modified_at=now_utc() - timedelta(seconds=5))
    lab.sync(connection)
    assert lab.deleted(connection) == {"refund:3101", "order:33"}
    assert lab.facts(connection)["order:32"] == "posted"
    assert lab.summary(connection).json()["deleted_at_source"] == 2
    assert len(lab.evidence()) == len(before) + 1


def test_webhooks_bring_a_read_forward_under_the_connection_secret(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    body = json.dumps({"id": 11, "status": "processing"}).encode()
    # No secret yet: every signed delivery is refused.
    assert (
        lab.webhook(connection, body, "no-secret-yet-000000000000000000000001").status_code == 401
    )
    issued = lab.secret(connection)
    assert issued.status_code == 200, issued.text
    shown = issued.json()
    key = shown["secret"]
    assert len(key) == 40 and key.isalnum()
    assert shown["delivery_url"] == (
        f"http://127.0.0.1:8000/connectors/webhooks/woocommerce/{connection}"
    )
    assert shown["topics"] == ["order.created", "order.deleted", "order.restored", "order.updated"]
    assert lab.summary(connection).json()["webhook"] == {"secret_set": True}
    assert lab.queued(connection) == 0
    accepted = lab.webhook(connection, body, key)
    assert (accepted.status_code, accepted.json()) == (200, {"result": "accepted"})
    assert lab.webhook(connection, body, key, topic="order.deleted").json() == {
        "result": "accepted"
    }
    assert lab.queued(connection) == 1  # an open run absorbs the second delivery
    assert lab.webhook(connection, body, key, topic="product.updated").json() == {
        "result": "ignored"
    }
    headers = lab.store.webhook_headers("order.updated", body, key, STORE)
    sha1 = dict(headers)
    sha1["X-WC-Webhook-Signature"] = base64.b64encode(
        hmac.new(key.encode(), body, hashlib.sha1).digest()
    ).decode()
    missing = {name: value for name, value in headers.items() if "Signature" not in name}
    for case in (
        lab.webhook(connection, body + b" ", key, headers=headers),
        lab.webhook(connection, body, key + "x"),
        lab.webhook(connection, body, key, headers=sha1),
        lab.webhook(connection, body, key, headers=missing),
        lab.webhook(uuid4(), body, key),
    ):
        assert (case.status_code, case.json()) == (401, {"error": "signature_invalid"})
    ping = lab.server.post(
        f"/connectors/webhooks/woocommerce/{connection}",
        content=b"webhook_id=17",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert (ping.status_code, ping.json()) == (200, {"result": "ping"})
    large = lab.webhook(connection, b"{" + b" " * 530_000 + b"}", key)
    assert large.status_code == 413
    # The generic provider route refuses WooCommerce deliveries.
    generic = lab.server.post(
        "/connectors/webhooks/synthetic_woocommerce",
        content=body,
        headers={**headers, "Content-Type": "application/json"},
    )
    assert generic.status_code == 404
    # A replaced secret takes effect at once.
    replaced = lab.secret(connection).json()["secret"]
    assert replaced != key
    assert lab.webhook(connection, body, key).status_code == 401
    assert lab.webhook(connection, body, replaced).status_code == 200
    # Removing it turns the webhook off; the hourly reads continue.
    assert (
        lab.browser("owner_a")
        .delete(lab.base(connection) + "/woocommerce/webhook-secret")
        .status_code
        == 204
    )
    assert (
        lab.browser("owner_a")
        .delete(lab.base(connection) + "/woocommerce/webhook-secret")
        .status_code
        == 204
    )
    assert lab.webhook(connection, body, replaced).status_code == 401
    assert lab.summary(connection).json()["webhook"] == {"secret_set": False}
    with Session(w.db.migration) as session:
        actions = sorted(
            session.scalars(
                select(AuditEvent.action).where(AuditEvent.action.like("connector.webhook_secret%"))
            )
        )
        assert actions == [
            "connector.webhook_secret_issued",
            "connector.webhook_secret_issued",
            "connector.webhook_secret_removed",
        ]
        stored = session.scalars(
            select(ConnectorTokenSecret.ciphertext).where(
                ConnectorTokenSecret.connection_id == connection,
                ConnectorTokenSecret.kind == "webhook_signing",
            )
        ).all()
        assert all(key.encode() not in (value or b"") for value in stored)
    # Only Owners and Admins of the client's agency manage the secret.
    assert lab.secret(connection, "analyst").status_code in (403, 404)
    assert lab.secret(connection, "viewer").status_code in (403, 404)
    assert lab.secret(connection, "owner_b").status_code in (403, 404)
    assert lab.secret(connection, "admin").status_code == 200


def test_a_revoked_key_needs_a_reconnect_that_destroys_the_webhook_secret(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    key = lab.secret(connection).json()["secret"]
    lab.store.revoke_keys(STORE)
    lab.sync(connection)
    with Session(w.db.migration) as session:
        row = session.get(ConnectorConnection, connection)
        assert row.status == "reconnect_required"
    # The webhook cannot be managed until the store is reconnected.
    assert lab.secret(connection).status_code == 409
    url = lab.browser("owner_a").post(lab.base(connection) + "/reconnect").json()
    approval = lab.store.approve(url["authorization_url"])
    assert lab.deliver(approval).status_code == 200
    result = lab.back("owner_a", approval.return_url)
    assert result.get("result") == "reconnected", result
    assert lab.summary(connection).json()["webhook"] == {"secret_set": False}
    body = b'{"id":1}'
    assert lab.webhook(connection, body, key).status_code == 401
    lab.sync(connection)
    with Session(w.db.migration) as session:
        assert session.get(ConnectorConnection, connection).status == "active"


def test_one_store_binds_to_one_active_connection(lab):
    w = lab.w
    lab.connect("owner_a", w.a, w.a1)
    url = lab.start("owner_b", w.b, w.b1, "https://SHOP.example.test/store")
    approval = lab.store.approve(url)
    assert lab.deliver(approval).status_code == 200
    assert lab.back("owner_b", approval.return_url) == {"error": "account_already_connected"}
    assert not held(lab.request_row(url))
    with Session(w.db.migration) as session:
        live = session.scalar(
            select(func.count())
            .select_from(ConnectorConnection)
            .where(ConnectorConnection.external_account_id == STORE)
        )
    assert live == 1
    # Another address is another store.
    assert lab.connect("owner_b", w.b, w.b1, OTHER_STORE)


def test_overlap_needs_confirmation_in_both_orders(lab):
    w = lab.w
    lab.order(21, gateway="stripe")
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    created = lab.paymob_source()
    assert created.status_code == 201, created.text
    refused = lab.gateway(connection, "stripe", "store")
    assert (refused.status_code, refused.json()) == (
        409,
        {"error": "overlap_confirmation_required"},
    )
    confirmed = lab.gateway(connection, "stripe", "store", confirm_no_overlap=True)
    assert confirmed.status_code == 200 and confirmed.json()["overlap_confirmed_at"] is not None
    again = lab.paymob_source()
    assert (again.status_code, again.json()) == (409, {"error": "overlap_confirmation_required"})
    assert lab.paymob_source(confirm_no_overlap=True).status_code == 201


def test_disconnect_erases_only_the_store_and_rebuilds_the_ledger(lab):
    w = lab.w
    created = lab.paymob_source()
    assert created.status_code == 201
    payment_body, query = signed(sale(), TEST_SECRET, "TRANSACTION")
    assert (
        lab.server.post(
            created.json()["callback_path"],
            content=payment_body,
            params=query,
            headers={"Content-Type": "application/json"},
        ).status_code
        == 200
    )
    lab.order(41, gateway="stripe", total="70.00")
    moment = now_utc() - timedelta(hours=1)
    ref = lab.shopify.add_order(SHOP, "61", updated_at=moment)
    lab.shopify.add_transaction(ref, "6100", amount="25.00", processed_at=moment)
    woo = lab.connect("owner_a", w.a, w.a1)
    shop = lab.connect_shopify()
    lab.drain()
    assert lab.gateway(woo, "stripe", "store", confirm_no_overlap=True).status_code == 200
    shopify_gateway = lab.browser("owner_a").put(
        lab.base(shop) + "/commerce/gateways",
        json={"gateway": "shopify_payments", "authority": "store", "confirm_no_overlap": True},
    )
    assert shopify_gateway.status_code == 200, shopify_gateway.text
    lab.drain()
    assert sorted(row.intake for row in lab.evidence()) == ["paymob", "shopify", "woocommerce"]
    key = lab.secret(woo).json()["secret"]
    with Session(w.db.migration) as session:
        generation = session.get(LedgerProjectionState, w.a1).generation
    response = lab.browser("owner_a").post(lab.base(woo) + "/disconnect")
    assert response.status_code == 202, response.text
    lab.drain()
    assert sorted(row.intake for row in lab.evidence()) == ["paymob", "shopify"]
    assert lab.facts(woo) == {}
    assert lab.facts(shop) != {}
    with Session(w.db.migration) as session:
        gateways = session.scalars(select(CommerceGateway.connection_id).distinct()).all()
        assert gateways == [shop]
        assert session.get(LedgerProjectionState, w.a1).generation == generation + 1
        row = session.get(ConnectorConnection, woo)
        # With the read scope Connect cannot delete its key: the person revokes it.
        assert (row.status, row.revocation_status) == ("disconnected", "unsupported")
        secrets_left = session.scalar(
            select(func.count())
            .select_from(ConnectorTokenSecret)
            .where(
                ConnectorTokenSecret.connection_id == woo,
                ConnectorTokenSecret.status != "destroyed",
            )
        )
        assert secrets_left == 0
    assert lab.store.live_keys(STORE) == 1
    assert lab.webhook(woo, b'{"id":41}', key).status_code == 401
    report = lab.revenue()
    assert lab.verified(report, "USD")["captured"] == "25.00"
    assert lab.verified(report, "EGP")["captured"] == "1000.00"


def test_store_reads_and_choices_respect_roles_and_tenants(lab):
    w = lab.w
    lab.order(51, gateway="stripe")
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert lab.summary(connection).status_code == 200
    assert lab.summary(connection, "admin").status_code == 200
    assert lab.summary(connection, "analyst").status_code in (403, 404)
    assert lab.summary(connection, "viewer").status_code in (403, 404)
    assert lab.summary(connection, "owner_b", w.b, w.b1).status_code in (403, 404)
    assert lab.summary(connection, "owner_a", w.a, w.a2).status_code in (403, 404)
    assert lab.gateway(connection, "stripe", "store", user="analyst").status_code in (403, 404)
    assert lab.gateway(connection, "stripe", "store", user="owner_b").status_code in (403, 404)
    other = lab.browser("owner_b").put(
        lab.base(connection, w.b, w.b1) + "/woocommerce/webhook-secret"
    )
    assert other.status_code in (403, 404)
    # The analyst may not start a store connection.
    refused = lab.browser("analyst").post(
        f"/agencies/{w.a}/clients/{w.a1}/connections",
        json={"provider": "synthetic_woocommerce", "account": STORE},
    )
    assert refused.status_code in (403, 404)
    for account, error in (
        ("http://shop.example.test", "validation_failed"),
        ("https://10.0.0.8", "invalid_account"),
        ("https://localhost/shop", "invalid_account"),
        ("https://shop.example.test/../x", "invalid_account"),
        ("https://shop.example.test:8443", "invalid_account"),
    ):
        invalid = lab.browser("owner_a").post(
            f"/agencies/{w.a}/clients/{w.a1}/connections",
            json={"provider": "synthetic_woocommerce", "account": account},
        )
        assert (invalid.status_code, invalid.json()) == (422, {"error": error}), account


def test_the_store_routes_answer_404_while_woocommerce_is_off(lab):
    off = lab.config.model_copy(update={"connector_synthetic_state": None})
    client = lab.api.new_client(off)
    key = client.post(
        KEYS_PATH, content=key_body("x" * 43), headers={"Content-Type": "application/json"}
    )
    assert (key.status_code, key.json()) == (404, {"error": "provider_unavailable"})
    hook = client.post(f"/connectors/webhooks/woocommerce/{uuid4()}", content=b"{}")
    assert (hook.status_code, hook.json()) == (404, {"error": "provider_unavailable"})


def test_migration_downgrade_refuses_stored_woocommerce_rows(lab):
    lab.connect("owner_a", lab.w.a, lab.w.a1)
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="WooCommerce"):
        command.downgrade(config, "0048_kept_funnel_reports")
