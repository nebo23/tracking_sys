"""Kept and scheduled content-funnel reports on disposable PostgreSQL (Spec 021 Wave A, W2;
D-138 4.5, D-139, D-140).

The contract is specs/021-growth-backlog/contract-021-a7-kept-funnel-reports.md, and the cases
follow its section 9:
1. a kept export holds the funnel and content lines of the direct CSV without the manager-only
   checks, and a non-manager's kept export is its own direct CSV byte for byte;
2. a scheduled run holds no manager-only check either;
3. the 016-C finance rules;
4. a demoted owner, and an owner who loses finance:read between the claim and the build, pause
   the schedule;
5. the refusals at creation;
6. the limits;
7. isolation;
8. revocation;
9. the migration and its downgrade guard.
Case 10, the contract snapshot, is tests/test_contract.py.

Synthetic visitors, sources, records, deliveries and payments only.
"""

# ruff: noqa: F811

import json
from datetime import UTC, datetime, time, timedelta
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from credit_support import (
    campaign,
    content,
    get,
    managed_link,
    parse_csv,
    span,
    tagged,
    today,
    visit,
)
from identity_support import make_identity_world
from report_support import connection
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from test_content_funnel_reports import (  # noqa: F401
    aw,
    instagram,
    lines,
    money_lines,
)
from test_report_exports import download, exports_url, insert_ready, row
from test_report_schedules import (
    due,
    outbox,
    schedule_body,
    schedule_exports,
    schedule_row,
    scheduled,
    schedules_url,
)
from test_tally import FORM, submission
from test_tally import SECRET as TALLY_SECRET
from test_tally import sign as tally_sign

from app.config import BACKEND_ROOT
from app.connector_purge import purge_provider
from app.models import ReportExport
from app.security import now_utc
from app.services import report_schedules
from app.services.mail import process_mail
from app.services.report_schedules import run_pass
from app.services.tenancy import Role, tenancy_transaction

pytestmark = pytest.mark.integration

FAMILY = "content-funnel"
KEPT = {"family": "content_funnel"}
STORED = {"compare": False, "group_by": "content", "model_version": None}
# The source-level checks that only Owners and Admins read, and their per-source lines.
CHECKS = ("sources_without_events", "forms_with_failed_deliveries")
SOURCE_LINES = ("source_without_events", "form_delivery")
CONFIG = Config(str(BACKEND_ROOT / "alembic.ini"))
HEAD = "0049_woocommerce_commerce"
PREVIOUS = "0047_crm_deal_keys"


def freeze(monkeypatch) -> None:
    """One clock for kept builds and the direct route, set after the world is seeded, so that a
    kept file and a direct CSV of the same reader can be compared byte for byte."""
    moment = now_utc()
    monkeypatch.setattr("app.api.reports.now_utc", lambda: moment)
    monkeypatch.setattr("app.services.report_exports.now_utc", lambda: moment)


def keep(reader, w, *, agency=None, client=None, window=None, **extra) -> dict:
    response = reader.post(
        exports_url(w, agency, client), json={**KEPT, **(window or span(today())), **extra}
    )
    assert response.status_code == 201, response.text
    return response.json()


def direct(reader, w, **params):
    response = get(reader, w, FAMILY, format="csv", **span(today()), **params)
    assert response.status_code == 200, response.text
    return response


def health(rows) -> dict[str, tuple[str, str]]:
    return {
        item["metric"]: (item["status"], item["count"])
        for item in rows
        if item["source"] == "health" and item["metric"] in CHECKS
    }


def object_ids(rows) -> set[str]:
    """The CSV writes object IDs as id:<value>."""
    return {item["object_id"].removeprefix("id:") for item in rows}


def shared(rows) -> list[dict[str, str]]:
    """The lines that depend neither on the reader managing the agency nor on the revision."""
    return [item for item in rows if item["metric"] not in {*CHECKS, *SOURCE_LINES, "revision"}]


def tomorrow_noon() -> datetime:
    return datetime.combine(today() + timedelta(days=1), time(12), UTC)


def run_worker(w, api, at: datetime) -> dict[str, int]:
    """One pass at the given time: a daily 06:00 UTC schedule then reports the day before."""
    return run_pass(w.db.runtime, api.config, {}, limit=25, clock=lambda: at)


def content_schedule(reader, w, **extra) -> dict:
    extra.setdefault("name", "Synthetic content to sale")
    return scheduled(reader, w, schedule_body(dict(KEPT), **extra))


def tracked(aw, api) -> SimpleNamespace:
    """A content sale through a managed link, a stale Instagram account, a quiet server source
    and a Tally form whose deliveries did not link. A manager's direct CSV then holds both
    source-level checks with their source IDs."""
    w, owner = aw.w, aw.idw.owner
    spring = campaign(owner, w, "spring")
    post = content(owner, w, "post-1")
    account = instagram(w, ["post-1"], fresh=False)
    link = managed_link(owner, w, "spring-post-1", campaign_id=spring, content_id=post)
    buyer = aw.person("buyer@example.test")
    visit(aw, buyer.token, link)
    aw.lead(buyer.token)
    aw.sale("S1", 9_000)
    aw.associate(buyer.assertion, "S1")
    aw.settle()
    quiet = owner.post(
        f"/agencies/{w.a}/clients/{w.a1}/ingestion-sources",
        json={"kind": "webhook", "name": "Quiet server source"},
    )
    assert quiet.status_code == 201, quiet.text
    config = api.config.model_copy(update={"integrations_tally_enabled": True})
    manager = api.new_client(config)
    api.login(manager, "owner_a@example.test")
    tally = manager.post(
        f"/agencies/{w.a}/clients/{w.a1}/integration-sources",
        json={"kind": "tally", "name": "Synthetic Tally", "secret": TALLY_SECRET, "form_id": FORM},
    )
    assert tally.status_code == 201, tally.text
    source = tally.json()["source"]
    public = api.new_client(config)
    for item in (
        submission("s-unknown", reference="tsr_" + "U" * 43),
        submission("s-other", form="OtherForm1"),
    ):
        raw = json.dumps(item).encode()
        sent = public.post(
            source["callback_path"],
            content=raw,
            headers={"Content-Type": "application/json", "Tally-Signature": tally_sign(raw)},
        )
        assert sent.status_code == 200, sent.text
    return SimpleNamespace(account=account, quiet=quiet.json()["source"]["id"], tally=source["id"])


def demote(w, admin_role: Role = Role.ANALYST, *, financials: bool = False) -> None:
    """The Admin becomes another role, keeping a grant on the client so that it still reads it."""
    with tenancy_transaction(w.db.runtime, w.users.owner_a) as service:
        service.update_member(w.a, w.admin, role=admin_role)
        if admin_role not in {Role.OWNER, Role.ADMIN}:
            service.grant_client(w.a, w.a1, w.admin, can_view_financials=financials)


# --- 1. a kept export holds the funnel without the manager-only checks ------------------------


def test_w2_01_a_kept_export_holds_the_funnel_without_the_manager_checks(aw, api, monkeypatch):
    w, owner = aw.w, aw.idw.owner
    seen = tracked(aw, api)
    freeze(monkeypatch)
    item = keep(owner, w)
    assert (item["family"], item["status"], item["includes_financials"]) == (
        "content_funnel",
        "ready",
        True,
    )
    assert item["parameters"] == STORED and item["period"]["days"] == 1
    response = download(owner, w, item["id"])
    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"] == (
        'attachment; filename="report-content-funnel.csv"'
    )
    kept_rows = parse_csv(response)
    manager_rows = parse_csv(direct(owner, w))
    # The Owner's direct CSV holds both checks, with their source IDs.
    assert set(SOURCE_LINES) <= {line["metric"] for line in manager_rows}
    assert {seen.quiet, seen.tally} <= object_ids(manager_rows)
    assert {name: state for name, (state, _) in health(manager_rows).items()} == dict.fromkeys(
        CHECKS, "available"
    )
    # The kept file holds neither check nor any source ID, even for its Owner.
    assert not {line["metric"] for line in kept_rows} & set(SOURCE_LINES)
    assert seen.quiet not in response.text and seen.tally not in response.text
    assert health(kept_rows) == dict.fromkeys(CHECKS, ("permission_unavailable", ""))
    # Every other line is the direct CSV's: the funnel, the content items, the revenue, the stale
    # streams and the link clicks.
    assert shared(kept_rows) == shared(manager_rows)
    metrics = {line["metric"] for line in kept_rows}
    assert {"content_item", "stale_stream", "links_without_visits"} <= metrics
    assert str(seen.account) in response.text
    assert money_lines(kept_rows) != []
    # A reader who manages nothing keeps exactly its own direct CSV, under the same revision.
    analyst = w.signed_in("analyst")
    mine = keep(analyst, w)
    assert (mine["includes_financials"], mine["parameters"]) == (False, STORED)
    own = download(analyst, w, mine["id"])
    assert own.status_code == 200, own.text
    assert own.content == direct(analyst, w, expected_revision=mine["report_revision"]).content
    assert money_lines(parse_csv(own)) == []


# --- 2. a scheduled run holds no manager-only check ------------------------------------------


def test_w2_02_a_scheduled_run_holds_no_manager_check(aw, api):
    w, owner = aw.w, aw.idw.owner
    seen = tracked(aw, api)
    schedule = content_schedule(owner, w, recipients=[str(w.analyst), str(w.viewer)])
    assert (schedule["report"], schedule["sale_values"]) == ({**KEPT, **STORED}, False)
    moment = tomorrow_noon()
    due(w, schedule["id"], at=moment - timedelta(hours=1))
    result = run_worker(w, api, moment)
    assert (result["built"], result["notified"], result["skipped"]) == (1, 2, 0)
    (export,) = schedule_exports(w, schedule["id"])
    assert (export.family, export.includes_financials, export.period_start) == (
        "content_funnel",
        False,
        today(),
    )
    assert export.requested_by_membership_id == w.owner_a and export.parameters == STORED
    # The Owner's direct CSV of the run's day holds both checks; the run's file holds neither.
    manager_rows = parse_csv(direct(owner, w))
    assert {seen.quiet, seen.tally} <= object_ids(manager_rows)
    for name in ("analyst", "viewer", "owner_a"):
        response = download(w.signed_in(name), w, export.id)
        assert response.status_code == 200, (name, response.text)
        rows = parse_csv(response)
        assert not {line["metric"] for line in rows} & set(SOURCE_LINES)
        assert seen.quiet not in response.text and seen.tally not in response.text
        assert health(rows) == dict.fromkeys(CHECKS, ("permission_unavailable", ""))
        assert "content_item" in {line["metric"] for line in rows}
    # The email names the report.
    assert len(outbox(w)) == 2
    assert process_mail(w.db.runtime, api.config)["delivered"] == 2
    for path in api.config.mail_directory.glob("*.eml"):
        parsed = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        assert "Report: Content to sale" in parsed.get_body().get_content()


# --- 3. the finance rules of 016-C -------------------------------------------------------------


def test_w2_03_sale_values_follow_finance_read(aw, api):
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
    before = keep(analyst, w)
    # The other world: the same, plus a sale credited to the second content (A7-01).
    aw.sale("S2", 7_000)
    aw.associate(buyer.assertion, "S2")
    aw.settle()
    after = keep(analyst, w)
    assert before["includes_financials"] is after["includes_financials"] is False
    kept_before = download(analyst, w, before["id"])
    kept_after = download(analyst, w, after["id"])
    assert lines(kept_after, "value", "total") == lines(kept_before, "value", "total")
    assert money_lines(parse_csv(kept_after)) == []
    assert str(second_account) not in kept_after.text
    # Whoever may see sale values keeps them, and the file is hidden from the others.
    full = keep(owner, w)
    assert full["includes_financials"] is True
    kept_full = download(owner, w, full["id"])
    assert money_lines(parse_csv(kept_full)) != [] and str(second_account) in kept_full.text
    assert download(analyst, w, full["id"]).status_code == 403
    listed = {item["id"] for item in analyst.get(exports_url(w)).json()["exports"]}
    assert listed == {before["id"], after["id"]}
    # A recipient who lost finance:read receives no run that holds sale values (D-140).
    with tenancy_transaction(w.db.runtime, w.users.owner_a) as service:
        service.grant_client(w.a, w.a1, w.analyst, can_view_financials=True)
    sales = content_schedule(owner, w, sale_values=True, recipients=[str(w.analyst), str(w.admin)])
    assert sales["sale_values"] is True
    with tenancy_transaction(w.db.runtime, w.users.owner_a) as service:
        service.grant_client(w.a, w.a1, w.analyst, can_view_financials=False)
    moment = tomorrow_noon()
    due(w, sales["id"], at=moment - timedelta(hours=1))
    result = run_worker(w, api, moment)
    assert (result["built"], result["notified"], result["skipped"]) == (1, 1, 1)
    (export,) = schedule_exports(w, sales["id"])
    assert export.includes_financials is True
    assert money_lines(parse_csv(download(owner, w, export.id))) != []
    assert str(export.id) not in analyst.get(exports_url(w)).text


# --- 4. an owner who loses access pauses the schedule -----------------------------------------


def test_w2_04_an_owner_who_loses_access_or_finance_pauses_the_schedule(aw, api, monkeypatch):
    w = aw.w
    admin = w.signed_in("admin")
    moment = tomorrow_noon()
    # A demoted owner: the claim pauses the schedule, and nothing is built or sent.
    demoted = content_schedule(admin, w, recipients=[str(w.owner_a)])
    demote(w, financials=True)
    due(w, demoted["id"], at=moment - timedelta(hours=1))
    assert run_worker(w, api, moment)["paused"] == 1
    stored = schedule_row(w, demoted["id"])
    assert (stored.status, stored.pause_reason) == ("paused", "owner_access_lost")
    assert schedule_exports(w, demoted["id"]) == [] and outbox(w) == []
    # An owner who loses finance:read after the claim: the build checks it again (D-140). Each
    # schedule is created just before its own pass, since a new schedule's first slot may
    # already be due at the pass's time.
    demote(w, Role.ADMIN)
    plain = content_schedule(admin, w, name="Synthetic plain", recipients=[str(w.owner_a)])
    original = report_schedules._build
    builds = []

    def demoting(engine, settings, registry, claim):
        builds.append(claim.schedule_id)
        demote(w)
        return original(engine, settings, registry, claim)

    monkeypatch.setattr(report_schedules, "_build", demoting)
    # Without sale values, client access is enough: the run is built.
    due(w, plain["id"], at=moment - timedelta(hours=1))
    assert run_worker(w, api, moment)["built"] == 1
    assert len(schedule_exports(w, plain["id"])) == 1
    # With sale values, the same change between the claim and the build pauses the schedule.
    demote(w, Role.ADMIN)
    sales = content_schedule(
        admin, w, name="Synthetic sales", sale_values=True, recipients=[str(w.owner_a)]
    )
    due(w, sales["id"], at=moment - timedelta(hours=1))
    result = run_worker(w, api, moment)
    assert (result["built"], result["paused"]) == (0, 1)
    assert builds == [UUID(plain["id"]), UUID(sales["id"])]
    stored = schedule_row(w, sales["id"])
    assert (stored.status, stored.pause_reason) == ("paused", "owner_access_lost")
    assert schedule_exports(w, sales["id"]) == []
    assert len(outbox(w)) == 1  # the plain run's message only


# --- 5. refusals at creation --------------------------------------------------------------------


def test_w2_05_comparisons_and_groupings_are_refused_and_model_versions_match_the_funnel(
    authenticated_world, api
):
    w = authenticated_world
    owner = w.signed_in("owner_a")
    for extra, code in (
        ({"compare": "previous"}, "comparison_unsupported"),
        ({"group_by": "campaign"}, "validation_failed"),
        ({"view": "groups"}, "validation_failed"),
        ({"connection_id": str(uuid4())}, "validation_failed"),
    ):
        response = owner.post(exports_url(w), json={**KEPT, **span(today()), **extra})
        assert (response.status_code, response.json()) == (422, {"error": code}), extra
        response = owner.post(schedules_url(w), json=schedule_body({**KEPT, **extra}))
        assert (response.status_code, response.json()) == (422, {"error": code}), extra
    # An unknown model version gets the funnel's answers: refused at export, accepted by a
    # schedule whose run then pauses.
    unknown = {"model_version": str(uuid4())}
    answers = {
        family: owner.post(exports_url(w), json={"family": family, **span(today()), **unknown})
        for family in ("funnel", "content_funnel")
    }
    assert answers["funnel"].status_code == answers["content_funnel"].status_code == 403
    assert answers["funnel"].json() == answers["content_funnel"].json()
    plans = {
        family: scheduled(owner, w, schedule_body({"family": family, **unknown}, name=family))
        for family in ("funnel", "content_funnel")
    }
    assert plans["content_funnel"]["report"] == {**KEPT, **STORED, **unknown}
    moment = tomorrow_noon()
    due(w, *(plan["id"] for plan in plans.values()), at=moment - timedelta(hours=1))
    run_worker(w, api, moment)
    outcomes = {}
    for family, plan in plans.items():
        item = schedule_row(w, plan["id"])
        outcomes[family] = (item.status, item.pause_reason, item.last_outcome)
    assert outcomes["funnel"] == outcomes["content_funnel"]
    # Sale values are a choice of the family's schedules (D-140).
    chosen = scheduled(owner, w, schedule_body(dict(KEPT), name="Sales", sale_values=True))
    assert chosen["sale_values"] is True
    # The body that the schedule dialog sends names the grouping and no comparison, since the
    # generated client type requires them; it is stored as the defaults.
    sent = {**KEPT, "group_by": "content", "model_version": None, "compare": None}
    dialog = scheduled(owner, w, schedule_body(sent, name="As the dialog sends it"))
    assert dialog["report"] == {**KEPT, **STORED}


# --- 6. limits ---------------------------------------------------------------------------------


def test_w2_06_the_family_counts_against_the_limits(authenticated_world):
    w = authenticated_world
    owner = w.signed_in("owner_a")
    insert_ready(w, 50)
    response = owner.post(exports_url(w), json={**KEPT, **span(today())})
    assert (response.status_code, response.json()) == (409, {"error": "export_limit_reached"})
    for index in range(9):
        scheduled(owner, w, schedule_body({"family": "revenue"}, name=f"Synthetic {index}"))
    content_schedule(owner, w)
    for report in (KEPT, {"family": "revenue"}):
        response = owner.post(schedules_url(w), json=schedule_body(dict(report), name="Extra"))
        assert (response.status_code, response.json()) == (
            409,
            {"error": "schedule_limit_reached"},
        )


# --- 7. isolation ------------------------------------------------------------------------------


def test_w2_07_other_agencies_and_clients_see_nothing(authenticated_world):
    w = authenticated_world
    owner, other = w.signed_in("owner_a"), w.signed_in("owner_b")
    item = keep(owner, w)
    plan = content_schedule(owner, w)
    assert other.get(exports_url(w)).status_code == 403
    assert other.get(f"{exports_url(w)}/{item['id']}").status_code == 403
    assert download(other, w, item["id"]).status_code == 403
    assert other.post(exports_url(w), json={**KEPT, **span(today())}).status_code == 403
    assert other.post(schedules_url(w), json=schedule_body(dict(KEPT))).status_code == 403
    assert other.get(f"{schedules_url(w)}/{plan['id']}").status_code == 403
    # Another client of the same agency neither lists nor opens them.
    assert item["id"] not in owner.get(exports_url(w, client=w.a2)).text
    assert owner.get(f"{exports_url(w, client=w.a2)}/{item['id']}").status_code == 403
    assert download(owner, w, item["id"], client=w.a2).status_code == 403
    assert plan["id"] not in owner.get(schedules_url(w, client=w.a2)).text
    # Agency B keeps its own exports of the family, which agency A does not see.
    theirs = keep(other, w, agency=w.b, client=w.b1)
    assert theirs["id"] not in owner.get(exports_url(w)).text
    assert owner.get(exports_url(w, agency=w.b, client=w.b1)).status_code == 403


# --- 8. revocation ------------------------------------------------------------------------------


def test_w2_08_social_disconnections_purges_erasure_and_archival_revoke_the_family(
    authenticated_world, api
):
    w = authenticated_world
    owner = w.signed_in("owner_a")
    idw = make_identity_world(w, api)
    instagram_account = connection(w, w.a1, "synthetic_instagram")
    ads = connection(w, w.a1, "synthetic_meta_ads")
    connection(w, w.a1, "synthetic_youtube")
    first = keep(owner, w)
    funnel = keep(owner, w, family="funnel")
    plan = content_schedule(owner, w)
    base = f"/agencies/{w.a}/clients/{w.a1}/connections"

    def state(*items) -> list[tuple[str, str | None]]:
        return [(row(w, item["id"]).status, row(w, item["id"]).revoked_reason) for item in items]

    # An advertising connection's disconnection leaves the family's exports.
    assert owner.post(f"{base}/{ads}/disconnect").status_code == 202
    assert state(first, funnel) == [("ready", None), ("ready", None)]
    # A social connection's disconnection revokes them, and only them.
    assert owner.post(f"{base}/{instagram_account}/disconnect").status_code == 202
    assert state(first, funnel) == [("revoked", "disconnection"), ("ready", None)]
    assert download(owner, w, first["id"]).status_code == 410
    assert schedule_row(w, plan["id"]).status == "active"
    # An operator purge revokes them with its own reason.
    second = keep(owner, w)
    assert purge_provider(w.db.runtime, api.config, {}, "synthetic_youtube")["stopped"] == 1
    assert state(second, funnel) == [("revoked", "connection_purged"), ("ready", None)]
    # A subject erasure and the archival of the client revoke every export of the client.
    token = idw.browser_subject()["subject_token"]
    idw.event(token)
    third = keep(owner, w)
    erased = owner.post(
        f"/agencies/{w.a}/clients/{w.a1}/deletion-requests", json={"subject_token": token}
    )
    assert erased.status_code == 201, erased.text
    assert state(third) == [("revoked", "erasure")]
    fourth = keep(owner, w)
    with tenancy_transaction(w.db.runtime, w.users.owner_a) as service:
        service.update_client(w.a, w.a1, status="archived")
    assert state(fourth) == [("revoked", "client_archived")]


# --- 9. the migration and its downgrade guard ---------------------------------------------------

CHECK_NAMES = (
    "ck_report_exports_valid_family",
    "ck_report_schedules_valid_family",
    "ck_report_schedules_sale_values_family",
)
EXPORT_ROW = (
    "INSERT INTO report_exports (id, agency_id, client_id, family, parameters, period_start, "
    "period_end, includes_financials, source, requested_by_membership_id, status, expires_at) "
    "VALUES (:id, :agency, :client, 'content_funnel', '{}'::jsonb, '2026-11-01', '2026-11-03', "
    "false, 'manual', :member, 'pending', now() + interval '1 day')"
)
SCHEDULE_ROW = (
    "INSERT INTO report_schedules (id, agency_id, client_id, name, family, parameters, "
    "sale_values, cadence, hour, time_zone, owner_membership_id, next_run_at) VALUES (:id, "
    ":agency, :client, 'Synthetic schedule', 'content_funnel', '{}'::jsonb, true, 'daily', 6, "
    "'UTC', :member, now())"
)


def _version(db) -> str:
    with db.migration.connect() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def _checks(db) -> dict[str, str]:
    with db.migration.connect() as connection:
        found = connection.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = ANY(:names)"
            ),
            {"names": list(CHECK_NAMES)},
        ).all()
    return dict(found)


def _insert(db, statement: str, values: dict) -> None:
    with db.migration.begin() as connection:
        connection.execute(text(statement), {**values, "id": uuid4()})


def test_w2_09_the_downgrade_refuses_stored_rows_of_the_family(world):
    w = world
    values = {"agency": w.a, "client": w.a1, "member": w.owner_a}
    assert _version(w.db) == HEAD
    checks = _checks(w.db)
    assert set(checks) == set(CHECK_NAMES)
    assert all("content_funnel" in definition for definition in checks.values())
    for statement, table in ((EXPORT_ROW, "report_exports"), (SCHEDULE_ROW, "report_schedules")):
        _insert(w.db, statement, values)
        with pytest.raises(RuntimeError, match="content-funnel"):
            command.downgrade(CONFIG, PREVIOUS)
        assert _version(w.db) == HEAD
        with w.db.migration.begin() as connection:
            connection.execute(text(f"DELETE FROM {table}"))
    command.downgrade(CONFIG, PREVIOUS)
    try:
        assert _version(w.db) == PREVIOUS
        restored = _checks(w.db)
        assert set(restored) == set(CHECK_NAMES)
        assert not any("content_funnel" in definition for definition in restored.values())
        for statement in (EXPORT_ROW, SCHEDULE_ROW):
            with pytest.raises(IntegrityError):
                _insert(w.db, statement, values)
    finally:
        command.upgrade(CONFIG, "head")
    # The upgrade from 0047 accepts the family again.
    assert _version(w.db) == HEAD
    assert all("content_funnel" in definition for definition in _checks(w.db).values())
    _insert(w.db, SCHEDULE_ROW, values)
    with Session(w.db.migration) as session:
        assert session.scalar(select(func.count()).select_from(ReportExport)) == 0
    with w.db.migration.begin() as connection:
        connection.execute(text("DELETE FROM report_schedules"))
