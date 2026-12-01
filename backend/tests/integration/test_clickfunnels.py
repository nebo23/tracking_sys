"""Specification 021-A3.3 ClickFunnels opt-ins on disposable PostgreSQL (D-122 WA-3, D-129).

A ClickFunnels source is bound to its workspace and optionally one funnel, and verifies the
timestamped hex HMAC under the endpoint's sealed secret. A form_submission.created event whose
hidden input ts_ref redeems a one-time form reference becomes one trusted lead_signal from the
integration source; every other submission is recorded without an event. Every case asserts
stored rows, not only HTTP statuses. Synthetic values only; nothing calls ClickFunnels.
"""

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from identity_support import ALL, make_identity_world
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import BACKEND_ROOT
from app.models import CollectedEvent, IntegrationDelivery, IntegrationSource
from app.services.lifecycle import run_lifecycle

pytestmark = pytest.mark.integration

SECRET = "synthetic-clickfunnels-secret-01"
WORKSPACE, FUNNEL = "42", "77"


def signed(raw: bytes, secret: str = SECRET, at: int | None = None) -> dict[str, str]:
    stamp = str(int(time.time()) if at is None else at)
    digest = hmac.new(secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Webhook-ClickFunnels-Signature": digest,
        "X-Webhook-ClickFunnels-Timestamp": stamp,
    }


def submission(
    submission_id=9001, reference=None, workspace=42, funnel=77, event="form_submission.created"
):
    inputs = {"email": "x@y.z", "url": "/optin"}
    if reference is not None:
        inputs["ts_ref"] = reference
    moment = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    return {
        "event_id": f"00000000-0000-4000-8000-{submission_id:012d}",
        "event_type": event,
        "subject_id": submission_id,
        "subject_type": "Form::Submission",
        "created_at": moment,
        "workspace_id": workspace,
        "funnel_id": funnel,
        "page_id": 501,
        "data": {
            "id": submission_id,
            "public_id": "BbBNRxw",
            "contact_id": 314,
            "workspace_id": workspace,
            "page_id": 501,
            "created_at": moment,
            "data": inputs,
        },
    }


@pytest.fixture
def cf(authenticated_world, api):
    w = authenticated_world
    config = api.config.model_copy(update={"integrations_clickfunnels_enabled": True})

    def browser(name="owner_a", settings=None):
        client = api.new_client(settings or config)
        api.login(client, f"{name}@example.test")
        return client

    def create(workspace=WORKSPACE, funnel=None, name="owner_a", secret=SECRET, settings=None):
        body = {"kind": "clickfunnels", "name": "Synthetic opt-in", "secret": secret}
        if workspace is not None:
            body["form_id"] = workspace
        if funnel is not None:
            body["funnel_id"] = funnel
        return browser(name, settings).post(
            f"/agencies/{w.a}/clients/{w.a1}/integration-sources", json=body
        )

    created = create()
    assert created.status_code == 201, created.text
    source = created.json()["source"]
    public = api.new_client(config)
    identity = make_identity_world(w, api)

    def send(body, secret=SECRET, path=None, at=None):
        raw = json.dumps(body).encode()
        return public.post(
            path or source["callback_path"], content=raw, headers=signed(raw, secret, at)
        )

    def issue():
        token = identity.browser_subject(ALL)["subject_token"]
        issued = identity.public_post(
            "continuity-references", {"subject_token": token, "destination": "clickfunnels"}
        )
        assert issued.status_code == 201, issued.text
        return token, issued.json()["reference"]

    return SimpleNamespace(
        w=w, api=api, config=config, create=create, source=source, send=send, issue=issue
    )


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


def test_c3_01_a_referenced_opt_in_becomes_one_trusted_lead(cf):
    w = cf.w
    assert (cf.source["kind"], cf.source["form_id"], cf.source["funnel_id"]) == (
        "clickfunnels",
        WORKSPACE,
        None,
    )
    assert cf.source["callback_path"].startswith("/integrations/clickfunnels/isk_")
    token, reference = cf.issue()
    response = cf.send(submission(reference=reference))
    assert response.status_code == 200, response.text
    [event] = _events(w)
    assert (event.event_type, event.channel, event.trust_rank) == ("lead_signal", "webhook", 2)
    assert event.integration_source_id == UUID(cf.source["id"])
    assert event.payload == {"action": "form_submitted"}
    # A retry of the same submission with a new event ID is a no-op.
    retried = submission(reference=reference)
    retried["event_id"] = "11111111-1111-4111-8111-111111111111"
    assert cf.send(retried).status_code == 200
    assert len(_events(w)) == 1 and _deliveries(w) == [("applied", "linked")]
    stored = json.dumps([str(vars(item)) for item in _events(w)])
    assert token not in stored and reference not in stored and "x@y.z" not in stored


def test_c3_02_refusals_store_nothing(cf):
    body = submission()
    raw = json.dumps(body).encode()
    public = cf.api.new_client(cf.config)
    stale = int(time.time()) - 601
    for headers in (
        signed(raw, "another-synthetic-secret-9"),
        signed(raw, at=stale),
        {"Content-Type": "application/json"},
    ):
        answer = public.post(cf.source["callback_path"], content=raw, headers=headers)
        assert answer.status_code == 401
    unknown = "/integrations/clickfunnels/isk_" + "Z" * 43
    assert cf.send(body, path=unknown).status_code == 401
    tally = cf.source["callback_path"].replace("/clickfunnels/", "/tally/")
    assert cf.send(body, path=tally).status_code in {401, 503}
    assert _events(cf.w) == [] and _deliveries(cf.w) == []


def test_c3_03_other_workspaces_funnels_and_unlinked_opt_ins_record_no_lead(cf):
    w = cf.w
    token, reference = cf.issue()
    funnel_source = cf.create(funnel=FUNNEL, secret=SECRET + "-funnel").json()["source"]
    for item in (
        submission(1, reference, workspace=43),
        submission(2),
        submission(3, "tsr_" + "U" * 43),
        submission(4, event="contact.identified"),
    ):
        assert cf.send(item).status_code == 200
    assert _deliveries(w) == [
        ("invalid", "form_mismatch"),
        ("applied", "reference_missing"),
        ("applied", "reference_unknown"),
        ("ignored", "unsupported_event"),
    ]
    # A source that names a funnel refuses another funnel and a submission without one.
    path = funnel_source["callback_path"]
    for item in (submission(5, reference, funnel=78), submission(6, reference, funnel=None)):
        assert cf.send(item, secret=SECRET + "-funnel", path=path).status_code == 200
    assert _deliveries(w)[-2:] == [("invalid", "form_mismatch"), ("invalid", "form_mismatch")]
    # The reference stayed open through the refusals and links the right submission once.
    linked = cf.send(submission(7, reference, funnel=77), secret=SECRET + "-funnel", path=path)
    assert linked.status_code == 200
    assert _deliveries(w)[-1] == ("applied", "linked") and len(_events(w)) == 1


def test_c3_04_sources_need_their_workspace_a_manager_and_the_switch(cf):
    assert cf.create(workspace=None).status_code == 422
    assert cf.create(workspace="ws-42").status_code == 422
    assert cf.create(funnel="f77").status_code == 422
    assert cf.create(secret="short").status_code == 422
    for name in ("analyst", "viewer", "owner_b"):
        assert cf.create(name=name).status_code in {403, 404}
    off = cf.config.model_copy(update={"integrations_clickfunnels_enabled": False})
    assert cf.create(settings=off).status_code == 503
    closed = cf.api.new_client(off)
    raw = json.dumps(submission()).encode()
    assert (
        closed.post(cf.source["callback_path"], content=raw, headers=signed(raw)).status_code == 503
    )
    # A Tally source takes no funnel.
    tally = cf.api.new_client(cf.config.model_copy(update={"integrations_tally_enabled": True}))
    cf.api.login(tally, "owner_a@example.test")
    refused = tally.post(
        f"/agencies/{cf.w.a}/clients/{cf.w.a1}/integration-sources",
        json={
            "kind": "tally",
            "name": "x",
            "secret": SECRET,
            "form_id": "VwbNEw",
            "funnel_id": "77",
        },
    )
    assert refused.status_code == 422
    with Session(cf.w.db.migration) as session:
        kinds = session.scalars(select(IntegrationSource.kind)).all()
    assert kinds == ["clickfunnels"]


def test_c3_05_a_replaced_secret_overlaps_and_a_disabled_source_refuses(cf):
    w = cf.w
    owner = cf.api.new_client(cf.config)
    cf.api.login(owner, "owner_a@example.test")
    path = f"/agencies/{w.a}/clients/{w.a1}/integration-sources/{cf.source['id']}"
    new_secret = "synthetic-clickfunnels-secret-02"
    assert owner.put(path + "/secret", json={"secret": new_secret}).status_code == 200
    assert cf.send(submission(11), secret=new_secret).status_code == 200
    assert cf.send(submission(12)).status_code == 200  # the previous secret, within 24 hours
    assert owner.patch(path, json={"status": "disabled"}).status_code == 200
    assert cf.send(submission(13), secret=new_secret).status_code == 401
    assert [reason for _, reason in _deliveries(w)] == ["reference_missing", "reference_missing"]


def test_c3_06_erasure_removes_the_lead_and_deliveries_age_out(
    cf, lifecycle_engine, lifecycle_settings
):
    w = cf.w
    token, reference = cf.issue()
    assert cf.send(submission(21, reference)).status_code == 200
    assert len(_events(w)) == 1
    owner = cf.api.new_client(cf.config)
    cf.api.login(owner, "owner_a@example.test")
    erased = owner.post(
        f"/agencies/{w.a}/clients/{w.a1}/deletion-requests", json={"subject_token": token}
    )
    assert erased.status_code == 201, erased.text
    assert _events(w) == []
    with Session(w.db.migration) as session, session.begin():
        session.execute(
            update(IntegrationDelivery).values(received_at=datetime.now(UTC) - timedelta(days=31))
        )
    result = run_lifecycle(lifecycle_engine, lifecycle_settings)
    assert result["deleted"]["integration_deliveries"] == 1


def test_c3_07_the_downgrade_refuses_stored_clickfunnels_state(cf):
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="ClickFunnels"):
        command.downgrade(config, "0040_typeform_forms")
