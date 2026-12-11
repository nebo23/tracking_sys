"""Specification 021-A5 ManyChat key check, body reading and gate (D-138 (3), D-143).

Fact sheet specs/021-growth-backlog/fact-sheet-021-a5-manychat.md, section 3: the source's key in
X-Connect-Key against every live key, only event_key, flow, campaign, content, ad_id and ts_ref
read from the body, a keyed digest of the event_key per source, and an intake that stays closed
while the manychat.external_request rule is stale. Synthetic values only; nothing calls ManyChat.
"""

import json
from dataclasses import replace
from datetime import date
from uuid import UUID

import pytest
from pydantic import SecretStr

from app.integrations.bookings import Invalid
from app.privacy import providers
from app.services import manychat
from app.services.integrations import (
    CALLBACKS,
    Unverifiable,
    _client_secret,
    _issued_secret,
    kind_allowed,
)
from app.services.manychat import event_digest, parse_referral, referrals_view, verify_key

KEY = "mck_" + "K" * 43
OLD_KEY = "mck_" + "O" * 43
REFERENCE = "tsr_" + "R" * 43
TOKEN = "sbj_" + "T" * 43
SOURCE = UUID("00000000-0000-4000-8000-0000000000a5")
OTHER_SOURCE = UUID("00000000-0000-4000-8000-0000000000b5")
TODAY = date(2026, 12, 11)
# A 16-digit number that passes the Luhn check, as a Meta ad ID can.
LUHN_AD = "4242424242424242"


def body(**fields) -> bytes:
    return json.dumps({"event_key": "contact-314:flow-welcome", **fields}).encode()


def test_the_key_must_equal_a_live_key_of_the_source():
    verify_key(KEY, [KEY])
    # A replaced key stays valid during the overlap: every live key is compared.
    verify_key(OLD_KEY, [KEY, OLD_KEY])
    verify_key(KEY, [KEY, OLD_KEY])
    for header in (None, "", KEY[:-1], KEY + "x", "whsec_" + "K" * 43, KEY.lower(), " " + KEY):
        with pytest.raises(Unverifiable):
            verify_key(header, [KEY])
    with pytest.raises(Unverifiable):
        verify_key(OLD_KEY, [KEY])
    with pytest.raises(Unverifiable):
        verify_key(KEY, [])


def test_only_the_referral_fields_are_read():
    referral = parse_referral(
        body(
            flow="Welcome flow",
            campaign="Ramadan sale",
            content="Reel 3",
            ad_id="120210000000000001",
            ts_ref=REFERENCE,
            first_name="Synthetic",
            phone="+201000000000",
            last_input_text="hello",
        )
    )
    assert referral == manychat.Referral(
        event_key="contact-314:flow-welcome",
        flow="Welcome flow",
        campaign="Ramadan sale",
        content="Reel 3",
        ad_id="120210000000000001",
        reference=REFERENCE,
    )
    # The fields a flow may leave empty count as absent.
    bare = parse_referral(body(flow=None, campaign="", content=None, ad_id="", ts_ref=""))
    assert (bare.flow, bare.campaign, bare.content, bare.ad_id, bare.reference) == (
        None,
        None,
        None,
        None,
        None,
    )
    # Numbers a flow inserts without quotes are read as their digits.
    numbers = parse_referral(json.dumps({"event_key": 314, "ad_id": 120210000000000001}).encode())
    assert (numbers.event_key, numbers.ad_id) == ("314", "120210000000000001")


def test_an_ad_id_is_never_checked_against_the_card_rule():
    assert parse_referral(body(ad_id=LUHN_AD)).ad_id == LUHN_AD
    # A label is: a card number in a campaign name refuses the request.
    with pytest.raises(Invalid):
        parse_referral(body(campaign=f"Promo {LUHN_AD}"))


def test_the_event_key_takes_any_printable_reference_without_spaces():
    # The flow chooses its reference; it is kept only as a keyed digest, so no personal-data rule
    # runs on it.
    for value in ("a", "x" * 128, "314|welcome|2026-12-11", LUHN_AD, "buyer@example.test", "مرحبا"):
        assert parse_referral(body(event_key=value)).event_key == value


@pytest.mark.parametrize(
    "change",
    [
        {"event_key": None},
        {"event_key": ""},
        {"event_key": "x" * 129},
        {"event_key": "two words"},
        {"event_key": "tab\there"},
        {"event_key": "line\nbreak"},
        {"event_key": True},
        {"event_key": 3.5},
        {"event_key": ["a"]},
        {"flow": "x" * 101},
        {"flow": " padded"},
        {"flow": "padded "},
        {"flow": 7},
        {"flow": True},
        {"flow": "bell\x07"},
        {"campaign": "write to buyer@example.test"},
        {"content": "call +20 100 000 0000"},
        {"content": {"nested": "value"}},
        {"ad_id": "0123"},
        {"ad_id": "1" * 33},
        {"ad_id": "12ab"},
        {"ad_id": -5},
        {"ad_id": True},
        {"ad_id": 1.5},
    ],
)
def test_a_field_of_another_type_or_shape_makes_the_request_invalid(change):
    payload = {"event_key": "contact-314:flow-welcome", **change}
    if change.get("event_key", "kept") is None:
        del payload["event_key"]
    with pytest.raises(Invalid):
        parse_referral(json.dumps(payload).encode())


@pytest.mark.parametrize(
    "raw", [b"", b"not json", b"[]", b'"text"', b"null", b"\xff\xfe", b"{" * 100_000]
)
def test_a_body_that_is_not_a_json_object_is_invalid(raw):
    with pytest.raises(Invalid):
        parse_referral(raw)


def test_a_ts_ref_that_is_not_an_issued_reference_is_not_read():
    # D-129: a token is never read from a tool's field; anything but a reference is absent.
    for value in (TOKEN, "tsr_short", REFERENCE + "x", 42, {"ref": REFERENCE}, ["tsr_"]):
        assert parse_referral(body(ts_ref=value)).reference is None


def test_the_event_digest_is_keyed_and_bound_to_the_source(settings):
    first = event_digest(settings, SOURCE, "contact-314:flow-welcome")
    assert first == event_digest(settings, SOURCE, "contact-314:flow-welcome")
    assert len(first) == 64 and "contact-314" not in first
    assert first != event_digest(settings, OTHER_SOURCE, "contact-314:flow-welcome")
    assert first != event_digest(settings, SOURCE, "contact-315:flow-welcome")
    other = settings.model_copy(update={"auth_secret": SecretStr("ef" * 32)})
    assert first != event_digest(other, SOURCE, "contact-314:flow-welcome")


def test_connect_issues_the_key_and_takes_none_from_the_client():
    issued = _issued_secret("manychat")
    assert manychat.KEY.fullmatch(issued)
    assert _issued_secret("manychat") != issued
    assert _issued_secret("signed_webhook").startswith("whsec_")
    assert _client_secret("manychat", None) is None
    with pytest.raises(ValueError):
        _client_secret("manychat", "a-client-chosen-secret-value")
    assert CALLBACKS["manychat"] == "/integrations/manychat/{key}"


def test_the_intake_stays_closed_while_the_rule_is_stale(settings, monkeypatch):
    item = providers.rule("manychat.external_request")
    assert item.status is providers.RuleStatus.STALE and item.review_due_at is None
    assert not kind_allowed(settings, "manychat", TODAY)
    switched = settings.model_copy(update={"integrations_manychat_enabled": True})
    # The switch alone does not open it, and neither does the synthetic stand-in.
    assert not kind_allowed(switched, "manychat", TODAY)
    stand_in = switched.model_copy(update={"connector_synthetic_state": "synthetic"})
    assert not kind_allowed(stand_in, "manychat", TODAY)
    current = replace(item, status=providers.RuleStatus.CURRENT, review_due_at=date(2027, 12, 11))
    rules = tuple(current if rule is item else rule for rule in providers.RULES)
    monkeypatch.setattr(providers, "RULES", rules)
    assert kind_allowed(switched, "manychat", TODAY)
    assert not kind_allowed(settings, "manychat", TODAY)
    assert not kind_allowed(switched, "manychat", date(2027, 12, 12))


@pytest.mark.parametrize(
    ("since", "until"),
    [(date(2026, 12, 11), date(2026, 12, 11)), (date(2026, 9, 9), date(2026, 12, 11))],
)
def test_the_report_takes_one_to_92_days(since, until):
    with pytest.raises(ValueError):
        referrals_view(None, SOURCE, SOURCE, since, until)  # type: ignore[arg-type]
