"""W1 of the Wave A completion: the delivery counts of a payment source (D-138 4.3, 4.4).

Owners and Admins read, for one Paymob, Stripe, Whop or Kashier source, how many verified
deliveries of the last 30 days were stored, repeated, held, left unmapped or recorded as tests,
by closed reason, without an amount, an identifier or a single delivery. A refund that fails
after it succeeded stays posted and shows as not_posted/failed. Every delivery is signed by the
synthetic senders of tests/; nothing calls a provider. Disposable PostgreSQL only.
"""

import json
import os
import statistics
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest
from kashier_api import KEY as KASHIER_KEY
from kashier_api import MERCHANT, SIGNED
from kashier_api import event as kashier_event
from kashier_api import sign as kashier_sign
from kashier_api import transaction as kashier_transaction
from paymob_callbacks import LIVE_INTEGRATION, TEST_SECRET, authorization, sale, signed, token
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from stripe_api import KEY as STRIPE_KEY
from stripe_api import SECRET as STRIPE_SECRET
from stripe_api import charge, refund
from stripe_api import event as stripe_event
from stripe_api import sign as stripe_sign
from whop_api import BUSINESS, OTHER_BUSINESS, FakeWhop, payment
from whop_api import KEY as WHOP_KEY
from whop_api import SECRET as WHOP_SECRET
from whop_api import event as whop_event
from whop_api import refund as whop_refund
from whop_api import sign as whop_sign

from app import agency_plans
from app.models import PaymentCallbackDiagnostic, RevenueEvidence
from app.services import plans
from app.services.billing import hold_plan

pytestmark = pytest.mark.integration
ZERO = {"stored": 0, "duplicate": 0, "not_posted": 0, "unmapped": 0, "test_mode": 0}


@pytest.fixture
def lab(authenticated_world, api):
    w = authenticated_world
    config = api.config.model_copy(
        update={
            "payments_paymob_enabled": True,
            "payments_stripe_enabled": True,
            "payments_whop_enabled": True,
            "payments_kashier_enabled": True,
        }
    )
    clients: dict[str, object] = {}

    def browser(name="owner_a"):
        if name not in clients:
            client = api.new_client(config)
            api.login(client, f"{name}@example.test")
            clients[name] = client
        return clients[name]

    def sources(agency_id=None, client_id=None):
        return f"/agencies/{agency_id or w.a}/clients/{client_id or w.a1}/payment-sources"

    def add(provider, user="owner_a", agency_id=None, client_id=None):
        bodies = {
            "paymob": (
                "",
                {
                    "provider": "paymob",
                    "region": "egypt",
                    "name": "Paymob",
                    "hmac_secret": TEST_SECRET,
                    "live_integration_ids": [LIVE_INTEGRATION],
                },
            ),
            "stripe": (
                "/stripe",
                {"name": "Stripe", "webhook_secret": STRIPE_SECRET, "restricted_key": STRIPE_KEY},
            ),
            "whop": (
                "/whop",
                {
                    "name": "Whop",
                    "business_id": BUSINESS,
                    "environment": "live",
                    "webhook_secret": WHOP_SECRET,
                    "api_key": WHOP_KEY,
                },
            ),
            "kashier": (
                "/kashier",
                {
                    "name": "Kashier",
                    "merchant_id": MERCHANT,
                    "mode": "live",
                    "payment_api_key": KASHIER_KEY,
                },
            ),
        }
        suffix, body = bodies[provider]
        created = browser(user).post(sources(agency_id, client_id) + suffix, json=body)
        assert created.status_code == 201, created.text
        return created.json()

    public = api.new_client(config)
    # Whop's live confirmation reads the fake production API, never Whop.
    whop_production = FakeWhop()
    whop_production.payments = [payment(n) for n in range(1, 21)]
    whop_production.payments.append(payment(60, account_id=OTHER_BUSINESS))
    public.app.state.whop_transport = whop_production

    def post(source, raw, headers, params=None):
        answer = public.post(
            source["callback_path"],
            content=raw,
            params=params,
            headers={"Content-Type": "application/json", **headers},
        )
        assert answer.status_code == 200, answer.text
        return answer

    def paymob(source, obj, kind="TRANSACTION"):
        body, query = signed(obj, TEST_SECRET, kind)
        return post(source, body, {}, query)

    def stripe(source, body):
        raw = json.dumps(body).encode()
        return post(source, raw, {"Stripe-Signature": stripe_sign(raw, STRIPE_SECRET)})

    def whop(source, body):
        raw = json.dumps(body).encode()
        return post(source, raw, whop_sign(raw, WHOP_SECRET))

    def kashier(source, body):
        raw, headers = kashier_sign(body, KASHIER_KEY)
        return post(source, raw, headers)

    def counts(source, user="owner_a", agency_id=None, client_id=None):
        return browser(user).get(sources(agency_id, client_id) + f"/{source['id']}/delivery-counts")

    def rows(source):
        with Session(w.db.migration) as session:
            return session.execute(
                select(PaymentCallbackDiagnostic.outcome, PaymentCallbackDiagnostic.reason).where(
                    PaymentCallbackDiagnostic.source_id == source["id"]
                )
            ).all()

    return SimpleNamespace(
        w=w,
        browser=browser,
        sources=sources,
        add=add,
        paymob=paymob,
        stripe=stripe,
        whop=whop,
        kashier=kashier,
        counts=counts,
        rows=rows,
    )


def _ok(answer):
    assert answer.status_code == 200, answer.text
    return answer.json()


def _sums_hold(result, rows):
    # Every diagnostic row of the source is counted once under its outcome, and the reasons of
    # not_posted and unmapped add up to their outcomes, since every mapper names a reason.
    by_outcome = dict(ZERO)
    for outcome, _ in rows:
        by_outcome[outcome] += 1
    assert result["outcomes"] == by_outcome
    for outcome in ("not_posted", "unmapped"):
        named = sum(item["count"] for item in result["reasons"] if item["outcome"] == outcome)
        assert named == result["outcomes"][outcome]


def test_w1_01_each_provider_shows_the_codes_its_mapper_gives(lab):
    paymob, stripe, whop, kashier = (
        lab.add(provider) for provider in ("paymob", "stripe", "whop", "kashier")
    )
    # Paymob: a sale and its repeat, a test-mode sale, an integration not declared live, an
    # authorization, a card token and a currency Connect does not hold.
    paid = sale()
    for obj in (paid, paid, sale(is_live=False), sale(integration_id=5_000_001)):
        lab.paymob(paymob, obj)
    lab.paymob(paymob, authorization())
    lab.paymob(paymob, token(), kind="TOKEN")
    lab.paymob(paymob, sale(currency="OMR"))
    # Stripe: a captured charge, an event it does not read and a test-mode charge.
    lab.stripe(stripe, stripe_event("charge.succeeded", charge(40), number=40))
    lab.stripe(stripe, stripe_event("customer.created", {"id": "cus_X1"}, number=41))
    lab.stripe(stripe, stripe_event("charge.succeeded", charge(42), number=42, livemode=False))
    # Whop: a paid payment and a payment that production names as another business's.
    lab.whop(whop, whop_event("payment.succeeded", payment(3), number=50))
    lab.whop(whop, whop_event("payment.succeeded", payment(60), number=51))
    # Kashier: a success held by the gate, a pending, a failure and an unsigned order ID.
    unsigned = kashier_transaction(4, signed=tuple(k for k in SIGNED if k != "kashierOrderId"))
    for body in (
        kashier_event(kashier_transaction(1)),
        kashier_event(kashier_transaction(2, status="PENDING")),
        kashier_event(kashier_transaction(3, status="FAILURE")),
        kashier_event(unsigned),
    ):
        lab.kashier(kashier, body)

    result = _ok(lab.counts(paymob))
    assert result == {
        "days": 30,
        "outcomes": {"stored": 1, "duplicate": 1, "not_posted": 1, "unmapped": 2, "test_mode": 2},
        "reasons": [
            {"outcome": "not_posted", "reason": "authorization", "count": 1},
            {"outcome": "test_mode", "reason": "undeclared_integration", "count": 1},
            {"outcome": "unmapped", "reason": "card_token", "count": 1},
            {"outcome": "unmapped", "reason": "unsupported_currency", "count": 1},
        ],
    }
    _sums_hold(result, lab.rows(paymob))

    result = _ok(lab.counts(stripe))
    assert result["outcomes"] == {**ZERO, "stored": 1, "unmapped": 1, "test_mode": 1}
    assert result["reasons"] == [{"outcome": "unmapped", "reason": "unsupported_event", "count": 1}]
    _sums_hold(result, lab.rows(stripe))

    result = _ok(lab.counts(whop))
    assert result["outcomes"] == {**ZERO, "stored": 1, "unmapped": 1}
    assert result["reasons"] == [{"outcome": "unmapped", "reason": "account_mismatch", "count": 1}]
    _sums_hold(result, lab.rows(whop))

    result = _ok(lab.counts(kashier))
    assert result["outcomes"] == {**ZERO, "not_posted": 3, "unmapped": 1}
    assert result["reasons"] == [
        {"outcome": "not_posted", "reason": "amount_unit_unconfirmed", "count": 1},
        {"outcome": "not_posted", "reason": "failed", "count": 1},
        {"outcome": "not_posted", "reason": "pending", "count": 1},
        {"outcome": "unmapped", "reason": "unsigned_field", "count": 1},
    ]
    _sums_hold(result, lab.rows(kashier))


def test_w1_02_a_refund_that_fails_after_it_succeeded_shows_under_failed(lab):
    # 4.3: the refund that succeeded stays posted, the ledger keeps the net, and the later
    # failure is counted as not_posted/failed for Stripe and for Whop.
    stripe, whop = lab.add("stripe"), lab.add("whop")
    lab.stripe(stripe, stripe_event("charge.succeeded", charge(30, amount=12500), number=30))
    lab.stripe(stripe, stripe_event("refund.created", refund(12, 30, amount=2500), number=31))
    failed = refund(12, 30, amount=2500, status="failed")
    lab.stripe(stripe, stripe_event("refund.failed", failed, number=32))
    lab.whop(whop, whop_event("payment.succeeded", payment(9), number=40))
    lab.whop(whop, whop_event("refund.created", whop_refund(5, 9, amount="25.00"), number=41))
    later = whop_refund(5, 9, amount="25.00", status="failed")
    lab.whop(whop, whop_event("refund.updated", later, number=42))
    for source in (stripe, whop):
        result = _ok(lab.counts(source))
        assert result["outcomes"] == {**ZERO, "stored": 2, "not_posted": 1}
        assert result["reasons"] == [{"outcome": "not_posted", "reason": "failed", "count": 1}]
    with Session(lab.w.db.migration) as session:
        kinds = session.execute(
            select(RevenueEvidence.intake, RevenueEvidence.kind).order_by(RevenueEvidence.sequence)
        ).all()
    assert sorted(kinds) == [
        ("stripe", "refund"),
        ("stripe", "sale"),
        ("whop", "refund"),
        ("whop", "sale"),
    ]
    report = _ok(lab.browser().get(f"/agencies/{lab.w.a}/clients/{lab.w.a1}/revenue"))
    totals = {item["currency"]: item for item in report["verified"]["totals"]}
    assert (totals["EGP"]["captured"], totals["EGP"]["net"]) == ("125.00", "100.00")
    assert (totals["USD"]["captured"], totals["USD"]["net"]) == ("125.00", "100.00")


def _insert(lab, source, age, outcome="not_posted", reason="pending"):
    # A diagnostic row received `age` before the database clock, as the migration role.
    with lab.w.db.migration.begin() as db:
        db.execute(
            text(
                "INSERT INTO payment_callback_diagnostics (id, agency_id, client_id, source_id, "
                "delivery_digest, received_at, outcome, reason) SELECT gen_random_uuid(), "
                "agency_id, client_id, id, md5(random()::text) || md5(random()::text), "
                "clock_timestamp() - CAST(:age AS interval), :outcome, :reason "
                "FROM payment_sources WHERE id = :id"
            ),
            {"age": age, "outcome": outcome, "reason": reason, "id": source["id"]},
        )


def test_w1_03_the_window_is_the_last_30_days(lab):
    source = lab.add("stripe")
    _insert(lab, source, "30 days -1 minute")
    _insert(lab, source, "30 days -1 minute", "unmapped", "invalid_time")
    _insert(lab, source, "30 days 1 minute")
    _insert(lab, source, "45 days", "stored", None)
    result = _ok(lab.counts(source))
    assert result["outcomes"] == {**ZERO, "not_posted": 1, "unmapped": 1}
    assert result["reasons"] == [
        {"outcome": "not_posted", "reason": "pending", "count": 1},
        {"outcome": "unmapped", "reason": "invalid_time", "count": 1},
    ]


def test_w1_04_only_the_agency_s_owners_and_admins_read_their_own_source(lab):
    w = lab.w
    mine = lab.add("kashier")
    sibling = lab.add("kashier", client_id=w.a2)
    foreign = lab.add("kashier", user="owner_b", agency_id=w.b, client_id=w.b1)
    for source in (mine, sibling, sibling, foreign, foreign, foreign):
        lab.kashier(source, kashier_event(kashier_transaction(7, status="PENDING")))
    expected = {**ZERO, "not_posted": 1}
    for user in ("owner_a", "admin"):
        assert _ok(lab.counts(mine, user))["outcomes"] == expected
    assert _ok(lab.counts(sibling, client_id=w.a2))["outcomes"] == {**ZERO, "not_posted": 2}
    assert _ok(lab.counts(foreign, "owner_b", w.b, w.b1))["outcomes"] == {**ZERO, "not_posted": 3}
    denied = {"error": "access_denied"}
    refusals = [
        lab.counts(mine, "analyst"),  # a Member of the client
        lab.counts(mine, "viewer"),  # a client viewer
        lab.counts(mine, "owner_b"),  # another agency's Owner
        lab.counts(mine, "analyst", w.b, w.b1),  # an Admin of agency B, through B's path
        lab.counts(sibling),  # a source of another client, through this client's path
        lab.counts(foreign),  # another agency's source, through this agency's path
        lab.counts({"id": str(uuid4())}),  # no such source
    ]
    for answer in refusals:
        assert (answer.status_code, answer.json()) == (403, denied), answer.text
    malformed = lab.browser().get(lab.sources() + "/not-a-uuid/delivery-counts")
    assert malformed.status_code == 422
    # A hold (017-C) refuses new creations only, so the counts stay readable on hold.
    with Session(w.db.migration) as session, session.begin():
        plans.add_assignment(
            session, w.a, hold_plan(session), assigned_by="billing", reason="billing_hold"
        )
    assert _ok(lab.counts(mine))["outcomes"] == expected
    # Only an active agency works: a suspended one is refused like a stranger.
    assert agency_plans.run(w.db.runtime, "suspend", agency=w.a)[0] == 0
    answer = lab.counts(mine)
    assert (answer.status_code, answer.json()) == (403, denied), answer.text


def test_w1_05_an_empty_window_and_an_answer_without_identifiers(lab):
    quiet, busy = lab.add("paymob"), lab.add("stripe")
    assert _ok(lab.counts(quiet)) == {"days": 30, "outcomes": ZERO, "reasons": []}
    sold = charge(77, amount=98765)
    lab.stripe(busy, stripe_event("charge.succeeded", sold, number=77))
    lab.stripe(busy, stripe_event("charge.succeeded", sold, number=78))
    answer = lab.counts(busy)
    result = _ok(answer)
    assert result["outcomes"] == {**ZERO, "stored": 1, "duplicate": 1}
    with Session(lab.w.db.migration) as session:
        digests = session.scalars(select(PaymentCallbackDiagnostic.delivery_digest)).all()
    assert len(digests) == 2
    for value in (
        *digests,
        busy["id"],
        sold["id"],
        "evt_chargesucceeded0000000077",
        "98765",
        "987.65",
        str(lab.w.a),
        str(lab.w.a1),
    ):
        assert value not in answer.text
    # A disabled source keeps its counts until the rows expire.
    off = lab.browser().patch(lab.sources() + f"/{busy['id']}", json={"status": "disabled"})
    assert off.status_code == 200, off.text
    assert _ok(lab.counts(busy))["outcomes"] == result["outcomes"]


@pytest.mark.skipif(
    os.environ.get("TRACKING_REPORT_MEASURE") != "1",
    reason="Set TRACKING_REPORT_MEASURE=1 to record the W1 measurement.",
)
def test_w1_06_measurement_at_a_million_rows(lab, capsys):
    """Contract section 5: 1,000,000 rows in the window over 2 agencies and 100 sources."""
    w = lab.w
    sources = [lab.add("stripe", client_id=w.a1) for _ in range(50)]
    sources += [lab.add("stripe", user="owner_b", agency_id=w.b, client_id=w.b1) for _ in range(50)]
    started = time.perf_counter()
    with w.db.migration.begin() as db:
        db.execute(text("SET LOCAL statement_timeout = 0"))
        db.execute(
            text(
                "INSERT INTO payment_callback_diagnostics (id, agency_id, client_id, source_id, "
                "delivery_digest, received_at, outcome, reason) SELECT gen_random_uuid(), "
                "s.agency_id, s.client_id, s.id, md5(g::text) || md5((g + 1)::text), "
                "clock_timestamp() - (g % 2592000) * interval '1 second', "
                "CASE WHEN g % 5 = 0 THEN 'not_posted' ELSE 'stored' END, "
                "CASE WHEN g % 5 = 0 THEN 'pending' END "
                "FROM generate_series(1, 1000000) AS g "
                "JOIN (SELECT id, agency_id, client_id, row_number() OVER (ORDER BY id) - 1 AS n "
                "FROM payment_sources) AS s ON s.n = g % 100"
            )
        )
        db.execute(text("ANALYZE payment_callback_diagnostics"))
    seeded = time.perf_counter() - started
    try:
        target = sources[0]
        _ok(lab.counts(target))  # warm the plan cache once
        times = []
        for _ in range(5):
            begin = time.perf_counter()
            result = _ok(lab.counts(target))
            times.append(time.perf_counter() - begin)
        assert sum(result["outcomes"].values()) == 10_000
        record = {
            "rows": 1_000_000,
            "seed_seconds": round(seeded, 1),
            "median_seconds": round(statistics.median(times), 3),
            "slowest_seconds": round(max(times), 3),
        }
        with capsys.disabled():
            print("W1-MEASURE " + json.dumps(record, sort_keys=True))
    finally:
        with w.db.migration.begin() as db:
            db.execute(text("TRUNCATE payment_callback_diagnostics"))
