"""Specification 021-A3.1 Tally form submissions on disposable PostgreSQL (D-122: GP-02, WA-1).

A Tally source is bound to one form and verifies Tally-Signature under the form owner's sealed
secret, over the raw body or Tally's re-serialized JSON. A submission whose hidden ts_subject
names a subject with attribution consent becomes one trusted lead_signal event that comes from
the integration source; every other submission is recorded without an event. Every case asserts
stored rows, not only HTTP statuses. Synthetic values only; nothing calls Tally.
"""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import BACKEND_ROOT
from app.models import CollectedEvent, IntegrationDelivery, IntegrationSource
from app.privacy.consent import ConsentSource, ConsentState, Purpose
from app.services.collection import record_consent
from app.services.integrations import tally_canonical
from app.services.lifecycle import run_lifecycle

pytestmark = pytest.mark.integration

SECRET = "synthetic-tally-signing-secret-1"
FORM = "VwbNEw"
NOTICE = "a" * 64


def sign(raw: bytes, secret: str = SECRET) -> str:
    return base64.b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest()).decode()


def submission(submission_id="2wgx4n", form=FORM, token=None, created=None, event_id="e-1"):
    fields = [{"key": "question_a", "label": "Email", "type": "INPUT_EMAIL", "value": "x@y.z"}]
    if token is not None:
        fields.append(
            {"key": "question_b", "label": "ts_subject", "type": "HIDDEN_FIELDS", "value": token}
        )
    moment = (created or datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    return {
        "eventId": event_id,
        "eventType": "FORM_RESPONSE",
        "createdAt": moment,
        "data": {
            "responseId": submission_id,
            "submissionId": submission_id,
            "respondentId": "dwQKYm",
            "formId": form,
            "formName": "Synthetic lead form",
            "createdAt": moment,
            "fields": fields,
        },
    }


@pytest.fixture
def lab(authenticated_world, api):
    w = authenticated_world
    config = api.config.model_copy(update={"integrations_tally_enabled": True})

    def browser(name="owner_a", settings=None):
        client = api.new_client(settings or config)
        api.login(client, f"{name}@example.test")
        return client

    def create(form_id=FORM, name="owner_a", client_id=None, secret=SECRET, settings=None):
        body = {"kind": "tally", "name": "Synthetic Tally form", "secret": secret}
        if form_id is not None:
            body["form_id"] = form_id
        return browser(name, settings).post(
            f"/agencies/{w.a}/clients/{client_id or w.a1}/integration-sources", json=body
        )

    created = create()
    assert created.status_code == 201, created.text
    source = created.json()["source"]
    public = api.new_client(config)

    def send(body, secret=SECRET, canonical=False, path=None, raw=None):
        data = (
            raw if raw is not None else json.dumps(body, indent=2 if canonical else None).encode()
        )
        signed = tally_canonical(data) if canonical else data
        return public.post(
            path or source["callback_path"],
            content=data,
            headers={"Content-Type": "application/json", "Tally-Signature": sign(signed, secret)},
        )

    def subject(choices):
        with Session(w.db.runtime) as session, session.begin():
            result = record_consent(
                session,
                w.a,
                w.a1,
                source=ConsentSource.API,
                notice_sha256=NOTICE,
                choices=choices,
                subject_token=None,
                captured_at=None,
                recheck=lambda: None,
            )
        return result.subject_token

    return SimpleNamespace(
        w=w, api=api, config=config, create=create, source=source, send=send, subject=subject
    )


def _deliveries(w):
    with Session(w.db.migration) as session:
        return [
            (row.outcome, row.reason, row.signature_basis)
            for row in session.scalars(
                select(IntegrationDelivery).order_by(IntegrationDelivery.received_at)
            )
        ]


def _events(w):
    with Session(w.db.migration, expire_on_commit=False) as session:
        return list(session.scalars(select(CollectedEvent)))


GRANT = {Purpose.ATTRIBUTION: ConsentState.GRANTED}


def test_a_consented_submission_becomes_one_trusted_lead_from_the_source(lab):
    w = lab.w
    assert lab.source["kind"] == "tally" and lab.source["form_id"] == FORM
    assert lab.source["callback_path"].startswith("/integrations/tally/isk_")
    token = lab.subject(GRANT)
    response = lab.send(submission(token=token))
    assert response.status_code == 200, response.text
    [event] = _events(w)
    assert (event.event_type, event.channel, event.trust_rank) == ("lead_signal", "webhook", 2)
    assert event.integration_source_id == UUID(lab.source["id"])
    assert event.source_id is None and event.credential_id is None
    assert event.payload == {"action": "form_submitted"}
    assert _deliveries(w) == [("applied", "linked", "raw")]
    # A retry of the same submission (a new Tally event ID and body) is a no-op.
    assert lab.send(submission(token=token, event_id="e-2")).status_code == 200
    assert len(_events(w)) == 1 and len(_deliveries(w)) == 1
    # Neither the token, the answers nor the form name is stored anywhere.
    with Session(w.db.migration) as session:
        source = session.get(IntegrationSource, UUID(lab.source["id"]))
        assert source.provider_ref == FORM
    stored = json.dumps([str(vars(item)) for item in _events(w)])
    assert token not in stored and "x@y.z" not in stored and "Synthetic lead form" not in stored


def test_tallys_re_serialized_body_is_accepted_and_recorded_as_such(lab):
    token = lab.subject(GRANT)
    response = lab.send(submission(token=token), canonical=True)
    assert response.status_code == 200, response.text
    assert _deliveries(lab.w) == [("applied", "linked", "canonical")]
    assert len(_events(lab.w)) == 1


def test_refusals_store_nothing(lab):
    token = lab.subject(GRANT)
    body = submission(token=token)
    assert lab.send(body, secret="another-synthetic-secret-9").status_code == 401
    raw = json.dumps(body).encode()
    unsigned = lab.api.new_client(lab.config).post(
        lab.source["callback_path"], content=raw, headers={"Content-Type": "application/json"}
    )
    assert unsigned.status_code == 401
    unknown = "/integrations/tally/isk_" + "Z" * 43
    assert lab.send(body, path=unknown).status_code == 401
    # The Cal.com route does not accept a Tally source's key.
    calcom = lab.source["callback_path"].replace("/tally/", "/cal-com/")
    assert lab.send(body, path=calcom).status_code in {401, 503}
    # R031-02: a body that cannot be re-serialized is refused, never a server error.
    for odd in (
        b'{"eventType":"FORM_RESPONSE","data":{"note":"\\ud800"}}',
        b'{"a":' * 900 + b"1" + b"}" * 900,
    ):
        refused = lab.api.new_client(lab.config).post(
            lab.source["callback_path"],
            content=odd,
            headers={"Content-Type": "application/json", "Tally-Signature": "A" * 43 + "="},
        )
        assert refused.status_code == 401
    assert _events(lab.w) == [] and _deliveries(lab.w) == []


def test_other_forms_unlinked_and_unconsented_submissions_record_no_lead(lab):
    w = lab.w
    granted = lab.subject(GRANT)
    analytics = lab.subject({Purpose.ANALYTICS: ConsentState.GRANTED})
    for item in (
        submission("s-other", form="OtherForm1", token=granted),
        submission("s-none"),
        submission("s-unknown", token="sbj_" + "U" * 43),
        submission("s-analytics", token=analytics),
        {"eventId": "e-x", "eventType": "FORM_DELETED", "data": {}},
        submission("s-late", token=granted, created=datetime.now(UTC) - timedelta(days=8)),
    ):
        assert lab.send(item).status_code == 200
    assert _deliveries(w) == [
        ("invalid", "form_mismatch", "raw"),
        ("applied", "subject_unknown", "raw"),
        ("applied", "subject_unknown", "raw"),
        ("applied", "consent_missing", "raw"),
        ("ignored", "unsupported_event", "raw"),
        ("invalid", "invalid_submission", "raw"),
    ]
    assert _events(w) == []


def test_sources_need_their_form_a_manager_and_the_switch(lab):
    assert lab.create(form_id=None).status_code == 422
    assert lab.create(form_id="a/b").status_code == 422
    assert lab.create(secret="short").status_code == 422
    for name in ("analyst", "viewer", "owner_b"):
        assert lab.create(name=name).status_code in {403, 404}
    off = lab.config.model_copy(update={"integrations_tally_enabled": False})
    assert lab.create(settings=off).status_code == 503
    closed = lab.api.new_client(off)
    raw = json.dumps(submission()).encode()
    refused = closed.post(
        lab.source["callback_path"],
        content=raw,
        headers={"Content-Type": "application/json", "Tally-Signature": sign(raw)},
    )
    assert refused.status_code == 503
    # A cal_com source takes no form ID.
    browser = lab.api.new_client(lab.config)
    lab.api.login(browser, "owner_a@example.test")
    calcom = browser.post(
        f"/agencies/{lab.w.a}/clients/{lab.w.a1}/integration-sources",
        json={"kind": "cal_com", "name": "x", "secret": SECRET, "form_id": FORM},
    )
    assert calcom.status_code in {422, 503}


def test_a_disabled_source_refuses_and_erasure_removes_the_lead(lab):
    w = lab.w
    token = lab.subject(GRANT)
    assert lab.send(submission(token=token)).status_code == 200
    assert len(_events(w)) == 1
    owner = lab.api.new_client(lab.config)
    lab.api.login(owner, "owner_a@example.test")
    erased = owner.post(
        f"/agencies/{w.a}/clients/{w.a1}/deletion-requests", json={"subject_token": token}
    )
    assert erased.status_code == 201, erased.text
    assert _events(w) == []
    # A replay of the erased subject's submission records no new lead.
    assert lab.send(submission("s-replay", token=token)).status_code == 200
    assert _events(w) == []
    path = f"/agencies/{w.a}/clients/{w.a1}/integration-sources/{lab.source['id']}"
    assert owner.patch(path, json={"status": "disabled"}).status_code == 200
    assert lab.send(submission("s-after", token=lab.subject(GRANT))).status_code == 401


def test_lifecycle_deletes_tally_deliveries_after_30_days(
    lab, lifecycle_engine, lifecycle_settings
):
    token = lab.subject(GRANT)
    assert lab.send(submission(token=token)).status_code == 200
    with Session(lab.w.db.migration) as session, session.begin():
        session.execute(
            update(IntegrationDelivery).values(received_at=datetime.now(UTC) - timedelta(days=31))
        )
    result = run_lifecycle(lifecycle_engine, lifecycle_settings)
    assert result["deleted"]["integration_deliveries"] == 1
    # The lead is an event and follows the 004 event lifecycle, not the delivery's.
    assert len(_events(lab.w)) == 1


def test_the_downgrade_refuses_stored_tally_state(lab):
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="Tally"):
        command.downgrade(config, "0037_installation_continuity")
