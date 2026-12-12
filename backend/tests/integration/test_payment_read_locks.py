"""No transaction stays open while Stripe or Whop answers (D-145), on disposable PostgreSQL.

PaymentReconciler.run held the agency row FOR UPDATE, and the request held the actor's user and
session rows, while the provider answered; D-144 corrected the same defect in the Paymob lookup
and reported this one. A read-back now authorizes in one transaction, reads the provider holding
no lock and records in a second transaction that checks the actor, the client, the source and its
read key again. The confirmation of a live Whop event by Whop's production API follows the same
rule. A synthetic transport waits on an event, so every change below happens while the provider
holds its answer. No case contacts Stripe or Whop.
"""

import json
import threading
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from stripe_api import KEY as STRIPE_KEY
from stripe_api import SECRET as STRIPE_SECRET
from stripe_api import FakeStripe, charge
from stripe_api import event as stripe_event
from stripe_api import refund as stripe_refund
from stripe_api import sign as stripe_sign
from whop_api import BUSINESS, FakeWhop, payment
from whop_api import KEY as WHOP_KEY
from whop_api import SECRET as WHOP_SECRET
from whop_api import event as whop_event
from whop_api import sign as whop_sign

from app.models import AuditEvent, AuthRateLimit, PaymentCallbackDiagnostic, RevenueEvidence

pytestmark = pytest.mark.integration
NEW_STRIPE_KEY = "rk_live_" + "N" * 16
NEW_WHOP_KEY = "whop-synthetic-api-key-0002"


class Paused:
    """A synthetic provider that holds its first answer until the test releases it."""

    def __init__(self, fake):
        self.fake, self.reached, self.release = fake, threading.Event(), threading.Event()

    def __call__(self, method, url, headers, body):
        if not self.reached.is_set():
            self.reached.set()
            assert self.release.wait(60)
        return self.fake(method, url, headers, body)


# What differs between the two providers: the source's body, its keys route, the fake API with
# one sale (and for Stripe its partial refund), and what a complete read records.
PROVIDERS = {
    "stripe": SimpleNamespace(
        create=("/stripe", {"webhook_secret": STRIPE_SECRET, "restricted_key": STRIPE_KEY}),
        new_key=("stripe-keys", {"restricted_key": NEW_STRIPE_KEY}, NEW_STRIPE_KEY),
        transport="stripe_transport",
        operations=["ch_" + f"{1:024d}", "re_" + f"{1:024d}"],
        totals=("EGP", "125.00", "25.00", "100.00"),
    ),
    "whop": SimpleNamespace(
        create=(
            "/whop",
            {
                "business_id": BUSINESS,
                "environment": "live",
                "webhook_secret": WHOP_SECRET,
                "api_key": WHOP_KEY,
            },
        ),
        new_key=("whop-keys", {"api_key": NEW_WHOP_KEY}, NEW_WHOP_KEY),
        transport="whop_transport",
        operations=["pay_" + f"{1:016d}"],
        totals=("USD", "125.00", "0.00", "125.00"),
    ),
}


def _fake(provider):
    if provider == "stripe":
        fake = FakeStripe()
        fake.objects["charges"] = [charge(1)]
        fake.objects["refunds"] = [stripe_refund(1, 1)]
        return fake
    fake = FakeWhop()
    fake.payments = [payment(1)]
    return fake


@pytest.fixture
def lab(authenticated_world, api):
    w = authenticated_world
    config = api.config.model_copy(
        update={"payments_stripe_enabled": True, "payments_whop_enabled": True}
    )
    clients: dict[str, object] = {}

    # `second` gives the same person a second browser session.
    def browser(name="owner_a", second=False):
        key = f"{name}:{second}"
        if key not in clients:
            client = api.new_client(config)
            api.login(client, f"{name}@example.test")
            clients[key] = client
        return clients[key]

    sources = f"/agencies/{w.a}/clients/{w.a1}/payment-sources"

    def create(provider):
        path, body = PROVIDERS[provider].create
        response = browser().post(sources + path, json={"name": "Shop", **body})
        assert response.status_code == 201, response.text
        return response.json()

    def count(model, *where):
        with Session(w.db.migration) as session:
            return session.scalar(select(func.count()).select_from(model).where(*where))

    def operations():
        with Session(w.db.migration) as session:
            return list(
                session.scalars(
                    select(RevenueEvidence.operation_id).order_by(RevenueEvidence.operation_id)
                )
            )

    def totals():
        response = browser().get(f"/agencies/{w.a}/clients/{w.a1}/revenue")
        assert response.status_code == 200, response.text
        return [
            (item["currency"], item["captured"], item["refunded"], item["net"])
            for item in response.json()["verified"]["totals"]
        ]

    # Ten minutes later: the source may be read back again.
    def later():
        with Session(w.db.migration) as session, session.begin():
            session.execute(delete(AuthRateLimit))

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        browser=browser,
        sources=sources,
        create=create,
        operations=operations,
        totals=totals,
        later=later,
        audits=lambda: count(AuditEvent, AuditEvent.action == "payment_source.reconciled"),
        diagnostics=lambda: count(PaymentCallbackDiagnostic),
    )


def _read_back(lab, provider, source, transport, actor="owner_a"):
    client = lab.browser(actor)
    setattr(client.app.state, PROVIDERS[provider].transport, transport)
    return client.post(lab.sources + f"/{source['id']}/reconcile", json={"days": 30})


def _while_waiting(paused, request, change):
    """Run `request` in a thread; while the provider holds its answer, run `change` and note
    whether the request was still waiting when it returned. The event is released and the thread
    joined whatever happens."""
    answers = {}
    worker = threading.Thread(target=lambda: answers.update(read=request()), name="paused-read")
    worker.start()
    try:
        assert paused.reached.wait(60)
        changed = change()
        waiting = worker.is_alive()
    finally:
        paused.release.set()
        worker.join(60)
    assert not worker.is_alive()
    return answers["read"], changed, waiting


# An unrelated change of the same agency, by another manager or by the same Owner in a second
# session, finishes while the provider holds its answer; the read then records once.
@pytest.mark.parametrize("second_owner_session", [False, True])
@pytest.mark.parametrize("provider", sorted(PROVIDERS))
def test_prl_01_an_unrelated_change_finishes_while_the_provider_answers(
    lab, provider, second_owner_session
):
    source = lab.create(provider)
    lab.browser()
    other = lab.browser("owner_a", True) if second_owner_session else lab.browser("admin")
    paused = Paused(_fake(provider))
    answer, renamed, waiting = _while_waiting(
        paused,
        lambda: _read_back(lab, provider, source, paused),
        lambda: other.patch(
            f"/agencies/{lab.w.a}/clients/{lab.w.a2}", json={"name": "Renamed meanwhile"}
        ),
    )
    assert renamed.status_code == 200, renamed.text
    assert waiting and renamed.json()["name"] == "Renamed meanwhile"
    assert answer.status_code == 200, answer.text
    expected = PROVIDERS[provider]
    assert answer.json()["outcomes"]["stored"] == len(expected.operations)
    assert lab.operations() == expected.operations
    assert lab.totals() == [expected.totals]
    assert lab.audits() == 1
    # A second read, ten minutes later, finds the same payments and counts nothing again.
    lab.later()
    again = _read_back(lab, provider, source, paused.fake)
    assert again.status_code == 200, again.text
    assert again.json()["outcomes"]["duplicate"] == len(expected.operations)
    assert lab.operations() == expected.operations and lab.totals() == [expected.totals]


def _client_status(lab, status):
    return lab.browser().patch(f"/agencies/{lab.w.a}/clients/{lab.w.a1}", json={"status": status})


def _role(lab, role):
    return lab.browser().patch(f"/agencies/{lab.w.a}/members/{lab.w.admin}", json={"role": role})


def _source_status(lab, provider, source, status):
    return lab.browser().patch(lab.sources + f"/{source['id']}", json={"status": status})


def _replace_key(lab, provider, source):
    route, body, _ = PROVIDERS[provider].new_key
    return lab.browser().put(lab.sources + f"/{source['id']}/{route}", json=body)


# The change made while the provider answers, the refusal of the read, and the way back.
CHANGES = {
    "source_disabled": (
        lambda lab, p, s: _source_status(lab, p, s, "disabled"),
        (409, {"error": "source_inactive"}),
        lambda lab, p, s: _source_status(lab, p, s, "active"),
    ),
    "read_key_replaced": (_replace_key, (409, {"error": "source_changed"}), None),
    "role_lowered": (
        lambda lab, p, s: _role(lab, "analyst"),
        (403, {"error": "access_denied"}),
        lambda lab, p, s: _role(lab, "admin"),
    ),
    "client_archived": (
        lambda lab, p, s: _client_status(lab, "archived"),
        (403, {"error": "access_denied"}),
        lambda lab, p, s: _client_status(lab, "active"),
    ),
}


# A change made while the provider answers discards the answer: nothing is recorded or audited.
# The read still counts against the source's limit; a later one records each payment once.
@pytest.mark.parametrize("case", sorted(CHANGES))
@pytest.mark.parametrize("provider", sorted(PROVIDERS))
def test_prl_02_a_change_while_the_provider_answers_discards_its_answer(lab, provider, case):
    change, refused, restore = CHANGES[case]
    source = lab.create(provider)
    lab.browser()
    lab.browser("admin")
    paused = Paused(_fake(provider))
    answer, changed, waiting = _while_waiting(
        paused,
        lambda: _read_back(lab, provider, source, paused, "admin"),
        lambda: change(lab, provider, source),
    )
    assert changed.status_code in (200, 204), changed.text
    assert waiting
    assert (answer.status_code, answer.json()) == refused
    assert lab.operations() == [] and lab.audits() == 0
    if restore is not None:
        restored = restore(lab, provider, source)
        assert restored.status_code in (200, 204), restored.text
    else:
        paused.fake.key = PROVIDERS[provider].new_key[2]
    assert lab.totals() == []
    often = _read_back(lab, provider, source, paused.fake)
    assert (often.status_code, often.json()) == (429, {"error": "rate_limited"})
    lab.later()
    again = _read_back(lab, provider, source, paused.fake)
    assert again.status_code == 200, again.text
    assert lab.operations() == PROVIDERS[provider].operations
    assert lab.totals() == [PROVIDERS[provider].totals]
    assert lab.audits() == 1


# The route authenticates in its own transactions instead of the request's, with the same browser
# checks: a session cookie, no Authorization header, an allowed Origin and the CSRF token.
def test_prl_03_the_read_back_route_keeps_the_browser_checks(lab):
    source = lab.create("stripe")
    fake = _fake("stripe")
    path, body = lab.sources + f"/{source['id']}/reconcile", {"days": 30}
    anonymous = lab.api.new_client(lab.config).post(path, json=body)
    assert (anonymous.status_code, anonymous.json()) == (401, {"error": "authentication_required"})
    client = lab.browser()
    client.app.state.stripe_transport = fake
    for headers, expected in (
        ({"X-CSRF-Token": "not-the-session-token"}, (403, {"error": "csrf_failed"})),
        ({"Origin": "https://elsewhere.example"}, (403, {"error": "origin_not_allowed"})),
        ({"Authorization": "Bearer synthetic"}, (401, {"error": "authentication_required"})),
    ):
        response = client.post(path, json=body, headers=headers)
        assert (response.status_code, response.json()) == expected, headers
    for name in ("analyst", "viewer", "owner_b"):
        assert _read_back(lab, "stripe", source, fake, name).status_code in (403, 404)
    assert fake.calls == [] and lab.operations() == []


# A callback that arrives while the read waits is recorded at once, and the read then finds it
# stored: the payment counts once.
def test_prl_04_a_callback_during_the_read_counts_once(lab):
    source = lab.create("stripe")
    public = lab.api.new_client(lab.config)
    raw = json.dumps(stripe_event("charge.succeeded", charge(1))).encode()
    paused = Paused(_fake("stripe"))
    answer, delivered, waiting = _while_waiting(
        paused,
        lambda: _read_back(lab, "stripe", source, paused),
        lambda: public.post(
            source["callback_path"],
            content=raw,
            headers={"Content-Type": "application/json", "Stripe-Signature": stripe_sign(raw)},
        ),
    )
    assert delivered.status_code == 200 and waiting
    assert answer.status_code == 200, answer.text
    outcomes = answer.json()["outcomes"]
    assert (outcomes["stored"], outcomes["duplicate"]) == (1, 1)
    assert lab.operations() == PROVIDERS["stripe"].operations
    assert lab.totals() == [PROVIDERS["stripe"].totals]


def _deliver_whop(lab, client, source, transport):
    raw = json.dumps(whop_event("payment.succeeded", payment(1))).encode()
    client.app.state.whop_transport = transport
    return client.post(
        source["callback_path"],
        content=raw,
        headers={"Content-Type": "application/json", **whop_sign(raw)},
    )


# The confirmation of a live Whop event by Whop's production API: a source turned off or a key
# replaced while Whop answers discards the confirmation; Whop's next delivery posts once.
@pytest.mark.parametrize("case", ["read_key_replaced", "source_disabled"])
def test_prl_05_a_change_while_whop_confirms_discards_the_confirmation(lab, case):
    source = lab.create("whop")
    lab.browser()
    public = lab.api.new_client(lab.config)
    paused = Paused(_fake("whop"))
    change = CHANGES[case][0]
    answer, changed, waiting = _while_waiting(
        paused,
        lambda: _deliver_whop(lab, public, source, paused),
        lambda: change(lab, "whop", source),
    )
    assert changed.status_code == 200, changed.text
    assert waiting
    expected = {
        "read_key_replaced": (503, "source_changed"),
        "source_disabled": (401, "invalid_signature"),
    }
    assert (answer.status_code, answer.json()["error"]) == expected[case]
    assert lab.operations() == [] and lab.diagnostics() == 0 and lab.totals() == []
    if case == "source_disabled":
        assert _source_status(lab, "whop", source, "active").status_code == 200
    else:
        paused.fake.key = NEW_WHOP_KEY
    for _ in range(2):
        assert _deliver_whop(lab, public, source, paused.fake).status_code == 200
    assert lab.operations() == PROVIDERS["whop"].operations
    assert lab.totals() == [PROVIDERS["whop"].totals]
    assert lab.diagnostics() == 2


# While Whop confirms, another change of the same source's agency finishes, and the event posts.
def test_prl_06_an_unrelated_change_finishes_while_whop_confirms(lab):
    source = lab.create("whop")
    lab.browser()
    public = lab.api.new_client(lab.config)
    paused = Paused(_fake("whop"))
    answer, renamed, waiting = _while_waiting(
        paused,
        lambda: _deliver_whop(lab, public, source, paused),
        lambda: lab.browser().patch(
            f"/agencies/{lab.w.a}/clients/{lab.w.a1}", json={"name": "Renamed meanwhile"}
        ),
    )
    assert renamed.status_code == 200 and waiting
    assert answer.status_code == 200, answer.text
    assert lab.operations() == PROVIDERS["whop"].operations
    assert lab.diagnostics() == 1
