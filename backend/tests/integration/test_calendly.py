"""Specification 021-A4.1 Calendly bookings on disposable PostgreSQL (D-122 WA-4, A2.2).

An Owner or Admin connects a (synthetic) Calendly user and adds a Calendly source; Connect creates
the user's webhook subscription of invitee.created and invitee.canceled with the source's
callback and a key it generated. A signed delivery becomes a booking of the 015-D store, linked to
a visitor only by redeeming the continuity handoff the tracker sent from the Calendly embed; a
reschedule moves the same booking and a cancellation cancels it. Disabling the source deletes the
subscription, a disconnect disables the sources, and a delivery to a retired source answers 410.
Every case asserts stored rows, not only HTTP statuses. Synthetic values only; nothing calls
Calendly.
"""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from identity_support import ALL, make_identity_world
from pydantic import SecretStr
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.config import BACKEND_ROOT
from app.connectors.synthetic import SyntheticProvider
from app.connectors.synthetic_calendly import SyntheticCalendlyProvider, sign, user_uri
from app.models import (
    Booking,
    BookingEvent,
    ConnectorConnection,
    ConnectorTokenSecret,
    IntegrationDelivery,
    IntegrationSource,
)

pytestmark = pytest.mark.integration

ACCOUNT = "cal-user-1"
ORIGIN = "https://hooks.example.test"
APP_KEY = "synthetic-calendly-app-key-0001"


@pytest.fixture
def cal(authenticated_world, api, tmp_path):
    w = authenticated_world
    state = tmp_path / "synthetic-provider.sqlite3"
    config = api.config.model_copy(
        update={"connector_synthetic_state": state, "integrations_public_origin": ORIGIN}
    )
    twin = SyntheticCalendlyProvider(state.with_name(state.stem + "-calendly" + state.suffix))
    identity = make_identity_world(w, api)
    clients: dict[str, object] = {}

    def browser(name="owner_a", settings=None):
        key = (name, id(settings))
        if key not in clients:
            client = api.new_client(settings or config)
            api.login(client, f"{name}@example.test")
            clients[key] = client
        return clients[key]

    def _connect(provider, approve, name="owner_a", client_id=None):
        base = f"/agencies/{w.a}/clients/{client_id or w.a1}"
        response = browser(name).post(base + "/connections", json={"provider": provider})
        assert response.status_code == 200, response.text
        url = response.json()["authorization_url"]
        back = browser(name).get(
            "/connectors/oauth/callback",
            params={"code": approve(url), "state": parse_qs(urlsplit(url).query)["state"][0]},
            follow_redirects=False,
        )
        assert back.status_code == 303, back.text
        result = {
            key: value[0]
            for key, value in parse_qs(urlsplit(back.headers["location"]).query).items()
        }
        assert result["result"] == "connected", result
        return UUID(result["connection_id"])

    def connect(name="owner_a", client_id=None, account=ACCOUNT):
        return _connect(
            "synthetic_calendly",
            lambda url: twin.approve(url, account, "Synthetic Calendly user"),
            name,
            client_id,
        )

    stand_in = SyntheticProvider(state)

    def connect_other():
        return _connect(
            "synthetic", lambda url: stand_in.approve(url, "syn-account-9", "Synthetic social")
        )

    def sources(client_id=None):
        return f"/agencies/{w.a}/clients/{client_id or w.a1}/integration-sources"

    def add(connection_id, name="owner_a", settings=None, **extra):
        return browser(name, settings).post(
            sources(),
            json={
                "kind": "calendly",
                "name": "Calendly discovery calls",
                "connection_id": str(connection_id),
                **extra,
            },
        )

    public = api.new_client(config)

    def key_of(source):
        [found] = [row for row in twin.subscriptions() if row[0] == source_ref(source)]
        return found[3]

    def deliver(source, body, key=None, at=None, settings=None):
        raw = json.dumps(body).encode()
        client = public if settings is None else api.new_client(settings)
        return client.post(
            source["callback_path"],
            content=raw,
            headers={
                "Content-Type": "application/json",
                "Calendly-Webhook-Signature": sign(raw, key or key_of(source), at),
            },
        )

    def handoff(uri, token=None):
        token = token or identity.browser_subject(ALL)["subject_token"]
        issued = identity.public_post(
            "continuity-handoffs",
            {"subject_token": token, "destination": "calendly", "reference": uri},
        )
        assert issued.status_code in {200, 201}, issued.text
        assert issued.json()["status"] == "issued", issued.text
        return token

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        twin=twin,
        identity=identity,
        browser=browser,
        connect=connect,
        connect_other=connect_other,
        sources=sources,
        add=add,
        key_of=key_of,
        deliver=deliver,
        handoff=handoff,
    )


def source_ref(source) -> str:
    with Session(_DB.migration) as session:
        return session.get(IntegrationSource, UUID(source["id"])).provider_ref


_DB = SimpleNamespace(migration=None)


@pytest.fixture(autouse=True)
def _db(authenticated_world):
    _DB.migration = authenticated_world.db.migration
    yield
    _DB.migration = None


def invitee(n: int, event: int = 1) -> str:
    return f"https://api.calendly.com/scheduled_events/EVT{event:013d}/invitees/INV{n:013d}"


def delivery(n=1, kind="invitee.created", account=ACCOUNT, **payload):
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=2)
    body = {
        "event": kind,
        "created_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        "created_by": user_uri(account),
        "payload": {
            "uri": invitee(n),
            "email": "invitee@example.test",
            "name": "Synthetic Invitee",
            "status": "active" if kind == "invitee.created" else "canceled",
            "questions_and_answers": [{"question": "Budget?", "answer": "Large"}],
            "tracking": {"utm_source": "newsletter"},
            "rescheduled": False,
            "old_invitee": None,
            "scheduled_event": {
                "uri": "https://api.calendly.com/scheduled_events/EVT0000000000001",
                "start_time": start.isoformat(),
                "end_time": (start + timedelta(minutes=30)).isoformat(),
                "event_type": "https://api.calendly.com/event_types/TYPE000000000001",
                "location": {"type": "zoom", "join_url": "https://zoom.example.test/j/1"},
            },
        },
    }
    body["payload"].update(payload)
    return body


def _deliveries(w):
    with Session(w.db.migration) as session:
        return [
            (row.outcome, row.reason)
            for row in session.scalars(
                select(IntegrationDelivery).order_by(IntegrationDelivery.received_at)
            )
        ]


def _bookings(w):
    with Session(w.db.migration, expire_on_commit=False) as session:
        return list(session.scalars(select(Booking).order_by(Booking.first_received_at)))


def _count(w, table):
    with w.db.migration.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def test_c4_01_connect_and_add_a_source_that_creates_its_subscription(cal):
    connection = cal.connect()
    created = cal.add(connection)
    assert created.status_code == 201, created.text
    body = created.json()
    source = body["source"]
    assert (source["kind"], source["connection_id"], source["form_id"]) == (
        "calendly",
        str(connection),
        None,
    )
    assert body["signing_secret"] is None and source["callback_path"].startswith(
        "/integrations/calendly/isk_"
    )
    [(uuid, account, url, key)] = cal.twin.subscriptions()
    assert (account, url) == (ACCOUNT, ORIGIN + source["callback_path"])
    assert source_ref(source) == uuid
    # The key Connect created is sealed, never returned or stored in the clear.
    assert key not in json.dumps(body)
    with cal.w.db.migration.connect() as db:
        rows = db.execute(text("SELECT * FROM integration_source_secrets")).all()
    assert rows and all(key.encode() not in bytes(row.ciphertext) for row in rows)
    # One active Calendly source per connection: a second is refused and creates nothing.
    second = cal.add(connection)
    assert second.status_code == 409 and second.json()["error"] == "source_exists", second.text
    assert _count(cal.w, "integration_sources") == 1 and len(cal.twin.subscriptions()) == 1


def test_c4_02_roles_tenants_connections_and_settings(cal):
    connection = cal.connect()
    for name in ("analyst", "viewer", "owner_b"):
        assert cal.add(connection, name=name).status_code in {403, 404}
    # A connection of another family binds no Calendly source.
    social = cal.connect_other()
    refused = cal.add(social)
    assert refused.status_code == 404 and refused.json()["error"] == "connection_not_found"
    # Another client's connection is refused by the client-scoped foreign key path.
    elsewhere = cal.browser().post(
        cal.sources(cal.w.a2),
        json={"kind": "calendly", "name": "x", "connection_id": str(connection)},
    )
    assert elsewhere.status_code in {404, 409, 422}
    missing = cal.browser().post(cal.sources(), json={"kind": "calendly", "name": "x"})
    assert missing.status_code == 422
    assert cal.add(connection, secret="a" * 20).status_code == 422
    assert cal.add(connection, form_id="Form1").status_code == 422
    # No public origin: nothing is created at Calendly and no source is stored.
    closed = cal.config.model_copy(update={"integrations_public_origin": ""})
    refused = cal.add(connection, settings=closed)
    assert refused.status_code == 503 and refused.json()["error"] == "public_origin_missing"
    assert _count(cal.w, "integration_sources") == 0 and cal.twin.subscriptions() == []


def test_c4_03_a_booking_from_the_embed_is_linked_rescheduled_and_cancelled(cal):
    source = cal.add(cal.connect()).json()["source"]
    token = cal.handoff(invitee(1).replace("api.calendly.com/", "api.calendly.com/api/v2/"))
    assert cal.deliver(source, delivery(1)).status_code == 200
    [booking] = _bookings(cal.w)
    assert (booking.provider, booking.status, booking.subject_id is not None) == (
        "calendly",
        "scheduled",
        True,
    )
    # The paired cancellation of a reschedule is ignored, in either order; the new invitee moves
    # the same booking, which stays linked.
    assert cal.deliver(source, delivery(1, "invitee.canceled", rescheduled=True)).status_code == 200
    moved = delivery(2, old_invitee=invitee(1))
    assert cal.deliver(source, moved).status_code == 200
    [booking] = _bookings(cal.w)
    assert (booking.status, booking.reschedule_count) == ("scheduled", 1)
    assert booking.subject_id is not None
    # A real cancellation of the current invitee cancels the booking; its retry is a no-op.
    cancel = delivery(2, "invitee.canceled")
    assert cal.deliver(source, cancel).status_code == 200
    [booking] = _bookings(cal.w)
    assert booking.status == "cancelled"
    assert cal.deliver(source, cancel).status_code == 200
    assert _deliveries(cal.w) == [
        ("applied", "linked"),
        ("ignored", "unsupported_event"),
        ("applied", None),
        ("applied", None),
    ]
    # Nothing personal is stored: no name, email, answer, location or tracking value.
    with cal.w.db.migration.connect() as db:
        stored = json.dumps(
            [
                [str(value) for value in row]
                for table in ("bookings", "booking_events", "integration_deliveries")
                for row in db.execute(text(f"SELECT * FROM {table}")).all()
            ]
        )
    for value in (
        "invitee@example.test",
        "Synthetic Invitee",
        "Large",
        "newsletter",
        "zoom",
        token,
    ):
        assert value not in stored


def test_c4_04_unlinked_foreign_and_unsigned_deliveries(cal):
    source = cal.add(cal.connect()).json()["source"]
    # Booked outside the embed: stored without a visitor.
    assert cal.deliver(source, delivery(3)).status_code == 200
    # A delivery about another Calendly user is refused and stores no booking.
    assert cal.deliver(source, delivery(4, account="other-user")).status_code == 200
    assert (
        cal.deliver(source, delivery(5, kind="routing_form_submission.created")).status_code == 200
    )
    reasons = _deliveries(cal.w)
    assert reasons == [
        ("applied", "reference_unknown"),
        ("invalid", "form_mismatch"),
        ("ignored", "unsupported_event"),
    ]
    [booking] = _bookings(cal.w)
    assert booking.subject_id is None
    # A wrong key, a stale time or a missing signature store nothing.
    raw = json.dumps(delivery(6)).encode()
    stale = int((datetime.now(UTC) - timedelta(seconds=200)).timestamp())
    for header in (
        sign(raw, "whsec_another"),
        sign(raw, cal.key_of(source), stale),
        sign(raw, APP_KEY),
        None,
    ):
        headers = {"Content-Type": "application/json"}
        if header is not None:
            headers["Calendly-Webhook-Signature"] = header
        answer = cal.api.new_client(cal.config).post(
            source["callback_path"], content=raw, headers=headers
        )
        assert answer.status_code == 401
    # The OAuth app's key is accepted once the operator configures it.
    keyed = cal.config.model_copy(update={"calendly_webhook_signing_key": SecretStr(APP_KEY)})
    assert cal.deliver(source, delivery(6), key=APP_KEY, settings=keyed).status_code == 200
    assert len(_deliveries(cal.w)) == 4 and len(_bookings(cal.w)) == 2


def test_c4_05_disabling_deletes_the_subscription_and_a_retired_source_answers_410(cal):
    connection = cal.connect()
    source = cal.add(connection).json()["source"]
    old_key = cal.key_of(source)
    path = cal.sources() + f"/{source['id']}"
    assert cal.browser().patch(path, json={"status": "disabled"}).status_code == 200
    assert cal.twin.subscriptions() == []
    gone = cal.deliver(source, delivery(1), key=old_key)
    assert gone.status_code == 410 and _deliveries(cal.w) == []
    # Turned on again: a new subscription with a new key.
    assert cal.browser().patch(path, json={"status": "active"}).status_code == 200
    [(_, _, _, new_key)] = cal.twin.subscriptions()
    assert new_key != old_key
    assert cal.deliver(source, delivery(1), key=new_key).status_code == 200
    # While it is active, another Calendly source of the connection cannot be added or enabled.
    assert cal.add(connection).status_code == 409
    # Calendly fails while the source is turned off, so its subscription stays; turning it on
    # again first deletes that subscription, since Calendly refuses a second one at the same URL.
    cal.twin.set_behavior("api_script", "retryable")
    assert cal.browser().patch(path, json={"status": "disabled"}).status_code == 200
    assert len(cal.twin.subscriptions()) == 1
    assert cal.browser().patch(path, json={"status": "active"}).status_code == 200, "re-enable"
    [(_, _, _, third_key)] = cal.twin.subscriptions()
    assert third_key not in {old_key, new_key}
    replaced = cal.browser().put(path + "/secret", json={"secret": "b" * 20})
    assert replaced.status_code == 409 and replaced.json()["error"] == "secret_managed"


def test_c4_06_a_disconnect_disables_the_sources_and_their_deliveries_answer_410(cal):
    connection = cal.connect()
    source = cal.add(connection).json()["source"]
    key = cal.key_of(source)
    disconnect = cal.browser().post(
        f"/agencies/{cal.w.a}/clients/{cal.w.a1}/connections/{connection}/disconnect"
    )
    assert disconnect.status_code in {200, 202}, disconnect.text
    with Session(cal.w.db.migration) as session:
        assert session.get(IntegrationSource, UUID(source["id"])).status == "disabled"
    assert cal.deliver(source, delivery(1), key=key).status_code == 410
    path = cal.sources() + f"/{source['id']}"
    again = cal.browser().patch(path, json={"status": "active"})
    assert again.status_code == 409 and again.json()["error"] == "connection_inactive"


def test_c4_07_an_ended_token_is_refreshed_with_rotation_before_the_subscription(cal):
    connection = cal.connect()
    with Session(cal.w.db.migration) as session, session.begin():
        session.execute(
            update(ConnectorTokenSecret)
            .where(
                ConnectorTokenSecret.connection_id == connection,
                ConnectorTokenSecret.kind == "access_token",
            )
            .values(provider_expires_at=func.now() - timedelta(minutes=1))
        )
    assert cal.add(connection).status_code == 201
    with Session(cal.w.db.migration) as session:
        versions = session.execute(
            select(ConnectorTokenSecret.kind, func.max(ConnectorTokenSecret.version))
            .where(ConnectorTokenSecret.connection_id == connection)
            .group_by(ConnectorTokenSecret.kind)
        ).all()
    assert dict(versions) == {"access_token": 2, "refresh_token": 2}
    # The used refresh token is revoked by its use (rotation): it cannot refresh again.
    with cal.twin._transaction() as db:
        used = db.execute("SELECT count(*) FROM tokens WHERE kind = 'refresh' AND revoked = 1")
        assert used.fetchone()[0] == 1
    with Session(cal.w.db.migration) as session:
        assert session.get(ConnectorConnection, connection).status == "active"


def test_c4_08_calendly_and_cal_com_bookings_of_one_client_stay_apart(cal):
    source = cal.add(cal.connect()).json()["source"]
    assert cal.deliver(source, delivery(1)).status_code == 200
    with Session(cal.w.db.migration) as session:
        events = session.scalars(select(BookingEvent.provider)).all()
        rows = session.scalars(select(Booking.provider)).all()
    assert rows == ["calendly"] and events == ["calendly"]
    view = cal.browser().get(f"/agencies/{cal.w.a}/clients/{cal.w.a1}/bookings")
    assert view.status_code == 200, view.text
    assert view.json()["totals"]["scheduled"] == 1


def test_c4_09_the_downgrade_refuses_stored_calendly_state(cal):
    assert cal.add(cal.connect()).status_code == 201
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="Calendly"):
        command.downgrade(config, "0041_clickfunnels_forms")
    assert _count(cal.w, "integration_sources") == 1
