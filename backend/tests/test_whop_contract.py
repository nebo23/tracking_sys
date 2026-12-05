"""Whop's signature, event mapping and bounded reads against fixtures (021-A6.2, WA-8).

Pure functions and a fake transport (tests/whop_api.py); no case contacts Whop.
"""

import base64
import hashlib
import hmac
import json
import urllib.parse
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from whop_api import (
    BUSINESS,
    KEY,
    OTHER_BUSINESS,
    SANDBOX_KEY,
    SECRET,
    FakeWhop,
    dispute,
    event,
    money,
    payment,
    refund,
    sign,
)

from app.ledger import EvidenceClass, OperationKind
from app.payments import stripe, whop

NOW = datetime.now(UTC)


def _body(item) -> bytes:
    return json.dumps(item).encode()


def _verified(item, **headers):
    body = _body(item)
    return whop.verify(body, {**sign(body), **headers}, [SECRET], NOW)


def _mapped(item, environment="live", business=BUSINESS):
    return whop.map_event(_verified(item), business, environment)


def test_a_signature_needs_a_fresh_timestamp_and_a_v1_entry_under_a_live_secret() -> None:
    body = _body(event("payment.succeeded", payment(1)))
    found = whop.verify(body, sign(body), ["ws_synthetic-signing-0003", SECRET], NOW)
    assert (found.type, found.account) == ("payment.succeeded", BUSINESS)
    # The diagnostic digest is the delivery's: a retry of one delivery keeps its webhook-id.
    again = whop.verify(body, sign(body), [SECRET], NOW)
    assert found.delivery_digest == again.delivery_digest and len(found.delivery_digest) == 64
    other = whop.verify(body, sign(body, message="msg_other"), [SECRET], NOW)
    assert other.delivery_digest != found.delivery_digest
    # A rolled secret: one entry per secret, separated by spaces; any one matching is enough.
    second = sign(body)["webhook-signature"]
    rolled = sign(body, "ws_synthetic-signing-0002", None, None, second)
    assert whop.verify(body, rolled, [SECRET], NOW).message_id == found.message_id
    stamp = int(NOW.timestamp())
    headers = sign(body, SECRET, stamp)
    refused = [
        sign(body, "ws_synthetic-signing-9999"),  # another secret
        sign(body, SECRET, stamp - 301),  # outside the 300-second tolerance
        sign(body, SECRET, stamp + 301),
        {**sign(body), "webhook-signature": "v1a," + sign(body)["webhook-signature"][3:]},
        {**sign(body), "webhook-signature": "v1," + "A" * 44},  # not base64 of 32 bytes
        {**sign(body), "webhook-signature": ""},
        {**sign(body), "webhook-id": None},
        {**sign(body), "webhook-timestamp": "abc"},
        {**sign(body), "webhook-timestamp": None},
        {**headers, "webhook-id": "msg_tampered"},  # the ID is part of the signed string
        {**headers, "webhook-timestamp": str(stamp + 1)},  # so is the timestamp
    ]
    for headers in refused:
        with pytest.raises(whop.Unverifiable):
            whop.verify(body, headers, [SECRET], NOW)
    with pytest.raises(whop.Unverifiable):
        whop.verify(body + b" ", sign(body), [SECRET], NOW)
    for raw in (b"[]", b'{"type": "payment.succeeded"}', b'{"data": {}}', b"not json"):
        with pytest.raises(whop.Unverifiable):
            whop.verify(raw, sign(raw), [SECRET], NOW)


def test_the_key_is_the_secret_text_as_whop_gives_it() -> None:
    body = _body(event("payment.succeeded", payment(1)))
    headers = sign(body)
    # Standard Webhooks libraries base64-decode a whsec_ secret; Whop's ws_ secret is used as
    # given, so a signature made with the decoded bytes of its tail does not verify.
    tail = SECRET.removeprefix("ws_")
    decoded = base64.b64decode(tail + "=" * (-len(tail) % 4), validate=False)
    signed = f"{headers['webhook-id']}.{headers['webhook-timestamp']}.".encode() + body
    other = base64.b64encode(hmac.new(decoded, signed, hashlib.sha256).digest()).decode()
    with pytest.raises(whop.Unverifiable):
        whop.verify(body, {**headers, "webhook-signature": f"v1,{other}"}, [SECRET], NOW)
    assert whop.verify(body, headers, [SECRET], NOW).type == "payment.succeeded"


def test_a_paid_payment_is_one_sale_of_its_exact_total() -> None:
    mapped = _mapped(event("payment.succeeded", payment(1, total="125.50")))
    posting = mapped.posting
    assert mapped.outcome == "stored" and posting is not None
    assert (posting.kind, posting.classification) == (
        OperationKind.SALE,
        EvidenceClass.CONFIRMED_CAPTURE,
    )
    assert (posting.operation_id, posting.amount.minor, posting.amount.currency.code) == (
        "pay_0000000000000001",
        12550,
        "USD",
    )
    assert posting.parent_operation_id is None
    assert posting.source_account_id == "whop" and posting.source_reference == "whop:" + (
        "pay_0000000000000001"
    )
    assert posting.effective_at == datetime.fromisoformat(payment(1)["paid_at"])
    # A zero-decimal currency: the decimal string is whole units.
    yen = _mapped(event("payment.succeeded", payment(2, total="1500", currency="jpy")))
    assert (yen.posting.amount.minor, yen.posting.amount.currency.exponent) == (1500, 0)
    # Without paid_at, the payment's creation time.
    created = _mapped(event("payment.succeeded", payment(3, paid_at=None)))
    assert created.posting.effective_at == datetime.fromisoformat(payment(3)["created_at"])


@pytest.mark.parametrize(
    ("total", "reason"),
    [
        (money("12.505"), "invalid_amount"),  # more decimals than USD has
        (money("12.50", decimals=3), "invalid_amount"),  # decimals disagree with ISO
        (money("1e5"), "invalid_amount"),
        (money("-1.00"), "invalid_amount"),
        (money("0.00"), "invalid_amount"),
        ({**money("12.50"), "amount": 12.5}, "invalid_amount"),  # a number, not the string
        (money("12.500", "bhd", 3), "unsupported_currency"),  # three decimals, allow-listed
        (money("12.50", "USD"), "unsupported_currency"),  # Whop's codes are lowercase
        (money("12.50", "xxx"), "unsupported_currency"),
        (None, "invalid_amount"),
    ],
)
def test_an_amount_that_is_not_exact_is_never_rounded(total, reason) -> None:
    item = payment(4)
    item["total"] = total
    mapped = _mapped(event("payment.succeeded", item))
    assert (mapped.outcome, mapped.reason, mapped.posting) == ("unmapped", reason, None)


@pytest.mark.parametrize(
    ("status", "outcome", "reason"),
    [
        ("authorized", "not_posted", "authorization"),
        ("pending", "not_posted", "pending"),
        ("open", "not_posted", "pending"),
        ("draft", "not_posted", "pending"),
        ("void", "not_posted", "failed"),
        ("uncollectible", "not_posted", "failed"),
        ("unresolved", "not_posted", "failed"),
        ("refunded", "unmapped", "unsupported_state"),
    ],
)
def test_only_a_paid_payment_posts(status, outcome, reason) -> None:
    mapped = _mapped(event("payment.succeeded", payment(5, status=status)))
    assert (mapped.outcome, mapped.reason, mapped.posting) == (outcome, reason, None)


def test_the_business_binds_the_event_and_the_payment() -> None:
    # The envelope of another business: nothing posts, whatever the payment says.
    other = _mapped(event("payment.succeeded", payment(6), account=OTHER_BUSINESS))
    assert (other.outcome, other.reason) == ("unmapped", "account_mismatch")
    # A payment of another business inside an envelope of this one.
    inner = _mapped(event("payment.succeeded", payment(7, account_id=OTHER_BUSINESS)))
    assert (inner.outcome, inner.reason) == ("unmapped", "account_mismatch")
    missing = _mapped(event("payment.succeeded", payment(8, account_id=None)))
    assert (missing.outcome, missing.reason) == ("unmapped", "account_mismatch")
    # A webhook pinned before 2026-08-14 names the account company_id.
    older = _mapped(event("payment.succeeded", payment(9), field="company_id"))
    assert older.outcome == "stored"
    absent = event("payment.succeeded", payment(10))
    del absent["account_id"]
    assert _mapped(absent).reason == "account_mismatch"


def test_a_sandbox_source_posts_nothing() -> None:
    for item in (
        event("payment.succeeded", payment(11)),
        event("refund.created", refund(1, 11)),
        event("dispute.updated", dispute(1, 11, "lost")),
        event("payment.succeeded", payment(12), account=OTHER_BUSINESS),
    ):
        mapped = _mapped(item, environment="sandbox")
        assert (mapped.outcome, mapped.reason, mapped.posting) == ("test_mode", None, None)
    assert whop.map_read(payment(13), BUSINESS, "sandbox").outcome == "test_mode"


def test_other_payment_events_and_membership_events_post_nothing() -> None:
    expected = {
        "payment.created": "pending",
        "payment.pending": "pending",
        "payment.requires_action": "pending",
        "payment.authorized": "authorization",
        "payment.failed": "failed",
        "payment.canceled": "failed",
    }
    for kind, reason in expected.items():
        mapped = _mapped(event(kind, payment(14)))
        assert (mapped.outcome, mapped.reason) == ("not_posted", reason), kind
    for kind in ("membership.activated", "membership.updated", "dispute_alert.created", "x.y"):
        mapped = _mapped(event(kind, {"id": "mem_1"}))
        assert (mapped.outcome, mapped.reason) == ("unmapped", "unsupported_event"), kind


def test_a_succeeded_refund_adjusts_its_own_payment() -> None:
    mapped = _mapped(event("refund.updated", refund(1, 15, amount="25.00")))
    posting = mapped.posting
    assert (posting.kind, posting.classification) == (
        OperationKind.REFUND,
        EvidenceClass.CONFIRMED_ADJUSTMENT,
    )
    assert (posting.operation_id, posting.parent_operation_id, posting.amount.minor) == (
        "rf_0000000000000001",
        "pay_0000000000000015",
        2500,
    )
    for status, outcome, reason in (
        ("pending", "not_posted", "pending"),
        ("requires_action", "not_posted", "pending"),
        ("failed", "not_posted", "failed"),
        ("canceled", "not_posted", "failed"),
        ("reversed", "unmapped", "unsupported_state"),
    ):
        found = _mapped(event("refund.updated", refund(2, 15, status=status)))
        assert (found.outcome, found.reason) == (outcome, reason), status
    orphan = _mapped(event("refund.created", refund(3, 15, payment_id=None)))
    assert (orphan.outcome, orphan.reason) == ("unmapped", "invalid_parent")


def test_a_dispute_is_held_and_only_a_lost_one_is_a_chargeback() -> None:
    for status in ("needs_response", "warning_needs_response", "under_review", "unknown"):
        held = _mapped(event("dispute.created", dispute(1, 16, status)))
        assert (held.outcome, held.reason) == ("not_posted", "dispute_held"), status
    for status in ("won", "warning_closed", "prevented"):
        closed = _mapped(event("dispute.updated", dispute(2, 16, status)))
        assert (closed.outcome, closed.reason) == ("not_posted", "dispute_closed"), status
    lost = _mapped(event("dispute.updated", dispute(3, 16, "lost")))
    posting = lost.posting
    assert (posting.kind, posting.parent_operation_id, posting.amount.minor) == (
        OperationKind.CHARGEBACK,
        "pay_0000000000000016",
        12500,
    )
    # The disputed amount is a JSON number in whole units, read exactly.
    exact = _mapped(event("dispute.updated", dispute(4, 16, "lost", amount=49.99)))
    assert exact.posting.amount.minor == 4999
    for amount in (49.999, 0, -5, "49.99", True):
        refused = _mapped(event("dispute.updated", dispute(5, 16, "lost", amount=amount)))
        assert (refused.outcome, refused.reason) == ("unmapped", "invalid_amount"), amount
    currency = _mapped(event("dispute.updated", dispute(6, 16, "lost", currency="bhd")))
    assert currency.reason == "unsupported_currency"
    orphan = _mapped(event("dispute.updated", dispute(7, 16, "lost", payment=None)))
    assert orphan.reason == "invalid_parent"


def test_a_number_keeps_its_exact_decimal_text() -> None:
    # Parsed with Decimal, 0.1 + 0.2 style values stay exact.
    body = _body(event("dispute.updated", dispute(8, 17, "lost")))
    body = body.replace(b'"amount": 125.0', b'"amount": 10.10')
    verified = whop.verify(body, sign(body), [SECRET], NOW)
    assert verified.item["amount"] == Decimal("10.10")
    assert whop.map_event(verified, BUSINESS, "live").posting.amount.minor == 1010


def test_the_delivery_id_follows_the_posted_state_not_the_delivery() -> None:
    first = _mapped(event("payment.succeeded", payment(18), number=1)).posting
    second = _mapped(event("payment.succeeded", payment(18), number=2)).posting
    read = whop.map_read(payment(18), BUSINESS, "live").posting
    assert first.delivery_id == second.delivery_id == read.delivery_id
    assert first.delivery_id.startswith("whop:pay_0000000000000018:")
    changed = _mapped(event("payment.succeeded", payment(18, total="126.00"))).posting
    assert changed.delivery_id != first.delivery_id
    # No buyer, membership, product or metadata reaches a posting.
    text = repr(first)
    for value in ("buyer@example.test", "Synthetic Buyer", "mem_SYNTHETIC", "synthetic-1"):
        assert value not in text


def test_the_reader_pages_with_the_cursor_on_the_environments_host() -> None:
    fake = FakeWhop()
    fake.payments = [payment(n) for n in range(1, 251)]
    page = whop.WhopReader(KEY, "live", transport=fake).payments(NOW - timedelta(days=30))
    assert len(page.items) == 250 and page.truncated is False
    assert len(fake.calls) == 3
    method, url, headers = fake.calls[0]
    assert method == "GET" and url.startswith("https://api.whop.com/api/v1/payments?")
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    assert query["first"] == "100" and "after" not in query
    window = datetime.fromisoformat(query["created_after"])
    assert (
        window.tzinfo is not None and abs(window - (NOW - timedelta(days=30))).total_seconds() < 1
    )
    assert headers["Authorization"] == f"Bearer {KEY}"
    later = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(fake.calls[1][1]).query))
    assert later["after"] == "cursor-100" and later["created_after"] == query["created_after"]
    sandbox = FakeWhop(SANDBOX_KEY, "sandbox")
    sandbox.payments = [payment(1)]
    reader = whop.WhopReader(SANDBOX_KEY, "sandbox", transport=sandbox)
    found = reader.payments(NOW - timedelta(days=30))
    assert sandbox.calls[0][1].startswith("https://sandbox-api.whop.com/api/v1/payments?")
    assert [item["id"] for item in found.items] == ["pay_0000000000000001"]
    # The window's start bounds the read: a payment created before it is not listed.
    assert reader.payments(NOW).items == []


def test_the_reader_stops_at_its_page_bound_and_reports_failures() -> None:
    endless = FakeWhop()
    endless.endless = True
    page = whop.WhopReader(KEY, "live", transport=endless, pages=10).payments(NOW)
    assert page.truncated is True and len(endless.calls) == 10
    for status, error in ((401, stripe.ReadRefused), (403, stripe.ReadRefused)):
        fake = FakeWhop()
        fake.fail_next(status)
        with pytest.raises(error):
            whop.WhopReader(KEY, "live", transport=fake).payments(NOW)
    for status in (429, 500):
        fake = FakeWhop()
        fake.fail_next(status)
        with pytest.raises(stripe.ReadUnavailable):
            whop.WhopReader(KEY, "live", transport=fake).payments(NOW)
    wrong = FakeWhop("whop-synthetic-other-key-0001")
    with pytest.raises(stripe.ReadRefused):
        whop.WhopReader(KEY, "live", transport=wrong).payments(NOW)
    assert repr(whop.WhopReader(KEY, "live")) == "WhopReader()"


def test_subminor_digits_survive_long_coefficients():
    assert (
        whop.map_read(
            payment(1, total="123456789012345.120000000000000000000001"), BUSINESS, "live"
        ).reason
        == "invalid_amount"
    )
    assert (
        whop.map_read(
            payment(1, total="123456789012345.120000000000000000000000"), BUSINESS, "live"
        ).posting.amount.minor
        == 12345678901234512
    )


def test_every_read_sends_the_pinned_version_and_an_event_of_another_version_posts_nothing():
    from app.payments.stripe import Reply

    sent = []

    def transport(method, url, headers, body):
        sent.append(headers.get("Api-Version-Date"))
        return Reply(200, {"data": [], "page_info": {"has_next_page": False}})

    whop.WhopReader(KEY, "live", transport=transport).payments(NOW)
    assert sent == [whop.API_VERSION_DATE] == ["2026-12-04-1"]
    for version in ("2026-08-14", "2025-01-01", None):
        item = event("payment.succeeded", payment(30), version=version)
        if version is None:
            del item["api_version_date"]
        mapped = _mapped(item)
        assert (mapped.outcome, mapped.reason, mapped.posting) == (
            "unmapped",
            "unsupported_event",
            None,
        ), version
        assert whop.confirmation_target(_verified(item), BUSINESS, "live") is None
    # A sandbox source's events stay tests whatever their version.
    older = event("payment.succeeded", payment(31), version="2026-08-14")
    assert _mapped(older, environment="sandbox").outcome == "test_mode"


@pytest.mark.parametrize(
    "page_info",
    [
        {"has_next_page": True, "end_cursor": None},
        {"has_next_page": True},
        {"has_next_page": True, "end_cursor": ""},
        {"has_next_page": True, "end_cursor": "c" * 600},
        {"end_cursor": "cursor-1"},
        None,
    ],
)
def test_a_read_without_a_usable_next_cursor_is_never_complete(page_info):
    from app.payments.stripe import Reply

    def transport(method, url, headers, body):
        reply = {"data": [payment(1)]}
        if page_info is not None:
            reply["page_info"] = page_info
        return Reply(200, reply)

    page = whop.WhopReader(KEY, "live", transport=transport).payments(NOW)
    assert page.truncated is True and len(page.items) == 1


def test_a_repeated_cursor_ends_the_read_as_truncated():
    from app.payments.stripe import Reply

    cursors = iter(["c1", "c2", "c1", "c3"])
    calls = []

    def transport(method, url, headers, body):
        calls.append(url)
        return Reply(
            200,
            {
                "data": [payment(len(calls))],
                "page_info": {"has_next_page": True, "end_cursor": next(cursors)},
            },
        )

    page = whop.WhopReader(KEY, "live", transport=transport).payments(NOW)
    assert page.truncated is True and len(calls) == 3 and len(page.items) == 3
    done = whop.WhopReader(
        KEY,
        "live",
        transport=lambda *args: Reply(200, {"data": [], "page_info": {"has_next_page": False}}),
    ).payments(NOW)
    assert done.truncated is False


def test_one_payment_is_read_from_the_environments_host():
    fake = FakeWhop()
    fake.payments = [payment(1)]
    reader = whop.WhopReader(KEY, "live", transport=fake)
    assert reader.payment("pay_0000000000000001")["account_id"] == BUSINESS
    assert reader.payment("pay_0000000000000002") is None  # 404
    assert reader.payment("not-a-payment-id") is None
    method, url, headers = fake.calls[0]
    assert (method, url) == ("GET", "https://api.whop.com/api/v1/payments/pay_0000000000000001")
    assert headers["Api-Version-Date"] == whop.API_VERSION_DATE
    assert len(fake.calls) == 2  # the malformed ID is never sent
    for status, error in (
        (401, stripe.ReadRefused),
        (403, stripe.ReadRefused),
        (500, stripe.ReadUnavailable),
        (429, stripe.ReadUnavailable),
    ):
        failing = FakeWhop()
        failing.fail_next(status)
        with pytest.raises(error):
            whop.WhopReader(KEY, "live", transport=failing).payment("pay_0000000000000001")


def test_a_live_sale_is_read_through_and_needs_the_same_payment_of_the_same_business():
    signed = _verified(event("payment.succeeded", payment(40, total="999.00")))
    assert whop.confirmation_target(signed, BUSINESS, "live") == "pay_0000000000000040"
    assert whop.confirmation_target(signed, BUSINESS, "sandbox") is None
    # The sale comes from the production copy, as the read-back reads it.
    copy = payment(40, total="125.00")
    sale = whop.confirm(signed, BUSINESS, "live", copy).posting
    assert sale.amount.minor == 12500
    assert sale.delivery_id == whop.map_read(copy, BUSINESS, "live").posting.delivery_id
    unknown = whop.confirm(signed, BUSINESS, "live", None)
    assert (unknown.outcome, unknown.reason, unknown.posting) == (
        "unmapped",
        "account_mismatch",
        None,
    )
    for found in (payment(40, account_id=OTHER_BUSINESS), payment(41)):
        other = whop.confirm(signed, BUSINESS, "live", found)
        assert (other.outcome, other.reason) == ("unmapped", "account_mismatch")
    mixed = _verified(event("payment.succeeded", payment(40, account_id=OTHER_BUSINESS)))
    assert whop.confirm(mixed, BUSINESS, "live", copy).reason == "account_mismatch"
    pending = whop.confirm(signed, BUSINESS, "live", payment(40, status="pending"))
    assert (pending.outcome, pending.reason) == ("not_posted", "pending")


def test_a_refund_or_a_dispute_needs_its_parent_payment_in_production():
    refunded = _verified(event("refund.created", refund(1, 42)))
    assert whop.confirmation_target(refunded, BUSINESS, "live") == "pay_0000000000000042"
    assert (
        whop.confirm(refunded, BUSINESS, "live", payment(42)).posting.kind is OperationKind.REFUND
    )
    assert whop.confirm(refunded, BUSINESS, "live", None).reason == "account_mismatch"
    stranger = payment(42, account_id=OTHER_BUSINESS)
    assert whop.confirm(refunded, BUSINESS, "live", stranger).reason == "account_mismatch"
    lost = _verified(event("dispute.updated", dispute(1, 42, "lost")))
    assert whop.confirmation_target(lost, BUSINESS, "live") == "pay_0000000000000042"
    assert (
        whop.confirm(lost, BUSINESS, "live", payment(42)).posting.kind is OperationKind.CHARGEBACK
    )
    # What would not post is never checked against production.
    for item in (
        event("refund.updated", refund(2, 42, status="pending")),
        event("dispute.created", dispute(2, 42)),
        event("payment.pending", payment(42, status="pending")),
        event("membership.activated", {"id": "mem_1"}),
        event("payment.succeeded", payment(42), account=OTHER_BUSINESS),
    ):
        assert whop.confirmation_target(_verified(item), BUSINESS, "live") is None, item["type"]


def test_a_live_confirmation_has_its_own_short_timeout(monkeypatch):
    from app.payments.stripe import Reply

    seen = []

    def send(method, url, headers, body, timeout=None):
        seen.append(timeout)
        return Reply(404, {})

    monkeypatch.setattr(whop, "http_send", send)
    assert whop.CONFIRM_TIMEOUT < 5  # inside Whop's 5-second delivery budget
    whop.WhopReader(KEY, "live", timeout=whop.CONFIRM_TIMEOUT).payment("pay_0000000000000001")
    whop.WhopReader(KEY, "live").payment("pay_0000000000000001")
    assert seen == [whop.CONFIRM_TIMEOUT, stripe.TIMEOUT]
