"""Specification 021-A4.1 Calendly adapter, verification and parsing (D-122 WA-4).

The adapter authorizes with PKCE S256, reads the user and organization from /users/me, and
creates and deletes the user's webhook subscription; deliveries are signed as
Calendly-Webhook-Signature t=<seconds>,v1=<hex HMAC-SHA256 of "t.body"> with a 180-second window,
and an invitee becomes a booking without its name, email, answers or tracking values. Synthetic
values only; nothing contacts Calendly.
"""

import base64
import hashlib
import hmac
import json
import urllib.parse
from datetime import UTC, datetime, timedelta

import pytest
from calendly_api import ACCOUNT, CLIENT_ID, CLIENT_SECRET, CODE, USER_URI, FakeCalendly

from app.connectors.calendly import CalendlyProvider, user_of
from app.connectors.contracts import ErrorKind, ProviderError
from app.integrations.bookings import Invalid, Unsupported, parse_calendly
from app.services.integrations import Unverifiable, verify_calendly

KEY = "whsec_" + "K" * 43
APP_KEY = "synthetic-calendly-app-key-0001"
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
EVENT = "https://api.calendly.com/scheduled_events/EVT0000000000001"
INVITEE = f"{EVENT}/invitees/INV0000000000001"
OLD_INVITEE = "https://api.calendly.com/scheduled_events/EVT0000000000000/invitees/INV0000000000000"


def signature(raw: bytes, key: str = KEY, at: datetime = NOW) -> str:
    stamp = str(int(at.timestamp()))
    digest = hmac.new(key.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return f"t={stamp},v1={digest}"


def delivery(event: str = "invitee.created", **payload) -> dict:
    body = {
        "event": event,
        "created_at": "2026-12-01T11:59:00.000000Z",
        "created_by": USER_URI,
        "payload": {
            "uri": INVITEE,
            "email": "invitee@example.test",
            "name": "Synthetic Invitee",
            "status": "active" if event == "invitee.created" else "canceled",
            "questions_and_answers": [{"question": "Budget?", "answer": "Large"}],
            "tracking": {"utm_source": "newsletter", "salesforce_uuid": None},
            "rescheduled": False,
            "old_invitee": None,
            "new_invitee": None,
            "scheduled_event": {
                "uri": EVENT,
                "name": "Discovery call",
                "status": "active",
                "start_time": "2026-12-03T10:00:00.000000Z",
                "end_time": "2026-12-03T10:30:00.000000Z",
                "event_type": "https://api.calendly.com/event_types/TYPE000000000001",
                "location": {"type": "zoom", "join_url": "https://zoom.example.test/j/1"},
            },
        },
    }
    body["payload"].update(payload)
    return body


# ---------------------------------------------------------------------- the adapter --


def _provider(fake: FakeCalendly) -> CalendlyProvider:
    return CalendlyProvider(CLIENT_ID, CLIENT_SECRET, transport=fake, clock=lambda: NOW)


def test_authorization_requires_pkce_and_names_no_scope_parameter() -> None:
    provider = _provider(FakeCalendly())
    url = provider.authorization_url(
        state="st", code_challenge="ch", redirect_uri="https://localhost/cb", scopes=()
    )
    parts = urllib.parse.urlsplit(url)
    query = dict(urllib.parse.parse_qsl(parts.query))
    assert (
        f"{parts.scheme}://{parts.netloc}{parts.path}"
        == "https://auth.calendly.com/oauth/authorize"
    )
    assert query == {
        "client_id": CLIENT_ID,
        "response_type": "code",
        "redirect_uri": "https://localhost/cb",
        "state": "st",
        "code_challenge_method": "S256",
        "code_challenge": "ch",
    }
    with pytest.raises(ProviderError):
        provider.authorization_url(state="st", code_challenge=None, redirect_uri="x", scopes=())


def test_exchange_sends_basic_credentials_and_the_verifier_and_keeps_no_email() -> None:
    fake = FakeCalendly()
    grant = _provider(fake).exchange(code=CODE, code_verifier="v" * 43, redirect_uri="https://x")
    assert grant.external_account_id == ACCOUNT and grant.account_label == "Kit Calendly User"
    assert grant.access_expires_at == NOW + timedelta(hours=2)
    method, url, headers, body = fake.calls[0]
    basic = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    assert (method, url, headers["Authorization"]) == (
        "POST",
        "https://auth.calendly.com/oauth/token",
        f"Basic {basic}",
    )
    form = dict(urllib.parse.parse_qsl((body or b"").decode()))
    assert form["code_verifier"] == "v" * 43 and "client_secret" not in form
    assert "example.test" not in repr(grant)


def test_an_unknown_user_answer_is_refused_and_a_used_refresh_token_is_invalid() -> None:
    fake = FakeCalendly()
    fake.me = {"resource": {"uri": "https://evil.example/users/x"}}
    grant = _provider(fake).exchange(code=CODE, code_verifier="v" * 43, redirect_uri="https://x")
    assert grant.refusal == "account_unknown"
    assert user_of({"resource": {"uri": USER_URI}}) == (None, None)
    provider = _provider(FakeCalendly())
    provider.refresh("cal-refresh-1")
    with pytest.raises(ProviderError) as raised:
        provider.refresh("cal-refresh-1")
    assert raised.value.kind is ErrorKind.UNAUTHORIZED


def test_the_subscription_names_the_user_scope_events_and_key() -> None:
    fake = FakeCalendly()
    provider = _provider(fake)
    grant = provider.exchange(code=CODE, code_verifier="v" * 43, redirect_uri="https://x")
    user = provider.current_user(grant.access_token)
    uuid = provider.create_subscription(grant.access_token, user, "https://h/cb", KEY)
    created = fake.subscriptions[uuid]
    assert (created["scope"], created["events"], created["user"], created["signing_key"]) == (
        "user",
        ["invitee.created", "invitee.canceled"],
        USER_URI,
        KEY,
    )
    fake.fail_next(500)
    with pytest.raises(ProviderError) as raised:
        provider.delete_subscription(grant.access_token, uuid)
    assert raised.value.kind is ErrorKind.RETRYABLE
    assert provider.delete_subscription(grant.access_token, uuid) is True
    assert provider.delete_subscription(grant.access_token, "../users/me") is True
    assert all("/users/me" not in call[1] or call[0] == "GET" for call in fake.calls)
    assert provider.revoke(grant.access_token, "access_token") == "done"
    assert fake.revoked == [grant.access_token]


# ---------------------------------------------------------------- the signature --


def test_the_signature_is_hex_hmac_of_the_time_and_the_body_within_180_seconds() -> None:
    raw = json.dumps(delivery()).encode()
    assert verify_calendly(raw, signature(raw), [KEY], NOW)["event"] == "invitee.created"
    assert verify_calendly(raw, signature(raw, APP_KEY), [KEY, APP_KEY], NOW)
    late = NOW - timedelta(seconds=181)
    for header, keys, at in (
        (None, [KEY], NOW),
        ("v1=" + "0" * 64, [KEY], NOW),
        (signature(raw, "whsec_other"), [KEY], NOW),
        (signature(raw, at=late), [KEY], NOW),
        (signature(raw), [KEY], NOW + timedelta(seconds=181)),
        (signature(raw).upper(), [KEY], NOW),
    ):
        with pytest.raises(Unverifiable):
            verify_calendly(raw, header, keys, at)
    with pytest.raises(Unverifiable):
        verify_calendly(raw + b" ", signature(raw), [KEY], NOW)


def test_a_re_serialized_body_is_accepted_like_the_documented_node_example() -> None:
    raw = json.dumps(delivery(), indent=2).encode()
    compact = json.dumps(json.loads(raw), separators=(",", ":"), ensure_ascii=False).encode()
    assert verify_calendly(raw, signature(compact), [KEY], NOW)


# ------------------------------------------------------------------- the parser --


def test_an_invitee_becomes_a_booking_without_personal_values() -> None:
    event = parse_calendly(delivery())
    assert (event.kind, event.ref, event.previous_ref, event.event_type_ref) == (
        "created",
        "INV0000000000001",
        None,
        "TYPE000000000001",
    )
    assert event.start_at == datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    assert event.reference == INVITEE and event.subject_token is None
    shown = repr(event)
    for value in ("invitee@example.test", "Synthetic Invitee", "Large", "newsletter", "zoom"):
        assert value not in shown


def test_a_reschedule_moves_the_booking_and_its_paired_cancellation_is_ignored() -> None:
    moved = parse_calendly(delivery(old_invitee=OLD_INVITEE))
    assert (moved.kind, moved.previous_ref) == ("rescheduled", "INV0000000000000")
    cancelled = parse_calendly(delivery("invitee.canceled", rescheduled=False))
    assert (cancelled.kind, cancelled.reference) == ("cancelled", None)
    with pytest.raises(Unsupported):
        parse_calendly(delivery("invitee.canceled", uri=OLD_INVITEE, rescheduled=True))


def test_other_events_and_malformed_invitees_store_nothing() -> None:
    with pytest.raises(Unsupported):
        parse_calendly(delivery("routing_form_submission.created"))
    for bad in (
        {"uri": "https://api.calendly.com/users/INV0000000000001"},
        {"uri": None},
        {"old_invitee": "https://evil.example/invitees/x"},
    ):
        with pytest.raises(Invalid):
            parse_calendly(delivery(**bad))
    with pytest.raises(Invalid):
        parse_calendly({"event": "invitee.created", "payload": []})
