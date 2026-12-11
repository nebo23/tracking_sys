"""Specification 021-A5 ManyChat External Requests on disposable PostgreSQL (D-138 (3), D-143).

A ManyChat source takes the key Connect issued, in X-Connect-Key. A request's event_key is its
stable reference: every repeat is a duplicate for as long as the referral row is kept, whatever
its body, after the delivery row has gone and when repeats arrive together. A referral becomes a
lead only through a one-time form reference (D-129), and never twice. Every case asserts stored
rows, not only HTTP statuses. The manychat.external_request rule is stale on main, so the
fixture marks it current for the test process only; the gate cases use the stale rule as it is.
Synthetic values only; nothing calls ManyChat.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from attribution_support import make_attribution_world
from identity_support import make_identity_world
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app.config import BACKEND_ROOT
from app.models import (
    AuditEvent,
    CollectedEvent,
    ContinuityHandoff,
    IntegrationDelivery,
    IntegrationSource,
    IntegrationSourceSecret,
    ManychatReferral,
)
from app.privacy import providers
from app.services.integrations import body_digest
from app.services.lifecycle import run_lifecycle
from app.services.manychat import event_digest, receive_manychat

pytestmark = pytest.mark.integration

RULE = "manychat.external_request"
TOKEN_PREFIX = "sbj_"
# The rules as they stand on main, where the ManyChat rule is stale.
MAIN_RULES = providers.RULES


def current_rules(review: date = date(2027, 12, 11)) -> tuple:
    item = providers.rule(RULE)
    current = replace(item, status=providers.RuleStatus.CURRENT, review_due_at=review)
    return tuple(current if rule is item else rule for rule in providers.RULES)


def referral(event_key="contact-314:welcome", **fields) -> dict:
    return {"event_key": event_key, **fields}


@pytest.fixture
def mc(authenticated_world, api, monkeypatch):
    w = authenticated_world
    monkeypatch.setattr(providers, "RULES", current_rules())
    config = api.config.model_copy(update={"integrations_manychat_enabled": True})

    def browser(name="owner_a", settings=None):
        client = api.new_client(settings or config)
        api.login(client, f"{name}@example.test")
        return client

    def sources(agency=None, client=None):
        return f"/agencies/{agency or w.a}/clients/{client or w.a1}/integration-sources"

    def create(name="owner_a", agency=None, client=None, settings=None, **extra):
        body = {"kind": "manychat", "name": "Synthetic ManyChat flow", **extra}
        return browser(name, settings).post(sources(agency, client), json=body)

    created = create()
    assert created.status_code == 201, created.text
    source, key = created.json()["source"], created.json()["signing_secret"]
    public = api.new_client(config)

    def send(body, key=key, path=None, client=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"}
        if key is not None:
            headers["X-Connect-Key"] = key
        return (client or public).post(
            path or source["callback_path"], content=raw, headers=headers
        )

    identity = make_identity_world(w, api)

    def issue(token=None, client_id=None):
        token = token or identity.browser_subject(client_id=client_id or w.a1)["subject_token"]
        issued = identity.public_post(
            "continuity-references",
            {"subject_token": token, "destination": "manychat"},
            client_id or w.a1,
        )
        assert issued.status_code == 201, issued.text
        return token, issued.json()["reference"]

    def report(name="owner_a", agency=None, client=None, **query):
        path = f"/agencies/{agency or w.a}/clients/{client or w.a1}/manychat/referrals"
        return browser(name).get(path, params=query)

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        browser=browser,
        sources=sources,
        create=create,
        source=source,
        key=key,
        send=send,
        identity=identity,
        issue=issue,
        report=report,
    )


def _rows(w, model, *conditions):
    with Session(w.db.migration, expire_on_commit=False) as session:
        return list(session.scalars(select(model).where(*conditions)))


def _deliveries(w, source_id=None):
    with Session(w.db.migration) as session:
        query = select(IntegrationDelivery.outcome, IntegrationDelivery.reason)
        if source_id is not None:
            query = query.where(IntegrationDelivery.source_id == UUID(source_id))
        return [
            tuple(row) for row in session.execute(query.order_by(IntegrationDelivery.received_at))
        ]


def _leads(w):
    return _rows(w, CollectedEvent, CollectedEvent.event_type == "lead_signal")


def test_a5_01_a_source_gets_a_key_shown_once_and_sealed(mc):
    w = mc.w
    assert mc.source["kind"] == "manychat" and mc.source["status"] == "active"
    assert mc.source["callback_path"].startswith("/integrations/manychat/isk_")
    assert (mc.source["form_id"], mc.source["connection_id"], mc.source["funnel_id"]) == (
        None,
        None,
        None,
    )
    assert mc.key.startswith("mck_") and len(mc.key) == 47
    listed = mc.browser().get(mc.sources()).json()
    assert mc.key not in json.dumps(listed)
    [sealed] = _rows(w, IntegrationSourceSecret)
    assert sealed.version == 1 and mc.key.encode() not in sealed.ciphertext
    [audit] = _rows(w, AuditEvent, AuditEvent.action == "integration.created")
    assert audit.resource_id == UUID(mc.source["id"])
    # The key is issued by Connect: no client secret, form, connection or funnel is taken.
    assert mc.create(secret="a-client-chosen-secret-01").status_code == 422
    assert mc.create(form_id="Abc123").status_code == 422
    assert mc.create(funnel_id="77").status_code == 422
    for name in ("analyst", "viewer", "owner_b"):
        assert mc.create(name=name).status_code in {403, 404}
    assert [row.kind for row in _rows(w, IntegrationSource)] == ["manychat"]


def test_a5_02_a_retried_referral_makes_one_lead_and_one_conversion(mc):
    w = mc.w
    aw = make_attribution_world(mc.identity)
    person = aw.person("manychat.buyer@example.test")
    _, reference = mc.issue(person.token)
    first = referral(flow="Welcome", campaign="Ramadan", content="Reel 3", ts_ref=reference)
    assert mc.send(first).status_code == 200
    [lead] = _leads(w)
    assert (lead.channel, lead.trust_rank, lead.integration_source_id) == (
        "webhook",
        2,
        UUID(mc.source["id"]),
    )
    assert lead.payload == {"action": "form_submitted"}
    assert _deliveries(w) == [("applied", "linked")]
    # The same request again, the same event_key with another body and a fresh reference, and
    # the same request after the delivery row has gone: each is a duplicate and stores nothing.
    _, second_reference = mc.issue(person.token)
    assert mc.send(first).status_code == 200
    other = referral(flow="Other", ad_id="120210000000000001", ts_ref=second_reference)
    assert mc.send(other).status_code == 200
    with Session(w.db.migration) as session, session.begin():
        session.execute(delete(IntegrationDelivery))
    assert mc.send(first).status_code == 200
    assert mc.send(other).status_code == 200
    [stored] = _rows(w, ManychatReferral)
    assert (stored.flow, stored.campaign, stored.content, stored.ad_id) == (
        "Welcome",
        "Ramadan",
        "Reel 3",
        None,
    )
    assert len(_leads(w)) == 1 and _deliveries(w) == []
    # The duplicate redeemed nothing: the second reference is still open.
    [kept] = _rows(w, ContinuityHandoff, ContinuityHandoff.consumed_at.is_(None))
    assert kept.destination == "manychat"
    # The attribution worker makes one lead conversion of the one lead.
    aw.settle()
    conversions = [row for row in aw.conversions() if row.lead_event_id is not None]
    assert [row.lead_event_id for row in conversions] == [lead.event_id]
    assert mc.report().json()["total"] == 1


def test_a5_03_concurrent_repeats_store_one_referral_and_one_lead(mc):
    w = mc.w
    _, reference = mc.issue()
    raw = json.dumps(referral("contact-777:welcome", ts_ref=reference)).encode()
    gate = Barrier(4)

    def deliver():
        gate.wait()
        with Session(w.db.runtime, expire_on_commit=False) as session, session.begin():
            source = session.get(IntegrationSource, UUID(mc.source["id"]))
            return receive_manychat(session, mc.config, source, raw, body_digest(raw))

    with ThreadPoolExecutor(4) as pool:
        outcomes = [future.result() for future in [pool.submit(deliver) for _ in range(4)]]
    assert sorted(outcomes) == ["applied", "duplicate", "duplicate", "duplicate"]
    assert len(_rows(w, ManychatReferral)) == 1
    assert len(_leads(w)) == 1 and _deliveries(w) == [("applied", "linked")]


def test_a5_04_referrals_without_a_redeemable_reference_link_no_one(mc):
    w = mc.w
    token, reference = mc.issue()
    _, other_client = mc.issue(client_id=w.a2)
    cases = (
        (referral("k-1"), "reference_missing"),
        (referral("k-2", ts_ref="tsr_" + "U" * 43), "reference_unknown"),
        # D-129: a visitor's token is never read from the field.
        (referral("k-3", ts_ref=token), "reference_missing"),
        # A reference of another client of the agency is unknown to this one.
        (referral("k-4", ts_ref=other_client), "reference_unknown"),
        (referral("k-5", ts_ref=reference), "linked"),
        (referral("k-6", ts_ref=reference), "reference_used"),
    )
    for body, _ in cases:
        assert mc.send(body).status_code == 200
    assert _deliveries(w) == [("applied", reason) for _, reason in cases]
    assert len(_rows(w, ManychatReferral)) == 6 and len(_leads(w)) == 1


def test_a5_05_an_unreadable_request_counts_once_and_a_corrected_one_is_accepted(mc):
    w = mc.w
    bad = referral("contact-9:welcome", campaign="write to buyer@example.test")
    assert mc.send(bad).status_code == 200
    assert mc.send(bad).status_code == 200
    for raw in (b"not json", b"[]", json.dumps({"flow": "No key"}).encode()):
        assert mc.send(raw).status_code == 200
    assert _deliveries(w) == [("invalid", "invalid_submission")] * 4
    assert _rows(w, ManychatReferral) == []
    # The corrected request with the same event_key is a new referral, once.
    fixed = referral("contact-9:welcome", campaign="Spring")
    assert mc.send(fixed).status_code == 200
    assert mc.send(fixed).status_code == 200
    assert [row.campaign for row in _rows(w, ManychatReferral)] == ["Spring"]
    assert _deliveries(w)[-1] == ("applied", "reference_missing") and len(_deliveries(w)) == 5
    counts = mc.browser().get(f"{mc.sources()}/{mc.source['id']}/delivery-counts").json()
    assert counts["outcomes"] == {"applied": 1, "ignored": 0, "invalid": 4}
    assert counts["reasons"] == [{"outcome": "invalid", "reason": "invalid_submission", "count": 4}]


def test_a5_06_a_wrong_or_missing_key_gets_the_same_401_and_stores_nothing(mc):
    w = mc.w
    other = mc.create(agency=w.b, client=w.b1, name="owner_b")
    assert other.status_code == 201, other.text
    other_source, other_key = other.json()["source"], other.json()["signing_secret"]
    body = referral()
    answers = [
        mc.send(body, key=None),
        mc.send(body, key="mck_" + "Z" * 43),
        mc.send(body, key=mc.key[:-1]),
        mc.send(body, key=mc.key.lower()),
        # A's key on B's path, and B's key on A's path.
        mc.send(body, path=other_source["callback_path"]),
        mc.send(body, key=other_key),
        mc.send(body, path="/integrations/manychat/isk_" + "Z" * 43),
        mc.send(body, path="/integrations/manychat/not-a-key"),
    ]
    assert [answer.status_code for answer in answers] == [401] * len(answers)
    assert {answer.json()["error"] for answer in answers} == {"invalid_signature"}
    tally = mc.source["callback_path"].replace("/manychat/", "/tally/")
    assert mc.send(body, path=tally).status_code in {401, 503}
    # A body above 16 KiB is refused before anything is read.
    large = mc.send(referral(flow="x" * 100, padding="y" * 17_000))
    assert large.status_code == 413
    owner = mc.browser()
    path = f"{mc.sources()}/{mc.source['id']}"
    assert owner.patch(path, json={"status": "disabled"}).status_code == 200
    assert mc.send(body).status_code == 401
    assert _rows(w, ManychatReferral) == [] and _deliveries(w) == []


def test_a5_07_the_stale_rule_and_the_switch_keep_the_intake_closed(mc, monkeypatch):
    w = mc.w
    off = mc.config.model_copy(update={"integrations_manychat_enabled": False})
    assert mc.create(settings=off).status_code == 503
    closed = mc.api.new_client(off)
    assert mc.send(referral(), client=closed).status_code == 503
    owner = mc.browser()
    path = f"{mc.sources()}/{mc.source['id']}"
    assert owner.patch(path, json={"status": "disabled"}).status_code == 200
    # The rule as it stands on main: stale, so nothing opens with the switch on.
    monkeypatch.setattr(providers, "RULES", MAIN_RULES)
    assert providers.rule(RULE).status is providers.RuleStatus.STALE
    assert mc.create().status_code == 503
    assert owner.patch(path, json={"status": "active"}).status_code == 503
    unknown = "/integrations/manychat/isk_" + "Z" * 43
    # 503 before any source lookup: an unknown key and a missing key are answered alike.
    assert mc.send(referral(), path=unknown, key=None).status_code == 503
    # A review date that has passed closes it as well.
    monkeypatch.setattr(providers, "RULES", current_rules(review=date(2026, 12, 10)))
    assert mc.create().status_code == 503
    assert mc.send(referral(), path=unknown).status_code == 503
    assert [row.status for row in _rows(w, IntegrationSource)] == ["disabled"]
    assert _rows(w, ManychatReferral) == [] and _deliveries(w) == []


def test_a5_08_a_replaced_key_overlaps_for_24_hours(mc):
    w = mc.w
    owner = mc.browser()
    path = f"{mc.sources()}/{mc.source['id']}"
    replaced = owner.put(path + "/secret", json={})
    assert replaced.status_code == 200, replaced.text
    new_key = replaced.json()["signing_secret"]
    assert new_key.startswith("mck_") and new_key != mc.key
    assert (
        owner.put(path + "/secret", json={"secret": "a-client-chosen-secret-01"}).status_code == 422
    )
    assert mc.send(referral("k-new"), key=new_key).status_code == 200
    assert mc.send(referral("k-old")).status_code == 200  # the previous key, within 24 hours
    with Session(w.db.migration) as session, session.begin():
        session.execute(
            update(IntegrationSourceSecret)
            .where(IntegrationSourceSecret.version == 1)
            .values(retires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert mc.send(referral("k-late")).status_code == 401
    assert len(_rows(w, ManychatReferral)) == 2


def test_a5_09_the_report_groups_a_clients_referrals_and_nothing_else(mc):
    w = mc.w
    for index, fields in enumerate(
        (
            {"flow": "Welcome", "campaign": "Ramadan", "ad_id": "4242424242424242"},
            {"flow": "Welcome", "campaign": "Ramadan", "ad_id": "4242424242424242"},
            {"flow": "Welcome", "campaign": "Ramadan"},
            {},
        )
    ):
        assert mc.send(referral(f"k-{index}", **fields)).status_code == 200
    # The same event_key at another agency's source is that source's own referral.
    other = mc.create(agency=w.b, client=w.b1, name="owner_b").json()
    b_path, b_key = other["source"]["callback_path"], other["signing_secret"]
    assert mc.send(referral("k-0"), key=b_key, path=b_path).status_code == 200
    report = mc.report().json()
    assert report["total"] == 4 and report["truncated"] is False
    assert report["groups"] == [
        {
            "flow": "Welcome",
            "campaign": "Ramadan",
            "content": None,
            "ad_id": "4242424242424242",
            "referrals": 2,
        },
        {"flow": None, "campaign": None, "content": None, "ad_id": None, "referrals": 1},
        {"flow": "Welcome", "campaign": "Ramadan", "content": None, "ad_id": None, "referrals": 1},
    ]
    b_report = mc.report("owner_b", agency=w.b, client=w.b1).json()
    assert b_report["total"] == 1 and b_report["groups"][0]["referrals"] == 1
    assert mc.report(client=w.a2).json()["total"] == 0
    # Readers of the client see it; other agencies and clients do not.
    assert mc.report("viewer").status_code == 200
    assert mc.report("owner_b").status_code in {403, 404}
    today = datetime.now(UTC).date()
    assert mc.report(since=str(today), until=str(today)).status_code == 422
    assert mc.report(since=str(today - timedelta(days=93)), until=str(today)).status_code == 422
    window = mc.report(since=str(today - timedelta(days=1)), until=str(today)).json()
    assert window["total"] == 0


def test_a5_10_referrals_and_deliveries_age_out(mc, lifecycle_engine, lifecycle_settings):
    w = mc.w
    assert mc.send(referral("k-old")).status_code == 200
    assert mc.send(referral("k-new")).status_code == 200
    old = event_digest(mc.config, UUID(mc.source["id"]), "k-old")
    with Session(w.db.migration) as session, session.begin():
        session.execute(
            update(ManychatReferral)
            .where(ManychatReferral.event_digest == old)
            .values(received_at=datetime.now(UTC) - timedelta(days=396))
        )
        session.execute(
            update(IntegrationDelivery).values(received_at=datetime.now(UTC) - timedelta(days=31))
        )
    result = run_lifecycle(lifecycle_engine, lifecycle_settings)
    assert result["deleted"]["manychat_referrals"] == 1
    assert result["deleted"]["integration_deliveries"] == 2
    assert len(_rows(w, ManychatReferral)) == 1
    # The kept row still makes its event_key a duplicate after its delivery row has gone; an
    # event_key whose referral aged out is a new referral again.
    [kept] = _rows(w, ManychatReferral)
    assert kept.event_digest != old
    for key in ("k-old", "k-new"):
        assert mc.send(referral(key)).status_code == 200
    with Session(w.db.migration) as session:
        assert session.scalar(select(func.count()).select_from(ManychatReferral)) == 2
        assert session.get(ManychatReferral, kept.id) is not None
        assert (
            session.scalar(
                select(func.count())
                .select_from(ManychatReferral)
                .where(ManychatReferral.event_digest == old)
            )
            == 1
        )


def test_a5_11_the_downgrade_refuses_stored_manychat_state(mc):
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="ManyChat"):
        command.downgrade(config, "0050_salla_commerce")
    with mc.w.db.migration.connect() as db:
        version = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert version == "0051_manychat_referrals"


def test_a5_12_no_key_event_key_reference_or_token_is_stored(mc):
    w = mc.w
    token, reference = mc.issue()
    event_key = "contact-31415926:welcome"
    body = referral(event_key, flow="Welcome", ts_ref=reference, first_name="Qwertyuiop")
    assert mc.send(body).status_code == 200
    with Session(w.db.migration) as session:
        dumped = "\n".join(
            json.dumps(row, default=str)
            for table in (
                "manychat_referrals",
                "integration_deliveries",
                "integration_sources",
                "collected_events",
                "audit_events",
                "continuity_handoffs",
            )
            for row in session.execute(text(f"SELECT row_to_json(t) FROM {table} t")).scalars()
        )
    for secret in (mc.key, event_key, reference, token, "Qwertyuiop"):
        assert secret not in dumped
    assert TOKEN_PREFIX not in dumped
