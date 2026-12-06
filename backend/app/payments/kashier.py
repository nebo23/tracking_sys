"""Kashier payments: the webhook signature, the signed fields and a gated mapping (021-A6.3).

GP-04 and WA-9 (D-122), with the conditions of D-136 (1) and (4). The facts come from Kashier's
official pages, read on 2026-12-05 (specs/021-growth-backlog/fact-sheet-021-a6-3-kashier.md).
Pure functions only: no database, no network and no logging. Nothing here calls Kashier, and
nothing logs a body, key or signature.

verify() rebuilds the string that Kashier signs (section 1, item 2):
- the keys of data.signatureKeys, without repetition and sorted;
- one key=value pair for each key that data holds, joined with &.
Each value is the field's text: a JSON string as it is, or a JSON number exactly as the body
writes it, never reformatted. It is encoded under RFC 3986, as the documentation's PHP
(PHP_QUERY_RFC3986) and C# (Uri.EscapeDataString) samples do. The hex HMAC-SHA256 of the string
under one of the source's Payment API Keys must equal x-kashier-signature, compared without
regard to case and in constant time. The documentation's printed example is a known answer of
the tests.

A body is unverifiable when its signed values or signatureKeys hold anything else. That covers a
boolean, null, object or array, since the pages do not say how to write them and their samples
disagree. A malformed body is unverifiable too.

Kashier signs only the fields that signatureKeys lists. The operation (the top-level event) is
outside data and unsigned, so map_event() never reads it. It decides from the signed fields only,
and from the source's declared mode:
- a test-mode source is test_mode;
- a relied-upon field that is not signed is unmapped (unsigned_field);
- a pending or failed status posts nothing;
- a SUCCESS posts nothing either. Its currency and amount are checked, and then the gate holds
  it: not_posted with amount_unit_unconfirmed.
The gate stays until the owner confirms the unit of the webhook amount (D-136 (4), fact sheet
section 3). This module has no code path that posts a Kashier amount; opening the gate is a
reviewed code change, never a setting.
"""

import hashlib
import hmac
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from app.advertising.currencies import EXPONENTS
from app.payments.paymob import Mapped

# The source's declared mode; every event of a test-mode source posts nothing.
MODES = ("live", "test")
HEADER = "x-kashier-signature"
# The mode's Payment API Key, the merchant ID as the documented example writes it (MID-XXXXX-XXX)
# and the hex signature.
PAYMENT_KEY = re.compile(r"[!-~]{8,256}")
MERCHANT = re.compile(r"MID-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
MAX_MERCHANT = 64
SIGNATURE = re.compile(r"[0-9a-fA-F]{64}")
SIGNED_KEY = re.compile(r"[A-Za-z0-9_]{1,64}")
MAX_SIGNED_KEYS = 64
# The fields that the decisions read, or will read once the gate opens. Each must be signed;
# otherwise the event is unmapped (unsigned_field): "Reject the event if a field you rely on is
# missing from the list."
RELIED = ("amount", "currency", "kashierOrderId", "status", "transactionId")
AMOUNT = re.compile(r"[0-9]{1,18}(?:\.[0-9]{1,6})?")
# The webhook events the setup steps name. A partial refund matches no subscription.
EVENTS = ("pay", "refund")
GATE = "amount_unit_unconfirmed"


class Unverifiable(ValueError):
    """The delivery cannot be verified; the route answers 401 and stores nothing."""


class _Number(str):
    """The exact text of a JSON number in the body."""


def _constant(name: str) -> Any:
    raise ValueError(name)


@dataclass(frozen=True)
class KashierEvent:
    # The signed fields that data holds, as their signed text.
    signed: Mapping[str, str]
    # A digest of the received signature, the key of the delivery's diagnostic row.
    delivery_digest: str


def _text(value: Any) -> str:
    if isinstance(value, str):
        return str(value)
    raise Unverifiable("invalid_body")


# The string Kashier signs for one data object, and the signed keys that data holds.
def signed_string(data: Mapping[str, Any]) -> tuple[str, frozenset[str]]:
    keys = data.get("signatureKeys")
    if not isinstance(keys, list) or not 0 < len(keys) <= MAX_SIGNED_KEYS:
        raise Unverifiable("invalid_body")
    if not all(type(key) is str and SIGNED_KEY.fullmatch(key) for key in keys):
        raise Unverifiable("invalid_body")
    pairs: list[str] = []
    present: set[str] = set()
    for key in sorted(set(keys)):
        if key in data:
            pairs.append(f"{key}={quote(_text(data[key]), safe='')}")
            present.add(key)
    return "&".join(pairs), frozenset(present)


# Verify one delivery and return its signed fields; every live key is compared.
def verify(body: bytes, signature: str | None, keys: Iterable[str]) -> KashierEvent:
    if not isinstance(signature, str) or not SIGNATURE.fullmatch(signature):
        raise Unverifiable("missing_signature")
    try:
        payload = json.loads(body, parse_int=_Number, parse_float=_Number, parse_constant=_constant)
    except (ValueError, UnicodeDecodeError, RecursionError) as error:
        raise Unverifiable("invalid_body") from error
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise Unverifiable("invalid_body")
    try:
        message, present = signed_string(data)
    except UnicodeEncodeError as error:
        raise Unverifiable("invalid_body") from error
    received = signature.lower()
    matched = False
    for key in keys:
        expected = hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()
        matched = hmac.compare_digest(expected, received) | matched
    if not matched:
        raise Unverifiable("invalid_signature")
    digest = hashlib.sha256(f"kashier:v1:{received}".encode()).hexdigest()
    return KashierEvent({key: str(data[key]) for key in sorted(present)}, digest)


# An ISO 4217 code with zero or two decimals, as Kashier writes it (EGP), or None.
def _currency(code: str) -> str | None:
    if len(code) != 3 or code != code.upper() or EXPONENTS.get(code) not in (0, 2):
        return None
    return code


def _amount(text: str) -> bool:
    return AMOUNT.fullmatch(text) is not None and Decimal(text) > 0


# One verified event of a source in `mode`, decided from the signed fields only.
def map_event(event: KashierEvent, mode: str) -> Mapped:
    if mode != "live":
        return Mapped("test_mode", None)
    if any(field not in event.signed for field in RELIED):
        return Mapped("unmapped", "unsigned_field")
    status = event.signed["status"]
    if status == "PENDING":
        return Mapped("not_posted", "pending")
    if status == "FAILURE":
        return Mapped("not_posted", "failed")
    if status != "SUCCESS":
        return Mapped("unmapped", "unsupported_state")
    if _currency(event.signed["currency"]) is None:
        return Mapped("unmapped", "unsupported_currency")
    if not _amount(event.signed["amount"]):
        return Mapped("unmapped", "invalid_amount")
    # The gate (D-136 (4)): whatever the unsigned operation, no amount posts until its unit is
    # confirmed.
    return Mapped("not_posted", GATE)
