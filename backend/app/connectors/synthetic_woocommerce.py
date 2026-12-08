"""WooCommerce-shaped synthetic store provider for local development and tests (021-B1.2).

It reproduces the shapes that WooCommerce's official documentation and code describe (fact
sheet specs/021-growth-backlog/fact-sheet-021-b1-2-woocommerce.md, read 2026-12-06 and
2026-12-08), never a live store:

- Authorization through /wc-auth/v1/authorize (here under the reserved .invalid domain): the
  stand-in approval page creates a read key and returns the body the store posts to Connect's
  key route and the address the browser returns to (success and user_id); a refusal returns
  success=0 and no key. The key is the credential of every read (HTTP Basic); WooCommerce has no
  refresh, and with the read scope Connect cannot delete its key, so revocation is unsupported.
  The store's owner revokes the key in WooCommerce, a test control here.
- Orders and refunds: answers are built in the wc/v3 shapes, with fields Connect never keeps
  (customer, addresses, line items, metadata), and read by app.commerce.woocommerce_api
  .read_page, the reader of the live adapter. The list honours status (any excludes the trash),
  modified_after and modified_before (strict, whole seconds), orderby modified (then ID), order,
  offset and per_page; the behavior "filters" = "ignored" stands in for a store that ignores
  the date filters.
- Errors: a script of read outcomes as for the 009 provider.

State lives in its own SQLite file, shared by the API and the worker, through the storage of
the 009 synthetic provider. Behaviors and the define methods are test controls.
"""

import base64
import json
import secrets
import sqlite3
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlencode, urlsplit

from app.commerce import woocommerce_api as api
from app.connectors.contracts import (
    AccountSnapshot,
    Capability,
    ErrorKind,
    ProviderError,
    ProviderPage,
    QuotaBucket,
    RevocationOutcome,
    SignedRequest,
    StreamSpec,
    TokenGrant,
    WebhookDelivery,
    WebhookRejected,
)
from app.connectors.synthetic import FETCH_OUTCOMES, SyntheticProvider, _digest, _now

BUCKET = QuotaBucket("woocommerce_rest", "page", daily_quota=1_000_000, connection_daily=2_000)
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS stores (key TEXT PRIMARY KEY, name TEXT)",
    "CREATE TABLE IF NOT EXISTS store_keys (digest TEXT PRIMARY KEY, store TEXT, "
    "permissions TEXT, revoked INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS orders (store TEXT, id INTEGER, status TEXT, currency TEXT, "
    "total TEXT, gateway TEXT, paid_at TEXT, created_at TEXT, modified_at TEXT, "
    "trashed INTEGER DEFAULT 0, PRIMARY KEY (store, id))",
    "CREATE TABLE IF NOT EXISTS refunds (store TEXT, id INTEGER, order_id INTEGER, amount TEXT, "
    "created_at TEXT, PRIMARY KEY (store, id))",
    "CREATE TABLE IF NOT EXISTS rest_reads (seq INTEGER PRIMARY KEY, resource TEXT, query TEXT)",
)
BEHAVIORS = {
    "exchange": {"ok", "retryable"},
    "fetch": FETCH_OUTCOMES,
    "describe": {"ok", "retryable", "forbidden"},
    "filters": {"ok", "ignored"},
}
ERRORS = {
    "unauthorized": 401,
    "forbidden": 403,
    "retryable": 503,
    "permanent": 400,
}


def capability(provider: str, version: str) -> Capability:
    return Capability(
        provider=provider,
        version=version,
        pkce=None,
        refresh=False,
        revocation_scope="unsupported",
        scopes=(api.SCOPE,),
        stream="orders",
        cost_unit="page",
        daily_quota=None,
        freshness_hours=2,
        webhooks=False,
        streams=(
            StreamSpec(
                "orders",
                interval_hours=1,
                history_days=api.HISTORY_DAYS,
                overlap_days=1,
                cost={BUCKET.name: 1},
                storage="commerce",
            ),
        ),
        require_all_scopes=True,
        buckets=(BUCKET,),
        named_account="store_url",
        exclusive_account=True,
        key_delivery=True,
    )


# The stand-in address of a store, under the reserved .invalid domain like every stand-in.
def authorize_base(key: str) -> str:
    return f"https://synthetic-woocommerce.invalid/{key}"


# What the stand-in approval page produced: the key body the store posts to callback_url (none
# after a refusal) and the address the browser returns to.
@dataclass(frozen=True, repr=False)
class Approval:
    callback_url: str
    body: bytes | None
    return_url: str

    def __repr__(self) -> str:
        return "Approval()"


def _iso(value: datetime) -> str:
    return api.iso(value)


class SyntheticWooCommerceProvider(SyntheticProvider):
    def __init__(self, path) -> None:
        super().__init__(path)
        self.capability = capability("synthetic_woocommerce", "synthetic-woocommerce-1")
        with self._transaction() as connection:
            for statement in SCHEMA:
                connection.execute(statement)

    def __repr__(self) -> str:
        return "SyntheticWooCommerceProvider()"

    def _clock(self, connection: sqlite3.Connection) -> datetime:
        row = connection.execute("SELECT value FROM behaviors WHERE name = 'clock'").fetchone()
        return datetime.fromisoformat(row[0]) if row else _now()

    # Test control: "clock" (an ISO instant for "now"), "fetch_script" (as for the 009
    # provider) or a mode of BEHAVIORS.
    def set_behavior(self, name: str, value: str) -> None:
        if name == "clock":
            if datetime.fromisoformat(value).tzinfo is None:
                raise ValueError("The synthetic clock needs a time zone.")
        elif name == "fetch_script":
            for item in filter(None, value.split(",")):
                outcome, _, seconds = item.partition(":")
                if outcome not in FETCH_OUTCOMES or (seconds and not seconds.isdigit()):
                    raise ValueError("Unknown synthetic read outcome.")
        elif value not in BEHAVIORS.get(name, set()):
            raise ValueError("Unknown synthetic behavior.")
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO behaviors (name, value) VALUES (?, ?) "
                "ON CONFLICT (name) DO UPDATE SET value = excluded.value",
                (name, value),
            )

    # --- test controls ----------------------------------------------------------------------

    @staticmethod
    def _key(address: str) -> str:
        normalized = api.normalize_address(address)
        if normalized is None:
            raise ValueError("Invalid synthetic store address.")
        return api.store_key(normalized)

    def define_store(self, address: str, *, name: str = "Synthetic Woo Store") -> str:
        key = self._key(address)
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO stores (key, name) VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET name = excluded.name",
                (key, name),
            )
        return api.address_of(key)

    def add_order(
        self,
        address: str,
        order_id: int,
        *,
        status: str,
        total: str | None,
        modified_at: datetime,
        gateway: str | None = "stripe",
        currency: str | None = "EGP",
        paid_at: datetime | None = None,
        created_at: datetime | None = None,
    ) -> str:
        key = self._key(address)
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO orders (store, id, status, currency, total, gateway, paid_at, "
                "created_at, modified_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (store, id) DO UPDATE SET status = excluded.status, "
                "currency = excluded.currency, total = excluded.total, "
                "gateway = excluded.gateway, paid_at = excluded.paid_at, "
                "modified_at = excluded.modified_at",
                (
                    key,
                    order_id,
                    status,
                    currency,
                    total,
                    gateway,
                    _iso(paid_at) if paid_at is not None else None,
                    _iso(created_at or modified_at),
                    _iso(modified_at),
                ),
            )
        return api.order_ref(order_id)

    # Change an order as the store would (a status, a payment time) and move its modified time.
    def update_order(self, address: str, order_id: int, *, modified_at: datetime, **changes):
        key = self._key(address)
        allowed = {"status", "total", "gateway", "currency", "paid_at"}
        if not set(changes) <= allowed:
            raise ValueError("Unknown synthetic order field.")
        values = {
            name: (_iso(value) if isinstance(value, datetime) else value)
            for name, value in changes.items()
        }
        values["modified_at"] = _iso(modified_at)
        with self._transaction() as connection:
            connection.execute(
                "UPDATE orders SET "
                + ", ".join(f"{name} = ?" for name in values)
                + " WHERE store = ? AND id = ?",
                (*values.values(), key, order_id),
            )

    # A refund created in the store: it also moves its order's modified time.
    def add_refund(
        self,
        address: str,
        order_id: int,
        refund_id: int,
        *,
        amount: str,
        created_at: datetime,
        modified_at: datetime | None = None,
    ) -> str:
        key = self._key(address)
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO refunds (store, id, order_id, amount, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (key, refund_id, order_id, amount, _iso(created_at)),
            )
            connection.execute(
                "UPDATE orders SET modified_at = ? WHERE store = ? AND id = ?",
                (_iso(modified_at or created_at), key, order_id),
            )
        return api.refund_ref(refund_id)

    # A refund deleted in the store: its order's modified time moves.
    def delete_refund(self, address: str, refund_id: int, *, modified_at: datetime) -> None:
        key = self._key(address)
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT order_id FROM refunds WHERE store = ? AND id = ?", (key, refund_id)
            ).fetchone()
            connection.execute("DELETE FROM refunds WHERE store = ? AND id = ?", (key, refund_id))
            if row is not None:
                connection.execute(
                    "UPDATE orders SET modified_at = ? WHERE store = ? AND id = ?",
                    (_iso(modified_at), key, row[0]),
                )

    # An order sent to the trash, or restored from it; modified_at None keeps its modified time.
    def trash_order(
        self,
        address: str,
        order_id: int,
        *,
        trashed: bool = True,
        modified_at: datetime | None = None,
    ) -> None:
        key = self._key(address)
        with self._transaction() as connection:
            connection.execute(
                "UPDATE orders SET trashed = ?, modified_at = COALESCE(?, modified_at) "
                "WHERE store = ? AND id = ?",
                (
                    int(trashed),
                    _iso(modified_at) if modified_at is not None else None,
                    key,
                    order_id,
                ),
            )

    # The store's owner revokes every key Connect received (WooCommerce, Settings, Advanced,
    # REST API).
    def revoke_keys(self, address: str) -> None:
        with self._transaction() as connection:
            connection.execute(
                "UPDATE store_keys SET revoked = 1 WHERE store = ?", (self._key(address),)
            )

    def live_keys(self, address: str) -> int:
        with self._transaction() as connection:
            return connection.execute(
                "SELECT count(*) FROM store_keys WHERE store = ? AND revoked = 0",
                (self._key(address),),
            ).fetchone()[0]

    # Test inspection: the resource and query of every REST read in order.
    def rest_reads(self) -> list[tuple[str, dict[str, str]]]:
        with self._transaction() as connection:
            rows = connection.execute(
                "SELECT resource, query FROM rest_reads ORDER BY seq"
            ).fetchall()
        return [(row[0], json.loads(row[1])) for row in rows]

    # Test control: the headers WooCommerce sends with a delivery of this body.
    @staticmethod
    def webhook_headers(topic: str, body: bytes, secret: str, address: str) -> dict[str, str]:
        return {
            "X-WC-Webhook-Topic": topic,
            "X-WC-Webhook-Resource": topic.split(".", 1)[0],
            "X-WC-Webhook-Event": topic.split(".", 1)[1],
            "X-WC-Webhook-Signature": api.signature(body, secret),
            "X-WC-Webhook-ID": "17",
            "X-WC-Webhook-Delivery-ID": secrets.token_hex(16),
            "X-WC-Webhook-Source": address.rstrip("/") + "/",
        }

    # --- authorization ----------------------------------------------------------------------

    def authorization_url(
        self,
        *,
        state: str,
        code_challenge: str | None,
        redirect_uri: str,
        scopes: tuple[str, ...],
        account: str | None = None,
    ) -> str:
        if account is None or api.normalize_address(account) != account:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_store")
        return api.authorize_url(
            authorize_base(api.store_key(account)),
            state=state,
            return_url=redirect_uri,
            callback_url=api.origin_of(redirect_uri) + api.KEYS_PATH,
        )

    # Stand-in for WooCommerce's approval page: the store's owner approves (a read key is
    # created) or refuses. permissions stands in for a store that grants another scope.
    def approve(
        self, authorization_url: str, *, approved: bool = True, permissions: str = api.SCOPE
    ) -> Approval:
        parts = urlsplit(authorization_url)
        base = authorize_base("")
        location = f"{parts.scheme}://{parts.netloc}{parts.path}"
        if not location.startswith(base) or not location.endswith(api.AUTHORIZE_PATH):
            raise ValueError("Not a synthetic WooCommerce authorization URL.")
        key = location[len(base) : -len(api.AUTHORIZE_PATH)]
        query = {name: values[0] for name, values in parse_qs(parts.query).items()}
        if query.get("scope") != api.SCOPE or query.get("app_name") != api.APP_NAME:
            raise ValueError("The synthetic WooCommerce store expects a read request.")
        state, return_url = query["user_id"], query["return_url"]
        separator = "&" if "?" in return_url else "?"
        if not approved:
            back = f"{return_url}{separator}{urlencode({'success': 0, 'user_id': state})}"
            return Approval(query["callback_url"], None, back)
        consumer_key = "ck_" + secrets.token_hex(20)
        consumer_secret = "cs_" + secrets.token_hex(20)
        with self._transaction() as connection:
            if connection.execute("SELECT 1 FROM stores WHERE key = ?", (key,)).fetchone():
                connection.execute(
                    "INSERT INTO store_keys (digest, store, permissions) VALUES (?, ?, ?)",
                    (_digest(f"{consumer_key}:{consumer_secret}"), key, permissions),
                )
        body = json.dumps(
            {
                "key_id": 1,
                "user_id": state,
                "consumer_key": consumer_key,
                "consumer_secret": consumer_secret,
                "key_permissions": permissions,
            }
        ).encode()
        back = f"{return_url}{separator}{urlencode({'success': 1, 'user_id': state})}"
        return Approval(query["callback_url"], body, back)

    def verify_callback(self, query: tuple[tuple[str, str], ...], account: str) -> None:
        return None

    # The held key is the grant: nothing is exchanged with the store. The first read
    # (describe_account) confirms it.
    def exchange(
        self,
        *,
        code: str,
        code_verifier: str | None,
        redirect_uri: str,
        account: str | None = None,
    ) -> TokenGrant:
        with self._transaction() as connection:
            retryable = self._behavior(connection, "exchange") == "retryable"
            self._call(connection, "exchange", "retryable" if retryable else "ok")
        if retryable:
            raise ProviderError(ErrorKind.RETRYABLE, "unavailable")
        if account is None or api.normalize_address(account) != account:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_store")
        if api.basic_auth(code) is None:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_grant")
        return TokenGrant(code, None, None, (api.SCOPE,), account, None, "store")

    def refresh(self, refresh_token: str, account: str | None = None) -> TokenGrant:
        raise ProviderError(ErrorKind.PERMANENT, "refresh_unsupported")

    def revoke(self, token: str, kind: str, account: str | None = None) -> RevocationOutcome:
        with self._transaction() as connection:
            self._call(connection, "revoke", "unsupported")
        return "unsupported"

    # --- the REST stand-in ------------------------------------------------------------------

    def _authorized(self, connection: sqlite3.Connection, key: str, authorization: str) -> bool:
        if not authorization.startswith("Basic "):
            return False
        try:
            credential = base64.b64decode(authorization[6:], validate=True).decode()
        except ValueError:
            return False
        row = connection.execute(
            "SELECT store, permissions, revoked FROM store_keys WHERE digest = ?",
            (_digest(credential),),
        ).fetchone()
        return row is not None and row[0] == key and not row[2] and row[1] == api.SCOPE

    @staticmethod
    def _order_json(connection: sqlite3.Connection, key: str, row: tuple) -> dict[str, object]:
        order_id, status, currency, total, gateway, paid, created, modified = row
        refunds = connection.execute(
            "SELECT id, amount FROM refunds WHERE store = ? AND order_id = ? ORDER BY id DESC",
            (key, order_id),
        ).fetchall()
        return {
            "id": order_id,
            "parent_id": 0,
            "status": status,
            "currency": currency,
            "total": total,
            "date_created_gmt": created,
            "date_modified_gmt": modified,
            "date_paid_gmt": paid,
            "payment_method": gateway or "",
            "payment_method_title": "Synthetic method",
            "transaction_id": "synthetic-transaction",
            "customer_id": 7,
            "billing": {"first_name": "Synthetic", "email": "buyer@example.invalid"},
            "shipping": {"first_name": "Synthetic"},
            "line_items": [{"id": 1, "name": "Synthetic item"}],
            "meta_data": [{"key": "_synthetic", "value": "kept out"}],
            "refunds": [
                {"id": refund_id, "reason": "", "total": f"-{amount}"}
                for refund_id, amount in refunds
            ],
        }

    def _orders(
        self, connection: sqlite3.Connection, key: str, query: Mapping[str, str]
    ) -> list[dict[str, object]]:
        clauses, values = ["store = ?"], [key]
        clauses.append("trashed = 1" if query.get("status") == "trash" else "trashed = 0")
        if self._behavior(connection, "filters") != "ignored":
            if "modified_after" in query:
                clauses.append("modified_at > ?")
                values.append(query["modified_after"])
            if "modified_before" in query:
                clauses.append("modified_at < ?")
                values.append(query["modified_before"])
        direction = "DESC" if query.get("order") == "desc" else "ASC"
        ordering = (
            f"modified_at {direction}, id {direction}"
            if query.get("orderby") == "modified"
            else f"created_at {direction}, id {direction}"
        )
        limit = min(int(query.get("per_page", "10")), 100)
        offset = int(query.get("offset", "0"))
        rows = connection.execute(
            "SELECT id, status, currency, total, gateway, paid_at, created_at, modified_at "
            f"FROM orders WHERE {' AND '.join(clauses)} ORDER BY {ordering} LIMIT ? OFFSET ?",
            (*values, limit, offset),
        ).fetchall()
        return [self._order_json(connection, key, row) for row in rows]

    # Answer one wc/v3 read of the store at address with the parsed JSON body, or raise the
    # ProviderError its HTTP status gives. Usable as the live adapter's transport in tests.
    def rest(
        self, address: str, resource: str, query: Mapping[str, str], authorization: str
    ) -> object:
        key = api.store_key(address)
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO rest_reads (resource, query) VALUES (?, ?)",
                (resource, json.dumps(dict(query), sort_keys=True)),
            )
            if not connection.execute("SELECT 1 FROM stores WHERE key = ?", (key,)).fetchone():
                status = 404
            elif not self._authorized(connection, key, authorization):
                status = 401
            else:
                status = 200
            if status != 200:
                error = api.http_error(status)
                assert error is not None
                raise error
            if resource == "orders":
                return self._orders(connection, key, query)
            head, _, tail = resource.partition("/")
            order_id, _, leaf = tail.partition("/")
            if head == "orders" and order_id.isdigit() and leaf == "refunds":
                rows = connection.execute(
                    "SELECT id, amount, created_at FROM refunds WHERE store = ? AND order_id = ? "
                    "ORDER BY id DESC LIMIT ?",
                    (key, int(order_id), int(query.get("per_page", "10"))),
                ).fetchall()
                return [
                    {
                        "id": refund_id,
                        "amount": amount,
                        "date_created_gmt": created,
                        "reason": "Synthetic reason",
                        "refunded_by": 1,
                        "line_items": [],
                    }
                    for refund_id, amount, created in rows
                ]
            error = api.http_error(404)
            assert error is not None
            raise error

    # --- reads ------------------------------------------------------------------------------

    # The first read with the new key confirms the store (one order list of one order).
    def describe_account(self, access_token: str, account: str) -> AccountSnapshot:
        with self._transaction() as connection:
            behavior = self._behavior(connection, "describe")
            name = connection.execute(
                "SELECT name FROM stores WHERE key = ?", (api.store_key(account),)
            ).fetchone()
            self._call(connection, "describe", behavior)
        if behavior == "retryable":
            raise ProviderError(ErrorKind.RETRYABLE, "unavailable")
        if behavior == "forbidden":
            raise ProviderError(ErrorKind.FORBIDDEN, "forbidden")
        authorization = api.basic_auth(access_token)
        if authorization is None:
            raise ProviderError(ErrorKind.UNAUTHORIZED, "unauthorized")
        self.rest(account, "orders", {"per_page": "1"}, authorization)
        return AccountSnapshot(
            account, name[0] if name else None, "store", None, {"store": api.store_key(account)}
        )

    def fetch_page(
        self,
        access_token: str,
        *,
        stream: str,
        cursor: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        account: str | None = None,
    ) -> ProviderPage:
        with self._transaction() as connection:
            now = self._clock(connection)
            outcome, seconds = self._read_outcome(connection)
            self._call(connection, "fetch", outcome)
        if stream != "orders" or account is None:
            raise ProviderError(ErrorKind.PERMANENT, "unknown_stream")
        if outcome == "rate_limited":
            error = api.http_error(429, str(seconds or 60))
            assert error is not None
            raise error
        if outcome != "ok":
            error = api.http_error(ERRORS[outcome])
            assert error is not None
            raise error
        authorization = api.basic_auth(access_token)
        if authorization is None:
            raise ProviderError(ErrorKind.UNAUTHORIZED, "unauthorized")
        position = (
            api.decode_position(cursor)
            if cursor is not None
            else api.first_position(since, until, now.astimezone(UTC))
        )
        return api.read_page(
            lambda resource, query: self.rest(account, resource, query, authorization),
            position,
            api.store_key(account),
            time.monotonic,
        )

    # --- webhooks: WooCommerce deliveries use their own route (app.services.woocommerce) -----

    def verify_webhook(
        self, headers: Mapping[str, str], body: bytes, now: datetime
    ) -> WebhookDelivery:
        raise WebhookRejected("signature_invalid")

    def verify_signed_request(self, signed_request: str, now: datetime) -> SignedRequest:
        raise WebhookRejected("signature_invalid")

    def confirm_deleted(
        self, access_token: str, *, stream: str, object_ids: tuple[str, ...]
    ) -> tuple[str, ...]:
        return ()


__all__ = ["Approval", "SyntheticWooCommerceProvider", "authorize_base", "capability"]
