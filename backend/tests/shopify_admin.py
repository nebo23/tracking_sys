"""In-memory stand-in for Shopify's OAuth and GraphQL Admin endpoints (specification 021-B1.1).

It answers the live adapter's requests with the shapes of the fact sheet and records each
request, so the tests check URLs, headers and bodies without contacting Shopify. Only synthetic
stores, tokens and amounts are used.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from urllib.parse import parse_qs

from app.connectors.shopify import Reply

SHOP = "connect-test.myshopify.com"


@dataclass
class Request:
    method: str
    url: str
    headers: dict[str, str]
    body: bytes | None

    def form(self) -> dict[str, str]:
        return {key: values[0] for key, values in parse_qs((self.body or b"").decode()).items()}

    def graphql(self) -> dict[str, object]:
        return json.loads(self.body or b"{}")


@dataclass
class FakeShopify:
    replies: list[Callable[[Request], Reply]] = field(default_factory=list)
    requests: list[Request] = field(default_factory=list)

    def queue(self, *replies: Callable[[Request], Reply] | Reply) -> None:
        for item in replies:
            self.replies.append(item if callable(item) else (lambda _request, item=item: item))

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        request = Request(method, url, dict(headers), body)
        self.requests.append(request)
        if not self.replies:
            raise AssertionError(f"unexpected request {method} {url}")
        return self.replies.pop(0)(request)


def token_reply(access: str = "shpat_synthetic_access_1", refresh: str = "shprt_synthetic_1"):
    return Reply(
        200,
        {
            "access_token": access,
            "scope": "read_orders",
            "expires_in": 3600,
            "refresh_token": refresh,
            "refresh_token_expires_in": 7776000,
        },
    )


def shop_reply(shop: str = SHOP, development: bool = True) -> Reply:
    return Reply(
        200,
        {
            "data": {
                "shop": {
                    "id": "gid://shopify/Shop/1000000001",
                    "myshopifyDomain": shop,
                    "name": "Connect Test Store",
                    "currencyCode": "EGP",
                    "ianaTimezone": "Africa/Cairo",
                    "plan": {"partnerDevelopment": development},
                }
            }
        },
    )


def transaction(
    number: int,
    *,
    kind: str = "SALE",
    status: str = "SUCCESS",
    amount: str = "100.00",
    currency: str = "EGP",
    gateway: str = "shopify_payments",
    parent: int | None = None,
    manual: bool = False,
    test: bool = False,
) -> dict[str, object]:
    return {
        "id": f"gid://shopify/OrderTransaction/{number}",
        "kind": kind,
        "status": status,
        "test": test,
        "gateway": gateway,
        "manualPaymentGateway": manual,
        "processedAt": f"2026-11-20T10:{number % 60:02d}:00Z",
        "createdAt": f"2026-11-20T10:{number % 60:02d}:00Z",
        "amountSet": {"presentmentMoney": {"amount": amount, "currencyCode": currency}},
        "parentTransaction": {"id": f"gid://shopify/OrderTransaction/{parent}"} if parent else None,
    }


def order(number: int, transactions: list[dict[str, object]], test: bool = False):
    return {
        "id": f"gid://shopify/Order/{number}",
        "updatedAt": "2026-11-20T11:00:00Z",
        "test": test,
        "transactions": transactions,
    }


def orders_reply(nodes: list[dict[str, object]], *, more: bool = False) -> Reply:
    return Reply(
        200,
        {
            "data": {
                "shop": {"id": "gid://shopify/Shop/1000000001"},
                "orders": {
                    "pageInfo": {
                        "hasNextPage": more,
                        "endCursor": "eyJsYXN0IjoxfQ" if more else None,
                    },
                    "nodes": nodes,
                },
            },
            "extensions": {
                "cost": {
                    "requestedQueryCost": 811,
                    "actualQueryCost": 40,
                    "throttleStatus": {
                        "maximumAvailable": 2000.0,
                        "currentlyAvailable": 1960.0,
                        "restoreRate": 100.0,
                    },
                }
            },
        },
    )
