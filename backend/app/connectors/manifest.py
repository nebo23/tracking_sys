"""The provider manifest (specification 021-H1, D-120: HE-02 and HE-04).

Every connection provider is declared once, here: its identifier, the family its data belongs
to, the connection lane, its synthetic twin, the operator switch and the provider rules that
gate its registration, how its adapter and its capability are built from the settings, the
account types the person must hold, and whether the operator purge applies to it. The connector
service registers the adapters whose switch is on and whose rules are current
(app.services.connectors.build_providers) and describes every provider to the interface
(provider_catalog). Adding a provider is one entry here, its adapter and synthetic twin, its
policy rows, its reporting family, a constraint-only migration, its strings and its mark
(docs/engineering/connectors.md, "Adding a provider").

The manifest holds no secret and no setting value; build and capability read the settings only
when the service calls them.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.commerce import salla_api, shopify_api, woocommerce_api, zid_api
from app.config import Settings
from app.connectors import (
    calendly,
    gohighlevel,
    instagram,
    instagram_public,
    meta_ads,
    salla,
    synthetic,
    synthetic_calendly,
    synthetic_gohighlevel,
    synthetic_instagram,
    synthetic_instagram_public,
    synthetic_meta_ads,
    synthetic_meta_capi,
    synthetic_salla,
    synthetic_typeform,
    synthetic_youtube,
    synthetic_zid,
    typeform,
    youtube,
    zid,
)
from app.connectors.contracts import Capability, ConnectorProvider
from app.connectors.shopify import ShopifyProvider
from app.connectors.synthetic_shopify import SyntheticShopifyProvider
from app.connectors.synthetic_shopify import capability as store_capability
from app.connectors.synthetic_woocommerce import SyntheticWooCommerceProvider
from app.connectors.synthetic_woocommerce import capability as woocommerce_capability
from app.connectors.woocommerce import WooCommerceProvider

# What a provider's connections hold: social content and insights, advertising spend, a
# conversions dataset that Connect sends to, a store's orders and payments, or a reader of
# public profiles (021-IG-P) that holds no data of its own, or a forms account on whose forms
# Connect registers a webhook (021-A3.2). "test" is the provider-neutral runtime stand-in of
# specification 009. "bookings" is a booking tool, on whose user Connect creates a webhook
# subscription (021-A4.1). "crm" is a CRM account whose opportunities and appointments a signed
# webhook names and Connect reads (021-A4.2).
Family = Literal[
    "social",
    "advertising",
    "conversions",
    "commerce",
    "public",
    "forms",
    "bookings",
    "crm",
    "test",
]
# How a person connects (hybrid connect engine, section 6.1): an authorization at the provider,
# an authorization that also names an account, a public profile read without the account
# holder's login, or an import.
Lane = Literal["authorized", "guided", "public_profile", "import"]
# The professional account types an Instagram account must have (Instagram Login).
AccountType = Literal["business", "creator"]


@dataclass(frozen=True)
class ProviderManifest:
    provider: str
    family: Family
    lane: Lane
    switch: Callable[[Settings], bool]
    build: Callable[[Settings], ConnectorProvider]
    capability: Callable[[Settings], Capability]
    rules: tuple[str, ...] = ()
    synthetic: bool = False
    twin: str | None = None
    account_types: tuple[AccountType, ...] = ()
    purgeable: bool = False


def _state(settings: Settings, suffix: str = "") -> Path:
    state = settings.connector_synthetic_state
    if state is None:
        raise ValueError("The synthetic providers need TRACKING_CONNECTOR_SYNTHETIC_STATE.")
    return state.with_name(state.stem + suffix + state.suffix) if suffix else state


def _synthetic_switch(settings: Settings) -> bool:
    return settings.connector_synthetic_state is not None


PROFESSIONAL: tuple[AccountType, ...] = ("business", "creator")

MANIFESTS: tuple[ProviderManifest, ...] = (
    # The development stand-ins, registered only while their state file is configured. They
    # contact nobody and never need provider rules.
    ProviderManifest(
        "synthetic",
        "test",
        "authorized",
        _synthetic_switch,
        lambda settings: synthetic.SyntheticProvider(_state(settings)),
        lambda settings: synthetic.CAPABILITY,
        synthetic=True,
    ),
    ProviderManifest(
        "synthetic_instagram",
        "social",
        "authorized",
        _synthetic_switch,
        lambda settings: synthetic_instagram.SyntheticInstagramProvider(
            _state(settings, "-instagram")
        ),
        lambda settings: synthetic_instagram.CAPABILITY,
        synthetic=True,
        account_types=PROFESSIONAL,
    ),
    ProviderManifest(
        "synthetic_youtube",
        "social",
        "authorized",
        _synthetic_switch,
        lambda settings: synthetic_youtube.SyntheticYouTubeProvider(_state(settings, "-youtube")),
        lambda settings: synthetic_youtube.CAPABILITY,
        synthetic=True,
        purgeable=True,
    ),
    ProviderManifest(
        "synthetic_meta_ads",
        "advertising",
        "guided",
        _synthetic_switch,
        lambda settings: synthetic_meta_ads.SyntheticMetaAdsProvider(_state(settings, "-meta-ads")),
        lambda settings: synthetic_meta_ads.CAPABILITY,
        synthetic=True,
    ),
    ProviderManifest(
        "synthetic_meta_capi",
        "conversions",
        "guided",
        _synthetic_switch,
        lambda settings: synthetic_meta_capi.SyntheticMetaCapiProvider(
            _state(settings, "-meta-capi")
        ),
        lambda settings: synthetic_meta_capi.CAPABILITY,
        synthetic=True,
    ),
    # 021-B1.1 (D-118): read_all_orders follows the operator's approval setting, as for the
    # live adapter (A2).
    ProviderManifest(
        "synthetic_shopify",
        "commerce",
        "guided",
        _synthetic_switch,
        lambda settings: SyntheticShopifyProvider(
            _state(settings, "-shopify"), all_orders=settings.shopify_all_orders_approved
        ),
        lambda settings: store_capability(
            "synthetic_shopify", "synthetic-shopify-1", settings.shopify_all_orders_approved
        ),
        synthetic=True,
    ),
    # 021-B1.2 (D-127 WB-1): the stand-in of a WooCommerce store.
    ProviderManifest(
        "synthetic_woocommerce",
        "commerce",
        "guided",
        _synthetic_switch,
        lambda settings: SyntheticWooCommerceProvider(_state(settings, "-woocommerce")),
        lambda settings: woocommerce_capability("synthetic_woocommerce", "synthetic-woocommerce-1"),
        synthetic=True,
    ),
    # 021-B2.1 (D-141 (4)): the stand-in of a Salla store.
    ProviderManifest(
        "synthetic_salla",
        "commerce",
        "authorized",
        _synthetic_switch,
        lambda settings: synthetic_salla.SyntheticSallaProvider(_state(settings, "-salla")),
        lambda settings: salla.capability("synthetic_salla", "synthetic-salla-1"),
        synthetic=True,
    ),
    # 021-B2.2 (D-145): the stand-in of a Zid store.
    ProviderManifest(
        "synthetic_zid",
        "commerce",
        "authorized",
        _synthetic_switch,
        lambda settings: synthetic_zid.SyntheticZidProvider(
            _state(settings, "-zid"), settings.connector_redirect_uri
        ),
        lambda settings: zid.capability("synthetic_zid", "synthetic-zid-1"),
        synthetic=True,
    ),
    # 021-IG-P (D-122): the stand-in of the Instagram public-profile reader.
    ProviderManifest(
        "synthetic_instagram_public",
        "public",
        "authorized",
        _synthetic_switch,
        lambda settings: synthetic_instagram_public.SyntheticInstagramPublicProvider(
            _state(settings, "-instagram-public")
        ),
        lambda settings: synthetic_instagram_public.CAPABILITY,
        synthetic=True,
        account_types=PROFESSIONAL,
    ),
    # 021-A3.2 (D-122 WA-2): the stand-in of the Typeform forms connection.
    ProviderManifest(
        "synthetic_typeform",
        "forms",
        "authorized",
        _synthetic_switch,
        lambda settings: synthetic_typeform.SyntheticTypeformProvider(
            _state(settings, "-typeform")
        ),
        lambda settings: synthetic_typeform.CAPABILITY,
        synthetic=True,
    ),
    # 021-A4.1 (D-122 WA-4): the stand-in of the Calendly bookings connection.
    ProviderManifest(
        "synthetic_calendly",
        "bookings",
        "authorized",
        _synthetic_switch,
        lambda settings: synthetic_calendly.SyntheticCalendlyProvider(
            _state(settings, "-calendly")
        ),
        lambda settings: synthetic_calendly.CAPABILITY,
        synthetic=True,
    ),
    # 021-A4.2 (D-122 WA-5): the stand-in of the HighLevel CRM connection.
    ProviderManifest(
        "synthetic_gohighlevel",
        "crm",
        "authorized",
        _synthetic_switch,
        lambda settings: synthetic_gohighlevel.SyntheticGoHighLevelProvider(
            _state(settings, "-gohighlevel")
        ),
        lambda settings: synthetic_gohighlevel.CAPABILITY,
        synthetic=True,
    ),
    # The live adapters, each off by default and registered only while its rules are current:
    # Instagram (010-C, D-055), YouTube (011-C, D-060), the Meta advertising and conversions
    # adapters (014-D, D-064) and Shopify (021-B1.1, D-118).
    ProviderManifest(
        "instagram",
        "social",
        "authorized",
        lambda settings: settings.connector_instagram_enabled,
        lambda settings: instagram.InstagramProvider(
            settings.instagram_app_id, settings.instagram_app_secret.get_secret_value()
        ),
        lambda settings: instagram.CAPABILITY,
        rules=("meta.platform_data", "instagram.login_api"),
        twin="synthetic_instagram",
        account_types=PROFESSIONAL,
    ),
    ProviderManifest(
        "youtube",
        "social",
        "authorized",
        lambda settings: settings.connector_youtube_enabled,
        lambda settings: youtube.YouTubeProvider(
            settings.youtube_client_id, settings.youtube_client_secret.get_secret_value()
        ),
        lambda settings: youtube.CAPABILITY,
        rules=("youtube.authorized_analytics", "youtube.other_data"),
        twin="synthetic_youtube",
        purgeable=True,
    ),
    ProviderManifest(
        "meta_ads",
        "advertising",
        "guided",
        lambda settings: settings.connector_meta_ads_enabled,
        lambda settings: meta_ads.MetaAdsProvider(
            settings.meta_ads_app_id,
            settings.meta_ads_app_secret.get_secret_value(),
            settings.meta_ads_config_id,
        ),
        lambda settings: meta_ads.ADS_CAPABILITY,
        rules=("meta.platform_data", "meta.marketing_api"),
        twin="synthetic_meta_ads",
    ),
    ProviderManifest(
        "meta_capi",
        "conversions",
        "guided",
        lambda settings: settings.connector_meta_ads_enabled,
        lambda settings: meta_ads.MetaCapiProvider(
            settings.meta_ads_app_id,
            settings.meta_ads_app_secret.get_secret_value(),
            settings.meta_ads_config_id,
        ),
        lambda settings: meta_ads.CAPI_CAPABILITY,
        rules=("meta.platform_data", "meta.conversions_api"),
        twin="synthetic_meta_capi",
    ),
    ProviderManifest(
        "shopify",
        "commerce",
        "guided",
        lambda settings: settings.connector_shopify_enabled,
        lambda settings: ShopifyProvider(
            settings.shopify_client_id,
            settings.shopify_client_secret.get_secret_value(),
            all_orders=settings.shopify_all_orders_approved,
        ),
        lambda settings: store_capability(
            "shopify", shopify_api.ADAPTER_VERSION, settings.shopify_all_orders_approved
        ),
        rules=("shopify.admin_api", "shopify.privacy_webhooks"),
        twin="synthetic_shopify",
    ),
    # 021-IG-P (D-122 IP-1): the Instagram public-profile reader through Facebook Login for
    # Business.
    ProviderManifest(
        "instagram_public",
        "public",
        "authorized",
        lambda settings: settings.connector_instagram_public_enabled,
        lambda settings: instagram_public.InstagramPublicProvider(
            settings.instagram_public_app_id,
            settings.instagram_public_app_secret.get_secret_value(),
            settings.instagram_public_config_id,
        ),
        lambda settings: instagram_public.CAPABILITY,
        rules=("meta.platform_data", "instagram.business_discovery"),
        twin="synthetic_instagram_public",
        account_types=PROFESSIONAL,
    ),
    # 021-A3.2 (D-122 WA-2): Typeform forms; Connect registers a webhook on a chosen form.
    ProviderManifest(
        "typeform",
        "forms",
        "authorized",
        lambda settings: settings.connector_typeform_enabled,
        lambda settings: typeform.TypeformProvider(
            settings.typeform_client_id, settings.typeform_client_secret.get_secret_value()
        ),
        lambda settings: typeform.CAPABILITY,
        rules=("typeform.oauth_api", "typeform.webhooks"),
        twin="synthetic_typeform",
    ),
    # 021-A4.1 (D-122 WA-4): Calendly bookings; Connect creates the user's webhook subscription.
    ProviderManifest(
        "calendly",
        "bookings",
        "authorized",
        lambda settings: settings.connector_calendly_enabled,
        lambda settings: calendly.CalendlyProvider(
            settings.calendly_client_id, settings.calendly_client_secret.get_secret_value()
        ),
        lambda settings: calendly.CAPABILITY,
        rules=("calendly.oauth_api", "calendly.webhooks"),
        twin="synthetic_calendly",
    ),
    # 021-A4.2 (D-122 WA-5, D-133 (1)): a HighLevel sub-account through the owner's Private
    # Marketplace app; its signed webhooks name the opportunities and appointments Connect reads.
    ProviderManifest(
        "gohighlevel",
        "crm",
        "authorized",
        lambda settings: settings.connector_gohighlevel_enabled,
        lambda settings: gohighlevel.GoHighLevelProvider(
            settings.gohighlevel_client_id,
            settings.gohighlevel_client_secret.get_secret_value(),
        ),
        lambda settings: gohighlevel.CAPABILITY,
        rules=("gohighlevel.oauth_api", "gohighlevel.webhooks"),
        twin="synthetic_gohighlevel",
    ),
    # 021-B1.2 (D-127 WB-1, WB-2; D-141): a WooCommerce store named by its address, with a
    # read key the store posts to Connect; no app or client credentials.
    ProviderManifest(
        "woocommerce",
        "commerce",
        "guided",
        lambda settings: settings.connector_woocommerce_enabled,
        lambda settings: WooCommerceProvider(),
        lambda settings: woocommerce_capability("woocommerce", woocommerce_api.ADAPTER_VERSION),
        rules=("woocommerce.rest_api", "woocommerce.webhooks"),
        twin="synthetic_woocommerce",
    ),
    # 021-B2.1 (D-127 WB-3, WB-10; D-141 (4)): a Salla store through the owner's app in Custom
    # Mode, bound to the store the new token reads in GET /store/info; posting is gated.
    ProviderManifest(
        "salla",
        "commerce",
        "authorized",
        lambda settings: settings.connector_salla_enabled,
        lambda settings: salla.SallaProvider(
            settings.salla_client_id,
            settings.salla_client_secret.get_secret_value(),
            settings.salla_webhook_secret.get_secret_value(),
        ),
        lambda settings: salla.capability("salla", salla_api.ADAPTER_VERSION),
        rules=("salla.merchant_api", "salla.webhooks"),
        twin="synthetic_salla",
    ),
    # 021-B2.2 (D-127 WB-4, WB-10; D-145): a Zid store through the owner's own app, bound to the
    # store that the new tokens read; no webhook, and posting is gated.
    ProviderManifest(
        "zid",
        "commerce",
        "authorized",
        lambda settings: settings.connector_zid_enabled,
        lambda settings: zid.ZidProvider(
            settings.zid_client_id,
            settings.zid_client_secret.get_secret_value(),
            settings.connector_redirect_uri,
        ),
        lambda settings: zid.capability("zid", zid_api.ADAPTER_VERSION),
        rules=("zid.merchant_api",),
        twin="synthetic_zid",
    ),
)

BY_PROVIDER = {manifest.provider: manifest for manifest in MANIFESTS}
# The providers whose every connection the operator purge may disconnect and purge (011-C).
PURGEABLE = tuple(manifest.provider for manifest in MANIFESTS if manifest.purgeable)
# The live adapters, in declaration order, and the provider rules each depends on (003-C).
LIVE_RULES = {manifest.provider: manifest.rules for manifest in MANIFESTS if not manifest.synthetic}


def manifest_of(provider: str) -> ProviderManifest | None:
    return BY_PROVIDER.get(provider)
