"""Salla stores end to end on disposable PostgreSQL (specification 021-B2.1, D-127 WB-3,
D-141 (4)).

Synthetic fixture: agency A connects the Salla store 1305146709 to client A1 through the
Salla-shaped twin, which keeps its stores, grants, orders and list sequences in a SQLite file
shared with the API. Custom Mode (SA-1): the twin's consent page names the store, and the
exchange binds the connection to the store's ID. Posting is gated (SA-2): every order is
recorded and nothing posts. Nothing contacts Salla, and every identity, store, token and order
is synthetic.
"""

import json
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session

from app.commerce import salla_api
from app.config import BACKEND_ROOT
from app.connectors.contracts import ProviderError
from app.connectors.synthetic_salla import SyntheticSallaProvider
from app.models import (
    CommerceGateway,
    CommerceTransaction,
    ConnectorConnection,
    ConnectorSyncRun,
    ConnectorTokenSecret,
    RevenueEvidence,
)
from app.security import now_utc
from app.services.connectors import process_connectors

pytestmark = pytest.mark.integration

STORE = "1305146709"
OTHER_STORE = "1305146710"
THIRD_STORE = "1305146711"
PROVIDER = "synthetic_salla"
CONFIG = Config(str(BACKEND_ROOT / "alembic.ini"))
HEAD = "0051_manychat_referrals"
PREVIOUS = "0049_woocommerce_commerce"


@pytest.fixture
def lab(authenticated_world, api, tmp_path):
    w = authenticated_world
    state = tmp_path / "synthetic-provider.sqlite3"
    config = api.config.model_copy(update={"connector_synthetic_state": state})
    store = SyntheticSallaProvider(state.with_name(state.stem + "-salla" + state.suffix))
    store.define_store(STORE, name="Kit Salla Store", kind="live")
    store.define_store(OTHER_STORE, name="Other Salla Store", kind="demo")
    store.define_store(THIRD_STORE, name="Third Salla Store", kind="live")
    # Salla's own sender: no session, no Origin.
    server = api.new_client(config)
    server.headers.pop("Origin", None)
    clients: dict[str, object] = {}

    def browser(name):
        if name not in clients:
            client = api.new_client(config)
            api.login(client, f"{name}@example.test")
            clients[name] = client
        return clients[name]

    def start(name, agency, client_id):
        response = browser(name).post(
            f"/agencies/{agency}/clients/{client_id}/connections", json={"provider": PROVIDER}
        )
        assert response.status_code == 200, response.text
        return response.json()["authorization_url"]

    def callback(name, items):
        response = browser(name).get(
            "/connectors/oauth/callback", params=dict(items), follow_redirects=False
        )
        assert response.status_code == 303
        location = response.headers["location"]
        return {key: value[0] for key, value in parse_qs(urlsplit(location).query).items()}

    def connect(name, agency, client_id, account=STORE):
        result = callback(name, store.approve(start(name, agency, client_id), store=account))
        assert result.get("result") == "connected", result
        return UUID(result["connection_id"])

    def worker():
        return process_connectors(w.db.runtime, config, {PROVIDER: store})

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

    def sync(connection_id, **body):
        response = browser("owner_a").post(base(connection_id) + "/sync", json=body or None)
        assert response.status_code == 202, response.text
        return drain()

    def summary(connection_id, name="owner_a", agency=None, client_id=None):
        return browser(name).get(base(connection_id, agency, client_id) + "/commerce")

    def rows(connection_id):
        with Session(w.db.migration) as session:
            return {
                row.transaction_ref.removeprefix("salla:order:"): row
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

    def evidence():
        with Session(w.db.migration) as session:
            return list(
                session.scalars(select(RevenueEvidence).where(RevenueEvidence.client_id == w.a1))
            )

    def order(number, *, minutes_ago=60, **values):
        moment = now_utc() - timedelta(minutes=minutes_ago)
        values.setdefault("created_at", moment)
        return store.add_order(STORE, number, **values)

    def deliver(body, headers):
        return server.post(
            f"/connectors/webhooks/{PROVIDER}",
            content=body,
            headers={**headers, "Content-Type": "application/json"},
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

    def runs(connection_id):
        with Session(w.db.migration) as session:
            return [
                (row.kind, row.status, row.error_kind)
                for row in session.scalars(
                    select(ConnectorSyncRun)
                    .where(ConnectorSyncRun.connection_id == connection_id)
                    .order_by(ConnectorSyncRun.created_at)
                )
            ]

    def row(connection_id):
        with Session(w.db.migration) as session:
            return session.get(ConnectorConnection, connection_id)

    def expire_access(connection_id):
        with w.db.migration.begin() as connection:
            connection.execute(
                text(
                    "UPDATE connector_token_secrets SET provider_expires_at = "
                    "now() + interval '1 hour' WHERE connection_id = :id "
                    "AND kind = 'access_token' AND status = 'active'"
                ),
                {"id": connection_id},
            )

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        store=store,
        server=server,
        browser=browser,
        start=start,
        callback=callback,
        connect=connect,
        worker=worker,
        drain=drain,
        base=base,
        sync=sync,
        summary=summary,
        rows=rows,
        facts=facts,
        deleted=deleted,
        evidence=evidence,
        order=order,
        deliver=deliver,
        queued=queued,
        runs=runs,
        row=row,
        expire_access=expire_access,
    )


def test_b21_01_orders_are_recorded_gated_and_post_nothing(lab):
    w = lab.w
    lab.order(1)
    lab.order(2, method="cod")
    lab.order(3, slug="merchant_custom_status")
    lab.order(4, method="tabby_installment")
    lab.order(5, currency="ZZZ")
    lab.order(6, slug="payment_pending", minutes_ago=50)
    connection = lab.connect("owner_a", w.a, w.a1)
    shown = lab.row(connection)
    assert (shown.external_account_id, shown.account_label, shown.account_kind) == (
        STORE,
        "Kit Salla Store",
        "live",
    )
    lab.drain()
    assert lab.facts(connection) == {
        "1": "unconfirmed",
        "2": "unconfirmed",
        "3": "unsupported",
        "4": "unsupported",
        "5": "unsupported_currency",
        "6": "unconfirmed",
    }
    stored = lab.rows(connection)
    assert {ref: item.source_status for ref, item in stored.items()} == {
        "1": "completed",
        "2": "completed",
        "3": None,
        "4": "completed",
        "5": "completed",
        "6": "payment_pending",
    }
    # No amount is kept while the unit of Salla's amounts is not confirmed (SA-2).
    assert all(item.amount_minor is None and item.evidence_id is None for item in stored.values())
    assert lab.evidence() == []
    summary = lab.summary(connection).json()
    assert summary["store"] == {
        "domain": None,
        "store_id": STORE,
        "name": "Kit Salla Store",
        "development": False,
        "kind": "live",
    }
    assert summary["gated"] is True and summary["gateways"] == []
    assert summary["outcomes"] == {
        "unconfirmed": 3,
        "unsupported": 2,
        "unsupported_currency": 1,
    }
    assert summary["webhook"] is None and summary["deleted_at_source"] == 0
    # A gated store asks for no authority: there is no gateway to decide.
    refused = lab.browser("owner_a").put(
        lab.base(connection) + "/commerce/gateways",
        json={"gateway": "credit_card", "authority": "store"},
    )
    assert (refused.status_code, refused.json()) == (404, {"error": "gateway_not_found"})
    with Session(w.db.migration) as session:
        assert session.scalar(select(func.count()).select_from(CommerceGateway)) == 0
    report = lab.browser("owner_a").get(f"/agencies/{w.a}/clients/{w.a1}/revenue").json()
    assert report["verified"]["totals"] == []
    # The exchange reads the store; the hourly pass reads it again, lists by update time, 30 a
    # page, and probes each page's last order.
    assert lab.store.api_reads()[:4] == [
        ("store/info", {}),
        ("store/info", {}),
        ("orders", {"page": "1", "per_page": "30", "sort_by": "updated_at-desc"}),
        ("orders/1", {"format": "light"}),
    ]


def test_b21_02_a_store_that_becomes_a_demo_store_records_test_facts(lab):
    w = lab.w
    lab.order(11)
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert lab.facts(connection) == {"11": "unconfirmed"}
    lab.store.define_store(STORE, name="Kit Salla Store", kind="demo")
    lab.order(12, minutes_ago=5)
    lab.sync(connection)
    assert lab.row(connection).account_kind == "demo"
    assert lab.facts(connection)["12"] == "test_mode"
    assert lab.summary(connection).json()["store"]["kind"] == "demo"
    # A store whose type is not answered keeps no type.
    lab.store.define_store(STORE, name="Kit Salla Store", kind=None)
    lab.sync(connection)
    assert lab.row(connection).account_kind is None
    assert lab.evidence() == []


def test_b21_03_a_connect_needs_both_scopes_and_one_live_connection_per_store(lab):
    w = lab.w
    lab.store.set_behavior("app_scopes", "")
    url = lab.start("owner_a", w.a, w.a1)
    assert lab.callback("owner_a", lab.store.approve(url, store=STORE)) == {
        "error": "scopes_missing"
    }
    # The read-only scope is required: an app set up to write orders is refused (section 7).
    lab.store.set_behavior("app_scopes", "orders.read_write")
    url = lab.start("owner_a", w.a, w.a1)
    assert lab.callback("owner_a", lab.store.approve(url, store=STORE)) == {
        "error": "scopes_missing"
    }
    lab.store.set_behavior("app_scopes", "orders.read")
    refused = lab.start("owner_a", w.a, w.a1)
    assert lab.callback("owner_a", lab.store.approve(refused, store=STORE, approved=False)) == {
        "error": "connection_cancelled"
    }
    connection = lab.connect("owner_a", w.a, w.a1)
    url = lab.start("owner_b", w.b, w.b1)
    assert lab.callback("owner_b", lab.store.approve(url, store=STORE)) == {
        "error": "account_already_connected"
    }
    assert lab.connect("owner_b", w.b, w.b1, OTHER_STORE)
    with Session(lab.w.db.migration) as session:
        live = session.scalar(
            select(func.count())
            .select_from(ConnectorConnection)
            .where(ConnectorConnection.external_account_id == STORE)
        )
    assert live == 1
    # The analyst may not start a store connection, and no account is named.
    analyst = lab.browser("analyst").post(
        f"/agencies/{w.a}/clients/{w.a1}/connections", json={"provider": PROVIDER}
    )
    assert analyst.status_code in (403, 404)
    assert lab.row(connection).status == "active"


def test_b21_04_an_uninstalled_app_asks_for_a_reconnect_to_the_same_store(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    lab.store.uninstall(STORE)
    lab.sync(connection)
    assert lab.row(connection).status == "reconnect_required"
    reconnect = lab.browser("owner_a").post(lab.base(connection) + "/reconnect")
    assert reconnect.status_code == 200, reconnect.text
    url = reconnect.json()["authorization_url"]
    assert lab.callback("owner_a", lab.store.approve(url, store=THIRD_STORE)) == {
        "error": "account_mismatch"
    }
    url = lab.browser("owner_a").post(lab.base(connection) + "/reconnect").json()
    result = lab.callback("owner_a", lab.store.approve(url["authorization_url"], store=STORE))
    assert result.get("result") == "reconnected", result
    lab.order(21, minutes_ago=5)
    lab.sync(connection)
    assert lab.row(connection).status == "active"
    assert lab.facts(connection) == {"21": "unconfirmed"}


def test_b21_05_a_refresh_runs_once_under_the_claim_and_a_refused_one_asks_to_reconnect(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    before = lab.store.calls().count(("refresh", "ok"))
    lab.expire_access(connection)
    lab.sync(connection)
    assert lab.store.calls().count(("refresh", "ok")) == before + 1
    with Session(w.db.migration) as session:
        active = {
            (secret.kind, secret.version)
            for secret in session.scalars(
                select(ConnectorTokenSecret).where(
                    ConnectorTokenSecret.connection_id == connection,
                    ConnectorTokenSecret.status == "active",
                )
            )
        }
    assert active == {("access_token", 2), ("refresh_token", 2)}
    # The new access token is valid for 7 days: the next run refreshes nothing.
    lab.sync(connection)
    assert lab.store.calls().count(("refresh", "ok")) == before + 1
    assert lab.row(connection).status == "active"
    # A refused refresh asks for a reconnect.
    lab.store.set_behavior("refresh", "invalid_grant")
    lab.expire_access(connection)
    lab.sync(connection)
    assert lab.row(connection).status == "reconnect_required"


def test_b21_07_webhooks_route_by_store_and_a_replay_is_a_duplicate(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    other = lab.connect("owner_b", w.b, w.b1, OTHER_STORE)
    lab.drain()
    body, headers = lab.store.delivery("order.updated", STORE, {"id": 31})
    accepted = lab.deliver(body, headers)
    assert (accepted.status_code, accepted.json()) == (200, {"result": "accepted"})
    assert (lab.queued(connection), lab.queued(other)) == (1, 0)
    replay = lab.deliver(body, headers)
    assert (replay.status_code, replay.json()) == (200, {"result": "duplicate"})
    # Another event of the same store is absorbed by the open run.
    second = lab.deliver(*lab.store.delivery("order.deleted", STORE, {"id": 31}))
    assert second.json() == {"result": "accepted"} and lab.queued(connection) == 1
    # An unknown store queues nothing.
    unknown = lab.deliver(*lab.store.delivery("order.updated", "9999999999", {"id": 1}))
    assert unknown.json() == {"result": "accepted"}
    assert lab.queued(other) == 0
    reserialized = json.dumps(json.loads(body)).encode()
    token = {"X-Salla-Security-Strategy": "Token", "Authorization": "Bearer x"}
    for sent, sent_headers in (
        (body + b" ", headers),
        (reserialized, headers),
        (body, token),
        (body, {key: value for key, value in headers.items() if key != "X-Salla-Signature"}),
    ):
        refused = lab.deliver(sent, sent_headers)
        assert (refused.status_code, refused.json()) == (401, {"error": "signature_invalid"})
    unnamed = b'{"event":"order.updated","data":{}}'
    invalid = lab.deliver(unnamed, lab.store.webhook_headers(unnamed))
    assert (invalid.status_code, invalid.json()) == (400, {"error": "invalid_delivery"})
    large = b"{" + b" " * 530_000 + b"}"
    assert lab.deliver(large, lab.store.webhook_headers(large)).status_code == 413
    # The live provider is off: its route answers 404.
    live = lab.server.post(
        "/connectors/webhooks/salla", content=body, headers={**headers, "Content-Type": "x"}
    )
    assert (live.status_code, live.json()) == (404, {"error": "provider_unavailable"})
    lab.drain()
    assert lab.runs(connection)[-1] == ("incremental", "succeeded", None)


def test_b21_08_a_backfill_marks_an_order_deleted_inside_its_span(lab):
    w = lab.w
    now = now_utc()
    # Order 44 stays listed inside the span of the backfill page, so it is never marked.
    for number, days in ((41, 80), (42, 75), (44, 72), (43, 70)):
        lab.store.add_order(STORE, number, created_at=now - timedelta(days=days))
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert lab.facts(connection) == {
        "41": "unconfirmed",
        "42": "unconfirmed",
        "43": "unconfirmed",
        "44": "unconfirmed",
    }
    lab.store.delete_order(STORE, 42)
    # An hourly pass cannot tell a deletion: the order is simply not listed.
    lab.sync(connection)
    assert lab.deleted(connection) == set()
    lab.sync(connection, kind="backfill", days=30)
    assert lab.deleted(connection) == {"42"}
    assert lab.summary(connection).json()["deleted_at_source"] == 1
    assert lab.evidence() == []
    created = [query for resource, query in lab.store.api_reads() if resource == "orders"]
    backfill = [query for query in created if query.get("sort_by") == "created_at-desc"]
    assert backfill and all("from_date" in query and "to_date" in query for query in backfill)
    # A backfill reads no order details.
    details = [resource for resource, _ in lab.store.api_reads() if resource.startswith("orders/")]
    assert len(details) == 2  # one probe for each of the two hourly passes


def test_b21_09_an_expired_pass_fails_and_the_next_run_starts_afresh(lab):
    w = lab.w
    later = now_utc() + timedelta(hours=1)
    for number in (51, 52):
        lab.order(number, updated_at=later)
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    # Each probe is newer than its pass start: the pass restarts twice, then fails.
    assert lab.runs(connection)[-1] == ("incremental", "failed", "permanent")
    lists = [query for resource, query in lab.store.api_reads() if resource == "orders"]
    assert [query["page"] for query in lists] == ["1", "1", "1"]
    assert lab.facts(connection) == {}
    for number in (51, 52):
        lab.store.update_order(STORE, number, updated_at=now_utc() - timedelta(minutes=10))
    reads = len(lab.store.api_reads())
    lab.sync(connection)
    assert lab.runs(connection)[-1] == ("incremental", "succeeded", None)
    # The next run starts a new pass: the store first, then page 1.
    assert lab.store.api_reads()[reads : reads + 2] == [
        ("store/info", {}),
        ("orders", {"page": "1", "per_page": "30", "sort_by": "updated_at-desc"}),
    ]
    assert lab.facts(connection) == {"51": "unconfirmed", "52": "unconfirmed"}


def test_b21_10_disconnect_erases_the_store(lab):
    w = lab.w
    lab.order(61)
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert lab.facts(connection) == {"61": "unconfirmed"}
    response = lab.browser("owner_a").post(lab.base(connection) + "/disconnect")
    assert response.status_code == 202, response.text
    lab.drain()
    assert lab.facts(connection) == {}
    with Session(w.db.migration) as session:
        row = session.get(ConnectorConnection, connection)
        # Salla documents no revocation call: the store's owner removes the app in Salla.
        assert (row.status, row.revocation_status) == ("disconnected", "unsupported")
        left = session.scalar(
            select(func.count())
            .select_from(ConnectorTokenSecret)
            .where(
                ConnectorTokenSecret.connection_id == connection,
                ConnectorTokenSecret.status != "destroyed",
            )
        )
        assert left == 0
    assert lab.store.installed(STORE)
    # The store can be connected again afterwards.
    assert lab.connect("owner_a", w.a, w.a1) != connection


def test_b21_11_store_reads_respect_roles_and_tenants(lab):
    w = lab.w
    lab.order(71)
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert lab.summary(connection).status_code == 200
    assert lab.summary(connection, "admin").status_code == 200
    assert lab.summary(connection, "analyst").status_code in (403, 404)
    assert lab.summary(connection, "viewer").status_code in (403, 404)
    assert lab.summary(connection, "owner_b", w.b, w.b1).status_code in (403, 404)
    assert lab.summary(connection, "owner_a", w.a, w.a2).status_code in (403, 404)
    other = lab.browser("owner_b").post(lab.base(connection, w.b, w.b1) + "/sync")
    assert other.status_code in (403, 404)


def test_b21_12_the_downgrade_refuses_stored_salla_rows(lab):
    lab.connect("owner_a", lab.w.a, lab.w.a1)
    with pytest.raises(RuntimeError, match="Salla"):
        command.downgrade(CONFIG, PREVIOUS)
    with lab.w.db.migration.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert version == HEAD


def test_b21_13_the_migration_round_trips_without_salla_rows(authenticated_world):
    db = authenticated_world.db

    def version() -> str:
        with db.migration.connect() as connection:
            return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()

    def columns() -> set[str]:
        with db.migration.connect() as connection:
            return {
                column["name"]
                for column in inspect(connection).get_columns("commerce_transactions")
            }

    assert version() == HEAD and "source_status" in columns()
    command.downgrade(CONFIG, PREVIOUS)
    try:
        assert version() == PREVIOUS and "source_status" not in columns()
    finally:
        command.upgrade(CONFIG, "head")
    assert version() == HEAD and "source_status" in columns()


# The twin models Salla's single-use refresh tokens (fact sheet section 1): the second use of
# one revokes the grant, so the tokens of the first refresh stop working.
# B2.1 merge review R054-01: an unusual answer fails its own run and never the worker's pass.
# A page that lists one order twice stores one row (the gated store step raised an
# IntegrityError at the reviewed head), and an order dated at the calendar's edge fails its run
# with invalid_answer while another store's run in the same worker pass succeeds (an
# OverflowError ended the pass at the reviewed head).
def test_b21_14_an_unusual_answer_fails_its_run_and_spares_the_worker(lab, monkeypatch):
    w = lab.w
    lab.order(1)
    lab.order(2, minutes_ago=50)
    answer = lab.store._live._transport
    edge = {"date": "9999-12-31 23:00:00.000000", "timezone_type": 1, "timezone": "-03:00"}
    mode = {"value": "doubled"}

    def unusual(method, url, headers, body):
        reply = answer(method, url, headers, body)
        data = reply.body.get("data") if isinstance(reply.body, dict) else None
        if not urlsplit(url).path.endswith("/orders") or not isinstance(data, list) or not data:
            return reply
        if mode["value"] == "doubled":
            data = [data[0], *data]
        else:
            data = [{**item, "date": edge} if item["id"] == 2 else item for item in data]
        pagination = {**reply.body["pagination"], "count": len(data)}
        return salla_api.Reply(
            reply.status, {**reply.body, "data": data, "pagination": pagination}, reply.headers
        )

    monkeypatch.setattr(lab.store._live, "_transport", unusual)
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert lab.runs(connection)[-1] == ("incremental", "succeeded", None)
    assert lab.facts(connection) == {"1": "unconfirmed", "2": "unconfirmed"}
    mode["value"] = "edge"
    lab.store.add_order(THIRD_STORE, 7, created_at=now_utc() - timedelta(minutes=40))
    other = lab.connect("owner_b", w.b, w.b1, THIRD_STORE)
    lab.sync(connection)
    assert lab.runs(connection)[-1] == ("incremental", "failed", "permanent")
    assert lab.runs(other)[-1] == ("incremental", "succeeded", None)
    assert lab.facts(other) == {"7": "unconfirmed"}
    assert lab.facts(connection) == {"1": "unconfirmed", "2": "unconfirmed"}


def test_b21_06_the_twin_revokes_a_grant_whose_refresh_token_is_used_twice(tmp_path):
    store = SyntheticSallaProvider(tmp_path / "twin-salla.sqlite3")
    store.define_store(STORE, name="Kit Salla Store")
    redirect = "https://localhost/connectors/oauth/callback"
    url = store.authorization_url(
        state="s" * 43, code_challenge=None, redirect_uri=redirect, scopes=()
    )
    code = dict(store.approve(url, store=STORE))["code"]
    grant = store.exchange(code=code, code_verifier=None, redirect_uri=redirect)
    assert grant.external_account_id == STORE and grant.refresh_token
    renewed = store.refresh(grant.refresh_token)
    with pytest.raises(ProviderError) as refused:
        store.refresh(grant.refresh_token)
    assert refused.value.provider_code == "invalid_grant"
    answer = store.answer(
        "GET",
        f"{salla_api.API_BASE}/store/info",
        {"Authorization": f"Bearer {renewed.access_token}"},
        None,
    )
    assert answer.status == 401
