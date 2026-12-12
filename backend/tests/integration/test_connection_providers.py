"""The connection-provider catalog over the real API (021-H1, D-120 HE-02).

Synthetic fixture: the integration world (agencies A and B, clients A1, A2, B1 and B2, an Owner,
an Admin, an Analyst and a client viewer granted A1) with the synthetic providers registered
from the lab's state file and every live adapter switched off. Only synthetic identities are
used, against the guarded disposable database.
"""

import pytest
from connector_support import make_lab
from test_saas_plans import _limits

pytestmark = pytest.mark.integration

LIVE = [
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
STAND_INS = [
    "synthetic",
    "synthetic_instagram",
    "synthetic_youtube",
    "synthetic_meta_ads",
    "synthetic_meta_capi",
    "synthetic_shopify",
    "synthetic_woocommerce",
    "synthetic_salla",
    "synthetic_zid",
    "synthetic_instagram_public",
    "synthetic_typeform",
    "synthetic_calendly",
    "synthetic_gohighlevel",
]


@pytest.fixture
def lab(authenticated_world, api, tmp_path):
    return make_lab(authenticated_world, api, tmp_path)


def _catalog(client, agency, client_id):
    return client.get(f"/agencies/{agency}/clients/{client_id}/connection-providers")


def _by_name(items):
    return {item["provider"]: item for item in items}


def test_members_with_client_read_see_the_catalog_before_the_click(lab) -> None:
    w = lab.w
    for name in ("owner_a", "admin", "analyst", "viewer"):
        response = _catalog(lab.browser(name), w.a, w.a1)
        assert response.status_code == 200, (name, response.text)
        items = response.json()
        # Live providers come first in manifest order, then the stand-ins.
        assert [item["provider"] for item in items] == LIVE + STAND_INS
    found = _by_name(items)
    for provider in LIVE:
        assert found[provider]["availability"] == "not_enabled"
        assert found[provider]["reason"] == "switched_off"
        assert found[provider]["synthetic"] is False
    for provider in STAND_INS:
        assert found[provider]["availability"] == "available"
        assert found[provider]["reason"] is None and found[provider]["synthetic"] is True
    assert found["instagram"]["requirements"] == {
        "account": None,
        "approval": None,
        "account_types": ["business", "creator"],
    }
    assert found["youtube"]["requirements"]["approval"] == "dev-agent-approval-1"
    assert found["meta_ads"]["requirements"]["account"] == "ad_account"
    assert found["meta_capi"]["requirements"]["account"] == "dataset"
    assert found["shopify"]["requirements"]["account"] == "shop"
    assert (found["shopify"]["family"], found["shopify"]["lane"]) == ("commerce", "guided")
    # 021-B1.2 (D-127 WB-1): a store named by its HTTPS address, whose key the store delivers.
    assert found["woocommerce"]["requirements"]["account"] == "store_url"
    assert (found["woocommerce"]["family"], found["woocommerce"]["lane"]) == ("commerce", "guided")
    # 021-B2.1 (D-141 (4), SA-1): Salla's consent page names the store, so no account is typed.
    assert found["salla"]["requirements"]["account"] is None
    assert (found["salla"]["family"], found["salla"]["lane"]) == ("commerce", "authorized")
    # 021-B2.2 (D-145, ZD-1): the same for Zid, whose approval names its store.
    assert found["zid"]["requirements"]["account"] is None
    assert (found["zid"]["family"], found["zid"]["lane"]) == ("commerce", "authorized")
    # 021-IG-P (D-122): the reader of public profiles, a family of its own.
    assert (found["instagram_public"]["family"], found["instagram_public"]["lane"]) == (
        "public",
        "authorized",
    )
    # 021-A3.2 (D-122 WA-2): a forms account, on whose forms Connect registers a webhook.
    assert (found["typeform"]["family"], found["typeform"]["lane"]) == ("forms", "authorized")
    # 021-A4.1 (D-122 WA-4): a booking tool, on whose user Connect creates a subscription.
    assert (found["calendly"]["family"], found["calendly"]["lane"]) == ("bookings", "authorized")
    # 021-A4.2 (D-122 WA-5): a CRM account whose opportunities and appointments Connect reads.
    assert (found["gohighlevel"]["family"], found["gohighlevel"]["lane"]) == ("crm", "authorized")
    assert (found["youtube"]["family"], found["youtube"]["lane"]) == ("social", "authorized")
    assert found["meta_capi"]["family"] == "conversions"
    assert found["synthetic"]["family"] == "test"
    # No setting value or secret is part of the answer.
    assert (
        "secret" not in response.text.lower()
        and str(lab.config.connector_synthetic_state) not in response.text
    )


def test_the_catalog_keeps_the_tenant_and_grant_boundaries(lab) -> None:
    w = lab.w
    for name, agency, client_id in (
        ("owner_b", w.a, w.a1),  # another agency's Owner
        ("viewer", w.a, w.a2),  # a client viewer without a grant on A2
        ("outsider", w.a, w.a1),  # a member of agency B only
    ):
        browser = lab.browser(name)
        denied = _catalog(browser, agency, client_id)
        listed = browser.get(f"/agencies/{agency}/clients/{client_id}/connections")
        assert denied.status_code in {403, 404}, (name, denied.text)
        # The catalog answers exactly as the connections list of the same client does.
        assert (denied.status_code, denied.json()) == (listed.status_code, listed.json())


def test_a_provider_the_catalog_does_not_offer_cannot_be_requested(lab) -> None:
    w = lab.w
    owner = lab.browser("owner_a")
    base = f"/agencies/{w.a}/clients/{w.a1}/connections"
    # A live provider that is switched off and an unknown provider are not registered.
    for provider in ("instagram", "tiktok"):
        response = owner.post(base, json={"provider": provider})
        assert (response.status_code, response.json()) == (404, {"error": "provider_unavailable"})
    # A name that cannot be a provider is refused by the contract.
    for provider in ("Instagram", "synthetic-youtube", "x" * 33, ""):
        assert owner.post(base, json={"provider": provider}).status_code == 422
    # The analyst reads the catalog but cannot connect.
    analyst = lab.browser("analyst").post(base, json={"provider": "synthetic"})
    assert analyst.status_code == 403
    # A provider the catalog offers starts its authorization.
    assert owner.post(base, json={"provider": "synthetic"}).status_code == 200


def test_the_plan_limit_is_stated_before_the_click(lab) -> None:
    w = lab.w
    _limits(w.db, w.a, connections=0)
    found = _by_name(_catalog(lab.browser("owner_a"), w.a, w.a1).json())
    for provider in STAND_INS:
        assert found[provider]["availability"] == "plan_limit_reached"
    # A provider that is not enabled stays not_enabled: its reason is the switch, not the plan.
    assert found["instagram"]["availability"] == "not_enabled"
    refused = lab.browser("owner_a").post(
        f"/agencies/{w.a}/clients/{w.a1}/connections", json={"provider": "synthetic"}
    )
    assert refused.status_code == 409 and refused.json()["error"] == "plan_limit_reached"
    # Agency B keeps its own plan.
    other = _by_name(_catalog(lab.browser("owner_b"), w.b, w.b1).json())
    assert other["synthetic"]["availability"] == "available"


def test_without_stand_ins_only_the_live_providers_are_listed(authenticated_world, api) -> None:
    w = authenticated_world
    response = _catalog(w.signed_in("owner_a"), w.a, w.a1)
    assert response.status_code == 200
    assert [item["provider"] for item in response.json()] == LIVE
