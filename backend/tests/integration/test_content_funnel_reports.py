"""021-A7 content funnel and tracking health on disposable PostgreSQL (D-122 GP-05, WA-11).

The contract is specs/021-growth-backlog/contract-021-a7-content-funnel.md (revision 2). The
cases are:
- the finance regression first (R016B-02);
- the acceptance case: a USD sale of two contents through the signed Stripe callback, delivered
  twice, and its refund;
- the distinct states;
- the health checks and their readers;
- the parity with the funnel by content, with the refusals;
- pages, the release check and the CSV.

Synthetic visitors, records, keys and payments only. No evidence is inserted directly in the
acceptance case.
"""

import json
import time
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from types import SimpleNamespace
from uuid import UUID

import pytest
from attribution_support import EGP, USD, make_attribution_world
from credit_support import (
    campaign,
    content,
    fraction,
    get,
    managed_link,
    parse_csv,
    span,
    tagged,
    today,
    visit,
)
from identity_support import make_identity_world
from integration_senders import booking_event, signed_contract
from report_support import connection, grant, key_client, records, run, service_key
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from stripe_api import KEY, SECRET, charge, event, refund
from stripe_api import sign as stripe_sign
from test_tally import FORM, submission
from test_tally import SECRET as TALLY_SECRET
from test_tally import sign as tally_sign

from app.models import AgencyMembership, ClientGrant
from app.services import content_funnel_reports, reporting

pytestmark = pytest.mark.integration

FAMILY = "content-funnel"
LIKES = {"post-1": 11, "post-2": 12, "post-a": 21, "post-b": 22}


@pytest.fixture
def aw(authenticated_world, api):
    return make_attribution_world(make_identity_world(authenticated_world, api))


def instagram(w, posts, *, client=None, fresh=True) -> UUID:
    """A stand-in Instagram connection whose media records name the posts."""
    connection_id = connection(w, client or w.a1, "synthetic_instagram")
    moment = datetime.now(UTC) - timedelta(days=4)
    records(
        w,
        connection_id,
        [
            {
                "stream": "media",
                "object_id": post,
                "observed_at": moment + timedelta(hours=index),
                "metrics": {"likes": LIKES.get(post, 5), "comments": 2, "reach": 300},
                "product_type": "FEED",
            }
            for index, post in enumerate(posts)
        ],
    )
    finished = datetime.now(UTC) - (timedelta(hours=1) if fresh else timedelta(days=3))
    for stream in ("media", "stories"):
        run(w, connection_id, stream, finished=finished)
    return connection_id


def issued_reference(aw) -> str:
    """A consenting browser subject's one-time form reference, issued by the tracker's route."""
    token = aw.idw.browser_subject()["subject_token"]
    response = aw.idw.public_post(
        "continuity-references", {"subject_token": token, "destination": "tally"}
    )
    assert response.status_code in {200, 201}, response.text
    return response.json()["reference"]


def report(reader, w, **params):
    response = get(reader, w, FAMILY, **{**span(today()), "page_size": 500, **params})
    assert response.status_code == 200, response.text
    return response.json()


def lines(response, *row_types) -> list[dict[str, str]]:
    return [row for row in parse_csv(response) if row["row_type"] in row_types]


def minor(value) -> int:
    return int(value["minor"])


def money_in(value) -> list:
    """Every object of an answer that carries an amount or a currency. Generated IDs are never
    searched for digits: a UUID or a revision can hold any short number."""
    if isinstance(value, dict):
        own = [value] if value.get("currency") is not None or "minor" in value else []
        return own + [found for item in value.values() for found in money_in(item)]
    if isinstance(value, list):
        return [found for item in value for found in money_in(item)]
    return []


def money_lines(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [row for row in rows if row["currency"] or row["value_minor"]]


# --- 1. finance:read hides every trace of a sale (R016B-02) -----------------------------------


def test_a7_01_a_sale_the_reader_may_not_see_shapes_nothing(aw, monkeypatch):
    w, owner = aw.w, aw.idw.owner
    spring = campaign(owner, w, "spring")
    first, _ = content(owner, w, "post-1"), content(owner, w, "post-2")
    instagram(w, ["post-1"])
    second_account = instagram(w, ["post-2"])
    link = managed_link(owner, w, "spring-post-1", campaign_id=spring, content_id=first)
    asker = aw.person("asker@example.test")
    visit(aw, asker.token, link)
    aw.lead(asker.token)
    buyer = aw.person("buyer@example.test")
    tagged(aw, buyer.token, campaign="spring", content="post-2")
    aw.settle()
    analyst = w.signed_in("analyst")

    def seen() -> tuple[dict, list]:
        body = report(analyst, w)
        csv = get(analyst, w, FAMILY, format="csv", **span(today()))
        assert csv.status_code == 200, csv.text
        kept = {
            key: body[key]
            for key in ("rows", "totals", "revenue", "stages", "freshness", "finance", "values")
        }
        kept["total_rows"] = body["page"]["total_rows"]
        kept["health"] = body["health"]
        return kept, lines(csv, "value", "total")

    before, before_csv = seen()
    assert [row["group_ref"] for row in before["rows"]] == ["post-1"]
    # The other world: the same, plus a sale credited to the second content.
    aw.sale("S2", 7_000)
    aw.associate(buyer.assertion, "S2")
    aw.settle()
    after, after_csv = seen()
    assert after == before
    assert after_csv == before_csv
    assert money_in(after) == [] and money_lines(after_csv) == []
    # Whoever may see sale values sees the second content, its item and its connection.
    full = report(owner, w)
    rows = {row["group_ref"]: row for row in full["rows"]}
    assert minor(rows["post-2"]["sales"]["items"][0]["credited_revenue"]) == 7_000
    assert [item["content_id"] for item in rows["post-2"]["content_items"]] == ["post-2"]
    named = {item["connection_id"] for item in full["freshness"]["connections"]}
    assert str(second_account) in named
    assert str(second_account) not in {
        item["connection_id"] for item in after["freshness"]["connections"]
    }
    # At the pointer bound, the hidden content does not count against the reader.
    monkeypatch.setattr(content_funnel_reports, "MAX_POINTERS", 1)
    assert get(analyst, w, FAMILY, **span(today())).status_code == 200
    bounded = get(owner, w, FAMILY, **span(today()))
    assert (bounded.status_code, bounded.json()) == (422, {"error": "report_too_large"})


# --- 2. acceptance: two contents share a Stripe sale, refunded in part --------------------------


def stripe_lab(aw, api):
    w = aw.w
    config = api.config.model_copy(update={"payments_stripe_enabled": True})
    browser = api.new_client(config)
    api.login(browser, "owner_a@example.test")
    created = browser.post(
        f"/agencies/{w.a}/clients/{w.a1}/payment-sources/stripe",
        json={"name": "Stripe shop", "webhook_secret": SECRET, "restricted_key": KEY},
    )
    assert created.status_code == 201, created.text
    public = api.new_client(config)

    def deliver(body) -> int:
        raw = json.dumps(body).encode()
        return public.post(
            created.json()["callback_path"],
            content=raw,
            headers={"Content-Type": "application/json", "Stripe-Signature": stripe_sign(raw)},
        ).status_code

    def after(moment: datetime) -> int:
        """A whole second of the database's clock strictly after the moment."""
        while True:
            with Session(w.db.migration) as session:
                now = session.scalar(select(func.clock_timestamp()))
            if int(now.timestamp()) > moment.timestamp():
                return int(now.timestamp())
            time.sleep(0.25)

    return SimpleNamespace(deliver=deliver, after=after)


def test_a7_02_two_contents_share_a_stripe_sale_and_reconcile_after_the_refund(aw, api):
    w, owner = aw.w, aw.idw.owner
    pay = stripe_lab(aw, api)
    spring = campaign(owner, w, "spring")
    links = {
        post: managed_link(
            owner, w, f"spring-{post}", campaign_id=spring, content_id=content(owner, w, post)
        )
        for post in ("post-a", "post-b")
    }
    account = instagram(w, ["post-a", "post-b"])
    buyer = aw.person("buyer@example.test")
    visit(aw, buyer.token, links["post-a"])
    visit(aw, buyer.token, links["post-b"])
    with Session(w.db.migration) as session:
        touched = session.scalar(select(func.clock_timestamp()))
    paid = pay.after(touched)
    sale = event(
        "charge.succeeded", charge(7, amount=10_000, currency="usd", created=paid), number=7
    )
    assert [pay.deliver(sale), pay.deliver(sale)] == [200, 200]
    aw.associate(buyer.assertion, f"ch_{7:024d}", account="stripe")
    aw.settle()
    before = report(owner, w)
    [item] = before["revenue"]["items"]
    assert (item["currency"], minor(item["ledger_net"]), minor(item["content_credit"])) == (
        "USD",
        10_000,
        10_000,
    )
    returned = pay.after(datetime.fromtimestamp(paid, UTC))
    partial = event(
        "refund.created",
        refund(8, 7, amount=2_000, currency="usd", created=returned),
        number=8,
    )
    assert [pay.deliver(partial), pay.deliver(partial)] == [200, 200]
    aw.settle()
    body = report(owner, w)
    rows = {row["group_ref"]: row for row in body["rows"]}
    assert set(rows) == {"post-a", "post-b"}
    credited = {}
    for post, row in rows.items():
        [sale_item] = row["sales"]["items"]
        credited[post] = (sale_item["currency"], minor(sale_item["credited_revenue"]))
        assert fraction(sale_item["credited_sales"]) == Fraction(1, 2)
        assert row["visits"] == {"state": "available", "count": 1}
        [shown] = row["content_items"]
        assert (shown["connection_id"], shown["content_id"]) == (str(account), post)
        assert (shown["stream"], shown["day_zone"], shown["product_type"]) == (
            "media",
            "UTC",
            "FEED",
        )
        likes = {cell["metric"]: cell for cell in shown["measures"]}["likes"]
        assert (likes["value"], likes["availability"]) == (LIKES[post], "available")
    assert credited == {"post-a": ("USD", 4_000), "post-b": ("USD", 4_000)}
    [item] = body["revenue"]["items"]
    assert {key: minor(item[key]) for key in ("captured", "refunded", "ledger_net")} == {
        "captured": 10_000,
        "refunded": 2_000,
        "ledger_net": 8_000,
    }
    assert {
        key: minor(item[key]) for key in ("content_credit", "unassigned_credit", "unreconciled")
    } == {"content_credit": 8_000, "unassigned_credit": 0, "unreconciled": 0}
    assert (item["state"], item["reason"]) == ("reconciled", None)
    [total] = body["totals"][0]["sales"]["items"]
    assert (total["currency"], minor(total["ledger_net"])) == ("USD", 8_000)
    assert minor(total["credited_revenue"]) == 8_000
    assert body["freshness"]["ledger"]["state"] == "available"
    assert body["freshness"]["ledger"]["updated_at"] is not None


# --- 3. distinct states ------------------------------------------------------------------------


def test_a7_03_missing_unsupported_unavailable_and_unassigned_are_distinct(aw, api):
    w, owner = aw.w, aw.idw.owner
    spring = campaign(owner, w, "spring")
    link = managed_link(
        owner, w, "spring-post-1", campaign_id=spring, content_id=content(owner, w, "post-1")
    )
    # A YouTube video listed without its totals record yet.
    youtube = connection(w, w.a1, "synthetic_youtube", day_zone="America/Los_Angeles")
    published = datetime(2026, 11, 2, 7, 30, tzinfo=UTC)
    records(
        w,
        youtube,
        [
            {
                "stream": "videos",
                "object_id": "vid-9",
                "observed_at": published,
                "attributes": {"published_at": published.isoformat()},
            }
        ],
    )
    buyer = aw.person("buyer@example.test")
    visit(aw, buyer.token, link)
    tagged(aw, buyer.token, campaign="spring", content="vid-9")
    aw.sale("S1", 6_000)
    aw.associate(buyer.assertion, "S1")
    stranger = aw.person("stranger@example.test")  # no touch: unknown or direct credit
    aw.sale("S2", 5_000)
    aw.associate(stranger.assertion, "S2")
    # A sale of the day before: outside the period, in no amount of the report.
    aw.sale("S0", 4_000, when=datetime.now(UTC) - timedelta(days=1))
    aw.settle()
    body = report(owner, w)
    rows = {(row["recipient"], row["group_ref"]): row for row in body["rows"]}
    # Missing social history: a content reference with no synchronized item at all.
    assert rows[("campaign", "post-1")]["content_items"] == []
    [video] = rows[("campaign", "vid-9")]["content_items"]
    assert (video["stream"], video["day_zone"], video["published_date"]) == (
        "video_totals",
        "America/Los_Angeles",
        "2026-11-01",
    )
    assert {(cell["availability"], cell["reason"]) for cell in video["measures"]} == {
        ("missing", "no_record")
    }
    others = [row for key, row in rows.items() if key[0] != "campaign"]
    assert len(others) == 1 and others[0]["content_items"] is None
    [item] = body["revenue"]["items"]
    assert {
        key: minor(item[key])
        for key in ("ledger_net", "content_credit", "unassigned_credit", "unreconciled")
    } == {
        "ledger_net": 11_000,
        "content_credit": 6_000,
        "unassigned_credit": 5_000,
        "unreconciled": 0,
    }
    assert (minor(item["captured"]), minor(item["refunded"])) == (11_000, 0)
    assert body["stages"] == {
        "bookings": {
            "state": "no_source",
            "count": None,
            "by_content": {"state": "unsupported", "reason": "bookings_not_credited"},
        },
        "qualified_leads": {"state": "unavailable", "reason": "qualification_not_available"},
    }
    assert body["health"]["links_without_visits"] == {
        "state": "unsupported",
        "reason": "redirect_clicks_not_stored",
        "total": None,
        "items": None,
    }
    # A booking source: the stage is available, and a booking received now is counted.
    config = api.config.model_copy(update={"integrations_webhook_enabled": True})
    manager = api.new_client(config)
    api.login(manager, "owner_a@example.test")
    created = manager.post(
        f"/agencies/{w.a}/clients/{w.a1}/integration-sources",
        json={"kind": "signed_webhook", "name": "Synthetic bookings"},
    )
    assert created.status_code == 201, created.text
    assert report(owner, w)["stages"]["bookings"]["state"] == "available"
    assert report(owner, w)["stages"]["bookings"]["count"] == 0
    raw, headers = signed_contract(
        booking_event("created", "bk-1", occurred_at=datetime.now(UTC).isoformat()),
        created.json()["signing_secret"],
    )
    sent = api.new_client(config).post(
        created.json()["source"]["callback_path"], content=raw, headers=headers
    )
    assert sent.status_code in {200, 202}, sent.text
    assert report(owner, w)["stages"]["bookings"]["count"] == 1


# --- 4. health checks and their readers --------------------------------------------------------


def test_a7_04_health_checks_and_their_readers(aw, api, monkeypatch):
    w, owner = aw.w, aw.idw.owner
    stale = instagram(w, ["post-1"], fresh=False)
    quiet = owner.post(
        f"/agencies/{w.a}/clients/{w.a1}/ingestion-sources",
        json={"kind": "webhook", "name": "Quiet server source"},
    )
    assert quiet.status_code == 201, quiet.text
    quiet_id = quiet.json()["source"]["id"]
    config = api.config.model_copy(update={"integrations_tally_enabled": True})
    manager = api.new_client(config)
    api.login(manager, "owner_a@example.test")
    tally = manager.post(
        f"/agencies/{w.a}/clients/{w.a1}/integration-sources",
        json={"kind": "tally", "name": "Synthetic Tally", "secret": TALLY_SECRET, "form_id": FORM},
    )
    assert tally.status_code == 201, tally.text
    tally_source = tally.json()["source"]
    public = api.new_client(config)
    for item in (
        submission("s-unknown", reference="tsr_" + "U" * 43),
        submission("s-unknown-2", reference="tsr_" + "V" * 43),
        submission("s-other", form="OtherForm1"),
        {"eventId": "e-x", "eventType": "FORM_DELETED", "data": {}},  # ignored, not a failure
        # A redeemed reference links the submission (applied, linked): not counted.
        submission("s-linked", reference=issued_reference(aw), event_id="e-linked"),
    ):
        raw = json.dumps(item).encode()
        sent = public.post(
            tally_source["callback_path"],
            content=raw,
            headers={"Content-Type": "application/json", "Tally-Signature": tally_sign(raw)},
        )
        assert sent.status_code == 200, sent.text
    # The browser source of the identity world receives a page view in the period.
    aw.touch(aw.idw.browser_subject()["subject_token"], None)
    body = report(owner, w)
    health = body["health"]
    assert health["sources_without_events"] == {
        "state": "available",
        "reason": None,
        "total": 1,
        "items": [{"source_id": quiet_id, "kind": "webhook"}],
    }
    assert health["forms_with_failed_deliveries"] == {
        "state": "available",
        "reason": None,
        "total": 1,
        "items": [
            {
                "source_id": tally_source["id"],
                "kind": "tally",
                "deliveries": [
                    {"outcome": "applied", "reason": "reference_unknown", "count": 2},
                    {"outcome": "invalid", "reason": "form_mismatch", "count": 1},
                ],
            }
        ],
    }
    [connection_item] = health["stale_connections"]["items"]
    assert connection_item["connection_id"] == str(stale)
    assert {item["stream"]: item["freshness"] for item in connection_item["streams"]} == {
        "media": "stale",
        "stories": "stale",
    }
    for text in ("Quiet server source", "Synthetic Tally"):
        assert text not in json.dumps(body)
    # Other readers: the source-level checks are for Owners and Admins only.
    for name in ("analyst", "viewer"):
        other = report(w.signed_in(name), w)["health"]
        for check in ("sources_without_events", "forms_with_failed_deliveries"):
            assert other[check] == {
                "state": "permission_unavailable",
                "reason": None,
                "total": None,
                "items": None,
            }
        assert other["stale_connections"] == health["stale_connections"]
        assert quiet_id not in json.dumps(other) and tally_source["id"] not in json.dumps(other)
    keyed = report(key_client(api, service_key(w, api, [grant(w.a1)])), w)["health"]
    for check in ("sources_without_events", "forms_with_failed_deliveries"):
        assert keyed[check]["state"] == "permission_unavailable"
    admin = w.signed_in("admin")
    assert report(admin, w)["health"]["sources_without_events"]["total"] == 1
    # A historical period lists no source created after it.
    earlier = report(owner, w, **span(today() - timedelta(days=1)))["health"]
    assert earlier["sources_without_events"]["total"] == 0

    # An Admin who stops being one before the release receives nothing. The demoted member
    # keeps a grant on the client with sale values, so the client and its finance stay
    # readable and only the manager rule can refuse.
    def demote(family):
        with Session(w.db.migration) as session, session.begin():
            session.execute(
                update(AgencyMembership)
                .where(AgencyMembership.id == w.admin)
                .values(role="analyst")
            )
            session.add(
                ClientGrant(
                    agency_id=w.a,
                    client_id=w.a1,
                    membership_id=w.admin,
                    can_view_financials=True,
                )
            )

    monkeypatch.setattr(reporting, "before_release", demote)
    refused = get(admin, w, FAMILY, **span(today()))
    assert refused.status_code == 403, refused.text
    monkeypatch.setattr(reporting, "before_release", reporting._no_hook)
    demoted = report(admin, w)
    assert demoted["health"]["sources_without_events"]["state"] == "permission_unavailable"
    assert demoted["finance"] == "available"


# --- 5. parity with the funnel by content, and refusals ----------------------------------------


def test_a7_05_rows_match_the_funnel_by_content_and_other_routes_refuse_it(aw):
    w, owner = aw.w, aw.idw.owner
    spring = campaign(owner, w, "spring")
    post = content(owner, w, "post-1")
    account = instagram(w, ["post-1", "post-2"])
    youtube = connection(w, w.a1, "synthetic_youtube", day_zone="America/Los_Angeles")
    moment = datetime.now(UTC) - timedelta(days=5)
    records(
        w,
        youtube,
        [
            {
                "stream": "videos",
                "object_id": "post-1",
                "observed_at": moment,
                "attributes": {"published_at": moment.isoformat()},
            },
            {
                "stream": "video_totals",
                "object_id": "post-1",
                "observed_at": moment,
                "metrics": {"views": 40, "likes": 4},
                "provisional_until": datetime.now(UTC) + timedelta(days=1),
            },
        ],
    )
    link = managed_link(owner, w, "spring-post-1", campaign_id=spring, content_id=post)
    buyer = aw.person("buyer@example.test")
    visit(aw, buyer.token, link)
    tagged(aw, buyer.token, campaign="spring", content="post-2")
    tagged(aw, buyer.token, campaign="spring")
    aw.sale("S1", 9_000)
    aw.associate(buyer.assertion, "S1")
    aw.lead(buyer.token)
    aw.settle()
    ours = report(owner, w)
    theirs = get(owner, w, "funnel", group_by="content", page_size=500, **span(today())).json()
    assert ours["page"]["total_rows"] == theirs["page"]["total_rows"] == 3
    assert ours["totals"] == theirs["totals"]
    for mine, other in zip(ours["rows"], theirs["rows"], strict=True):
        for key in ("recipient", "group_ref", "registered", "visits", "leads", "sales"):
            assert mine[key] == other[key], key
        if other["content_items"] is None:
            assert mine["content_items"] is None
            continue
        pointers = {(item["connection_id"], item["content_id"]) for item in other["content_items"]}
        assert {(item["connection_id"], item["content_id"]) for item in mine["content_items"]} == (
            pointers
        )
    rows = {row["group_ref"]: row for row in ours["rows"]}
    # One item per connection and content: the YouTube video once, not once per stream.
    shown = {(item["connection_id"], item["stream"]) for item in rows["post-1"]["content_items"]}
    assert shown == {(str(account), "media"), (str(youtube), "video_totals")}
    views = {
        cell["metric"]: cell
        for item in rows["post-1"]["content_items"]
        if item["stream"] == "video_totals"
        for cell in item["measures"]
    }["views"]
    assert (views["value"], views["availability"]) == (40, "available")
    # The cell rules of the social report: the latest definition change on or before the
    # record's day, and the provider's provisional mark.
    assert (views["definition_since"], views["provisional"]) == ("2026-11-16", True)
    # Social values are each item's latest lifetime values, never a sum over the period.
    assert ours["bases"]["social"] == "latest_lifetime"
    # Credit of the campaign touch without content is not content credit.
    [item] = ours["revenue"]["items"]
    assert {
        key: minor(item[key]) for key in ("content_credit", "unassigned_credit", "unreconciled")
    } == {"content_credit": 6_000, "unassigned_credit": 3_000, "unreconciled": 0}
    # Refusals.
    window = span(today())
    for name in ("owner_b", "outsider"):
        assert get(w.signed_in(name), w, FAMILY, **window).status_code == 403
    # Agency B's own path with agency A's client is refused, and B's own client shows
    # nothing of A.
    other = w.signed_in("owner_b")
    crossed = get(other, w, FAMILY, agency=w.b, **window)
    assert (crossed.status_code, crossed.json()) == (403, {"error": "access_denied"})
    theirs = get(other, w, FAMILY, client=w.b1, agency=w.b, **window)
    assert theirs.status_code == 200, theirs.text
    assert [row["group_ref"] for row in theirs.json()["rows"]] in ([], [None])
    assert "post-1" not in theirs.text and str(account) not in theirs.text
    for extra in (
        {"compare": "previous"},
        {"group_by": "content"},
        {"connection_id": str(account)},
    ):
        refused = get(owner, w, FAMILY, **window, **extra)
        assert (refused.status_code, refused.json()) == (422, {"error": "unknown_parameter"})
    assert get(aw.idw.ingest, w, FAMILY, **window).status_code in {401, 403}
    # Since W2 (D-138 4.5) the family is kept and scheduled; test_kept_funnel_reports.py holds
    # those cases.
    exported = owner.post(
        f"/agencies/{w.a}/clients/{w.a1}/report-exports",
        json={"family": "content_funnel", **window},
    )
    assert exported.status_code == 201, exported.text
    scheduled = owner.post(
        f"/agencies/{w.a}/clients/{w.a1}/report-schedules",
        json={
            "name": "Synthetic content funnel",
            "report": {"family": "content_funnel"},
            "cadence": "daily",
            "hour": 6,
            "time_zone": "UTC",
        },
    )
    assert scheduled.status_code == 201, scheduled.text


# --- 6. pages, release and CSV -----------------------------------------------------------------


def test_a7_06_pages_release_and_csv(aw, monkeypatch):
    w, owner = aw.w, aw.idw.owner
    spring = campaign(owner, w, "spring")
    instagram(w, ["post-1", "post-2"])
    links = {
        post: managed_link(
            owner, w, f"spring-{post}", campaign_id=spring, content_id=content(owner, w, post)
        )
        for post in ("post-1", "post-2")
    }
    buyer = aw.person("buyer@example.test")
    for post in ("post-1", "post-2"):
        visit(aw, buyer.token, links[post])
    aw.sale("S1", 9_000)
    aw.associate(buyer.assertion, "S1")
    aw.settle()
    window = span(today())
    first = get(owner, w, FAMILY, page_size=1, **window).json()
    second = get(
        owner, w, FAMILY, page_size=1, page=2, expected_revision=first["revision"], **window
    ).json()
    whole = report(owner, w)
    assert first["rows"] + second["rows"] == whole["rows"]
    assert first["revenue"] == whole["revenue"] and first["health"] == whole["health"]
    missing = get(owner, w, FAMILY, page_size=1, page=2, **window)
    assert (missing.status_code, missing.json()) == (422, {"error": "revision_required"})

    # A new stored value of a shown item changes the inputs and refuses the release.
    restated = iter(range(100, 200))

    def restate(family):
        with Session(w.db.migration) as session, session.begin():
            session.execute(
                update(content_funnel_reports.ConnectorRecord)
                .where(content_funnel_reports.ConnectorRecord.provider_object_id == "post-1")
                .values(metrics={"likes": next(restated), "comments": 2, "reach": 300})
            )

    for output in ("json", "csv"):
        monkeypatch.setattr(reporting, "before_release", restate)
        changed = get(owner, w, FAMILY, format=output, **window)
        assert (changed.status_code, changed.json()) == (409, {"error": "report_changed"})
    monkeypatch.setattr(reporting, "before_release", reporting._no_hook)
    stale = get(
        owner, w, FAMILY, page_size=1, page=2, expected_revision=first["revision"], **window
    )
    assert (stale.status_code, stale.json()) == (409, {"error": "report_changed"})
    # CSV: credit once per row, identity-only item lines, no native values, no names.
    response = get(owner, w, FAMILY, format="csv", **window)
    assert response.headers["content-disposition"] == (
        'attachment; filename="report-content-funnel.csv"'
    )
    cells = parse_csv(response)
    revenue = [row for row in cells if row["metric"] == "credited_revenue"]
    assert sorted(row["value_minor"] for row in revenue if row["row_type"] == "value") == [
        "4500",
        "4500",
    ]
    items = [row for row in cells if row["metric"] == "content_item"]
    assert sorted(row["object_id"] for row in items) == ["id:post-1", "id:post-2"]
    for row in items:
        assert row["value"] == row["value_minor"] == row["count"] == ""
        assert row["timestamp"] and row["detail"] == "media"
    assert not any(row["metric"] in {"likes", "comments", "reach"} for row in cells)
    content_lines = {row["metric"] for row in cells if row["source"] == "revenue"}
    assert {"captured", "refunded", "ledger_net", "content_credit"} <= content_lines
    assert "example.test" not in response.text
    analyst_csv = get(w.signed_in("analyst"), w, FAMILY, format="csv", **window)
    assert analyst_csv.status_code == 200, analyst_csv.text
    assert money_lines(parse_csv(analyst_csv)) == []


# --- 7. each currency reconciles on its own (T08) ----------------------------------------------


def test_a7_07_each_currency_reconciles_on_its_own(aw):
    w, owner = aw.w, aw.idw.owner
    spring = campaign(owner, w, "spring")
    link = managed_link(
        owner, w, "spring-post-1", campaign_id=spring, content_id=content(owner, w, "post-1")
    )
    instagram(w, ["post-1"])
    for name, operation, amount, currency in (
        ("pounds@example.test", "S1", 6_000, EGP),
        ("dollars@example.test", "S2", 2_500, USD),
    ):
        buyer = aw.person(name)
        visit(aw, buyer.token, link)
        aw.sale(operation, amount, currency=currency)
        aw.associate(buyer.assertion, operation)
    stranger = aw.person("stranger@example.test")  # no touch: credited elsewhere
    aw.sale("S3", 1_000, currency=USD)
    aw.associate(stranger.assertion, "S3")
    aw.settle()
    body = report(owner, w)
    names = ("captured", "ledger_net", "content_credit", "unassigned_credit", "unreconciled")
    split = {
        item["currency"]: {name: minor(item[name]) for name in names}
        for item in body["revenue"]["items"]
    }
    assert split == {
        "EGP": {
            "captured": 6_000,
            "ledger_net": 6_000,
            "content_credit": 6_000,
            "unassigned_credit": 0,
            "unreconciled": 0,
        },
        "USD": {
            "captured": 3_500,
            "ledger_net": 3_500,
            "content_credit": 2_500,
            "unassigned_credit": 1_000,
            "unreconciled": 0,
        },
    }
    assert {item["state"] for item in body["revenue"]["items"]} == {"reconciled"}
    [row] = [row for row in body["rows"] if row["group_ref"] == "post-1"]
    credited = {item["currency"]: minor(item["credited_revenue"]) for item in row["sales"]["items"]}
    assert credited == {"EGP": 6_000, "USD": 2_500}
    totals = body["totals"][0]["sales"]["items"]
    assert {item["currency"]: minor(item["ledger_net"]) for item in totals} == {
        "EGP": 6_000,
        "USD": 3_500,
    }
    # The CSV writes each currency apart, and no line carries an amount without its currency.
    response = get(owner, w, FAMILY, format="csv", **span(today()))
    assert response.status_code == 200, response.text
    cells = parse_csv(response)
    assert [row for row in cells if row["value_minor"] and not row["currency"]] == []
    written = {
        (row["currency"], row["metric"]): row["value_minor"]
        for row in cells
        if row["source"] == "revenue" and row["currency"]
    }
    assert {
        key: written[key]
        for key in (
            ("EGP", "ledger_net"),
            ("EGP", "content_credit"),
            ("USD", "ledger_net"),
            ("USD", "content_credit"),
            ("USD", "unassigned_credit"),
        )
    } == {
        ("EGP", "ledger_net"): "6000",
        ("EGP", "content_credit"): "6000",
        ("USD", "ledger_net"): "3500",
        ("USD", "content_credit"): "2500",
        ("USD", "unassigned_credit"): "1000",
    }
