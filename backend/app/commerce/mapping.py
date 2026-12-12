"""The transaction mapping of specification 021-B1.1 (GP-04 and SH-5 as approved under D-118).

decide() takes one store transaction fact, the financial authority of its payment gateway and
the stored fact of its parent, and returns the fact's outcome and, when the transaction posts,
the 007-A evidence terms. The rules apply in order (B1.1 entry review section 5.2):

1. A truncated order (200 transactions or more) posts nothing: transactions_truncated.
2. A test order or test transaction posts nothing: test_mode.
3. Only a successful transaction can post; pending, awaiting and unknown ones are pending and
   read again later; failed and errored ones are failed; any other status is unsupported.
4. Authorizations and suggested refunds move no money: not_money.
5. A sale or capture: the gift_card gateway is stored value (collected when the card was
   sold); an unassigned gateway is held; a gateway another source records is covered there; a
   store-recorded manual gateway (cash on delivery, bank transfer, mark as paid) is declared
   revenue (SH-5); any other store-recorded gateway is a confirmed capture.
6. A refund, a cash change or a void of a stored sale or capture follows its parent: posted or
   declared as a refund of the parent in the parent's class, or held, covered, stored value or
   test like it. A void of an authorization moves no money. A refund whose parent is unknown,
   an authorization or not yet posted stays parent_unresolved, never guessed.
7. Amounts are presentment money (SH-6) in an allow-listed currency, exact in minor units; a
   value with more decimals than its currency or another code posts nothing. A zero amount
   moves no money.

A gated store (021-B2.1, D-141 (4): Salla; 021-B2.2, D-145: Zid) is never decided here: gated()
records each of its facts without posting anything, until a reviewed pull request opens the gate
with the mapping the owner approves from the test-store check.

Nothing here touches the database; app.commerce.store applies the decisions.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from app.advertising.currencies import UNSUPPORTED, parse_spend
from app.advertising.currencies import currency as allowed_currency
from app.commerce.profiles import SHOPIFY, Profile
from app.commerce.shopify_api import instant
from app.ledger import EvidenceClass, Money, OperationKind

SALE_KINDS = frozenset({"sale", "capture"})
ADJUSTMENT_KINDS = frozenset({"refund", "change", "void"})
NO_MONEY_KINDS = frozenset({"authorization", "emv_authorization", "suggested_refund"})
PENDING_STATUSES = frozenset({"pending", "awaiting_response", "unknown"})
FAILED_STATUSES = frozenset({"failure", "error"})
STORED_VALUE_GATEWAYS = frozenset({"gift_card"})
POSTED = frozenset({"posted", "declared"})
# Parent outcomes an adjustment follows unchanged (it records nothing either).
FOLLOWED = frozenset({"held_authority", "covered_elsewhere", "stored_value", "test_mode"})


@dataclass(frozen=True)
class Fact:
    ref: str
    shop_id: str
    order_ref: str
    order_updated_at: datetime
    order_test: bool
    kind: str
    status: str
    test: bool
    gateway: str
    manual: bool
    amount: str | None
    currency: str | None
    parent_ref: str | None
    processed_at: datetime
    truncated: bool
    # 021-B2.1: the provider's own status of the order (Salla's slug, Zid's payment status), kept
    # for the check that opens the gate.
    source_status: str | None = None


@dataclass(frozen=True)
class Parent:
    kind: str
    outcome: str
    classification: str | None


@dataclass(frozen=True)
class Decision:
    outcome: str
    money: Money | None = None
    operation: OperationKind | None = None
    classification: EvidenceClass | None = None
    parent_operation: str | None = None
    reason: str | None = None


class InvalidFact(ValueError):
    """A record that is not a well-formed store transaction."""


def _bool(attributes: Mapping[str, object], name: str) -> bool:
    value = attributes.get(name)
    if not isinstance(value, bool):
        raise InvalidFact(name)
    return value


def _text(attributes: Mapping[str, object], name: str, *, optional: bool = False) -> str | None:
    value = attributes.get(name)
    if value is None and optional:
        return None
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        raise InvalidFact(name)
    return value


# The fact a commerce record carries (app.commerce.shopify_api.record or
# app.commerce.woocommerce_api.records), checked again against its provider's profile: every
# reference in the profile's family and the store key in its form (shop_id is that key).
def fact_of(
    object_id: str,
    observed_at: datetime,
    attributes: Mapping[str, object],
    profile: Profile = SHOPIFY,
) -> Fact:
    order = _text(attributes, "order")
    parent = _text(attributes, "parent", optional=True)
    shop_id = attributes.get(profile.account_attribute)
    processed = instant(attributes.get("processed_at"))
    for reference in (object_id, order, parent):
        if reference is not None and profile.reference.fullmatch(reference) is None:
            raise InvalidFact("reference")
    if processed is None or not profile.valid_key(shop_id) or order is None:
        raise InvalidFact("fact")
    assert isinstance(shop_id, str)
    amount = attributes.get("amount")
    currency = attributes.get("currency")
    source = attributes.get("source_status")
    return Fact(
        ref=object_id,
        shop_id=shop_id,
        order_ref=order,
        order_updated_at=observed_at,
        order_test=_bool(attributes, "order_test"),
        kind=str(_text(attributes, "kind")),
        status=str(_text(attributes, "status")),
        test=_bool(attributes, "test"),
        gateway=str(_text(attributes, "gateway")),
        manual=_bool(attributes, "manual"),
        amount=amount if isinstance(amount, str) else None,
        currency=currency if isinstance(currency, str) else None,
        parent_ref=parent,
        processed_at=processed,
        truncated=_bool(attributes, "truncated"),
        source_status=source if isinstance(source, str) and 1 <= len(source) <= 40 else None,
    )


# The exact presentment money of a fact, or the outcome that refuses it (rule 7).
def money_of(fact: Fact) -> Money | str:
    parsed = parse_spend(fact.amount, fact.currency)
    if isinstance(parsed, str):
        return "unsupported_currency" if parsed == UNSUPPORTED else "invalid_amount"
    return parsed


# 021-B2.1 (D-141 (4)): the outcome of a fact of a gated store. Nothing posts: a test store's
# facts are test_mode, an explicit unsupported case (status other) is unsupported, a currency
# outside the allowlist is unsupported_currency, and every other fact is unconfirmed.
def gated(fact: Fact) -> Decision:
    if fact.test or fact.order_test:
        return Decision("test_mode")
    if fact.status != "unknown":
        return Decision("unsupported")
    if allowed_currency(fact.currency) is None:
        return Decision("unsupported_currency")
    return Decision("unconfirmed")


def decide(fact: Fact, authority: str | None, parent: Parent | None) -> Decision:
    if fact.truncated:
        return Decision("transactions_truncated")
    if fact.test or fact.order_test:
        return Decision("test_mode")
    if fact.status in PENDING_STATUSES:
        return Decision("pending")
    if fact.status in FAILED_STATUSES:
        return Decision("failed")
    if fact.status != "success":
        return Decision("unsupported")
    if fact.kind in NO_MONEY_KINDS:
        return Decision("not_money")
    if fact.kind not in SALE_KINDS | ADJUSTMENT_KINDS:
        return Decision("unsupported")
    if fact.kind == "void" and parent is not None and parent.kind not in SALE_KINDS:
        return Decision("not_money")
    money = money_of(fact)
    if isinstance(money, str):
        return Decision(money)
    if money.minor == 0:
        return Decision("not_money")
    if fact.kind in SALE_KINDS:
        if fact.gateway in STORED_VALUE_GATEWAYS:
            return Decision("stored_value")
        if authority is None or authority == "unassigned":
            return Decision("held_authority")
        if authority == "other_source":
            return Decision("covered_elsewhere")
        if fact.manual:
            return Decision("declared", money, OperationKind.SALE, EvidenceClass.MANUAL_DECLARATION)
        return Decision("posted", money, OperationKind.SALE, EvidenceClass.CONFIRMED_CAPTURE)
    if parent is None or parent.kind not in SALE_KINDS or fact.parent_ref is None:
        return Decision("parent_unresolved")
    if parent.outcome in FOLLOWED:
        return Decision(parent.outcome)
    if parent.outcome not in POSTED:
        return Decision("parent_unresolved")
    declared = parent.classification == EvidenceClass.MANUAL_DECLARATION.value
    return Decision(
        "declared" if declared else "posted",
        money,
        OperationKind.REFUND,
        EvidenceClass.MANUAL_DECLARATION if declared else EvidenceClass.CONFIRMED_ADJUSTMENT,
        fact.parent_ref,
        {"void": "void", "change": "change"}.get(fact.kind),
    )
