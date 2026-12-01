"""The live HighLevel adapter and the webhook signature against a fake API (021-A4.2, WA-5).

The fake (tests/gohighlevel_api.py) answers the documented shapes of the fact sheet; no case
contacts HighLevel. The cases check the install link, the Location-only token exchange, the
rotating refresh, the read-through calls with their Version headers, what is never read, and the
Ed25519 signature check of the app-level webhook.
"""

import base64
import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, parse_qsl, urlsplit

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from gohighlevel_api import (
    APPOINTMENT,
    CLIENT_ID,
    CLIENT_SECRET,
    CODE,
    COMPANY_CODE,
    LOCATION,
    MIXED_CODE,
    OPPORTUNITY,
    FakeHighLevel,
)

from app.connectors import gohighlevel, synthetic_gohighlevel
from app.connectors.contracts import ErrorKind, ProviderError
from app.connectors.gohighlevel import (
    APPOINTMENT_STATUSES,
    SCOPES,
    Appointment,
    GoHighLevelProvider,
    Opportunity,
)
from app.services.gohighlevel_crm import (
    APPOINTMENT_KINDS,
    Signal,
    delivery_digest,
    signal_of,
    signing_keys,
    verify_gohighlevel,
)
from app.services.integrations import Unverifiable, tally_canonical

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
REDIRECT = "https://localhost/connectors/oauth/callback"


@pytest.fixture
def fake() -> FakeHighLevel:
    return FakeHighLevel()


@pytest.fixture
def provider(fake) -> GoHighLevelProvider:
    return GoHighLevelProvider(CLIENT_ID, CLIENT_SECRET, transport=fake, clock=lambda: NOW)


def _grant(provider):
    return provider.exchange(code=CODE, code_verifier=None, redirect_uri=REDIRECT)


def test_the_install_link_carries_state_and_no_pkce(provider) -> None:
    url = provider.authorization_url(
        state="state-1", code_challenge=None, redirect_uri=REDIRECT, scopes=SCOPES
    )
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == (
        "https",
        "marketplace.gohighlevel.com",
        "/oauth/chooselocation",
    )
    query = parse_qs(parts.query)
    assert query["state"] == ["state-1"] and query["redirect_uri"] == [REDIRECT]
    assert query["client_id"] == [CLIENT_ID] and query["response_type"] == ["code"]
    assert query["scope"] == [" ".join(SCOPES)] and "code_challenge" not in query
    # Read-only scopes only.
    assert all(scope.endswith(".readonly") for scope in SCOPES)
    assert repr(provider) == "GoHighLevelProvider()"


def test_a_location_install_is_exchanged_with_the_documented_form(provider, fake) -> None:
    grant = _grant(provider)
    assert grant.refusal is None
    assert (grant.external_account_id, grant.account_label, grant.account_kind) == (
        LOCATION,
        "Kit Location",
        "location",
    )
    assert grant.access_expires_at == NOW + timedelta(seconds=86399)
    assert set(grant.scopes) == set(SCOPES)
    method, url, headers, body = fake.calls[0]
    form = dict(parse_qsl((body or b"").decode()))
    assert (method, url) == ("POST", "https://services.leadconnectorhq.com/oauth/token")
    assert form == {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "authorization_code",
        "code": CODE,
        "user_type": "Location",
        "redirect_uri": REDIRECT,
    }
    # The label comes from GET /locations/{id} with its Version header.
    assert fake.calls[1][1].endswith(f"/locations/{LOCATION}")
    assert fake.calls[1][2]["Version"] == "2021-07-28"


def test_an_agency_install_is_refused_without_reading_a_location(provider, fake) -> None:
    grant = provider.exchange(code=COMPANY_CODE, code_verifier=None, redirect_uri=REDIRECT)
    assert grant.refusal == "location_required" and grant.external_account_id == ""
    assert len(fake.calls) == 1
    # The token type decides, even when the answer also names a location.
    mixed = provider.exchange(code=MIXED_CODE, code_verifier=None, redirect_uri=REDIRECT)
    assert mixed.refusal == "location_required" and mixed.external_account_id == ""
    with pytest.raises(ProviderError) as refused:
        provider.exchange(code="never-issued", code_verifier=None, redirect_uri=REDIRECT)
    assert refused.value.kind is ErrorKind.UNAUTHORIZED


def test_refresh_tokens_rotate_and_revocation_is_unsupported(provider, fake) -> None:
    grant = _grant(provider)
    assert grant.refresh_token is not None
    refreshed = provider.refresh(grant.refresh_token)
    assert refreshed.access_token != grant.access_token
    form = dict(parse_qsl((fake.calls[-1][3] or b"").decode()))
    assert (form["grant_type"], form["user_type"]) == ("refresh_token", "Location")
    with pytest.raises(ProviderError) as used:
        provider.refresh(grant.refresh_token)
    assert used.value.kind is ErrorKind.UNAUTHORIZED
    calls = len(fake.calls)
    assert provider.revoke(refreshed.access_token, "access_token") == "unsupported"
    assert len(fake.calls) == calls


def test_an_opportunity_is_read_without_its_personal_or_monetary_fields(provider, fake) -> None:
    token = _grant(provider).access_token
    found = provider.opportunity(token, OPPORTUNITY)
    assert found == Opportunity(
        OPPORTUNITY, LOCATION, "KITPIPE000000000001", "KITSTAGE00000000001", "open"
    )
    assert fake.calls[-1][2]["Version"] == "2021-07-28"
    assert fake.calls[-1][1].endswith(f"/opportunities/{OPPORTUNITY}")
    kept = json.dumps(found.__dict__)
    for value in ("KITCONTACT", "Kit deal", "500", "KITUSER"):
        assert value not in kept
    assert provider.opportunity(token, "KitMissing000000001") is None
    calls = len(fake.calls)
    assert provider.opportunity(token, "../locations") is None
    assert len(fake.calls) == calls


def test_an_appointment_is_read_with_its_schedule_in_utc(provider, fake) -> None:
    token = _grant(provider).access_token
    found = provider.appointment(token, APPOINTMENT)
    assert found == Appointment(
        APPOINTMENT,
        LOCATION,
        "KITCAL0000000000001",
        "confirmed",
        datetime(2026, 12, 3, 8, 0, tzinfo=UTC),
        datetime(2026, 12, 3, 8, 30, tzinfo=UTC),
    )
    assert fake.calls[-1][2]["Version"] == "2021-04-15"
    assert provider.appointment(token, "KitMissing000000001") is None


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (401, ErrorKind.UNAUTHORIZED),
        (403, ErrorKind.FORBIDDEN),
        (429, ErrorKind.RATE_LIMITED),
        (500, ErrorKind.RETRYABLE),
        (422, ErrorKind.PERMANENT),
    ],
)
def test_read_failures_keep_their_kind(provider, fake, status, kind) -> None:
    token = _grant(provider).access_token
    fake.fail_next(status)
    with pytest.raises(ProviderError) as failed:
        provider.opportunity(token, OPPORTUNITY)
    assert failed.value.kind is kind


def test_an_unreadable_answer_is_refused(provider, fake) -> None:
    token = _grant(provider).access_token
    fake.opportunities[OPPORTUNITY]["status"] = "archived"
    with pytest.raises(ProviderError) as refused:
        provider.opportunity(token, OPPORTUNITY)
    assert (refused.value.kind, refused.value.provider_code) == (
        ErrorKind.PERMANENT,
        "invalid_answer",
    )
    fake.appointments[APPOINTMENT]["startTime"] = "tomorrow"
    with pytest.raises(ProviderError):
        provider.appointment(token, APPOINTMENT)


def test_every_appointment_status_has_a_booking_event() -> None:
    assert set(APPOINTMENT_KINDS) == set(APPOINTMENT_STATUSES)
    assert APPOINTMENT_KINDS["noshow"] == APPOINTMENT_KINDS["confirmed"] == "created"
    assert APPOINTMENT_KINDS["invalid"] == APPOINTMENT_KINDS["cancelled"] == "cancelled"
    assert APPOINTMENT_KINDS["showed"] == "completed"


def test_events_are_signals_of_their_object() -> None:
    assert signal_of({"type": "OpportunityStatusUpdate", "locationId": "L1", "id": "O1"}) == (
        Signal("opportunity", "L1", "O1")
    )
    # The published Update and Delete examples still say AppointmentCreate.
    event = {"type": "AppointmentCreate", "locationId": "L1", "appointment": {"id": "A1"}}
    assert signal_of(event) == Signal("appointment", "L1", "A1")
    assert signal_of({"type": "UNINSTALL", "locationId": "L1"}) == Signal("uninstall", "L1", None)
    assert signal_of({"type": "ContactCreate", "locationId": "L1"}).kind == "other"
    assert signal_of({"type": "OpportunityCreate", "locationId": "a/b", "id": "x"}) == Signal(
        "opportunity", None, "x"
    )


def _signature(key: Ed25519PrivateKey, body: bytes) -> str:
    return base64.b64encode(key.sign(body)).decode()


def test_the_pinned_key_is_highlevels_published_ed25519_key() -> None:
    key = gohighlevel.public_key()
    assert isinstance(key, Ed25519PublicKey)
    raw = key.public_bytes_raw()
    assert base64.b64encode(raw).decode() == "i2HR1srL4o18O8BRa7gVJY7G7bupbN3H9AwJrHCDiOg="


def test_a_signature_verifies_only_under_an_accepted_key() -> None:
    body = json.dumps({"type": "OpportunityCreate", "locationId": "L1", "id": "O1"}).encode()
    synthetic = [("synthetic_gohighlevel", synthetic_gohighlevel.public_key())]
    live = [("gohighlevel", gohighlevel.public_key())]
    signed = synthetic_gohighlevel.sign(body)
    payload, provider, basis = verify_gohighlevel(body, signed, synthetic)
    assert (payload["id"], provider, basis) == ("O1", "synthetic_gohighlevel", "raw")
    # The stand-in's key never passes for HighLevel's.
    with pytest.raises(Unverifiable):
        verify_gohighlevel(body, signed, live)
    with pytest.raises(Unverifiable):
        verify_gohighlevel(body, _signature(Ed25519PrivateKey.generate(), body), synthetic)
    with pytest.raises(Unverifiable):
        verify_gohighlevel(body, None, synthetic)
    with pytest.raises(Unverifiable):
        verify_gohighlevel(body, "sha256=" + signed, synthetic)
    pretty = json.dumps(json.loads(body), indent=2).encode()
    canonical = synthetic_gohighlevel.sign(tally_canonical(pretty))
    assert verify_gohighlevel(pretty, canonical, synthetic)[2] == "canonical"


def test_the_keys_follow_the_switches(settings, tmp_path) -> None:
    today = NOW.date()
    assert signing_keys(settings, today) == []
    synthetic = settings.model_copy(update={"connector_synthetic_state": tmp_path / "s.sqlite3"})
    assert [name for name, _ in signing_keys(synthetic, today)] == ["synthetic_gohighlevel"]
    live = settings.model_copy(update={"connector_gohighlevel_enabled": True})
    assert [name for name, _ in signing_keys(live, today)] == ["gohighlevel"]
    # After the provider rule's review date the live key is no longer accepted.
    assert signing_keys(live, datetime(2027, 12, 2, tzinfo=UTC).date()) == []


def test_each_delivery_of_one_body_has_its_own_row() -> None:
    body = b'{"type":"OpportunityCreate"}'
    first = delivery_digest(body, NOW)
    assert first != delivery_digest(body, NOW + timedelta(microseconds=1))
    assert first == delivery_digest(body, NOW) and len(first) == 64
