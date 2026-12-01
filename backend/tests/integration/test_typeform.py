"""Specification 021-A3.2 Typeform forms on disposable PostgreSQL (D-122 WA-2, D-129).

An Owner or Admin connects a (synthetic) Typeform account, lists its forms and adds a Typeform
source for one of them; Connect registers the form's webhook with the source's callback and a
secret it generated. A response signed with that secret whose hidden ts_ref redeems a one-time
form reference becomes one trusted lead. Disabling the source removes the webhook, a disconnect
disables the sources, and a delivery to a retired source answers 410. Every case asserts stored
rows, not only HTTP statuses. Synthetic values only; nothing calls Typeform.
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
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.config import BACKEND_ROOT
from app.connectors.synthetic import SyntheticProvider
from app.connectors.synthetic_typeform import SyntheticTypeformProvider, sign
from app.models import (
    CollectedEvent,
    ConnectorConnection,
    ConnectorTokenSecret,
    IntegrationDelivery,
    IntegrationSource,
)

pytestmark = pytest.mark.integration

ACCOUNT = "tf-account-1"
FORM, OTHER_FORM, PLAIN_FORM, EU_FORM = "LeadForm1", "OtherForm2", "PlainForm3", "EuForm4"
ORIGIN = "https://hooks.example.test"


@pytest.fixture
def tf(authenticated_world, api, tmp_path):
    w = authenticated_world
    state = tmp_path / "synthetic-provider.sqlite3"
    config = api.config.model_copy(
        update={"connector_synthetic_state": state, "integrations_public_origin": ORIGIN}
    )
    twin = SyntheticTypeformProvider(state.with_name(state.stem + "-typeform" + state.suffix))
    twin.define_form(ACCOUNT, FORM, "Lead form")
    twin.define_form(ACCOUNT, OTHER_FORM, "Other form")
    twin.define_form(ACCOUNT, PLAIN_FORM, "Plain form", hidden=())
    twin.define_form(ACCOUNT, EU_FORM, "EU form", region="eu")
    identity = make_identity_world(w, api)
    clients: dict[str, object] = {}

    def browser(name="owner_a", settings=None):
        key = (name, id(settings))
        if key not in clients:
            client = api.new_client(settings or config)
            api.login(client, f"{name}@example.test")
            clients[key] = client
        return clients[key]

    def connect(name="owner_a", client_id=None):
        base = f"/agencies/{w.a}/clients/{client_id or w.a1}"
        response = browser(name).post(
            base + "/connections", json={"provider": "synthetic_typeform"}
        )
        assert response.status_code == 200, response.text
        url = response.json()["authorization_url"]
        code = twin.approve(url, ACCOUNT, "Synthetic account")
        back = browser(name).get(
            "/connectors/oauth/callback",
            params={"code": code, "state": parse_qs(urlsplit(url).query)["state"][0]},
            follow_redirects=False,
        )
        assert back.status_code == 303, back.text
        result = {
            key: value[0]
            for key, value in parse_qs(urlsplit(back.headers["location"]).query).items()
        }
        assert result["result"] == "connected", result
        return UUID(result["connection_id"])

    stand_in = SyntheticProvider(state)

    def connect_other():
        base = f"/agencies/{w.a}/clients/{w.a1}"
        response = browser().post(base + "/connections", json={"provider": "synthetic"})
        assert response.status_code == 200, response.text
        url = response.json()["authorization_url"]
        code = stand_in.approve(url, "syn-account-9", "Synthetic social")
        back = browser().get(
            "/connectors/oauth/callback",
            params={"code": code, "state": parse_qs(urlsplit(url).query)["state"][0]},
            follow_redirects=False,
        )
        result = {
            key: value[0]
            for key, value in parse_qs(urlsplit(back.headers["location"]).query).items()
        }
        assert result["result"] == "connected", result
        return UUID(result["connection_id"])

    def sources(client_id=None):
        return f"/agencies/{w.a}/clients/{client_id or w.a1}/integration-sources"

    def add(connection_id, form_id=FORM, name="owner_a", settings=None):
        return browser(name, settings).post(
            sources(),
            json={
                "kind": "typeform",
                "name": "Typeform lead form",
                "form_id": form_id,
                "connection_id": str(connection_id),
            },
        )

    public = api.new_client(config)

    def deliver(source, body, secret=None, path=None):
        raw = json.dumps(body).encode()
        hooks = twin.webhooks(source["form_id"])
        secret = secret or hooks[0][2]
        return public.post(
            path or source["callback_path"],
            content=raw,
            headers={"Content-Type": "application/json", "Typeform-Signature": sign(raw, secret)},
        )

    def reference(token=None):
        token = token or identity.browser_subject(ALL)["subject_token"]
        issued = identity.public_post(
            "continuity-references", {"subject_token": token, "destination": "typeform"}
        )
        assert issued.status_code == 201, issued.text
        return token, issued.json()["reference"]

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
        deliver=deliver,
        reference=reference,
    )


def response(token="tok00000000000001", form=FORM, reference=None, event="form_response"):
    hidden = {"utm_source": "newsletter"}
    if reference is not None:
        hidden["ts_ref"] = reference
    return {
        "event_id": f"ev-{token}",
        "event_type": event,
        "form_response": {
            "form_id": form,
            "token": token,
            "submitted_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
            "hidden": hidden,
            "answers": [{"type": "email", "email": "x@y.z"}],
            "definition": {"id": form, "title": "Synthetic lead form"},
        },
    }


def _deliveries(w):
    with Session(w.db.migration) as session:
        return [
            (row.outcome, row.reason)
            for row in session.scalars(
                select(IntegrationDelivery).order_by(IntegrationDelivery.received_at)
            )
        ]


def _events(w):
    with Session(w.db.migration, expire_on_commit=False) as session:
        return list(session.scalars(select(CollectedEvent)))


def _count(w, table):
    with w.db.migration.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def test_t2_01_connect_list_forms_and_add_a_source_that_registers_its_webhook(tf):
    connection = tf.connect()
    forms = tf.browser().get(f"/agencies/{tf.w.a}/clients/{tf.w.a1}/connections/{connection}/forms")
    assert forms.status_code == 200, forms.text
    assert {item["id"] for item in forms.json()["forms"]} == {FORM, OTHER_FORM, PLAIN_FORM, EU_FORM}
    created = tf.add(connection)
    assert created.status_code == 201, created.text
    body = created.json()
    source = body["source"]
    assert (source["kind"], source["form_id"], source["connection_id"]) == (
        "typeform",
        FORM,
        str(connection),
    )
    assert body["signing_secret"] is None and body["warnings"] == []
    [(tag, url, secret, enabled)] = tf.twin.webhooks(FORM)
    assert tag == "connect-" + UUID(source["id"]).hex and enabled
    assert url == ORIGIN + source["callback_path"]
    assert source["callback_path"].startswith("/integrations/typeform/isk_")
    # The secret Connect registered is sealed, never returned or stored in the clear.
    assert secret not in json.dumps(body)
    with tf.w.db.migration.connect() as db:
        rows = db.execute(text("SELECT * FROM integration_source_secrets")).all()
    assert rows and all(secret.encode() not in bytes(row.ciphertext) for row in rows)
    # A form without ts_ref is accepted with a warning; an EU or unknown form is refused.
    plain = tf.add(connection, PLAIN_FORM)
    assert plain.status_code == 201 and plain.json()["warnings"] == ["hidden_field_missing"]
    for form, code in ((EU_FORM, "region_unsupported"), ("NoSuchForm", "form_not_found")):
        refused = tf.add(connection, form)
        assert refused.status_code == 422 and refused.json()["error"] == code, refused.text
    assert _count(tf.w, "integration_sources") == 2
    assert tf.twin.webhooks(EU_FORM) == []


def test_t2_02_roles_tenants_and_settings(tf):
    connection = tf.connect()
    path = f"/agencies/{tf.w.a}/clients/{tf.w.a1}/connections/{connection}/forms"
    for name in ("analyst", "viewer", "owner_b"):
        assert tf.browser(name).get(path).status_code in {403, 404}
        assert tf.add(connection, name=name).status_code in {403, 404}
    # Another client's path, an unknown connection and a missing connection are refused.
    other = f"/agencies/{tf.w.a}/clients/{tf.w.a2}/connections/{connection}/forms"
    assert tf.browser().get(other).status_code == 404
    # A connection of another family has no forms and binds no Typeform source.
    social = tf.connect_other()
    social_path = path.replace(str(connection), str(social))
    refused_list = tf.browser().get(social_path)
    assert refused_list.status_code == 404, refused_list.text
    assert refused_list.json()["error"] == "connection_not_found"
    refused_add = tf.add(social)
    assert refused_add.status_code == 404 and _count(tf.w, "integration_sources") == 0
    unknown = path.replace(str(connection), "00000000-0000-4000-8000-000000000001")
    assert tf.browser().get(unknown).status_code == 404
    missing = tf.browser().post(
        tf.sources(), json={"kind": "typeform", "name": "x", "form_id": FORM}
    )
    assert missing.status_code == 422
    # No public origin: nothing is registered and no source is stored.
    closed = tf.config.model_copy(update={"integrations_public_origin": ""})
    refused = tf.add(connection, settings=closed)
    assert refused.status_code == 503 and refused.json()["error"] == "public_origin_missing"
    assert _count(tf.w, "integration_sources") == 0 and tf.twin.webhooks(FORM) == []
    # A Typeform source takes no hand-set secret.
    secret = tf.browser().post(
        tf.sources(),
        json={
            "kind": "typeform",
            "name": "x",
            "form_id": FORM,
            "connection_id": str(connection),
            "secret": "a" * 20,
        },
    )
    assert secret.status_code == 422


def test_t2_03_a_response_with_its_reference_becomes_one_lead(tf):
    connection = tf.connect()
    source = tf.add(connection).json()["source"]
    token, reference = tf.reference()
    first = tf.deliver(source, response(reference=reference))
    assert first.status_code == 200, first.text
    [event] = _events(tf.w)
    assert (event.event_type, event.channel, event.trust_rank) == ("lead_signal", "webhook", 2)
    assert event.integration_source_id == UUID(source["id"])
    assert event.payload == {"action": "form_submitted"}
    # A retry of the same response is a no-op; the same reference never links twice.
    assert tf.deliver(source, response(reference=reference)).status_code == 200
    assert tf.deliver(source, response("tok00000000000002", reference=reference)).status_code == 200
    _, other_reference = tf.reference()
    cases = (
        response("tok00000000000003", form=OTHER_FORM, reference=other_reference),
        response("tok00000000000004"),
        response("tok00000000000005", reference="tsr_" + "U" * 43),
        response("tok00000000000006", event="form_response_partial"),
    )
    for item in cases:
        assert tf.deliver(source, item).status_code == 200
    assert _deliveries(tf.w) == [
        ("applied", "linked"),
        ("applied", "reference_used"),
        ("invalid", "form_mismatch"),
        ("applied", "reference_missing"),
        ("applied", "reference_unknown"),
        ("ignored", "unsupported_event"),
    ]
    assert len(_events(tf.w)) == 1
    stored = json.dumps([str(vars(item)) for item in _events(tf.w)])
    assert token not in stored and reference not in stored and "x@y.z" not in stored
    # A wrong signature or a missing one stores nothing.
    raw = json.dumps(response("tok00000000000007", reference=other_reference)).encode()
    for header in (sign(raw, "another-secret-000000"), None):
        headers = {"Content-Type": "application/json"}
        if header is not None:
            headers["Typeform-Signature"] = header
        answer = tf.api.new_client(tf.config).post(
            source["callback_path"], content=raw, headers=headers
        )
        assert answer.status_code == 401
    assert len(_deliveries(tf.w)) == 6


def test_t2_04_disabling_removes_the_webhook_and_a_retired_source_answers_410(tf):
    connection = tf.connect()
    source = tf.add(connection).json()["source"]
    [(_, _, old_secret, _)] = tf.twin.webhooks(FORM)
    path = tf.sources() + f"/{source['id']}"
    assert tf.browser().patch(path, json={"status": "disabled"}).status_code == 200
    assert tf.twin.webhooks(FORM) == []
    gone = tf.deliver(source, response(), secret=old_secret)
    assert gone.status_code == 410 and _deliveries(tf.w) == []
    # Turned on again: the webhook is registered again with a new secret.
    assert tf.browser().patch(path, json={"status": "active"}).status_code == 200
    [(_, _, new_secret, enabled)] = tf.twin.webhooks(FORM)
    assert enabled and new_secret != old_secret
    _, reference = tf.reference()
    assert tf.deliver(source, response(reference=reference), secret=new_secret).status_code == 200
    # The previous secret stays accepted for the overlap of in-flight deliveries.
    _, later = tf.reference()
    retried = response("tok00000000000009", reference=later)
    assert tf.deliver(source, retried, secret=old_secret).status_code == 200
    assert [reason for _, reason in _deliveries(tf.w)] == ["linked", "linked"]
    # The secret is managed by Connect and cannot be replaced by hand.
    replaced = tf.browser().put(path + "/secret", json={"secret": "b" * 20})
    assert replaced.status_code == 409 and replaced.json()["error"] == "secret_managed"


def test_t2_05_a_disconnect_disables_the_sources_and_their_deliveries_answer_410(tf):
    connection = tf.connect()
    source = tf.add(connection).json()["source"]
    disconnect = tf.browser().post(
        f"/agencies/{tf.w.a}/clients/{tf.w.a1}/connections/{connection}/disconnect"
    )
    assert disconnect.status_code in {200, 202}, disconnect.text
    with Session(tf.w.db.migration) as session:
        row = session.get(IntegrationSource, UUID(source["id"]))
        assert row.status == "disabled"
    assert tf.deliver(source, response()).status_code == 410
    # A disabled source of an ended connection cannot be turned on again.
    path = tf.sources() + f"/{source['id']}"
    again = tf.browser().patch(path, json={"status": "active"})
    assert again.status_code == 409 and again.json()["error"] == "connection_inactive"


def test_t2_06_an_ended_token_is_refreshed_with_rotation_or_asks_for_a_reconnect(tf):
    connection = tf.connect()
    path = f"/agencies/{tf.w.a}/clients/{tf.w.a1}/connections/{connection}/forms"
    with Session(tf.w.db.migration) as session, session.begin():
        session.execute(
            update(ConnectorTokenSecret)
            .where(
                ConnectorTokenSecret.connection_id == connection,
                ConnectorTokenSecret.kind == "access_token",
            )
            .values(provider_expires_at=func.now() - timedelta(minutes=1))
        )
    assert tf.browser().get(path).status_code == 200
    with Session(tf.w.db.migration) as session:
        live = session.scalars(
            select(ConnectorTokenSecret.kind, ConnectorTokenSecret.version).where(
                ConnectorTokenSecret.connection_id == connection,
                ConnectorTokenSecret.status == "active",
            )
        ).all()
    assert sorted(live) == ["access_token", "refresh_token"]
    with Session(tf.w.db.migration) as session:
        versions = session.execute(
            select(ConnectorTokenSecret.kind, func.max(ConnectorTokenSecret.version))
            .where(ConnectorTokenSecret.connection_id == connection)
            .group_by(ConnectorTokenSecret.kind)
        ).all()
    assert dict(versions) == {"access_token": 2, "refresh_token": 2}
    # The provider refuses the next refresh: the connection asks for a reconnect.
    with Session(tf.w.db.migration) as session, session.begin():
        session.execute(
            update(ConnectorTokenSecret)
            .where(
                ConnectorTokenSecret.connection_id == connection,
                ConnectorTokenSecret.kind == "access_token",
                ConnectorTokenSecret.status == "active",
            )
            .values(provider_expires_at=func.now() - timedelta(minutes=1))
        )
    with tf.twin._transaction() as db:
        db.execute("UPDATE tokens SET revoked = 1 WHERE kind = 'refresh'")
    refused = tf.browser().get(path)
    assert refused.status_code == 409 and refused.json()["error"] == "connection_reconnect_required"
    with Session(tf.w.db.migration) as session:
        assert session.get(ConnectorConnection, connection).status == "reconnect_required"


def test_t2_07_a_large_response_is_accepted(tf):
    connection = tf.connect()
    source = tf.add(connection).json()["source"]
    _, reference = tf.reference()
    body = response(reference=reference)
    body["form_response"]["answers"] = [{"type": "text", "text": "x" * 1000}] * 100
    assert len(json.dumps(body)) > 100_000
    assert tf.deliver(source, body).status_code == 200
    assert [reason for _, reason in _deliveries(tf.w)] == ["linked"]


def test_t2_08_the_downgrade_refuses_stored_typeform_state(tf):
    connection = tf.connect()
    assert tf.add(connection).status_code == 201
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="Typeform"):
        command.downgrade(config, "0039_form_references")
    assert _count(tf.w, "integration_sources") == 1
