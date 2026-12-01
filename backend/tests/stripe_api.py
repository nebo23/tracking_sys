"""A fake Stripe API and signer for the Stripe payment tests (specification 021-A6.1).

It answers GET /v1/charges, /v1/refunds and /v1/disputes in the documented list shape (data,
has_more; limit, starting_after and created[gte]) for one restricted key, records every request,
and can fail the next one. sign() writes Stripe-Signature as Stripe does: t and the hex
HMAC-SHA256 of "t.body". It contacts nobody.
"""

import hashlib
import hmac
import json
import time
import urllib.parse
from collections.abc import Mapping
from typing import Any

from app.payments.stripe import Reply

KEY = "rk_live_" + "K" * 16
TEST_KEY = "rk_test_" + "T" * 16
SECRET = "whsec_synthetic-signing-0001"
# Three days ago at import, so the objects fall inside every reconciliation window.
CREATED = int(time.time()) - 3 * 86400


def sign(body: bytes, secret: str = SECRET, at: int | None = None, *extra: str) -> str:
    stamp = str(int(time.time()) if at is None else at)
    digest = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return ",".join((f"t={stamp}", f"v1={digest}", *extra))


def charge(number: int, amount: int = 12500, currency: str = "egp", **extra: Any) -> dict:
    return {
        "id": f"ch_{number:024d}",
        "object": "charge",
        "amount": amount,
        "amount_captured": amount,
        "amount_refunded": 0,
        "captured": True,
        "paid": True,
        "status": "succeeded",
        "currency": currency,
        "created": CREATED + number,
        "livemode": True,
        "customer": "cus_SYNTHETIC",
        "billing_details": {"email": "buyer@example.test", "name": "Synthetic Buyer"},
        "metadata": {"order": "synthetic-1"},
        "description": "Synthetic order",
        **extra,
    }


def refund(number: int, charge_number: int, amount: int = 2500, **extra: Any) -> dict:
    return {
        "id": f"re_{number:024d}",
        "object": "refund",
        "amount": amount,
        "charge": f"ch_{charge_number:024d}",
        "currency": "egp",
        "status": "succeeded",
        "created": CREATED + 1000 + number,
        "metadata": {},
        **extra,
    }


def dispute(number: int, charge_number: int, status: str = "needs_response", **extra) -> dict:
    return {
        "id": f"du_{number:024d}",
        "object": "dispute",
        "amount": 12500,
        "charge": f"ch_{charge_number:024d}",
        "currency": "egp",
        "status": status,
        "created": CREATED + 2000 + number,
        "reason": "fraudulent",
        **extra,
    }


def event(kind: str, item: Mapping[str, Any], number: int = 1, livemode: bool = True) -> dict:
    return {
        "id": f"evt_{kind.replace('.', '')}{number:010d}",
        "object": "event",
        "type": kind,
        "api_version": "2026-11-18.endive",
        "created": CREATED + 5000 + number,
        "livemode": livemode,
        "data": {"object": dict(item)},
        "request": {"id": None, "idempotency_key": None},
    }


class FakeStripe:
    def __init__(self, key: str = KEY) -> None:
        self.key = key
        self.calls: list[tuple[str, str, Mapping[str, str]]] = []
        self.failures: list[int] = []
        self.objects: dict[str, list[dict]] = {"charges": [], "refunds": [], "disputes": []}
        self.endless = False

    def fail_next(self, status: int) -> None:
        self.failures.append(status)

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        self.calls.append((method, url, headers))
        if self.failures:
            return Reply(self.failures.pop(0), {"error": {"type": "api_error"}})
        parts = urllib.parse.urlsplit(url)
        if parts.netloc != "api.stripe.com" or method != "GET":
            return Reply(404, {})
        if headers.get("Authorization") != f"Bearer {self.key}":
            return Reply(401, {"error": {"type": "invalid_request_error"}})
        if headers.get("Stripe-Version") != "2026-11-18.endive":
            return Reply(400, {"error": {"type": "invalid_request_error"}})
        resource = parts.path.removeprefix("/v1/")
        query = dict(urllib.parse.parse_qsl(parts.query))
        limit = int(query.get("limit", "10"))
        since = int(query.get("created[gte]", "0"))
        items = [item for item in self.objects.get(resource, []) if item["created"] >= since]
        if self.endless:
            page = [
                {**charge(9000 + len(self.calls)), "id": f"ch_{len(self.calls):024d}"}
                for _ in range(1)
            ]
            return Reply(200, {"object": "list", "data": page, "has_more": True})
        after = query.get("starting_after")
        if after is not None:
            index = next(i for i, item in enumerate(items) if item["id"] == after)
            items = items[index + 1 :]
        page, more = items[:limit], len(items) > limit
        return Reply(
            200, {"object": "list", "data": json.loads(json.dumps(page)), "has_more": more}
        )
