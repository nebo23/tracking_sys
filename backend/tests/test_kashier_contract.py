"""Kashier's signature and the gated mapping against fixtures (021-A6.3, WA-9, D-136).

Pure functions and a separate signer (tests/kashier_api.py); no case contacts Kashier. The printed
example of Kashier's webhooks page is a known answer: its data object, the signed string and the
digest under the illustrative key 11111 (fact sheet section 1, item 2).
"""

import hashlib
import json
from itertools import product

import pytest
from kashier_api import (
    KEY,
    NEW_KEY,
    OTHER_KEY,
    SIGNED,
    encode,
    event,
    message,
    sign,
    signature,
    transaction,
)

from app.payments import kashier

# Kashier's webhooks page, Steps 1, 4 and 5, read on 2026-12-05.
PRINTED_BODY = (
    b'{"data":{"amount":1,"channel":"online | e-commerce","currency":"EGP",'
    b'"kashierOrderId":"9ad06b17-755b-4e21-9774-aff3e2726ac9",'
    b'"merchantOrderId":"1653481557813","method":"card","orderReference":"TEST-ORD-38855",'
    b'"status":"SUCCESS","transactionId":"TX-249893963","transactionResponseCode":"00",'
    b'"signatureKeys":["amount","channel","currency","kashierOrderId","merchantOrderId",'
    b'"method","orderReference","status","transactionId","transactionResponseCode"]}}'
)
PRINTED_STRING = (
    "amount=1&channel=online%20%7C%20e-commerce&currency=EGP"
    "&kashierOrderId=9ad06b17-755b-4e21-9774-aff3e2726ac9&merchantOrderId=1653481557813"
    "&method=card&orderReference=TEST-ORD-38855&status=SUCCESS&transactionId=TX-249893963"
    "&transactionResponseCode=00"
)
PRINTED_KEY = "11111"
PRINTED_DIGEST = "9610477b2255b2a8ef84fd89adfaa5f1305ff9c20324205851890f1ea03109f4"
# Arabic text built from code points, so the source stays ASCII.
ARABIC = "".join(map(chr, (0x0645, 0x0631, 0x062D, 0x0628, 0x0627)))


def _raw(data: dict, key: str = KEY, name: str = "pay") -> tuple[bytes, str]:
    body, headers = sign(event(data, name), key)
    return body, headers["x-kashier-signature"]


# A data object as the verifier reads it from a body: every number keeps its JSON text.
def _parsed(data: dict) -> dict:
    number = kashier._Number
    return json.loads(json.dumps(data), parse_int=number, parse_float=number)


def _event(data: dict, name: str = "pay") -> kashier.KashierEvent:
    body, signed = _raw(data, name=name)
    return kashier.verify(body, signed, [KEY])


def test_the_documented_example_is_a_known_answer() -> None:
    data = json.loads(PRINTED_BODY, parse_int=kashier._Number)["data"]
    assert kashier.signed_string(data)[0] == PRINTED_STRING
    assert signature(PRINTED_STRING, PRINTED_KEY) == PRINTED_DIGEST
    verified = kashier.verify(PRINTED_BODY, PRINTED_DIGEST, [PRINTED_KEY])
    assert verified.signed["amount"] == "1" and verified.signed["status"] == "SUCCESS"
    # The comparison ignores case, and any other digest fails.
    assert kashier.verify(PRINTED_BODY, PRINTED_DIGEST.upper(), [PRINTED_KEY]).signed
    with pytest.raises(kashier.Unverifiable, match="invalid_signature"):
        kashier.verify(PRINTED_BODY, PRINTED_DIGEST[:-1] + "5", [PRINTED_KEY])
    with pytest.raises(kashier.Unverifiable, match="invalid_signature"):
        kashier.verify(PRINTED_BODY, PRINTED_DIGEST, [KEY])


def test_values_are_encoded_under_rfc_3986_byte_by_byte() -> None:
    value = "a b|c!'()*+~/&=%"
    data = {
        "note": value,
        "name": ARABIC,
        "plain": "A-z_0.9~",
        "signatureKeys": ["plain", "note", "name"],
    }
    expected = (
        "name=%D9%85%D8%B1%D8%AD%D8%A8%D8%A7"
        "&note=a%20b%7Cc%21%27%28%29%2A%2B~%2F%26%3D%25"
        "&plain=A-z_0.9~"
    )
    assert kashier.signed_string(data)[0] == expected == message(data)
    assert encode(value) == "a%20b%7Cc%21%27%28%29%2A%2B~%2F%26%3D%25"
    body, signed = _raw({**transaction(1), "note": value, "signatureKeys": [*SIGNED, "note"]})
    assert kashier.verify(body, signed, [KEY]).signed["note"] == value


@pytest.mark.parametrize("text", ["123.450", "1E2", "1.0", "12345", "0.5e-3"])
def test_a_number_is_signed_exactly_as_the_body_writes_it(text: str) -> None:
    body = b'{"event":"pay","data":{"amount":' + text.encode() + b',"signatureKeys":["amount"]}}'
    assert kashier.verify(body, signature(f"amount={text}"), [KEY]).signed["amount"] == text
    # Never as a reformatted number.
    reformatted = str(float(text))
    if reformatted != text:
        with pytest.raises(kashier.Unverifiable, match="invalid_signature"):
            kashier.verify(body, signature(f"amount={reformatted}"), [KEY])


@pytest.mark.parametrize("value", [True, False, None, {"a": "b"}, ["a"], []])
def test_a_signed_value_must_be_a_string_or_a_number(value) -> None:
    data = {**transaction(2), "extra": value, "signatureKeys": [*SIGNED, "extra"]}
    body = json.dumps(event(data)).encode()
    with pytest.raises(kashier.Unverifiable, match="invalid_body"):
        kashier.verify(body, "0" * 64, [KEY])
    # The same values outside signatureKeys are informational and verify.
    unsigned = {**transaction(2), "extra": value}
    assert kashier.verify(*_raw(unsigned), [KEY]).signed["transactionId"] == "TX-000000002"


@pytest.mark.parametrize(
    "keys",
    [None, [], "amount", [1], ["amount", 1], ["amount", "bad-key"], ["amount", "a b"], ["x"] * 65],
)
def test_signature_keys_are_a_bounded_list_of_plain_keys(keys) -> None:
    data = {**transaction(3), "signatureKeys": keys}
    if keys is None:
        del data["signatureKeys"]
    body = json.dumps(event(data)).encode()
    with pytest.raises(kashier.Unverifiable, match="invalid_body"):
        kashier.verify(body, "0" * 64, [KEY])


def test_a_repeated_key_is_signed_once_and_an_absent_one_is_left_out() -> None:
    data = {**transaction(4), "signatureKeys": [*SIGNED, "status", "amount", "notThere"]}
    text, present = kashier.signed_string(_parsed(data))
    assert text == message({**data, "signatureKeys": list(SIGNED)})
    assert "notThere" not in present and present == frozenset(SIGNED)
    assert kashier.verify(*_raw(data), [KEY]).signed["status"] == "SUCCESS"


@pytest.mark.parametrize("header", [None, "", "0" * 63, "0" * 65, "g" * 64, "sha256=" + "0" * 57])
def test_the_header_must_be_a_hex_digest(header) -> None:
    body, _ = _raw(transaction(5))
    with pytest.raises(kashier.Unverifiable, match="missing_signature"):
        kashier.verify(body, header, [KEY])


def test_the_signature_needs_one_live_key() -> None:
    body, signed = _raw(transaction(6))
    with pytest.raises(kashier.Unverifiable, match="invalid_signature"):
        kashier.verify(body, signed, [OTHER_KEY])
    with pytest.raises(kashier.Unverifiable, match="invalid_signature"):
        kashier.verify(body, signed, [])
    # While a replaced key overlaps the new one, either verifies.
    assert kashier.verify(body, signed, [NEW_KEY, KEY]).signed
    assert kashier.verify(body, signed.upper(), [KEY]).signed
    # A changed signed field breaks the signature.
    tampered = body.replace(b'"amount": 123.45', b'"amount": 923.45')
    assert tampered != body
    with pytest.raises(kashier.Unverifiable, match="invalid_signature"):
        kashier.verify(tampered, signed, [KEY])


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not json",
        json.dumps({"data": {"note": chr(0xD800), "signatureKeys": ["note"]}}).encode(),
        b"[]",
        b'{"event":"pay"}',
        b'{"event":"pay","data":[]}',
        b'{"event":"pay","data":{"amount":NaN,"signatureKeys":["amount"]}}',
        b'{"data":{"amount":"\xff","signatureKeys":["amount"]}}',
        b"[" * 100000,
    ],
)
def test_a_malformed_body_is_unverifiable(body: bytes) -> None:
    with pytest.raises(kashier.Unverifiable, match="invalid_body"):
        kashier.verify(body, "0" * 64, [KEY])


def test_the_unsigned_operation_changes_nothing() -> None:
    data = transaction(7)
    body, signed = _raw(data, name="pay")
    swapped = body.replace(b'"event": "pay"', b'"event": "refund"')
    assert swapped != body
    # Kashier does not sign event: the same signature verifies either operation, and the
    # mapping does not read it.
    first = kashier.verify(body, signed, [KEY])
    second = kashier.verify(swapped, signed, [KEY])
    assert first == second
    assert kashier.map_event(first, "live") == kashier.map_event(second, "live")


@pytest.mark.parametrize(
    "name",
    ["pay", "authorize", "capture", "refund", "partial_refund", "void", "reject", "reversal", "x"],
)
def test_a_success_is_held_by_the_gate_whatever_the_operation(name: str) -> None:
    mapped = kashier.map_event(_event(transaction(8), name), "live")
    assert (mapped.outcome, mapped.reason, mapped.posting) == (
        "not_posted",
        "amount_unit_unconfirmed",
        None,
    )


@pytest.mark.parametrize(
    ("status", "outcome", "reason"),
    [
        ("PENDING", "not_posted", "pending"),
        ("FAILURE", "not_posted", "failed"),
        ("REFUNDED", "unmapped", "unsupported_state"),
        ("success", "unmapped", "unsupported_state"),
        ("", "unmapped", "unsupported_state"),
    ],
)
def test_only_a_success_reaches_the_gate(status: str, outcome: str, reason: str) -> None:
    mapped = kashier.map_event(_event(transaction(9, status=status)), "live")
    assert (mapped.outcome, mapped.reason, mapped.posting) == (outcome, reason, None)


@pytest.mark.parametrize(
    "field", ["amount", "currency", "kashierOrderId", "status", "transactionId"]
)
def test_a_relied_upon_field_must_be_signed(field: str) -> None:
    unsigned = transaction(10, signed=tuple(key for key in SIGNED if key != field))
    mapped = kashier.map_event(_event(unsigned), "live")
    assert (mapped.outcome, mapped.reason) == ("unmapped", "unsigned_field")
    # Listed in signatureKeys but absent from data is unsigned as well.
    absent = transaction(10)
    del absent[field]
    mapped = kashier.map_event(_event(absent), "live")
    assert (mapped.outcome, mapped.reason) == ("unmapped", "unsigned_field")


def test_a_test_mode_source_posts_nothing_and_says_no_more() -> None:
    for data in (
        transaction(11),
        transaction(11, status="FAILURE"),
        transaction(11, signed=("transactionId",)),
    ):
        mapped = kashier.map_event(_event(data), "test")
        assert (mapped.outcome, mapped.reason, mapped.posting) == ("test_mode", None, None)
    # Any mode but live is a test.
    assert kashier.map_event(_event(transaction(11)), "").outcome == "test_mode"


@pytest.mark.parametrize(
    ("currency", "amount", "reason"),
    [
        ("egp", 123.45, "unsupported_currency"),
        ("XYZ", 123.45, "unsupported_currency"),
        ("BHD", 123.45, "unsupported_currency"),
        ("EG", 123.45, "unsupported_currency"),
        ("EGP", 0, "invalid_amount"),
        ("EGP", "0.00", "invalid_amount"),
        ("EGP", "-1", "invalid_amount"),
        ("EGP", -1, "invalid_amount"),
        ("EGP", 1000.0, "amount_unit_unconfirmed"),
        ("EGP", "1e3", "invalid_amount"),
        ("EGP", "1.1234567", "invalid_amount"),
        ("EGP", "abc", "invalid_amount"),
        ("EGP", "1" * 19, "invalid_amount"),
        ("EGP", 123.45, "amount_unit_unconfirmed"),
        ("EGP", "123.45", "amount_unit_unconfirmed"),
        ("EGP", 12345, "amount_unit_unconfirmed"),
        ("USD", "1.5", "amount_unit_unconfirmed"),
        ("JPY", 100, "amount_unit_unconfirmed"),
    ],
)
def test_the_currency_and_the_amount_are_checked_before_the_gate(currency, amount, reason) -> None:
    mapped = kashier.map_event(_event(transaction(12, currency=currency, amount=amount)), "live")
    assert mapped.reason == reason and mapped.posting is None


def test_no_mapping_posts_an_amount() -> None:
    statuses = ("SUCCESS", "PENDING", "FAILURE", "OTHER")
    names = ("pay", "capture", "refund", "partial_refund", "void", "reversal")
    amounts = (123.45, "123.45", 12345, "0")
    for status, name, amount, mode in product(statuses, names, amounts, ("live", "test")):
        data = transaction(13, status=status, amount=amount)
        assert kashier.map_event(_event(data, name), mode).posting is None


def test_the_delivery_digest_follows_the_received_signature() -> None:
    body, signed = _raw(transaction(14))
    first = kashier.verify(body, signed, [KEY])
    assert first.delivery_digest == kashier.verify(body, signed.upper(), [KEY]).delivery_digest
    assert first.delivery_digest == hashlib.sha256(f"kashier:v1:{signed}".encode()).hexdigest()
    other = kashier.verify(*_raw(transaction(14, status="PENDING")), [KEY])
    assert other.delivery_digest != first.delivery_digest
    # The digest names no identifier and no amount of the event.
    assert all(value not in first.delivery_digest for value in ("TX-000000014", "123.45"))


@pytest.mark.parametrize(
    ("merchant", "valid"),
    [
        ("MID-12345-678", True),
        ("MID-1", True),
        ("MID-ab12-CD34-5", True),
        ("mid-12345-678", False),
        ("MID-", False),
        ("MID--1", False),
        ("MID-1-", False),
        ("12345", False),
        ("MID-1 2", False),
        ("MID-1_2", False),
    ],
)
def test_the_merchant_id_follows_the_documented_shape(merchant: str, valid: bool) -> None:
    assert (kashier.MERCHANT.fullmatch(merchant) is not None) is valid


@pytest.mark.parametrize(
    ("key", "valid"),
    [
        ("k" * 8, True),
        ("k" * 256, True),
        ("k" * 7, False),
        ("k" * 257, False),
        ("a key 0001", False),
    ],
)
def test_the_payment_api_key_is_printable_text(key: str, valid: bool) -> None:
    assert (kashier.PAYMENT_KEY.fullmatch(key) is not None) is valid
