"""Instagram public profiles on disposable PostgreSQL (specification 021-IG-P, D-122).

The agency's reader is the synthetic stand-in of the Instagram public-profile reader, kept in a
SQLite file next to the synthetic provider state; it contacts nobody. Verification plan cases
(entry review section 4): tenancy and roles, duplicate usernames and the per-client and
per-agency limits, removal deletes every row, the retention cleanup, the manual read limit, no
write to people, consent, events, the ledger or attribution, an expired token moves the reader
to reconnect_required, and the downgrade refuses stored state. The agency purge is covered by
test_agency_offboarding (offboarding_support.populate_direct adds public profile rows).
"""

from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from discovery_graph import post, public_profile
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.config import BACKEND_ROOT
from app.connectors.instagram_public import InstagramPublicProvider
from app.connectors.meta_ads import Reply
from app.connectors.synthetic_instagram_public import SyntheticInstagramPublicProvider
from app.models import (
    AuditEvent,
    ConnectorConnection,
    ConnectorTokenSecret,
    PublicMedia,
    PublicProfile,
)
from app.security import now_utc
from app.services import public_profiles as service
from app.services.connectors import process_connectors
from app.services.lifecycle import run_lifecycle

pytestmark = pytest.mark.integration

READER = "17841400000000777"
BRAND = "synthetic.brand"
PUBLIC_TABLES = (
    "public_profiles",
    "public_profile_observations",
    "public_media",
    "public_media_observations",
)
UNTOUCHED = (
    "collection_subjects",
    "identity_subjects",
    "consent_records",
    "collected_events",
    "revenue_evidence",
    "ledger_transactions",
    "attribution_conversions",
)


@pytest.fixture
def lab(authenticated_world, api, tmp_path):
    w = authenticated_world
    state = tmp_path / "synthetic-provider.sqlite3"
    config = api.config.model_copy(update={"connector_synthetic_state": state})
    twin = SyntheticInstagramPublicProvider(
        state.with_name(state.stem + "-instagram-public" + state.suffix)
    )
    twin.define_profile(BRAND, account_id="17841400000000901", followers=1200, follows=None)
    twin.add_media(BRAND, "18000000000000001", likes=None)
    twin.add_media(BRAND, "18000000000000002", product="REELS", media_type="VIDEO", views=900)
    clients: dict[str, object] = {}

    def browser(name):
        if name not in clients:
            client = api.new_client(config)
            api.login(client, f"{name}@example.test")
            clients[name] = client
        return clients[name]

    def connect(name, agency, client_id, account=READER, pages=1):
        response = browser(name).post(
            f"/agencies/{agency}/clients/{client_id}/connections",
            json={"provider": "synthetic_instagram_public"},
        )
        assert response.status_code == 200, response.text
        url = response.json()["authorization_url"]
        code = twin.approve(url, account, "connect.reader", pages=pages)
        back = browser(name).get(
            "/connectors/oauth/callback",
            params={"code": code, "state": parse_qs(urlsplit(url).query)["state"][0]},
            follow_redirects=False,
        )
        assert back.status_code == 303
        return {
            key: value[0]
            for key, value in parse_qs(urlsplit(back.headers["location"]).query).items()
        }

    def reader(name="owner_a", agency=None, client_id=None):
        result = connect(name, agency or w.a, client_id or w.a1)
        assert result["result"] == "connected", result
        return UUID(result["connection_id"])

    def base(agency, client_id):
        return f"/agencies/{agency}/clients/{client_id}/public-profiles"

    def add(name, agency, client_id, username=BRAND):
        return browser(name).post(
            base(agency, client_id), json={"platform": "instagram", "username": username}
        )

    def listed(name, agency, client_id):
        return browser(name).get(base(agency, client_id))

    def worker(now=None):
        return process_connectors(
            w.db.runtime,
            config,
            {"synthetic_instagram_public": twin},
            now=now,
            schedule=False,
        ).get("public", {})

    def count(table, **where):
        clause = " AND ".join(f"{key} = :{key}" for key in where) or "true"
        with w.db.migration.connect() as connection:
            return connection.execute(
                text(f"SELECT count(*) FROM {table} WHERE {clause}"), where
            ).scalar_one()

    return SimpleNamespace(
        w=w,
        config=config,
        twin=twin,
        browser=browser,
        connect=connect,
        reader=reader,
        base=base,
        add=add,
        listed=listed,
        worker=worker,
        count=count,
    )


def _profile(lab, username=BRAND):
    with Session(lab.w.db.migration) as session:
        return session.scalar(select(PublicProfile).where(PublicProfile.username == username))


def test_the_reader_reads_public_profiles_daily_with_every_count_state(lab):
    w = lab.w
    connection = lab.reader()
    added = lab.add("owner_a", w.a, w.a1, "Synthetic.Brand")
    assert added.status_code == 201, added.text
    item = added.json()
    assert (item["username"], item["state"], item["latest"]) == (BRAND, "pending", None)
    assert lab.worker() == {"observed": 1}
    found = lab.listed("owner_a", w.a, w.a1).json()
    assert found["reader"] == {
        "state": "connected",
        "connection_id": str(connection),
        "account": "connect.reader",
    }
    profile = found["profiles"][0]
    assert profile["state"] == "active" and profile["last_outcome"] == "observed"
    latest = profile["latest"]
    assert latest["followers"] == {"value": 1200, "state": "observed"}
    # follows_count is not public: null with its state, never 0.
    assert latest["follows"] == {"value": None, "state": "not_returned"}
    detail = lab.browser("owner_a").get(f"{lab.base(w.a, w.a1)}/{profile['id']}").json()
    by_kind = {item["product_type"]: item for item in detail["media"]}
    assert by_kind["FEED"]["likes"] == {"value": None, "state": "hidden"}
    assert by_kind["FEED"]["views"] == {"value": None, "state": "not_returned"}
    assert by_kind["REELS"]["views"] == {"value": 900, "state": "observed"}
    assert len(detail["days"]) == 1
    # Not due again the same day; the next day adds a second day, and its re-read wins the day.
    assert lab.worker() == {}
    tomorrow = now_utc() + timedelta(days=1, minutes=1)
    assert lab.worker(now=tomorrow) == {"observed": 1}
    lab.twin.define_profile(BRAND, account_id="17841400000000901", followers=1300)
    assert lab.worker(now=tomorrow + timedelta(days=1)) == {"observed": 1}
    days = lab.browser("owner_a").get(f"{lab.base(w.a, w.a1)}/{profile['id']}?days=90").json()
    assert [day["followers"]["value"] for day in days["days"]] == [1200, 1200, 1300]
    assert lab.count("public_profile_observations") == 3
    assert lab.count("public_media") == 2 and lab.count("public_media_observations") == 6


def test_a_reader_without_a_linked_page_is_refused(lab):
    result = lab.connect("owner_a", lab.w.a, lab.w.a1, pages=0)
    assert result.get("error") == "account_unavailable", result
    assert lab.count("connector_connections", provider="synthetic_instagram_public") == 0


def test_the_agency_reader_serves_every_client_but_is_named_only_to_its_own(lab):
    w = lab.w
    lab.reader(client_id=w.a1)
    assert lab.add("owner_a", w.a, w.a2).status_code == 201
    assert lab.worker() == {"observed": 1}
    other = lab.listed("owner_a", w.a, w.a2).json()
    assert other["reader"] == {"state": "connected", "connection_id": None, "account": None}
    assert other["profiles"][0]["state"] == "active"
    # Agency B has no reader: its profile waits for one, and nothing of agency A is visible.
    assert lab.add("owner_b", w.b, w.b1).status_code == 201
    assert lab.worker() == {"reader_missing": 1}
    own = lab.listed("owner_b", w.b, w.b1).json()
    assert own["reader"]["state"] == "missing"
    assert own["profiles"][0]["state"] == "reader_missing"
    assert lab.listed("owner_b", w.a, w.a2).status_code in (403, 404)


def test_roles_and_tenants(lab):
    w = lab.w
    lab.reader()
    added = lab.add("admin", w.a, w.a1)
    assert added.status_code == 201
    profile = added.json()["id"]
    analyst = lab.listed("analyst", w.a, w.a1)
    assert analyst.status_code == 200
    assert analyst.json()["profiles"][0]["actions"] == {"read": False, "remove": False}
    assert analyst.json()["limits"]["agency_used"] is None
    assert lab.listed("owner_a", w.a, w.a1).json()["limits"]["agency_used"] == 1
    assert lab.listed("viewer", w.a, w.a1).status_code == 200
    for name, agency, client_id in (
        ("analyst", w.a, w.a2),
        ("viewer", w.a, w.a2),
        ("outsider", w.a, w.a1),
    ):
        assert lab.listed(name, agency, client_id).status_code in (403, 404), name
    for name in ("analyst", "viewer", "outsider"):
        assert lab.add(name, w.a, w.a1, "another.brand").status_code in (403, 404), name
        changed = lab.browser(name)
        assert changed.delete(f"{lab.base(w.a, w.a1)}/{profile}").status_code in (403, 404)
        assert changed.post(f"{lab.base(w.a, w.a1)}/{profile}/read").status_code in (403, 404)
    # Another agency's client never resolves a profile of this one.
    assert lab.browser("owner_b").get(f"{lab.base(w.b, w.b1)}/{profile}").status_code == 404


def test_usernames_duplicates_and_limits(lab, monkeypatch):
    w = lab.w
    for bad in ("", "has space", "x" * 31, "semi;colon", "@at.sign"):
        assert lab.add("owner_a", w.a, w.a1, bad).status_code == 422, bad
    assert lab.add("owner_a", w.a, w.a1, "Brand.One").status_code == 201
    duplicate = lab.add("owner_a", w.a, w.a1, "brand.one")
    assert (duplicate.status_code, duplicate.json()) == (409, {"error": "profile_exists"})
    for index in range(2, service.CLIENT_LIMIT + 1):
        assert lab.add("owner_a", w.a, w.a1, f"brand.{index}").status_code == 201
    full = lab.add("owner_a", w.a, w.a1, "brand.eleven")
    assert (full.status_code, full.json()) == (409, {"error": "profile_limit_reached"})
    # The same username on another client is another profile.
    assert lab.add("owner_a", w.a, w.a2, "brand.one").status_code == 201
    monkeypatch.setattr(service, "AGENCY_LIMIT", service.CLIENT_LIMIT + 2)
    assert lab.add("owner_a", w.a, w.a2, "brand.two").status_code == 201
    agency_full = lab.add("owner_a", w.a, w.a2, "brand.three")
    assert agency_full.json() == {"error": "profile_limit_reached"}
    assert lab.add("owner_b", w.b, w.b1, "brand.one").status_code == 201


def test_one_manual_read_per_hour_while_a_reader_is_connected(lab):
    w = lab.w
    profile = lab.add("owner_a", w.a, w.a1).json()["id"]
    url = f"{lab.base(w.a, w.a1)}/{profile}/read"
    missing = lab.browser("owner_a").post(url)
    assert (missing.status_code, missing.json()) == (409, {"error": "reader_missing"})
    lab.reader()
    assert lab.worker() == {"observed": 1}
    asked = lab.browser("owner_a").post(url)
    assert asked.status_code == 202, asked.text
    assert asked.json()["actions"]["read"] is False and asked.json()["read_available_at"]
    again = lab.browser("owner_a").post(url)
    assert (again.status_code, again.json()) == (429, {"error": "read_too_soon"})
    assert 1 <= int(again.headers["Retry-After"]) <= 3601
    assert lab.worker() == {"observed": 1}
    with Session(lab.w.db.migration) as session, session.begin():
        session.execute(
            update(PublicProfile).values(manual_read_at=now_utc() - timedelta(minutes=61))
        )
    assert lab.browser("owner_a").post(url).status_code == 202


def test_removal_deletes_every_row_and_is_audited(lab):
    w = lab.w
    lab.reader()
    profile = lab.add("owner_a", w.a, w.a1).json()["id"]
    assert lab.worker() == {"observed": 1}
    assert all(lab.count(table) for table in PUBLIC_TABLES)
    removed = lab.browser("owner_a").delete(f"{lab.base(w.a, w.a1)}/{profile}")
    assert removed.status_code == 204
    assert [lab.count(table) for table in PUBLIC_TABLES] == [0, 0, 0, 0]
    assert lab.browser("owner_a").delete(f"{lab.base(w.a, w.a1)}/{profile}").status_code == 404
    with Session(w.db.migration) as session:
        actions = session.scalars(
            select(AuditEvent.action)
            .where(AuditEvent.resource_type == "public_profile")
            .order_by(AuditEvent.occurred_at)
        ).all()
    assert actions == ["public_profile.added", "public_profile.removed"]


def test_unavailable_accounts_and_a_changed_account_behind_a_username(lab):
    w = lab.w
    lab.reader()
    lab.add("owner_a", w.a, w.a1)
    assert lab.worker() == {"observed": 1}
    lab.twin.define_profile(BRAND, account_id="17841400000000901", unavailable=True)
    assert lab.worker(now=now_utc() + timedelta(days=1, minutes=1)) == {"unavailable": 1}
    found = lab.listed("owner_a", w.a, w.a1).json()["profiles"][0]
    # The earlier observation stays until it expires; the state says the account is gone.
    assert found["state"] == "unavailable" and found["latest"]["followers"]["value"] == 1200
    lab.twin.define_profile(BRAND, account_id="17841400000000902", followers=5)
    assert lab.worker(now=now_utc() + timedelta(days=2, minutes=2)) == {"observed": 1}
    # Another account now holds the username: the first account's data is gone, its posts and
    # their earlier counts included (the merge review's mutation sample, S4).
    assert lab.count("public_profile_observations") == 1
    assert lab.count("public_media") == 2 and lab.count("public_media_observations") == 2
    assert _profile(lab).external_id == "17841400000000902"


# R029-02: a live answer with a value migration 0036 refuses (a permalink outside instagram.com,
# a media ID longer than 24 digits) is read within the stored rules: the post is kept without
# its permalink, the unusable one is skipped, and the worker's pass completes.
def test_a_live_answer_outside_the_stored_rules_does_not_fail_the_pass(lab):
    w = lab.w
    lab.reader()
    lab.add("owner_a", w.a, w.a1)
    odd = post("18000000000000001")
    odd["permalink"] = "https://xinstagram.com/p/1/"
    body = {"business_discovery": public_profile(media=[odd, post("9" * 25)]), "id": READER}
    calls = []

    def graph(method, url, form=None):
        calls.append(url)
        return Reply(200, body, {})

    live = InstagramPublicProvider("1000000000000888", "synthetic", "2", transport=graph)
    registry = {"synthetic_instagram_public": live}
    assert service.read_public_profiles(w.db.runtime, lab.config, registry) == {"observed": 1}
    assert len(calls) == 1
    with Session(w.db.migration) as session:
        stored = session.scalars(select(PublicMedia)).all()
    assert [(item.media_id, item.permalink) for item in stored] == [("18000000000000001", None)]
    assert _profile(lab).state == "active"


def test_a_rate_limit_defers_the_providers_reads_in_the_pass(lab):
    w = lab.w
    lab.reader()
    lab.add("owner_a", w.a, w.a1, "first.brand")
    lab.add("owner_a", w.a, w.a1, "second.brand")
    lab.twin.set_behavior("discover_script", "rate_limited")
    before = len(lab.twin.calls())
    assert lab.worker() == {"deferred": 2}
    assert len(lab.twin.calls()) == before + 1
    for name in ("first.brand", "second.brand"):
        row = _profile(lab, name)
        assert row.last_outcome == "deferred"
        assert row.next_read_at >= now_utc() + timedelta(minutes=14)


def test_an_expired_or_refused_reader_needs_reconnecting(lab):
    w = lab.w
    connection = lab.reader()
    profile = lab.add("owner_a", w.a, w.a1).json()["id"]
    with Session(w.db.migration) as session, session.begin():
        session.execute(
            update(ConnectorTokenSecret)
            .where(ConnectorTokenSecret.connection_id == connection)
            .values(provider_expires_at=now_utc() - timedelta(minutes=1))
        )
    calls = len(lab.twin.calls())
    assert lab.worker() == {"reader_reconnect": 1}
    assert len(lab.twin.calls()) == calls
    with Session(w.db.migration) as session:
        row = session.get(ConnectorConnection, connection)
        assert (row.status, row.status_reason) == ("reconnect_required", "credential_expired")
    found = lab.listed("owner_a", w.a, w.a1).json()
    assert found["reader"]["state"] == "reconnect_required"
    assert found["profiles"][0]["state"] == "reader_reconnect_required"
    refused = lab.browser("owner_a").post(f"{lab.base(w.a, w.a1)}/{profile}/read")
    assert refused.json() == {"error": "reader_reconnect_required"}
    # A refused token found by a read does the same.
    second = lab.reader(client_id=w.a2)
    lab.twin.set_behavior("discover_script", "unauthorized")
    assert lab.worker(now=now_utc() + timedelta(hours=2)) == {"reader_reconnect": 1}
    with Session(w.db.migration) as session:
        assert session.get(ConnectorConnection, second).status == "reconnect_required"


def test_retention_deletes_old_observations_and_posts(lab, lifecycle_engine, lifecycle_settings):
    w = lab.w
    lab.reader()
    lab.add("owner_a", w.a, w.a1)
    assert lab.worker() == {"observed": 1}
    old = now_utc() - timedelta(days=400)
    assert lab.worker(now=old + timedelta(days=1)) == {}
    with w.db.migration.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO public_profile_observations (id, agency_id, client_id, profile_id, "
                "observed_on, observed_at, followers_count, followers_state, follows_count, "
                "follows_state, media_count, media_state) SELECT gen_random_uuid(), agency_id, "
                "client_id, id, CAST(:day AS date), :at, 1, 'observed', NULL, 'not_returned', "
                "1, 'observed' FROM public_profiles"
            ),
            {"day": old.date(), "at": old},
        )
        connection.execute(
            text("UPDATE public_media SET last_seen_at = :at WHERE media_id = '18000000000000001'"),
            {"at": old},
        )
    assert lab.count("public_profile_observations") == 2 and lab.count("public_media") == 2
    result = run_lifecycle(lifecycle_engine, lifecycle_settings)
    assert result["deleted"]["public_profile_observations"] == 1
    assert result["deleted"]["public_media"] == 1
    assert lab.count("public_profile_observations") == 1
    assert lab.count("public_media") == 1 and lab.count("public_media_observations") == 1
    assert lab.count("public_profiles") == 1


def test_reads_write_nothing_about_people_consent_events_ledger_or_attribution(lab):
    w = lab.w
    before = {table: lab.count(table) for table in UNTOUCHED}
    lab.reader()
    lab.add("owner_a", w.a, w.a1)
    assert lab.worker() == {"observed": 1}
    assert lab.worker(now=now_utc() + timedelta(days=1, minutes=1)) == {"observed": 1}
    assert {table: lab.count(table) for table in UNTOUCHED} == before


def test_archived_clients_and_inactive_readers_are_not_read(lab):
    w = lab.w
    lab.reader(client_id=w.a1)
    lab.add("owner_a", w.a, w.a2)
    with Session(w.db.migration) as session, session.begin():
        session.execute(
            text("UPDATE client_workspaces SET status = 'archived' WHERE id = :c"), {"c": w.a2}
        )
    assert lab.worker() == {}
    with Session(w.db.migration) as session, session.begin():
        session.execute(
            text("UPDATE client_workspaces SET status = 'active' WHERE id = :c"), {"c": w.a2}
        )
        session.execute(
            text("UPDATE client_workspaces SET status = 'archived' WHERE id = :c"), {"c": w.a1}
        )
    # The only reader is on an archived client, so the agency has no reader to use.
    assert lab.worker() == {"reader_missing": 1}


def test_the_downgrade_refuses_stored_public_profile_state(lab):
    lab.add("owner_a", lab.w.a, lab.w.a1)
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with pytest.raises(RuntimeError, match="public profile"):
        command.downgrade(config, "0035_shopify_commerce")
