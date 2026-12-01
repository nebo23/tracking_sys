"""Stripe's signature, event mapping and bounded reads against fixtures (021-A6.1, WA-7).

Pure functions and a fake transport (tests/stripe_api.py); no case contacts Stripe.
"""

import json
from datetime import UTC, datetime, timedelta

import pytest
from stripe_api import KEY, SECRET, FakeStripe, charge, dispute, event, refund, sign

from app.ledger import EvidenceClass, OperationKind
from app.payments import stripe

NOW = datetime.now(UTC)


def _verified(item):
    body = json.dumps(item).encode()
    return stripe.verify(body, sign(body), [SECRET], NOW)


def test_a_signature_needs_a_fresh_t_and_a_v1_under_a_live_secret() -> None:
    body = json.dumps(event("charge.succeeded", charge(1))).encode()
    found = stripe.verify(body, sign(body), ["whsec_synthetic-signing-0003", SECRET], NOW)
    assert (found.type, found.livemode) == ("charge.succeeded", True)
    # The diagnostic digest is the event's: a retry of one event has the same one.
    again = stripe.verify(body, sign(body), [SECRET], NOW)
    assert found.delivery_digest == again.delivery_digest and len(found.delivery_digest) == 64
    # A rolled secret: one v1 per secret, any one matching is enough.
    rolled = sign(body, "whsec_synthetic-signing-0002") + "," + sign(body).split(",")[1]
    assert stripe.verify(body, rolled, [SECRET], NOW).event_id == found.event_id
    refused = [
        sign(body, "whsec_synthetic-signing-9999"),  # another secret
        sign(body, SECRET, int(NOW.timestamp()) - 301),  # outside the 300-second tolerance
        sign(body, SECRET, int(NOW.timestamp()) + 301),
        "v0=" + sign(body).split("v1=")[1] + ",t=" + str(int(NOW.timestamp())),  # v0 only
        "t=abc,v1=" + "0" * 64,
        "",
        None,
    ]
    for header in refused:
        with pytest.raises(stripe.Unverifiable):
            stripe.verify(body, header, [SECRET], NOW)
    with pytest.raises(stripe.Unverifiable):
        stripe.verify(body + b" ", sign(body), [SECRET], NOW)
    with pytest.raises(stripe.Unverifiable):
        stripe.verify(b"[]", sign(b"[]"), [SECRET], NOW)


def test_a_captured_charge_is_one_sale_of_its_captured_amount() -> None:
    mapped = stripe.map_event(_verified(event("charge.succeeded", charge(1, amount=12500))))
    posting = mapped.posting
    assert mapped.outcome == "stored" and posting is not None
    assert (posting.kind, posting.classification) == (
        OperationKind.SALE,
        EvidenceClass.CONFIRMED_CAPTURE,
    )
    assert (posting.operation_id, posting.amount.minor, posting.amount.currency.code) == (
        "ch_000000000000000000000001",
        12500,
        "EGP",
    )
    assert posting.source_account_id == "stripe" and posting.parent_operation_id is None
    # A partial capture posts what was captured.
    partial = stripe.map_event(_verified(event("charge.captured", charge(2, amount_captured=4000))))
    assert partial.posting is not None and partial.posting.amount.minor == 4000
    # Nothing personal or descriptive leaves the mapper.
    assert "buyer@example.test" not in repr(posting) and "synthetic-1" not in repr(posting)


@pytest.mark.parametrize(
    ("change", "outcome", "reason"),
    [
        ({"captured": False}, "not_posted", "authorization"),
        ({"status": "pending"}, "not_posted", "pending"),
        ({"status": "failed", "paid": False}, "not_posted", "failed"),
        ({"currency": "isk"}, "unmapped", "unsupported_currency"),
        ({"currency": "kwd"}, "unmapped", "unsupported_currency"),
        ({"currency": "EGP"}, "unmapped", "unsupported_currency"),
        ({"amount_captured": 0}, "unmapped", "invalid_amount"),
        ({"created": "yesterday"}, "unmapped", "invalid_time"),
    ],
)
def test_charges_that_are_not_sales(change, outcome, reason) -> None:
    mapped = stripe.map_event(_verified(event("charge.succeeded", charge(3, **change))))
    assert (mapped.outcome, mapped.reason, mapped.posting) == (outcome, reason, None)


def test_a_zero_decimal_currency_keeps_whole_units() -> None:
    mapped = stripe.map_event(_verified(event("charge.succeeded", charge(4, 500, "jpy"))))
    assert mapped.posting is not None
    assert (mapped.posting.amount.minor, mapped.posting.amount.currency.exponent) == (500, 0)


def test_test_mode_posts_nothing() -> None:
    mapped = stripe.map_event(_verified(event("charge.succeeded", charge(5), livemode=False)))
    assert (mapped.outcome, mapped.posting) == ("test_mode", None)
    assert stripe.map_charge({**charge(5), "livemode": False}).outcome == "test_mode"


def test_a_succeeded_refund_adjusts_its_own_charge() -> None:
    mapped = stripe.map_event(_verified(event("refund.created", refund(1, 7))))
    posting = mapped.posting
    assert posting is not None and posting.kind is OperationKind.REFUND
    assert posting.classification is EvidenceClass.CONFIRMED_ADJUSTMENT
    assert posting.parent_operation_id == "ch_000000000000000000000007"
    for status, reason in (("pending", "pending"), ("requires_action", "pending")):
        held = stripe.map_event(_verified(event("refund.updated", refund(2, 7, status=status))))
        assert (held.outcome, held.reason) == ("not_posted", reason)
    for status in ("failed", "canceled"):
        failed = stripe.map_event(_verified(event("refund.failed", refund(3, 7, status=status))))
        assert (failed.outcome, failed.reason) == ("not_posted", "failed")


def test_a_dispute_is_held_and_only_a_lost_one_posts_a_chargeback() -> None:
    for status in ("needs_response", "under_review", "warning_needs_response"):
        held = stripe.map_event(_verified(event("charge.dispute.created", dispute(1, 7, status))))
        assert (held.outcome, held.reason) == ("not_posted", "dispute_held")
    for status in ("won", "warning_closed", "prevented"):
        closed = stripe.map_event(_verified(event("charge.dispute.closed", dispute(1, 7, status))))
        assert (closed.outcome, closed.reason) == ("not_posted", "dispute_closed")
    lost = stripe.map_event(_verified(event("charge.dispute.closed", dispute(1, 7, "lost"))))
    assert lost.posting is not None and lost.posting.kind is OperationKind.CHARGEBACK
    assert lost.posting.parent_operation_id == "ch_000000000000000000000007"


def test_other_events_are_not_read() -> None:
    for kind in ("charge.refunded", "customer.created", "invoice.paid"):
        mapped = stripe.map_event(_verified(event(kind, charge(8))))
        assert (mapped.outcome, mapped.reason) == ("unmapped", "unsupported_event")


def test_one_state_has_one_delivery_id_whatever_carries_it() -> None:
    first = stripe.map_event(_verified(event("charge.succeeded", charge(9), number=1)))
    second = stripe.map_event(_verified(event("charge.succeeded", charge(9), number=2)))
    read = stripe.map_charge({**charge(9), "livemode": True})
    assert first.posting and second.posting and read.posting
    assert first.posting.delivery_id == second.posting.delivery_id == read.posting.delivery_id


def test_the_reader_pages_with_the_restricted_key_and_stops_at_its_bound() -> None:
    fake = FakeStripe()
    fake.objects["charges"] = [charge(n) for n in range(1, 251)]
    reader = stripe.StripeReader(KEY, transport=fake)
    page = reader.list("charges", NOW - timedelta(days=30))
    assert len(page.items) == 250 and page.truncated is False
    assert len(fake.calls) == 3
    method, url, headers = fake.calls[0]
    assert method == "GET" and url.startswith("https://api.stripe.com/v1/charges?")
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert headers["Stripe-Version"] == "2026-11-18.endive"
    assert "starting_after" in fake.calls[1][1]
    bounded = stripe.StripeReader(KEY, transport=fake, pages=2).list("charges", NOW)
    assert bounded.truncated is False  # created[gte]=now leaves nothing
    endless = FakeStripe()
    endless.endless = True
    capped = stripe.StripeReader(KEY, transport=endless, pages=3).list("charges", NOW)
    assert capped.truncated is True and len(endless.calls) == 3


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, stripe.ReadRefused),
        (403, stripe.ReadRefused),
        (429, stripe.ReadUnavailable),
        (500, stripe.ReadUnavailable),
    ],
)
def test_read_failures(status, error) -> None:
    fake = FakeStripe()
    fake.fail_next(status)
    with pytest.raises(error):
        stripe.StripeReader(KEY, transport=fake).list("refunds", NOW)
    assert repr(stripe.StripeReader(KEY)) == "StripeReader()"
