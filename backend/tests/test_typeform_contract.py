"""Specification 021-A3.2 Typeform verification, parsing and adapter shapes (D-122 WA-2).

Typeform signs the raw body (Typeform-Signature: sha256= and the base64 HMAC-SHA256) under the
secret Connect registered. Only the form ID, response token, submission time and the hidden
ts_ref (021-A3.0, D-129) are read. The live adapter's OAuth, /me, forms and webhook calls are
checked against a fake transport. Synthetic values only.
"""

import json
from datetime import UTC, datetime

import pytest
from typeform_api import ACCOUNT, CLIENT_ID, CLIENT_SECRET, CODE, FORM, FakeTypeform

from app.connectors.contracts import ErrorKind, ProviderError
from app.connectors.synthetic_typeform import sign
from app.connectors.typeform import TypeformProvider, account_of, parse_form, region_of
from app.integrations.bookings import Invalid, Unsupported
from app.services.integrations import Unverifiable, _typeform_submission, verify_typeform

SECRET = "whsec_synthetic-typeform-secret"
REFERENCE = "tsr_" + "F" * 43
TOKEN = "sbj_" + "T" * 43
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def response(**data) -> dict:
    body = {
        "event_id": "01KX9SYNTHETIC0000000000",
        "event_type": "form_response",
        "form_response": {
            "form_id": FORM,
            "token": "a3a12ec67a1365927098a606107fac15",
            "landed_at": "2026-12-01T10:00:00Z",
            "submitted_at": "2026-12-01T10:02:00Z",
            "hidden": {"ts_ref": REFERENCE, "utm_source": "newsletter"},
            "answers": [{"type": "email", "email": "x@y.z", "field": {"id": "a", "type": "email"}}],
            "definition": {"id": FORM, "title": "Synthetic lead form"},
        },
    }
    body["form_response"].update(data)
    return body


def test_the_raw_body_signature_is_verified_and_nothing_else():
    raw = json.dumps(response()).encode()
    assert verify_typeform(raw, sign(raw, SECRET), ["other-secret-123456", SECRET])["form_response"]
    for header in (None, "", sign(raw, "another-secret-0000"), sign(raw, SECRET)[7:], "sha1=x"):
        with pytest.raises(Unverifiable):
            verify_typeform(raw, header, [SECRET])
    # A re-serialization of the same body is not what Typeform signs.
    pretty = json.dumps(response(), indent=2).encode()
    with pytest.raises(Unverifiable):
        verify_typeform(pretty, sign(raw, SECRET), [SECRET])


def test_only_the_form_token_time_and_hidden_reference_are_read():
    form, token, occurred, reference = _typeform_submission(response())
    assert (form, token, reference) == (FORM, "a3a12ec67a1365927098a606107fac15", REFERENCE)
    assert occurred == datetime(2026, 12, 1, 10, 2, tzinfo=UTC)
    # D-129: only a well-formed reference in hidden.ts_ref links; a token never does.
    for hidden in ({"ts_ref": TOKEN}, {"ts_subject": TOKEN}, {"ts_ref": "x"}, None, []):
        assert _typeform_submission(response(hidden=hidden))[3] is None


@pytest.mark.parametrize(
    "change",
    [
        {"form_id": None},
        {"form_id": "a/b"},
        {"token": ""},
        {"token": "x" * 65},
        {"submitted_at": "yesterday"},
        {"submitted_at": "2026-12-01T10:02:00"},
    ],
)
def test_an_unreadable_response_is_invalid(change):
    with pytest.raises(Invalid):
        _typeform_submission(response(**change))


def test_another_event_type_is_unsupported():
    body = response()
    body["event_type"] = "form_response_partial"
    with pytest.raises(Unsupported):
        _typeform_submission(body)


def test_the_live_adapter_exchanges_identifies_and_refreshes_with_rotation():
    fake = FakeTypeform()
    provider = TypeformProvider(CLIENT_ID, CLIENT_SECRET, transport=fake, clock=lambda: NOW)
    url = provider.authorization_url(
        state="s", code_challenge=None, redirect_uri="https://r", scopes=provider.capability.scopes
    )
    assert url.startswith("https://api.typeform.com/oauth/authorize?")
    assert "scope=forms%3Aread+webhooks%3Aread+webhooks%3Awrite+accounts%3Aread+offline" in url
    granted = provider.exchange(code=CODE, code_verifier=None, redirect_uri="https://r")
    assert (granted.external_account_id, granted.account_label) == (ACCOUNT, "Kit Account")
    assert granted.refusal is None and granted.refresh_token
    assert granted.access_expires_at == datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    renewed = provider.refresh(granted.refresh_token)
    assert renewed.refresh_token != granted.refresh_token
    # The used refresh token is no longer valid (rotation): a second use asks for a reconnect.
    with pytest.raises(ProviderError) as refused:
        provider.refresh(granted.refresh_token)
    assert refused.value.kind is ErrorKind.UNAUTHORIZED
    # The client secret travels only in the token request body, never in an address.
    assert all(CLIENT_SECRET not in call[1] for call in fake.calls)


def test_an_account_without_a_stated_identity_is_refused_and_no_email_is_kept():
    fake = FakeTypeform()
    fake.me = {"alias": "Someone", "email": "someone@example.test"}
    provider = TypeformProvider(CLIENT_ID, CLIENT_SECRET, transport=fake, clock=lambda: NOW)
    granted = provider.exchange(code=CODE, code_verifier=None, redirect_uri="https://r")
    assert (granted.refusal, granted.external_account_id) == ("account_unknown", "")
    assert account_of({"account_id": 1234, "email": "a@b.c"}) == ("1234", None)
    assert account_of({"user_id": "bad id with spaces"}) == (None, None)


def test_forms_regions_and_throttles():
    assert region_of({"responses": "https://api.typeform.eu/forms/x/responses"}) == "eu"
    assert region_of({"responses": "https://api.typeform.com/forms/x/responses"}) == "default"
    assert region_of(None) == "default"
    assert parse_form({"id": "other"}, FORM) is None
    detail = parse_form({"id": FORM, "title": "  Lead   form ", "hidden": ["ts_ref", 3]}, FORM)
    assert detail is not None and detail.hidden == ("ts_ref",) and detail.title == "Lead form"
    fake = FakeTypeform()
    provider = TypeformProvider(CLIENT_ID, CLIENT_SECRET, transport=fake, clock=lambda: NOW)
    token = provider.exchange(code=CODE, code_verifier=None, redirect_uri="https://r").access_token
    fake.fail_next(429, {}, **{"Retry-After": "30"})
    with pytest.raises(ProviderError) as throttled:
        provider.list_forms(token)
    assert (throttled.value.kind, throttled.value.retry_after) == (ErrorKind.RATE_LIMITED, 30)
    provider.put_webhook(token, FORM, "connect-tag", "https://hooks.example.test/x", SECRET)
    sent = json.loads(fake.calls[-1][3])
    assert sent == {
        "url": "https://hooks.example.test/x",
        "enabled": True,
        "secret": SECRET,
        "verify_ssl": True,
        "event_types": {"form_response": True},
    }
    assert provider.delete_webhook(token, FORM, "connect-tag") is True
    assert provider.delete_webhook(token, FORM, "connect-tag") is True  # 404: already gone
    with pytest.raises(ProviderError):
        provider.put_webhook(token, "a/b", "connect-tag", "https://hooks.example.test/x", SECRET)
