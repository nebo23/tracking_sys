"""Specification 021-A6.3 Kashier payment sources on disposable PostgreSQL (D-122 GP-04, WA-9).

An Owner or Admin adds a Kashier source bound to a declared merchant ID and a declared mode, with
the mode's Payment API Key, sealed. Kashier's signed events are verified over signatureKeys and
answered 200 without a body. Each leaves one diagnostic row, and none posts (D-136 (4)):
- a verified SUCCESS is held by the gate (amount_unit_unconfirmed), whatever the unsigned
  operation says;
- every event of a test-mode source is test_mode;
- an unsigned relied-upon field is unmapped (unsigned_field).
No delivery is marked processed, so a repeat is answered 200 again and the gate never makes a later
delivery a duplicate. The read-back refuses a Kashier source. Every case asserts stored rows, and
the money cases also the revenue reads. Synthetic values only; nothing calls Kashier.
"""
# ruff: noqa: F811

import json
from types import SimpleNamespace
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from kashier_api import (
    KEY,
    MERCHANT,
    NEW_KEY,
    OTHER_KEY,
    SIGNED,
    event,
    sign,
    transaction,
)
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from stripe_api import KEY as STRIPE_KEY
from stripe_api import SECRET as STRIPE_SECRET
from test_commerce_shopify import lab as shop_lab  # noqa: F401  (fixture)
from whop_api import BUSINESS as WHOP_BUSINESS
from whop_api import KEY as WHOP_KEY
from whop_api import SECRET as WHOP_SECRET

from app.config import BACKEND_ROOT
from app.models import (
    AuditEvent,
    PaymentCallbackDiagnostic,
    PaymentSource,
    PaymentSourceSecret,
    RevenueEvidence,
)

pytestmark = pytest.mark.integration
PAYMOB = {
    "provider": "paymob",
    "region": "egypt",
    "name": "Paymob",
    "hmac_secret": "p" * 20,
    "live_integration_ids": [1],
}
GATED = ("not_posted", "amount_unit_unconfirmed")


@pytest.fixture
def pay(authenticated_world, api):
    w = authenticated_world
    config = api.config.model_copy(
        update={
            "payments_kashier_enabled": True,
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
            "name": "Kashier shop",
            "merchant_id": MERCHANT,
            "mode": "live",
            "payment_api_key": KEY,
            **extra,
        }
        return browser(user).post(sources(client_id) + "/kashier", json=body)

    public = api.new_client(config)

    def deliver(source, body, key=KEY, headers=None, settings=None, raw=None):
        content, signed = sign(body, key)
        client = public if settings is None else api.new_client(settings)
        return client.post(
            source["callback_path"],
            content=content if raw is None else raw,
            headers={
                "Content-Type": "application/json",
                **(signed if headers is None else headers),
            },
        )

    def evidence():
        with Session(w.db.migration, expire_on_commit=False) as session:
            return list(session.scalars(select(RevenueEvidence)))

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

    def ledger():
        answer = browser().get(f"/agencies/{w.a}/clients/{w.a1}/revenue")
        assert answer.status_code == 200, answer.text
        return {item["currency"]: item for item in answer.json()["verified"]["totals"]}

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        browser=browser,
        sources=sources,
        add=add,
        deliver=deliver,
        evidence=evidence,
        diagnostics=diagnostics,
        ledger=ledger,
    )


def _source(pay, **extra):
    created = pay.add(**extra)
    assert created.status_code == 201, created.text
    return created.json()


def test_a63_01_a_source_binds_its_declared_merchant_and_mode_and_seals_its_key(pay):
    created = pay.add(mode="test")
    assert created.status_code == 201, created.text
    source = created.json()
    assert (
        source["provider"],
        source["region"],
        source["live_integration_ids"],
        source["account_ref"],
        source["environment"],
        source["status"],
    ) == ("kashier", "egypt", [], MERCHANT, "test", "active")
    assert source["callback_path"].startswith("/payments/kashier/callback/ppk_")
    assert KEY not in created.text
    with Session(pay.w.db.migration) as session:
        rows = session.scalars(select(PaymentSourceSecret)).all()
        assert [(row.purpose, row.version) for row in rows] == [("signing", 1)]
        assert KEY.encode() not in bytes(rows[0].ciphertext)
    listed = pay.browser().get(pay.sources())
    assert listed.status_code == 200 and KEY not in listed.text
    [item] = listed.json()
    assert (item["account_ref"], item["environment"]) == (MERCHANT, "test")
    path = pay.sources() + f"/{source['id']}"
    for route, body in (
        ("/secret", {"hmac_secret": "x" * 20}),
        ("/stripe-keys", {"restricted_key": "rk_live_" + "N" * 16}),
        ("/whop-keys", {"api_key": "w" * 20}),
    ):
        answer = pay.browser().put(path + route, json=body)
        assert (answer.status_code, answer.json()) == (409, {"error": "provider_mismatch"})
    # The merchant and the mode are fixed when the source is created.
    for change in ({"live_integration_ids": [1]}, {"environment": "live"}, {"account_ref": "x"}):
        assert pay.browser().patch(path, json=change).status_code == 422
    for bad in (
        {"merchant_id": "mid-12345-678"},
        {"merchant_id": "MID-"},
        {"merchant_id": "MID-1_2"},
        {"merchant_id": WHOP_BUSINESS},
        {"mode": "sandbox"},
        {"mode": "LIVE"},
        {"payment_api_key": "short"},
        {"payment_api_key": "a key with spaces 0001"},
        # The Secret Key is not collected in this unit (fact sheet section 4).
        {"secret_key": "ksk_test_synthetic"},
    ):
        assert pay.add(**bad).status_code == 422, bad
    with Session(pay.w.db.migration) as session:
        assert session.scalar(select(PaymentSource.provider)) == "kashier"
        assert len(session.scalars(select(PaymentSource)).all()) == 1


def test_a63_02_roles_tenants_the_switch_and_the_read_back(pay):
    for name in ("analyst", "viewer", "owner_b"):
        assert pay.add(user=name).status_code in {403, 404}
    closed = pay.config.model_copy(update={"payments_kashier_enabled": False})
    refused = pay.browser("owner_a", closed).post(
        pay.sources() + "/kashier",
        json={"name": "K", "merchant_id": MERCHANT, "mode": "live", "payment_api_key": KEY},
    )
    assert (refused.status_code, refused.json()) == (503, {"error": "payments_unavailable"})
    source = _source(pay)
    off = pay.deliver(source, event(transaction(1)), settings=closed)
    assert (off.status_code, off.json()) == (503, {"error": "payments_unavailable"})
    # A Kashier source is never read back: nothing here reads Kashier.
    read = pay.browser().post(pay.sources() + f"/{source['id']}/reconcile", json={"days": 30})
    assert (read.status_code, read.json()) == (409, {"error": "provider_mismatch"})
    other = pay.browser("owner_b")
    mine = pay.sources()
    theirs = pay.sources(pay.w.b1, pay.w.b)
    for base in (mine, theirs):
        target = f"{base}/{source['id']}"
        assert other.patch(target, json={"status": "disabled"}).status_code in {403, 404}
        assert other.put(
            target + "/kashier-key", json={"payment_api_key": NEW_KEY}
        ).status_code in {
            403,
            404,
        }
    assert other.get(mine).status_code in {403, 404}
    listed = other.get(theirs)
    assert listed.status_code == 200 and source["id"] not in listed.text
    with Session(pay.w.db.migration) as session:
        stored = session.get(PaymentSource, UUID(source["id"]))
        assert (stored.status, stored.agency_id) == ("active", pay.w.a)
    assert pay.diagnostics() == []


def test_a63_03_a_verified_success_is_held_and_a_repeat_is_never_a_duplicate(pay):
    source = _source(pay)
    sale = event(transaction(2, amount=125), "pay")
    refund = event(transaction(3, amount=25, kashierOrderId="synthetic-kashier-order-2"), "refund")
    answers = [pay.deliver(source, body) for body in (sale, refund, sale, sale)]
    # Kashier asks for no body; 200 acknowledges each delivery, and no delivery is answered 409.
    assert [(answer.status_code, answer.content) for answer in answers] == [(200, b"")] * 4
    assert pay.diagnostics() == [GATED] * 4
    assert pay.evidence() == []
    # A sale of 125 and a refund of 25 count nothing while the gate is closed.
    assert pay.ledger() == {}
    with pay.w.db.migration.connect() as db:
        result = db.execute(text("SELECT * FROM payment_callback_diagnostics"))
        columns = set(result.keys())
        stored = json.dumps([list(map(str, row)) for row in result])
    # A row has no column for an amount, a card or an identifier of Kashier's (structural), and
    # none of the delivery's texts appears in it. Only texts that random IDs, digests and times
    # cannot contain are searched for.
    assert columns == {
        "id",
        "agency_id",
        "client_id",
        "source_id",
        "delivery_digest",
        "received_at",
        "outcome",
        "reason",
    }
    for value in (
        "Synthetic Holder",
        "billing@example.test",
        "synthetic-order-2",
        "synthetic-kashier-order-2",
        "TX-000000002",
        "TEST-ORD-00002",
    ):
        assert value not in stored


def test_a63_04_test_mode_pending_failed_and_unsigned_events_post_nothing(pay):
    test = _source(pay, name="Kashier test", mode="test")
    for body in (event(transaction(4)), event(transaction(5, status="FAILURE"), "refund")):
        assert pay.deliver(test, body).status_code == 200
    live = _source(pay)
    unsigned = transaction(6, signed=tuple(key for key in SIGNED if key != "kashierOrderId"))
    for body in (
        event(transaction(7, status="PENDING")),
        event(transaction(8, status="FAILURE")),
        event(transaction(9, status="VOIDED")),
        event(unsigned),
        event(transaction(10, currency="XYZ")),
        event(transaction(11, amount="0")),
    ):
        assert pay.deliver(live, body).status_code == 200
    assert pay.diagnostics() == [
        ("test_mode", None),
        ("test_mode", None),
        ("not_posted", "pending"),
        ("not_posted", "failed"),
        ("unmapped", "unsupported_state"),
        ("unmapped", "unsigned_field"),
        ("unmapped", "unsupported_currency"),
        ("unmapped", "invalid_amount"),
    ]
    assert pay.evidence() == [] and pay.ledger() == {}


def test_a63_05_signatures_keys_and_the_route(pay):
    source = _source(pay)
    body = event(transaction(12))
    content, valid = sign(body)
    tampered = content.replace(b'"amount": 123.45', b'"amount": 923.45')
    assert tampered != content
    for raw, headers in (
        (None, sign(body, OTHER_KEY)[1]),
        (tampered, valid),
        (None, {}),
        (None, {"x-kashier-signature": "sha256=" + valid["x-kashier-signature"]}),
        (b"not json", valid),
    ):
        answer = pay.deliver(source, body, headers=headers, raw=raw)
        assert (answer.status_code, answer.json()) == (401, {"error": "invalid_signature"})
    # Kashier does not sign the operation: changing it leaves the signature valid, and the
    # outcome is the same gate.
    swapped = content.replace(b'"event": "pay"', b'"event": "refund"')
    assert pay.deliver(source, body, headers=valid, raw=swapped).status_code == 200
    # Another provider's key on the Kashier route, an unknown key and a disabled source: one 401.
    stripe_source = pay.browser().post(
        pay.sources() + "/stripe",
        json={"name": "Stripe", "webhook_secret": STRIPE_SECRET, "restricted_key": STRIPE_KEY},
    )
    whop_source = pay.browser().post(
        pay.sources() + "/whop",
        json={
            "name": "Whop",
            "business_id": WHOP_BUSINESS,
            "environment": "live",
            "webhook_secret": WHOP_SECRET,
            "api_key": WHOP_KEY,
        },
    )
    paymob_source = pay.browser().post(pay.sources(), json=PAYMOB)
    assert stripe_source.status_code == whop_source.status_code == paymob_source.status_code == 201
    keys = [
        item.json()["callback_path"].rsplit("/", 1)[1]
        for item in (stripe_source, whop_source, paymob_source)
    ]
    for key in (*keys, "ppk_" + "z" * 43, "not-a-key"):
        assert (
            pay.deliver({"callback_path": f"/payments/kashier/callback/{key}"}, body).status_code
            == 401
        )
    # The Kashier source's key on the Whop and Stripe routes is refused as well.
    mine = source["callback_path"].rsplit("/", 1)[1]
    for route in ("whop", "stripe", "paymob"):
        target = {"callback_path": f"/payments/{route}/callback/{mine}"}
        assert pay.deliver(target, body).status_code == 401
    path = pay.sources() + f"/{source['id']}"
    assert pay.browser().patch(path, json={"status": "disabled"}).status_code == 200
    assert pay.deliver(source, event(transaction(13))).status_code == 401
    # Only the verified delivery left a row.
    assert pay.diagnostics() == [GATED]
    assert pay.evidence() == []


def test_a63_06_a_replaced_key_overlaps_for_a_day(pay):
    source = _source(pay)
    path = pay.sources() + f"/{source['id']}/kashier-key"
    assert pay.browser().put(path, json={}).status_code == 422
    assert pay.browser().put(path, json={"payment_api_key": "short"}).status_code == 422
    replaced = pay.browser().put(path, json={"payment_api_key": NEW_KEY})
    assert replaced.status_code == 200, replaced.text
    assert NEW_KEY not in replaced.text
    # The previous key stays valid for 24 hours; the new one works at once.
    assert pay.deliver(source, event(transaction(14))).status_code == 200
    assert pay.deliver(source, event(transaction(15)), NEW_KEY).status_code == 200
    assert pay.deliver(source, event(transaction(16)), OTHER_KEY).status_code == 401
    with Session(pay.w.db.migration) as session:
        rows = session.scalars(
            select(PaymentSourceSecret).order_by(PaymentSourceSecret.version)
        ).all()
        found = {(row.purpose, row.version): row.retires_at for row in rows}
        assert session.scalar(
            select(AuditEvent.id).where(AuditEvent.action == "payment_source.secret_replaced")
        )
    assert set(found) == {("signing", 1), ("signing", 2)}
    assert found[("signing", 1)] is not None and found[("signing", 2)] is None
    stripe_source = pay.browser().post(
        pay.sources() + "/stripe",
        json={"name": "Stripe", "webhook_secret": STRIPE_SECRET, "restricted_key": STRIPE_KEY},
    )
    keys = pay.browser().put(
        pay.sources() + f"/{stripe_source.json()['id']}/kashier-key",
        json={"payment_api_key": NEW_KEY},
    )
    assert (keys.status_code, keys.json()) == (409, {"error": "provider_mismatch"})


def test_a63_07_a_kashier_source_needs_the_overlap_confirmation_in_both_orders(shop_lab):
    lab, w = shop_lab, shop_lab.w
    settings = lab.config.model_copy(update={"payments_kashier_enabled": True})
    lab.order(41, transactions=[{"kind": "SALE"}])
    connection = lab.connect("owner_a", w.a, w.a1)
    lab.drain()
    path = f"/agencies/{w.a}/clients/{w.a1}/payment-sources"
    body = {"name": "Kashier shop", "merchant_id": MERCHANT, "mode": "live", "payment_api_key": KEY}
    created = lab.browser("owner_a", settings).post(path + "/kashier", json=body)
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
    again = lab.browser("owner_a", settings).post(path + "/kashier", json=body)
    assert (again.status_code, again.json()) == (409, {"error": "overlap_confirmation_required"})
    ok = lab.browser("owner_a", settings).post(
        path + "/kashier", json={**body, "confirm_no_overlap": True}
    )
    assert ok.status_code == 201, ok.text
    # Turning the first source off and on again asks once more.
    first = f"{path}/{created.json()['id']}"
    assert (
        lab.browser("owner_a", settings).patch(first, json={"status": "disabled"}).status_code
        == 200
    )
    on = lab.browser("owner_a", settings).patch(first, json={"status": "active"})
    assert (on.status_code, on.json()) == (409, {"error": "overlap_confirmation_required"})


def test_a63_08_the_schema_binds_a_merchant_and_a_mode_to_kashier_sources_only(pay):
    _source(pay)
    assert pay.browser().post(pay.sources(), json=PAYMOB).status_code == 201
    # The database holds the binding even if the application did not (0046).
    for statement, constraint in (
        (
            "UPDATE payment_sources SET environment = 'sandbox' WHERE provider = 'kashier'",
            "valid_account_binding",
        ),
        (
            "UPDATE payment_sources SET environment = NULL WHERE provider = 'kashier'",
            "valid_account_binding",
        ),
        (
            "UPDATE payment_sources SET account_ref = NULL WHERE provider = 'kashier'",
            "valid_account_binding",
        ),
        (
            "UPDATE payment_sources SET account_ref = 'MID 1' WHERE provider = 'kashier'",
            "valid_account_binding",
        ),
        (
            "UPDATE payment_sources SET account_ref = 'MID-1' WHERE provider = 'paymob'",
            "valid_account_binding",
        ),
        ("UPDATE payment_sources SET region = 'global' WHERE provider = 'kashier'", "valid_region"),
        (
            "UPDATE payment_sources SET live_integration_ids = '{1}' WHERE provider = 'kashier'",
            "valid_live_integrations",
        ),
    ):
        with pytest.raises(IntegrityError, match=constraint):
            with pay.w.db.migration.begin() as db:
                db.execute(text(statement))


def test_a63_09_the_downgrade_refuses_stored_kashier_state(pay):
    source = _source(pay)
    assert pay.deliver(source, event(transaction(17))).status_code == 200
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="Kashier"):
        command.downgrade(config, "0045_whop_payments")
    with pay.w.db.migration.connect() as db:
        assert db.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            "0049_woocommerce_commerce"
        )
        assert db.execute(text("SELECT count(*) FROM payment_sources")).scalar_one() == 1
    assert pay.diagnostics() == [GATED]


def test_a63_11_the_downgrade_refuses_a_diagnostic_with_a_new_reason(pay):
    paymob = pay.browser().post(pay.sources(), json=PAYMOB)
    assert paymob.status_code == 201, paymob.text
    # Only Kashier sources give these reasons; one row of another source is enough to refuse.
    with pay.w.db.migration.begin() as db:
        db.execute(
            text(
                "INSERT INTO payment_callback_diagnostics (id, agency_id, client_id, source_id, "
                "delivery_digest, received_at, outcome, reason) SELECT gen_random_uuid(), "
                "agency_id, client_id, id, repeat('a', 64), now(), 'unmapped', 'unsigned_field' "
                "FROM payment_sources"
            )
        )
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="Kashier"):
        command.downgrade(config, "0045_whop_payments")
    with pay.w.db.migration.connect() as db:
        assert db.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            "0049_woocommerce_commerce"
        )


def test_a63_10_an_oversized_body_is_refused_before_anything_is_read(pay):
    source = _source(pay)
    # Above the 16 KiB default and within the route's 64 KiB: received.
    within = pay.deliver(source, event(transaction(18, padding="x" * 40000)))
    assert (within.status_code, within.content) == (200, b"")
    data = transaction(19, padding="x" * 70000)
    answer = pay.deliver(source, event(data))
    assert answer.status_code == 413, answer.text
    assert pay.diagnostics() == [GATED]
