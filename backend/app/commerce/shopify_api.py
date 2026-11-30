"""The Shopify contract of specification 021-B1.1 (D-118), without input or output.

Everything here follows the fact sheet (specs/021-growth-backlog/fact-sheet-021-b1-1-shopify.md,
Shopify's official pages read on 2026-11-29): the GraphQL Admin API 2026-10, the authorization
code grant with expiring offline tokens, the callback HMAC (hexadecimal HMAC-SHA256 of the
sorted query without hmac, keyed with the client secret), the webhook HMAC (base64 HMAC-SHA256
of the raw body), the order, transaction and shop fields Connect reads, and Shopify's error and
throttling answers mapped to the runtime's closed error kinds. The synthetic twin and the live
adapter both use it, so the twin exercises the same parsing as the live service.

Only allow-listed fields are read (SH-4): no customer, email, phone, name, address, note, custom
attribute, line item, receipt or payment detail is requested, and a compliance payload yields
only the store, the order IDs and the provider's reference.
"""

import base64
import hashlib
import hmac
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.connectors.contracts import (
    ErrorKind,
    ProviderError,
    ProviderRecord,
    WebhookDelivery,
    WebhookRejected,
)

API_VERSION = "2026-10"
ADAPTER_VERSION = "shopify-admin-graphql-2026-10"
# The documented store name pattern, anchored, after lowercasing (fact sheet section 1).
SHOP = re.compile(r"[a-z0-9][a-z0-9-]*\.myshopify\.com")
GID = re.compile(r"gid://shopify/([A-Za-z]+)/([1-9][0-9]{0,19})")
READ_ORDERS, READ_ALL_ORDERS = "read_orders", "read_all_orders"
# 60 days at connect and the default order window of read_orders; backfill up to 730 days
# with read_all_orders (SH-3, A2).
CONNECT_DAYS = 60
LIMITED_DAYS = 60
HISTORY_DAYS = 730
PAGE_ORDERS = 10
PAGE_TRANSACTIONS = 20
REREAD_TRANSACTIONS = 200
# Shopify caps pagination at 25,000 objects: a read re-anchors its window before that.
ANCHOR_LIMIT = 24_000
ACCESS_SECONDS = 3600
REFRESH_SECONDS = 90 * 86400
THROTTLE_DEFAULT = 2
MAX_BODY = 262_144
TOPIC_TRIGGERS = frozenset(
    {"orders/create", "orders/updated", "order_transactions/create", "refunds/create"}
)
TOPIC_UNINSTALLED = "app/uninstalled"
COMPLIANCE = {
    "customers/data_request": "customers_data_request",
    "customers/redact": "customers_redact",
    "shop/redact": "shop_redact",
}
KINDS = {
    "AUTHORIZATION": "authorization",
    "CAPTURE": "capture",
    "SALE": "sale",
    "VOID": "void",
    "REFUND": "refund",
    "CHANGE": "change",
    "EMV_AUTHORIZATION": "emv_authorization",
    "SUGGESTED_REFUND": "suggested_refund",
}
STATUSES = {
    "SUCCESS": "success",
    "PENDING": "pending",
    "AWAITING_RESPONSE": "awaiting_response",
    "UNKNOWN": "unknown",
    "FAILURE": "failure",
    "ERROR": "error",
}
CURSOR_VERSION = "v1"

TRANSACTION_FIELDS = (
    "id kind status test gateway manualPaymentGateway processedAt createdAt "
    "amountSet { presentmentMoney { amount currencyCode } } parentTransaction { id }"
)
ORDERS_QUERY = (
    "query ConnectOrders($first: Int!, $after: String, $query: String!) { "
    "shop { id } "
    "orders(first: $first, after: $after, sortKey: UPDATED_AT, query: $query) { "
    "pageInfo { hasNextPage endCursor } "
    f"nodes {{ id updatedAt test transactions(first: {PAGE_TRANSACTIONS}) "
    f"{{ {TRANSACTION_FIELDS} }} }} }} }}"
)
ORDER_QUERY = (
    "query ConnectOrder($id: ID!) { "
    f"order(id: $id) {{ id updatedAt test transactions(first: {REREAD_TRANSACTIONS}) "
    f"{{ {TRANSACTION_FIELDS} }} }} }}"
)
SHOP_QUERY = (
    "query ConnectShop { shop { id myshopifyDomain name currencyCode ianaTimezone "
    "plan { partnerDevelopment } } }"
)
UNINSTALL_MUTATION = (
    "mutation ConnectUninstall { appUninstall { app { id } userErrors { message } } }"
)


def scopes(all_orders: bool) -> tuple[str, ...]:
    return (READ_ORDERS, READ_ALL_ORDERS) if all_orders else (READ_ORDERS,)


def valid_shop(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 128 and SHOP.fullmatch(value) is not None


def gid(kind: str, value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    text = str(value)
    if not text.isascii() or not text.isdigit() or text.startswith("0") or len(text) > 20:
        return None
    return f"gid://shopify/{kind}/{text}"


def numeric(reference: str | None, kind: str) -> str | None:
    match = GID.fullmatch(reference) if isinstance(reference, str) else None
    return match.group(2) if match is not None and match.group(1) == kind else None


def instant(value: object) -> datetime | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else None


def iso(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- callback and webhook signatures ---------------------------------------------------------


class CallbackRejected(Exception):
    """A callback whose query is not Shopify's signed answer for the expected store."""


def callback_digest(items: Iterable[tuple[str, str]], secret: str) -> str:
    pairs = sorted((key, value) for key, value in items if key != "hmac")
    message = "&".join(f"{key}={value}" for key, value in pairs)
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


# Verify the redirect query (fact sheet section 1): exactly one value per key, a hexadecimal
# HMAC under one of the client secrets, and a shop equal to the store the connect named.
def verify_callback(items: Sequence[tuple[str, str]], secrets: Sequence[str], shop: str) -> None:
    keys = [key for key, _ in items]
    if len(keys) != len(set(keys)) or len(items) > 16:
        raise CallbackRejected()
    values = dict(items)
    received = values.get("hmac", "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", received) or values.get("shop") != shop:
        raise CallbackRejected()
    if not valid_shop(shop):
        raise CallbackRejected()
    if not any(
        hmac.compare_digest(callback_digest(items, secret), received.lower()) for secret in secrets
    ):
        raise CallbackRejected()


def webhook_digest(body: bytes, secret: str) -> str:
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


def _header(headers: Mapping[str, str], name: str) -> str | None:
    value = headers.get(name)
    if value is None:
        value = headers.get(name.lower())
    return value if isinstance(value, str) else None


# Verify a delivery (fact sheet section 3) over the exact raw bytes before reading them: the
# base64 HMAC under one of the client secrets, then the topic, the store and the webhook ID.
# Order, transaction and refund topics are notifications only; app/uninstalled and the
# compliance topics carry the store and, for compliance, the order IDs and the reference.
def verify_webhook(
    headers: Mapping[str, str], body: bytes, secrets: Sequence[str]
) -> WebhookDelivery:
    received = _header(headers, "X-Shopify-Hmac-Sha256")
    if not received or len(body) > MAX_BODY:
        raise WebhookRejected("signature_invalid")
    try:
        decoded = base64.b64decode(received, validate=True)
    except ValueError:
        raise WebhookRejected("signature_invalid") from None
    if len(decoded) != 32 or not any(
        hmac.compare_digest(hmac.new(secret.encode(), body, hashlib.sha256).digest(), decoded)
        for secret in secrets
    ):
        raise WebhookRejected("signature_invalid")
    topic = _header(headers, "X-Shopify-Topic")
    shop = (_header(headers, "X-Shopify-Shop-Domain") or "").lower()
    webhook_id = _header(headers, "X-Shopify-Webhook-Id")
    if (
        not topic
        or len(topic) > 64
        or not valid_shop(shop)
        or not webhook_id
        or not 1 <= len(webhook_id) <= 128
        or not webhook_id.isprintable()
    ):
        raise WebhookRejected("invalid_delivery")
    orders: tuple[str, ...] = ()
    reference: str | None = None
    if topic in COMPLIANCE:
        try:
            data = json.loads(body)
        except ValueError:
            raise WebhookRejected("invalid_delivery") from None
        if not isinstance(data, dict) or str(data.get("shop_domain", "")).lower() != shop:
            raise WebhookRejected("invalid_delivery")
        listed = data.get(
            "orders_requested" if topic == "customers/data_request" else "orders_to_redact", []
        )
        if topic != "shop/redact":
            if not isinstance(listed, list) or len(listed) > 20_000:
                raise WebhookRejected("invalid_delivery")
            built = [gid("Order", item) for item in listed]
            if any(item is None for item in built):
                raise WebhookRejected("invalid_delivery")
            orders = tuple(dict.fromkeys(item for item in built if item is not None))
        if topic == "customers/data_request":
            request = data.get("data_request")
            identifier = request.get("id") if isinstance(request, dict) else None
            reference = gid("DataRequest", identifier)
            if reference is None:
                raise WebhookRejected("invalid_delivery")
    return WebhookDelivery(
        event_id=webhook_id,
        external_account_id=shop,
        topic=topic,
        orders=orders,
        reference=reference,
    )


# --- read positions ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Position:
    since: datetime
    until: datetime
    anchor: datetime
    count: int
    after: str | None


def encode_position(position: Position) -> str:
    return "|".join(
        (
            CURSOR_VERSION,
            iso(position.since),
            iso(position.until),
            iso(position.anchor),
            str(position.count),
            position.after or "-",
        )
    )


def decode_position(cursor: str) -> Position:
    parts = cursor.split("|")
    if len(parts) != 6 or parts[0] != CURSOR_VERSION or len(cursor) > 512:
        raise ProviderError(ErrorKind.PERMANENT, "invalid_cursor")
    since, until, anchor = (instant(item) for item in parts[1:4])
    count, after = parts[4], parts[5]
    if (
        since is None
        or until is None
        or anchor is None
        or not (count.isascii() and count.isdigit())
        or not since <= anchor <= until
        or not after
        or not after.isprintable()
    ):
        raise ProviderError(ErrorKind.PERMANENT, "invalid_cursor")
    return Position(since, until, anchor, int(count), None if after == "-" else after)


# The first position of a read: the run's window, or the 60 days before now at connect.
def first_position(since: datetime | None, until: datetime | None, now: datetime) -> Position:
    end = min(until, now) if until is not None else now
    start = since if since is not None else now - timedelta(days=CONNECT_DAYS)
    start = min(start, end)
    return Position(start.astimezone(UTC), end.astimezone(UTC), start.astimezone(UTC), 0, None)


def search(position: Position) -> str:
    return f"updated_at:>='{iso(position.anchor)}' AND updated_at:<'{iso(position.until)}'"


def orders_variables(position: Position) -> dict[str, object]:
    return {"first": PAGE_ORDERS, "after": position.after, "query": search(position)}


# --- answers ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class StoreTransaction:
    ref: str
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


@dataclass(frozen=True)
class OrderRead:
    ref: str
    updated_at: datetime
    transactions: tuple[StoreTransaction, ...]
    truncated: bool


@dataclass(frozen=True)
class OrdersPage:
    shop_id: str
    orders: tuple[OrderRead, ...]
    has_next: bool
    end_cursor: str | None
    throttle: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class ShopInfo:
    shop_id: str
    domain: str
    name: str
    currency: str
    zone: str
    development: bool


def _invalid() -> ProviderError:
    return ProviderError(ErrorKind.PERMANENT, "invalid_answer")


# Map a GraphQL answer's errors (fact sheet section 4): THROTTLED waits until the bucket has
# refilled for the requested cost; ACCESS_DENIED is a missing scope; INTERNAL_SERVER_ERROR is
# retryable; anything else is permanent. Returns None when there is no error.
def graphql_error(payload: Mapping[str, object]) -> ProviderError | None:
    errors = payload.get("errors")
    if not errors:
        return None
    codes = set()
    if isinstance(errors, list):
        for item in errors:
            extensions = item.get("extensions") if isinstance(item, dict) else None
            if isinstance(extensions, dict) and isinstance(extensions.get("code"), str):
                codes.add(extensions["code"])
    if "THROTTLED" in codes:
        return ProviderError(ErrorKind.RATE_LIMITED, "throttled", retry_after=_wait(payload))
    if "ACCESS_DENIED" in codes:
        return ProviderError(ErrorKind.FORBIDDEN, "access_denied")
    if "INTERNAL_SERVER_ERROR" in codes:
        return ProviderError(ErrorKind.RETRYABLE, "internal_error")
    return ProviderError(ErrorKind.PERMANENT, "graphql_error")


def _cost(payload: Mapping[str, object]) -> Mapping[str, object]:
    extensions = payload.get("extensions")
    cost = extensions.get("cost") if isinstance(extensions, dict) else None
    return cost if isinstance(cost, dict) else {}


def _wait(payload: Mapping[str, object]) -> int:
    cost = _cost(payload)
    status = cost.get("throttleStatus")
    requested = cost.get("requestedQueryCost")
    if isinstance(status, dict) and isinstance(requested, (int, float)):
        available, restore = status.get("currentlyAvailable"), status.get("restoreRate")
        if (
            isinstance(available, (int, float))
            and isinstance(restore, (int, float))
            and restore > 0
        ):
            return max(1, min(3600, math.ceil((requested - available) / restore)))
    return THROTTLE_DEFAULT


# Map an HTTP status of the Admin API (fact sheet section 4) to a closed error, or None for 200.
def http_error(status: int, retry_after: str | None = None) -> ProviderError | None:
    if status == 200:
        return None
    if status == 401:
        return ProviderError(ErrorKind.UNAUTHORIZED, "unauthorized")
    if status in (402, 423):
        return ProviderError(ErrorKind.RETRYABLE, "store_unavailable")
    if status == 403:
        return ProviderError(ErrorKind.FORBIDDEN, "forbidden")
    if status == 429:
        wait = int(retry_after) if retry_after and retry_after.isdigit() else THROTTLE_DEFAULT
        return ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", retry_after=min(wait, 3600))
    if status >= 500:
        return ProviderError(ErrorKind.RETRYABLE, "unavailable")
    return ProviderError(ErrorKind.PERMANENT, f"http_{status}" if 400 <= status < 500 else "http")


def _text(value: object, limit: int) -> str | None:
    return value if isinstance(value, str) and 1 <= len(value) <= limit else None


def _transaction(node: object, order: str, updated: datetime, test: bool) -> StoreTransaction:
    if not isinstance(node, dict):
        raise _invalid()
    ref = _text(node.get("id"), 64)
    processed = instant(node.get("processedAt")) or instant(node.get("createdAt"))
    gateway = _text(node.get("gateway"), 64) or "unknown"
    if ref is None or GID.fullmatch(ref) is None or processed is None:
        raise _invalid()
    amount_set = node.get("amountSet")
    money = amount_set.get("presentmentMoney") if isinstance(amount_set, dict) else None
    amount = _text(money.get("amount"), 40) if isinstance(money, dict) else None
    currency = _text(money.get("currencyCode"), 8) if isinstance(money, dict) else None
    parent = node.get("parentTransaction")
    parent_ref = _text(parent.get("id"), 64) if isinstance(parent, dict) else None
    if parent_ref is not None and GID.fullmatch(parent_ref) is None:
        raise _invalid()
    return StoreTransaction(
        ref=ref,
        order_ref=order,
        order_updated_at=updated,
        order_test=test,
        kind=KINDS.get(str(node.get("kind")), "other"),
        status=STATUSES.get(str(node.get("status")), "other"),
        test=node.get("test") is True,
        gateway=gateway,
        manual=node.get("manualPaymentGateway") is True,
        amount=amount,
        currency=currency,
        parent_ref=parent_ref,
        processed_at=processed,
    )


def _order(node: object, limit: int) -> OrderRead:
    if not isinstance(node, dict):
        raise _invalid()
    ref = _text(node.get("id"), 64)
    updated = instant(node.get("updatedAt"))
    if ref is None or GID.fullmatch(ref) is None or updated is None:
        raise _invalid()
    items = node.get("transactions")
    if not isinstance(items, list):
        raise _invalid()
    test = node.get("test") is True
    transactions = tuple(_transaction(item, ref, updated, test) for item in items)
    return OrderRead(ref, updated, transactions, truncated=len(transactions) >= limit)


def parse_orders(payload: Mapping[str, object]) -> OrdersPage:
    error = graphql_error(payload)
    if error is not None:
        raise error
    data = payload.get("data")
    if not isinstance(data, dict):
        raise _invalid()
    shop, orders = data.get("shop"), data.get("orders")
    shop_id = numeric(shop.get("id"), "Shop") if isinstance(shop, dict) else None
    if shop_id is None or not isinstance(orders, dict):
        raise _invalid()
    info, nodes = orders.get("pageInfo"), orders.get("nodes")
    if not isinstance(info, dict) or not isinstance(nodes, list) or len(nodes) > PAGE_ORDERS:
        raise _invalid()
    has_next = info.get("hasNextPage") is True
    end = _text(info.get("endCursor"), 400)
    if has_next and end is None:
        raise _invalid()
    status = _cost(payload).get("throttleStatus")
    throttle = (
        {
            key: float(value)
            for key, value in status.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        }
        if isinstance(status, dict)
        else {}
    )
    return OrdersPage(
        shop_id,
        tuple(_order(node, PAGE_TRANSACTIONS) for node in nodes),
        has_next,
        end,
        throttle,
    )


def parse_order(payload: Mapping[str, object]) -> OrderRead | None:
    error = graphql_error(payload)
    if error is not None:
        raise error
    data = payload.get("data")
    if not isinstance(data, dict):
        raise _invalid()
    node = data.get("order")
    return None if node is None else _order(node, REREAD_TRANSACTIONS)


def parse_shop(payload: Mapping[str, object]) -> ShopInfo:
    error = graphql_error(payload)
    if error is not None:
        raise error
    data = payload.get("data")
    shop = data.get("shop") if isinstance(data, dict) else None
    if not isinstance(shop, dict):
        raise _invalid()
    shop_id = numeric(shop.get("id"), "Shop")
    domain = str(shop.get("myshopifyDomain", "")).lower()
    name = _text(shop.get("name"), 200)
    currency = _text(shop.get("currencyCode"), 8)
    zone = _text(shop.get("ianaTimezone"), 64)
    plan = shop.get("plan")
    if shop_id is None or not valid_shop(domain) or not name or not currency or not zone:
        raise _invalid()
    development = isinstance(plan, dict) and plan.get("partnerDevelopment") is True
    return ShopInfo(shop_id, domain, name, currency, zone, development)


def uninstall_error(payload: Mapping[str, object]) -> ProviderError | None:
    error = graphql_error(payload)
    if error is not None:
        return error
    data = payload.get("data")
    result = data.get("appUninstall") if isinstance(data, dict) else None
    if not isinstance(result, dict) or result.get("userErrors"):
        return ProviderError(ErrorKind.PERMANENT, "uninstall_refused")
    return None


# One transaction as the record the runtime hands to the commerce storage: the transaction ID
# is the object ID, the order's update time the observation time, and only allow-listed fields
# travel as attributes.
def record(transaction: StoreTransaction, shop_id: str, truncated: bool) -> ProviderRecord:
    return ProviderRecord(
        provider_object_id=transaction.ref,
        observed_at=transaction.order_updated_at,
        attributes={
            "shop_id": shop_id,
            "order": transaction.order_ref,
            "order_test": transaction.order_test,
            "kind": transaction.kind,
            "status": transaction.status,
            "test": transaction.test,
            "gateway": transaction.gateway,
            "manual": transaction.manual,
            "amount": transaction.amount,
            "currency": transaction.currency,
            "parent": transaction.parent_ref,
            "processed_at": iso(transaction.processed_at),
            "truncated": truncated,
        },
    )


# The token answer of the exchange and the refresh (fact sheet section 1), checked for shape.
@dataclass(frozen=True, repr=False)
class TokenAnswer:
    access_token: str
    refresh_token: str | None
    expires_in: int | None
    refresh_expires_in: int | None
    scopes: tuple[str, ...]


def parse_token(payload: Mapping[str, object]) -> TokenAnswer:
    access = payload.get("access_token")
    refresh = payload.get("refresh_token")
    scope = payload.get("scope")
    expires = payload.get("expires_in")
    refresh_expires = payload.get("refresh_token_expires_in")
    if (
        not isinstance(access, str)
        or not 8 <= len(access) <= 512
        or not isinstance(scope, str)
        or (refresh is not None and (not isinstance(refresh, str) or not 8 <= len(refresh) <= 512))
        or (expires is not None and (isinstance(expires, bool) or not isinstance(expires, int)))
        or (
            refresh_expires is not None
            and (isinstance(refresh_expires, bool) or not isinstance(refresh_expires, int))
        )
    ):
        raise _invalid()
    return TokenAnswer(
        access,
        refresh,
        expires,
        refresh_expires,
        tuple(item.strip() for item in scope.split(",") if item.strip()),
    )
