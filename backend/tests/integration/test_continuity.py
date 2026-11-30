"""Specification 021-A2 installation probes and continuity handoffs on disposable PostgreSQL.

Covers A21-01 to A21-03 and A22-01 to A22-03 of the A2 verification matrix (D-122: H-01 and
GP-03): probe isolation, authority, replay, concurrency, expiry and cleanup; continuity issue
under attribution consent, one-time redemption bound to client, destination and reference, and
removal at withdrawal, erasure and the lifecycle job. Every case asserts stored rows, not only
HTTP statuses. Synthetic values only.
"""

import threading
from datetime import timedelta
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from identity_support import ALL, ANALYTICS, ATTRIBUTION, ORIGIN, count, make_identity_world
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import BACKEND_ROOT
from app.models import (
    CollectedEvent,
    CollectionSubject,
    ContinuityHandoff,
    EventDiagnostic,
    IdentityHandoff,
    InstallationProbe,
    StoredConsentRecord,
)
from app.services import continuity
from app.services.collection import CollectionError, lock_client
from app.services.lifecycle import run_lifecycle

pytestmark = pytest.mark.integration

SECOND = "https://www.shop.example.test"
EVENT, INVITEE = "AAAABBBBCCCCDDDD", "EEEEFFFF00001111"
EMBED_URI = f"https://api.calendly.com/api/v2/scheduled_events/{EVENT}/invitees/{INVITEE}"
WEBHOOK_URI = f"https://api.calendly.com/scheduled_events/{EVENT}/invitees/{INVITEE}"


@pytest.fixture
def cw(authenticated_world, api):
    w = make_identity_world(authenticated_world, api)
    world = authenticated_world
    w.a, w.a1, w.a2, w.signed_in = world.a, world.a1, world.a2, world.signed_in
    w.base = f"/agencies/{w.a}/clients/{w.a1}"
    sources = w.owner.get(w.base + "/ingestion-sources").json()
    w.source = UUID(sources[0]["id"])
    w.public_key = sources[0]["public_key"]
    return w


def _probe(w, origin=ORIGIN, source=None, client=None, caller=None):
    base = f"/agencies/{w.a}/clients/{client or w.a1}"
    return (caller or w.owner).post(
        base + "/installation-probes",
        json={"source_id": str(source or w.source), "origin": origin},
    )


def _send(api, public_key, capability, origin=ORIGIN, version="0.7.0"):
    body = {"capability": capability}
    if version is not None:
        body["tracker_version"] = version
    return api.client.post(
        f"/collect/v1/{public_key}/installation-probe",
        json=body,
        headers={"Origin": origin},
    )


def _business_counts(db):
    return tuple(
        count(db, model)
        for model in (
            CollectionSubject,
            StoredConsentRecord,
            CollectedEvent,
            EventDiagnostic,
            IdentityHandoff,
            ContinuityHandoff,
        )
    )


def _origins(w, origins):
    response = w.owner.patch(
        f"{w.base}/ingestion-sources/{w.source}", json={"allowed_origins": origins}
    )
    assert response.status_code == 200, response.text


def test_a21_01_a_probe_is_received_once_and_writes_nothing_else(cw, api, db):
    before = _business_counts(db)
    created = _probe(cw)
    assert created.status_code == 201, created.text
    assert created.headers["cache-control"] == "no-store"
    probe, capability = created.json()["probe"], created.json()["capability"]
    assert probe["status"] == "pending" and probe["origin"] == ORIGIN
    assert continuity.CAPABILITY.match(capability)
    response = _send(api, cw.public_key, capability)
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "received"}
    # The registered origin may read the answer; nothing else was written.
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert _business_counts(db) == before
    replay = _send(api, cw.public_key, capability)
    assert replay.status_code == 409 and replay.json()["error"] == "probe_used"
    read = cw.owner.get(f"{cw.base}/installation-probes/{probe['id']}")
    assert read.status_code == 200
    assert read.json()["status"] == "received"
    assert read.json()["reported_version"] == "0.7.0"
    assert "capability" not in read.json()
    with Session(db.migration) as session:
        stored = session.get(InstallationProbe, UUID(probe["id"]))
        assert stored.capability_digest != capability and capability not in str(vars(stored))
        assert stored.outcome == "received" and stored.consumed_at is not None


def test_a21_02_probe_authority_origins_limits_and_expiry(cw, api, db):
    _origins(cw, [ORIGIN, SECOND])
    # A registered but different origin consumes the probe as a mismatch, never as received.
    created = _probe(cw).json()
    mismatch = _send(api, cw.public_key, created["capability"], origin=SECOND, version=None)
    assert mismatch.status_code == 200 and mismatch.json() == {"status": "origin_mismatch"}
    read = cw.owner.get(f"{cw.base}/installation-probes/{created['probe']['id']}").json()
    assert read["status"] == "origin_mismatch" and read["reported_version"] is None
    # An origin outside the source's list is refused before the probe is touched.
    pending = _probe(cw).json()
    refused = _send(api, cw.public_key, pending["capability"], origin="https://other.example.test")
    assert refused.status_code == 403
    probe_id = pending["probe"]["id"]
    assert cw.owner.get(f"{cw.base}/installation-probes/{probe_id}").json()["status"] == "pending"
    # A capability of client A1 is unknown through client A2's source.
    other_key = cw.owner.get(f"/agencies/{cw.a}/clients/{cw.a2}/ingestion-sources").json()[0]
    unknown = _send(api, other_key["public_key"], pending["capability"])
    assert unknown.status_code == 404 and unknown.json()["error"] == "probe_unknown"
    # Another client's source and another client's probe are not found here.
    assert _probe(cw, source=UUID(other_key["id"])).status_code == 404
    foreign = cw.owner.get(f"/agencies/{cw.a}/clients/{cw.a2}/installation-probes/{probe_id}")
    assert foreign.status_code == 404
    # An origin that is not registered on the source cannot be probed.
    assert _probe(cw, origin="https://other.example.test").status_code == 422
    # Analysts, client viewers and other agencies cannot create or read probes.
    for name in ("analyst", "viewer", "owner_b"):
        caller = cw.signed_in(name)
        assert _probe(cw, caller=caller).status_code == 403
        assert caller.get(f"{cw.base}/installation-probes/{probe_id}").status_code == 403
    # At most five open probes per source (one is open now).
    for _ in range(4):
        assert _probe(cw).status_code == 201
    limited = _probe(cw)
    assert limited.status_code == 409 and limited.json()["error"] == "probe_limit"
    # An expired probe is refused, reads as expired and no longer counts as open.
    with Session(db.migration) as session, session.begin():
        session.execute(
            update(InstallationProbe)
            .where(InstallationProbe.id == UUID(probe_id))
            .values(
                created_at=func.now() - timedelta(minutes=10),
                expires_at=func.now() - timedelta(minutes=5),
            )
        )
    expired = _send(api, cw.public_key, pending["capability"])
    assert expired.status_code == 410 and expired.json()["error"] == "probe_expired"
    assert cw.owner.get(f"{cw.base}/installation-probes/{probe_id}").json()["status"] == "expired"
    fresh = _probe(cw)
    assert fresh.status_code == 201
    # A disabled source can neither be probed nor receive a probe.
    disabled = cw.owner.patch(
        f"{cw.base}/ingestion-sources/{cw.source}", json={"status": "disabled"}
    )
    assert disabled.status_code == 200
    late = _send(api, cw.public_key, fresh.json()["capability"])
    assert late.status_code == 404 and late.json()["error"] == "source_unavailable"
    assert _probe(cw).json()["error"] == "source_unavailable"
    with Session(db.migration) as session:
        assert session.get(InstallationProbe, UUID(fresh.json()["probe"]["id"])).consumed_at is None


def test_a21_02_concurrent_receipts_consume_a_probe_once(cw, db):
    created = _probe(cw).json()
    barrier = threading.Barrier(2)
    outcomes = []

    def receive():
        with Session(db.runtime) as session, session.begin():
            source = continuity.live_source(session, "browser", source_id=cw.source)
            barrier.wait(timeout=10)
            try:
                outcomes.append(
                    continuity.receive_probe(session, source, ORIGIN, created["capability"], None)
                )
            except CollectionError as error:
                outcomes.append(error.code)

    threads = [threading.Thread(target=receive) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(outcomes) == ["probe_used", "received"]


def test_a21_03_ended_probes_are_deleted_by_the_lifecycle_job(
    cw, api, db, lifecycle_engine, lifecycle_settings
):
    used = _probe(cw).json()
    assert _send(api, cw.public_key, used["capability"]).status_code == 200
    pending = _probe(cw).json()
    with Session(db.migration) as session:
        now = session.scalar(select(func.now()))
    # Within the hour after its end a used probe stays readable.
    result = run_lifecycle(lifecycle_engine, lifecycle_settings, cutoff=now + timedelta(minutes=30))
    assert result["deleted"].get("installation_probes", 0) == 0
    # Past the grace both the used and the expired probe are deleted; nothing open remains.
    later = now + timedelta(hours=2)
    result = run_lifecycle(lifecycle_engine, lifecycle_settings, cutoff=later)
    assert result["deleted"]["installation_probes"] == 2
    for item in (used, pending):
        read = cw.owner.get(f"{cw.base}/installation-probes/{item['probe']['id']}")
        assert read.status_code == 404


def _handoff(w, token, reference=EMBED_URI, client_id=None, destination="calendly"):
    return w.public_post(
        "continuity-handoffs",
        {"subject_token": token, "destination": destination, "reference": reference},
        client_id or w.a1,
    )


def _redeem(db, client_id, reference=WEBHOOK_URI, destination="calendly"):
    with Session(db.runtime) as session, session.begin():
        now = lock_client(session, client_id)
        subject = continuity.redeem_continuity(session, client_id, destination, reference, now)
        return subject.id if subject is not None else None


def _subject_id(db, token):
    with Session(db.migration) as session:
        return session.scalar(
            select(CollectionSubject.id).where(
                CollectionSubject.token_digest == continuity.digest(token)
            )
        )


def test_a22_01_issue_needs_a_browser_subject_with_attribution(cw, db):
    analytics_only = cw.browser_subject({ANALYTICS: "granted"})["subject_token"]
    assert _handoff(cw, analytics_only).json() == {"status": "unavailable"}
    server = cw.server_subject(ALL)["subject_token"]
    assert _handoff(cw, server).json() == {"status": "unavailable"}
    assert _handoff(cw, "sbj_unknown_token_value").json() == {"status": "unavailable"}
    token = cw.browser_subject(ALL)["subject_token"]
    for malformed in (
        "https://calendly.com/someone/30min",
        "https://api.calendly.com/scheduled_events/A/invitees/B?x=1",
        "http://api.calendly.com/scheduled_events/A/invitees/B",
    ):
        assert _handoff(cw, token, malformed).json() == {"status": "unavailable"}
    assert _handoff(cw, token, destination="typeform").json() == {"status": "unavailable"}
    issued = _handoff(cw, token)
    assert issued.status_code == 201, issued.text
    assert issued.json()["status"] == "issued" and "expires_at" in issued.json()
    assert issued.headers["cache-control"] == "no-store"
    # The same reference cannot be issued twice, whatever its URI form.
    assert _handoff(cw, token, WEBHOOK_URI).json() == {"status": "unavailable"}
    rows = [row for row in count_rows(db) if row.collection_subject_id == _subject_id(db, token)]
    assert len(rows) == 1 and rows[0].destination == "calendly"
    assert rows[0].expires_at - rows[0].created_at == timedelta(minutes=5)
    assert EVENT not in rows[0].reference_digest and token not in str(vars(rows[0]))
    # A22-01: the existing ten-minute identity handoff is unchanged.
    code, _ = cw.issued_handoff(token)
    assert code.startswith("ihc_")


def count_rows(db):
    with Session(db.migration, expire_on_commit=False) as session:
        return list(session.scalars(select(ContinuityHandoff)))


def test_a22_02_redemption_is_once_and_bound_to_client_destination_and_reference(cw, db):
    token = cw.browser_subject(ALL)["subject_token"]
    assert _handoff(cw, token).status_code == 201
    subject = _subject_id(db, token)
    # Another client, another reference or a malformed one never redeem it.
    assert _redeem(db, cw.a2) is None
    assert _redeem(db, cw.a1, WEBHOOK_URI.replace(INVITEE, "EEEEFFFF00002222")) is None
    assert _redeem(db, cw.a1, "https://calendly.com/x") is None
    # The webhook's URI form (without api/v2) redeems the embed's reference, once.
    assert _redeem(db, cw.a1) == subject
    assert _redeem(db, cw.a1) is None
    # A concurrent pair of redemptions associates at most once.
    second = cw.browser_subject(ALL)["subject_token"]
    other = WEBHOOK_URI.replace(EVENT, "AAAABBBBCCCC9999")
    assert _handoff(cw, second, other).status_code == 201
    barrier = threading.Barrier(2)
    results = []

    def redeem():
        barrier.wait(timeout=10)
        results.append(_redeem(db, cw.a1, other))

    threads = [threading.Thread(target=redeem) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results, key=lambda item: item is None) == [_subject_id(db, second), None]
    # An expired handoff never redeems.
    third = cw.browser_subject(ALL)["subject_token"]
    late = WEBHOOK_URI.replace(EVENT, "AAAABBBBCCCC8888")
    assert _handoff(cw, third, late).status_code == 201
    with Session(db.migration) as session, session.begin():
        session.execute(
            update(ContinuityHandoff)
            .where(ContinuityHandoff.collection_subject_id == _subject_id(db, third))
            .values(
                created_at=func.now() - timedelta(minutes=10),
                expires_at=func.now() - timedelta(seconds=1),
            )
        )
    assert _redeem(db, cw.a1, late) is None


def test_a22_03_an_expired_attribution_grant_never_redeems(cw, db):
    # No withdrawal removes the row here: only the redemption's own consent check refuses it.
    token = cw.browser_subject(ALL)["subject_token"]
    assert _handoff(cw, token).status_code == 201
    subject = _subject_id(db, token)
    with Session(db.migration) as session, session.begin():
        session.execute(
            update(StoredConsentRecord)
            .where(
                StoredConsentRecord.subject_id == subject,
                StoredConsentRecord.purpose == ATTRIBUTION,
            )
            .values(expires_at=func.now() - timedelta(seconds=1))
        )
    assert count(db, ContinuityHandoff, ContinuityHandoff.collection_subject_id == subject) == 1
    assert _redeem(db, cw.a1) is None
    assert (
        count(
            db,
            ContinuityHandoff,
            ContinuityHandoff.collection_subject_id == subject,
            ContinuityHandoff.consumed_at.is_(None),
        )
        == 1
    )


def test_a22_03_withdrawal_erasure_source_and_lifecycle_end_a_handoff(
    cw, db, lifecycle_engine, lifecycle_settings
):
    # Withdrawing attribution removes the subject's open handoffs in the consent transaction.
    token = cw.browser_subject(ALL)["subject_token"]
    assert _handoff(cw, token).status_code == 201
    subject = _subject_id(db, token)
    cw.browser_subject({ATTRIBUTION: "withdrawn"}, token=token)
    assert count(db, ContinuityHandoff, ContinuityHandoff.collection_subject_id == subject) == 0
    assert _redeem(db, cw.a1) is None
    # A later grant restores nothing: a new handoff is needed.
    cw.browser_subject({ATTRIBUTION: "granted"}, token=token)
    assert _redeem(db, cw.a1) is None
    # Erasure by the token holder removes the handoff with the subject.
    erased = cw.browser_subject(ALL)["subject_token"]
    reference = WEBHOOK_URI.replace(EVENT, "AAAABBBBCCCC7777")
    assert _handoff(cw, erased, reference).status_code == 201
    erased_id = _subject_id(db, erased)
    response = cw.public_post("erasure", {"subject_token": erased})
    assert response.status_code == 202
    assert count(db, ContinuityHandoff, ContinuityHandoff.collection_subject_id == erased_id) == 0
    assert _redeem(db, cw.a1, reference) is None
    # A handoff of a disabled source is not redeemed.
    kept = cw.browser_subject(ALL)["subject_token"]
    held = WEBHOOK_URI.replace(EVENT, "AAAABBBBCCCC6666")
    assert _handoff(cw, kept, held).status_code == 201
    response = cw.owner.patch(
        f"{cw.base}/ingestion-sources/{cw.source}", json={"status": "disabled"}
    )
    assert response.status_code == 200
    assert _redeem(db, cw.a1, held) is None
    # The lifecycle job deletes the ended handoff one hour after its end.
    with Session(db.migration) as session:
        now = session.scalar(select(func.now()))
    result = run_lifecycle(lifecycle_engine, lifecycle_settings, cutoff=now + timedelta(hours=2))
    assert result["deleted"]["continuity_handoffs"] == 1
    assert count(db, ContinuityHandoff) == 0


def test_the_downgrade_refuses_stored_probes_and_handoffs(cw):
    assert _probe(cw).status_code == 201
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="probes or continuity handoffs"):
        command.downgrade(config, "0036_public_profiles")
