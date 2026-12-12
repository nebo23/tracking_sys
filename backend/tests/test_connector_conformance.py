"""Every adapter and its synthetic twin pass the provider conformance kit (021-H1, HE-04).

The declaration checks run for every entry of the provider manifest; the behavior checks run
for every adapter through its in-memory stand-in (tests/connector_kit.py). No case contacts a
provider.
"""

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from calendly_api import CLIENT_ID as CALENDLY_CLIENT
from calendly_api import CLIENT_SECRET as CALENDLY_SECRET
from calendly_api import CODE as CALENDLY_CODE
from calendly_api import USER_URI as CALENDLY_USER
from calendly_api import FakeCalendly
from connector_kit import (
    REDIRECT,
    STATE,
    Subject,
    behavior_checks,
    declaration_checks,
    manifest_ids,
)
from discovery_graph import APP_ID as PUBLIC_APP_ID
from discovery_graph import APP_SECRET as PUBLIC_SECRET
from discovery_graph import CODE as PUBLIC_CODE
from discovery_graph import CONFIG_ID as PUBLIC_CONFIG_ID
from discovery_graph import DiscoveryGraph, public_profile
from gohighlevel_api import APPOINTMENT as GHL_APPOINTMENT
from gohighlevel_api import CLIENT_ID as GHL_CLIENT
from gohighlevel_api import CLIENT_SECRET as GHL_SECRET
from gohighlevel_api import CODE as GHL_CODE
from gohighlevel_api import COMPANY_CODE as GHL_COMPANY_CODE
from gohighlevel_api import LOCATION as GHL_LOCATION
from gohighlevel_api import OPPORTUNITY as GHL_OPPORTUNITY
from gohighlevel_api import FakeHighLevel
from instagram_graph import APP_ID, APP_SECRET, USER_ID, FakeGraph
from meta_graph import APP_ID as META_APP_ID
from meta_graph import APP_SECRET as META_SECRET
from meta_graph import CODE as META_CODE
from meta_graph import CONFIG_ID, MetaGraph
from pydantic import SecretStr
from shopify_admin import SHOP, FakeShopify, order, orders_reply, shop_reply, token_reply
from shopify_admin import transaction as store_transaction
from typeform_api import ACCOUNT as TYPEFORM_ACCOUNT
from typeform_api import CLIENT_ID as TYPEFORM_CLIENT
from typeform_api import CLIENT_SECRET as TYPEFORM_SECRET
from typeform_api import CODE as TYPEFORM_CODE
from typeform_api import FORM as TYPEFORM_FORM
from typeform_api import FakeTypeform
from youtube_api import CLIENT_ID, CLIENT_SECRET, FakeYouTube

from app.commerce import salla_api, woocommerce_api, zid_api
from app.commerce import shopify_api as api
from app.config import Settings
from app.connectors import meta_ads
from app.connectors.calendly import CalendlyProvider
from app.connectors.gohighlevel import GoHighLevelProvider
from app.connectors.instagram import InstagramProvider, Reply
from app.connectors.instagram_public import InstagramPublicProvider
from app.connectors.manifest import MANIFESTS
from app.connectors.meta_ads import MetaAdsProvider, MetaCapiProvider
from app.connectors.salla import SallaProvider
from app.connectors.shopify import Reply as StoreReply
from app.connectors.shopify import ShopifyProvider
from app.connectors.synthetic import WEBHOOK_HEADER, SyntheticProvider
from app.connectors.synthetic_calendly import SyntheticCalendlyProvider, user_uri
from app.connectors.synthetic_gohighlevel import SyntheticGoHighLevelProvider
from app.connectors.synthetic_instagram import SyntheticInstagramProvider
from app.connectors.synthetic_instagram_public import SyntheticInstagramPublicProvider
from app.connectors.synthetic_meta_ads import SyntheticMetaAdsProvider
from app.connectors.synthetic_meta_capi import SyntheticMetaCapiProvider
from app.connectors.synthetic_salla import AUTHORIZE_BASE as SALLA_TWIN_AUTHORIZE
from app.connectors.synthetic_salla import CLIENT_ID as SALLA_CLIENT
from app.connectors.synthetic_salla import SyntheticSallaProvider
from app.connectors.synthetic_shopify import SyntheticShopifyProvider
from app.connectors.synthetic_typeform import SyntheticTypeformProvider
from app.connectors.synthetic_woocommerce import SyntheticWooCommerceProvider
from app.connectors.synthetic_youtube import SyntheticYouTubeProvider
from app.connectors.synthetic_zid import AUTHORIZE_BASE as ZID_TWIN_AUTHORIZE
from app.connectors.synthetic_zid import CLIENT_ID as ZID_CLIENT
from app.connectors.synthetic_zid import SyntheticZidProvider
from app.connectors.typeform import TypeformProvider
from app.connectors.woocommerce import WooCommerceProvider
from app.connectors.youtube import Reply as GoogleReply
from app.connectors.youtube import YouTubeProvider
from app.connectors.zid import ZidProvider

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
AD_ACCOUNT, DATASET, ZONE = "act_5550001", "7770001", "America/New_York"


@pytest.fixture
def every_switch_on(settings: Settings, tmp_path) -> Settings:
    base = settings.model_dump() | {"cookie_secure": False}
    return Settings(
        _env_file=None,
        **(
            base
            | {
                "connector_synthetic_state": tmp_path / "kit.sqlite3",
                "connector_instagram_enabled": True,
                "instagram_app_id": APP_ID,
                "instagram_app_secret": SecretStr(APP_SECRET),
                "connector_youtube_enabled": True,
                "youtube_client_id": CLIENT_ID,
                "youtube_client_secret": SecretStr(CLIENT_SECRET),
                "connector_meta_ads_enabled": True,
                "meta_ads_app_id": META_APP_ID,
                "meta_ads_app_secret": SecretStr(META_SECRET),
                "meta_ads_config_id": CONFIG_ID,
                "connector_shopify_enabled": True,
                "shopify_client_id": "syntheticclient1",
                "shopify_client_secret": SecretStr(STORE_SECRET),
                "connector_instagram_public_enabled": True,
                "instagram_public_app_id": PUBLIC_APP_ID,
                "instagram_public_app_secret": SecretStr(PUBLIC_SECRET),
                "instagram_public_config_id": PUBLIC_CONFIG_ID,
                "connector_typeform_enabled": True,
                "typeform_client_id": TYPEFORM_CLIENT,
                "typeform_client_secret": SecretStr(TYPEFORM_SECRET),
                "connector_calendly_enabled": True,
                "calendly_client_id": CALENDLY_CLIENT,
                "calendly_client_secret": SecretStr(CALENDLY_SECRET),
                "connector_gohighlevel_enabled": True,
                "gohighlevel_client_id": GHL_CLIENT,
                "gohighlevel_client_secret": SecretStr(GHL_SECRET),
                "connector_woocommerce_enabled": True,
                "connector_salla_enabled": True,
                "salla_client_id": SALLA_CLIENT,
                "salla_client_secret": SecretStr("kit-salla-client-secret"),
                "salla_webhook_secret": SecretStr("kit-salla-webhook-secret"),
                "connector_zid_enabled": True,
                "zid_client_id": ZID_CLIENT,
                "zid_client_secret": SecretStr("kit-zid-client-secret"),
            }
        ),
    )


@pytest.mark.parametrize("provider", manifest_ids())
def test_every_manifest_entry_passes_the_declaration_checks(provider, every_switch_on) -> None:
    entry = next(item for item in MANIFESTS if item.provider == provider)
    declaration_checks(entry, every_switch_on)


# ------------------------------------------------------------------- the subjects --


def _synthetic(tmp_path) -> Subject:
    provider = SyntheticProvider(tmp_path / "synthetic.sqlite3")
    provider.set_behavior("page_size", "1")
    return Subject(
        "synthetic",
        provider,
        consent=lambda url: provider.approve(url, "kit-account-1", "Kit account"),
        refuse=lambda: "syn_code_never_issued",
        throttle=lambda: provider.set_behavior("fetch_script", "rate_limited:30"),
        streams=("objects",),
        webhook=(
            json.dumps({"event_id": "kit-event-1", "account_id": "kit-account-1"}).encode(),
            lambda body: {WEBHOOK_HEADER: provider.sign_delivery(body, int(time.time()))},
        ),
    )


def _synthetic_instagram(tmp_path) -> Subject:
    provider = SyntheticInstagramProvider(tmp_path / "synthetic-instagram.sqlite3")
    return Subject(
        "synthetic_instagram",
        provider,
        consent=lambda url: provider.approve(url, "kit-account-1", "kit.studio"),
        refuse=lambda: "syn_code_never_issued",
        throttle=lambda: provider.set_behavior("fetch_script", "rate_limited:30"),
        streams=("account", "media"),
        signed_request=(
            lambda: provider.sign_request("kit-account-1", datetime.now(UTC)),
            lambda: provider.sign_request("kit-account-1", datetime.now(UTC), secret="f" * 32),
        ),
    )


def _synthetic_youtube(tmp_path) -> Subject:
    provider = SyntheticYouTubeProvider(tmp_path / "synthetic-youtube.sqlite3")
    return Subject(
        "synthetic_youtube",
        provider,
        consent=lambda url: provider.approve(url, "kit-channel-1", "Kit channel"),
        refuse=lambda: "syn_code_never_issued",
        throttle=lambda: provider.set_behavior("fetch_script", "rate_limited:30"),
        streams=("channel_daily", "videos"),
    )


def _synthetic_meta_ads(tmp_path) -> Subject:
    provider = SyntheticMetaAdsProvider(tmp_path / "synthetic-meta-ads.sqlite3")
    provider.define_account(AD_ACCOUNT, zone=ZONE)
    return Subject(
        "synthetic_meta_ads",
        provider,
        consent=lambda url: provider.approve(url, (AD_ACCOUNT,)),
        refuse=lambda: "syn_code_never_issued",
        throttle=lambda: provider.set_behavior("fetch_script", "rate_limited:30"),
        account=AD_ACCOUNT,
        day_zone=ZONE,
        streams=("account",),
    )


def _synthetic_meta_capi(tmp_path) -> Subject:
    provider = SyntheticMetaCapiProvider(tmp_path / "synthetic-meta-capi.sqlite3")
    provider.define_dataset(DATASET)
    return Subject(
        "synthetic_meta_capi",
        provider,
        consent=lambda url: provider.approve(url, (DATASET,)),
        refuse=lambda: "syn_code_never_issued",
        throttle=lambda: None,
        account=DATASET,
    )


def _synthetic_shopify(tmp_path) -> Subject:
    provider = SyntheticShopifyProvider(tmp_path / "synthetic-shopify.sqlite3")
    shop = "kit-store.myshopify.com"
    provider.define_shop(shop)
    moment = datetime.now(UTC)
    provider.add_sales(
        shop, 1001, 3, start=moment - timedelta(days=2), end=moment - timedelta(hours=1)
    )

    def consent(url: str) -> str:
        query = dict(provider.approve(url))
        provider.verify_callback(tuple(provider.approve(url)), shop)
        return query["code"]

    return Subject(
        "synthetic_shopify",
        provider,
        consent=consent,
        refuse=lambda: "never-issued-code",
        throttle=lambda: provider.set_behavior("fetch_script", "rate_limited:30"),
        account=shop,
        streams=("orders",),
        webhook=(
            b'{"id":1001}',
            lambda body: provider.webhook_headers("orders/updated", shop, body),
        ),
        callback=lambda url: tuple(provider.approve(url)),
    )


def _instagram(tmp_path) -> Subject:
    graph = FakeGraph(lambda: NOW)
    for age in (1, 2, 3):
        graph.post("FEED", timedelta(days=age))
    provider = InstagramProvider(APP_ID, APP_SECRET, transport=graph, clock=lambda: NOW)
    return Subject(
        "instagram",
        provider,
        consent=lambda url: graph.issue_code(),
        refuse=lambda: "never-issued-code#_",
        throttle=lambda: graph.fail_next("", Reply(429, {})),
        streams=("account", "media"),
        # Instagram refreshes a long-lived token only once it is 24 hours old.
        prepare={"refresh": lambda: [graph.age(token, 25) for token in list(graph.tokens)]},
        signed_request=(
            lambda: graph.sign(USER_ID, datetime.now(UTC)),
            lambda: graph.sign(USER_ID, datetime.now(UTC), secret="f" * 32),
        ),
    )


def _youtube(tmp_path) -> Subject:
    api = FakeYouTube()
    provider = YouTubeProvider(CLIENT_ID, CLIENT_SECRET, transport=api, clock=lambda: NOW)
    return Subject(
        "youtube",
        provider,
        consent=api.approve,
        refuse=lambda: "never-issued-code",
        throttle=lambda: api.fail_next(GoogleReply(429, {}, {"retry-after": "30"})),
        streams=("videos",),
    )


def _meta_graph() -> MetaGraph:
    graph = MetaGraph()
    graph.accounts[AD_ACCOUNT] = {
        "name": "Synthetic ad account",
        "currency": "USD",
        "timezone_name": ZONE,
        "account_status": 1,
    }
    graph.datasets[DATASET] = "Synthetic dataset"
    graph.objects = {
        "campaigns": [{"id": "111", "name": "Campaign", "effective_status": "ACTIVE"}],
        "adsets": [],
        "ads": [],
    }
    return graph


def _meta_ads(tmp_path) -> Subject:
    graph = _meta_graph()
    provider = MetaAdsProvider(META_APP_ID, META_SECRET, CONFIG_ID, transport=graph)

    def refuse() -> str:
        graph.fail_next(400, {"error": {"code": 100, "type": "OAuthException"}})
        return "never-issued-code"

    return Subject(
        "meta_ads",
        provider,
        consent=lambda url: META_CODE,
        refuse=refuse,
        throttle=lambda: graph.fail_next(429, {}, {}),
        account=AD_ACCOUNT,
        day_zone=ZONE,
        streams=("account",),
    )


def _meta_capi(tmp_path) -> Subject:
    graph = _meta_graph()
    provider = MetaCapiProvider(META_APP_ID, META_SECRET, CONFIG_ID, transport=graph)

    def refuse() -> str:
        graph.fail_next(400, {"error": {"code": 100, "type": "OAuthException"}})
        return "never-issued-code"

    return Subject(
        "meta_capi",
        provider,
        consent=lambda url: META_CODE,
        refuse=refuse,
        throttle=lambda: None,
        account=DATASET,
    )


# 021-IG-P (D-122): the public-profile reader and its stand-in.
def _synthetic_instagram_public(tmp_path) -> Subject:
    provider = SyntheticInstagramPublicProvider(tmp_path / "synthetic-public.sqlite3")
    provider.define_profile("kit.public", follows=None)
    provider.add_media("kit.public", "18000000000000011", likes=None)
    provider.add_media("kit.public", "18000000000000012", product="REELS", views=500)
    return Subject(
        "synthetic_instagram_public",
        provider,
        consent=lambda url: provider.approve(url, "17841400000000777", "kit.reader"),
        refuse=lambda: "syn_public_code_never_issued",
        throttle=lambda: provider.set_behavior("discover_script", "rate_limited"),
        public="kit.public",
    )


def _instagram_public(tmp_path) -> Subject:
    graph = DiscoveryGraph()
    graph.profiles["kit.public"] = public_profile()
    provider = InstagramPublicProvider(
        PUBLIC_APP_ID, PUBLIC_SECRET, PUBLIC_CONFIG_ID, transport=graph
    )
    return Subject(
        "instagram_public",
        provider,
        consent=lambda url: PUBLIC_CODE,
        refuse=lambda: "never-issued-code",
        throttle=lambda: graph.fail_next(400, {"error": {"code": 4, "type": "OAuthException"}}),
        public="kit.public",
    )


def _synthetic_typeform(tmp_path) -> Subject:
    provider = SyntheticTypeformProvider(tmp_path / "synthetic-typeform.sqlite3")
    provider.define_form("kit-account", "kitForm1")
    return Subject(
        "synthetic_typeform",
        provider,
        consent=lambda url: provider.approve(url, "kit-account", "Kit Account"),
        refuse=lambda: "syn_tf_code_never_issued",
        throttle=lambda: provider.set_behavior("api_script", "rate_limited"),
        forms="kitForm1",
    )


def _typeform(tmp_path) -> Subject:
    fake = FakeTypeform()
    provider = TypeformProvider(TYPEFORM_CLIENT, TYPEFORM_SECRET, transport=fake, clock=lambda: NOW)
    assert fake.me["user_id"] == TYPEFORM_ACCOUNT
    return Subject(
        "typeform",
        provider,
        consent=lambda url: TYPEFORM_CODE,
        refuse=lambda: "never-issued-code",
        throttle=lambda: fake.fail_next(429, {}, **{"Retry-After": "30"}),
        forms=TYPEFORM_FORM,
    )


def _synthetic_calendly(tmp_path) -> Subject:
    provider = SyntheticCalendlyProvider(tmp_path / "synthetic-calendly.sqlite3")
    return Subject(
        "synthetic_calendly",
        provider,
        consent=lambda url: provider.approve(url, "kit-user", "Kit User"),
        refuse=lambda: "syn_cal_code_never_issued",
        throttle=lambda: provider.set_behavior("api_script", "rate_limited"),
        bookings=user_uri("kit-user"),
    )


def _calendly(tmp_path) -> Subject:
    fake = FakeCalendly()
    provider = CalendlyProvider(CALENDLY_CLIENT, CALENDLY_SECRET, transport=fake, clock=lambda: NOW)
    return Subject(
        "calendly",
        provider,
        consent=lambda url: CALENDLY_CODE,
        refuse=lambda: "never-issued-code",
        throttle=lambda: fake.fail_next(429, {}),
        bookings=CALENDLY_USER,
    )


def _synthetic_gohighlevel(tmp_path) -> Subject:
    provider = SyntheticGoHighLevelProvider(tmp_path / "synthetic-gohighlevel.sqlite3")
    provider.put_opportunity("KitLocation1", "KitOpp1", "KitPipe1", "KitStage1")
    provider.put_appointment("KitLocation1", "KitAppt1", "confirmed", NOW, NOW)
    return Subject(
        "synthetic_gohighlevel",
        provider,
        consent=lambda url: provider.approve(url, "KitLocation1", "Kit Location"),
        refuse=lambda: "syn_ghl_code_never_issued",
        throttle=lambda: provider.set_behavior("api_script", "rate_limited"),
        crm=(
            "KitLocation1",
            "KitOpp1",
            "KitAppt1",
            lambda: provider.approve(
                provider.authorization_url(
                    state="kit", code_challenge=None, redirect_uri="https://x.test/cb", scopes=()
                ),
                "KitCompany1",
                user_type="Company",
            ),
        ),
    )


def _gohighlevel(tmp_path) -> Subject:
    fake = FakeHighLevel()
    provider = GoHighLevelProvider(GHL_CLIENT, GHL_SECRET, transport=fake, clock=lambda: NOW)
    return Subject(
        "gohighlevel",
        provider,
        consent=lambda url: GHL_CODE,
        refuse=lambda: "never-issued-code",
        throttle=lambda: fake.fail_next(429, {}),
        crm=(GHL_LOCATION, GHL_OPPORTUNITY, GHL_APPOINTMENT, lambda: GHL_COMPANY_CODE),
    )


STORE_SECRET = "synthetic-shopify-secret"
WOO_STORE = "https://kit-woo.example/shop"


# A synthetic WooCommerce store with three orders, two of them refunded, inside the default
# 60-day window.
def _woo_store(tmp_path) -> SyntheticWooCommerceProvider:
    store = SyntheticWooCommerceProvider(tmp_path / "synthetic-woocommerce.sqlite3")
    store.define_store(WOO_STORE)
    moment = datetime.now(UTC).replace(microsecond=0)
    for number in range(3):
        at = moment - timedelta(days=2, hours=-number)
        store.add_order(
            WOO_STORE, 101 + number, status="completed", total="150.00", paid_at=at, modified_at=at
        )
    store.add_refund(WOO_STORE, 101, 501, amount="10.00", created_at=moment - timedelta(days=1))
    store.add_refund(WOO_STORE, 102, 502, amount="5.00", created_at=moment - timedelta(hours=5))
    return store


# The key the stand-in store posts for an authorization URL, as the held key Connect exchanges.
def _woo_key(store: SyntheticWooCommerceProvider, url: str) -> str:
    approval = store.approve(url)
    assert approval.body is not None
    data = json.loads(approval.body)
    return f"{data['consumer_key']}:{data['consumer_secret']}"


def _synthetic_woocommerce(tmp_path) -> Subject:
    store = _woo_store(tmp_path)
    return Subject(
        "synthetic_woocommerce",
        store,
        consent=lambda url: _woo_key(store, url),
        refuse=lambda: "not-a-key",
        throttle=lambda: store.set_behavior("fetch_script", "rate_limited:30"),
        account=WOO_STORE,
        streams=("orders",),
    )


# The live adapter reads the synthetic store's REST stand-in as its transport; a throttle makes
# the next read answer 429.
def _woocommerce(tmp_path) -> Subject:
    store = _woo_store(tmp_path)
    throttled: list[bool] = []

    def transport(address, resource, query, authorization):
        if throttled:
            throttled.clear()
            raise woocommerce_api.http_error(429, "2")
        return store.rest(address, resource, query, authorization)

    provider = WooCommerceProvider(transport=transport)

    def consent(url: str) -> str:
        stand_in = store.authorization_url(
            state=STATE,
            code_challenge=None,
            redirect_uri=REDIRECT,
            scopes=("read",),
            account=WOO_STORE,
        )
        return _woo_key(store, stand_in)

    return Subject(
        "woocommerce",
        provider,
        consent=consent,
        refuse=lambda: "not-a-key",
        throttle=lambda: throttled.append(True),
        account=WOO_STORE,
        streams=("orders",),
    )


SALLA_STORE = "1305146709"


# A synthetic Salla demo store with 31 orders updated within the last day: two list pages of
# an hourly pass (30 orders a page), so the kit also resumes a cursor.
def _salla_store(tmp_path) -> SyntheticSallaProvider:
    store = SyntheticSallaProvider(tmp_path / "synthetic-salla.sqlite3")
    store.define_store(SALLA_STORE, name="Kit Salla Store", kind="demo")
    moment = datetime.now(UTC).replace(microsecond=0)
    store.add_orders(
        SALLA_STORE,
        218100001,
        31,
        start=moment - timedelta(days=1),
        end=moment - timedelta(hours=1),
    )
    return store


# The stand-in's consent page approves an authorization URL of the twin or of the live adapter
# (whose consent page is Salla's) and returns the code of the callback query.
def _salla_code(store: SyntheticSallaProvider, url: str) -> str:
    if url.startswith(salla_api.AUTHORIZE_URL):
        url = SALLA_TWIN_AUTHORIZE + url[len(salla_api.AUTHORIZE_URL) :]
    return dict(store.approve(url, store=SALLA_STORE))["code"]


def _salla_webhook(store: SyntheticSallaProvider):
    body, _ = store.delivery("order.updated", SALLA_STORE, {"id": 218100001})
    return body, store.webhook_headers


def _synthetic_salla(tmp_path) -> Subject:
    store = _salla_store(tmp_path)
    return Subject(
        "synthetic_salla",
        store,
        consent=lambda url: _salla_code(store, url),
        refuse=lambda: "ssa_code_never_issued",
        throttle=lambda: store.set_behavior("fetch_script", "rate_limited:30"),
        streams=("orders",),
        webhook=_salla_webhook(store),
    )


# The live adapter reads the synthetic store's HTTP stand-in as its transport, with the twin's
# client and webhook secrets; a throttle makes the next list read answer 429.
def _salla(tmp_path) -> Subject:
    store = _salla_store(tmp_path)
    provider = SallaProvider(
        SALLA_CLIENT,
        store.client_secret(),
        store.webhook_secret(),
        transport=store.answer,
        clock=store.now,
        pause=lambda seconds: None,
    )
    return Subject(
        "salla",
        provider,
        consent=lambda url: _salla_code(store, url),
        refuse=lambda: "ssa_code_never_issued",
        throttle=lambda: store.set_behavior("fetch_script", "rate_limited:30"),
        streams=("orders",),
        webhook=_salla_webhook(store),
    )


ZID_STORE = "556677"


# A synthetic Zid store with 130 orders updated within the last day: the hourly pass finds its
# window full and splits it, so the kit also resumes a cursor.
def _zid_store(tmp_path) -> SyntheticZidProvider:
    store = SyntheticZidProvider(tmp_path / "synthetic-zid.sqlite3", REDIRECT)
    store.define_store(ZID_STORE, title="Kit Zid Store")
    moment = datetime.now(UTC).replace(microsecond=0)
    store.add_orders(
        ZID_STORE, 100001, 130, start=moment - timedelta(hours=23), end=moment - timedelta(hours=1)
    )
    return store


def _zid_code(store: SyntheticZidProvider, url: str) -> str:
    if url.startswith(zid_api.AUTHORIZE_URL):
        url = ZID_TWIN_AUTHORIZE + url[len(zid_api.AUTHORIZE_URL) :]
    return dict(store.approve(url, store=ZID_STORE))["code"]


def _zid_subject(name: str, store: SyntheticZidProvider, provider) -> Subject:
    return Subject(
        name,
        provider,
        consent=lambda url: _zid_code(store, url),
        refuse=lambda: "szd_code_never_issued",
        throttle=lambda: store.set_behavior("fetch_script", "rate_limited:30"),
        streams=("orders",),
    )


def _synthetic_zid(tmp_path) -> Subject:
    store = _zid_store(tmp_path)
    return _zid_subject("synthetic_zid", store, store)


# The live adapter reads the synthetic store's HTTP stand-in as its transport.
def _zid(tmp_path) -> Subject:
    store = _zid_store(tmp_path)
    provider = ZidProvider(
        ZID_CLIENT,
        store.client_secret(),
        REDIRECT,
        transport=store.answer,
        clock=store.now,
        pause=lambda seconds: None,
    )
    return _zid_subject("zid", store, provider)


# The query Shopify sends to the redirect URI: the code, host, shop, state and timestamp, signed
# with the client secret over the sorted pairs (fact sheet section 3).
def _signed_callback(url: str) -> tuple[tuple[str, str], ...]:
    state = parse_qs(urlsplit(url).query)["state"][0]
    items = [
        ("code", "abc"),
        ("host", "aG9zdA"),
        ("shop", SHOP),
        ("state", state),
        ("timestamp", "1"),
    ]
    message = "&".join(f"{key}={value}" for key, value in sorted(items))
    digest = hmac.new(STORE_SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()
    return (*items, ("hmac", digest))


def _shopify(tmp_path) -> Subject:
    fake = FakeShopify()
    provider = ShopifyProvider("syntheticclient1", STORE_SECRET, transport=fake, clock=lambda: NOW)
    page = order(1001, [store_transaction(1)])

    def consent(url: str) -> str:
        fake.queue(token_reply())
        return "synthetic-store-code"

    def refuse() -> str:
        fake.queue(StoreReply(400, {"error": "invalid_request"}))
        return "never-issued-code"

    return Subject(
        "shopify",
        provider,
        consent=consent,
        refuse=refuse,
        throttle=lambda: fake.queue(StoreReply(429, {}, {"Retry-After": "2"})),
        account=SHOP,
        streams=("orders",),
        webhook=(
            b'{"id":820982911946154508}',
            lambda body: {
                "x-shopify-topic": "orders/updated",
                "x-shopify-hmac-sha256": api.webhook_digest(body, STORE_SECRET),
                "x-shopify-shop-domain": SHOP,
                "x-shopify-webhook-id": "b54557e4-bdd9-4b37-8a5f-bf7d70bcd043",
            },
        ),
        callback=_signed_callback,
        prepare={
            "describe": lambda: fake.queue(shop_reply()),
            "refresh": lambda: fake.queue(token_reply("shpat_synthetic_access_2")),
            "page": lambda: fake.queue(orders_reply([page])),
            "revoke": lambda: fake.queue(
                StoreReply(
                    200,
                    {
                        "data": {
                            "appUninstall": {"app": {"id": "gid://shopify/App/1"}, "userErrors": []}
                        }
                    },
                )
            ),
        },
    )


SUBJECTS = {
    "synthetic": _synthetic,
    "synthetic_instagram": _synthetic_instagram,
    "synthetic_youtube": _synthetic_youtube,
    "synthetic_meta_ads": _synthetic_meta_ads,
    "synthetic_meta_capi": _synthetic_meta_capi,
    "synthetic_shopify": _synthetic_shopify,
    "synthetic_instagram_public": _synthetic_instagram_public,
    "synthetic_typeform": _synthetic_typeform,
    "synthetic_calendly": _synthetic_calendly,
    "synthetic_gohighlevel": _synthetic_gohighlevel,
    "synthetic_woocommerce": _synthetic_woocommerce,
    "synthetic_salla": _synthetic_salla,
    "synthetic_zid": _synthetic_zid,
    "instagram": _instagram,
    "youtube": _youtube,
    "meta_ads": _meta_ads,
    "meta_capi": _meta_capi,
    "shopify": _shopify,
    "instagram_public": _instagram_public,
    "typeform": _typeform,
    "calendly": _calendly,
    "gohighlevel": _gohighlevel,
    "woocommerce": _woocommerce,
    "salla": _salla,
    "zid": _zid,
}


def test_every_manifest_provider_has_a_conformance_subject() -> None:
    assert set(SUBJECTS) == set(manifest_ids())


@pytest.mark.parametrize("provider", list(SUBJECTS))
def test_every_adapter_passes_the_behavior_checks(provider, tmp_path) -> None:
    subject = SUBJECTS[provider](tmp_path)
    assert subject.provider.capability.provider == provider
    behavior_checks(subject)


def test_the_kit_catches_an_adapter_that_reports_an_undeclared_metric(tmp_path) -> None:
    subject = _synthetic(tmp_path)
    original = subject.provider.fetch_page

    def leaky(*args, **kwargs):
        page = original(*args, **kwargs)
        record = page.records[0]
        changed = type(record)(
            record.provider_object_id,
            record.observed_at,
            {**record.metrics, "undeclared_metric": 1},
        )
        return type(page)(
            (changed, *page.records[1:]), page.next_cursor, page.covered_from, page.complete_through
        )

    subject.provider.fetch_page = leaky
    with pytest.raises(AssertionError, match="undeclared_metric"):
        behavior_checks(subject)


def test_meta_module_is_the_one_the_manifest_builds() -> None:
    assert meta_ads.MetaAdsProvider is MetaAdsProvider
