"""The Instagram public-profile reader and its stand-in (specification 021-IG-P, D-122).

Fixture tests against the in-memory Graph of tests/discovery_graph.py, built from the fact sheet's
shapes; no case contacts Meta. Verification plan cases (entry review section 4): a reader without
a linked Page is refused, a missing or age-gated account is unavailable, hidden likes or views
are hidden and never 0, an absent follows_count is not_returned, and X-App-Usage at 80 percent
defers.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from discovery_graph import (
    APP_ID,
    APP_SECRET,
    CODE,
    CONFIG_ID,
    READER_ID,
    READER_NAME,
    SCOPES,
    TOKEN,
    DiscoveryGraph,
    post,
    public_profile,
    reel,
)

from app.connectors.contracts import ErrorKind, ProviderError
from app.connectors.instagram_public import (
    CAPABILITY,
    MEDIA_LIMIT,
    InstagramPublicProvider,
    discovery_fields,
    valid_username,
)
from app.connectors.synthetic_instagram_public import SyntheticInstagramPublicProvider

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
REDIRECT = "https://localhost/connectors/oauth/callback"
# The fields Business Discovery is asked for: the allowlist of IP-3, nothing else.
ALLOWED = {
    "id",
    "followers_count",
    "follows_count",
    "media_count",
    "media_type",
    "media_product_type",
    "timestamp",
    "permalink",
    "like_count",
    "comments_count",
    "view_count",
}


def _reader(graph: DiscoveryGraph) -> InstagramPublicProvider:
    return InstagramPublicProvider(
        APP_ID, APP_SECRET, CONFIG_ID, transport=graph, clock=lambda: NOW
    )


def _grant(graph: DiscoveryGraph):
    return _reader(graph).exchange(code=CODE, code_verifier=None, redirect_uri=REDIRECT)


def test_the_login_is_facebook_login_for_business_with_the_reader_configuration() -> None:
    url = _reader(DiscoveryGraph()).authorization_url(
        state="state-1", code_challenge=None, redirect_uri=REDIRECT, scopes=CAPABILITY.scopes
    )
    parts = urlsplit(url)
    query = {key: values[0] for key, values in parse_qs(parts.query).items()}
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == (
        "https://www.facebook.com/v27.0/dialog/oauth"
    )
    assert query == {
        "client_id": APP_ID,
        "redirect_uri": REDIRECT,
        "state": "state-1",
        "config_id": CONFIG_ID,
        "response_type": "code",
    }
    assert CAPABILITY.reader and not CAPABILITY.stream_specs() and CAPABILITY.pkce is None
    assert set(CAPABILITY.scopes) == set(SCOPES) and CAPABILITY.require_all_scopes


def test_the_exchange_keeps_the_long_lived_token_and_the_one_professional_account() -> None:
    graph = DiscoveryGraph()
    grant = _grant(graph)
    assert (grant.access_token, grant.refresh_token) == (TOKEN, None)
    assert (grant.external_account_id, grant.account_label) == (READER_ID, READER_NAME)
    assert grant.refusal is None and set(grant.scopes) == set(SCOPES)
    assert grant.access_expires_at == NOW + timedelta(seconds=graph.expires_in)
    assert grant.account_kind is None
    assert graph.paths() == [
        "oauth/access_token",
        "oauth/access_token",
        "debug_token",
        "me/accounts",
    ]
    exchange = graph.requests[1].query
    assert exchange["grant_type"] == "fb_exchange_token" and exchange["fb_exchange_token"]
    assert TOKEN not in repr(grant) and APP_SECRET not in repr(_reader(graph))


@pytest.mark.parametrize(
    ("pages", "refusal"),
    [
        ([], "no_professional_account"),
        ([None], "no_professional_account"),
        ([{"id": READER_ID}, {"id": "17841400000000556"}], "several_accounts"),
        ([{"id": "not-numeric"}], "no_professional_account"),
    ],
)
def test_a_reader_without_exactly_one_linked_professional_account_is_refused(
    pages, refusal
) -> None:
    graph = DiscoveryGraph(pages=pages)
    grant = _grant(graph)
    assert grant.refusal == refusal and grant.external_account_id == ""


def test_a_refused_code_or_a_token_of_another_app_ends_the_connect() -> None:
    reader = _reader(DiscoveryGraph())
    with pytest.raises(ProviderError) as refused:
        reader.exchange(code="never-issued", code_verifier=None, redirect_uri=REDIRECT)
    assert (refused.value.kind, refused.value.provider_code) == (
        ErrorKind.PERMANENT,
        "invalid_grant",
    )
    graph = DiscoveryGraph()
    graph.queued = []
    other = InstagramPublicProvider("1000000000000999", APP_SECRET, CONFIG_ID, transport=graph)
    with pytest.raises(ProviderError):
        other.exchange(code=CODE, code_verifier=None, redirect_uri=REDIRECT)


def test_a_connect_is_not_refused_for_high_usage_alone() -> None:
    graph = DiscoveryGraph()
    reader = _reader(graph)
    usage = {"x-app-usage": json.dumps({"call_count": 95, "total_time": 10, "total_cputime": 5})}
    original = graph.__call__

    def busy(method, url, form=None):
        reply = original(method, url, form)
        reply.headers.update(usage)
        return reply

    reader._transport = busy
    assert reader.exchange(code=CODE, code_verifier=None, redirect_uri=REDIRECT).refusal is None


def test_discovery_reads_the_allowlisted_counts_with_their_states() -> None:
    graph = DiscoveryGraph()
    graph.profiles["synthetic.brand"] = public_profile(
        followers=1200,
        follows=None,
        media_count=3,
        media=[
            post("18000000000000001", likes=None),
            reel("18000000000000002", views=None),
            reel("18000000000000003", views=900),
        ],
    )
    found = _reader(graph).discover(TOKEN, READER_ID, "synthetic.brand")
    assert found.state == "observed" and found.account_id == "17841400000000901"
    assert (found.followers.value, found.followers.state) == (1200, "observed")
    # follows_count is not marked public: absent is not_returned, never 0.
    assert (found.follows.value, found.follows.state) == (None, "not_returned")
    assert found.media_count.value == 3
    feed, hidden_reel, seen_reel = found.media
    assert (feed.likes.value, feed.likes.state) == (None, "hidden")
    assert (feed.views.value, feed.views.state) == (None, "not_returned")
    assert feed.comments.value == 3 and feed.product_type == "FEED"
    assert (hidden_reel.views.value, hidden_reel.views.state) == (None, "hidden")
    assert (seen_reel.views.value, seen_reel.views.state) == (900, "observed")
    assert feed.published_at == datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
    assert feed.permalink and feed.permalink.startswith("https://www.instagram.com/p/")


def test_only_the_allowlisted_fields_are_requested() -> None:
    graph = DiscoveryGraph()
    graph.profiles["synthetic.brand"] = public_profile()
    _reader(graph).discover(TOKEN, READER_ID, "synthetic.brand")
    fields = graph.requests[-1].query["fields"]
    assert fields == discovery_fields("synthetic.brand")
    requested = set(re.findall(r"[a-z_]+", fields.split("{", 1)[1])) - {"media", "limit"}
    assert requested == ALLOWED
    for absent in ("caption", "biography", "website", "media_url", "profile_picture_url", "name"):
        assert absent not in requested


def test_at_most_twenty_five_posts_are_kept_and_unusable_ones_are_skipped() -> None:
    graph = DiscoveryGraph()
    items = [post(f"1800000000000{index:04d}") for index in range(30)]
    items[0]["id"] = "not-a-number"
    items[1]["permalink"] = "https://example.test/p/1/"
    graph.profiles["synthetic.brand"] = public_profile(media=items)
    found = _reader(graph).discover(TOKEN, READER_ID, "synthetic.brand")
    assert len(found.media) == MEDIA_LIMIT - 1
    assert found.media[0].permalink is None


# R029-02: only what migration 0036 accepts is kept (its permalink check, IDs of at most 24
# digits, counts within a bigint), so an unusual answer cannot fail the store of a read.
def test_values_the_store_refuses_are_never_kept() -> None:
    graph = DiscoveryGraph()
    items = [post(f"1800000000000{index:04d}") for index in range(7)]
    items[0]["permalink"] = "https://xinstagram.com/p/1/"
    items[1]["permalink"] = "https://www.instagram.com"
    items[2]["permalink"] = "https://WWW.instagram.com/p/1/"
    items[3]["permalink"] = "https://user@www.instagram.com/p/1/"
    items[4]["id"] = "9" * 25
    items[5]["like_count"] = 2**63
    items[6]["comments_count"] = "9" * 20
    graph.profiles["synthetic.brand"] = public_profile(followers=2**63, media=items)
    found = _reader(graph).discover(TOKEN, READER_ID, "synthetic.brand")
    assert [item.permalink for item in found.media[:4]] == [None, None, None, None]
    assert [item.media_id for item in found.media] == [
        item["id"] for index, item in enumerate(items) if index != 4
    ]
    assert (found.media[4].likes.value, found.media[4].likes.state) == (None, "hidden")
    assert (found.media[5].comments.value, found.media[5].comments.state) == (None, "hidden")
    assert (found.followers.value, found.followers.state) == (None, "not_returned")
    assert found.media[5].permalink and found.media[5].permalink.startswith(
        "https://www.instagram.com/p/"
    )
    graph.profiles["long.account"] = public_profile("1" * 25)
    assert _reader(graph).discover(TOKEN, READER_ID, "long.account").state == "unavailable"


@pytest.mark.parametrize("body", [{"id": READER_ID}, {"business_discovery": {"username": "x"}}])
def test_an_answer_without_a_discovered_account_is_unavailable(body) -> None:
    graph = DiscoveryGraph()
    graph.fail_next(200, body)
    found = _reader(graph).discover(TOKEN, READER_ID, "age.gated")
    assert (found.state, found.media) == ("unavailable", ())
    assert found.followers.value is None


def test_an_unknown_or_personal_account_is_unavailable() -> None:
    graph = DiscoveryGraph()
    assert _reader(graph).discover(TOKEN, READER_ID, "no.such.account").state == "unavailable"


@pytest.mark.parametrize("username", ["Upper", "x" * 31, "", "bad name", "semi;colon"])
def test_an_invalid_username_is_unavailable_without_a_call(username) -> None:
    graph = DiscoveryGraph()
    assert _reader(graph).discover(TOKEN, READER_ID, username).state == "unavailable"
    assert graph.requests == [] and not valid_username(username)


def test_app_usage_at_eighty_percent_defers_and_below_reads() -> None:
    graph = DiscoveryGraph()
    graph.profiles["synthetic.brand"] = public_profile()
    reader = _reader(graph)
    original = graph.__call__
    figure = {"value": 80}

    def measured(method, url, form=None):
        reply = original(method, url, form)
        reply.headers["x-app-usage"] = json.dumps({"call_count": figure["value"]})
        return reply

    reader._transport = measured
    with pytest.raises(ProviderError) as deferred:
        reader.discover(TOKEN, READER_ID, "synthetic.brand")
    assert deferred.value.kind is ErrorKind.RATE_LIMITED and deferred.value.retry_after == 900
    figure["value"] = 79
    assert reader.discover(TOKEN, READER_ID, "synthetic.brand").state == "observed"


@pytest.mark.parametrize(
    ("status", "code", "kind"),
    [
        (400, 190, ErrorKind.UNAUTHORIZED),
        (400, 10, ErrorKind.FORBIDDEN),
        (400, 4, ErrorKind.RATE_LIMITED),
        (400, 17, ErrorKind.RATE_LIMITED),
        (429, None, ErrorKind.RATE_LIMITED),
        (500, None, ErrorKind.RETRYABLE),
    ],
)
def test_token_permission_rate_and_server_failures_raise(status, code, kind) -> None:
    graph = DiscoveryGraph()
    graph.fail_next(status, {"error": {"code": code, "type": "OAuthException"}} if code else {})
    with pytest.raises(ProviderError) as raised:
        _reader(graph).discover(TOKEN, READER_ID, "synthetic.brand")
    assert raised.value.kind is kind


def test_a_reader_account_that_is_not_numeric_asks_for_a_reconnect_without_a_call() -> None:
    graph = DiscoveryGraph()
    with pytest.raises(ProviderError) as raised:
        _reader(graph).discover(TOKEN, "../me", "synthetic.brand")
    assert raised.value.kind is ErrorKind.UNAUTHORIZED and graph.requests == []


def test_there_is_no_refresh_or_revocation() -> None:
    reader = _reader(DiscoveryGraph())
    with pytest.raises(ProviderError) as raised:
        reader.refresh("anything")
    assert raised.value.kind is ErrorKind.UNAUTHORIZED
    assert reader.revoke(TOKEN, "access_token") == "unsupported"
    with pytest.raises(ProviderError):
        reader.fetch_page(TOKEN, stream="account")


def test_the_stand_in_answers_like_the_reader(tmp_path) -> None:
    twin = SyntheticInstagramPublicProvider(tmp_path / "public.sqlite3")
    twin.define_profile("synthetic.brand", followers=50, follows=None)
    twin.add_media("synthetic.brand", "18000000000000021", likes=None)
    twin.add_media("synthetic.brand", "18000000000000022", product="REELS", views=None)
    url = twin.authorization_url(
        state="s", code_challenge=None, redirect_uri=REDIRECT, scopes=CAPABILITY.scopes
    )
    grant = twin.exchange(
        code=twin.approve(url, "17841400000000777", "synthetic.reader"),
        code_verifier=None,
        redirect_uri=REDIRECT,
    )
    assert grant.external_account_id == "17841400000000777" and grant.refusal is None
    found = twin.discover(grant.access_token, "17841400000000777", "synthetic.brand")
    assert (found.followers.value, found.follows.state) == (50, "not_returned")
    by_product = {item.product_type: item for item in found.media}
    assert by_product["FEED"].likes.state == "hidden"
    assert by_product["FEED"].views.state == "not_returned"
    assert by_product["REELS"].views.state == "hidden"
    assert twin.discover(grant.access_token, "17841400000000777", "unknown.one").state == (
        "unavailable"
    )
    twin.define_profile("age.gated", unavailable=True)
    assert twin.discover(grant.access_token, "17841400000000777", "age.gated").state == (
        "unavailable"
    )
    with pytest.raises(ProviderError) as other_reader:
        twin.discover(grant.access_token, "17841400000000778", "synthetic.brand")
    assert other_reader.value.kind is ErrorKind.UNAUTHORIZED
    twin.set_behavior("discover_script", "rate_limited,retryable")
    for kind in (ErrorKind.RATE_LIMITED, ErrorKind.RETRYABLE):
        with pytest.raises(ProviderError) as scripted:
            twin.discover(grant.access_token, "17841400000000777", "synthetic.brand")
        assert scripted.value.kind is kind
    unlinked = twin.exchange(
        code=twin.approve(url, "17841400000000779", pages=0),
        code_verifier=None,
        redirect_uri=REDIRECT,
    )
    assert unlinked.refusal == "no_professional_account"
    with pytest.raises(ValueError):
        twin.set_behavior("discover_script", "sometimes")
