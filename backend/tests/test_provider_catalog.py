"""The provider manifest and the connection-provider catalog (021-H1, D-120 HE-02 and HE-03).

Offline: the registry is built from synthetic settings, the plan check is replaced, and no
adapter calls a provider.
"""

from datetime import date

import pytest
from pydantic import SecretStr, ValidationError

from app.config import CUSTOMER_ACCESS_PROVIDERS, OWNER_ONLY_PROVIDERS, Settings
from app.connector_purge import PURGEABLE
from app.connectors.manifest import LIVE_RULES, MANIFESTS
from app.services import connectors, plans

TODAY = date(2026, 11, 29)
LIVE = {
    "connector_instagram_enabled": True,
    "instagram_app_id": "100000000000001",
    "instagram_app_secret": SecretStr("0123456789abcdef0123456789abcdef"),
    "connector_youtube_enabled": True,
    "youtube_client_id": "123456789012-" + "a" * 32 + ".apps.googleusercontent.com",
    "youtube_client_secret": SecretStr("synthetic-youtube-client-secret"),
    "connector_shopify_enabled": True,
    "shopify_client_id": "syntheticclient1",
    "shopify_client_secret": SecretStr("synthetic-shopify-secret"),
}


def _with(settings: Settings, **changes) -> Settings:
    base = settings.model_dump() | {"cookie_secure": False}
    return Settings(_env_file=None, **(base | changes))


@pytest.fixture
def capacity(monkeypatch):
    state = {"full": False}

    def require(session, agency_id, limit, now=None):
        assert limit == "connections"
        if state["full"]:
            raise plans.PlanLimitReached(limit, 0, 0)

    monkeypatch.setattr(plans, "require_capacity", require)
    return state


def _catalog(settings: Settings, today: date = TODAY) -> dict:
    registry = connectors.build_providers(settings, today)
    entries = connectors.provider_catalog(None, settings, registry, "agency", today)
    return {entry.provider: entry for entry in entries}


def test_the_registry_follows_the_manifest(settings, tmp_path) -> None:
    configured = _with(settings, connector_synthetic_state=tmp_path / "state.sqlite3", **LIVE)
    registry = connectors.build_providers(configured, TODAY)
    expected = [
        entry.provider
        for entry in MANIFESTS
        if entry.synthetic or entry.provider in {"instagram", "youtube", "shopify"}
    ]
    assert list(registry) == expected
    for entry in MANIFESTS:
        if entry.provider in registry:
            assert registry[entry.provider].capability == entry.capability(configured)
    # Nothing is registered without a switch.
    assert connectors.build_providers(settings, TODAY) == {}


def test_the_manifest_states_the_rules_the_purge_and_the_customer_access_names() -> None:
    assert list(LIVE_RULES) == [
        "instagram",
        "youtube",
        "meta_ads",
        "meta_capi",
        "shopify",
        "instagram_public",
        "typeform",
        "calendly",
        "gohighlevel",
        "woocommerce",
        "salla",
        "zid",
    ]
    assert LIVE_RULES["instagram_public"] == ("meta.platform_data", "instagram.business_discovery")
    assert LIVE_RULES["typeform"] == ("typeform.oauth_api", "typeform.webhooks")
    assert LIVE_RULES["calendly"] == ("calendly.oauth_api", "calendly.webhooks")
    assert LIVE_RULES["gohighlevel"] == ("gohighlevel.oauth_api", "gohighlevel.webhooks")
    assert LIVE_RULES["woocommerce"] == ("woocommerce.rest_api", "woocommerce.webhooks")
    assert LIVE_RULES["salla"] == ("salla.merchant_api", "salla.webhooks")
    assert LIVE_RULES["zid"] == ("zid.merchant_api",)
    assert connectors.LIVE_RULES is LIVE_RULES
    # 021-B2.1 (D-141 (4), SA-1) and 021-B2.2 (D-145, ZD-1): Salla and Zid connect the owner's
    # own test stores only, so no customer-access setting can name them.
    assert not set(CUSTOMER_ACCESS_PROVIDERS) & set(OWNER_ONLY_PROVIDERS)
    assert set(CUSTOMER_ACCESS_PROVIDERS) | set(OWNER_ONLY_PROVIDERS) == set(LIVE_RULES)
    assert OWNER_ONLY_PROVIDERS == ("salla", "zid")
    assert set(PURGEABLE) == {"youtube", "synthetic_youtube"}
    assert len({entry.provider for entry in MANIFESTS}) == len(MANIFESTS)


@pytest.mark.parametrize("names", [["synthetic_instagram"], ["tiktok"], ["Instagram"]])
def test_customer_access_names_live_providers_only(settings, names) -> None:
    with pytest.raises(ValidationError) as invalid:
        _with(settings, connector_customer_access=names)
    assert "TRACKING_CONNECTOR_CUSTOMER_ACCESS" in str(invalid.value)
    assert _with(settings, connector_customer_access=["instagram"]).connector_customer_access == [
        "instagram"
    ]


@pytest.mark.parametrize("provider", ["salla", "zid"])
def test_customer_access_never_names_an_owner_only_provider(settings, provider) -> None:
    with pytest.raises(ValidationError) as invalid:
        _with(settings, connector_customer_access=["woocommerce", provider])
    assert "connects the owner's own accounts only" in str(invalid.value)


def test_availability_follows_registration_review_and_plan(settings, tmp_path, capacity) -> None:
    configured = _with(
        settings,
        connector_synthetic_state=tmp_path / "state.sqlite3",
        connector_customer_access=["instagram"],
        **LIVE,
    )
    found = _catalog(configured)
    # The operator stated Instagram's review; YouTube is still limited to test accounts.
    assert found["instagram"].availability == "available"
    assert found["youtube"].availability == "test_accounts_only"
    assert found["shopify"].availability == "test_accounts_only"
    assert found["meta_ads"].availability == "not_enabled"
    assert found["meta_ads"].reason == "switched_off" and not found["meta_ads"].connectable
    assert found["synthetic_youtube"].availability == "available"
    assert all(found[name].connectable for name in ("instagram", "youtube", "synthetic"))
    # Requirements come from each adapter's capability, registered or not.
    assert found["meta_ads"].account == "ad_account"
    assert found["meta_capi"].account == "dataset"
    assert found["shopify"].account == "shop"
    assert found["youtube"].approval == "dev-agent-approval-1"
    assert found["instagram"].account_types == ("business", "creator")
    assert [name for name, entry in found.items() if entry.synthetic][0] == "synthetic"
    assert list(found)[:5] == ["instagram", "youtube", "meta_ads", "meta_capi", "shopify"]
    # A full plan: every registered provider is refused before the click.
    capacity["full"] = True
    full = _catalog(configured)
    assert {full[name].availability for name in ("instagram", "youtube", "synthetic")} == {
        "plan_limit_reached"
    }
    assert full["meta_ads"].availability == "not_enabled"


def test_a_switched_on_provider_whose_rules_lapsed_says_why(settings, capacity) -> None:
    configured = _with(settings, **LIVE)
    lapsed = _catalog(configured, date(2031, 1, 1))
    assert lapsed["instagram"].availability == "not_enabled"
    assert lapsed["instagram"].reason == "rules_not_current"
    assert lapsed["meta_ads"].reason == "switched_off"


def test_stand_ins_are_listed_only_when_registered(settings, capacity) -> None:
    found = _catalog(settings)
    assert not any(entry.synthetic for entry in found.values())
    assert set(found) == set(LIVE_RULES)
