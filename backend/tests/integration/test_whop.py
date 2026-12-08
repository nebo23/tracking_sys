"""Specification 021-A6.2 Whop payment sources on disposable PostgreSQL (D-122 GP-04, WA-8).

An Owner or Admin adds a Whop source bound to one business (biz_) and one environment, with the
webhook's ws_ secret and an Account API key, both sealed. Whop's Standard Webhooks events become
revenue evidence:
- a paid payment is a sale;
- a succeeded refund adjusts its own payment;
- a dispute is held until it closes, and only a lost one posts a chargeback;
- every event of a sandbox source posts nothing;
- an event or payment of another business posts nothing.
The key reads back a bounded window of payments, mapped exactly as payment.succeeded, so nothing
posts twice, and its answer names why each payment that was not counted was left out (O-4). Every
case asserts stored rows, and the money cases also the revenue reads. Synthetic values only;
nothing calls Whop.
"""
# ruff: noqa: F811

import json
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from stripe_api import KEY as STRIPE_KEY
from stripe_api import SECRET as STRIPE_SECRET
from test_commerce_shopify import lab as shop_lab  # noqa: F401  (fixture)
from whop_api import (
    BUSINESS,
    CREATED,
    KEY,
    OTHER_BUSINESS,
    SANDBOX_KEY,
    SECRET,
    FakeWhop,
    dispute,
    event,
    payment,
    refund,
    sign,
)

from app.config import BACKEND_ROOT
from app.models import (
    AuditEvent,
    PaymentCallbackDiagnostic,
    PaymentSource,
    PaymentSourceSecret,
    RevenueEvidence,
)

pytestmark = pytest.mark.integration
NEW_SECRET = "ws_synthetic-signing-0002"
NEW_KEY = "whop-synthetic-api-key-0002"
PAYMOB = {
    "provider": "paymob",
    "region": "egypt",
    "name": "Paymob",
    "hmac_secret": "p" * 20,
    "live_integration_ids": [1],
}


@pytest.fixture
def pay(authenticated_world, api):
    w = authenticated_world
    config = api.config.model_copy(
        update={
            "payments_whop_enabled": True,
            "payments_stripe_enabled": True,
            "payments_paymob_enabled": True,
        }
    )
    clients: dict[str, object] = {}

    def browser(name="owner_a", settings=None):
        key = f"{name}:{id(settings)}"
        if key not in clients:
            client = api.new_client(settings or config)
            api.login(client, f"{name}@example.test")
            clients[key] = client
        return clients[key]

    def sources(client_id=None, agency_id=None):
        return f"/agencies/{agency_id or w.a}/clients/{client_id or w.a1}/payment-sources"

    def add(user="owner_a", client_id=None, **extra):
        body = {
            "name": "Whop shop",
            "business_id": BUSINESS,
            "environment": "live",
            "webhook_secret": SECRET,
            "api_key": KEY,
            **extra,
        }
        return browser(user).post(sources(client_id) + "/whop", json=body)

    public = api.new_client(config)
    live_reader = FakeWhop()
    live_reader.payments = [payment(n) for n in range(1, 51)]
    public.app.state.whop_transport = live_reader

    def deliver(source, body, secret=SECRET, at=None, headers=None, settings=None, message=None):
        raw = json.dumps(body).encode()
        client = public if settings is None else api.new_client(settings)
        # Every live confirmation goes to the fake production API, never to Whop.
        client.app.state.whop_transport = live_reader
        signed = sign(raw, secret, at, message) if headers is None else headers
        return client.post(
            source["callback_path"],
            content=raw,
            headers={"Content-Type": "application/json", **signed},
        )

    def reconcile(source, fake, days=30, name="owner_a"):
        client = browser(name)
        client.app.state.whop_transport = fake
        return client.post(sources() + f"/{source['id']}/reconcile", json={"days": days})

    def evidence():
        with Session(w.db.migration, expire_on_commit=False) as session:
            return list(
                session.scalars(
                    select(RevenueEvidence)
                    .where(RevenueEvidence.intake == "whop")
                    .order_by(RevenueEvidence.sequence)
                )
            )

    def diagnostics():
        with Session(w.db.migration) as session:
            return [
                (row.outcome, row.reason)
                for row in session.scalars(
                    select(PaymentCallbackDiagnostic).order_by(
                        PaymentCallbackDiagnostic.received_at
                    )
                )
            ]

    # The 007 ledger read and the 016-A revenue report of client A1, in USD minor units.
    def ledger():
        answer = browser().get(f"/agencies/{w.a}/clients/{w.a1}/revenue")
        assert answer.status_code == 200, answer.text
        return {item["currency"]: item for item in answer.json()["verified"]["totals"]}

    def report():
        start = (CREATED - timedelta(days=1)).date().isoformat()
        end = datetime.now(UTC).date().isoformat()
        answer = browser().get(
            f"/agencies/{w.a}/clients/{w.a1}/reports/revenue?start={start}&end={end}"
        )
        assert answer.status_code == 200, answer.text
        return {
            item["currency"]: item
            for item in answer.json()["totals"]
            if item["block"] == "verified" and item["period"] == "current"
        }

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        browser=browser,
        sources=sources,
        add=add,
        deliver=deliver,
        reconcile=reconcile,
        live_reader=live_reader,
        evidence=evidence,
        diagnostics=diagnostics,
        ledger=ledger,
        report=report,
    )


def _source(pay, **extra):
    created = pay.add(**extra)
    assert created.status_code == 201, created.text
    return created.json()


def test_a62_01_a_source_binds_its_business_and_seals_both_secrets(pay):
    created = pay.add()
    assert created.status_code == 201, created.text
    source = created.json()
    assert (
        source["provider"],
        source["region"],
        source["live_integration_ids"],
        source["account_ref"],
        source["environment"],
    ) == ("whop", "global", [], BUSINESS, "live")
    assert source["callback_path"].startswith("/payments/whop/callback/ppk_")
    assert SECRET not in created.text and KEY not in created.text
    with Session(pay.w.db.migration) as session:
        rows = session.scalars(select(PaymentSourceSecret)).all()
        assert sorted(row.purpose for row in rows) == ["read", "signing"]
        for row in rows:
            assert SECRET.encode() not in bytes(row.ciphertext)
            assert KEY.encode() not in bytes(row.ciphertext)
    listed = pay.browser().get(pay.sources())
    assert listed.status_code == 200 and SECRET not in listed.text and KEY not in listed.text
    [item] = listed.json()
    assert (item["account_ref"], item["environment"]) == (BUSINESS, "live")
    path = pay.sources() + f"/{source['id']}"
    for route, body in (
        ("/secret", {"hmac_secret": "x" * 20}),
        ("/stripe-keys", {"restricted_key": "rk_live_" + "N" * 16}),
    ):
        answer = pay.browser().put(path + route, json=body)
        assert (answer.status_code, answer.json()) == (409, {"error": "provider_mismatch"})
    # The business and the environment are fixed when the source is created.
    for change in ({"live_integration_ids": [1]}, {"environment": "sandbox"}, {"account_ref": "x"}):
        assert pay.browser().patch(path, json=change).status_code == 422
    for bad in (
        {"webhook_secret": "whsec_synthetic-signing-0001"},
        {"webhook_secret": "ws_short"},
        {"business_id": "company_1"},
        {"business_id": "biz_with-dash"},
        {"environment": "test"},
        {"api_key": "short"},
        {"api_key": "a key with spaces 0001"},
    ):
        assert pay.add(**bad).status_code == 422, bad
    # Paymob and Stripe sources carry no binding.
    paymob = pay.browser().post(pay.sources(), json=PAYMOB)
    assert paymob.status_code == 201, paymob.text
    assert (paymob.json()["account_ref"], paymob.json()["environment"]) == (None, None)


def test_a62_02_roles_tenants_the_switch_and_another_agency(pay):
    for name in ("analyst", "viewer", "owner_b"):
        assert pay.add(user=name).status_code in {403, 404}
    closed = pay.config.model_copy(update={"payments_whop_enabled": False})
    refused = pay.browser("owner_a", closed).post(
        pay.sources() + "/whop",
        json={
            "name": "Whop shop",
            "business_id": BUSINESS,
            "environment": "live",
            "webhook_secret": SECRET,
            "api_key": KEY,
        },
    )
    assert (refused.status_code, refused.json()) == (503, {"error": "payments_unavailable"})
    source = _source(pay)
    off = pay.deliver(source, event("payment.succeeded", payment(1)), settings=closed)
    assert (off.status_code, off.json()) == (503, {"error": "payments_unavailable"})
    # Agency B reads and changes nothing of agency A's source, through either agency's path.
    other = pay.browser("owner_b")
    mine = pay.sources()
    theirs = pay.sources(pay.w.b1, pay.w.b)
    for base in (mine, theirs):
        target = f"{base}/{source['id']}"
        assert other.patch(target, json={"status": "disabled"}).status_code in {403, 404}
        assert other.patch(target, json={"name": "Taken"}).status_code in {403, 404}
        assert other.put(target + "/whop-keys", json={"api_key": NEW_KEY}).status_code in {
            403,
            404,
        }
        assert other.post(target + "/reconcile", json={"days": 30}).status_code in {403, 404}
    assert other.get(mine).status_code in {403, 404}
    listed = other.get(theirs)
    assert listed.status_code == 200 and source["id"] not in listed.text
    with Session(pay.w.db.migration) as session:
        stored = session.get(PaymentSource, UUID(source["id"]))
        assert (stored.status, stored.name, stored.agency_id) == ("active", "Whop shop", pay.w.a)
        versions = session.scalars(
            select(PaymentSourceSecret.version).where(
                PaymentSourceSecret.source_id == UUID(source["id"])
            )
        ).all()
        assert sorted(versions) == [1, 1]
        assert session.scalar(select(PaymentSource.provider)) == "whop"


def test_a62_03_a_paid_payment_posts_once_whatever_repeats_it(pay):
    source = _source(pay)
    body = event("payment.succeeded", payment(1, total="125.00"), number=1)
    # Whop retries a delivery with the same webhook-id.
    for _ in range(2):
        assert pay.deliver(source, body).status_code == 200
    # A second event for the same payment carries another webhook-id.
    assert pay.deliver(source, event("payment.succeeded", payment(1), number=2)).status_code == 200
    # And the same payment read back stores nothing new.
    fake = FakeWhop()
    fake.payments = [payment(1)]
    read = pay.reconcile(source, fake)
    assert read.status_code == 200, read.text
    assert read.json()["outcomes"]["duplicate"] == 1 and read.json()["payments"] == 1
    [row] = pay.evidence()
    assert (
        row.kind,
        row.operation_id,
        row.amount_minor,
        row.currency,
        row.intake,
        row.intake_id,
    ) == ("sale", "pay_0000000000000001", 12500, "USD", "whop", UUID(source["id"]))
    assert pay.diagnostics() == [("stored", None), ("duplicate", None), ("duplicate", None)]
    with pay.w.db.migration.connect() as db:
        stored = json.dumps(
            [list(map(str, r)) for r in db.execute(text("SELECT * FROM revenue_evidence"))]
        )
        stored += json.dumps(
            [
                list(map(str, r))
                for r in db.execute(text("SELECT * FROM payment_callback_diagnostics"))
            ]
        )
    for value in (
        "buyer@example.test",
        "Synthetic Buyer",
        "user_SYNTHETIC",
        "mem_SYNTHETIC",
        "prod_SYNTHETIC",
        "synthetic-1",
    ):
        assert value not in stored
    # The money is counted once in the ledger read and in the revenue report.
    ledger = pay.ledger()["USD"]
    assert (ledger["captured"], ledger["net"]) == ("125.00", "125.00")
    assert pay.report()["USD"]["net"] == {"minor": 12500, "decimal": "125.00"}


def test_a62_04_signatures_keys_and_the_route(pay):
    source = _source(pay)
    body = event("payment.succeeded", payment(2))
    raw = json.dumps(body).encode()
    stale = int(time.time()) - 301
    valid = sign(raw)
    for headers in (
        sign(raw, "ws_synthetic-signing-9999"),
        sign(raw, SECRET, stale),
        {**valid, "webhook-signature": "v1a," + valid["webhook-signature"][3:]},
        {**valid, "webhook-id": "msg_other"},
        {key: value for key, value in valid.items() if key != "webhook-timestamp"},
        {},
    ):
        answer = pay.deliver(source, body, headers=headers)
        assert (answer.status_code, answer.json()) == (401, {"error": "invalid_signature"})
    # One valid v1 among several, as when Whop rolls a secret: both entries sign one ID and
    # one timestamp.
    stamp = int(time.time())
    current = sign(raw, SECRET, stamp, "msg_rolled")
    rolled = sign(raw, NEW_SECRET, stamp, "msg_rolled", current["webhook-signature"])
    assert pay.deliver(source, body, headers=rolled).status_code == 200
    # A Stripe or Paymob key on the Whop route, an unknown key and a disabled source: one 401.
    stripe_source = pay.browser().post(
        pay.sources() + "/stripe",
        json={"name": "Stripe", "webhook_secret": STRIPE_SECRET, "restricted_key": STRIPE_KEY},
    )
    paymob_source = pay.browser().post(pay.sources(), json=PAYMOB)
    assert stripe_source.status_code == paymob_source.status_code == 201
    keys = [
        item.json()["callback_path"].rsplit("/", 1)[1] for item in (stripe_source, paymob_source)
    ]
    for key in (*keys, "ppk_" + "z" * 43, "not-a-key"):
        target = {"callback_path": f"/payments/whop/callback/{key}"}
        assert pay.deliver(target, body).status_code == 401
    # Even signed with the Stripe source's own secret, the Whop route does not take its key.
    assert (
        pay.deliver(
            {"callback_path": f"/payments/whop/callback/{keys[0]}"}, body, STRIPE_SECRET
        ).status_code
        == 401
    )
    # The Whop source's key on the Stripe route is refused as well.
    whop_key = source["callback_path"].rsplit("/", 1)[1]
    assert (
        pay.deliver({"callback_path": f"/payments/stripe/callback/{whop_key}"}, body).status_code
        == 401
    )
    path = pay.sources() + f"/{source['id']}"
    assert pay.browser().patch(path, json={"status": "disabled"}).status_code == 200
    assert pay.deliver(source, event("payment.succeeded", payment(3))).status_code == 401
    assert [row.operation_id for row in pay.evidence()] == ["pay_0000000000000002"]


def test_a62_05_a_sandbox_source_and_another_business_post_nothing(pay):
    sandbox = _source(pay, name="Whop sandbox", environment="sandbox", api_key=SANDBOX_KEY)
    assert sandbox["environment"] == "sandbox"
    for body in (
        event("payment.succeeded", payment(4)),
        event("refund.created", refund(1, 4)),
        event("dispute.updated", dispute(1, 4, "lost")),
    ):
        assert pay.deliver(sandbox, body).status_code == 200
    fake = FakeWhop(SANDBOX_KEY, "sandbox")
    fake.payments = [payment(5)]
    read = pay.reconcile(sandbox, fake)
    assert read.status_code == 200, read.text
    assert read.json()["outcomes"]["test_mode"] == 1 and read.json()["reasons"] == []
    assert fake.calls[0][1].startswith("https://sandbox-api.whop.com/api/v1/payments?")
    live = _source(pay)
    for body in (
        event("payment.succeeded", payment(6), account=OTHER_BUSINESS),
        event("payment.succeeded", payment(7, account_id=OTHER_BUSINESS)),
        event("payment.pending", payment(8, status="pending")),
        event("membership.activated", {"id": "mem_1"}),
    ):
        assert pay.deliver(live, body).status_code == 200
    assert pay.evidence() == []
    assert pay.diagnostics() == [
        ("test_mode", None),
        ("test_mode", None),
        ("test_mode", None),
        ("unmapped", "account_mismatch"),
        ("unmapped", "account_mismatch"),
        ("not_posted", "pending"),
        ("unmapped", "unsupported_event"),
    ]
    # No verified revenue anywhere.
    assert pay.ledger() == {} and pay.report() == {}


def test_a62_06_refunds_adjust_their_own_payment_in_any_order_and_once(pay):
    source = _source(pay)
    # The refund arrives first; the ledger keeps it pending until its payment is stored.
    first = event("refund.created", refund(1, 7, amount="25.00"))
    assert pay.deliver(source, first).status_code == 200
    assert (
        pay.deliver(source, event("refund.updated", refund(2, 7, status="pending"))).status_code
        == 200
    )
    assert pay.deliver(source, event("payment.succeeded", payment(7))).status_code == 200
    # The same refund delivered again, and again in a later event: nothing new.
    assert pay.deliver(source, first).status_code == 200
    again = event("refund.updated", refund(1, 7, amount="25.00"), number=2)
    assert pay.deliver(source, again).status_code == 200
    rows = pay.evidence()
    assert [(row.kind, row.operation_id, row.parent_operation_id) for row in rows] == [
        ("refund", "rf_0000000000000001", "pay_0000000000000007"),
        ("sale", "pay_0000000000000007", None),
    ]
    assert pay.diagnostics()[-2:] == [("duplicate", None), ("duplicate", None)]
    ledger = pay.ledger()["USD"]
    assert (ledger["captured"], ledger["net"]) == ("125.00", "100.00")
    assert pay.report()["USD"]["net"] == {"minor": 10000, "decimal": "100.00"}


def test_a62_07_a_dispute_is_held_and_only_a_lost_one_is_a_chargeback(pay):
    source = _source(pay)
    assert pay.deliver(source, event("payment.succeeded", payment(8))).status_code == 200
    created = event("dispute.created", dispute(1, 8))
    won = event("dispute.updated", dispute(2, 8, "won"))
    lost = event("dispute.updated", dispute(3, 8, "lost"))
    for body in (created, won, lost, lost):
        assert pay.deliver(source, body).status_code == 200
    rows = pay.evidence()
    assert [(row.kind, row.parent_operation_id) for row in rows] == [
        ("sale", None),
        ("chargeback", "pay_0000000000000008"),
    ]
    assert pay.diagnostics()[1:] == [
        ("not_posted", "dispute_held"),
        ("not_posted", "dispute_closed"),
        ("stored", None),
        ("duplicate", None),
    ]
    ledger = pay.ledger()["USD"]
    assert (ledger["captured"], ledger["net"]) == ("125.00", "0.00")


def test_a62_08_replaced_keys_overlap_or_retire(pay):
    source = _source(pay)
    path = pay.sources() + f"/{source['id']}/whop-keys"
    assert pay.browser().put(path, json={}).status_code == 422
    replaced = pay.browser().put(path, json={"webhook_secret": NEW_SECRET, "api_key": NEW_KEY})
    assert replaced.status_code == 200, replaced.text
    assert NEW_SECRET not in replaced.text and NEW_KEY not in replaced.text
    pay.live_reader.key = NEW_KEY
    # The previous webhook secret stays valid for 24 hours; the new one works at once.
    assert pay.deliver(source, event("payment.succeeded", payment(9))).status_code == 200
    assert (
        pay.deliver(source, event("payment.succeeded", payment(10)), NEW_SECRET).status_code == 200
    )
    with Session(pay.w.db.migration) as session:
        rows = session.scalars(
            select(PaymentSourceSecret).order_by(PaymentSourceSecret.version)
        ).all()
        found = {(row.purpose, row.version): row.retires_at for row in rows}
    assert found[("signing", 1)] is not None and found[("signing", 2)] is None
    assert found[("read", 1)] is not None and found[("read", 2)] is None
    assert found[("read", 1)] < found[("signing", 1)]
    # The new key reads; the replaced one is retired.
    fake = FakeWhop(NEW_KEY)
    fake.payments = [payment(9)]
    assert pay.reconcile(source, fake).json()["outcomes"]["duplicate"] == 1
    stripe_source = pay.browser().post(
        pay.sources() + "/stripe",
        json={"name": "Stripe", "webhook_secret": STRIPE_SECRET, "restricted_key": STRIPE_KEY},
    )
    keys = pay.browser().put(
        pay.sources() + f"/{stripe_source.json()['id']}/whop-keys", json={"api_key": NEW_KEY}
    )
    assert (keys.status_code, keys.json()) == (409, {"error": "provider_mismatch"})


def test_a62_09_a_bounded_read_back_maps_payments_as_succeeded(pay):
    source = _source(pay)
    # One payment came by webhook already: the read finds it again and stores nothing new.
    assert pay.deliver(source, event("payment.succeeded", payment(11))).status_code == 200
    fake = FakeWhop()
    fake.payments = [
        *(payment(number) for number in range(11, 14)),
        payment(14, status="pending"),
        payment(15, account_id=OTHER_BUSINESS),
    ]
    answer = pay.reconcile(source, fake)
    assert answer.status_code == 200, answer.text
    result = answer.json()
    assert (result["payments"], result["charges"], result["refunds"], result["disputes"]) == (
        5,
        0,
        0,
        0,
    )
    assert result["outcomes"] == {
        "stored": 2,
        "duplicate": 1,
        "not_posted": 1,
        "unmapped": 1,
        "test_mode": 0,
    }
    # O-4 (D-136): the pending payment and the payment of another business say why.
    assert result["reasons"] == [
        {"outcome": "not_posted", "reason": "pending", "count": 1},
        {"outcome": "unmapped", "reason": "account_mismatch", "count": 1},
    ]
    assert result["truncated"] is False
    assert sorted(row.operation_id for row in pay.evidence()) == [
        "pay_0000000000000011",
        "pay_0000000000000012",
        "pay_0000000000000013",
    ]
    assert all(call[2]["Authorization"] == f"Bearer {KEY}" for call in fake.calls)
    assert all(call[1].startswith("https://api.whop.com/api/v1/") for call in fake.calls)
    # Once per source every ten minutes.
    again = pay.reconcile(source, fake)
    assert again.status_code == 429, again.text
    with Session(pay.w.db.migration) as session:
        assert session.scalar(
            select(AuditEvent.id).where(AuditEvent.action == "payment_source.reconciled")
        )


def test_a62_10_read_back_failures_bounds_and_inactive_sources(pay):
    refused = _source(pay)
    fake = FakeWhop()
    fake.fail_next(401)
    answer = pay.reconcile(refused, fake)
    assert (answer.status_code, answer.json()) == (409, {"error": "read_key_rejected"})
    throttled = _source(pay)
    fake.fail_next(429)
    answer = pay.reconcile(throttled, fake)
    assert (answer.status_code, answer.json()) == (503, {"error": "provider_unavailable"})
    endless = _source(pay)
    many = FakeWhop()
    many.endless = True
    answer = pay.reconcile(endless, many)
    assert answer.status_code == 200 and answer.json()["truncated"] is True
    assert len(many.calls) == 10
    days = pay.browser().post(pay.sources() + f"/{endless['id']}/reconcile", json={"days": 31})
    assert days.status_code == 422
    inactive = _source(pay)
    path = pay.sources() + f"/{inactive['id']}"
    assert pay.browser().patch(path, json={"status": "disabled"}).status_code == 200
    answer = pay.reconcile(inactive, FakeWhop())
    assert (answer.status_code, answer.json()) == (409, {"error": "source_inactive"})
    # Only the ten pages of the endless read posted: one paid payment each.
    assert len(pay.evidence()) == 10


def test_a62_11_a_whop_source_needs_the_overlap_confirmation_in_both_orders(shop_lab):
    lab, w = shop_lab, shop_lab.w
    settings = lab.config.model_copy(update={"payments_whop_enabled": True})
    lab.order(31, transactions=[{"kind": "SALE"}])
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    path = f"/agencies/{w.a}/clients/{w.a1}/payment-sources"
    body = {
        "name": "Whop shop",
        "business_id": BUSINESS,
        "environment": "live",
        "webhook_secret": SECRET,
        "api_key": KEY,
    }
    created = lab.browser("owner_a", settings).post(path + "/whop", json=body)
    assert created.status_code == 201, created.text
    refused = lab.gateway("owner_a", w.a, w.a1, connection, "shopify_payments", "store")
    assert (refused.status_code, refused.json()) == (
        409,
        {"error": "overlap_confirmation_required"},
    )
    confirmed = lab.gateway(
        "owner_a", w.a, w.a1, connection, "shopify_payments", "store", confirm_no_overlap=True
    )
    assert confirmed.status_code == 200, confirmed.text
    again = lab.browser("owner_a", settings).post(path + "/whop", json=body)
    assert (again.status_code, again.json()) == (409, {"error": "overlap_confirmation_required"})
    ok = lab.browser("owner_a", settings).post(
        path + "/whop", json={**body, "confirm_no_overlap": True}
    )
    assert ok.status_code == 201, ok.text


def test_a62_13_the_schema_binds_a_business_to_whop_sources_only(pay):
    _source(pay)
    assert pay.browser().post(pay.sources(), json=PAYMOB).status_code == 201
    # The database holds the binding even if the application did not (0045 valid_account_binding).
    for statement in (
        "UPDATE payment_sources SET account_ref = 'biz_X1' WHERE provider = 'paymob'",
        "UPDATE payment_sources SET environment = 'live' WHERE provider = 'paymob'",
        "UPDATE payment_sources SET environment = NULL WHERE provider = 'whop'",
        "UPDATE payment_sources SET account_ref = NULL WHERE provider = 'whop'",
        "UPDATE payment_sources SET account_ref = 'company_1' WHERE provider = 'whop'",
        "UPDATE payment_sources SET environment = 'test' WHERE provider = 'whop'",
    ):
        with pytest.raises(IntegrityError, match="valid_account_binding"):
            with pay.w.db.migration.begin() as db:
                db.execute(text(statement))


def test_a62_12_the_downgrade_refuses_stored_whop_state(pay):
    _source(pay)
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="Whop"):
        command.downgrade(config, "0044_stripe_payments")
    with Session(pay.w.db.migration) as session, session.begin():
        session.execute(update(PaymentSource).values(status="disabled"))
    with pay.w.db.migration.connect() as db:
        assert db.execute(text("SELECT count(*) FROM payment_sources")).scalar_one() == 1
        assert db.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            "0049_woocommerce_commerce"
        )


def test_a62_14_a_source_added_without_its_secret_waits_for_it_before_it_turns_on(pay):
    source = _source(pay, webhook_secret=None, environment="sandbox", api_key=SANDBOX_KEY)
    assert source["status"] == "disabled"
    assert source["callback_path"].startswith("/payments/whop/callback/ppk_")
    with Session(pay.w.db.migration) as session:
        purposes = session.scalars(
            select(PaymentSourceSecret.purpose).where(
                PaymentSourceSecret.source_id == UUID(source["id"])
            )
        ).all()
    assert purposes == ["read"]
    target = pay.sources() + "/" + source["id"]
    body = event("payment.succeeded", payment(1))
    # Nothing is received while the source has no secret and is off.
    assert pay.deliver(source, body).status_code == 401
    refused = pay.browser().patch(target, json={"status": "active"})
    assert (refused.status_code, refused.json()) == (409, {"error": "webhook_secret_required"})
    saved = pay.browser().put(target + "/whop-keys", json={"webhook_secret": SECRET})
    assert saved.status_code == 200, saved.text
    turned = pay.browser().patch(target, json={"status": "active"})
    assert (turned.status_code, turned.json()["status"]) == (200, "active")
    assert pay.deliver(source, body).status_code == 200
    assert pay.diagnostics() == [("test_mode", None)] and pay.evidence() == []


def test_a62_15_a_live_source_with_a_key_that_production_refuses_posts_nothing_until_fixed(pay):
    source = _source(pay, webhook_secret=None, api_key=SANDBOX_KEY)
    target = pay.sources() + "/" + source["id"]
    assert (
        pay.browser().put(target + "/whop-keys", json={"webhook_secret": SECRET}).status_code == 200
    )
    assert pay.browser().patch(target, json={"status": "active"}).status_code == 200
    body = event("payment.succeeded", payment(1))
    refused = pay.deliver(source, body)
    assert (refused.status_code, refused.json()) == (503, {"error": "read_key_rejected"})
    assert pay.evidence() == [] and pay.diagnostics() == []
    assert pay.browser().put(target + "/whop-keys", json={"api_key": KEY}).status_code == 200
    assert pay.deliver(source, body).status_code == 200
    assert len(pay.evidence()) == 1


def test_a62_16_a_live_sale_is_read_through_and_posts_once_across_an_outage(pay):
    source = _source(pay)
    calls = len(pay.live_reader.calls)
    # The signed event says 999.00; production's copy says 125.00, and production decides.
    body = event("payment.succeeded", payment(5, total="999.00"))
    pay.live_reader.fail_next(503)
    outage = pay.deliver(source, body)
    assert (outage.status_code, outage.json()) == (503, {"error": "provider_unavailable"})
    assert pay.evidence() == [] and pay.diagnostics() == []
    # Whop delivers the same event again; the retry posts once, and later retries store nothing.
    for _ in range(3):
        assert pay.deliver(source, body).status_code == 200
    [row] = pay.evidence()
    assert (row.kind, row.operation_id, row.amount_minor) == ("sale", "pay_0000000000000005", 12500)
    assert pay.diagnostics() == [("stored", None), ("duplicate", None), ("duplicate", None)]
    requests = pay.live_reader.calls[calls:]
    assert len(requests) == 4
    assert all(url.endswith("/api/v1/payments/pay_0000000000000005") for _, url, _ in requests)
    assert all(headers["Api-Version-Date"] == "2026-12-04-1" for _, _, headers in requests)
    # The read-back finds the same delivery.
    fake = FakeWhop()
    fake.payments = [payment(5)]
    assert pay.reconcile(source, fake).json()["outcomes"]["duplicate"] == 1
    ledger = pay.ledger()["USD"]
    assert (ledger["captured"], ledger["net"]) == ("125.00", "125.00")
    assert pay.report()["USD"]["net"] == {"minor": 12500, "decimal": "125.00"}


def test_a62_17_a_payment_unknown_to_production_or_of_another_business_posts_nothing(pay):
    source = _source(pay)
    pay.live_reader.payments.append(payment(60, account_id=OTHER_BUSINESS))
    for body in (
        event("payment.succeeded", payment(99)),  # 404 in production
        event("payment.succeeded", payment(60)),  # production names another business
        event("refund.created", refund(1, 98)),  # the parent payment is unknown
        event("dispute.updated", dispute(1, 60, "lost")),  # the parent is another business's
    ):
        assert pay.deliver(source, body).status_code == 200
    assert pay.evidence() == []
    # With the source's key, a 404 and another business's copy both mean that the payment is not
    # a live payment of the source's business.
    assert pay.diagnostics() == [("unmapped", "account_mismatch")] * 4
    assert pay.ledger() == {}


def test_a62_18_sandbox_events_never_reach_production(pay):
    sandbox = _source(pay, environment="sandbox", api_key=SANDBOX_KEY)
    calls = len(pay.live_reader.calls)
    for body in (
        event("payment.succeeded", payment(7)),
        event("refund.created", refund(1, 7)),
        event("dispute.updated", dispute(1, 7, "lost")),
    ):
        assert pay.deliver(sandbox, body).status_code == 200
    assert len(pay.live_reader.calls) == calls
    assert pay.evidence() == [] and pay.diagnostics() == [("test_mode", None)] * 3


def test_a62_19_an_event_of_another_api_version_posts_nothing(pay):
    source = _source(pay)
    calls = len(pay.live_reader.calls)
    older = event("payment.succeeded", payment(8), version="2026-08-14")
    unpinned = event("payment.succeeded", payment(8))
    del unpinned["api_version_date"]
    for body in (older, unpinned):
        assert pay.deliver(source, body).status_code == 200
    assert pay.diagnostics() == [("unmapped", "unsupported_event")] * 2
    assert pay.evidence() == [] and len(pay.live_reader.calls) == calls


def test_a62_21_a_refund_that_fails_after_it_succeeded_stays_posted(pay):
    # O-3 of the A6.2 merge review joins the owner's open decision on O-2 of the A6.1 review
    # (D-134, D-136 (4), D-137). A Whop refund can be failed or canceled after it succeeded.
    # Until the owner decides, the refund posted when it succeeded stays and each later state
    # posts nothing. This pins the current behavior, so that the decision changes it explicitly.
    source = _source(pay)
    assert pay.deliver(source, event("payment.succeeded", payment(9), number=40)).status_code == 200
    succeeded = event("refund.created", refund(5, 9, amount="25.00"), number=41)
    assert pay.deliver(source, succeeded).status_code == 200
    for number, status in ((42, "failed"), (43, "canceled")):
        later = event("refund.updated", refund(5, 9, amount="25.00", status=status), number=number)
        assert pay.deliver(source, later).status_code == 200
    rows = pay.evidence()
    assert [(row.kind, row.operation_id, row.parent_operation_id) for row in rows] == [
        ("sale", payment(9)["id"], None),
        ("refund", refund(5, 9)["id"], payment(9)["id"]),
    ]
    assert pay.diagnostics() == [
        ("stored", None),
        ("stored", None),
        ("not_posted", "failed"),
        ("not_posted", "failed"),
    ]
    ledger = pay.ledger()["USD"]
    assert (ledger["captured"], ledger["net"]) == ("125.00", "100.00")
    assert pay.report()["USD"]["net"] == {"minor": 10000, "decimal": "100.00"}


def test_a62_20_the_read_back_says_why_each_payment_was_not_counted(pay):
    # O-4 of the A6.2 review (D-136): with a mistyped business ID, every payment the key reads
    # belongs to another business, and the answer says so instead of showing no new payment.
    mistyped = _source(pay)
    fake = FakeWhop()
    fake.payments = [payment(number, account_id=OTHER_BUSINESS) for number in (31, 32, 33)]
    answer = pay.reconcile(mistyped, fake)
    assert answer.status_code == 200, answer.text
    result = answer.json()
    assert result["payments"] == 3
    assert result["outcomes"] == {
        "stored": 0,
        "duplicate": 0,
        "not_posted": 0,
        "unmapped": 3,
        "test_mode": 0,
    }
    assert result["reasons"] == [{"outcome": "unmapped", "reason": "account_mismatch", "count": 3}]
    assert BUSINESS not in answer.text and OTHER_BUSINESS not in answer.text
    # Every other code a Whop read-back can give, on a second source of the same business.
    source = _source(pay)
    fake = FakeWhop()
    fake.payments = [
        payment(41, status="authorized"),
        payment(42, status="void"),
        payment(43, status="open"),
        payment(44, total="12.345"),
        payment(45, currency="kwd"),
        payment(46, paid_at="soon"),
        payment(47, id=None),
    ]
    answer = pay.reconcile(source, fake)
    assert answer.status_code == 200, answer.text
    result = answer.json()
    assert result["reasons"] == [
        {"outcome": "not_posted", "reason": "authorization", "count": 1},
        {"outcome": "not_posted", "reason": "failed", "count": 1},
        {"outcome": "not_posted", "reason": "pending", "count": 1},
        {"outcome": "unmapped", "reason": "invalid_amount", "count": 1},
        {"outcome": "unmapped", "reason": "invalid_time", "count": 1},
        {"outcome": "unmapped", "reason": "unsupported_currency", "count": 1},
        {"outcome": "unmapped", "reason": "unsupported_state", "count": 1},
    ]
    for outcome in ("not_posted", "unmapped"):
        named = sum(row["count"] for row in result["reasons"] if row["outcome"] == outcome)
        assert named == result["outcomes"][outcome]
    assert result["outcomes"]["stored"] == 0 and pay.evidence() == []
    assert "pay_" not in json.dumps(result["reasons"])
