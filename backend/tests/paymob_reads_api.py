"""A synthetic Paymob-shaped read API for tests (specification 021-A6.4, D-143).

Answers the three documented requests of a lookup (fact sheet section 1): the token request
with the merchant's API key, one transaction by its ID, and the order inquiry, whose answer
names the order's last transaction without the flags a mapping needs. Every value is synthetic,
and nothing here opens a network connection or calls Paymob.
"""

import copy
import json
from collections.abc import Mapping
from typing import Any

from app.payments.paymob_reads import HOST
from app.payments.stripe import Reply

READ_KEY = "SYNTHETICPAYMOBREADKEY00000000000001"
OTHER_READ_KEY = "SYNTHETICPAYMOBREADKEY00000000000002"
TOKEN = "synthetic-paymob-auth-token-0001"


class FakePaymob:
    """One merchant's transactions, read through the documented requests."""

    def __init__(self, key: str = READ_KEY) -> None:
        self.key = key
        self.transactions: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, str, Mapping[str, Any] | None]] = []
        # An answer that replaces every read after a successful token request, or the token
        # request itself: (status, body).
        self.read_failure: tuple[int, object] | None = None
        self.token_failure: tuple[int, object] | None = None
        # A transaction answered in place of the one asked for (another business's copy).
        self.substitute: dict[str, Any] | None = None
        # An order inquiry answer in place of the documented one.
        self.inquiry: dict[str, Any] | None = None

    def add(self, *items: Mapping[str, Any]) -> None:
        for item in items:
            self.transactions[str(item["id"])] = copy.deepcopy(dict(item))

    def paths(self) -> list[str]:
        return [path for _, path, _ in self.calls]

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        assert url.startswith(HOST + "/api/"), url
        path = url.removeprefix(HOST)
        data = json.loads(body) if body else None
        self.calls.append((method, path, data))
        if path == "/api/auth/tokens":
            assert method == "POST" and "Authorization" not in headers
            if self.token_failure is not None:
                return Reply(*self.token_failure)
            if data.get("api_key") != self.key:
                return Reply(403, {"detail": "Incorrect credentials"})
            return Reply(201, {"token": TOKEN, "profile": {"id": 164_295}})
        assert headers.get("Authorization") == f"Bearer {TOKEN}", headers
        if self.read_failure is not None:
            return Reply(*self.read_failure)
        if method == "GET" and path.startswith("/api/acceptance/transactions/"):
            if self.substitute is not None:
                return Reply(200, copy.deepcopy(self.substitute))
            item = self.transactions.get(path.rsplit("/", 1)[1])
            if item is None:
                return Reply(404, {"detail": "Not found."})
            return Reply(200, copy.deepcopy(item))
        if method == "POST" and path == "/api/ecommerce/orders/transaction_inquiry":
            assert data["auth_token"] == TOKEN
            if self.inquiry is not None:
                return Reply(200, copy.deepcopy(self.inquiry))
            matches = [
                item
                for item in self.transactions.values()
                if str(item["order"]["id"]) == data["order_id"]
            ]
            if not matches:
                return Reply(404, {"detail": "Not found."})
            last = max(matches, key=lambda item: item["id"])
            # The documented answer: the last transaction without the flags of the D-070 rules.
            return Reply(
                200,
                {
                    "id": last["id"],
                    "amount_cents": last["amount_cents"],
                    "success": last["success"],
                    "pending": last["pending"],
                    "order": {"id": last["order"]["id"]},
                    "currency": last["currency"],
                    "created_at": last["created_at"],
                },
            )
        return Reply(404, {"detail": "Not found."})
