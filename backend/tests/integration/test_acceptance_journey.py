"""Spec 019-A: the two-agency acceptance journey on disposable PostgreSQL (D-136).

Acceptance criterion 1 of Spec 019 and the duplicate-delivery part of criterion 2. Agency A
(client A1) and agency B (client B1) run the same chain side by side, with different amounts:

1. a stand-in Instagram account is connected and the connector worker synchronizes its content;
2. a managed link names one synchronized content item as its content reference;
3. a visitor gives consent, is identified, follows the link's redirect and the page view carries
   the link it came through;
4. a signed Tally submission redeems the visitor's one-time continuity reference and becomes a
   trusted lead;
5. a signed Stripe charge becomes verified revenue and is associated with the person through
   the 007-C association route;
6. the attribution worker runs, then a signed partial refund of that charge arrives and the
   worker runs again;
7. the charge and the refund are delivered once more and the worker runs a third time.

Both agencies connect the same stand-in Instagram account (agency A's link names its first
media item, agency B's its third) and receive a Stripe charge, a refund, their events and a
Tally submission with the same IDs, as when two agencies serve the same business, but with
different amounts: a deduplication, a lookup or a content join that crossed agencies would drop
or mix them.

Every step goes through the product's own entry points: the connection routes and the connector
worker, the public collect API, the short-link redirect, the signed Tally and Stripe callbacks,
the association route and the attribution worker's pass. Nothing is inserted into the database
directly, and the clock is not frozen: the reports are asked for periods that hold the data.
After each worker pass the revenue, attribution and funnel reports are read; the social report
shows the content. Each agency's owner is refused the other agency's reports, and no report of
one agency holds a number or an identifier of the other. Synthetic values only; nothing calls
Instagram, Tally or Stripe.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from stripe_api import charge, event, refund, sign

from app.collection.contract import TRUST_RANK
from app.connectors.synthetic_instagram import SyntheticInstagramProvider
from app.models import (
    AttributionRun,
    CollectedEvent,
    PaymentCallbackDiagnostic,
    RevenueEvidence,
)
from app.services.attribution_store import run_pass
from app.services.connectors import process_connectors

pytestmark = pytest.mark.integration

ALL = {"analytics.first_party": "granted", "attribution": "granted", "identity_link": "granted"}
NOTICE = "c" * 64
# The same public campaign code and the same buyer email in both agencies, on purpose: a report
# that grouped across agencies would merge them.
CAMPAIGN = "launch-2026"
EMAIL = "buyer@example.test"
FORM = "Fm019a"
PROVIDER = "synthetic_instagram"
ACCOUNT = "ig-019a-shared"
# The same Stripe objects and Tally submission IDs in both agencies (see the module docstring).
CHARGE, REFUND = 1901, 1902
SUBMISSION = "s019a"


@dataclass(frozen=True)
class Plan:
    label: str
    owner: str
    shop: str
    media: int
    captured: int
    refunded: int
    stripe_secret: str
    stripe_key: str
    tally_secret: str

    @property
    def net(self) -> int:
        return self.captured - self.refunded


PLANS = (
    Plan(
        "A",
        "owner_a",
        "https://shop-a.example.test",
        1,
        12_500,
        2_500,
        "whsec_synthetic-signing-019a",
        "rk_live_" + "A" * 16,
        "synthetic-tally-signing-019a",
    ),
    Plan(
        "B",
        "owner_b",
        "https://shop-b.example.test",
        3,
        34_000,
        4_000,
        "whsec_synthetic-signing-019b",
        "rk_live_" + "B" * 16,
        "synthetic-tally-signing-019b",
    ),
)


def decimal(minor: int) -> str:
    return f"{minor // 100}.{minor % 100:02d}"


def share(value: dict) -> Fraction:
    """An exact share of the reports, compared by value, never by its decimal text."""
    return Fraction(value["numerator"], value["denominator"])


def tally_signature(raw: bytes, secret: str) -> str:
    return base64.b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest()).decode()


@pytest.fixture
def journey(authenticated_world, api, tmp_path):
    w = authenticated_world
    state = tmp_path / "synthetic-provider.sqlite3"
    config = api.config.model_copy(
        update={
            "connector_synthetic_state": state,
            "payments_stripe_enabled": True,
            "integrations_tally_enabled": True,
        }
    )
    instagram = SyntheticInstagramProvider(
        state.with_name(state.stem + "-instagram" + state.suffix)
    )
    public = api.new_client(config)

    def signed_in(name):
        client = api.new_client(config)
        api.login(client, f"{name}@example.test")
        return client

    def clock() -> datetime:
        """The database's clock: event times follow it, so the order of the steps never
        depends on the difference between this machine's clock and the database's."""
        with Session(w.db.migration) as session:
            return session.scalar(select(func.clock_timestamp()))

    def connector_pass():
        return process_connectors(
            w.db.runtime, config, {PROVIDER: instagram}, limit=10, schedule=False
        )

    def attribution_pass():
        return run_pass(w.db.runtime)

    return SimpleNamespace(
        w=w,
        api=api,
        config=config,
        instagram=instagram,
        public=public,
        signed_in=signed_in,
        clock=clock,
        # The UTC date on which the journey starts.
        day=clock().astimezone(UTC).date(),
        connector_pass=connector_pass,
        attribution_pass=attribution_pass,
    )


def _created(response, status=201):
    assert response.status_code == status, response.text
    return response.json()


def _open(j, plan: Plan, agency: UUID, client: UUID) -> SimpleNamespace:
    """The agency's workspace for the chain: its owner, an ingest key, a website source, the
    stand-in Instagram connection, the campaign, content reference and managed link, the Tally
    source and the Stripe source, all made through the API."""
    owner = j.signed_in(plan.owner)
    base = f"/agencies/{agency}/clients/{client}"
    issued = _created(
        owner.post(
            f"/agencies/{agency}/service-credentials",
            json={"name": "Shop server", "kind": "ingest", "clients": [{"client_id": str(client)}]},
        )
    )
    ingest = j.api.new_client(j.config)
    ingest.headers["Authorization"] = "Bearer " + issued["key"]
    website = _created(
        owner.post(
            base + "/ingestion-sources",
            json={
                "kind": "browser",
                "name": "Shop",
                "allowed_origins": [plan.shop],
                "notice_sha256": NOTICE,
            },
        )
    )["source"]
    # The stand-in Instagram account, connected through the consent page and the callback.
    started = _created(owner.post(base + "/connections", json={"provider": PROVIDER}), 200)
    url = started["authorization_url"]
    code = j.instagram.approve(url, ACCOUNT, "Synthetic Studio", "business")
    callback = owner.get(
        "/connectors/oauth/callback",
        params={"code": code, "state": parse_qs(urlsplit(url).query)["state"][0]},
        follow_redirects=False,
    )
    assert callback.status_code == 303, callback.text
    result = {k: v[0] for k, v in parse_qs(urlsplit(callback.headers["location"]).query).items()}
    assert result["result"] == "connected", result
    tally = _created(
        owner.post(
            base + "/integration-sources",
            json={
                "kind": "tally",
                "name": "Lead form",
                "secret": plan.tally_secret,
                "form_id": FORM,
            },
        )
    )["source"]
    stripe = _created(
        owner.post(
            base + "/payment-sources/stripe",
            json={
                "name": "Stripe shop",
                "webhook_secret": plan.stripe_secret,
                "restricted_key": plan.stripe_key,
            },
        )
    )
    return SimpleNamespace(
        plan=plan,
        agency=agency,
        client=client,
        owner=owner,
        base=base,
        ingest=ingest,
        public_key=website["public_key"],
        website=website,
        connection=UUID(result["connection_id"]),
        tally=tally,
        stripe=stripe,
    )


def _content(j, t) -> None:
    """The synchronized content item the link names, read through the records route; then the
    campaign, the content reference and the managed link."""
    records = t.owner.get(f"{t.base}/connections/{t.connection}/records?stream=media")
    assert records.status_code == 200, records.text
    wanted = f"{ACCOUNT}-media-{t.plan.media}"
    [item] = [row for row in records.json()["records"] if row["provider_object_id"] == wanted]
    t.media = item
    _created(
        t.owner.post(
            t.base + "/link-destination-origins", json={"origin": t.plan.shop, "query_names": []}
        )
    )
    t.campaign = _created(
        t.owner.post(
            t.base + "/link-campaigns",
            json={"public_code": CAMPAIGN, "label": f"Launch {t.plan.label}"},
        )
    )["id"]
    t.content = _created(
        t.owner.post(
            t.base + "/link-content-references",
            json={"external_code": wanted, "platform_label": "Instagram"},
        )
    )["id"]
    t.link = _created(
        t.owner.post(
            t.base + "/managed-links",
            json={
                "slug": f"launch-{t.plan.label.lower()}-{secrets.token_hex(3)}",
                "destination": f"{t.plan.shop}/offer",
                "campaign_id": t.campaign,
                "content_reference_id": t.content,
            },
        )
    )


def _collect(j, t, path, body, status):
    response = j.public.post(
        f"/collect/v1/{t.public_key}/{path}",
        content=json.dumps(body),
        headers={"Content-Type": "application/json", "Origin": t.plan.shop},
    )
    assert response.status_code == status, response.text
    return response.json() if response.content else {}


def _visitor(j, t) -> None:
    """Consent, identification, the visit through the link's redirect, and the one-time
    reference the page puts in the form's hidden field."""
    t.token = _collect(j, t, "consent", {"choices": ALL}, 200)["subject_token"]
    challenge = secrets.token_urlsafe(24)
    handoff = _collect(
        j, t, "identity-handoff", {"subject_token": t.token, "challenge": challenge}, 201
    )
    t.assertion = uuid4()
    identified = t.ingest.post(
        t.base + "/identity-assertions",
        json={
            "assertion_id": str(t.assertion),
            "identifiers": [
                {
                    "kind": "email",
                    "value": EMAIL,
                    "method": "email_code",
                    "verified_at": (j.clock() - timedelta(seconds=5)).isoformat(),
                }
            ],
            "handoff": handoff["code"],
            "challenge": challenge,
        },
    )
    assert identified.status_code == 201, identified.text
    # The visitor follows the short link; the landing page reports the link it came through.
    redirect = j.public.get(f"/r/{t.link['slug']}", follow_redirects=False)
    assert redirect.status_code == 302, redirect.text
    landing = redirect.headers["location"]
    assert landing == t.link["target_url"]
    [link_id] = parse_qs(urlsplit(landing).query)["ts_link"]
    assert link_id == t.link["id"]
    t.page_view = uuid4()
    _collect(
        j,
        t,
        "events",
        {
            "schema_version": 1,
            "event_id": str(t.page_view),
            "event_type": "page_view",
            "occurred_at": j.clock().isoformat(),
            "subject_token": t.token,
            "payload": {"url": landing},
            "link_id": link_id,
        },
        202,
    )
    issued = _collect(
        j, t, "continuity-references", {"subject_token": t.token, "destination": "tally"}, 201
    )
    t.reference = issued["reference"]


def _submit(j, t, submission_id: str) -> int:
    """The visitor submits the Tally form; Tally signs the delivery with the form's secret."""
    moment = j.clock().isoformat()
    body = {
        "eventId": f"evt-{submission_id}",
        "eventType": "FORM_RESPONSE",
        "createdAt": moment,
        "data": {
            "responseId": submission_id,
            "submissionId": submission_id,
            "respondentId": f"r{submission_id}",
            "formId": FORM,
            "formName": "Synthetic lead form",
            "createdAt": moment,
            "fields": [
                {"key": "q1", "label": "Email", "type": "INPUT_EMAIL", "value": EMAIL},
                {"key": "q2", "label": "ts_ref", "type": "HIDDEN_FIELDS", "value": t.reference},
            ],
        },
    }
    raw = json.dumps(body).encode()
    response = j.public.post(
        t.tally["callback_path"],
        content=raw,
        headers={
            "Content-Type": "application/json",
            "Tally-Signature": tally_signature(raw, t.plan.tally_secret),
        },
    )
    return response.status_code


def _stripe(j, t, body: dict) -> int:
    raw = json.dumps(body).encode()
    response = j.public.post(
        t.stripe["callback_path"],
        content=raw,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": sign(raw, t.plan.stripe_secret),
        },
    )
    return response.status_code


def _after(j, moment: datetime) -> int:
    """A whole second of the database's clock strictly after the given moment."""
    while True:
        now = j.clock()
        if int(now.timestamp()) > moment.timestamp():
            return int(now.timestamp())
        time.sleep(0.25)


def _charge_event(j, t) -> dict:
    created = _after(j, t.lead_at)
    item = charge(CHARGE, amount=t.plan.captured, currency="usd", created=created)
    return event("charge.succeeded", item, number=CHARGE)


def _refund_event(j, t) -> dict:
    created = _after(j, datetime.fromtimestamp(t.charge_created, UTC))
    item = refund(REFUND, CHARGE, amount=t.plan.refunded, currency="usd", created=created)
    return event("refund.created", item, number=REFUND)


def _associate(j, t):
    response = t.ingest.post(
        t.base + "/revenue/identity-associations",
        json={
            "request_id": str(uuid4()),
            "source_account_id": "stripe",
            "sale_operation_id": f"ch_{CHARGE:024d}",
            "assertion_id": str(t.assertion),
            "expected_revision": None,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _report(t, family, client=None, **params):
    response = (client or t.owner).get(f"{t.base}/reports/{family}", params=params)
    return response


def _today_span(j) -> dict[str, str]:
    """The journey's UTC date and the next one (the end is exclusive), so a run that crosses
    midnight still holds every step."""
    return {"start": j.day.isoformat(), "end": (j.day + timedelta(days=2)).isoformat()}


def _revenue(j, t) -> dict:
    response = _report(t, "revenue", **_today_span(j))
    assert response.status_code == 200, response.text
    body = response.json()
    [total] = [
        item
        for item in body["totals"]
        if item["block"] == "verified" and item["period"] == "current"
    ]
    return {"body": body, "total": total}


def _attribution(j, t, group_by="campaign", **extra) -> dict:
    response = _report(t, "attribution", group_by=group_by, **_today_span(j), **extra)
    assert response.status_code == 200, response.text
    return response.json()


def _funnel(j, t, group_by="campaign") -> dict:
    response = _report(t, "funnel", group_by=group_by, **_today_span(j))
    assert response.status_code == 200, response.text
    return response.json()


def _evidence(j, t) -> list[tuple[str, str, int]]:
    with Session(j.w.db.migration) as session:
        return [
            (row.kind, row.operation_id, row.amount_minor)
            for row in session.scalars(
                select(RevenueEvidence)
                .where(RevenueEvidence.client_id == t.client)
                .order_by(RevenueEvidence.sequence)
            )
        ]


def _diagnostics(j, t) -> list[tuple[str, str | None]]:
    with Session(j.w.db.migration) as session:
        return [
            (row.outcome, row.reason)
            for row in session.scalars(
                select(PaymentCallbackDiagnostic)
                .where(PaymentCallbackDiagnostic.client_id == t.client)
                .order_by(PaymentCallbackDiagnostic.received_at)
            )
        ]


def _runs(j, t) -> int:
    with Session(j.w.db.migration) as session:
        return session.scalar(
            select(func.count())
            .select_from(AttributionRun)
            .where(AttributionRun.client_id == t.client)
        )


def _leads(j, t) -> list[CollectedEvent]:
    with Session(j.w.db.migration, expire_on_commit=False) as session:
        return list(
            session.scalars(
                select(CollectedEvent).where(
                    CollectedEvent.client_id == t.client,
                    CollectedEvent.event_type == "lead_signal",
                )
            )
        )


def _subject_of(j, event_id: UUID) -> UUID:
    with Session(j.w.db.migration) as session:
        return session.scalar(
            select(CollectedEvent.subject_id).where(CollectedEvent.event_id == event_id)
        )


def _leaves(value):
    """Every scalar of a parsed answer, at any depth."""
    if isinstance(value, dict):
        for item in value.values():
            yield from _leaves(item)
    elif isinstance(value, list):
        for item in value:
            yield from _leaves(item)
    else:
        yield value


def test_019a_two_agencies_run_the_whole_chain_and_count_each_sale_once(journey):
    j, w = journey, journey.w
    a = _open(j, PLANS[0], w.a, w.a1)
    b = _open(j, PLANS[1], w.b, w.b1)
    agencies = (a, b)

    # 1. The connector worker reads both stand-in accounts; each agency sees only its own.
    synced = j.connector_pass()
    assert synced["sync"] == {"succeeded": 6}, synced
    for t in agencies:
        _content(j, t)
    assert a.media["provider_object_id"] != b.media["provider_object_id"]
    assert a.connection != b.connection

    # 2-4. Consent, identification, the visit through the link and the reference, then the
    # signed form submission, in both agencies side by side.
    for t in agencies:
        _visitor(j, t)
    for t in agencies:
        t.lead_at = j.clock()
        assert _submit(j, t, SUBMISSION) == 200
    for t in agencies:
        [lead] = _leads(j, t)
        assert lead.integration_source_id == UUID(t.tally["id"])
        assert (lead.channel, lead.trust_rank) == ("webhook", TRUST_RANK["webhook"])
        assert lead.trust_rank > TRUST_RANK["browser"]
        assert lead.subject_id == _subject_of(j, t.page_view)

    # 5. The signed charge is verified revenue, associated with the person through the route.
    for t in agencies:
        t.charge_body = _charge_event(j, t)
        t.charge_created = t.charge_body["data"]["object"]["created"]
        assert _stripe(j, t, t.charge_body) == 200
        _associate(j, t)

    # 6a. The attribution worker credits the sale and the lead to the campaign.
    first = j.attribution_pass()
    assert first.get("unavailable", 0) == 0, first
    for t in agencies:
        revenue = _revenue(j, t)["total"]
        assert revenue["captured"]["minor"] == t.plan.captured, revenue
        assert revenue["net"]["minor"] == t.plan.captured, revenue
        credit = _attribution(j, t)
        [row] = [item for item in credit["rows"] if item["group_ref"] == CAMPAIGN]
        [sale] = row["sales"]["items"]
        assert (sale["currency"], sale["credited_revenue"]["minor"]) == ("USD", t.plan.captured)
        assert share(row["leads"]["credited_leads"]) == 1

    # 6b. The signed partial refund of that charge, then the worker again: net once.
    for t in agencies:
        t.refund_body = _refund_event(j, t)
        assert _stripe(j, t, t.refund_body) == 200
    j.attribution_pass()
    expected = {}
    for t in agencies:
        expected[t.plan.label] = _settled(j, t)

    # 7. The charge and the refund once more, and the worker a third time: nothing changes.
    runs = {t.plan.label: _runs(j, t) for t in agencies}
    stored = {t.plan.label: _evidence(j, t) for t in agencies}
    for t in agencies:
        assert _stripe(j, t, t.charge_body) == 200
        assert _stripe(j, t, t.refund_body) == 200
    j.attribution_pass()
    for t in agencies:
        assert _evidence(j, t) == stored[t.plan.label]
        assert _runs(j, t) == runs[t.plan.label]
        assert _settled(j, t) == expected[t.plan.label]
        assert _diagnostics(j, t) == [
            ("stored", None),
            ("stored", None),
            ("duplicate", None),
            ("duplicate", None),
        ]

    # The other agency's owner is refused every report of this client, and nothing of one
    # agency appears in the other's answers.
    for t, other in ((a, b), (b, a)):
        span = _today_span(j)
        for family, params in (
            ("revenue", span),
            ("attribution", span),
            ("funnel", span),
            (
                "social",
                {"connection_id": str(t.connection), "view": "content_cohort", **_social_span()},
            ),
            # The client has no advertising account: the refusal comes before any lookup.
            ("spend", {"connection_id": str(t.connection), **span}),
            ("roas", {"connection_id": str(t.connection), **span}),
        ):
            refused = _report(t, family, client=other.owner, **params)
            assert (refused.status_code, refused.json()) == (403, {"error": "access_denied"})
        _no_trace(j, t, other)


def _social_span() -> dict[str, str]:
    # The stand-in account's media are published from 2026-11-01 00:00 UTC back, one a day;
    # Instagram reports use the UTC day and the end date is exclusive.
    return {"start": "2026-10-28", "end": "2026-11-02"}


def _settled(j, t) -> dict:
    """The settled state of one agency: net once in the revenue, attribution and funnel
    reports, credit reconciled with the ledger, the content credited and shown."""
    plan = t.plan
    revenue = _revenue(j, t)
    total = revenue["total"]
    assert (total["currency"], total["captured"]["minor"]) == ("USD", plan.captured), total
    assert total["refunded"]["minor"] == plan.refunded, total
    assert total["net"]["minor"] == plan.net and total["net"]["decimal"] == decimal(plan.net)
    credit = _attribution(j, t)
    assert credit["attribution"]["state"] == "caught_up", credit["attribution"]
    [row] = [item for item in credit["rows"] if item["group_ref"] == CAMPAIGN]
    assert row["recipient"] == "campaign" and row["registered"] is True
    [sale] = row["sales"]["items"]
    assert (sale["credited_revenue"]["minor"], sale["conversions"]) == (plan.net, 1)
    assert (share(row["leads"]["credited_leads"]), row["leads"]["conversions"]) == (1, 1)
    [reconciled] = credit["reconciliation"]["items"]
    assert reconciled["state"] == "reconciled", reconciled
    assert reconciled["ledger_net"]["minor"] == plan.net
    # Every model gives the single touch the whole net.
    models = _attribution(j, t, view="models")
    assert len(models["model_totals"]) == len(models["model_versions"]) == 3, models[
        "model_versions"
    ]
    for item in models["model_totals"]:
        [model_sale] = [
            entry
            for entry in item["sales"]["items"]
            if (entry["period"], entry["recipient"]) == ("current", "all")
        ]
        assert (model_sale["credited_revenue"]["minor"], model_sale["conversions"]) == (
            plan.net,
            1,
        ), item
    # By content: the content reference names the synchronized item of this agency's account.
    by_content = _attribution(j, t, group_by="content")
    [content] = [
        item for item in by_content["rows"] if item["group_ref"] == t.media["provider_object_id"]
    ]
    assert content["content_items"] == [
        {
            "connection_id": str(t.connection),
            "provider": PROVIDER,
            "stream": "media",
            "content_id": t.media["provider_object_id"],
        }
    ]
    [content_sale] = content["sales"]["items"]
    assert (content_sale["credited_revenue"]["minor"], content_sale["conversions"]) == (plan.net, 1)
    assert (share(content["leads"]["credited_leads"]), content["leads"]["conversions"]) == (1, 1)
    # The funnel by content: the same item had the visit, the lead and the customer.
    [content_step] = [
        item
        for item in _funnel(j, t, group_by="content")["rows"]
        if item["group_ref"] == t.media["provider_object_id"]
    ]
    assert content_step["content_items"] == content["content_items"]
    assert content_step["visits"] == {"state": "available", "count": 1}
    assert content_step["leads"]["conversions"] == 1
    [content_customer] = content_step["sales"]["items"]
    assert content_customer["credited_revenue"]["minor"] == plan.net
    # The funnel: one visit, one lead and one customer, through this campaign.
    funnel = _funnel(j, t)
    [step] = [item for item in funnel["rows"] if item["group_ref"] == CAMPAIGN]
    assert step["visits"] == {"state": "available", "count": 1}
    assert step["leads"]["conversions"] == 1
    [funnel_sale] = step["sales"]["items"]
    assert funnel_sale["credited_revenue"]["minor"] == plan.net
    [totals] = [item for item in funnel["totals"] if item["period"] == "current"]
    assert (totals["page_views"], totals["link_page_views"]) == (1, 1), totals
    assert totals["leads"]["lead_conversions"] == 1
    [customers] = totals["sales"]["items"]
    assert (customers["sale_conversions"], customers["associated"]) == (1, 1), customers
    assert customers["ledger_net"]["minor"] == plan.net
    # The social data of the content beside it.
    social = _report(
        t, "social", connection_id=str(t.connection), view="content_cohort", **_social_span()
    )
    assert social.status_code == 200, social.text
    shown = [
        row
        for row in social.json()["rows"]
        if row.get("content_id") == t.media["provider_object_id"]
    ]
    # Every figure the connector worker stored for the item is in the report, with its value.
    observed = {
        name: item["value"]
        for name, item in t.media["metrics"].items()
        if item["state"] == "observed"
    }
    available = {row["metric"]: row["value"] for row in shown if row["availability"] == "available"}
    assert observed and available == observed, (observed, shown)
    return {
        "revenue": total,
        "credit": sale,
        "content": content_sale,
        "funnel": customers,
        "social": sorted((row["metric"], row["value"]) for row in shown),
    }


def _no_trace(j, t, other) -> None:
    """No number or identifier of the other agency appears in this agency's answers."""
    span = _today_span(j)
    answers = [
        _report(t, "revenue", **span).json(),
        _attribution(j, t),
        _attribution(j, t, group_by="content"),
        _attribution(j, t, view="models"),
        _funnel(j, t),
        _funnel(j, t, group_by="content"),
        _report(
            t, "social", connection_id=str(t.connection), view="content_cohort", **_social_span()
        ).json(),
    ]
    leaves = {item for answer in answers for item in _leaves(answer)}
    plan = other.plan
    foreign_numbers = {plan.captured, plan.refunded, plan.net}
    foreign_texts = {
        decimal(plan.captured),
        decimal(plan.refunded),
        decimal(plan.net),
        str(other.client),
        str(other.agency),
        str(other.connection),
        other.link["id"],
        other.campaign,
        other.content,
        other.tally["id"],
        other.stripe["id"],
    }
    numbers = {item for item in leaves if isinstance(item, int) and not isinstance(item, bool)}
    texts = {item for item in leaves if isinstance(item, str)}
    # The answers do hold this agency's own figures and identifiers, so the search below would
    # find the other agency's if they were there.
    own = t.plan
    assert {own.captured, own.refunded, own.net} <= numbers, numbers
    assert {
        decimal(own.net),
        str(t.client),
        str(t.connection),
        t.media["provider_object_id"],
    } <= texts
    assert not numbers & foreign_numbers, numbers & foreign_numbers
    assert not texts & foreign_texts, texts & foreign_texts
