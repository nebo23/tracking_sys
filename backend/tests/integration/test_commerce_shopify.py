"""Shopify stores end to end on disposable PostgreSQL (specification 021-B1.1, D-118).

Synthetic fixture: agency A connects the store connect-test.myshopify.com to client A1 through
the Shopify-shaped twin, which keeps its stores, orders and transactions in a SQLite file shared
with the API. Paymob sources use the 015 synthetic signed callbacks. Nothing contacts Shopify or
Paymob, and every identity, store, token and amount is synthetic.
"""

import json
import threading
import time
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.commerce_requests import run as run_requests
from app.config import BACKEND_ROOT
from app.connectors.synthetic_shopify import SyntheticShopifyProvider
from app.models import (
    AuditEvent,
    CommerceGateway,
    CommercePrivacyRequest,
    CommerceTransaction,
    ConnectorConnection,
    ConnectorSyncRun,
    LedgerProjectionState,
    ReportExport,
    RevenueEvidence,
)
from app.security import now_utc
from app.services.connectors import EXCLUSIVE_LOCK_NAMESPACE, _account_key, process_connectors
from tests.paymob_callbacks import LIVE_INTEGRATION, TEST_SECRET, sale, signed

pytestmark = pytest.mark.integration

SHOP = "connect-test.myshopify.com"
OTHER = "other-store.myshopify.com"


@pytest.fixture
def lab(authenticated_world, api, tmp_path):
    w = authenticated_world
    state = tmp_path / "synthetic-provider.sqlite3"
    config = api.config.model_copy(
        update={"connector_synthetic_state": state, "payments_paymob_enabled": True}
    )
    store = SyntheticShopifyProvider(state.with_name(state.stem + "-shopify" + state.suffix))
    store.define_shop(SHOP, shop_id="1000000001", name="Connect Test Store")
    store.define_shop(OTHER, shop_id="1000000002", name="Other Store")
    clients: dict[str, object] = {}

    def browser(name, settings=None):
        key = f"{name}:{id(settings)}"
        if key not in clients:
            client = api.new_client(settings or config)
            api.login(client, f"{name}@example.test")
            clients[key] = client
        return clients[key]

    def start(name, agency, client_id, shop=SHOP, settings=None):
        response = browser(name, settings).post(
            f"/agencies/{agency}/clients/{client_id}/connections",
            json={"provider": "synthetic_shopify", "account": shop},
        )
        assert response.status_code == 200, response.text
        return response.json()["authorization_url"]

    def callback(name, items, settings=None):
        response = browser(name, settings).get(
            "/connectors/oauth/callback", params=items, follow_redirects=False
        )
        assert response.status_code == 303
        location = response.headers["location"]
        return {key: value[0] for key, value in parse_qs(urlsplit(location).query).items()}

    def connect(name, agency, client_id, shop=SHOP, settings=None, provider=None):
        target = provider or store
        result = callback(
            name, target.approve(start(name, agency, client_id, shop, settings)), settings
        )
        assert result.get("result") == "connected", result
        return UUID(result["connection_id"])

    def worker(registry=None, schedule=False, settings=None):
        return process_connectors(
            w.db.runtime,
            settings or config,
            registry or {"synthetic_shopify": store},
            schedule=schedule,
        )

    def drain(**options):
        results = []
        for _ in range(12):
            result = worker(**options)
            results.append(result)
            if not result["sync"] and not result["teardown"]:
                return results
        raise AssertionError(results)

    def base(agency, client_id, connection_id):
        return f"/agencies/{agency}/clients/{client_id}/connections/{connection_id}"

    def summary(name, agency, client_id, connection_id):
        return browser(name).get(base(agency, client_id, connection_id) + "/commerce")

    def gateway(name, agency, client_id, connection_id, gateway, authority, **extra):
        return browser(name).put(
            base(agency, client_id, connection_id) + "/commerce/gateways",
            json={"gateway": gateway, "authority": authority, **extra},
        )

    def facts(connection_id):
        with Session(w.db.migration) as session:
            return {
                row.transaction_ref.rsplit("/", 1)[1]: row.outcome
                for row in session.scalars(
                    select(CommerceTransaction).where(
                        CommerceTransaction.connection_id == connection_id
                    )
                )
            }

    def evidence(client_id=None, intake=None):
        with Session(w.db.migration) as session:
            query = select(RevenueEvidence).where(RevenueEvidence.client_id == (client_id or w.a1))
            if intake is not None:
                query = query.where(RevenueEvidence.intake == intake)
            return list(session.scalars(query.order_by(RevenueEvidence.sequence)))

    def revenue(name="owner_a", client_id=None):
        response = browser(name).get(f"/agencies/{w.a}/clients/{client_id or w.a1}/revenue")
        assert response.status_code == 200, response.text
        return response.json()

    def verified(report, currency="USD"):
        for item in report["verified"]["totals"]:
            if item["currency"] == currency:
                return item
        return None

    def webhook(topic, body, shop=SHOP, webhook_id=None, settings=None, signer=None):
        client = api.new_client(settings or config)
        headers = (signer or store).webhook_headers(topic, shop, body, webhook_id)
        return client.post(
            "/connectors/webhooks/synthetic_shopify",
            content=body,
            headers={**headers, "Content-Type": "application/json"},
        )

    def paymob_source(name="owner_a", **extra):
        return browser(name).post(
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

    def order(number, *, days_ago=1, test=False, transactions=()):
        moment = now_utc() - timedelta(days=days_ago)
        ref = store.add_order(SHOP, str(number), updated_at=moment, test=test)
        for index, values in enumerate(transactions):
            store.add_transaction(
                ref,
                str(number * 100 + index),
                processed_at=moment + timedelta(seconds=index),
                **values,
            )
        return ref

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        store=store,
        browser=browser,
        start=start,
        callback=callback,
        connect=connect,
        worker=worker,
        drain=drain,
        summary=summary,
        gateway=gateway,
        facts=facts,
        evidence=evidence,
        revenue=revenue,
        verified=verified,
        webhook=webhook,
        paymob_source=paymob_source,
        order=order,
        base=base,
    )


def tx(number: int) -> str:
    return f"gid://shopify/OrderTransaction/{number}"


def test_store_payments_post_once_through_the_ledger(lab):
    w = lab.w
    sale_ref = lab.order(11, transactions=[{"kind": "SALE", "amount": "100.00"}])
    lab.order(
        12,
        transactions=[
            {"kind": "AUTHORIZATION", "amount": "80.00"},
            {"kind": "CAPTURE", "amount": "50.00", "parent": tx(1200)},
            {"kind": "CAPTURE", "amount": "30.00", "parent": tx(1200)},
            {"kind": "VOID", "amount": "0.00", "parent": tx(1200)},
        ],
    )
    lab.order(13, test=True, transactions=[{"kind": "SALE"}])
    lab.order(14, transactions=[{"kind": "SALE", "status": "PENDING"}])
    lab.order(
        15,
        transactions=[{"kind": "SALE", "gateway": "Cash on Delivery (COD)", "manual": True}],
    )
    lab.order(16, transactions=[{"kind": "SALE", "gateway": "gift_card", "amount": "10.00"}])
    lab.store.add_transaction(
        sale_ref,
        "1101",
        kind="REFUND",
        amount="20.00",
        parent=tx(1100),
        processed_at=now_utc() - timedelta(hours=1),
        updated_at=now_utc() - timedelta(hours=1),
    )
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    held = lab.facts(connection)
    assert held["1100"] == "held_authority" and held["1300"] == "test_mode"
    assert held["1400"] == "pending" and held["1200"] == "not_money"
    assert held["1600"] == "stored_value"
    assert lab.evidence() == []
    for name in ("shopify_payments", "Cash on Delivery (COD)"):
        response = lab.gateway("owner_a", w.a, w.a1, connection, name, "store")
        assert response.status_code == 200, response.text
    lab.drain()
    outcomes = lab.facts(connection)
    assert outcomes == {
        "1100": "posted",
        "1101": "posted",
        "1200": "not_money",
        "1201": "posted",
        "1202": "posted",
        "1203": "not_money",
        "1300": "test_mode",
        "1400": "pending",
        "1500": "declared",
        "1600": "stored_value",
    }
    rows = lab.evidence()
    assert {(row.kind, row.classification, row.amount_minor) for row in rows} == {
        ("sale", "confirmed_capture", 10_000),
        ("refund", "confirmed_adjustment", 2_000),
        ("sale", "confirmed_capture", 5_000),
        ("sale", "confirmed_capture", 3_000),
        ("sale", "manual_declaration", 10_000),
    }
    assert {row.source_account_id for row in rows} == {"shopify:1000000001"}
    report = lab.revenue()
    totals = lab.verified(report)
    assert (totals["captured"], totals["refunded"], totals["net"]) == ("180.00", "20.00", "160.00")
    assert report["declared"]["totals"][0]["sales"] == "100.00"
    amounts = lab.summary("owner_a", w.a, w.a1, connection).json()["amounts"]
    assert {(item["block"], item["kind"], item["amount"]) for item in amounts} == {
        ("verified", "sales", "180.00"),
        ("verified", "adjustments", "20.00"),
        ("declared", "sales", "100.00"),
    }
    # A second complete read stores nothing twice.
    lab.store.touch_order(sale_ref, now_utc() - timedelta(minutes=5))
    assert lab.browser("owner_a").post(lab.base(w.a, w.a1, connection) + "/sync").status_code == 202
    lab.drain()
    assert len(lab.evidence()) == len(rows)
    with Session(w.db.migration) as session:
        locked = session.scalar(
            select(CommerceGateway).where(CommerceGateway.gateway == "shopify_payments")
        )
        assert locked is not None and locked.posted_at is not None
    refused = lab.gateway("owner_a", w.a, w.a1, connection, "shopify_payments", "other_source")
    assert (refused.status_code, refused.json()) == (409, {"error": "authority_locked"})


def test_a_store_bound_elsewhere_is_refused_before_any_exchange(lab):
    w = lab.w
    lab.connect("owner_a", w.a, w.a1)
    url = lab.start("owner_b", w.b, w.b1)
    exchanges = sum(1 for operation, _ in lab.store.calls() if operation == "exchange")
    result = lab.callback("owner_b", lab.store.approve(url))
    assert result == {"error": "account_already_connected"}
    assert sum(1 for operation, _ in lab.store.calls() if operation == "exchange") == exchanges
    again = lab.start("owner_a", w.a, w.a2)
    assert lab.callback("owner_a", lab.store.approve(again)) == {
        "error": "account_already_connected"
    }
    with Session(w.db.migration) as session:
        live = session.scalar(
            select(func.count())
            .select_from(ConnectorConnection)
            .where(ConnectorConnection.external_account_id == SHOP)
        )
    assert live == 1


def test_concurrent_callbacks_for_one_store_install_it_once(lab):
    # Two agencies approve the same store at the same moment: both callbacks wait on the
    # store's advisory lock, one installs, the other is refused before any exchange (T01, T03).
    w = lab.w
    first = lab.store.approve(lab.start("owner_a", w.a, w.a1))
    second = lab.store.approve(lab.start("owner_b", w.b, w.b1))
    exchanges = sum(1 for operation, _ in lab.store.calls() if operation == "exchange")
    key = _account_key("synthetic_shopify", SHOP)
    results: dict[str, object] = {}

    def run(name, items):
        try:
            results[name] = lab.callback(name, items)
        except Exception as error:  # noqa: BLE001 - reported by the assertion below
            results[name] = error

    holder = w.db.migration.connect()
    threads = [
        threading.Thread(target=run, args=("owner_a", first)),
        threading.Thread(target=run, args=("owner_b", second)),
    ]
    try:
        holder.execute(select(func.pg_advisory_lock(EXCLUSIVE_LOCK_NAMESPACE, key)))
        holder.commit()
        for thread in threads:
            thread.start()
        waiting = 0
        for _ in range(100):
            waiting = holder.execute(
                text(
                    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
                    "AND classid = :namespace AND objid = :key AND NOT granted"
                ),
                {"namespace": EXCLUSIVE_LOCK_NAMESPACE, "key": key},
            ).scalar_one()
            holder.commit()
            if waiting == 2:
                break
            time.sleep(0.02)
        assert waiting == 2
    finally:
        holder.execute(select(func.pg_advisory_unlock(EXCLUSIVE_LOCK_NAMESPACE, key)))
        holder.commit()
        holder.close()
        for thread in threads:
            thread.join(30)
    outcomes = sorted(
        "connected" if isinstance(item, dict) and item.get("result") == "connected" else str(item)
        for item in results.values()
    )
    assert outcomes == ["connected", str({"error": "account_already_connected"})], results
    assert sum(1 for operation, _ in lab.store.calls() if operation == "exchange") == exchanges + 1
    with Session(w.db.migration) as session:
        live = session.scalar(
            select(func.count())
            .select_from(ConnectorConnection)
            .where(ConnectorConnection.external_account_id == SHOP)
        )
    assert live == 1


def test_a_refused_refresh_keeps_or_stops_the_connection_by_its_reason(lab):
    # A rejected client (the secret changed) fails runs and keeps the connection active; a
    # refused grant requires a reconnect (T02, T09).
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()

    def expire_and_read():
        with Session(w.db.migration) as session:
            session.execute(
                text(
                    "UPDATE connector_token_secrets "
                    "SET provider_expires_at = now() - interval '1 minute' "
                    "WHERE connection_id = :c AND kind = 'access_token' AND status <> 'destroyed'"
                ),
                {"c": connection},
            )
            session.commit()
        sync = lab.browser("owner_a").post(lab.base(w.a, w.a1, connection) + "/sync")
        assert sync.status_code == 202, sync.text
        lab.worker()
        with Session(w.db.migration) as session:
            return session.get(ConnectorConnection, connection)

    lab.store.set_behavior("refresh", "client_rejected")
    stored = expire_and_read()
    assert stored is not None and stored.status == "active"
    assert ("refresh", "client_rejected") in lab.store.calls()
    lab.store.set_behavior("refresh", "invalid_grant")
    stored = expire_and_read()
    assert stored is not None
    assert (stored.status, stored.status_reason) == ("reconnect_required", "credential_expired")


def test_the_callback_query_and_store_are_verified(lab):
    w = lab.w
    url = lab.start("owner_a", w.a, w.a1)
    items = lab.store.approve(url)
    tampered = [(key, "ssh_code_other" if key == "code" else value) for key, value in items]
    assert lab.callback("owner_a", tampered) == {"error": "connection_failed"}
    url = lab.start("owner_a", w.a, w.a1, shop=OTHER)
    items = [(key, SHOP if key == "shop" else value) for key, value in lab.store.approve(url)]
    assert lab.callback("owner_a", items) == {"error": "connection_failed"}
    assert not any(operation == "exchange" for operation, _ in lab.store.calls())
    bad = lab.browser("owner_a").post(
        f"/agencies/{w.a}/clients/{w.a1}/connections",
        json={"provider": "synthetic_shopify", "account": "store.example.com"},
    )
    assert bad.status_code == 422


def test_a_store_with_a_long_name_connects(lab):
    # A store's name is up to 114 characters (fact sheet section 1); the pending authorization
    # keeps it whole (the 014 column held 32, found by the B1.1 browser journey).
    w = lab.w
    longest = "a" + "b" * 99 + ".myshopify.com"
    lab.store.define_shop(longest, shop_id="1000000003", name="Long Name Store")
    connection = lab.connect("owner_a", w.a, w.a1, shop=longest)
    with Session(w.db.migration) as session:
        stored = session.get(ConnectorConnection, connection)
        assert stored is not None and stored.external_account_id == longest
    assert len(longest) == 114


def test_history_is_limited_without_read_all_orders(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    coverage = lab.browser("owner_a").get(lab.base(w.a, w.a1, connection) + "/coverage").json()
    (stream,) = coverage["streams"]
    assert (stream["history_limit_days"], stream["history_limited"]) == (60, True)
    backfill = lab.browser("owner_a").post(
        lab.base(w.a, w.a1, connection) + "/sync", json={"kind": "backfill", "days": 30}
    )
    assert (backfill.status_code, backfill.json()) == (409, {"error": "history_limited"})
    history = lab.summary("owner_a", w.a, w.a1, connection).json()["history"]
    assert history == {"limited": True, "limit_days": 60, "reason": "read_all_orders_not_granted"}
    report = lab.browser("owner_a").get(
        f"/agencies/{w.a}/clients/{w.a1}/reports/revenue",
        params={
            "start": (now_utc() - timedelta(days=7)).date().isoformat(),
            "end": (now_utc() - timedelta(days=1)).date().isoformat(),
        },
    )
    assert report.status_code == 200, report.text
    (limit,) = report.json()["store_history_limits"]
    assert (limit["connection_id"], limit["limit_days"]) == (str(connection), 60)


def test_read_all_orders_is_requested_only_when_approved(lab, tmp_path):
    w = lab.w
    approved = lab.config.model_copy(update={"shopify_all_orders_approved": True})
    path = lab.config.connector_synthetic_state
    full = SyntheticShopifyProvider(
        path.with_name(path.stem + "-shopify" + path.suffix), all_orders=True
    )
    url = lab.start("owner_a", w.a, w.a1, settings=approved)
    assert "read_orders%2Cread_all_orders" in url
    partial = full.approve(url, scopes=("read_orders",))
    assert lab.callback("owner_a", partial, approved) == {"error": "scopes_missing"}
    connection = lab.connect("owner_a", w.a, w.a1, settings=approved, provider=full)
    lab.drain(registry={"synthetic_shopify": full}, settings=approved)
    coverage = lab.browser("owner_a", approved).get(lab.base(w.a, w.a1, connection) + "/coverage")
    (stream,) = coverage.json()["streams"]
    assert (stream["history_limit_days"], stream["history_limited"]) == (730, False)
    backfill = lab.browser("owner_a", approved).post(
        lab.base(w.a, w.a1, connection) + "/sync", json={"kind": "backfill", "days": 30}
    )
    assert backfill.status_code == 202, backfill.text


def test_a_large_release_is_projected_after_the_page(lab, monkeypatch):
    # Releasing many held payments after a choice stores their evidence on the page and leaves
    # the ledger projection to the catch-up outside the client's revenue lock (found by the T18
    # measurement: the page had counted only its own facts toward the inline bound).
    from app.commerce import store as commerce_store

    w = lab.w
    now = now_utc()
    lab.store.add_sales(
        SHOP, 7_000_000, 210, start=now - timedelta(days=3), end=now - timedelta(hours=1)
    )
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert set(lab.facts(connection).values()) == {"held_authority"}
    first: dict[str, bool] = {}
    original = commerce_store.append_evidence

    def recording(session, item, *args, project, **kwargs):
        # A later read of a posted payment is an exact redelivery; only the first append counts.
        first.setdefault(item.delivery_id, project)
        return original(session, item, *args, project=project, **kwargs)

    monkeypatch.setattr(commerce_store, "append_evidence", recording)
    chosen = lab.gateway("owner_a", w.a, w.a1, connection, "shopify_payments", "store")
    assert chosen.status_code == 200, chosen.text
    lab.drain()
    for _ in range(10):
        if not lab.worker().get("ledger"):
            break
    assert len(first) == 210
    # Only the client's very first evidence is projected inline, so that its projection exists.
    assert list(first.values()).count(True) <= 1
    assert lab.verified(lab.revenue())["captured"] == "2100.00"


def test_overlap_needs_confirmation_in_both_orders(lab):
    w = lab.w
    lab.order(21, transactions=[{"kind": "SALE"}])
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    created = lab.paymob_source()
    assert created.status_code == 201, created.text
    # A payment source is active, so store authority needs the confirmation (A1).
    refused = lab.gateway("owner_a", w.a, w.a1, connection, "shopify_payments", "store")
    assert (refused.status_code, refused.json()) == (
        409,
        {"error": "overlap_confirmation_required"},
    )
    confirmed = lab.gateway(
        "owner_a", w.a, w.a1, connection, "shopify_payments", "store", confirm_no_overlap=True
    )
    assert confirmed.status_code == 200 and confirmed.json()["overlap_confirmed_at"] is not None
    # The reverse order: a store gateway has store authority, so another payment source needs it.
    again = lab.paymob_source()
    assert (again.status_code, again.json()) == (409, {"error": "overlap_confirmation_required"})
    assert lab.paymob_source(confirm_no_overlap=True).status_code == 201
    source = created.json()["id"]
    path = f"/agencies/{w.a}/clients/{w.a1}/payment-sources/{source}"
    assert lab.browser("owner_a").patch(path, json={"status": "disabled"}).status_code == 200
    reactivate = lab.browser("owner_a").patch(path, json={"status": "active"})
    assert (reactivate.status_code, reactivate.json()) == (
        409,
        {"error": "overlap_confirmation_required"},
    )
    ok = lab.browser("owner_a").patch(path, json={"status": "active", "confirm_no_overlap": True})
    assert ok.status_code == 200, ok.text
    with Session(w.db.migration) as session:
        actions = sorted(
            session.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.action.in_(
                        ("commerce_gateway.no_overlap", "payment_source.overlap_confirmed")
                    )
                )
            )
        )
    assert actions == [
        "commerce_gateway.no_overlap",
        "payment_source.overlap_confirmed",
        "payment_source.overlap_confirmed",
    ]


def test_a_payment_recorded_by_paymob_posts_once(lab):
    w = lab.w
    created = lab.paymob_source()
    assert created.status_code == 201, created.text
    callback_path = created.json()["callback_path"]
    paymob = sale()
    body, query = signed(paymob, TEST_SECRET, "TRANSACTION")
    public = lab.api.new_client(lab.config)
    posted = public.post(
        callback_path, content=body, params=query, headers={"Content-Type": "application/json"}
    )
    assert posted.status_code == 200, posted.text
    lab.order(
        31,
        transactions=[
            {"kind": "SALE", "gateway": "paymob", "amount": "1000.00", "currency": "EGP"}
        ],
    )
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    covered = lab.gateway(
        "owner_a",
        w.a,
        w.a1,
        connection,
        "paymob",
        "other_source",
        payment_source_id=created.json()["id"],
    )
    assert covered.status_code == 200, covered.text
    lab.drain()
    assert lab.facts(connection) == {"3100": "covered_elsewhere"}
    assert [row.intake for row in lab.evidence()] == ["paymob"]
    egp = lab.verified(lab.revenue(), "EGP")
    assert egp is not None and egp["captured"] == "1000.00"


def test_refunds_that_can_never_resolve_do_not_block_held_payments(lab, monkeypatch):
    # Merge review R021B11-01: refunds whose parent is an authorization stay unresolved for
    # good. However many there are, a held sale of the same gateway still posts once its
    # gateway is decided, without its order being read again.
    from app.commerce import store

    monkeypatch.setattr(store, "HELD_BATCH", 5)
    w = lab.w
    refunds = [{"kind": "AUTHORIZATION", "amount": "30.00"}] + [
        {"kind": "REFUND", "amount": "1.00", "parent": tx(7100)} for _ in range(6)
    ]
    lab.order(71, days_ago=20, transactions=refunds)
    lab.order(72, days_ago=10, transactions=[{"kind": "SALE", "amount": "40.00"}])
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    before = lab.facts(connection)
    assert before["7200"] == "held_authority"
    assert [before[f"71{index:02d}"] for index in range(1, 7)] == ["parent_unresolved"] * 6
    chosen = lab.gateway("owner_a", w.a, w.a1, connection, "shopify_payments", "store")
    assert chosen.status_code == 200, chosen.text
    lab.drain()
    after = lab.facts(connection)
    assert after["7200"] == "posted"
    assert [after[f"71{index:02d}"] for index in range(1, 7)] == ["parent_unresolved"] * 6
    assert [row.operation_id for row in lab.evidence(intake="shopify")] == [tx(7200)]


def test_a_covered_gateway_given_to_the_store_posts_its_earlier_payments(lab):
    # Merge review R021B11-02: a gateway first left to another source, then given to the store
    # before anything posted, posts the payments it had covered, refunds after their sales.
    w = lab.w
    lab.order(
        61,
        days_ago=10,
        transactions=[
            {"kind": "SALE", "gateway": "paymob", "amount": "250.00", "currency": "EGP"},
            {
                "kind": "REFUND",
                "gateway": "paymob",
                "amount": "50.00",
                "currency": "EGP",
                "parent": tx(6100),
            },
        ],
    )
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    covered = lab.gateway("owner_a", w.a, w.a1, connection, "paymob", "other_source")
    assert covered.status_code == 200, covered.text
    lab.drain()
    assert lab.facts(connection) == {"6100": "covered_elsewhere", "6101": "covered_elsewhere"}
    assert lab.evidence(intake="shopify") == []
    given = lab.gateway("owner_a", w.a, w.a1, connection, "paymob", "store")
    assert given.status_code == 200, given.text
    lab.drain()
    assert lab.facts(connection) == {"6100": "posted", "6101": "posted"}
    posted = lab.evidence(intake="shopify")
    assert [(row.operation_id, row.kind) for row in posted] == [
        (tx(6100), "sale"),
        (tx(6101), "refund"),
    ]
    egp = lab.verified(lab.revenue(), "EGP")
    assert egp is not None and egp["captured"] == "250.00"
    locked = lab.gateway("owner_a", w.a, w.a1, connection, "paymob", "other_source")
    assert (locked.status_code, locked.json()) == (409, {"error": "authority_locked"})


def test_new_live_integrations_need_the_overlap_confirmation(lab):
    # Merge review R021B11-03: declaring another live integration on an active payment source
    # can route the store's payments through that source as well, so it needs the same
    # confirmation as adding or reactivating a source (D-118 A1).
    w = lab.w
    lab.order(81, transactions=[{"kind": "SALE"}])
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    store_chosen = lab.gateway("owner_a", w.a, w.a1, connection, "shopify_payments", "store")
    assert store_chosen.status_code == 200, store_chosen.text
    created = lab.paymob_source(confirm_no_overlap=True)
    assert created.status_code == 201, created.text
    path = f"/agencies/{w.a}/clients/{w.a1}/payment-sources/{created.json()['id']}"
    browser = lab.browser("owner_a")
    renamed = browser.patch(path, json={"name": "Renamed Paymob"})
    assert renamed.status_code == 200, renamed.text
    same = browser.patch(path, json={"live_integration_ids": [LIVE_INTEGRATION]})
    assert same.status_code == 200, same.text
    added = [LIVE_INTEGRATION, LIVE_INTEGRATION + 1]
    refused = browser.patch(path, json={"live_integration_ids": added})
    assert (refused.status_code, refused.json()) == (
        409,
        {"error": "overlap_confirmation_required"},
    )
    confirmed = browser.patch(
        path, json={"live_integration_ids": added, "confirm_no_overlap": True}
    )
    assert confirmed.status_code == 200, confirmed.text
    assert sorted(confirmed.json()["live_integration_ids"]) == added
    with Session(w.db.migration) as session:
        count = session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.action == "payment_source.overlap_confirmed")
        )
    assert count == 2


def test_notifications_trigger_reads_and_compliance_topics(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    body = json.dumps({"id": 820982911946154508}).encode()
    first = lab.webhook("orders/updated", body, webhook_id="delivery-1")
    assert first.json() == {"result": "accepted"}
    assert lab.webhook("orders/updated", body, webhook_id="delivery-1").json() == {
        "result": "duplicate"
    }
    with Session(w.db.migration) as session:
        queued = session.scalar(
            select(func.count())
            .select_from(ConnectorSyncRun)
            .where(
                ConnectorSyncRun.connection_id == connection, ConnectorSyncRun.status == "queued"
            )
        )
    assert queued == 1
    tampered = lab.webhook("orders/updated", body)
    forged = lab.api.new_client(lab.config).post(
        "/connectors/webhooks/synthetic_shopify",
        content=body + b" ",
        headers={
            **lab.store.webhook_headers("orders/updated", SHOP, body),
            "Content-Type": "application/json",
        },
    )
    assert tampered.status_code == 200 and forged.status_code == 401
    unknown = lab.webhook("orders/updated", body, shop=OTHER)
    assert unknown.json() == {"result": "accepted"}
    large = lab.webhook("orders/updated", b"{" + b" " * 270_000 + b"}")
    assert large.status_code == 413
    request = json.dumps(
        {
            "shop_id": 1000000001,
            "shop_domain": SHOP,
            "orders_requested": [4001],
            "customer": {"id": 7, "email": "buyer@example.test", "phone": "+201000000000"},
            "data_request": {"id": 31},
        }
    ).encode()
    assert lab.webhook("customers/data_request", request).json() == {"result": "accepted"}
    redact = json.dumps(
        {
            "shop_id": 1000000001,
            "shop_domain": SHOP,
            "customer": {"id": 7},
            "orders_to_redact": [4001],
        }
    ).encode()
    assert lab.webhook("customers/redact", redact).json() == {"result": "accepted"}
    with Session(w.db.migration) as session:
        receipts = {row.topic: row for row in session.scalars(select(CommercePrivacyRequest))}
    assert receipts["customers_data_request"].outcome == "pending"
    assert receipts["customers_data_request"].order_refs == ["gid://shopify/Order/4001"]
    assert receipts["customers_redact"].outcome == "no_data"
    stored = json.dumps([str(value) for value in vars(receipts["customers_data_request"]).values()])
    assert "buyer@example.test" not in stored and "+201000000000" not in stored
    code, shown = run_requests(
        w.db.migration, "show", request=receipts["customers_data_request"].id
    )
    assert code == 0 and shown["facts"] == []
    code, done = run_requests(
        w.db.migration, "complete", request=receipts["customers_data_request"].id
    )
    assert code == 0 and done["outcome"] == "completed"
    uninstall = json.dumps({"id": 1000000001, "myshopify_domain": SHOP}).encode()
    assert lab.webhook("app/uninstalled", uninstall).json() == {"result": "accepted"}
    with Session(w.db.migration) as session:
        row = session.get(ConnectorConnection, connection)
        assert (row.status, row.status_reason) == ("disconnecting", "deauthorized")


def test_disconnect_erases_the_store_and_rebuilds_the_ledger(lab):
    w = lab.w
    created = lab.paymob_source()
    assert created.status_code == 201
    body, query = signed(sale(), TEST_SECRET, "TRANSACTION")
    public = lab.api.new_client(lab.config)
    assert (
        public.post(
            created.json()["callback_path"],
            content=body,
            params=query,
            headers={"Content-Type": "application/json"},
        ).status_code
        == 200
    )
    lab.order(41, transactions=[{"kind": "SALE", "amount": "70.00"}])
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert (
        lab.gateway(
            "owner_a", w.a, w.a1, connection, "shopify_payments", "store", confirm_no_overlap=True
        ).status_code
        == 200
    )
    lab.drain()
    assert [row.intake for row in lab.evidence()] == ["paymob", "shopify"]
    with Session(w.db.migration) as session:
        generation = session.get(LedgerProjectionState, w.a1).generation
    # A retained revenue export of the client holds the store's sales, so the erasure revokes
    # it (SH-7); it names no connection, so only the store erasure can revoke it.
    export = uuid4()
    with w.db.migration.begin() as connection_db:
        connection_db.execute(
            text(
                "INSERT INTO report_exports (id, agency_id, client_id, family, parameters, "
                "period_start, period_end, includes_financials, source, "
                "requested_by_membership_id, status, created_at, stored_at, expires_at, "
                "row_count, byte_size, report_revision) VALUES (:id, :agency, :client, "
                "'revenue', '{}'::jsonb, '2026-11-01', '2026-11-03', true, 'manual', :member, "
                "'ready', now(), now(), now() + interval '7 days', 1, 10, repeat('a', 64))"
            ),
            {"id": export, "agency": w.a, "client": w.a1, "member": w.owner_a},
        )
    response = lab.browser("owner_a").post(lab.base(w.a, w.a1, connection) + "/disconnect")
    assert response.status_code == 202, response.text
    lab.drain()
    assert not lab.store.installed(SHOP)
    assert [row.intake for row in lab.evidence()] == ["paymob"]
    assert lab.facts(connection) == {}
    with Session(w.db.migration) as session:
        assert session.scalar(select(func.count()).select_from(CommerceGateway)) == 0
        state = session.get(LedgerProjectionState, w.a1)
        assert state.generation == generation + 1
        row = session.get(ConnectorConnection, connection)
        assert (row.status, row.revocation_status) == ("disconnected", "done")
        stored = session.get(ReportExport, export)
        assert (stored.status, stored.revoked_reason) == ("revoked", "disconnection")
    report = lab.revenue()
    assert lab.verified(report) is None
    assert lab.verified(report, "EGP")["captured"] == "1000.00"
    # A late notification for the erased store changes nothing.
    late = lab.webhook("orders/updated", b'{"id":1}', webhook_id="late-1")
    assert late.json() == {"result": "accepted"} and lab.facts(connection) == {}


def test_the_erasure_function_refuses_a_live_connection(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    with pytest.raises(DBAPIError, match="erasure_refused"):
        with w.db.runtime.begin() as session:
            session.execute(text("SELECT public.erase_commerce_connection(:c)"), {"c": connection})


def test_store_reads_and_choices_respect_roles_and_tenants(lab):
    w = lab.w
    lab.order(51, transactions=[{"kind": "SALE"}])
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert lab.summary("owner_a", w.a, w.a1, connection).status_code == 200
    assert lab.summary("analyst", w.a, w.a1, connection).status_code in (403, 404)
    assert lab.summary("viewer", w.a, w.a1, connection).status_code in (403, 404)
    assert lab.summary("owner_b", w.b, w.b1, connection).status_code in (403, 404)
    assert lab.summary("owner_a", w.a, w.a2, connection).status_code in (403, 404)
    analyst = lab.gateway("analyst", w.a, w.a1, connection, "shopify_payments", "store")
    assert analyst.status_code in (403, 404)
    assert lab.gateway(
        "owner_b", w.b, w.b1, connection, "shopify_payments", "store"
    ).status_code in (403, 404)
    unknown = lab.gateway("owner_a", w.a, w.a1, connection, "never_seen", "store")
    assert (unknown.status_code, unknown.json()) == (404, {"error": "gateway_not_found"})
    records = lab.browser("owner_a").get(lab.base(w.a, w.a1, connection) + "/records")
    assert records.status_code == 200 and records.json()["records"] == []


def test_refresh_rotates_and_reconnect_keeps_the_installation(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    with Session(w.db.migration) as session:
        session.execute(
            text(
                "UPDATE connector_token_secrets "
                "SET provider_expires_at = now() - interval '1 minute' "
                "WHERE connection_id = :c AND kind = 'access_token' AND status <> 'destroyed'"
            ),
            {"c": connection},
        )
        session.commit()
    assert lab.browser("owner_a").post(lab.base(w.a, w.a1, connection) + "/sync").status_code == 202
    lab.drain()
    assert ("refresh", "ok") in [(op, outcome) for op, outcome in lab.store.calls()]
    with Session(w.db.migration) as session:
        session.execute(
            text(
                "UPDATE connector_connections SET status = 'reconnect_required', "
                "status_reason = 'credential_expired', reconnect_required_since = now() "
                "WHERE id = :c"
            ),
            {"c": connection},
        )
        session.commit()
    url = lab.browser("owner_a").post(lab.base(w.a, w.a1, connection) + "/reconnect").json()
    result = lab.callback("owner_a", lab.store.approve(url["authorization_url"]))
    assert result.get("result") == "reconnected", result
    assert lab.store.installed(SHOP)
    assert not any(op == "revoke" for op, _ in lab.store.calls())


def test_migration_downgrade_refuses_stored_shopify_rows(lab):
    lab.connect("owner_a", lab.w.a, lab.w.a1)
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="Shopify"):
        command.downgrade(config, "0034_saas_billing")
