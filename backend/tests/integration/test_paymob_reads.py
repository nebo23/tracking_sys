"""Paymob lookups by transaction or order ID on disposable PostgreSQL (specification 021-A6.4).

D-138 (3) and D-143; fact sheet specs/021-growth-backlog/fact-sheet-021-a6-4-paymob-reads.md,
section 4. A Paymob source holds a read key sealed apart from its HMAC secret; a lookup reads one
transaction with it and records it as its verified callback would be, under the same D-070 rules.
A callback and a lookup of one payment or refund, in either order, count once. Every answer comes
from the synthetic API of tests/paymob_reads_api.py and every callback from the synthetic sender
of tests/paymob_callbacks.py; no case contacts Paymob.
"""

import dataclasses
import logging
from datetime import date
from types import SimpleNamespace

import pytest
from paymob_callbacks import (
    FORBIDDEN,
    LIVE_INTEGRATION,
    TEST_SECRET,
    refund,
    sale,
    signed,
)
from paymob_reads_api import OTHER_READ_KEY, READ_KEY, TOKEN, FakePaymob
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from stripe_api import KEY as STRIPE_KEY
from stripe_api import SECRET as STRIPE_SECRET

from app.models import (
    AuditEvent,
    PaymentCallbackDiagnostic,
    PaymentSourceSecret,
    RevenueEvidence,
)
from app.privacy import providers

pytestmark = pytest.mark.integration


@pytest.fixture
def reads(authenticated_world, api):
    w = authenticated_world
    config = api.config.model_copy(
        update={
            "payments_paymob_enabled": True,
            "payments_paymob_reads_enabled": True,
            "payments_stripe_enabled": True,
        }
    )
    fake = FakePaymob()
    clients: dict[str, object] = {}

    def browser(name="owner_a", settings=None):
        key = f"{name}:{id(settings)}"
        if key not in clients:
            client = api.new_client(settings or config)
            api.login(client, f"{name}@example.test")
            client.app.state.paymob_transport = fake
            clients[key] = client
        return clients[key]

    def sources(agency=None, client_id=None):
        return f"/agencies/{agency or w.a}/clients/{client_id or w.a1}/payment-sources"

    def create(name="owner_a", agency=None, client_id=None, live=(LIVE_INTEGRATION,)):
        response = browser(name).post(
            sources(agency, client_id),
            json={
                "provider": "paymob",
                "region": "egypt",
                "name": "Synthetic Paymob",
                "hmac_secret": TEST_SECRET,
                "live_integration_ids": list(live),
            },
        )
        assert response.status_code == 201, response.text
        return response.json()

    def save_key(source, key=READ_KEY, name="owner_a", agency=None, client_id=None, settings=None):
        return browser(name, settings).put(
            sources(agency, client_id) + f"/{source['id']}/paymob-read-key", json={"api_key": key}
        )

    def lookup(source, name="owner_a", agency=None, client_id=None, settings=None, **ids):
        return browser(name, settings).post(
            sources(agency, client_id) + f"/{source['id']}/paymob-lookup", json=ids
        )

    public = api.new_client(config)

    def send(source, obj, secret=TEST_SECRET):
        body, query = signed(obj, secret)
        return public.post(
            source["callback_path"],
            content=body,
            params=query,
            headers={"Content-Type": "application/json"},
        )

    def revenue(agency=None, client_id=None, name="owner_a"):
        response = browser(name).get(
            f"/agencies/{agency or w.a}/clients/{client_id or w.a1}/revenue"
        )
        assert response.status_code == 200, response.text
        return response.json()

    def evidence(client_id=None):
        with Session(w.db.migration) as session:
            return list(
                session.scalars(
                    select(RevenueEvidence)
                    .where(RevenueEvidence.client_id == (client_id or w.a1))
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

    def audits(action):
        with Session(w.db.migration) as session:
            return session.scalar(
                select(func.count()).select_from(AuditEvent).where(AuditEvent.action == action)
            )

    lab = SimpleNamespace(
        w=w,
        api=api,
        config=config,
        fake=fake,
        browser=browser,
        sources=sources,
        create=create,
        save_key=save_key,
        lookup=lookup,
        send=send,
        revenue=revenue,
        evidence=evidence,
        diagnostics=diagnostics,
        audits=audits,
    )
    lab.source = create()
    assert save_key(lab.source).status_code == 200
    return lab


def _egp(report):
    (total,) = [item for item in report["verified"]["totals"] if item["currency"] == "EGP"]
    return total["captured"], total["refunded"], total["net"]


def _result(response):
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body.pop("deferred"), bool)
    return body


def _stale(monkeypatch, rule_id, **changes):
    rules = tuple(
        dataclasses.replace(item, **changes) if item.rule_id == rule_id else item
        for item in providers.RULES
    )
    monkeypatch.setattr(providers, "RULES", rules)


def test_a64_01_the_read_key_is_sealed_apart_and_never_returned(reads):
    w = reads.w
    fresh = reads.create()
    assert fresh["read_key_saved"] is False
    saved = reads.save_key(fresh)
    assert saved.status_code == 200 and saved.json()["read_key_saved"] is True
    assert READ_KEY not in saved.text
    listed = reads.browser().get(reads.sources())
    assert listed.status_code == 200 and READ_KEY not in listed.text
    assert {item["id"]: item["read_key_saved"] for item in listed.json()} == {
        reads.source["id"]: True,
        fresh["id"]: True,
    }
    # A replaced read key retires at once; the HMAC secret is untouched.
    assert reads.save_key(fresh, OTHER_READ_KEY).status_code == 200
    with Session(w.db.migration) as session:
        rows = session.execute(
            select(
                PaymentSourceSecret.purpose,
                PaymentSourceSecret.retires_at.is_(None),
                PaymentSourceSecret.ciphertext,
            ).where(PaymentSourceSecret.source_id == fresh["id"])
        ).all()
        now = session.scalar(select(func.now()))
        retired = session.scalars(
            select(PaymentSourceSecret.retires_at).where(
                PaymentSourceSecret.source_id == fresh["id"],
                PaymentSourceSecret.purpose == "read",
                PaymentSourceSecret.retires_at.is_not(None),
            )
        ).all()
    assert sorted((purpose, open_) for purpose, open_, _ in rows) == [
        ("read", False),
        ("read", True),
        ("signing", True),
    ]
    assert len(retired) == 1 and retired[0] <= now
    assert all(
        key.encode() not in ciphertext
        for _, _, ciphertext in rows
        for key in (READ_KEY, OTHER_READ_KEY, TEST_SECRET)
    )
    assert reads.audits("payment_source.secret_replaced") == 3
    # A key that is not a Paymob API key is refused without echoing it.
    invalid = reads.save_key(fresh, "short key")
    assert invalid.status_code == 422 and "short key" not in invalid.text
    # Saving a key needs Paymob sources, not lookups; another provider's source is refused.
    off = reads.config.model_copy(update={"payments_paymob_reads_enabled": False})
    assert reads.save_key(fresh, READ_KEY, settings=off).status_code == 200
    stripe = reads.browser().post(
        reads.sources() + "/stripe",
        json={"name": "Stripe", "webhook_secret": STRIPE_SECRET, "restricted_key": STRIPE_KEY},
    )
    assert stripe.status_code == 201, stripe.text
    mismatch = reads.save_key(stripe.json())
    assert (mismatch.status_code, mismatch.json()) == (409, {"error": "provider_mismatch"})
    # Analysts, viewers and other agencies cannot save a key.
    for name in ("analyst", "viewer", "owner_b"):
        assert reads.save_key(fresh, name=name).status_code == 403, name


def test_a64_02_callback_then_lookup_counts_once(reads):
    paid = sale()
    back = refund(paid["id"], 30_000)
    reads.fake.add(paid, back)
    assert reads.send(reads.source, paid).status_code == 200
    found = reads.lookup(reads.source, transaction_id=str(paid["id"]))
    assert _result(found) == {
        "found": True,
        "kind": "sale",
        "outcome": "duplicate",
        "reason": None,
    }
    assert reads.send(reads.source, back).status_code == 200
    by_order = reads.lookup(reads.source, order_id=str(paid["order"]["id"]))
    assert _result(by_order) == {
        "found": True,
        "kind": "refund",
        "outcome": "duplicate",
        "reason": None,
    }
    assert [(row.operation_id, row.intake) for row in reads.evidence()] == [
        (str(paid["id"]), "paymob"),
        (str(back["id"]), "paymob"),
    ]
    assert _egp(reads.revenue()) == ("1000.00", "300.00", "700.00")
    # Lookups write no callback diagnostic; each is audited.
    assert reads.diagnostics() == [("stored", None), ("stored", None)]
    assert reads.audits("payment_source.reconciled") == 2


def test_a64_03_lookup_then_callback_counts_once(reads):
    paid = sale()
    back = refund(paid["id"], 30_000)
    reads.fake.add(paid)
    stored = reads.lookup(reads.source, transaction_id=str(paid["id"]))
    assert _result(stored) == {"found": True, "kind": "sale", "outcome": "stored", "reason": None}
    assert reads.send(reads.source, paid).status_code == 200
    reads.fake.add(back)
    refunded = reads.lookup(reads.source, order_id=str(paid["order"]["id"]))
    assert _result(refunded)["outcome"] == "stored"
    assert reads.send(reads.source, back).status_code == 200
    assert reads.diagnostics() == [("duplicate", None), ("duplicate", None)]
    assert len(reads.evidence()) == 2
    assert _egp(reads.revenue()) == ("1000.00", "300.00", "700.00")
    # Looking the same transactions up again changes nothing.
    for ids in ({"transaction_id": str(paid["id"])}, {"order_id": str(paid["order"]["id"])}):
        assert _result(reads.lookup(reads.source, **ids))["outcome"] == "duplicate"
    assert len(reads.evidence()) == 2
    assert _egp(reads.revenue()) == ("1000.00", "300.00", "700.00")


def test_a64_04_a_refund_looked_up_before_its_sale_waits_then_counts_once(reads):
    paid = sale()
    back = refund(paid["id"], 25_000)
    reads.fake.add(paid, back)
    early = reads.lookup(reads.source, transaction_id=str(back["id"]))
    assert _result(early) == {"found": True, "kind": "refund", "outcome": "stored", "reason": None}
    report = reads.revenue()
    assert report["verified"]["totals"] == []
    assert [item["operation_id"] for item in report["pending"]] == [str(back["id"])]
    assert reads.send(reads.source, paid).status_code == 200
    assert reads.send(reads.source, back).status_code == 200
    report = reads.revenue()
    assert report["pending"] == [] and _egp(report) == ("1000.00", "250.00", "750.00")
    assert reads.diagnostics() == [("stored", None), ("duplicate", None)]


def test_a64_05_the_same_instant_written_otherwise_is_the_same_delivery(reads):
    # The callback carries Cairo local time without an offset; the read gives the same instant
    # in UTC. The posted state, and so the delivery, is the same.
    paid = sale(created_at="2026-11-10T11:33:44.592345")
    read = dict(paid, created_at="2026-11-10T09:33:44.592345+00:00")
    reads.fake.add(read)
    assert reads.send(reads.source, paid).status_code == 200
    again = reads.lookup(reads.source, transaction_id=str(paid["id"]))
    assert _result(again)["outcome"] == "duplicate"
    assert len(reads.evidence()) == 1


def test_a64_06_a_read_that_disagrees_is_held_for_review_and_counted_once(reads):
    paid = sale(amount_cents=100_000)
    reads.fake.add(dict(paid, amount_cents=90_000))
    assert reads.send(reads.source, paid).status_code == 200
    differing = reads.lookup(reads.source, transaction_id=str(paid["id"]))
    assert _result(differing)["outcome"] == "stored"
    report = reads.revenue()
    assert _egp(report) == ("1000.00", "0.00", "1000.00")
    assert report["reconciliation"] == [
        {"operation_id": str(paid["id"]), "reason": "conflicting_evidence"}
    ]


def test_a64_07_mismatch_test_mode_and_undeclared_integrations_post_nothing(reads):
    paid, foreign = sale(), sale()
    reads.fake.add(paid)
    reads.fake.substitute = foreign
    mismatch = reads.lookup(reads.source, transaction_id=str(paid["id"]))
    assert _result(mismatch) == {
        "found": True,
        "kind": None,
        "outcome": "unmapped",
        "reason": "account_mismatch",
    }
    reads.fake.substitute = None
    reads.fake.inquiry = {"id": paid["id"], "order": {"id": foreign["order"]["id"]}}
    by_order = reads.lookup(reads.source, order_id=str(paid["order"]["id"]))
    assert _result(by_order)["reason"] == "account_mismatch"
    reads.fake.inquiry = None
    trial = sale(is_live=False)
    undeclared = sale(integration_id=LIVE_INTEGRATION + 1)
    reads.fake.add(trial, undeclared)
    assert _result(reads.lookup(reads.source, transaction_id=str(trial["id"]))) == {
        "found": True,
        "kind": None,
        "outcome": "test_mode",
        "reason": None,
    }
    assert _result(reads.lookup(reads.source, transaction_id=str(undeclared["id"]))) == {
        "found": True,
        "kind": None,
        "outcome": "test_mode",
        "reason": "undeclared_integration",
    }
    assert reads.evidence() == [] and reads.revenue()["verified"]["totals"] == []
    assert reads.audits("payment_source.reconciled") == 4


def test_a64_08_missing_records_outages_and_retries(reads):
    paid = sale()
    missing = reads.lookup(reads.source, transaction_id=str(paid["id"]))
    assert _result(missing) == {"found": False, "kind": None, "outcome": None, "reason": None}
    assert _result(reads.lookup(reads.source, order_id=str(paid["order"]["id"])))["found"] is False
    reads.fake.add(paid)
    for failure in ((500, {}), (429, {}), (200, ["unexpected"])):
        reads.fake.read_failure = failure
        down = reads.lookup(reads.source, transaction_id=str(paid["id"]))
        assert (down.status_code, down.json()) == (503, {"error": "provider_unavailable"})
    reads.fake.read_failure = None
    reads.fake.token_failure = (502, {})
    down = reads.lookup(reads.source, transaction_id=str(paid["id"]))
    assert (down.status_code, down.json()) == (503, {"error": "provider_unavailable"})
    assert reads.evidence() == []
    # A key Paymob refuses is reported as such, and nothing is stored.
    reads.fake.token_failure = None
    reads.fake.key = OTHER_READ_KEY
    refused = reads.lookup(reads.source, transaction_id=str(paid["id"]))
    assert (refused.status_code, refused.json()) == (409, {"error": "read_key_rejected"})
    assert reads.evidence() == []
    # The retry after the outage posts once; another retry is a duplicate.
    reads.fake.key = READ_KEY
    assert _result(reads.lookup(reads.source, transaction_id=str(paid["id"])))["outcome"] == (
        "stored"
    )
    assert _result(reads.lookup(reads.source, transaction_id=str(paid["id"])))["outcome"] == (
        "duplicate"
    )
    assert len(reads.evidence()) == 1
    assert _egp(reads.revenue()) == ("1000.00", "0.00", "1000.00")


def test_a64_09_refusals_gates_and_rules(reads, monkeypatch):
    w = reads.w
    paid = sale()
    reads.fake.add(paid)
    ids = {"transaction_id": str(paid["id"])}
    without = reads.create()
    response = reads.lookup(without, **ids)
    assert (response.status_code, response.json()) == (409, {"error": "read_key_required"})
    stripe = reads.browser().post(
        reads.sources() + "/stripe",
        json={"name": "Stripe", "webhook_secret": STRIPE_SECRET, "restricted_key": STRIPE_KEY},
    )
    response = reads.lookup(stripe.json(), **ids)
    assert (response.status_code, response.json()) == (409, {"error": "provider_mismatch"})
    for body in ({}, {**ids, "order_id": "1"}, {"transaction_id": "012"}, {"order_id": "x"}):
        assert reads.lookup(reads.source, **body).status_code == 422, body
    for name in ("analyst", "viewer", "owner_b"):
        assert reads.lookup(reads.source, name=name, **ids).status_code == 403, name
    off = reads.config.model_copy(update={"payments_paymob_reads_enabled": False})
    response = reads.lookup(reads.source, settings=off, **ids)
    assert (response.status_code, response.json()) == (503, {"error": "payments_unavailable"})
    for rule_id, changes in (
        ("paymob.reads", {"status": providers.RuleStatus.STALE}),
        ("paymob.reads", {"review_due_at": date(2026, 1, 1)}),
        ("paymob.accept", {"status": providers.RuleStatus.STALE}),
    ):
        with monkeypatch.context() as patched:
            _stale(patched, rule_id, **changes)
            response = reads.lookup(reads.source, **ids)
            assert response.status_code == 503, rule_id
    path = f"/agencies/{w.a}/clients/{w.a1}/payment-sources/{reads.source['id']}"
    assert reads.browser().patch(path, json={"status": "disabled"}).status_code == 200
    response = reads.lookup(reads.source, **ids)
    assert (response.status_code, response.json()) == (409, {"error": "source_inactive"})
    assert reads.evidence() == [] and reads.fake.paths() == []


def test_a64_10_lookups_are_rate_limited_per_source(reads):
    paid = sale()
    reads.fake.add(paid)
    ids = {"transaction_id": str(paid["id"])}
    for _ in range(10):
        assert reads.lookup(reads.source, **ids).status_code == 200
    limited = reads.lookup(reads.source, **ids)
    assert limited.status_code == 429 and "Retry-After" in limited.headers
    other = reads.create()
    assert reads.save_key(other).status_code == 200
    assert reads.lookup(other, **ids).status_code == 200
    assert len(reads.evidence()) == 1


def test_a64_11_two_agencies_are_isolated(reads):
    w = reads.w
    paid = sale()
    reads.fake.add(paid)
    ids = {"transaction_id": str(paid["id"])}
    theirs = reads.create("owner_b", agency=w.b, client_id=w.b1)
    assert reads.save_key(theirs, name="owner_b", agency=w.b, client_id=w.b1).status_code == 200
    # Neither agency can reach the other's source, under either agency's path.
    assert reads.lookup(reads.source, name="owner_b", **ids).status_code == 403
    assert (
        reads.lookup(reads.source, name="owner_b", agency=w.b, client_id=w.b1, **ids).status_code
        == 403
    )
    assert reads.lookup(theirs, **ids).status_code == 403
    assert reads.lookup(theirs, agency=w.b, client_id=w.b1, **ids).status_code == 403
    # A source of another client of the same agency is not found under this client.
    assert reads.lookup(reads.source, client_id=w.a2, **ids).status_code == 403
    assert reads.evidence() == [] and reads.evidence(w.b1) == []
    # Each agency's lookup records into its own client only.
    stored = reads.lookup(theirs, name="owner_b", agency=w.b, client_id=w.b1, **ids)
    assert _result(stored)["outcome"] == "stored"
    assert reads.evidence() == [] and len(reads.evidence(w.b1)) == 1
    assert _result(reads.lookup(reads.source, **ids))["outcome"] == "stored"
    assert len(reads.evidence()) == 1 and len(reads.evidence(w.b1)) == 1
    assert _egp(reads.revenue()) == ("1000.00", "0.00", "1000.00")
    assert _egp(reads.revenue(w.b, w.b1, "owner_b")) == ("1000.00", "0.00", "1000.00")


def test_a64_12_the_read_key_signs_nothing_and_nothing_leaks(reads, caplog):
    caplog.set_level(logging.DEBUG)
    paid = sale()
    reads.fake.add(paid)
    forged = reads.send(reads.source, paid, secret=READ_KEY)
    assert forged.status_code == 401
    response = reads.lookup(reads.source, transaction_id=str(paid["id"]))
    assert _result(response)["outcome"] == "stored"
    texts = [response.text, caplog.text] + [
        str((row.source_account_id, row.source_reference, row.reason, row.actor))
        for row in reads.evidence()
    ]
    for text in texts:
        for value in (READ_KEY, TOKEN, *FORBIDDEN):
            assert value not in text, value
