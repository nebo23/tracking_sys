"""Specification 021-A6.1 Stripe payment sources on disposable PostgreSQL (D-122 GP-04, WA-7).

An Owner or Admin adds a Stripe source with the endpoint's signing secret and a read-only
restricted key, both sealed. Stripe's signed events become revenue evidence: a captured charge is
a sale, a succeeded refund adjusts its own charge, a dispute is held until it closes and only a
lost one posts a chargeback, and test mode posts nothing. The restricted key reads back a bounded
window, mapped exactly as the events, so nothing posts twice, and its answer names why each object
that was not counted was left out (O-4, D-136). Every case asserts stored rows, not only HTTP
statuses. Synthetic values only; nothing calls Stripe.
"""
# ruff: noqa: F811

import json
import time
from types import SimpleNamespace
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session
from stripe_api import (
    CREATED,
    KEY,
    SECRET,
    TEST_KEY,
    FakeStripe,
    charge,
    dispute,
    event,
    refund,
    sign,
)
from test_commerce_shopify import lab as shop_lab  # noqa: F401  (fixture)

from app.config import BACKEND_ROOT
from app.models import (
    AuditEvent,
    PaymentCallbackDiagnostic,
    PaymentSource,
    PaymentSourceSecret,
    RevenueEvidence,
)

pytestmark = pytest.mark.integration
NEW_SECRET = "whsec_synthetic-signing-0002"
NEW_KEY = "rk_live_" + "N" * 16


@pytest.fixture
def pay(authenticated_world, api):
    w = authenticated_world
    config = api.config.model_copy(
        update={"payments_stripe_enabled": True, "payments_paymob_enabled": True}
    )
    clients: dict[str, object] = {}

    def browser(name="owner_a", settings=None):
        key = f"{name}:{id(settings)}"
        if key not in clients:
            client = api.new_client(settings or config)
            api.login(client, f"{name}@example.test")
            clients[key] = client
        return clients[key]

    def sources(client_id=None):
        return f"/agencies/{w.a}/clients/{client_id or w.a1}/payment-sources"

    def add(name="owner_a", client_id=None, **extra):
        body = {"name": "Stripe shop", "webhook_secret": SECRET, "restricted_key": KEY, **extra}
        return browser(name).post(sources(client_id) + "/stripe", json=body)

    public = api.new_client(config)

    def deliver(source, body, secret=SECRET, at=None, header=None, settings=None):
        raw = json.dumps(body).encode()
        client = public if settings is None else api.new_client(settings)
        return client.post(
            source["callback_path"],
            content=raw,
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": header if header is not None else sign(raw, secret, at),
            },
        )

    def reconcile(source, fake, days=30, name="owner_a"):
        client = browser(name)
        client.app.state.stripe_transport = fake
        return client.post(sources() + f"/{source['id']}/reconcile", json={"days": days})

    def evidence():
        with Session(w.db.migration, expire_on_commit=False) as session:
            return list(
                session.scalars(
                    select(RevenueEvidence)
                    .where(RevenueEvidence.intake == "stripe")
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

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        browser=browser,
        sources=sources,
        add=add,
        deliver=deliver,
        reconcile=reconcile,
        evidence=evidence,
        diagnostics=diagnostics,
    )


def _source(pay, **extra):
    created = pay.add(**extra)
    assert created.status_code == 201, created.text
    return created.json()


def test_a61_01_a_source_seals_both_secrets_and_returns_neither(pay):
    created = pay.add()
    assert created.status_code == 201, created.text
    source = created.json()
    assert (source["provider"], source["region"], source["live_integration_ids"]) == (
        "stripe",
        "global",
        [],
    )
    assert source["callback_path"].startswith("/payments/stripe/callback/ppk_")
    assert SECRET not in created.text and KEY not in created.text
    with Session(pay.w.db.migration) as session:
        rows = session.scalars(select(PaymentSourceSecret)).all()
        assert sorted(row.purpose for row in rows) == ["read", "signing"]
        for row in rows:
            assert SECRET.encode() not in bytes(row.ciphertext)
            assert KEY.encode() not in bytes(row.ciphertext)
    listed = pay.browser().get(pay.sources())
    assert listed.status_code == 200 and SECRET not in listed.text and KEY not in listed.text
    path = pay.sources() + f"/{source['id']}"
    paymob_secret = pay.browser().put(path + "/secret", json={"hmac_secret": "x" * 20})
    assert (paymob_secret.status_code, paymob_secret.json()) == (
        409,
        {"error": "provider_mismatch"},
    )
    integrations = pay.browser().patch(path, json={"live_integration_ids": [1]})
    assert integrations.status_code == 422, integrations.text
    for bad in ({"webhook_secret": "secret-without-prefix-0001"}, {"restricted_key": "sk_live_x"}):
        assert pay.add(**bad).status_code == 422


def test_a61_02_roles_tenants_and_the_switch(pay):
    for name in ("analyst", "viewer", "owner_b"):
        assert pay.add(name=name).status_code in {403, 404}
    closed = pay.config.model_copy(update={"payments_stripe_enabled": False})
    refused = pay.browser("owner_a", closed).post(
        pay.sources() + "/stripe",
        json={"name": "Stripe shop", "webhook_secret": SECRET, "restricted_key": KEY},
    )
    assert (refused.status_code, refused.json()) == (503, {"error": "payments_unavailable"})
    source = _source(pay)
    off = pay.deliver(source, event("charge.succeeded", charge(1)), settings=closed)
    assert (off.status_code, off.json()) == (503, {"error": "payments_unavailable"})
    with Session(pay.w.db.migration) as session:
        assert session.scalar(select(PaymentSource.provider)) == "stripe"


def test_a61_03_a_captured_charge_posts_once_whatever_repeats_it(pay):
    source = _source(pay)
    body = event("charge.succeeded", charge(1, amount=12500), number=1)
    for _ in range(2):
        assert pay.deliver(source, body).status_code == 200
    # Stripe's rare second event for the same change carries another event ID.
    assert pay.deliver(source, event("charge.succeeded", charge(1), number=2)).status_code == 200
    [row] = pay.evidence()
    assert (row.kind, row.operation_id, row.amount_minor, row.currency, row.intake_id) == (
        "sale",
        "ch_000000000000000000000001",
        12500,
        "EGP",
        UUID(source["id"]),
    )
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
    for value in ("buyer@example.test", "Synthetic Buyer", "cus_SYNTHETIC", "synthetic-1"):
        assert value not in stored
    report = pay.browser().get(f"/agencies/{pay.w.a}/clients/{pay.w.a1}/revenue")
    assert report.status_code == 200, report.text


def test_a61_04_signatures_keys_and_the_route(pay):
    source = _source(pay)
    body = event("charge.succeeded", charge(2))
    raw = json.dumps(body).encode()
    stale = int(time.time()) - 301
    for header in (
        sign(raw, "whsec_synthetic-signing-9999"),
        sign(raw, SECRET, stale),
        "v0=" + sign(raw).split("v1=")[1] + f",t={int(time.time())}",
        "",
    ):
        answer = pay.deliver(source, body, header=header)
        assert (answer.status_code, answer.json()) == (401, {"error": "invalid_signature"})
    # One valid v1 among several (Stripe rolls a secret with one signature per secret).
    rolled = sign(raw, NEW_SECRET) + "," + sign(raw).split(",", 1)[1]
    assert pay.deliver(source, body, header=rolled).status_code == 200
    # A Paymob key on the Stripe route, an unknown key and a disabled source: the same 401.
    paymob = pay.browser().post(
        pay.sources(),
        json={
            "provider": "paymob",
            "region": "egypt",
            "name": "Paymob",
            "hmac_secret": "p" * 20,
            "live_integration_ids": [1],
        },
    )
    assert paymob.status_code == 201, paymob.text
    key = paymob.json()["callback_path"].rsplit("/", 1)[1]
    for target in (f"/payments/stripe/callback/{key}", "/payments/stripe/callback/ppk_" + "z" * 43):
        assert pay.deliver({"callback_path": target}, body).status_code == 401
    # Even signed with the Paymob source's own secret, the Stripe route does not take its key.
    paymob_signed = pay.deliver(
        {"callback_path": f"/payments/stripe/callback/{key}"}, body, "p" * 20
    )
    assert paymob_signed.status_code == 401
    path = pay.sources() + f"/{source['id']}"
    assert pay.browser().patch(path, json={"status": "disabled"}).status_code == 200
    assert pay.deliver(source, event("charge.succeeded", charge(3))).status_code == 401
    assert [row.operation_id for row in pay.evidence()] == ["ch_000000000000000000000002"]


def test_a61_05_test_mode_and_unread_events_post_nothing(pay):
    source = _source(pay)
    assert (
        pay.deliver(source, event("charge.succeeded", charge(4), livemode=False)).status_code == 200
    )
    assert pay.deliver(source, event("customer.created", {"id": "cus_1"})).status_code == 200
    assert (
        pay.deliver(source, event("charge.succeeded", charge(5, captured=False))).status_code == 200
    )
    assert (
        pay.deliver(source, event("charge.succeeded", charge(6, currency="isk"))).status_code == 200
    )
    assert pay.evidence() == []
    assert pay.diagnostics() == [
        ("test_mode", None),
        ("unmapped", "unsupported_event"),
        ("not_posted", "authorization"),
        ("unmapped", "unsupported_currency"),
    ]


def test_a61_06_refunds_adjust_their_own_charge_in_any_order(pay):
    source = _source(pay)
    # The refund arrives first; the ledger keeps it pending until its charge is stored.
    assert (
        pay.deliver(source, event("refund.created", refund(1, 7, amount=2500))).status_code == 200
    )
    assert (
        pay.deliver(source, event("refund.updated", refund(2, 7, status="pending"))).status_code
        == 200
    )
    assert (
        pay.deliver(source, event("charge.succeeded", charge(7, amount=12500))).status_code == 200
    )
    rows = pay.evidence()
    assert [(row.kind, row.operation_id, row.parent_operation_id) for row in rows] == [
        ("refund", "re_000000000000000000000001", "ch_000000000000000000000007"),
        ("sale", "ch_000000000000000000000007", None),
    ]
    report = pay.browser().get(f"/agencies/{pay.w.a}/clients/{pay.w.a1}/revenue")
    assert report.status_code == 200, report.text
    totals = {item["currency"]: item for item in report.json()["verified"]["totals"]}
    assert totals["EGP"]["captured"] == "125.00"
    assert totals["EGP"]["net"] == "100.00"


def test_a61_07_a_dispute_is_held_and_only_a_lost_one_is_a_chargeback(pay):
    source = _source(pay)
    assert pay.deliver(source, event("charge.succeeded", charge(8))).status_code == 200
    created = event("charge.dispute.created", dispute(1, 8))
    won = event("charge.dispute.closed", dispute(2, 8, "won"))
    lost = event("charge.dispute.closed", dispute(3, 8, "lost"))
    for body in (created, won, lost):
        assert pay.deliver(source, body).status_code == 200
    rows = pay.evidence()
    assert [(row.kind, row.parent_operation_id) for row in rows] == [
        ("sale", None),
        ("chargeback", "ch_000000000000000000000008"),
    ]
    assert pay.diagnostics()[1:] == [
        ("not_posted", "dispute_held"),
        ("not_posted", "dispute_closed"),
        ("stored", None),
    ]


def test_a61_08_replaced_keys_overlap_or_retire(pay):
    source = _source(pay)
    path = pay.sources() + f"/{source['id']}/stripe-keys"
    assert pay.browser().put(path, json={}).status_code == 422
    replaced = pay.browser().put(
        path, json={"webhook_secret": NEW_SECRET, "restricted_key": NEW_KEY}
    )
    assert replaced.status_code == 200, replaced.text
    assert NEW_SECRET not in replaced.text and NEW_KEY not in replaced.text
    # The previous signing secret stays valid for 24 hours, the new one works at once.
    assert pay.deliver(source, event("charge.succeeded", charge(9))).status_code == 200
    assert pay.deliver(source, event("charge.succeeded", charge(10)), NEW_SECRET).status_code == 200
    with Session(pay.w.db.migration) as session:
        rows = session.scalars(
            select(PaymentSourceSecret).order_by(PaymentSourceSecret.version)
        ).all()
        found = {(row.purpose, row.version): row.retires_at for row in rows}
    assert found[("signing", 1)] is not None and found[("signing", 2)] is None
    assert found[("read", 1)] is not None and found[("read", 2)] is None
    assert found[("read", 1)] < found[("signing", 1)]
    paymob = pay.browser().post(
        pay.sources(),
        json={
            "provider": "paymob",
            "region": "egypt",
            "name": "Paymob",
            "hmac_secret": "p" * 20,
            "live_integration_ids": [1],
        },
    )
    keys = pay.browser().put(
        pay.sources() + f"/{paymob.json()['id']}/stripe-keys", json={"restricted_key": NEW_KEY}
    )
    assert (keys.status_code, keys.json()) == (409, {"error": "provider_mismatch"})


def test_a61_09_a_bounded_read_back_maps_objects_as_their_events(pay):
    source = _source(pay)
    # One charge came by webhook already: the read finds it again and stores nothing new.
    assert pay.deliver(source, event("charge.succeeded", charge(11))).status_code == 200
    fake = FakeStripe()
    fake.objects["charges"] = [charge(n) for n in range(11, 14)] + [charge(14, captured=False)]
    fake.objects["refunds"] = [refund(5, 12, amount=1000)]
    fake.objects["disputes"] = [dispute(6, 13, "lost"), dispute(7, 11, "under_review")]
    answer = pay.reconcile(source, fake)
    assert answer.status_code == 200, answer.text
    result = answer.json()
    assert (result["charges"], result["refunds"], result["disputes"]) == (4, 1, 2)
    assert result["outcomes"] == {
        "stored": 4,
        "duplicate": 1,
        "not_posted": 2,
        "unmapped": 0,
        "test_mode": 0,
    }
    # O-4 (D-136): the authorization and the open dispute say why they were not counted.
    assert result["reasons"] == [
        {"outcome": "not_posted", "reason": "authorization", "count": 1},
        {"outcome": "not_posted", "reason": "dispute_held", "count": 1},
    ]
    assert result["truncated"] is False
    kinds = sorted((row.kind, row.operation_id[:3]) for row in pay.evidence())
    assert kinds == [
        ("chargeback", "du_"),
        ("refund", "re_"),
        ("sale", "ch_"),
        ("sale", "ch_"),
        ("sale", "ch_"),
    ]
    assert all(call[2]["Authorization"] == f"Bearer {KEY}" for call in fake.calls)
    # Once per source every ten minutes.
    again = pay.reconcile(source, fake)
    assert again.status_code == 429, again.text
    with Session(pay.w.db.migration) as session:
        assert session.scalar(
            select(AuditEvent.id).where(AuditEvent.action == "payment_source.reconciled")
        )


def test_a61_10_read_back_failures_and_test_keys(pay):
    refused = _source(pay)
    fake = FakeStripe()
    fake.fail_next(401)
    answer = pay.reconcile(refused, fake)
    assert (answer.status_code, answer.json()) == (409, {"error": "read_key_rejected"})
    throttled = _source(pay)
    fake.fail_next(429)
    answer = pay.reconcile(throttled, fake)
    assert (answer.status_code, answer.json()) == (503, {"error": "provider_unavailable"})
    sandbox = _source(pay, restricted_key=TEST_KEY)
    test_fake = FakeStripe(TEST_KEY)
    test_fake.objects["charges"] = [charge(20)]
    test_fake.objects["refunds"] = [refund(8, 20)]
    answer = pay.reconcile(sandbox, test_fake)
    assert answer.status_code == 200, answer.text
    assert answer.json()["outcomes"]["test_mode"] == 2 and pay.evidence() == []
    assert answer.json()["reasons"] == []
    days = pay.browser().post(pay.sources() + f"/{sandbox['id']}/reconcile", json={"days": 31})
    assert days.status_code == 422
    endless = _source(pay)
    many = FakeStripe()
    many.endless = True
    answer = pay.reconcile(endless, many)
    assert answer.status_code == 200 and answer.json()["truncated"] is True
    assert len(many.calls) == 30


def test_a61_11_a_stripe_source_needs_the_overlap_confirmation_in_both_orders(shop_lab):
    lab, w = shop_lab, shop_lab.w
    settings = lab.config.model_copy(update={"payments_stripe_enabled": True})
    lab.order(31, transactions=[{"kind": "SALE"}])
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    path = f"/agencies/{w.a}/clients/{w.a1}/payment-sources"
    body = {"name": "Stripe shop", "webhook_secret": SECRET, "restricted_key": KEY}
    created = lab.browser("owner_a", settings).post(path + "/stripe", json=body)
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
    again = lab.browser("owner_a", settings).post(path + "/stripe", json=body)
    assert (again.status_code, again.json()) == (409, {"error": "overlap_confirmation_required"})
    ok = lab.browser("owner_a", settings).post(
        path + "/stripe", json={**body, "confirm_no_overlap": True}
    )
    assert ok.status_code == 201, ok.text


def test_a61_12_the_downgrade_refuses_stored_stripe_state(pay):
    _source(pay)
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="Stripe"):
        command.downgrade(config, "0043_gohighlevel_crm")
    with Session(pay.w.db.migration) as session, session.begin():
        session.execute(update(PaymentSource).values(status="disabled"))
    with pay.w.db.migration.connect() as db:
        assert db.execute(text("SELECT count(*) FROM payment_sources")).scalar_one() == 1


def test_a61_13_the_read_back_says_why_each_object_was_not_counted(pay):
    # O-4 of the A6.2 review (D-136): every code a Stripe read-back can give, once or more.
    source = _source(pay)
    fake = FakeStripe()
    fake.objects["charges"] = [
        charge(20),
        charge(21, status="pending", paid=False),
        charge(22, status="failed", paid=False),
        charge(23, captured=False),
        charge(24, currency="kwd"),
        charge(25, amount_captured=0),
        charge(26, created=CREATED + 26.5),
        charge(27, id=None),
    ]
    fake.objects["refunds"] = [
        refund(9, 20, charge=None),
        refund(10, 20, status="pending"),
        refund(11, 20, status="failed"),
    ]
    fake.objects["disputes"] = [dispute(8, 20, "won"), dispute(9, 20)]
    answer = pay.reconcile(source, fake)
    assert answer.status_code == 200, answer.text
    result = answer.json()
    assert (result["charges"], result["refunds"], result["disputes"]) == (8, 3, 2)
    assert result["outcomes"] == {
        "stored": 1,
        "duplicate": 0,
        "not_posted": 7,
        "unmapped": 5,
        "test_mode": 0,
    }
    assert result["reasons"] == [
        {"outcome": "not_posted", "reason": "authorization", "count": 1},
        {"outcome": "not_posted", "reason": "dispute_closed", "count": 1},
        {"outcome": "not_posted", "reason": "dispute_held", "count": 1},
        {"outcome": "not_posted", "reason": "failed", "count": 2},
        {"outcome": "not_posted", "reason": "pending", "count": 2},
        {"outcome": "unmapped", "reason": "invalid_amount", "count": 1},
        {"outcome": "unmapped", "reason": "invalid_parent", "count": 1},
        {"outcome": "unmapped", "reason": "invalid_time", "count": 1},
        {"outcome": "unmapped", "reason": "unsupported_currency", "count": 1},
        {"outcome": "unmapped", "reason": "unsupported_state", "count": 1},
    ]
    for outcome in ("not_posted", "unmapped"):
        named = sum(row["count"] for row in result["reasons"] if row["outcome"] == outcome)
        assert named == result["outcomes"][outcome]
    # Only codes and counts: no object ID, amount or currency.
    reasons = json.dumps(result["reasons"])
    assert not any(part in reasons for part in ("ch_", "re_", "du_", "12500", "kwd", "egp"))
    assert [(row.kind, row.operation_id) for row in pay.evidence()] == [("sale", charge(20)["id"])]


def test_a61_14_a_refund_that_fails_after_it_succeeded_stays_posted(pay):
    # O-2 of the A6.1 merge review stays the owner's open decision (D-134, D-136 (4), D-137).
    # Stripe can report a refund as succeeded and later send refund.failed for the same refund.
    # Until the owner decides, the refund posted when it succeeded stays and the failure posts
    # nothing. This pins the current behavior, so that the decision changes it explicitly.
    source = _source(pay)
    sale = event("charge.succeeded", charge(30, amount=12500), number=30)
    succeeded = event("refund.created", refund(12, 30, amount=2500), number=31)
    failed = event("refund.failed", refund(12, 30, amount=2500, status="failed"), number=32)
    for body in (sale, succeeded, failed):
        assert pay.deliver(source, body).status_code == 200
    rows = pay.evidence()
    assert [(row.kind, row.operation_id, row.parent_operation_id) for row in rows] == [
        ("sale", charge(30)["id"], None),
        ("refund", refund(12, 30)["id"], charge(30)["id"]),
    ]
    assert pay.diagnostics() == [("stored", None), ("stored", None), ("not_posted", "failed")]
    report = pay.browser().get(f"/agencies/{pay.w.a}/clients/{pay.w.a1}/revenue")
    assert report.status_code == 200, report.text
    totals = {item["currency"]: item for item in report.json()["verified"]["totals"]}
    assert (totals["EGP"]["captured"], totals["EGP"]["net"]) == ("125.00", "100.00")
