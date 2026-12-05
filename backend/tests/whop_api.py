"""A fake Whop API and signer for the Whop payment tests (specification 021-A6.2).

It answers GET /api/v1/payments on the live or the sandbox host in the documented list shape: data
and page_info with has_next_page and end_cursor, for first, after and created_after, newest first.
It serves one Account API key, records every request, and can fail the next one. sign() writes the
Standard Webhooks headers as Whop does: webhook-id, webhook-timestamp and webhook-signature
"v1,<base64 HMAC-SHA256 of 'id.timestamp.body'>", with the ws_ secret's text as the key. Buyers,
memberships, products and metadata appear in the fixtures only so that the tests can show that
Connect never keeps them. It contacts nobody.
"""

import base64
import hashlib
import hmac
import json
import time
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from app.payments.stripe import Reply
from app.payments.whop import API_VERSION_DATE

KEY = "whop-synthetic-api-key-0001"
SANDBOX_KEY = "whop-synthetic-sandbox-key-0001"
SECRET = "ws_synthetic-signing-0001"
BUSINESS = "biz_SYNTHETIC1"
OTHER_BUSINESS = "biz_SYNTHETIC2"
HOSTS = {"live": "api.whop.com", "sandbox": "sandbox-api.whop.com"}
# Three days ago at import, so the payments fall inside every reconciliation window.
CREATED = datetime.now(UTC).replace(microsecond=0) - timedelta(days=3)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def money(amount: str, currency: str = "usd", decimals: int = 2) -> dict:
    return {
        "amount": amount,
        "currency": currency,
        "decimals": decimals,
        "display_decimals": decimals,
    }


def payment(number: int, total: str = "125.00", currency: str = "usd", **extra: Any) -> dict:
    decimals = 0 if currency in ("jpy", "krw") else 2
    return {
        "id": f"pay_{number:016d}",
        "object": "payment",
        "status": "paid",
        "substatus": "succeeded",
        "account_id": BUSINESS,
        "total": money(total, currency, decimals),
        "subtotal": money(total, currency, decimals),
        "created_at": iso(CREATED + timedelta(seconds=number)),
        "paid_at": iso(CREATED + timedelta(seconds=number + 5)),
        "user": {"id": "user_SYNTHETIC", "email": "buyer@example.test", "name": "Synthetic Buyer"},
        "membership": {"id": "mem_SYNTHETIC", "status": "active"},
        "product": {"id": "prod_SYNTHETIC", "title": "Synthetic course"},
        "metadata": {"order": "synthetic-1"},
        **extra,
    }


def refund(number: int, payment_number: int, amount: str = "25.00", **extra: Any) -> dict:
    return {
        "id": f"rf_{number:016d}",
        "object": "refund",
        "status": "succeeded",
        "amount": money(amount),
        "payment_id": f"pay_{payment_number:016d}",
        "created_at": iso(CREATED + timedelta(seconds=1000 + number)),
        **extra,
    }


def dispute(number: int, payment_number: int, status: str = "needs_response", **extra: Any) -> dict:
    return {
        "id": f"dspt_{number:016d}",
        "object": "dispute",
        "status": status,
        "amount": 125.0,
        "currency": "usd",
        "payment": {"id": f"pay_{payment_number:016d}"},
        "product_id": "prod_SYNTHETIC",
        "reason": "fraudulent",
        "created_at": iso(CREATED + timedelta(seconds=2000 + number)),
        **extra,
    }


def event(
    kind: str,
    item: Mapping[str, Any],
    number: int = 1,
    account: str = BUSINESS,
    field: str = "account_id",
    version: str = API_VERSION_DATE,
) -> dict:
    return {
        "id": f"evt_{kind.replace('.', '')}{number:010d}",
        "type": kind,
        "api_version": "v1",
        "api_version_date": version,
        "timestamp": iso(CREATED + timedelta(seconds=5000 + number)),
        field: account,
        "data": dict(item),
    }


# The Standard Webhooks headers of one delivery. A retry of the same body keeps its webhook-id,
# as Whop's does; extra entries (for example a second secret's signature) follow the first.
def sign(
    body: bytes,
    secret: str = SECRET,
    at: int | None = None,
    message: str | None = None,
    *extra: str,
) -> dict[str, str]:
    stamp = str(int(time.time()) if at is None else at)
    message_id = message or "msg_" + hashlib.sha256(body).hexdigest()[:24]
    signed = f"{message_id}.{stamp}.".encode() + body
    digest = base64.b64encode(hmac.new(secret.encode(), signed, hashlib.sha256).digest()).decode()
    return {
        "webhook-id": message_id,
        "webhook-timestamp": stamp,
        "webhook-signature": " ".join((f"v1,{digest}", *extra)),
    }


class FakeWhop:
    def __init__(self, key: str = KEY, environment: str = "live") -> None:
        self.key, self.host = key, HOSTS[environment]
        self.calls: list[tuple[str, str, Mapping[str, str]]] = []
        self.failures: list[int] = []
        self.payments: list[dict] = []
        self.endless = False

    def fail_next(self, status: int) -> None:
        self.failures.append(status)

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        self.calls.append((method, url, headers))
        if self.failures:
            return Reply(self.failures.pop(0), {"error": {"message": "synthetic failure"}})
        parts = urllib.parse.urlsplit(url)
        if parts.netloc != self.host or method != "GET":
            return Reply(404, {})
        if headers.get("Authorization") != f"Bearer {self.key}":
            return Reply(401, {"error": {"message": "unauthorized"}})
        # This fake serves the one dated version that Connect reads (D-135).
        if headers.get("Api-Version-Date") != API_VERSION_DATE:
            return Reply(400, {"error": {"message": "unsupported version"}})
        if parts.path.startswith("/api/v1/payments/"):
            payment_id = parts.path.rsplit("/", 1)[-1]
            found = next((item for item in self.payments if item["id"] == payment_id), None)
            return Reply(200, found) if found else Reply(404, {})
        if parts.path != "/api/v1/payments":
            return Reply(404, {})
        query = dict(urllib.parse.parse_qsl(parts.query))
        first = int(query.get("first", "20"))
        if self.endless:
            number = len(self.calls)
            return Reply(
                200,
                {
                    "data": [payment(9000 + number)],
                    "page_info": {"has_next_page": True, "end_cursor": f"cursor-{number}"},
                },
            )
        since = datetime.fromisoformat(query["created_after"])
        items = [
            item for item in self.payments if datetime.fromisoformat(item["created_at"]) >= since
        ]
        items.sort(key=lambda item: item["created_at"], reverse=True)
        start = int(query["after"].removeprefix("cursor-")) if "after" in query else 0
        page = items[start : start + first]
        more = start + first < len(items)
        return Reply(
            200,
            {
                "data": json.loads(json.dumps(page)),
                "page_info": {
                    "has_next_page": more,
                    "end_cursor": f"cursor-{start + first}" if page else None,
                },
            },
        )
