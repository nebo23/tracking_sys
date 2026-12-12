"""Zid stores end to end on disposable PostgreSQL (specification 021-B2.2, D-127 WB-4, D-145).

Synthetic fixture: agency A connects the Zid store 556677 to client A1 through the Zid-shaped
twin, which keeps its stores, grants and orders in a SQLite file shared with the API. Flow C
(ZD-1): the connect starts in Connect, the twin's consent page names the store, and the exchange
binds the connection to the store's ID. Posting is gated (ZD-2): every order is recorded and
nothing posts. There is no webhook (ZD-3). Nothing contacts Zid, and every identity, store, token
and order is synthetic.
"""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.commerce import zid_api
from app.commerce.salla_api import Reply
from app.config import BACKEND_ROOT
from app.connectors.synthetic_salla import SyntheticSallaProvider
from app.connectors.synthetic_zid import SyntheticZidProvider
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

STORE = "556677"
OTHER_STORE = "556678"
THIRD_STORE = "556679"
PROVIDER = "synthetic_zid"
CONFIG = Config(str(BACKEND_ROOT / "alembic.ini"))
HEAD = "0052_zid_commerce"
PREVIOUS = "0051_manychat_referrals"


@pytest.fixture
def lab(authenticated_world, api, tmp_path):
    w = authenticated_world
    state = tmp_path / "synthetic-provider.sqlite3"
    config = api.config.model_copy(update={"connector_synthetic_state": state})
    store = SyntheticZidProvider(
        state.with_name(state.stem + "-zid" + state.suffix), config.connector_redirect_uri
    )
    salla = SyntheticSallaProvider(state.with_name(state.stem + "-salla" + state.suffix))
    store.define_store(STORE, title="Kit Zid Store")
    store.define_store(OTHER_STORE, title="Other Zid Store")
    store.define_store(THIRD_STORE, title="Third Zid Store", zone="Africa/Cairo")
    clients: dict[str, object] = {}

    def browser(name):
        if name not in clients:
            client = api.new_client(config)
            api.login(client, f"{name}@example.test")
            clients[name] = client
        return clients[name]

    def start(name, agency, client_id, provider=PROVIDER):
        response = browser(name).post(
            f"/agencies/{agency}/clients/{client_id}/connections", json={"provider": provider}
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
        return process_connectors(w.db.runtime, config, {PROVIDER: store, "synthetic_salla": salla})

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
                row.transaction_ref.removeprefix("zid:order:"): row
                for row in session.scalars(
                    select(CommerceTransaction).where(
                        CommerceTransaction.connection_id == connection_id
                    )
                )
            }

    def facts(connection_id):
        return {ref: row.outcome for ref, row in rows(connection_id).items()}

    def evidence():
        with Session(w.db.migration) as session:
            return list(
                session.scalars(select(RevenueEvidence).where(RevenueEvidence.client_id == w.a1))
            )

    def order(number, *, minutes_ago=60, account=STORE, **values):
        moment = now_utc() - timedelta(minutes=minutes_ago)
        values.setdefault("created_at", moment)
        return store.add_order(account, number, **values)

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

    def active(connection_id):
        with Session(w.db.migration) as session:
            return {
                (secret.kind, secret.version)
                for secret in session.scalars(
                    select(ConnectorTokenSecret).where(
                        ConnectorTokenSecret.connection_id == connection_id,
                        ConnectorTokenSecret.status == "active",
                    )
                )
            }

    def expire_access(connection_id, remaining="29 days"):
        with w.db.migration.begin() as connection:
            connection.execute(
                text(
                    "UPDATE connector_token_secrets SET provider_expires_at = "
                    "now() + CAST(:remaining AS interval) WHERE connection_id = :id "
                    "AND kind = 'access_token' AND status = 'active'"
                ),
                {"id": connection_id, "remaining": remaining},
            )

    def coverage(connection_id):
        with w.db.migration.connect() as connection:
            return connection.execute(
                text(
                    "SELECT covered_from, complete_through FROM connector_checkpoints "
                    "WHERE connection_id = :id AND stream = 'orders'"
                ),
                {"id": connection_id},
            ).one()

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        store=store,
        salla=salla,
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
        evidence=evidence,
        order=order,
        runs=runs,
        row=row,
        active=active,
        expire_access=expire_access,
        coverage=coverage,
    )


def lists(lab):
    return [
        query for resource, query in lab.store.api_reads() if resource == "managers/store/orders"
    ]


def test_b22_01_orders_are_recorded_gated_and_post_nothing(lab):
    w = lab.w
    lab.order(1)
    lab.order(2, method="zid_cod")
    lab.order(3, status="pending", method="bank_transfer")
    lab.order(4, status="partially_refunded")
    lab.order(5, method="a_new_gateway")
    lab.order(6, currency="ZZZ")
    lab.order(7, currency=None)
    lab.order(8, status="refunded", minutes_ago=50)
    connection = lab.connect("owner_a", w.a, w.a1)
    shown = lab.row(connection)
    # Zid states no store type, so none is kept.
    assert (shown.external_account_id, shown.account_label, shown.account_kind) == (
        STORE,
        "Kit Zid Store",
        None,
    )
    lab.drain()
    assert lab.facts(connection) == {
        "1": "unconfirmed",
        "2": "unconfirmed",
        "3": "unconfirmed",
        "4": "unsupported",
        "5": "unsupported",
        "6": "unsupported_currency",
        "7": "unsupported_currency",
        "8": "unconfirmed",
    }
    stored = lab.rows(connection)
    assert {ref: item.source_status for ref, item in stored.items()} == {
        "1": "paid",
        "2": "paid",
        "3": "pending",
        "4": None,
        "5": "paid",
        "6": "paid",
        "7": "paid",
        "8": "refunded",
    }
    assert all(item.amount_minor is None and item.evidence_id is None for item in stored.values())
    assert lab.evidence() == []
    summary = lab.summary(connection).json()
    assert summary["store"] == {
        "domain": None,
        "store_id": STORE,
        "name": "Kit Zid Store",
        "development": False,
        "kind": None,
    }
    assert summary["gated"] is True and summary["gateways"] == []
    assert summary["outcomes"] == {
        "unconfirmed": 4,
        "unsupported": 2,
        "unsupported_currency": 2,
    }
    assert summary["webhook"] is None and summary["deleted_at_source"] == 0
    refused = lab.browser("owner_a").put(
        lab.base(connection) + "/commerce/gateways",
        json={"gateway": "zidpay", "authority": "store"},
    )
    assert (refused.status_code, refused.json()) == (404, {"error": "gateway_not_found"})
    with Session(w.db.migration) as session:
        assert session.scalar(select(func.count()).select_from(CommerceGateway)) == 0
    report = lab.browser("owner_a").get(f"/agencies/{w.a}/clients/{w.a1}/revenue").json()
    assert report["verified"]["totals"] == [] and report["declared"]["totals"] == []
    # The exchange reads the store and proves the orders scope with one order; the hourly pass
    # reads the store once and one window.
    assert [resource for resource, _ in lab.store.api_reads()] == [
        "managers/account/store",
        "managers/store/orders",
        "managers/account/store",
        "managers/store/orders",
    ]
    probe, window = lists(lab)
    assert probe == {"page": "1", "per_page": "1", "payload_type": "simple"}
    assert (window["per_page"], window["date_attribute"]) == ("100", "updated_at")


# No amount, customer or total of an order, and no token, reaches the database.
def test_b22_02_nothing_outside_the_allow_list_is_stored(lab):
    lab.order(1, raw={"order_total": "98765.43", "note": "Qwertyuiop"})
    connection = lab.connect("owner_a", lab.w.a, lab.w.a1)
    lab.drain()
    assert lab.facts(connection) == {"1": "unconfirmed"}
    with lab.w.db.migration.connect() as db:
        tables = db.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).scalars()
        dumped = "\n".join(
            json.dumps(list(row), default=str)
            for table in list(tables)
            for row in db.execute(text(f'SELECT * FROM "{table}"'))
        )
    for word in ("98765.43", "Qwertyuiop", "buyer@example.invalid", "szd_"):
        assert word not in dumped, word


def test_b22_03_a_connect_needs_both_reads_and_one_live_connection_per_store(lab):
    w = lab.w
    lab.store.set_behavior("orders_scope", "missing")
    url = lab.start("owner_a", w.a, w.a1)
    assert lab.callback("owner_a", lab.store.approve(url, store=STORE)) == {
        "error": "scopes_missing"
    }
    lab.store.set_behavior("orders_scope", "ok")
    for refusal in ("scope_missing", "consent_pending", "permission_removed"):
        lab.store.set_behavior("session", refusal)
        url = lab.start("owner_a", w.a, w.a1)
        assert lab.callback("owner_a", lab.store.approve(url, store=STORE)) == {
            "error": "scopes_missing"
        }, refusal
    lab.store.set_behavior("session", "ok")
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
    with Session(w.db.migration) as session:
        live = session.scalar(
            select(func.count())
            .select_from(ConnectorConnection)
            .where(ConnectorConnection.external_account_id == STORE)
        )
    assert live == 1
    analyst = lab.browser("analyst").post(
        f"/agencies/{w.a}/clients/{w.a1}/connections", json={"provider": PROVIDER}
    )
    assert analyst.status_code in (403, 404)
    assert lab.row(connection).status == "active"


def test_b22_04_a_removed_app_asks_for_a_reconnect_to_the_same_store(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    lab.store.uninstall(STORE)
    lab.sync(connection)
    assert lab.row(connection).status == "reconnect_required"
    url = lab.browser("owner_a").post(lab.base(connection) + "/reconnect").json()
    assert lab.callback(
        "owner_a", lab.store.approve(url["authorization_url"], store=THIRD_STORE)
    ) == {"error": "account_mismatch"}
    url = lab.browser("owner_a").post(lab.base(connection) + "/reconnect").json()
    result = lab.callback("owner_a", lab.store.approve(url["authorization_url"], store=STORE))
    assert result.get("result") == "reconnected", result
    lab.order(21, minutes_ago=5)
    lab.sync(connection)
    assert lab.row(connection).status == "active"
    assert lab.facts(connection) == {"21": "unconfirmed"}


# The refresh runs 30 days before the access ends, so one year of refresh life never passes
# unused for a store that is read; it saves the three rotated tokens together.
def test_b22_05_a_refresh_runs_ahead_and_a_refused_one_asks_to_reconnect(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    refreshes = lambda: lab.store.calls().count(("refresh", "ok"))  # noqa: E731
    lab.expire_access(connection, "31 days")
    lab.sync(connection)
    assert refreshes() == 0
    lab.expire_access(connection)
    lab.sync(connection)
    assert refreshes() == 1
    assert lab.active(connection) == {("access_token", 2), ("refresh_token", 2)}
    lab.sync(connection)
    assert refreshes() == 1 and lab.row(connection).status == "active"
    # Tokens that were not refreshed for 300 days are, long before the refresh token's year ends.
    with w.db.migration.begin() as db:
        db.execute(
            text(
                "UPDATE connector_token_secrets "
                "SET last_refreshed_at = last_refreshed_at - interval '301 days' "
                "WHERE connection_id = :id AND status = 'active'"
            ),
            {"id": connection},
        )
    lab.sync(connection)
    assert refreshes() == 2
    for refusal in ("invalid_grant", "invalid_request"):
        lab.store.set_behavior("refresh", refusal)
        lab.expire_access(connection)
        lab.sync(connection)
        assert lab.row(connection).status == "reconnect_required", refusal
        lab.store.set_behavior("refresh", "ok")
        url = lab.browser("owner_a").post(lab.base(connection) + "/reconnect").json()
        result = lab.callback("owner_a", lab.store.approve(url["authorization_url"], store=STORE))
        assert result.get("result") == "reconnected", result


# A withdrawn consent, an ended session and a removed store each ask for a reconnect after one
# refresh at most; a subscription that ended and an outage are tried again later.
@pytest.mark.parametrize(
    "refusal",
    ["expired", "scope_missing", "consent_pending", "permission_removed", "store_missing"],
)
def test_b22_06_a_withdrawn_access_asks_for_a_reconnect_once(lab, refusal):
    connection = lab.connect("owner_a", lab.w.a, lab.w.a1)
    lab.drain()
    lab.store.set_behavior("session", refusal)
    lab.sync(connection)
    row = lab.row(connection)
    assert (row.status, row.status_reason) == ("reconnect_required", "provider_revoked")
    assert lab.store.calls().count(("refresh", "ok")) <= 1
    calls = len(lab.store.calls())
    lab.drain()
    assert len(lab.store.calls()) == calls


def test_b22_07_an_inactive_store_waits_and_there_is_no_webhook_route(lab):
    w = lab.w
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    lab.store.set_behavior("session", "inactive")
    lab.browser("owner_a").post(lab.base(connection) + "/sync")
    lab.worker()
    assert lab.row(connection).status == "active"
    assert lab.runs(connection)[-1][1] == "queued"
    for provider in (PROVIDER, "zid"):
        refused = lab.api.new_client(lab.config).post(
            f"/connectors/webhooks/{provider}", content=b'{"event":"order.create"}'
        )
        assert refused.status_code == 404, provider


def test_b22_08_a_backfill_extends_one_unbroken_span(lab):
    now = now_utc()
    for number, days in ((41, 80), (42, 45), (43, 10), (44, 3)):
        lab.store.add_order(STORE, number, created_at=now - timedelta(days=days))
    connection = lab.connect("owner_a", lab.w.a, lab.w.a1)
    lab.drain()
    # The first pass reads a day of updates; older orders arrive with the history.
    assert lab.facts(connection) == {}
    first = lab.coverage(connection)
    lab.sync(connection, kind="backfill", days=30)
    assert set(lab.facts(connection)) == {"43", "44"}
    second = lab.coverage(connection)
    assert second.covered_from == first.covered_from - timedelta(days=30)
    assert second.complete_through == first.complete_through
    lab.sync(connection, kind="backfill", days=60)
    assert set(lab.facts(connection)) == {"41", "42", "43", "44"}
    assert {query["date_attribute"] for query in lists(lab)[2:]} == {"created_at"}
    assert lab.evidence() == []


def test_b22_09_full_windows_split_and_a_cut_run_resumes(lab):
    now = now_utc().replace(microsecond=0)
    lab.store.add_orders(
        STORE, 1001, 450, start=now - timedelta(hours=20), end=now - timedelta(hours=1)
    )
    connection = lab.connect("owner_a", lab.w.a, lab.w.a1)
    # The third list read is throttled: the run waits and resumes at its first incomplete window.
    lab.store.set_behavior("fetch_script", "ok,ok,rate_limited:90")
    lab.drain()
    assert lab.runs(connection)[-1] == ("incremental", "queued", "rate_limited")
    before = len(lists(lab))
    lab.drain()
    assert len(lists(lab)) == before
    with lab.w.db.migration.begin() as db:
        db.execute(
            text(
                "UPDATE connector_sync_runs SET not_before = now() "
                "WHERE connection_id = :id AND status = 'queued'"
            ),
            {"id": connection},
        )
    lab.drain()
    assert lab.runs(connection)[-1][:2] == ("incremental", "succeeded")
    assert set(lab.facts(connection)) == {str(number) for number in range(1001, 1451)}
    assert {query["page"] for query in lists(lab)} == {"1"}
    reads = len(lists(lab))
    # The next hourly pass starts half an hour below its watermark and reads one quiet window.
    lab.sync(connection)
    assert len(lists(lab)) == reads + 1


def test_b22_10_disconnect_erases_the_store(lab):
    w = lab.w
    lab.order(61)
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    assert lab.facts(connection) == {"61": "unconfirmed"}
    response = lab.browser("owner_a").post(lab.base(connection) + "/disconnect")
    assert response.status_code == 202, response.text
    lab.drain()
    assert lab.facts(connection) == {}
    row = lab.row(connection)
    # Zid documents no revocation by the app: the store's owner removes the app in Zid.
    assert (row.status, row.revocation_status) == ("disconnected", "unsupported")
    assert lab.active(connection) == set()
    assert lab.connect("owner_a", w.a, w.a1) != connection


def test_b22_11_store_reads_respect_roles_and_tenants(lab):
    w = lab.w
    lab.order(71)
    lab.order(72, account=OTHER_STORE)
    connection = lab.connect("owner_a", w.a, w.a1)
    other = lab.connect("owner_b", w.b, w.b1, OTHER_STORE)
    lab.drain()
    assert (set(lab.facts(connection)), set(lab.facts(other))) == ({"71"}, {"72"})
    assert lab.summary(connection).status_code == 200
    assert lab.summary(connection, "admin").status_code == 200
    assert lab.summary(connection, "analyst").status_code in (403, 404)
    assert lab.summary(connection, "viewer").status_code in (403, 404)
    assert lab.summary(connection, "owner_b", w.b, w.b1).status_code in (403, 404)
    assert lab.summary(connection, "owner_a", w.a, w.a2).status_code in (403, 404)
    foreign = lab.browser("owner_b").post(lab.base(connection, w.b, w.b1) + "/sync")
    assert foreign.status_code in (403, 404)


def version(db) -> str:
    with db.migration.connect() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def test_b22_12_the_downgrade_refuses_stored_zid_rows(lab):
    lab.connect("owner_a", lab.w.a, lab.w.a1)
    with pytest.raises(RuntimeError, match="Zid"):
        command.downgrade(CONFIG, PREVIOUS)
    assert version(lab.w.db) == HEAD


# The upgrade from the merged schema keeps a connected store of another kind with its facts, and
# main has one head.
def test_b22_13_the_migration_upgrades_a_database_with_stores(lab):
    w = lab.w
    assert ScriptDirectory.from_config(CONFIG).get_heads() == [HEAD]
    lab.salla.define_store("1305146709", name="Kit Salla Store", kind="live")
    lab.salla.add_order("1305146709", 5, created_at=now_utc() - timedelta(hours=1))
    url = lab.start("owner_a", w.a, w.a1, "synthetic_salla")
    result = lab.callback("owner_a", lab.salla.approve(url, store="1305146709"))
    salla = UUID(result["connection_id"])
    lab.drain()

    def stored():
        with w.db.migration.connect() as db:
            return db.execute(
                text(
                    "SELECT c.provider, c.status, t.transaction_ref, t.outcome, t.source_status "
                    "FROM connector_connections c JOIN commerce_transactions t "
                    "ON t.connection_id = c.id"
                )
            ).all()

    before = stored()
    assert [tuple(item) for item in before] == [
        ("synthetic_salla", "active", "salla:order:5", "unconfirmed", "completed")
    ]
    command.downgrade(CONFIG, PREVIOUS)
    try:
        assert version(w.db) == PREVIOUS and stored() == before
        with w.db.migration.connect() as db:
            assert (
                "zid"
                not in db.execute(
                    text(
                        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                        "WHERE conname = 'ck_commerce_transactions_valid_references'"
                    )
                ).scalar_one()
            )
    finally:
        command.upgrade(CONFIG, "head")
    assert version(w.db) == HEAD and stored() == before
    # The restored schema accepts a Zid store, and the erasure still serves the Salla one.
    lab.order(81)
    assert set(lab.facts(_connected(lab))) == {"81"}
    assert lab.browser("owner_a").post(lab.base(salla) + "/disconnect").status_code == 202
    lab.drain()
    assert [item.provider for item in stored()] == [PROVIDER]


def _connected(lab):
    connection = lab.connect("owner_a", lab.w.a, lab.w.a1)
    lab.drain()
    return connection


# R054-01 from the first line: each unusual value fails only its own run, with its own error,
# while another store's run in the same worker pass succeeds. Nothing of the answer reaches the
# database as a refused row.
UNUSUAL = {
    "order id": ({"id": "9" * 40}, "permanent"),
    "order number": ({"id": 10**40}, "permanent"),
    "payment status": ({"payment_status": "x" * 300}, "permanent"),
    "method": ({"payment": {"method": {"code": "ك" * 70}}}, "permanent"),
    "currency": ({"currency_code": "sar\u0000"}, "permanent"),
    "created": ({"created_at": "0001-01-01 00:00:00"}, "permanent"),
    "updated": ({"updated_at": "9999-12-31 23:59:59"}, "permanent"),
    "date": ({"updated_at": "2026-12-12T10:00:00Z"}, "permanent"),
    "store": ({"store_id": 1}, "permanent"),
    "no payment": ({"payment": []}, "permanent"),
}


@pytest.mark.parametrize("name", [*UNUSUAL, "body", "count", "zone", "retry-after"])
def test_b22_14_an_unusual_answer_fails_its_run_and_spares_the_worker(lab, monkeypatch, name):
    w = lab.w
    lab.order(1)
    connection = lab.connect("owner_a", w.a, w.a1)
    other = lab.connect("owner_b", w.b, w.b1, OTHER_STORE)
    lab.drain()
    assert lab.facts(connection) == {"1": "unconfirmed"}
    lab.order(2, minutes_ago=5)
    lab.order(3, minutes_ago=5, account=OTHER_STORE)
    answer = lab.store._live._transport
    # The other store's reads are told apart by their orders, so only one store is unusual.
    expected = "permanent"

    def unusual(method, url, headers, body):
        reply = answer(method, url, headers, body)
        data = reply.body if isinstance(reply.body, dict) else {}
        if name == "zone":
            store = data.get("store")
            if isinstance(store, dict) and store.get("id") == int(STORE):
                return Reply(200, {**data, "store": {**store, "timezone": "Nowhere/None"}}, {})
            return reply
        items = data.get("orders")
        if not isinstance(items, list) or not any(item["id"] == 2 for item in items):
            return reply
        if name == "body":
            return Reply(200, ["not", "an", "object"], {})
        if name == "count":
            return Reply(200, {**data, "grand_total": 0}, {})
        if name == "retry-after":
            return Reply(429, {}, {"retry-after": "9" * 5000})
        changes = UNUSUAL[name][0]
        found = [{**item, **changes} if item["id"] == 2 else item for item in items]
        return Reply(200, {**data, "orders": found}, {})

    monkeypatch.setattr(lab.store._live, "_transport", unusual)
    for browser, agency, client_id, item in (
        ("owner_a", w.a, w.a1, connection),
        ("owner_b", w.b, w.b1, other),
    ):
        queued = lab.browser(browser).post(lab.base(item, agency, client_id) + "/sync")
        assert queued.status_code == 202, queued.text
    lab.worker()
    lab.worker()
    if name == "retry-after":
        # The wait falls back to a minute: the run is queued again, not failed.
        assert lab.runs(connection)[-1][1] == "queued"
    else:
        assert lab.runs(connection)[-1] == ("incremental", "failed", expected)
    assert lab.runs(other)[-1] == ("incremental", "succeeded", None)
    assert lab.facts(connection) == {"1": "unconfirmed"}
    assert lab.facts(other) == {"3": "unconfirmed"}
    assert lab.row(connection).status == "active"


# Cairo's clocks went back on 2026-10-29: an order updated in the second 23:30 is read in its
# window and keeps the earliest instant of its date (D-142).
def test_b22_15_a_repeated_local_hour_keeps_the_earliest_instant(lab):
    later = datetime(2026, 10, 29, 21, 30, tzinfo=UTC)
    lab.store.set_behavior("clock", (later + timedelta(minutes=30)).isoformat())
    lab.store.add_order(THIRD_STORE, 9, created_at=later)
    connection = lab.connect("owner_a", lab.w.a, lab.w.a1, THIRD_STORE)
    lab.drain()
    row = lab.rows(connection)["9"]
    assert row.processed_at == later - timedelta(hours=1)


# An order read again after its status changed keeps one row with its new status.
def test_b22_16_a_changed_order_keeps_one_row(lab):
    lab.order(1, status="pending", method="zid_cod", minutes_ago=30)
    connection = _connected(lab)
    assert lab.rows(connection)["1"].source_status == "pending"
    created = now_utc() - timedelta(minutes=30)
    lab.order(1, method="zid_cod", created_at=created, updated_at=now_utc())
    lab.sync(connection)
    row = lab.rows(connection)
    assert list(row) == ["1"]
    assert (row["1"].source_status, row["1"].outcome) == ("paid", "unconfirmed")
    assert lab.evidence() == []


# The authorize address of the live adapter and the twin differ only in their host, and the
# state binds the store to the client and the browser that started (ZD-1, flow C).
def test_b22_17_the_state_binds_the_store_to_its_client_and_browser(lab):
    w = lab.w
    url = lab.start("owner_a", w.a, w.a1)
    query = parse_qs(urlsplit(url).query)
    assert set(query) == {"client_id", "redirect_uri", "response_type", "state"}
    assert zid_api.AUTHORIZE_URL.startswith("https://oauth.zid.sa/")
    items = lab.store.approve(url, store=STORE)
    # Another signed-in browser cannot use the answer, and a used state opens nothing.
    assert "error" in lab.callback("owner_b", items)
    with Session(w.db.migration) as session:
        assert session.scalar(select(func.count()).select_from(ConnectorConnection)) == 0
