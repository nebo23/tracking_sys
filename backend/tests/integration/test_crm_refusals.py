"""W4 of the Wave A completion: CRM refusals and keyed deal IDs (D-138 4.9).

Owners and Admins read, for one integration source, how many verified deliveries of the last 30
days were counted and why the others were not, by closed reason, without an identifier, a digest,
a time or a payload. A deal is kept by deal_key, the keyed digest of its ID under the client's
matching key, so a long numeric deal ID is stored instead of being refused by the card-number
rule; a deal stored before 0047 converts on its next delivery. Every delivery is signed by the
synthetic senders of tests/; nothing calls a provider. Disposable PostgreSQL only.
"""

import base64
import json
import os
import secrets as random_bytes
import statistics
import time
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from crm_support import deal_key_of, deal_of
from integration_senders import booking_event, deal_event, signed_contract
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app import agency_plans
from app.config import BACKEND_ROOT
from app.models import CrmDeal, IdentityKeySecret, IntegrationDelivery
from app.privacy.collection import contains_card_number
from app.privacy.token_secrets import LocalKeyring, SealedSecret, rewrap
from app.services import plans
from app.services.billing import hold_plan
from app.services.identity import _context

pytestmark = pytest.mark.integration
CONFIG = Config(str(BACKEND_ROOT / "alembic.ini"))
HEAD = "0049_woocommerce_commerce"
PREVIOUS = "0046_kashier_payments"
ZERO = {"applied": 0, "ignored": 0, "invalid": 0}
DENIED = {"error": "access_denied"}


def _luhn(stem: str) -> str:
    # The stem followed by its Luhn check digit: a synthetic number the card rule matches.
    total = 0
    for index, char in enumerate(reversed(stem)):
        digit = int(char)
        if index % 2 == 0:
            digit *= 2
            digit -= 9 if digit > 9 else 0
        total += digit
    return stem + str((10 - total % 10) % 10)


LONG_DEAL = _luhn("700000000012345")


@pytest.fixture
def lab(authenticated_world, api):
    w = authenticated_world
    config = api.config.model_copy(
        update={"integrations_calcom_enabled": True, "integrations_webhook_enabled": True}
    )
    clients: dict[str, object] = {}

    def browser(name="owner_a"):
        if name not in clients:
            client = api.new_client(config)
            api.login(client, f"{name}@example.test")
            clients[name] = client
        return clients[name]

    def sources(agency_id=None, client_id=None):
        return f"/agencies/{agency_id or w.a}/clients/{client_id or w.a1}/integration-sources"

    def add(user="owner_a", agency_id=None, client_id=None):
        created = browser(user).post(
            sources(agency_id, client_id), json={"kind": "signed_webhook", "name": "Synthetic CRM"}
        )
        assert created.status_code == 201, created.text
        body = created.json()
        return {**body["source"], "secret": body["signing_secret"]}

    public = api.new_client(config)

    def hook(source, body, settings=None):
        raw, headers = signed_contract(body, source["secret"])
        client = public if settings is None else api.new_client(settings)
        answer = client.post(source["callback_path"], content=raw, headers=headers)
        assert answer.status_code == 200, answer.text
        return answer

    def counts(source, user="owner_a", agency_id=None, client_id=None):
        return browser(user).get(sources(agency_id, client_id) + f"/{source['id']}/delivery-counts")

    def rows(source):
        with Session(w.db.migration) as session:
            return session.execute(
                select(IntegrationDelivery.outcome, IntegrationDelivery.reason).where(
                    IntegrationDelivery.source_id == UUID(source["id"])
                )
            ).all()

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        browser=browser,
        sources=sources,
        add=add,
        hook=hook,
        counts=counts,
        rows=rows,
    )


def _ok(answer):
    assert answer.status_code == 200, answer.text
    return answer.json()


def _deals(w, source):
    with Session(w.db.migration, expire_on_commit=False) as session:
        return list(session.scalars(select(CrmDeal).where(CrmDeal.source_id == UUID(source["id"]))))


def _event(deal_id, step, number, **fields):
    # A deal change with a delivery ID of its own, so that each body is a new delivery; fields
    # replace the deal's own values, the stage included.
    body = deal_event(deal_id, step)
    body["id"] = f"evt-w4-{number}"
    body["deal"] = {**body["deal"], **fields}
    return body


def test_w4_01_a_long_numeric_deal_id_is_kept_and_card_like_fields_are_still_refused(lab):
    assert contains_card_number(LONG_DEAL)  # the premise: the old rule refused this ID
    source = lab.add()
    lab.hook(source, _event(LONG_DEAL, "new", 1))
    [deal] = _deals(lab.w, source)
    assert (deal.deal_ref, deal.stage) == (None, "new")
    assert deal.deal_key == deal_key_of(lab.w.db.migration, lab.config, source["id"], LONG_DEAL)
    # The rule still applies to every other text of a deal change.
    for number, field in enumerate(("pipeline", "stage", "previous_stage", "payment_reference")):
        lab.hook(source, _event("D-card", "won", 10 + number, **{field: LONG_DEAL}))
    assert _ok(lab.counts(source)) == {
        "days": 30,
        "outcomes": {"applied": 1, "ignored": 0, "invalid": 4},
        "reasons": [{"outcome": "invalid", "reason": "invalid_deal", "count": 4}],
    }
    assert len(_deals(lab.w, source)) == 1


def test_w4_02_one_deal_stays_one_row_and_its_plain_id_is_stored_nowhere(lab):
    source = lab.add()
    lab.hook(source, _event("Deal-Alpha-77", "new", 1))
    lab.hook(source, _event("Deal-Alpha-77", "won", 2, previous_stage="new"))
    [deal] = _deals(lab.w, source)
    assert (deal.stage, deal.previous_stage, deal.deal_ref) == ("won", "new", None)
    assert deal.id == deal_of(lab.w.db.migration, lab.config, source["id"], "Deal-Alpha-77").id
    with lab.w.db.migration.connect() as db:
        stored = db.execute(text("SELECT row_to_json(d)::text FROM crm_deals AS d")).scalars()
        assert all("Deal-Alpha-77" not in item for item in stored)
    # The deals report shows the deal by its Connect ID and never names a plain ID.
    report = _ok(lab.browser().get(f"/agencies/{lab.w.a}/clients/{lab.w.a1}/crm/deals"))
    assert [item["id"] for item in report["deals"]] == [str(deal.id)]
    assert "deal_ref" not in report["deals"][0] and "Deal-Alpha-77" not in json.dumps(report)


def test_w4_03_a_rewrapped_keyring_keeps_the_deal_key(lab):
    w = lab.w
    source = lab.add()
    lab.hook(source, _event("Deal-Wrap-1", "new", 1))
    before = deal_key_of(w.db.migration, lab.config, source["id"], "Deal-Wrap-1")
    with Session(w.db.migration) as session:
        secret = session.scalars(
            select(IdentityKeySecret).where(IdentityKeySecret.client_id == w.a1)
        ).one()
    sealed = SealedSecret(
        secret.kek_id, secret.wrap_nonce, secret.wrapped_dek, secret.nonce, secret.ciphertext
    )
    new_key = base64.urlsafe_b64encode(random_bytes.token_bytes(32)).decode().rstrip("=")
    old_text = lab.config.token_keyring.get_secret_value()
    keyring = LocalKeyring.from_text(f"{old_text},rewrap:{new_key}", "rewrap")
    context = _context(secret.agency_id, secret.client_id, secret.id, secret.version)
    rewrapped = rewrap(keyring, sealed, context)
    with Session(w.db.migration) as session, session.begin():
        row = session.get(IdentityKeySecret, secret.id)
        row.kek_id, row.wrap_nonce, row.wrapped_dek = (
            rewrapped.kek_id,
            rewrapped.wrap_nonce,
            rewrapped.wrapped_dek,
        )
    settings = lab.config.model_copy(
        update={
            "token_keyring": SecretStr(f"{old_text},rewrap:{new_key}"),
            "token_keyring_active": "rewrap",
        }
    )
    lab.hook(source, _event("Deal-Wrap-1", "won", 2), settings=settings)
    [deal] = _deals(w, source)
    assert deal.stage == "won"
    assert (
        deal.deal_key
        == before
        == deal_key_of(w.db.migration, settings, source["id"], "Deal-Wrap-1")
    )


def _legacy(lab, source, deal_ref, stage="new"):
    # A deal stored before 0047: the plain ID, no key.
    deal_id = uuid4()
    with lab.w.db.migration.begin() as db:
        db.execute(
            text(
                "INSERT INTO crm_deals (id, agency_id, client_id, source_id, deal_ref, pipeline, "
                "stage, stage_at, first_received_at, updated_at) SELECT :id, agency_id, "
                "client_id, id, :ref, 'sales', :stage, timestamptz '2026-11-01 09:00Z', now(), "
                "now() FROM integration_sources WHERE id = :source"
            ),
            {"id": deal_id, "ref": deal_ref, "stage": stage, "source": source["id"]},
        )
    return deal_id


def test_w4_04_a_legacy_deal_converts_on_its_next_delivery_and_stays_one_deal(lab):
    w = lab.w
    source = lab.add()
    lab.hook(source, _event("Deal-Seed", "new", 1))  # the client's matching key exists
    converted, quiet = _legacy(lab, source, "Deal-Old-1"), _legacy(lab, source, "Deal-Old-2")
    lab.hook(source, _event("Deal-Old-1", "won", 2, previous_stage="new"))
    with Session(w.db.migration) as session:
        first, second = session.get(CrmDeal, converted), session.get(CrmDeal, quiet)
        assert (first.deal_ref, first.stage, first.previous_stage) == (None, "won", "new")
        assert first.deal_key == deal_key_of(w.db.migration, lab.config, source["id"], "Deal-Old-1")
        assert (second.deal_ref, second.deal_key) == ("Deal-Old-2", None)
    assert len(_deals(w, source)) == 3
    # A later delivery finds the converted deal by its key.
    lab.hook(source, _event("Deal-Old-1", "paid", 3))
    assert deal_of(w.db.migration, lab.config, source["id"], "Deal-Old-1").id == converted
    assert len(_deals(w, source)) == 3


def test_w4_05_the_trigger_keeps_a_deal_s_identity_for_every_role(lab):
    w = lab.w
    source = lab.add()
    lab.hook(source, _event("Deal-Fixed", "new", 1))
    keyed = deal_of(w.db.migration, lab.config, source["id"], "Deal-Fixed").id
    legacy = _legacy(lab, source, "Deal-Plain")
    refused = (
        ("UPDATE crm_deals SET deal_key = repeat('e', 64) WHERE id = :id", keyed),
        ("UPDATE crm_deals SET deal_ref = 'Deal-Other' WHERE id = :id", legacy),
        ("UPDATE crm_deals SET deal_key = NULL, deal_ref = 'Deal-Back' WHERE id = :id", keyed),
    )
    for engine in (w.db.runtime, w.db.migration):
        for statement, row in refused:
            with pytest.raises(DBAPIError, match="deal_key is fixed|deal_ref can only be cleared"):
                with engine.begin() as db:
                    db.execute(text(statement), {"id": row})
    # The conversion is the one update the runtime role may make to these columns.
    with w.db.runtime.begin() as db:
        db.execute(
            text("UPDATE crm_deals SET deal_key = repeat('f', 64), deal_ref = NULL WHERE id = :id"),
            {"id": legacy},
        )
    with Session(w.db.migration) as session:
        row = session.get(CrmDeal, legacy)
        assert (row.deal_ref, row.deal_key) == (None, "f" * 64)


def test_w4_06_the_same_deal_id_in_two_clients_gives_two_keys(lab):
    w = lab.w
    mine, sibling = lab.add(), lab.add(client_id=w.a2)
    for source in (mine, sibling):
        lab.hook(source, _event("Deal-Shared", "new", 1))
    first = deal_key_of(w.db.migration, lab.config, mine["id"], "Deal-Shared")
    second = deal_key_of(w.db.migration, lab.config, sibling["id"], "Deal-Shared")
    assert first != second
    assert [deal.deal_key for deal in _deals(w, mine)] == [first]
    assert [deal.deal_key for deal in _deals(w, sibling)] == [second]


def test_w4_07_each_refusal_of_the_signed_webhook_is_counted_by_reason(lab):
    source = lab.add()
    lab.hook(source, _event("Deal-Ok", "new", 1))
    lab.hook(source, booking_event("created", "bk-w4-1"))
    lab.hook(source, {"type": "contact.created", "id": "evt-w4-c", "occurred_at": "2026-11-10"})
    broken = booking_event("created", "bk-w4-2")
    broken["booking"] = "not an object"
    lab.hook(source, broken)
    lab.hook(source, {**_event("Deal-Bad", "won", 5), "deal": "not an object"})
    lab.hook(source, _event("Deal-Ok", "new", 1))  # a repeat leaves no row
    result = _ok(lab.counts(source))
    assert result == {
        "days": 30,
        "outcomes": {"applied": 2, "ignored": 1, "invalid": 2},
        "reasons": [
            {"outcome": "ignored", "reason": "unsupported_event", "count": 1},
            {"outcome": "invalid", "reason": "invalid_booking", "count": 1},
            {"outcome": "invalid", "reason": "invalid_deal", "count": 1},
        ],
    }
    by_outcome = dict(ZERO)
    for outcome, _ in lab.rows(source):
        by_outcome[outcome] += 1
    assert result["outcomes"] == by_outcome


def _insert(lab, source, age, outcome="invalid", reason="invalid_deal"):
    # A delivery row received `age` before the database clock, as the migration role.
    with lab.w.db.migration.begin() as db:
        db.execute(
            text(
                "INSERT INTO integration_deliveries (id, agency_id, client_id, source_id, "
                "delivery_digest, received_at, outcome, reason) SELECT gen_random_uuid(), "
                "agency_id, client_id, id, md5(random()::text) || md5(random()::text), "
                "clock_timestamp() - CAST(:age AS interval), :outcome, :reason "
                "FROM integration_sources WHERE id = :id"
            ),
            {"age": age, "outcome": outcome, "reason": reason, "id": source["id"]},
        )


def test_w4_08_the_window_the_sums_and_the_applied_reasons(lab):
    source = lab.add()
    _insert(lab, source, "30 days -1 minute")
    _insert(lab, source, "30 days -1 minute", "ignored", "read_failed")
    _insert(lab, source, "30 days 1 minute")
    _insert(lab, source, "45 days", "applied", None)
    # The reasons of applied deliveries describe what was stored, not a refusal.
    _insert(lab, source, "1 day", "applied", "subject_unknown")
    _insert(lab, source, "1 day", "applied", "linked")
    # A refusal without a recorded reason counts in its outcome only.
    _insert(lab, source, "2 days", "ignored", None)
    result = _ok(lab.counts(source))
    assert result["outcomes"] == {"applied": 2, "ignored": 2, "invalid": 1}
    assert result["reasons"] == [
        {"outcome": "ignored", "reason": "read_failed", "count": 1},
        {"outcome": "invalid", "reason": "invalid_deal", "count": 1},
    ]


def test_w4_09_only_the_agency_s_owners_and_admins_read_their_own_source(lab):
    w = lab.w
    mine = lab.add()
    sibling = lab.add(client_id=w.a2)
    foreign = lab.add(user="owner_b", agency_id=w.b, client_id=w.b1)
    for source in (mine, sibling, foreign):
        lab.hook(source, _event("Deal-Role", "new", 1))
    expected = {**ZERO, "applied": 1}
    for user in ("owner_a", "admin"):
        assert _ok(lab.counts(mine, user))["outcomes"] == expected
    assert _ok(lab.counts(sibling, client_id=w.a2))["outcomes"] == expected
    assert _ok(lab.counts(foreign, "owner_b", w.b, w.b1))["outcomes"] == expected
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
        assert (answer.status_code, answer.json()) == (403, DENIED), answer.text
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
    assert (answer.status_code, answer.json()) == (403, DENIED), answer.text


def test_w4_10_an_empty_window_and_an_answer_without_identifiers(lab):
    quiet, busy = lab.add(), lab.add()
    assert _ok(lab.counts(quiet)) == {"days": 30, "outcomes": ZERO, "reasons": []}
    lab.hook(busy, _event("Deal-Secret-42", "won", 1, amount="987.65", currency="EGP"))
    lab.hook(busy, _event("Deal-Secret-42", "won", 2, pipeline=LONG_DEAL))
    answer = lab.counts(busy)
    result = _ok(answer)
    assert result["outcomes"] == {"applied": 1, "ignored": 0, "invalid": 1}
    with Session(lab.w.db.migration) as session:
        digests = session.scalars(select(IntegrationDelivery.delivery_digest)).all()
        keys = session.scalars(select(CrmDeal.deal_key)).all()
    for value in (
        *digests,
        *keys,
        busy["id"],
        "Deal-Secret-42",
        "evt-w4-1",
        LONG_DEAL,
        "987.65",
        str(lab.w.a),
        str(lab.w.a1),
    ):
        assert value not in answer.text
    # A disabled source keeps its counts until the rows expire.
    off = lab.browser().patch(lab.sources() + f"/{busy['id']}", json={"status": "disabled"})
    assert off.status_code == 200, off.text
    assert _ok(lab.counts(busy))["outcomes"] == result["outcomes"]
    # Another source of the same client still shows only its own deliveries.
    assert _ok(lab.counts(quiet)) == {"days": 30, "outcomes": ZERO, "reasons": []}


def test_w4_11_a_missing_keyring_refuses_a_deal_change_so_the_sender_retries(lab):
    source = lab.add()
    settings = lab.config.model_copy(update={"token_keyring": SecretStr("")})
    raw, headers = signed_contract(_event("Deal-Later", "new", 1), source["secret"])
    answer = lab.api.new_client(settings).post(
        source["callback_path"], content=raw, headers=headers
    )
    assert (answer.status_code, answer.json()) == (503, {"error": "collection_not_configured"})
    assert lab.rows(source) == [] and _deals(lab.w, source) == []


def _version(db) -> str:
    with db.migration.connect() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def _column(db, name):
    with db.migration.connect() as connection:
        return connection.execute(
            text(
                "SELECT is_nullable FROM information_schema.columns "
                "WHERE table_name = 'crm_deals' AND column_name = :name"
            ),
            {"name": name},
        ).scalar_one_or_none()


def test_w4_13_the_downgrade_refuses_keyed_deals_and_round_trips_without_them(lab):
    w = lab.w
    source = lab.add()
    lab.hook(source, _event("Deal-Down", "new", 1))
    legacy = _legacy(lab, source, "Deal-Plain")
    assert (_version(w.db), _column(w.db, "deal_key"), _column(w.db, "deal_ref")) == (
        HEAD,
        "YES",
        "YES",
    )
    with pytest.raises(RuntimeError, match="Refuse to remove keyed CRM deals"):
        command.downgrade(CONFIG, PREVIOUS)
    assert _version(w.db) == HEAD and len(_deals(w, source)) == 2
    with w.db.migration.begin() as db:
        db.execute(text("DELETE FROM crm_deals WHERE deal_key IS NOT NULL"))
    command.downgrade(CONFIG, PREVIOUS)
    try:
        assert (_column(w.db, "deal_key"), _column(w.db, "deal_ref")) == (None, "NO")
        with Session(w.db.migration) as session:
            assert (
                session.execute(
                    text("SELECT deal_ref FROM crm_deals WHERE id = :id"), {"id": legacy}
                ).scalar_one()
                == "Deal-Plain"
            )
    finally:
        command.upgrade(CONFIG, "head")
    assert _version(w.db) == HEAD
    # Upgraded again, the legacy deal converts on its next delivery as before.
    lab.hook(source, _event("Deal-Plain", "won", 2))
    assert deal_of(w.db.migration, lab.config, source["id"], "Deal-Plain").id == legacy


@pytest.mark.skipif(
    os.environ.get("TRACKING_REPORT_MEASURE") != "1",
    reason="Set TRACKING_REPORT_MEASURE=1 to record the W4 measurement.",
)
def test_w4_12_measurement_at_a_million_rows(lab, capsys):
    """Contract section 5: 1,000,000 rows in the window over 2 agencies and 100 sources."""
    w = lab.w
    sources = [lab.add() for _ in range(50)]
    sources += [lab.add(user="owner_b", agency_id=w.b, client_id=w.b1) for _ in range(50)]
    started = time.perf_counter()
    with w.db.migration.begin() as db:
        db.execute(text("SET LOCAL statement_timeout = 0"))
        db.execute(
            text(
                "INSERT INTO integration_deliveries (id, agency_id, client_id, source_id, "
                "delivery_digest, received_at, outcome, reason) SELECT gen_random_uuid(), "
                "s.agency_id, s.client_id, s.id, md5(g::text) || md5((g + 1)::text), "
                "clock_timestamp() - (g % 2592000) * interval '1 second', "
                "CASE WHEN g % 5 = 0 THEN 'invalid' ELSE 'applied' END, "
                "CASE WHEN g % 5 = 0 THEN 'invalid_deal' END "
                "FROM generate_series(1, 1000000) AS g "
                "JOIN (SELECT id, agency_id, client_id, row_number() OVER (ORDER BY id) - 1 AS n "
                "FROM integration_sources) AS s ON s.n = g % 100"
            )
        )
        db.execute(text("ANALYZE integration_deliveries"))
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
            print("W4-MEASURE " + json.dumps(record, sort_keys=True))
    finally:
        with w.db.migration.begin() as db:
            db.execute(text("TRUNCATE integration_deliveries"))
