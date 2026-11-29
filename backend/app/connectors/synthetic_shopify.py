"""Shopify-shaped synthetic store provider for local development and tests (021-B1.1, D-118).

It reproduces the shapes that Shopify's official documentation describes (fact sheet
specs/021-growth-backlog/fact-sheet-021-b1-1-shopify.md, read 2026-11-29), never the live
service:

- Authorization code grant per store: the authorization URL names the store (here on the
  reserved .invalid domain), the stand-in consent page answers with a callback query signed
  like Shopify's (hexadecimal HMAC-SHA256 of the sorted parameters without hmac, keyed with
  the client secret), and the exchange issues an expiring offline token (1 hour) with a 90-day
  refresh token. A new exchange for a store retires the store's other refresh tokens at once,
  as Shopify does; a refresh rotates both tokens, and the previous refresh token stays usable
  until the new one is used.
- Revocation uninstalls the app from the store (appUninstall): every grant of the store ends.
  A merchant-side uninstall does the same and is a test control.
- Orders and transactions: answers are built in the GraphQL Admin API 2026-10 shapes and parsed
  by app.commerce.shopify_api, the parser of the live adapter. Pages hold 10 orders with up to
  20 transactions; an order with 20 is read again alone with up to 200.
- Webhooks: deliveries are signed with the base64 HMAC-SHA256 of the raw body under the client
  secret and carry Shopify's headers (topic, store, webhook ID).
- Errors: a script of read outcomes as for the 009 provider; rate limiting answers THROTTLED with
  a throttle status, as the GraphQL Admin API does.

State lives in its own SQLite file, shared by the API and the worker, through the storage of
the 009 synthetic provider. Behaviors and the define methods are test controls.
"""

import base64
import json
import secrets
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlencode, urlsplit

from app.commerce import shopify_api as api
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
from app.connectors.synthetic import CODE_SECONDS, FETCH_OUTCOMES, SyntheticProvider, _digest, _now

CLIENT_ID = "syntheticshopifyclient0001"
BUCKET = QuotaBucket("shopify_admin", "page", daily_quota=1_000_000, connection_daily=2_000)
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS shops (domain TEXT PRIMARY KEY, shop_id TEXT, name TEXT, "
    "currency TEXT, zone TEXT, development INTEGER, installed INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS orders (ref TEXT PRIMARY KEY, shop TEXT, updated_at TEXT, "
    "test INTEGER)",
    "CREATE TABLE IF NOT EXISTS transactions (ref TEXT PRIMARY KEY, shop TEXT, order_ref TEXT, "
    "kind TEXT, status TEXT, test INTEGER, gateway TEXT, manual INTEGER, amount TEXT, "
    "currency TEXT, parent TEXT, processed_at TEXT, seq INTEGER)",
    "CREATE TABLE IF NOT EXISTS refresh_chain (digest TEXT PRIMARY KEY, previous TEXT)",
)
BEHAVIORS = {
    "exchange": {"ok", "retryable"},
    "refresh": {"ok", "invalid_grant", "retryable", "client_rejected"},
    "fetch": FETCH_OUTCOMES,
    "describe": {"ok", "retryable", "forbidden"},
    "revoke": {"ok", "retryable"},
}


def capability(provider: str, version: str, all_orders: bool) -> Capability:
    return Capability(
        provider=provider,
        version=version,
        pkce=None,
        refresh=True,
        revocation_scope="account",
        scopes=api.scopes(all_orders),
        stream="orders",
        cost_unit="page",
        daily_quota=None,
        freshness_hours=24,
        webhooks=True,
        streams=(
            StreamSpec(
                "orders",
                interval_hours=6,
                history_days=api.HISTORY_DAYS,
                overlap_days=1,
                cost={BUCKET.name: 1},
                storage="commerce",
            ),
        ),
        require_all_scopes=True,
        refresh_ahead_seconds=300,
        buckets=(BUCKET,),
        named_account="shop",
        callback_signature=True,
        exclusive_account=True,
        limited_history=(api.READ_ALL_ORDERS, api.LIMITED_DAYS),
    )


# The stand-in consent page of a store, under the reserved .invalid domain like every stand-in.
def authorize_base(shop: str) -> str:
    return f"https://synthetic-shopify.invalid/{shop}/admin/oauth/authorize"


class SyntheticShopifyProvider(SyntheticProvider):
    def __init__(self, path, *, all_orders: bool = False) -> None:
        super().__init__(path)
        self.capability = capability("synthetic_shopify", "synthetic-shopify-1", all_orders)
        with self._transaction() as connection:
            for statement in SCHEMA:
                connection.execute(statement)
            connection.execute(
                "INSERT OR IGNORE INTO behaviors (name, value) VALUES ('client_secret', ?)",
                (secrets.token_urlsafe(32),),
            )

    def __repr__(self) -> str:
        return "SyntheticShopifyProvider()"

    def client_secret(self) -> str:
        with self._transaction() as connection:
            return connection.execute(
                "SELECT value FROM behaviors WHERE name = 'client_secret'"
            ).fetchone()[0]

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

    def define_shop(
        self,
        shop: str,
        *,
        shop_id: str = "1000000001",
        name: str = "Synthetic Store",
        currency: str = "USD",
        zone: str = "Africa/Cairo",
        development: bool = False,
    ) -> None:
        if not api.valid_shop(shop) or not shop_id.isdigit():
            raise ValueError("Invalid synthetic store.")
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO shops (domain, shop_id, name, currency, zone, development) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (domain) DO UPDATE SET "
                "shop_id = excluded.shop_id, name = excluded.name, "
                "currency = excluded.currency, zone = excluded.zone, "
                "development = excluded.development",
                (shop, shop_id, name, currency, zone, int(development)),
            )

    def add_order(
        self, shop: str, order_id: str, *, updated_at: datetime, test: bool = False
    ) -> str:
        ref = f"gid://shopify/Order/{order_id}"
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO orders (ref, shop, updated_at, test) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (ref) DO UPDATE SET updated_at = excluded.updated_at, "
                "test = excluded.test",
                (ref, shop, api.iso(updated_at), int(test)),
            )
        return ref

    def touch_order(self, order_ref: str, updated_at: datetime) -> None:
        with self._transaction() as connection:
            connection.execute(
                "UPDATE orders SET updated_at = ? WHERE ref = ?", (api.iso(updated_at), order_ref)
            )

    def add_transaction(
        self,
        order_ref: str,
        transaction_id: str,
        *,
        kind: str = "SALE",
        status: str = "SUCCESS",
        gateway: str = "shopify_payments",
        amount: str | None = "100.00",
        currency: str | None = "USD",
        parent: str | None = None,
        processed_at: datetime,
        manual: bool = False,
        test: bool = False,
        updated_at: datetime | None = None,
    ) -> str:
        ref = f"gid://shopify/OrderTransaction/{transaction_id}"
        with self._transaction() as connection:
            shop = connection.execute(
                "SELECT shop FROM orders WHERE ref = ?", (order_ref,)
            ).fetchone()
            if shop is None:
                raise ValueError("Unknown synthetic order.")
            seq = connection.execute("SELECT count(*) FROM transactions").fetchone()[0]
            connection.execute(
                "INSERT INTO transactions (ref, shop, order_ref, kind, status, test, gateway, "
                "manual, amount, currency, parent, processed_at, seq) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (ref) DO UPDATE SET "
                "kind = excluded.kind, status = excluded.status, test = excluded.test, "
                "gateway = excluded.gateway, manual = excluded.manual, "
                "amount = excluded.amount, currency = excluded.currency, "
                "parent = excluded.parent, processed_at = excluded.processed_at",
                (
                    ref,
                    shop[0],
                    order_ref,
                    kind,
                    status,
                    int(test),
                    gateway,
                    int(manual),
                    amount,
                    currency,
                    parent,
                    api.iso(processed_at),
                    seq,
                ),
            )
            if updated_at is not None:
                connection.execute(
                    "UPDATE orders SET updated_at = ? WHERE ref = ?",
                    (api.iso(updated_at), order_ref),
                )
        return ref

    # Test control for load cases (T18): `count` orders of one successful sale each, numbered
    # from `first`, updated evenly between `start` and `end`, written in one transaction.
    def add_sales(
        self,
        shop: str,
        first: int,
        count: int,
        *,
        start: datetime,
        end: datetime,
        gateway: str = "shopify_payments",
        amount: str = "10.00",
        currency: str = "USD",
    ) -> None:
        step = (end - start) / max(count, 1)
        orders, transactions = [], []
        with self._transaction() as connection:
            seq = connection.execute("SELECT count(*) FROM transactions").fetchone()[0]
            for index in range(count):
                moment = api.iso(start + step * index)
                order_ref = f"gid://shopify/Order/{first + index}"
                orders.append((order_ref, shop, moment))
                transactions.append(
                    (
                        f"gid://shopify/OrderTransaction/{first + index}",
                        shop,
                        order_ref,
                        gateway,
                        amount,
                        currency,
                        moment,
                        seq + index,
                    )
                )
            connection.executemany(
                "INSERT INTO orders (ref, shop, updated_at, test) VALUES (?, ?, ?, 0)", orders
            )
            connection.executemany(
                "INSERT INTO transactions (ref, shop, order_ref, kind, status, test, gateway, "
                "manual, amount, currency, parent, processed_at, seq) VALUES "
                "(?, ?, ?, 'SALE', 'SUCCESS', 0, ?, 0, ?, ?, NULL, ?, ?)",
                transactions,
            )

    # Test control standing in for the merchant uninstalling the app in the Shopify admin.
    def uninstall(self, shop: str) -> None:
        with self._transaction() as connection:
            self._uninstall(connection, shop)

    def installed(self, shop: str) -> bool:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT installed FROM shops WHERE domain = ?", (shop,)
            ).fetchone()
        return bool(row and row[0])

    def _uninstall(self, connection: sqlite3.Connection, shop: str) -> None:
        connection.execute("UPDATE shops SET installed = 0 WHERE domain = ?", (shop,))
        connection.execute("UPDATE grants SET revoked = 1 WHERE account = ?", (shop,))

    # Test control: the headers Shopify sends with a delivery of this body.
    def webhook_headers(
        self, topic: str, shop: str, body: bytes, webhook_id: str | None = None
    ) -> dict[str, str]:
        return {
            "X-Shopify-Topic": topic,
            "X-Shopify-Hmac-Sha256": api.webhook_digest(body, self.client_secret()),
            "X-Shopify-Shop-Domain": shop,
            "X-Shopify-Webhook-Id": webhook_id or secrets.token_hex(16),
            "X-Shopify-Event-Id": secrets.token_hex(16),
            "X-Shopify-API-Version": api.API_VERSION,
            "X-Shopify-Triggered-At": api.iso(_now()),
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
        if account is None or not api.valid_shop(account):
            raise ProviderError(ErrorKind.PERMANENT, "invalid_shop")
        query = {
            "client_id": CLIENT_ID,
            "scope": ",".join(scopes),
            "redirect_uri": redirect_uri,
            "state": state,
        }
        return f"{authorize_base(account)}?{urlencode(query)}"

    # Stand-in for Shopify's approval page: the merchant approves these scopes (by default
    # every requested scope) for the store. Returns the signed callback query.
    def approve(
        self, authorization_url: str, *, scopes: Sequence[str] | None = None
    ) -> list[tuple[str, str]]:
        parts = urlsplit(authorization_url)
        shop = parts.path.strip("/").split("/", 1)[0]
        if parts.scheme != "https" or authorize_base(shop) != (
            f"{parts.scheme}://{parts.netloc}{parts.path}"
        ):
            raise ValueError("Not a synthetic Shopify authorization URL.")
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if query.get("client_id") != CLIENT_ID or "grant_options[]" in query:
            raise ValueError("The synthetic Shopify provider expects an offline request.")
        granted = tuple(scopes) if scopes is not None else tuple(query["scope"].split(","))
        code = "ssh_code_" + secrets.token_urlsafe(24)
        expires = (_now() + timedelta(seconds=CODE_SECONDS)).isoformat()
        with self._transaction() as connection:
            if connection.execute("SELECT 1 FROM shops WHERE domain = ?", (shop,)).fetchone():
                connection.execute(
                    "INSERT INTO codes (digest, challenge, redirect_uri, scopes, account, label, "
                    "kind, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        _digest(code),
                        "",
                        query.get("redirect_uri", ""),
                        ",".join(granted),
                        shop,
                        None,
                        "store",
                        expires,
                    ),
                )
        items = [
            ("code", code),
            ("host", base64.b64encode(f"{shop}/admin".encode()).decode().rstrip("=")),
            ("shop", shop),
            ("state", query.get("state", "")),
            ("timestamp", str(int(_now().timestamp()))),
        ]
        items.append(("hmac", api.callback_digest(items, self.client_secret())))
        return items

    def verify_callback(self, query: tuple[tuple[str, str], ...], account: str) -> None:
        api.verify_callback(query, [self.client_secret()], account)

    def _tokens(
        self, connection: sqlite3.Connection, grant_id: int, previous: str | None
    ) -> tuple[str, datetime, str, datetime]:
        access, access_expires = self._issue(
            connection, grant_id, "access_token", api.ACCESS_SECONDS
        )
        refresh, refresh_expires = self._issue(
            connection, grant_id, "refresh_token", api.REFRESH_SECONDS
        )
        connection.execute(
            "INSERT INTO refresh_chain (digest, previous) VALUES (?, ?)",
            (_digest(refresh), previous),
        )
        assert access_expires is not None and refresh_expires is not None
        return access, access_expires, refresh, refresh_expires

    def exchange(
        self,
        *,
        code: str,
        code_verifier: str | None,
        redirect_uri: str,
        account: str | None = None,
    ) -> TokenGrant:
        error: ProviderError | None = None
        with self._transaction() as connection:
            if self._behavior(connection, "exchange") == "retryable":
                self._call(connection, "exchange", "retryable")
                error = ProviderError(ErrorKind.RETRYABLE, "unavailable")
            else:
                row = connection.execute(
                    "SELECT redirect_uri, scopes, account, expires_at, used FROM codes "
                    "WHERE digest = ?",
                    (_digest(code),),
                ).fetchone()
                valid = (
                    row is not None
                    and not row[4]
                    and datetime.fromisoformat(row[3]) > _now()
                    and row[0] == redirect_uri
                    and row[2] == account
                )
                connection.execute("UPDATE codes SET used = 1 WHERE digest = ?", (_digest(code),))
                if not valid:
                    self._call(connection, "exchange", "invalid_grant")
                    error = ProviderError(ErrorKind.PERMANENT, "invalid_grant")
                else:
                    shop = row[2]
                    # Shopify retires every other refresh token of the app on the store.
                    connection.execute(
                        "DELETE FROM tokens WHERE kind = 'refresh_token' AND grant_id IN "
                        "(SELECT id FROM grants WHERE account = ?)",
                        (shop,),
                    )
                    connection.execute("UPDATE shops SET installed = 1 WHERE domain = ?", (shop,))
                    grant_id = connection.execute(
                        "INSERT INTO grants (account, label, kind, scopes) VALUES (?, ?, ?, ?)",
                        (shop, None, "store", row[1]),
                    ).lastrowid
                    access, access_at, refresh, refresh_at = self._tokens(
                        connection, grant_id, None
                    )
                    self._call(connection, "exchange", "ok", shop)
        if error is not None:
            raise error
        return TokenGrant(
            access,
            refresh,
            access_at,
            tuple(item for item in row[1].split(",") if item),
            shop,
            None,
            "store",
            refresh_at,
        )

    # A refresh rotates both tokens; the previous refresh token stays usable until the new one
    # is used, as Shopify documents.
    def refresh(self, refresh_token: str, account: str | None = None) -> TokenGrant:
        error: ProviderError | None = None
        with self._transaction() as connection:
            behavior = self._behavior(connection, "refresh")
            found = self._grant(connection, refresh_token, "refresh_token")
            if behavior == "retryable":
                self._call(connection, "refresh", "retryable")
                error = ProviderError(ErrorKind.RETRYABLE, "unavailable")
            elif behavior == "client_rejected":
                self._call(connection, "refresh", "client_rejected")
                error = ProviderError(ErrorKind.PERMANENT, "client_rejected")
            elif (
                found is None
                or found[1]
                or behavior == "invalid_grant"
                or (found[2] is not None and datetime.fromisoformat(found[2]) <= _now())
            ):
                self._call(connection, "refresh", "invalid_grant")
                error = ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")
            else:
                previous = connection.execute(
                    "SELECT previous FROM refresh_chain WHERE digest = ?",
                    (_digest(refresh_token),),
                ).fetchone()
                if previous is not None and previous[0] is not None:
                    connection.execute("DELETE FROM tokens WHERE digest = ?", (previous[0],))
                shop, scopes = connection.execute(
                    "SELECT account, scopes FROM grants WHERE id = ?", (found[0],)
                ).fetchone()
                access, access_at, refresh, refresh_at = self._tokens(
                    connection, found[0], _digest(refresh_token)
                )
                self._call(connection, "refresh", "ok", shop)
        if error is not None:
            raise error
        return TokenGrant(
            access,
            refresh,
            access_at,
            tuple(item for item in scopes.split(",") if item),
            shop,
            None,
            "store",
            refresh_at,
        )

    # appUninstall with the access token, or with a token refreshed from the refresh token: the
    # app leaves the store and every grant of the store ends. A token that is already unusable
    # leaves nothing to revoke.
    def revoke(self, token: str, kind: str, account: str | None = None) -> RevocationOutcome:
        error: ProviderError | None = None
        with self._transaction() as connection:
            if self._behavior(connection, "revoke") == "retryable":
                self._call(connection, "revoke", "retryable")
                error = ProviderError(ErrorKind.RETRYABLE, "unavailable")
            else:
                found = self._grant(connection, token, kind)
                usable = (
                    found is not None
                    and not found[1]
                    and (found[2] is None or datetime.fromisoformat(found[2]) > _now())
                )
                if usable:
                    assert found is not None
                    shop = connection.execute(
                        "SELECT account FROM grants WHERE id = ?", (found[0],)
                    ).fetchone()[0]
                    self._uninstall(connection, shop)
                    self._call(connection, "revoke", "ok", shop)
                else:
                    self._call(connection, "revoke", "already_unusable")
        if error is not None:
            raise error
        return "done"

    # --- reads ------------------------------------------------------------------------------

    def _access(self, connection: sqlite3.Connection, token: str, shop: str | None) -> bool:
        found = self._grant(connection, token, "access_token")
        if found is None or found[1]:
            return False
        if found[2] is not None and datetime.fromisoformat(found[2]) <= _now():
            return False
        owner = connection.execute(
            "SELECT account FROM grants WHERE id = ?", (found[0],)
        ).fetchone()[0]
        return shop is None or owner == shop

    def _shop_row(self, connection: sqlite3.Connection, shop: str) -> tuple | None:
        return connection.execute(
            "SELECT shop_id, domain, name, currency, zone, development FROM shops WHERE domain = ?",
            (shop,),
        ).fetchone()

    def describe_account(self, access_token: str, account: str) -> AccountSnapshot:
        error: ProviderError | None = None
        with self._transaction() as connection:
            behavior = self._behavior(connection, "describe")
            row = self._shop_row(connection, account)
            if behavior == "retryable":
                error = ProviderError(ErrorKind.RETRYABLE, "unavailable")
            elif behavior == "forbidden" or row is None:
                error = ProviderError(ErrorKind.FORBIDDEN, "forbidden")
            elif not self._access(connection, access_token, account):
                error = ProviderError(ErrorKind.UNAUTHORIZED, "unauthorized")
            self._call(connection, "describe", "ok" if error is None else error.provider_code)
        if error is not None:
            raise error
        info = api.parse_shop(
            {
                "data": {
                    "shop": {
                        "id": f"gid://shopify/Shop/{row[0]}",
                        "myshopifyDomain": row[1],
                        "name": row[2],
                        "currencyCode": row[3],
                        "ianaTimezone": row[4],
                        "plan": {"partnerDevelopment": bool(row[5])},
                    }
                }
            }
        )
        return AccountSnapshot(
            info.domain,
            info.name,
            "development" if info.development else "store",
            info.zone,
            {"currency": info.currency, "shop_id": info.shop_id},
        )

    def _transaction_node(self, row: tuple) -> dict[str, object]:
        ref, kind, status, test, gateway, manual, amount, currency, parent, processed = row
        money = (
            {"presentmentMoney": {"amount": amount, "currencyCode": currency}}
            if amount is not None
            else None
        )
        return {
            "id": ref,
            "kind": kind,
            "status": status,
            "test": bool(test),
            "gateway": gateway,
            "manualPaymentGateway": bool(manual),
            "processedAt": processed,
            "createdAt": processed,
            "amountSet": money,
            "parentTransaction": {"id": parent} if parent else None,
        }

    def _order_node(self, connection: sqlite3.Connection, order: tuple, limit: int) -> dict:
        ref, updated, test = order
        rows = connection.execute(
            "SELECT ref, kind, status, test, gateway, manual, amount, currency, parent, "
            "processed_at FROM transactions WHERE order_ref = ? ORDER BY processed_at, seq "
            "LIMIT ?",
            (ref, limit),
        ).fetchall()
        return {
            "id": ref,
            "updatedAt": updated,
            "test": bool(test),
            "transactions": [self._transaction_node(row) for row in rows],
        }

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
        error: ProviderError | None = None
        payload: dict[str, object] = {}
        rereads: dict[str, dict[str, object]] = {}
        position: api.Position | None = None
        with self._transaction() as connection:
            now = self._clock(connection)
            outcome, seconds = self._read_outcome(connection)
            position = (
                api.decode_position(cursor)
                if cursor is not None
                else api.first_position(since, until, now)
            )
            if stream != "orders" or account is None:
                error = ProviderError(ErrorKind.PERMANENT, "unknown_stream")
            elif outcome == "rate_limited":
                payload = {
                    "errors": [{"message": "Throttled", "extensions": {"code": "THROTTLED"}}],
                    "extensions": {
                        "cost": {
                            "requestedQueryCost": 811,
                            "throttleStatus": {
                                "maximumAvailable": 2000.0,
                                "currentlyAvailable": 811.0 - 100.0 * (seconds or 2),
                                "restoreRate": 100.0,
                            },
                        }
                    },
                }
            elif outcome != "ok":
                kinds = {
                    "unauthorized": (ErrorKind.UNAUTHORIZED, "unauthorized"),
                    "forbidden": (ErrorKind.FORBIDDEN, "forbidden"),
                    "retryable": (ErrorKind.RETRYABLE, "unavailable"),
                    "permanent": (ErrorKind.PERMANENT, "permanent"),
                }
                error = ProviderError(*kinds[outcome])
            elif not self._access(connection, access_token, account):
                error = ProviderError(ErrorKind.UNAUTHORIZED, "unauthorized")
            else:
                shop = self._shop_row(connection, account)
                rows = connection.execute(
                    "SELECT ref, updated_at, test FROM orders WHERE shop = ? AND updated_at >= ? "
                    "AND updated_at < ? ORDER BY updated_at, ref",
                    (account, api.iso(position.anchor), api.iso(position.until)),
                ).fetchall()
                start = int(position.after) if position.after else 0
                chunk = rows[start : start + api.PAGE_ORDERS]
                nodes = [self._order_node(connection, row, api.PAGE_TRANSACTIONS) for row in chunk]
                for node in nodes:
                    if len(node["transactions"]) >= api.PAGE_TRANSACTIONS:
                        order = next(row for row in chunk if row[0] == node["id"])
                        rereads[str(node["id"])] = {
                            "data": {
                                "order": self._order_node(
                                    connection, order, api.REREAD_TRANSACTIONS
                                )
                            }
                        }
                more = start + len(chunk) < len(rows)
                payload = {
                    "data": {
                        "shop": {"id": f"gid://shopify/Shop/{shop[0]}"},
                        "orders": {
                            "pageInfo": {
                                "hasNextPage": more,
                                "endCursor": str(start + len(chunk)) if more else None,
                            },
                            "nodes": nodes,
                        },
                    },
                    "extensions": {
                        "cost": {
                            "requestedQueryCost": 811,
                            "throttleStatus": {
                                "maximumAvailable": 2000.0,
                                "currentlyAvailable": 1189.0,
                                "restoreRate": 100.0,
                            },
                        }
                    },
                }
            self._call(connection, "fetch", outcome if error is None else error.provider_code)
        if error is not None:
            raise error
        assert position is not None
        page = api.parse_orders(payload)
        rereads_read = {ref: api.parse_order(item) for ref, item in rereads.items()}
        return orders_page(page, position, rereads_read)

    # --- webhooks ---------------------------------------------------------------------------

    def verify_webhook(
        self, headers: Mapping[str, str], body: bytes, now: datetime
    ) -> WebhookDelivery:
        return api.verify_webhook(headers, body, [self.client_secret()])

    def verify_signed_request(self, signed_request: str, now: datetime) -> SignedRequest:
        raise WebhookRejected("signature_invalid")

    def confirm_deleted(
        self, access_token: str, *, stream: str, object_ids: tuple[str, ...]
    ) -> tuple[str, ...]:
        return ()

    # Test inspection: the bodies of compliance payloads are built by the tests themselves.
    @staticmethod
    def payload(data: Mapping[str, object]) -> bytes:
        return json.dumps(data, separators=(",", ":")).encode()


# Turn one parsed page into the runtime page: one record per transaction, the re-read orders'
# full transaction lists in place of their first 20, and the next position (fact sheet
# section 2): the same window continues from Shopify's end cursor, and a read re-anchors at the
# last order's update time before the 25,000-object pagination cap. The window the read covers
# is reported on every page; the runtime moves its watermarks only with the last one.
def orders_page(
    page: api.OrdersPage,
    position: api.Position,
    rereads: Mapping[str, api.OrderRead | None],
) -> ProviderPage:
    records = []
    for order in page.orders:
        read = rereads.get(order.ref, order) if order.truncated else order
        if read is None:
            continue
        truncated = read.truncated if order.truncated else False
        records.extend(api.record(item, page.shop_id, truncated) for item in read.transactions)
    next_cursor = None
    if page.has_next:
        count = position.count + len(page.orders)
        if count >= api.ANCHOR_LIMIT and page.orders:
            anchor = max(position.anchor, page.orders[-1].updated_at)
            if anchor <= position.anchor:
                # Every order read since the anchor shares its update time: a new window
                # would read the same orders again, so the read fails and says why.
                raise ProviderError(ErrorKind.PERMANENT, "window_too_large")
            following = api.Position(position.since, position.until, anchor, 0, None)
        else:
            following = api.Position(
                position.since, position.until, position.anchor, count, page.end_cursor
            )
        next_cursor = api.encode_position(following)
    return ProviderPage(
        records=tuple(records),
        next_cursor=next_cursor,
        covered_from=position.since,
        complete_through=position.until,
        account_attributes={"shop_id": page.shop_id},
    )


__all__ = ["SyntheticShopifyProvider", "capability", "orders_page"]
