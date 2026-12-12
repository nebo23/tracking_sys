"""Paymob bounded reads (specification 021-A6.4, D-138 (3) and D-143).

Facts from Paymob's official transaction inquiry and authentication pages and the Postman
collection they link to, read on 2026-12-11 (specs/021-growth-backlog/fact-sheet-021-a6-4-
paymob-reads.md, section 1). One lookup asks for a new token with the merchant's API key
(POST /api/auth/tokens), then reads one transaction by its ID (GET /api/acceptance/transactions/
{id}), or asks the order inquiry (POST /api/ecommerce/orders/transaction_inquiry) for the order's
last transaction and reads that transaction by its ID. The order inquiry's documented answer
omits is_live, is_refund, is_void and parent_transaction, so only the answer by ID is ever
mapped. Read-only: nothing lists, refunds, voids or captures.

The token lives for one lookup in memory and is never stored, logged or returned. The answer
must name the transaction (and, for an order lookup, the order) that was asked for; otherwise
the lookup is a mismatch and nothing is mapped. A 404 is "not found"; 400, 401 and 403 from the
token request, and 401 and 403 from a read, are a refused key; any other answer, a timeout or an
unreadable body is an outage.
"""

import functools
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.payments.stripe import ReadRefused, ReadUnavailable, Reply, Transport, http_send

HOST = "https://accept.paymob.com"
TIMEOUT = 8.0
# The merchant's API key as the dashboard shows it; its documented shape is a string only.
API_KEY = re.compile(r"[!-~]{16,2048}")
# A Paymob transaction or order ID: a positive integer of at most 19 digits.
IDENTIFIER = re.compile(r"[1-9][0-9]{0,18}")
_TOKEN = re.compile(r"[!-~]{1,4096}")


@dataclass(frozen=True)
class Lookup:
    """The outcome of one read: the transaction answered by ID, nothing found, or a mismatch."""

    found: bool
    transaction: Mapping[str, Any] | None = None
    mismatch: bool = False


def identifier(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value > 0:
        value = str(value)
    return value if isinstance(value, str) and IDENTIFIER.fullmatch(value) else None


# The order ID of a transaction answer: order.id, or order itself when it is an ID.
def order_of(item: Mapping[str, Any]) -> str | None:
    order = item.get("order")
    if isinstance(order, Mapping):
        return identifier(order.get("id"))
    return identifier(order)


class PaymobReader:
    """Reads one transaction of the merchant whose API key it holds, read-only."""

    def __init__(
        self, api_key: str, *, transport: Transport | None = None, timeout: float = TIMEOUT
    ) -> None:
        self._key = api_key
        self._send: Transport = transport or functools.partial(http_send, timeout=timeout)

    def __repr__(self) -> str:
        return "PaymobReader()"

    def _token(self) -> str:
        body = json.dumps({"api_key": self._key}).encode()
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        reply = self._send("POST", f"{HOST}/api/auth/tokens", headers, body)
        if reply.status in (400, 401, 403):
            raise ReadRefused()
        token = reply.body.get("token") if isinstance(reply.body, dict) else None
        if reply.status not in (200, 201) or not isinstance(token, str):
            raise ReadUnavailable()
        if not _TOKEN.fullmatch(token):
            raise ReadUnavailable()
        return token

    @staticmethod
    def _object(reply: Reply) -> Mapping[str, Any] | None:
        if reply.status == 404:
            return None
        if reply.status in (401, 403):
            raise ReadRefused()
        if reply.status != 200 or not isinstance(reply.body, dict):
            raise ReadUnavailable()
        return reply.body

    def _by_id(self, token: str, transaction: str) -> Mapping[str, Any] | None:
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        url = f"{HOST}/api/acceptance/transactions/{transaction}"
        return self._object(self._send("GET", url, headers, None))

    # The page sends the token in the body and the collection as a Bearer header; both are sent
    # (fact sheet section 2) to the same host.
    def _inquiry(self, token: str, order: str) -> Mapping[str, Any] | None:
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        body = json.dumps({"auth_token": token, "order_id": order}).encode()
        url = f"{HOST}/api/ecommerce/orders/transaction_inquiry"
        return self._object(self._send("POST", url, headers, body))

    # Exactly one of transaction_id or order_id, each already matching IDENTIFIER.
    def lookup(self, *, transaction_id: str | None = None, order_id: str | None = None) -> Lookup:
        if (transaction_id is None) == (order_id is None):
            raise ValueError("Give a transaction ID or an order ID.")
        for value in (transaction_id, order_id):
            if value is not None and not IDENTIFIER.fullmatch(value):
                raise ValueError("A Paymob ID is 1 to 19 digits.")
        token = self._token()
        if order_id is not None:
            last = self._inquiry(token, order_id)
            if last is None:
                return Lookup(False)
            if order_of(last) != order_id:
                return Lookup(True, mismatch=True)
            transaction_id = identifier(last.get("id"))
            if transaction_id is None:
                raise ReadUnavailable()
        assert transaction_id is not None
        item = self._by_id(token, transaction_id)
        if item is None:
            return Lookup(False)
        if identifier(item.get("id")) != transaction_id:
            return Lookup(True, mismatch=True)
        if order_id is not None and order_of(item) != order_id:
            return Lookup(True, mismatch=True)
        return Lookup(True, item)
