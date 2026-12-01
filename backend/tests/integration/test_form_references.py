"""Specification 021-A3.0 one-time form references on disposable PostgreSQL (D-129).

The tracker asks Connect for a one-time `tsr_` reference for Tally, Typeform or Cal.com; the page
places only that reference in the tool's hidden field `ts_ref`; the tool's signed webhook redeems
it once within sixty minutes while attribution consent still holds. Cases R0-01 to R0-10 of the
fact sheet's verification list: issue authority, storage, the open-reference cap, one-time and
bound redemption, expiry, consent, withdrawal and erasure, Cal.com links, concurrency, the
lifecycle job and the 0039 downgrade guard. Every case asserts stored rows, not only HTTP
statuses. Synthetic values only; nothing calls Tally, Typeform or Cal.com.
"""

import json
import threading
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from identity_support import ALL, ANALYTICS, ATTRIBUTION, ORIGIN, count, make_identity_world
from integration_senders import CALCOM_SECRET, calcom, signed_calcom, uid
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_tally import FORM, SECRET, sign, submission

from app.config import BACKEND_ROOT
from app.models import (
    Booking,
    CollectedEvent,
    CollectionSubject,
    ContinuityHandoff,
    IngestionSource,
    IntegrationDelivery,
    StoredConsentRecord,
)
from app.security import digest
from app.services import continuity
from app.services.collection import lock_client
from app.services.lifecycle import run_lifecycle

pytestmark = pytest.mark.integration


@pytest.fixture
def ref(authenticated_world, api):
    w = authenticated_world
    config = api.config.model_copy(
        update={"integrations_tally_enabled": True, "integrations_calcom_enabled": True}
    )
    identity = make_identity_world(w, api)
    owner = api.new_client(config)
    api.login(owner, "owner_a@example.test")

    def create(kind, client_id=None, **extra):
        body = {"kind": kind, "name": f"Synthetic {kind}", "secret": extra.pop("secret")}
        body.update(extra)
        response = owner.post(
            f"/agencies/{w.a}/clients/{client_id or w.a1}/integration-sources", json=body
        )
        assert response.status_code == 201, response.text
        return response.json()["source"]

    tally = create("tally", secret=SECRET, form_id=FORM)
    other_tally = create("tally", client_id=w.a2, secret=SECRET, form_id=FORM)
    cal = create("cal_com", secret=CALCOM_SECRET)
    public = api.new_client(config)

    def issue(token=None, destination="tally", client_id=None, choices=None):
        token = (
            token or identity.browser_subject(choices or ALL, client_id or w.a1)["subject_token"]
        )
        response = identity.public_post(
            "continuity-references",
            {"subject_token": token, "destination": destination},
            client_id or w.a1,
        )
        return token, response

    def reference(token=None, destination="tally", client_id=None):
        token, response = issue(token, destination, client_id)
        assert response.status_code == 201, response.text
        return token, response.json()["reference"]

    def form(body, source=None):
        raw = json.dumps(body).encode()
        return public.post(
            (source or tally)["callback_path"],
            content=raw,
            headers={"Content-Type": "application/json", "Tally-Signature": sign(raw)},
        )

    def booking(body):
        raw, headers = signed_calcom(body)
        return public.post(cal["callback_path"], content=raw, headers=headers)

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        owner=owner,
        identity=identity,
        tally=tally,
        other_tally=other_tally,
        cal=cal,
        issue=issue,
        reference=reference,
        form=form,
        booking=booking,
    )


def _handoffs(db):
    with Session(db.migration, expire_on_commit=False) as session:
        return list(
            session.scalars(select(ContinuityHandoff).order_by(ContinuityHandoff.created_at))
        )


def _subject_id(db, token):
    with Session(db.migration) as session:
        return session.scalar(
            select(CollectionSubject.id).where(CollectionSubject.token_digest == digest(token))
        )


def _deliveries(db, source=None):
    with Session(db.migration) as session:
        query = select(IntegrationDelivery).order_by(IntegrationDelivery.received_at)
        if source is not None:
            query = query.where(IntegrationDelivery.source_id == UUID(source["id"]))
        return [(row.outcome, row.reason) for row in session.scalars(query)]


def _leads(db):
    with Session(db.migration, expire_on_commit=False) as session:
        return list(session.scalars(select(CollectedEvent)))


def test_r0_01_a_reference_is_issued_only_to_a_browser_subject_with_attribution(ref):
    db = ref.w.db
    analytics = ref.identity.browser_subject({ANALYTICS: "granted"})["subject_token"]
    server = ref.identity.server_subject(ALL)["subject_token"]
    for token in (analytics, server, "sbj_unknown_token_value"):
        _, response = ref.issue(token)
        assert response.status_code == 200 and response.json() == {"status": "unavailable"}
    token = ref.identity.browser_subject(ALL)["subject_token"]
    for destination in ("calendly", "hubspot"):
        _, response = ref.issue(token, destination)
        assert response.json() == {"status": "unavailable"}
    assert _handoffs(db) == []
    for destination in ("tally", "typeform", "cal_com"):
        _, response = ref.issue(token, destination)
        assert response.status_code == 201, response.text
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["access-control-allow-origin"] == ORIGIN
        body = response.json()
        assert body["status"] == "issued" and continuity.FORM_REFERENCE.fullmatch(body["reference"])
    rows = _handoffs(db)
    assert sorted(row.destination for row in rows) == ["cal_com", "tally", "typeform"]
    for row in rows:
        assert row.collection_subject_id == _subject_id(db, token)
        assert row.expires_at - row.created_at == timedelta(minutes=60)
        assert row.consumed_at is None and row.destination_version == 1
        stored = str(vars(row))
        assert token not in stored and "tsr_" not in stored
    # An origin that is not registered on the source is refused before anything is read.
    public = ref.api.new_client(ref.config)
    key = ref.owner.get(f"/agencies/{ref.w.a}/clients/{ref.w.a1}/ingestion-sources").json()
    refused = public.post(
        f"/collect/v1/{key[0]['public_key']}/continuity-references",
        json={"subject_token": token, "destination": "tally"},
        headers={"Origin": "https://other.example.test"},
    )
    assert refused.status_code == 403 and len(_handoffs(db)) == 3
    # A browser's preflight for the JSON request is answered for the registered origin only.
    route = f"/collect/v1/{key[0]['public_key']}/continuity-references"
    for origin, allowed in ((ORIGIN, True), ("https://other.example.test", False)):
        preflight = public.options(
            route,
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        granted = preflight.headers.get("access-control-allow-origin")
        assert (granted == origin) is allowed, (origin, preflight.status_code, granted)
        assert "access-control-allow-credentials" not in preflight.headers
    # A page cannot choose its own form reference through the Calendly handoff route.
    handoff = ref.identity.public_post(
        "continuity-handoffs",
        {"subject_token": token, "destination": "tally", "reference": "tsr_" + "A" * 43},
    )
    assert handoff.json() == {"status": "unavailable"} and len(_handoffs(db)) == 3
    # Nor through the service: a form destination's reference is only ever issued by Connect.
    with Session(db.runtime) as session, session.begin():
        now = lock_client(session, ref.w.a1)
        source = session.get(IngestionSource, UUID(key[0]["id"]))
        chosen = continuity.issue_continuity(
            session,
            source,
            subject_token=token,
            destination="tally",
            reference="tsr_" + "A" * 43,
            now=now,
        )
    assert chosen is None and len(_handoffs(db)) == 3


def test_r0_02_issue_keeps_the_newest_ten_open_references_per_destination(ref):
    db = ref.w.db
    token, first = ref.reference()
    issued = [first] + [ref.reference(token)[1] for _ in range(10)]
    subject = _subject_id(db, token)
    assert count(db, ContinuityHandoff, ContinuityHandoff.collection_subject_id == subject) == 10
    # Another destination keeps its own ten.
    ref.reference(token, "cal_com")
    assert count(db, ContinuityHandoff, ContinuityHandoff.destination == "cal_com") == 1
    # The oldest reference was removed; the newest one redeems.
    assert ref.form(submission("s-oldest", reference=issued[0])).status_code == 200
    assert ref.form(submission("s-newest", reference=issued[-1])).status_code == 200
    assert _deliveries(db) == [("applied", "reference_unknown"), ("applied", "linked")]


def test_r0_03_a_reference_redeems_once_and_only_at_its_client_and_destination(ref):
    db = ref.w.db
    token, reference = ref.reference()
    # Another client's Tally source, or a Typeform or Cal.com reference, never redeems it.
    other = ref.form(submission("s-other-client", reference=reference), source=ref.other_tally)
    assert other.status_code == 200
    assert _deliveries(db, ref.other_tally) == [("applied", "reference_unknown")]
    _, typeform = ref.reference(token, "typeform")
    assert ref.form(submission("s-typeform", reference=typeform)).status_code == 200
    assert ref.booking(calcom("BOOKING_CREATED", uid(), reference=reference)).status_code == 200
    assert _deliveries(db, ref.tally) == [("applied", "reference_unknown")]
    assert _deliveries(db, ref.cal)[-1] == ("applied", "reference_unknown")
    # The right form redeems it once; a second submission with the same reference does not.
    assert ref.form(submission("s-first", reference=reference)).status_code == 200
    assert ref.form(submission("s-second", reference=reference)).status_code == 200
    assert _deliveries(db, ref.tally)[-2:] == [("applied", "linked"), ("applied", "reference_used")]
    [lead] = _leads(db)
    assert lead.subject_id == _subject_id(db, token)
    assert lead.integration_source_id == UUID(ref.tally["id"])
    [row] = [item for item in _handoffs(db) if item.destination == "tally"]
    assert row.consumed_at is not None


def test_r0_04_an_expired_reference_and_a_lapsed_grant_never_redeem(ref):
    db = ref.w.db
    token, late = ref.reference()
    with Session(db.migration) as session, session.begin():
        session.execute(
            update(ContinuityHandoff).values(
                created_at=func.now() - timedelta(minutes=70),
                expires_at=func.now() - timedelta(minutes=10),
            )
        )
    assert ref.form(submission("s-late", reference=late)).status_code == 200
    assert _deliveries(db) == [("applied", "reference_expired")]
    # A lapsed attribution grant refuses the redemption and leaves the reference open.
    lapsed, reference = ref.reference()
    with Session(db.migration) as session, session.begin():
        session.execute(
            update(StoredConsentRecord)
            .where(
                StoredConsentRecord.subject_id == _subject_id(db, lapsed),
                StoredConsentRecord.purpose == ATTRIBUTION,
            )
            .values(expires_at=func.now() - timedelta(seconds=1))
        )
    assert ref.form(submission("s-lapsed", reference=reference)).status_code == 200
    assert _deliveries(db)[-1] == ("applied", "consent_missing")
    assert _leads(db) == []
    open_rows = [
        row for row in _handoffs(db) if row.collection_subject_id == _subject_id(db, lapsed)
    ]
    assert [row.consumed_at for row in open_rows] == [None]


def test_r0_05_withdrawal_and_erasure_delete_references(ref):
    db = ref.w.db
    token, reference = ref.reference()
    ref.identity.browser_subject({ATTRIBUTION: "withdrawn"}, token=token)
    assert count(db, ContinuityHandoff) == 0
    # A later grant restores nothing; a new reference is needed.
    ref.identity.browser_subject({ATTRIBUTION: "granted"}, token=token)
    assert ref.form(submission("s-withdrawn", reference=reference)).status_code == 200
    assert _deliveries(db) == [("applied", "reference_unknown")]
    erased, kept = ref.reference()
    response = ref.identity.public_post("erasure", {"subject_token": erased})
    assert response.status_code == 202
    assert count(db, ContinuityHandoff) == 0
    assert ref.form(submission("s-erased", reference=kept)).status_code == 200
    assert _deliveries(db)[-1] == ("applied", "reference_unknown") and _leads(db) == []
    _, response = ref.issue(erased)
    assert response.json() == {"status": "unavailable"}


def test_r0_06_a_calcom_booking_links_through_its_reference_never_a_token(ref):
    db = ref.w.db
    token, reference = ref.reference(destination="cal_com")
    first = uid()
    created = calcom("BOOKING_CREATED", first, reference=reference)
    assert ref.booking(created).status_code == 200
    moved = calcom(
        "BOOKING_RESCHEDULED",
        uid(),
        previous=first,
        reference=reference,
        created_at="2026-11-10T10:00:00.000Z",
    )
    assert ref.booking(moved).status_code == 200
    # The reschedule of a linked booking does not try the used reference again.
    assert _deliveries(db, ref.cal) == [("applied", "linked"), ("applied", None)]
    with Session(db.migration) as session:
        [booking] = [row for row in session.scalars(select(Booking)) if row.status != "merged"]
        assert booking.subject_id == _subject_id(db, token) and booking.linked_at is not None
    # Another booking with the used reference, and one with only a token, stay unlinked.
    assert ref.booking(calcom("BOOKING_CREATED", uid(), reference=reference)).status_code == 200
    other = ref.identity.browser_subject(ALL)["subject_token"]
    assert ref.booking(calcom("BOOKING_CREATED", uid(), subject_token=other)).status_code == 200
    assert _deliveries(db, ref.cal)[-2:] == [("applied", "reference_used"), ("applied", None)]
    with Session(db.migration) as session:
        linked = session.scalar(
            select(func.count()).select_from(Booking).where(Booking.subject_id.is_not(None))
        )
    assert linked == 1
    stored = json.dumps([str(vars(row)) for row in _handoffs(db)])
    assert reference not in stored and token not in stored


def test_r0_07_concurrent_redemptions_associate_at_most_once(ref):
    db = ref.w.db
    token, reference = ref.reference()
    barrier = threading.Barrier(2)
    results = []

    def redeem():
        barrier.wait(timeout=10)
        with Session(db.runtime) as session, session.begin():
            now = lock_client(session, ref.w.a1)
            outcome = continuity.redeem(session, ref.w.a1, "tally", reference, now)
            results.append(outcome.reason)

    threads = [threading.Thread(target=redeem) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results) == ["linked", "reference_used"]
    assert _subject_id(db, token) is not None


def test_r0_08_a_disabled_browser_source_stops_issue_and_redemption(ref):
    db = ref.w.db
    token, reference = ref.reference()
    sources = ref.owner.get(f"/agencies/{ref.w.a}/clients/{ref.w.a1}/ingestion-sources").json()
    browser = next(item for item in sources if item["kind"] == "browser")
    path = f"/agencies/{ref.w.a}/clients/{ref.w.a1}/ingestion-sources/{browser['id']}"
    assert ref.owner.patch(path, json={"status": "disabled"}).status_code == 200
    assert ref.form(submission("s-disabled", reference=reference)).status_code == 200
    assert _deliveries(db) == [("applied", "reference_unknown")] and _leads(db) == []
    _, response = ref.issue(token)
    assert response.status_code in {403, 404} and len(_handoffs(db)) == 1


def test_r0_09_the_lifecycle_job_deletes_ended_references(
    ref, lifecycle_engine, lifecycle_settings
):
    db = ref.w.db
    _, used = ref.reference()
    assert ref.form(submission("s-used", reference=used)).status_code == 200
    ref.reference()
    with Session(db.migration) as session:
        now = session.scalar(select(func.now()))
    # The open reference stays until an hour after it expires; the used one an hour after use.
    result = run_lifecycle(lifecycle_engine, lifecycle_settings, cutoff=now + timedelta(minutes=30))
    assert result["deleted"].get("continuity_handoffs", 0) == 0
    result = run_lifecycle(
        lifecycle_engine, lifecycle_settings, cutoff=now + timedelta(hours=1, minutes=30)
    )
    assert result["deleted"]["continuity_handoffs"] == 1
    later = now + timedelta(hours=2, minutes=30)
    result = run_lifecycle(lifecycle_engine, lifecycle_settings, cutoff=later)
    assert result["deleted"]["continuity_handoffs"] == 1
    assert count(db, ContinuityHandoff) == 0
    # The lead outlives its reference and follows the 004 event lifecycle.
    assert len(_leads(db)) == 1


def test_r0_10_the_downgrade_refuses_stored_form_references(ref):
    ref.reference()
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="form references"):
        command.downgrade(config, "0038_tally_forms")
    with Session(ref.w.db.migration) as session:
        assert session.scalar(select(func.count()).select_from(ContinuityHandoff)) == 1
