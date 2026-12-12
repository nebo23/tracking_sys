"""Specification 021-A4.2 HighLevel CRM sources on disposable PostgreSQL (D-122 WA-5, D-133 (1)).

An Owner or Admin connects a (synthetic) HighLevel location and adds a HighLevel source for it.
Every location's events arrive on one app-level route, signed with an Ed25519 key, and reach the
location's one active source in the platform. Each event is a signal: Connect reads the current
opportunity or appointment with the location's token and records that state, so an old event sent
again never moves a deal back. An opportunity becomes a CRM deal (won, lost or abandoned in the
place of the stage), an appointment a booking; an UNINSTALL turns the source off. Every case
asserts stored rows, not only HTTP statuses. Synthetic values only; nothing calls HighLevel.
"""

import base64
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from crm_support import deal_key_of
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.config import BACKEND_ROOT
from app.connectors.gohighlevel import Opportunity
from app.connectors.synthetic import SyntheticProvider
from app.connectors.synthetic_gohighlevel import SyntheticGoHighLevelProvider, sign
from app.models import (
    Booking,
    BookingEvent,
    ConnectorConnection,
    CrmDeal,
    IntegrationDelivery,
    IntegrationSource,
    IntegrationSourceSecret,
)
from app.services.gohighlevel_crm import _apply_deal
from app.services.integrations import tally_canonical

pytestmark = pytest.mark.integration

LOCATION = "LocAlpha0000000001"
OTHER_LOCATION = "LocBravo0000000002"
PIPELINE = "PipeSales000000001"
CALLBACK = "/integrations/gohighlevel/webhook"


@pytest.fixture
def ghl(authenticated_world, api, tmp_path):
    w = authenticated_world
    state = tmp_path / "synthetic-provider.sqlite3"
    config = api.config.model_copy(update={"connector_synthetic_state": state})
    twin = SyntheticGoHighLevelProvider(state.with_name(state.stem + "-gohighlevel" + state.suffix))
    clients: dict[str, object] = {}

    def browser(name="owner_a"):
        if name not in clients:
            client = api.new_client(config)
            api.login(client, f"{name}@example.test")
            clients[name] = client
        return clients[name]

    def _callback(name, url, code):
        back = browser(name).get(
            "/connectors/oauth/callback",
            params={"code": code, "state": parse_qs(urlsplit(url).query)["state"][0]},
            follow_redirects=False,
        )
        assert back.status_code == 303, back.text
        return {
            key: value[0]
            for key, value in parse_qs(urlsplit(back.headers["location"]).query).items()
        }

    def start(name="owner_a", agency=None, client_id=None, provider="synthetic_gohighlevel"):
        base = f"/agencies/{agency or w.a}/clients/{client_id or w.a1}"
        response = browser(name).post(base + "/connections", json={"provider": provider})
        assert response.status_code == 200, response.text
        return response.json()["authorization_url"]

    def connect(name="owner_a", agency=None, client_id=None, location=LOCATION):
        url = start(name, agency, client_id)
        result = _callback(name, url, twin.approve(url, location, "Synthetic location"))
        assert result["result"] == "connected", result
        return UUID(result["connection_id"])

    def sources(agency=None, client_id=None):
        return f"/agencies/{agency or w.a}/clients/{client_id or w.a1}/integration-sources"

    def add(connection_id, name="owner_a", agency=None, client_id=None, **extra):
        return browser(name).post(
            sources(agency, client_id),
            json={
                "kind": "gohighlevel",
                "name": "HighLevel sales",
                "connection_id": str(connection_id),
                **extra,
            },
        )

    public = api.new_client(config)

    def deliver(body, signature=None, raw=None, settings=None):
        raw = raw if raw is not None else json.dumps(body).encode()
        client = public if settings is None else api.new_client(settings)
        headers = {"Content-Type": "application/json"}
        headers["X-GHL-Signature"] = signature if signature is not None else sign(raw)
        return client.post(CALLBACK, content=raw, headers=headers)

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        twin=twin,
        browser=browser,
        start=start,
        callback=_callback,
        connect=connect,
        sources=sources,
        add=add,
        deliver=deliver,
        public=public,
        stand_in=SyntheticProvider(state),
    )


def opportunity_event(opportunity="Opp0000000000000001", location=LOCATION, kind=None, **extra):
    return {
        "type": kind or "OpportunityStageUpdate",
        "locationId": location,
        "id": opportunity,
        "assignedTo": "UserSynthetic000001",
        "contactId": "ContactSynthetic001",
        "monetaryValue": 900,
        "name": "Synthetic deal name",
        "pipelineId": PIPELINE,
        "pipelineStageId": "StageQualified00001",
        "source": "synthetic",
        "status": "open",
        "dateAdded": "2026-12-01T09:00:00.000Z",
        **extra,
    }


def appointment_event(appointment="Appt000000000000001", location=LOCATION, kind=None):
    return {
        "type": kind or "AppointmentCreate",
        "locationId": location,
        "appointment": {
            "id": appointment,
            "calendarId": "CalSynthetic0000001",
            "contactId": "ContactSynthetic001",
            "title": "Synthetic discovery call",
            "notes": "Synthetic note",
            "address": "Synthetic street 1",
            "appointmentStatus": "confirmed",
            "startTime": "2026-12-03T10:00:00+02:00",
            "endTime": "2026-12-03T10:30:00+02:00",
        },
    }


def _deliveries(w):
    with Session(w.db.migration) as session:
        return [
            (row.outcome, row.reason, row.signature_basis)
            for row in session.scalars(
                select(IntegrationDelivery).order_by(IntegrationDelivery.received_at)
            )
        ]


def _deals(w):
    with Session(w.db.migration, expire_on_commit=False) as session:
        return list(session.scalars(select(CrmDeal).order_by(CrmDeal.first_received_at)))


def _bookings(w):
    with Session(w.db.migration, expire_on_commit=False) as session:
        return list(session.scalars(select(Booking).order_by(Booking.first_received_at)))


def _count(w, table):
    with w.db.migration.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def _source(ghl, connection=None):
    created = ghl.add(connection or ghl.connect())
    assert created.status_code == 201, created.text
    return created.json()


def test_a42_01_connect_a_location_and_add_its_source(ghl):
    connection = ghl.connect()
    with Session(ghl.w.db.migration) as session:
        row = session.get(ConnectorConnection, connection)
        assert (row.provider, row.external_account_id, row.status) == (
            "synthetic_gohighlevel",
            LOCATION,
            "active",
        )
    body = _source(ghl, connection)
    source = body["source"]
    assert (source["kind"], source["connection_id"], source["form_id"]) == (
        "gohighlevel",
        str(connection),
        None,
    )
    assert source["callback_path"] == CALLBACK and body["signing_secret"] is None
    with Session(ghl.w.db.migration) as session:
        stored = session.get(IntegrationSource, UUID(source["id"]))
        assert stored.provider_ref == LOCATION
        # HighLevel signs with its own key: the source holds no secret, and none can be set.
        assert session.scalars(select(IntegrationSourceSecret)).all() == []
    replaced = ghl.browser().put(ghl.sources() + f"/{source['id']}/secret", json={})
    assert replaced.status_code == 409 and replaced.json()["error"] == "secret_managed"
    # A location already given to the source cannot be named again.
    refused = ghl.add(connection, form_id="LocOther")
    assert refused.status_code == 422, refused.text


def test_a42_02_an_agency_install_is_refused(ghl):
    url = ghl.start()
    result = ghl.callback(
        "owner_a", url, ghl.twin.approve(url, "CompanyAll0000001", user_type="Company")
    )
    assert result == {"error": "account_unavailable"}, result
    with Session(ghl.w.db.migration) as session:
        active = session.scalars(
            select(ConnectorConnection).where(ConnectorConnection.status == "active")
        ).all()
    assert active == []


def test_a42_03_one_active_source_per_location_in_the_platform(ghl):
    first = _source(ghl)["source"]
    # Another agency's client connects the same location: its source is refused, and the answer
    # does not say who holds it.
    other = ghl.connect("owner_b", ghl.w.b, ghl.w.b1)
    taken = ghl.add(other, "owner_b", ghl.w.b, ghl.w.b1)
    assert taken.status_code == 409 and taken.json()["error"] == "source_exists", taken.text
    assert str(ghl.w.a) not in taken.text and "Synthetic" not in taken.text
    # Once the first is off, the location is free; the first cannot then be turned on again.
    off = ghl.browser().patch(ghl.sources() + f"/{first['id']}", json={"status": "disabled"})
    assert off.status_code == 200, off.text
    second = ghl.add(other, "owner_b", ghl.w.b, ghl.w.b1)
    assert second.status_code == 201, second.text
    again = ghl.browser().patch(ghl.sources() + f"/{first['id']}", json={"status": "active"})
    assert again.status_code == 409 and again.json()["error"] == "source_exists"
    # The partial unique index backs the check.
    with Session(ghl.w.db.migration) as session, pytest.raises(DBAPIError):
        session.execute(
            update(IntegrationSource)
            .where(IntegrationSource.id == UUID(first["id"]))
            .values(status="active")
        )
        session.flush()


def test_a42_04_roles_and_families(ghl):
    connection = ghl.connect()
    for name in ("analyst", "viewer", "owner_b"):
        assert ghl.add(connection, name=name).status_code in {403, 404}
    social_url = ghl.start(provider="synthetic")
    social = ghl.callback(
        "owner_a", social_url, ghl.stand_in.approve(social_url, "syn-account-9", "Synthetic social")
    )
    refused = ghl.add(UUID(social["connection_id"]))
    assert refused.status_code == 404 and refused.json()["error"] == "connection_not_found"
    assert _count(ghl.w, "integration_sources") == 0


def test_a42_05_an_opportunity_event_records_the_read_state_never_the_payload(ghl):
    _source(ghl)
    ghl.twin.put_opportunity(LOCATION, "Opp0000000000000001", PIPELINE, "StageDemo000000001")
    # The event's own stage and value are not trusted: the read decides.
    assert ghl.deliver(opportunity_event()).status_code == 200
    [deal] = _deals(ghl.w)
    # W4: the deal is kept by the keyed digest of the opportunity ID, never the ID itself.
    key = deal_key_of(ghl.w.db.migration, ghl.config, deal.source_id, "Opp0000000000000001")
    assert (deal.deal_ref, deal.deal_key, deal.pipeline, deal.stage, deal.previous_stage) == (
        None,
        key,
        PIPELINE,
        "StageDemo000000001",
        None,
    )
    assert deal.amount_minor is None and deal.currency is None and deal.payment_reference is None
    assert _deliveries(ghl.w) == [("applied", None, "raw")]
    # Won is recorded in the place of the stage, so the won-stage rule applies (D-133 (1)).
    ghl.twin.put_opportunity(LOCATION, "Opp0000000000000001", PIPELINE, "StageDemo000000001", "won")
    assert ghl.deliver(opportunity_event(kind="OpportunityStatusUpdate")).status_code == 200
    [deal] = _deals(ghl.w)
    assert (deal.stage, deal.previous_stage) == ("won", "StageDemo000000001")
    rule = ghl.browser().post(
        f"/agencies/{ghl.w.a}/clients/{ghl.w.a1}/crm/stage-rules",
        json={"pipeline": PIPELINE, "stage": "won", "outcome": "won"},
    )
    assert rule.status_code == 201, rule.text
    view = ghl.browser().get(f"/agencies/{ghl.w.a}/clients/{ghl.w.a1}/crm/deals")
    assert view.status_code == 200, view.text
    assert view.json()["totals"] == {"open": 0, "won_verified": 0, "won_unverified": 1, "lost": 0}
    # Nothing personal reached a stored row. Identifiers, times and the keyed digest are left
    # out of the dump: their digits can contain the event's value 900 by chance.
    with ghl.w.db.migration.connect() as db:
        rows = db.execute(text("SELECT * FROM crm_deals")).mappings().all()
    dump = json.dumps(
        [
            [
                str(value)
                for name, value in row.items()
                if name != "deal_key" and not isinstance(value, (UUID, datetime))
            ]
            for row in rows
        ]
    )
    for value in ("ContactSynthetic001", "Synthetic deal name", "UserSynthetic000001", "900"):
        assert value not in dump


def test_a42_06_an_old_event_sent_again_never_moves_a_deal_back(ghl):
    _source(ghl)
    ghl.twin.put_opportunity(LOCATION, "Opp0000000000000001", PIPELINE, "StageFirst00000001")
    first = opportunity_event(pipelineStageId="StageFirst00000001")
    assert ghl.deliver(first).status_code == 200
    ghl.twin.put_opportunity(LOCATION, "Opp0000000000000001", PIPELINE, "StageSecond0000001")
    assert ghl.deliver(opportunity_event(pipelineStageId="StageSecond0000001")).status_code == 200
    # The first event again, byte for byte: it is not dropped as a duplicate, it reads the
    # current state again, which is still the second stage.
    assert ghl.deliver(first).status_code == 200
    [deal] = _deals(ghl.w)
    assert deal.stage == "StageSecond0000001"
    assert [row[0] for row in _deliveries(ghl.w)] == ["applied"] * 3


def test_a42_07_a_read_that_started_earlier_never_replaces_a_later_read(ghl):
    source_id = UUID(_source(ghl)["source"]["id"])
    later, earlier = datetime.now(UTC), datetime.now(UTC) - timedelta(seconds=5)
    with Session(ghl.w.db.runtime) as session, session.begin():
        source = session.get(IntegrationSource, source_id)
        _apply_deal(
            session,
            ghl.config.token_keys(),
            source,
            Opportunity("Opp0000000000000009", LOCATION, PIPELINE, "StageLater00000001", "open"),
            later,
            later,
        )
        _apply_deal(
            session,
            ghl.config.token_keys(),
            source,
            Opportunity("Opp0000000000000009", LOCATION, PIPELINE, "StageEarly00000001", "open"),
            earlier,
            later,
        )
    [deal] = _deals(ghl.w)
    assert (deal.stage, deal.stage_at) == ("StageLater00000001", later)


def test_a42_08_signatures_keys_and_bases(ghl):
    _source(ghl)
    ghl.twin.put_opportunity(LOCATION, "Opp0000000000000001", PIPELINE, "StageDemo000000001")
    body = opportunity_event()
    raw = json.dumps(body).encode()
    # Another Ed25519 key, a damaged signature or a missing header store nothing.
    stranger = base64.b64encode(Ed25519PrivateKey.generate().sign(raw)).decode()
    assert ghl.deliver(body, signature=stranger).status_code == 401
    assert ghl.deliver(body, raw=raw + b" ", signature=sign(raw)).status_code == 401
    missing = ghl.deliver(body, signature="")
    assert missing.status_code == 401 and missing.json()["error"] == "invalid_signature"
    # The legacy RSA header is not accepted, whatever it carries.
    legacy = ghl.public.post(
        CALLBACK,
        content=raw,
        headers={"Content-Type": "application/json", "X-WH-Signature": sign(raw)},
    )
    assert legacy.status_code == 401
    assert _count(ghl.w, "integration_deliveries") == 0 and _count(ghl.w, "crm_deals") == 0
    # A pretty-printed body whose signature covers its re-serialization is accepted.
    pretty = json.dumps(body, indent=2).encode()
    assert ghl.deliver(body, raw=pretty, signature=sign(tally_canonical(pretty))).status_code == 200
    assert _deliveries(ghl.w) == [("applied", None, "canonical")]


def test_a42_09_a_key_reaches_only_its_own_providers_sources(ghl):
    source = _source(ghl)["source"]
    ghl.twin.put_opportunity(LOCATION, "Opp0000000000000001", PIPELINE, "StageDemo000000001")
    # The source's connection is made live: the stand-in's key no longer reaches it.
    with Session(ghl.w.db.migration) as session, session.begin():
        session.execute(
            update(ConnectorConnection)
            .where(ConnectorConnection.id == UUID(source["connection_id"]))
            .values(provider="gohighlevel")
        )
    assert ghl.deliver(opportunity_event()).status_code == 200
    assert _count(ghl.w, "integration_deliveries") == 0 and _count(ghl.w, "crm_deals") == 0
    # Without the synthetic providers and with the live connector off, the route is closed.
    closed = ghl.config.model_copy(update={"connector_synthetic_state": None})
    refused = ghl.deliver(opportunity_event(), settings=closed)
    assert refused.status_code == 503 and refused.json()["error"] == "integration_unavailable"


def test_a42_10_an_event_reaches_only_its_locations_source(ghl):
    _source(ghl)
    other = ghl.connect(client_id=ghl.w.a2, location=OTHER_LOCATION)
    created = ghl.add(other, client_id=ghl.w.a2)
    assert created.status_code == 201, created.text
    ghl.twin.put_opportunity(OTHER_LOCATION, "Opp0000000000000002", PIPELINE, "StageDemo000000001")
    event = opportunity_event("Opp0000000000000002", OTHER_LOCATION)
    assert ghl.deliver(event).status_code == 200
    [deal] = _deals(ghl.w)
    key = deal_key_of(ghl.w.db.migration, ghl.config, deal.source_id, "Opp0000000000000002")
    assert (deal.client_id, deal.deal_ref, deal.deal_key) == (ghl.w.a2, None, key)
    # A location without an active source: answered, nothing stored.
    stray = opportunity_event("Opp0000000000000003", "LocUnknown00000001")
    assert ghl.deliver(stray).status_code == 200
    assert _count(ghl.w, "integration_deliveries") == 1 and _count(ghl.w, "crm_deals") == 1


def test_a42_11_appointments_become_bookings(ghl):
    _source(ghl)
    start = datetime(2026, 12, 3, 8, 0, tzinfo=UTC)
    ghl.twin.put_appointment(
        LOCATION, "Appt000000000000001", "confirmed", start, start + timedelta(minutes=30)
    )
    assert ghl.deliver(appointment_event()).status_code == 200
    [booking] = _bookings(ghl.w)
    assert (booking.provider, booking.status, booking.start_at, booking.event_type_ref) == (
        "gohighlevel",
        "scheduled",
        start,
        "cal1",
    )
    assert booking.subject_id is None
    # The published Update example still says AppointmentCreate: the read decides.
    later = start + timedelta(days=1)
    ghl.twin.put_appointment(LOCATION, "Appt000000000000001", "noshow", later, later)
    assert ghl.deliver(appointment_event()).status_code == 200
    [booking] = _bookings(ghl.w)
    assert (booking.status, booking.start_at) == ("scheduled", later)
    ghl.twin.put_appointment(LOCATION, "Appt000000000000001", "showed", later, later)
    assert ghl.deliver(appointment_event(kind="AppointmentUpdate")).status_code == 200
    assert _bookings(ghl.w)[0].status == "completed"
    ghl.twin.put_appointment(LOCATION, "Appt000000000000001", "invalid", later, later)
    assert ghl.deliver(appointment_event(kind="AppointmentUpdate")).status_code == 200
    assert _bookings(ghl.w)[0].status == "cancelled"
    # A deleted appointment cancels its booking; one never seen stores nothing.
    ghl.twin.put_appointment(LOCATION, "Appt000000000000001", "confirmed", later, later)
    assert ghl.deliver(appointment_event()).status_code == 200
    ghl.twin.delete_object("Appt000000000000001")
    assert ghl.deliver(appointment_event(kind="AppointmentDelete")).status_code == 200
    assert _bookings(ghl.w)[0].status == "cancelled"
    assert (
        ghl.deliver(appointment_event("Appt000000000000002", kind="AppointmentDelete")).status_code
        == 200
    )
    assert len(_bookings(ghl.w)) == 1
    assert _deliveries(ghl.w)[-1][:2] == ("ignored", "object_missing")
    with ghl.w.db.migration.connect() as db:
        dump = json.dumps(
            [list(map(str, row)) for row in db.execute(text("SELECT * FROM booking_events")).all()]
        )
    for value in ("ContactSynthetic001", "Synthetic note", "Synthetic street", "discovery call"):
        assert value not in dump
    view = ghl.browser().get(f"/agencies/{ghl.w.a}/clients/{ghl.w.a1}/bookings")
    assert view.status_code == 200 and view.json()["totals"]["cancelled"] == 1


def test_a42_12_read_failures(ghl, monkeypatch):
    source = _source(ghl)["source"]
    ghl.twin.put_opportunity(LOCATION, "Opp0000000000000001", PIPELINE, "StageDemo000000001")
    # A throttle or outage answers 503 and stores nothing, so HighLevel sends it again.
    for outcome in ("rate_limited", "retryable"):
        ghl.twin.set_behavior("api_script", outcome)
        answer = ghl.deliver(opportunity_event())
        assert answer.status_code == 503 and answer.json()["error"] == "provider_unavailable"
    assert _count(ghl.w, "integration_deliveries") == 0 and _count(ghl.w, "crm_deals") == 0
    assert ghl.deliver(opportunity_event()).status_code == 200
    assert len(_deals(ghl.w)) == 1
    # A refused read is recorded and answered.
    ghl.twin.set_behavior("api_script", "forbidden")
    assert ghl.deliver(opportunity_event()).status_code == 200
    assert _deliveries(ghl.w)[-1][:2] == ("ignored", "read_failed")
    # An opportunity of another location is refused and recorded.
    monkeypatch.setattr(
        SyntheticGoHighLevelProvider,
        "opportunity",
        lambda self, token, found: Opportunity(found, OTHER_LOCATION, PIPELINE, "StageX", "open"),
    )
    assert ghl.deliver(opportunity_event()).status_code == 200
    assert _deliveries(ghl.w)[-1][:2] == ("invalid", "location_mismatch")
    monkeypatch.undo()
    # A deleted opportunity stores nothing new.
    ghl.twin.delete_object("Opp0000000000000001")
    assert ghl.deliver(opportunity_event()).status_code == 200
    assert _deliveries(ghl.w)[-1][:2] == ("ignored", "object_missing")
    # A connection that needs a reconnect cannot read: recorded, answered.
    with Session(ghl.w.db.migration) as session, session.begin():
        session.execute(
            update(ConnectorConnection)
            .where(ConnectorConnection.id == UUID(source["connection_id"]))
            .values(status="reconnect_required", reconnect_required_since=datetime.now(UTC))
        )
    assert ghl.deliver(opportunity_event()).status_code == 200
    assert _deliveries(ghl.w)[-1][:2] == ("ignored", "read_failed")
    assert _deals(ghl.w)[0].stage == "StageDemo000000001"


def test_a42_13_unsupported_and_unreadable_events_are_recorded(ghl):
    _source(ghl)
    assert (
        ghl.deliver({"type": "ContactCreate", "locationId": LOCATION, "id": "C1"}).status_code
        == 200
    )
    assert (
        ghl.deliver({"type": "INSTALL", "locationId": LOCATION, "appId": "A1"}).status_code == 200
    )
    broken = opportunity_event()
    broken["id"] = "not an id!"
    assert ghl.deliver(broken).status_code == 200
    assert [row[:2] for row in _deliveries(ghl.w)] == [
        ("ignored", "unsupported_event"),
        ("ignored", "unsupported_event"),
        ("invalid", "invalid_deal"),
    ]
    assert _count(ghl.w, "crm_deals") == 0
    too_large = ghl.deliver(opportunity_event(name="x" * 300_000))
    assert too_large.status_code == 413


def test_w4_highlevel_refusals_are_counted_on_their_source(ghl, monkeypatch):
    # W4 (D-138 4.9): each refusal of the HighLevel paths is counted by its reason, and an
    # opportunity is kept by its key, so a later read updates the same deal.
    source = _source(ghl)["source"]
    ghl.twin.put_opportunity(LOCATION, "Opp0000000000000001", PIPELINE, "StageFirst00000001")
    assert ghl.deliver(opportunity_event()).status_code == 200
    ghl.twin.put_opportunity(LOCATION, "Opp0000000000000001", PIPELINE, "StageSecond0000001")
    assert ghl.deliver(opportunity_event()).status_code == 200
    [deal] = _deals(ghl.w)
    assert (deal.stage, deal.previous_stage, deal.deal_ref) == (
        "StageSecond0000001",
        "StageFirst00000001",
        None,
    )
    ghl.twin.set_behavior("api_script", "forbidden")
    assert ghl.deliver(opportunity_event(kind="OpportunityStatusUpdate")).status_code == 200
    ghl.twin.set_behavior("api_script", "")
    monkeypatch.setattr(
        SyntheticGoHighLevelProvider,
        "opportunity",
        lambda self, token, found: Opportunity(found, OTHER_LOCATION, PIPELINE, "StageX", "open"),
    )
    assert ghl.deliver(opportunity_event()).status_code == 200
    monkeypatch.undo()
    ghl.twin.delete_object("Opp0000000000000001")
    assert ghl.deliver(opportunity_event()).status_code == 200
    assert (
        ghl.deliver({"type": "ContactCreate", "locationId": LOCATION, "id": "C1"}).status_code
        == 200
    )
    broken = opportunity_event()
    broken["id"] = "not an id!"
    assert ghl.deliver(broken).status_code == 200
    counts = ghl.browser().get(ghl.sources() + f"/{source['id']}/delivery-counts")
    assert counts.status_code == 200, counts.text
    assert counts.json() == {
        "days": 30,
        "outcomes": {"applied": 2, "ignored": 3, "invalid": 2},
        "reasons": [
            {"outcome": "ignored", "reason": "object_missing", "count": 1},
            {"outcome": "ignored", "reason": "read_failed", "count": 1},
            {"outcome": "ignored", "reason": "unsupported_event", "count": 1},
            {"outcome": "invalid", "reason": "invalid_deal", "count": 1},
            {"outcome": "invalid", "reason": "location_mismatch", "count": 1},
        ],
    }
    assert "Opp0000000000000001" not in counts.text and LOCATION not in counts.text


def test_a42_14_an_uninstall_turns_the_source_off_and_asks_for_a_reconnect(ghl):
    source = _source(ghl)["source"]
    event = {"type": "UNINSTALL", "appId": "AppSynthetic000001", "locationId": LOCATION}
    assert ghl.deliver(event).status_code == 200
    with Session(ghl.w.db.migration) as session:
        stored = session.get(IntegrationSource, UUID(source["id"]))
        connection = session.get(ConnectorConnection, UUID(source["connection_id"]))
        assert stored.status == "disabled"
        assert (connection.status, connection.status_reason) == (
            "reconnect_required",
            "provider_revoked",
        )
    assert _deliveries(ghl.w) == [("applied", "uninstalled", "raw")]
    # Later events of the location reach no source.
    ghl.twin.put_opportunity(LOCATION, "Opp0000000000000001", PIPELINE, "StageDemo000000001")
    assert ghl.deliver(opportunity_event()).status_code == 200
    assert _count(ghl.w, "integration_deliveries") == 1 and _count(ghl.w, "crm_deals") == 0


def test_a42_15_a_disconnect_turns_the_source_off(ghl):
    source = _source(ghl)["source"]
    path = f"/agencies/{ghl.w.a}/clients/{ghl.w.a1}/connections/{source['connection_id']}"
    disconnect = ghl.browser().post(path + "/disconnect")
    assert disconnect.status_code in {200, 202}, disconnect.text
    with Session(ghl.w.db.migration) as session:
        assert session.get(IntegrationSource, UUID(source["id"])).status == "disabled"
    again = ghl.browser().patch(ghl.sources() + f"/{source['id']}", json={"status": "active"})
    assert again.status_code == 409 and again.json()["error"] == "connection_inactive"


def test_a42_16_only_a_calendly_source_may_change_its_provider_ref(ghl):
    source = _source(ghl)["source"]
    for engine in (ghl.w.db.runtime, ghl.w.db.migration):
        with Session(engine) as session, pytest.raises(DBAPIError, match="provider_ref is fixed"):
            session.execute(
                update(IntegrationSource)
                .where(IntegrationSource.id == UUID(source["id"]))
                .values(provider_ref=OTHER_LOCATION)
            )
    # Writing the same value is no change.
    with Session(ghl.w.db.runtime) as session, session.begin():
        session.execute(
            update(IntegrationSource)
            .where(IntegrationSource.id == UUID(source["id"]))
            .values(provider_ref=LOCATION)
        )


def test_a42_17_the_downgrade_refuses_stored_highlevel_state(ghl):
    _source(ghl)
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="HighLevel"):
        command.downgrade(config, "0042_calendly_bookings")
    assert _count(ghl.w, "integration_sources") == 1
    with Session(ghl.w.db.migration) as session:
        assert session.scalars(select(BookingEvent)).all() == []
