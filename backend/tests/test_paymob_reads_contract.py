"""The Paymob reader of specification 021-A6.4 (D-138 (3), D-143) against a synthetic API.

Fact sheet specs/021-growth-backlog/fact-sheet-021-a6-4-paymob-reads.md, sections 1 to 3: a new
token per lookup, one transaction by its ID or an order's last transaction read again by its ID,
a mismatch when the answer names another transaction or order, 404 as not found, a refused key
as ReadRefused and every other failure as ReadUnavailable. No case opens a network connection.
"""

import pytest
from paymob_callbacks import refund, sale
from paymob_reads_api import OTHER_READ_KEY, READ_KEY, TOKEN, FakePaymob

from app.payments import paymob_reads
from app.payments.paymob_reads import PaymobReader
from app.payments.stripe import ReadRefused, ReadUnavailable


def _reader(api: FakePaymob, key: str = READ_KEY) -> PaymobReader:
    return PaymobReader(key, transport=api)


def test_a_transaction_is_read_by_its_id_with_a_new_token() -> None:
    api = FakePaymob()
    paid = sale()
    api.add(paid)
    found = _reader(api).lookup(transaction_id=str(paid["id"]))
    assert found.found and not found.mismatch and found.transaction["id"] == paid["id"]
    assert api.paths() == ["/api/auth/tokens", f"/api/acceptance/transactions/{paid['id']}"]
    assert api.calls[0][2] == {"api_key": READ_KEY}
    # A second lookup asks for a new token: none is kept between lookups.
    _reader(api).lookup(transaction_id=str(paid["id"]))
    assert api.paths().count("/api/auth/tokens") == 2


def test_an_order_lookup_reads_the_last_transaction_again_by_its_id() -> None:
    api = FakePaymob()
    paid = sale()
    back = refund(paid["id"], 30_000)
    api.add(paid, back)
    order = str(paid["order"]["id"])
    found = _reader(api).lookup(order_id=order)
    # The inquiry's answer lacks is_refund and parent_transaction; the read by ID carries them.
    assert found.transaction["id"] == back["id"] and found.transaction["is_refund"] is True
    assert api.paths() == [
        "/api/auth/tokens",
        "/api/ecommerce/orders/transaction_inquiry",
        f"/api/acceptance/transactions/{back['id']}",
    ]
    assert api.calls[1][2] == {"auth_token": TOKEN, "order_id": order}


def test_nothing_found_is_not_an_error() -> None:
    api = FakePaymob()
    assert _reader(api).lookup(transaction_id="123") == paymob_reads.Lookup(False)
    assert _reader(api).lookup(order_id="456") == paymob_reads.Lookup(False)


def test_an_answer_for_another_transaction_or_order_is_a_mismatch() -> None:
    api = FakePaymob()
    paid, other = sale(), sale()
    api.add(paid)
    api.substitute = other
    found = _reader(api).lookup(transaction_id=str(paid["id"]))
    assert (found.found, found.mismatch, found.transaction) == (True, True, None)
    # An order inquiry that names another order maps nothing and reads nothing more.
    api.substitute = None
    api.inquiry = {"id": paid["id"], "order": {"id": other["order"]["id"]}}
    found = _reader(api).lookup(order_id=str(paid["order"]["id"]))
    assert found.mismatch and api.paths()[-1] == "/api/ecommerce/orders/transaction_inquiry"
    # The inquiry names the order, but the transaction read by ID belongs to another order.
    api.inquiry = {"id": other["id"], "order": {"id": paid["order"]["id"]}}
    api.add(other)
    found = _reader(api).lookup(order_id=str(paid["order"]["id"]))
    assert found.mismatch and found.transaction is None


@pytest.mark.parametrize("status", [400, 401, 403])
def test_a_refused_key_is_read_refused(status) -> None:
    api = FakePaymob()
    api.token_failure = (status, {"detail": "Incorrect credentials"})
    with pytest.raises(ReadRefused):
        _reader(api).lookup(transaction_id="1")
    with pytest.raises(ReadRefused):
        _reader(FakePaymob(), OTHER_READ_KEY).lookup(transaction_id="1")


@pytest.mark.parametrize(
    "failure",
    [(500, {}), (429, {}), (502, "gateway"), (200, {"token": 7}), (200, {"token": "a b"})],
)
def test_a_token_outage_is_unavailable(failure) -> None:
    api = FakePaymob()
    api.token_failure = failure
    with pytest.raises(ReadUnavailable):
        _reader(api).lookup(transaction_id="1")


@pytest.mark.parametrize("failure", [(500, {}), (429, {}), (200, ["list"]), (302, {})])
def test_a_read_outage_is_unavailable(failure) -> None:
    api = FakePaymob()
    api.add(sale())
    api.read_failure = failure
    with pytest.raises(ReadUnavailable):
        _reader(api).lookup(transaction_id="1")
    with pytest.raises(ReadUnavailable):
        _reader(api).lookup(order_id="1")


@pytest.mark.parametrize("status", [401, 403])
def test_a_read_refused_after_the_token_is_read_refused(status) -> None:
    api = FakePaymob()
    api.read_failure = (status, {})
    with pytest.raises(ReadRefused):
        _reader(api).lookup(transaction_id="1")


def test_an_inquiry_without_a_usable_transaction_id_is_unavailable() -> None:
    api = FakePaymob()
    paid = sale()
    api.inquiry = {"id": "x1", "order": {"id": paid["order"]["id"]}}
    with pytest.raises(ReadUnavailable):
        _reader(api).lookup(order_id=str(paid["order"]["id"]))


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"transaction_id": "1", "order_id": "2"},
        {"transaction_id": "0"},
        {"transaction_id": "012"},
        {"order_id": "1" * 20},
        {"order_id": "-5"},
        {"transaction_id": "1 "},
    ],
)
def test_exactly_one_valid_id_is_required(arguments) -> None:
    api = FakePaymob()
    with pytest.raises(ValueError):
        _reader(api).lookup(**arguments)
    assert api.calls == []


def test_the_key_and_the_token_never_appear_in_the_reader() -> None:
    reader = _reader(FakePaymob())
    assert READ_KEY not in repr(reader) and READ_KEY not in str(reader)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(7, "7"), ("19", "19"), (True, None), (0, None), ("07", None), (-1, None), (None, None)],
)
def test_identifiers(value, expected) -> None:
    assert paymob_reads.identifier(value) == expected


def test_the_api_key_shape() -> None:
    assert paymob_reads.API_KEY.fullmatch("k" * 16)
    assert not paymob_reads.API_KEY.fullmatch("k" * 15)
    assert not paymob_reads.API_KEY.fullmatch("k" * 2049)
    assert not paymob_reads.API_KEY.fullmatch("key with spaces!!")
