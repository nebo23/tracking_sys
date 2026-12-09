"""Salla-shaped synthetic store provider for local development and tests (021-B2.1, D-141 (4)).

It reproduces the shapes that Salla's documentation describes (fact sheet
specs/021-growth-backlog/fact-sheet-021-b2-1-salla.md, read 2026-12-06 and 2026-12-08), never
the live service:

- Custom Mode authorization: the stand-in consent page (under the reserved .invalid domain)
  answers with a code, the granted scopes ("{app-scopes} offline_access") and the state. The
  code exchange issues a 14-day access token and a refresh token. Refresh tokens are single-use:
  a second use revokes the whole installation, as Salla documents.
- The Merchant API: GET /store/info, GET /orders (pages read in sequence, an out-of-sequence
  page or one requested after the 15-minute window answers empty) and GET /orders/{id} with
  format=light. Answers carry fields Connect never keeps (customer, items, transaction
  references) and Salla's dates ({date, timezone_type, timezone}).
- Webhooks: deliveries are signed with the hex HMAC-SHA256 of the raw body under the app's
  webhook secret (the Signature strategy).
- Errors: a script of read outcomes as for the 009 provider, applied to order list reads;
  "rate_limited" answers 429 with Retry-After, and the behavior "ratelimit" = "exhausted" adds
  X-RateLimit-Remaining: 0 to every answer.

answer() is the HTTP stand-in for Salla's two hosts; the provider methods delegate to the live
adapter (app.connectors.salla) with answer() as its transport, so the twin runs the live code.
State lives in its own SQLite file, shared by the API and the worker, through the storage of the
009 synthetic provider. Behaviors and the define methods are test controls.
"""

import json
import math
import re
import secrets
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit
from zoneinfo import ZoneInfo

from app.commerce import salla_api as api
from app.connectors.contracts import (
    AccountSnapshot,
    DeliveryAnswer,
    ErrorKind,
    ProviderError,
    ProviderPage,
    RevocationOutcome,
    SignedRequest,
    TokenGrant,
    WebhookDelivery,
    WebhookRejected,
)
from app.connectors.salla import SallaProvider
from app.connectors.synthetic import CODE_SECONDS, FETCH_OUTCOMES, SyntheticProvider, _digest, _now

CLIENT_ID = "synthetic-salla-client-0001"
AUTHORIZE_BASE = "https://synthetic-salla.invalid/oauth2/auth"
ACCESS_SECONDS = 14 * 86400
REFRESH_SECONDS = 30 * 86400
WINDOW = timedelta(minutes=15)
DEFAULT_PER_PAGE = 15
MAX_PER_PAGE = 30
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS stores (id TEXT PRIMARY KEY, name TEXT, type TEXT, "
    "installed INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS orders (store TEXT, id INTEGER, slug TEXT, method TEXT, "
    "currency TEXT, zone TEXT, created_at TEXT, updated_at TEXT, deleted INTEGER DEFAULT 0, "
    "PRIMARY KEY (store, id))",
    "CREATE TABLE IF NOT EXISTS refresh_uses (digest TEXT PRIMARY KEY, grant_id INTEGER, "
    "used INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS listings (grant_id INTEGER, sort TEXT, filters TEXT, "
    "page INTEGER, started TEXT, PRIMARY KEY (grant_id, sort, filters))",
    "CREATE TABLE IF NOT EXISTS api_reads (seq INTEGER PRIMARY KEY, resource TEXT, query TEXT)",
)
BEHAVIORS = {
    "exchange": {"ok", "retryable"},
    "refresh": {"ok", "invalid_grant", "retryable", "client_rejected"},
    "fetch": FETCH_OUTCOMES,
    "sort": {"ok", "reversed"},
    "ratelimit": {"ok", "exhausted"},
}
STATUSES = {
    "unauthorized": 401,
    "forbidden": 403,
    "retryable": 503,
    "permanent": 400,
}
SCOPE_ITEM = re.compile(r"[a-z][a-z0-9_.]{0,63}")
ORDER_PATH = re.compile(r"orders/([1-9][0-9]{0,19})")


def _date(value: str, zone: str | None) -> dict[str, object]:
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if zone is None:
        return {"date": instant.strftime("%Y-%m-%d %H:%M:%S.000000"), "timezone_type": 3}
    local = instant.astimezone(ZoneInfo(zone))
    return {
        "date": local.strftime("%Y-%m-%d %H:%M:%S.000000"),
        "timezone_type": 3,
        "timezone": zone,
    }


def _reply(status: int, body: object, headers: Mapping[str, str] | None = None) -> api.Reply:
    return api.Reply(status, body, dict(headers or {}))


def _refused(status: int) -> api.Reply:
    return _reply(
        status,
        {
            "status": status,
            "success": False,
            "error": {"code": status, "message": "Synthetic refusal"},
        },
    )


class SyntheticSallaProvider(SyntheticProvider):
    def __init__(self, path) -> None:
        super().__init__(path)
        with self._transaction() as connection:
            for statement in SCHEMA:
                connection.execute(statement)
            connection.execute(
                "INSERT OR IGNORE INTO behaviors (name, value) VALUES ('client_secret', ?)",
                (secrets.token_urlsafe(32),),
            )
        self._live = SallaProvider(
            CLIENT_ID,
            self.client_secret(),
            self.webhook_secret(),
            transport=self.answer,
            clock=self.now,
            pause=lambda seconds: None,
            provider="synthetic_salla",
            version="synthetic-salla-1",
        )
        self.capability = self._live.capability

    def __repr__(self) -> str:
        return "SyntheticSallaProvider()"

    def client_secret(self) -> str:
        with self._transaction() as connection:
            return connection.execute(
                "SELECT value FROM behaviors WHERE name = 'client_secret'"
            ).fetchone()[0]

    def webhook_secret(self) -> str:
        return self._webhook_secret()

    def _clock(self, connection: sqlite3.Connection) -> datetime:
        row = connection.execute("SELECT value FROM behaviors WHERE name = 'clock'").fetchone()
        return datetime.fromisoformat(row[0]) if row else _now()

    def now(self) -> datetime:
        with self._transaction() as connection:
            return self._clock(connection)

    # Test control: "clock" (an ISO instant for "now"), "fetch_script" (as for the 009
    # provider), "app_scopes" (the scopes set in the Partners portal, comma-separated) or a
    # mode of BEHAVIORS.
    def set_behavior(self, name: str, value: str) -> None:
        if name == "clock":
            if datetime.fromisoformat(value).tzinfo is None:
                raise ValueError("The synthetic clock needs a time zone.")
        elif name == "fetch_script":
            for item in filter(None, value.split(",")):
                outcome, _, seconds = item.partition(":")
                if outcome not in FETCH_OUTCOMES or (seconds and not seconds.isdigit()):
                    raise ValueError("Unknown synthetic read outcome.")
        elif name == "app_scopes":
            if not all(SCOPE_ITEM.fullmatch(item) for item in filter(None, value.split(","))):
                raise ValueError("Unknown synthetic scope.")
        elif value not in BEHAVIORS.get(name, set()):
            raise ValueError("Unknown synthetic behavior.")
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO behaviors (name, value) VALUES (?, ?) "
                "ON CONFLICT (name) DO UPDATE SET value = excluded.value",
                (name, value),
            )

    # --- test controls ----------------------------------------------------------------------

    def define_store(
        self, store_id: str, *, name: str = "Synthetic Salla Store", kind: str | None = "live"
    ) -> str:
        if api.STORE_ID.fullmatch(store_id) is None or (
            kind is not None and kind not in api.STORE_TYPES
        ):
            raise ValueError("Invalid synthetic store.")
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO stores (id, name, type) VALUES (?, ?, ?) ON CONFLICT (id) DO UPDATE "
                "SET name = excluded.name, type = excluded.type",
                (store_id, name, kind),
            )
        return store_id

    def add_order(
        self,
        store: str,
        order_id: int,
        *,
        created_at: datetime,
        updated_at: datetime | None = None,
        slug: str = "completed",
        method: str = "credit_card",
        currency: str | None = "SAR",
        zone: str | None = "Asia/Riyadh",
    ) -> str:
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO orders (store, id, slug, method, currency, zone, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (store, id) DO UPDATE "
                "SET slug = excluded.slug, method = excluded.method, "
                "currency = excluded.currency, zone = excluded.zone, "
                "created_at = excluded.created_at, updated_at = excluded.updated_at, deleted = 0",
                (
                    store,
                    order_id,
                    slug,
                    method,
                    currency,
                    zone,
                    api.iso(created_at),
                    api.iso(updated_at or created_at),
                ),
            )
        return api.order_ref(order_id)

    # Test control for load cases: `count` orders numbered from `first`, created and updated
    # evenly between start and end, written in one transaction.
    def add_orders(
        self, store: str, first: int, count: int, *, start: datetime, end: datetime
    ) -> None:
        step = (end - start) / max(count, 1)
        rows = []
        for index in range(count):
            moment = api.iso(start + step * index)
            rows.append((store, first + index, moment, moment))
        with self._transaction() as connection:
            connection.executemany(
                "INSERT INTO orders (store, id, slug, method, currency, zone, created_at, "
                "updated_at) VALUES (?, ?, 'completed', 'credit_card', 'SAR', 'Asia/Riyadh', ?, ?)",
                rows,
            )

    # Change an order as the store would and move its update time.
    def update_order(self, store: str, order_id: int, *, updated_at: datetime, **changes) -> None:
        allowed = {"slug", "method", "currency", "zone"}
        if not set(changes) <= allowed:
            raise ValueError("Unknown synthetic order field.")
        values = {**changes, "updated_at": api.iso(updated_at)}
        with self._transaction() as connection:
            connection.execute(
                "UPDATE orders SET "
                + ", ".join(f"{name} = ?" for name in values)
                + " WHERE store = ? AND id = ?",
                (*values.values(), store, order_id),
            )

    def delete_order(self, store: str, order_id: int) -> None:
        with self._transaction() as connection:
            connection.execute(
                "UPDATE orders SET deleted = 1 WHERE store = ? AND id = ?", (store, order_id)
            )

    # Test control standing in for the store's owner removing the app in Salla: every grant of
    # the store ends.
    def uninstall(self, store: str) -> None:
        with self._transaction() as connection:
            connection.execute("UPDATE stores SET installed = 0 WHERE id = ?", (store,))
            connection.execute("UPDATE grants SET revoked = 1 WHERE account = ?", (store,))

    def installed(self, store: str) -> bool:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT installed FROM stores WHERE id = ?", (store,)
            ).fetchone()
        return bool(row and row[0])

    # Test inspection: the resource and query of every Merchant API read in order.
    def api_reads(self) -> list[tuple[str, dict[str, str]]]:
        with self._transaction() as connection:
            rows = connection.execute(
                "SELECT resource, query FROM api_reads ORDER BY seq"
            ).fetchall()
        return [(row[0], json.loads(row[1])) for row in rows]

    # Test control: the headers Salla sends with a delivery of this body, and a whole delivery.
    def webhook_headers(self, body: bytes) -> dict[str, str]:
        return {
            "X-Salla-Security-Strategy": "Signature",
            "X-Salla-Signature": api.signature(body, self.webhook_secret()),
            "Content-Type": "application/json",
        }

    def delivery(
        self, event: str, merchant: str, data: Mapping[str, object] | None = None
    ) -> tuple[bytes, dict[str, str]]:
        body = json.dumps(
            {
                "event": event,
                "merchant": int(merchant),
                "created_at": self.now().strftime("%a %b %d %Y %H:%M:%S GMT+0000"),
                "data": dict(data or {}),
            },
            separators=(",", ":"),
        ).encode()
        return body, self.webhook_headers(body)

    # --- authorization ----------------------------------------------------------------------

    def authorization_url(
        self,
        *,
        state: str,
        code_challenge: str | None,
        redirect_uri: str,
        scopes: tuple[str, ...],
    ) -> str:
        live = self._live.authorization_url(
            state=state, code_challenge=code_challenge, redirect_uri=redirect_uri, scopes=scopes
        )
        return AUTHORIZE_BASE + live[len(api.AUTHORIZE_URL) :]

    # Stand-in for Salla's consent page: a user of the store approves the app (or refuses).
    # The granted scopes are the app's scopes set in the Partners portal (the behavior
    # "app_scopes", by default orders.read) plus offline_access. Returns the callback query.
    def approve(
        self,
        authorization_url: str,
        *,
        store: str,
        approved: bool = True,
        scopes: Sequence[str] | None = None,
    ) -> list[tuple[str, str]]:
        parts = urlsplit(authorization_url)
        if f"{parts.scheme}://{parts.netloc}{parts.path}" != AUTHORIZE_BASE:
            raise ValueError("Not a synthetic Salla authorization URL.")
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if (
            query.get("client_id") != CLIENT_ID
            or query.get("response_type") != "code"
            or query.get("scope") != api.REQUEST_SCOPE
        ):
            raise ValueError("The synthetic Salla provider expects a Custom Mode request.")
        state = query.get("state", "")
        if not approved:
            return [("error", "access_denied"), ("state", state)]
        with self._transaction() as connection:
            if scopes is None:
                row = connection.execute(
                    "SELECT value FROM behaviors WHERE name = 'app_scopes'"
                ).fetchone()
                portal = [item for item in (row[0] if row else "orders.read").split(",") if item]
                granted = (*portal, api.REQUEST_SCOPE)
            else:
                granted = tuple(scopes)
            found = connection.execute(
                "SELECT name, type FROM stores WHERE id = ?", (store,)
            ).fetchone()
            if found is None:
                raise ValueError("Unknown synthetic store.")
            code = "ssa_code_" + secrets.token_urlsafe(24)
            connection.execute(
                "INSERT INTO codes (digest, challenge, redirect_uri, scopes, account, label, kind, "
                "expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _digest(code),
                    "",
                    query.get("redirect_uri", ""),
                    " ".join(granted),
                    store,
                    found[0],
                    found[1],
                    (_now() + timedelta(seconds=CODE_SECONDS)).isoformat(),
                ),
            )
        return [("code", code), ("scope", " ".join(granted)), ("state", state)]

    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        return self._live.exchange(
            code=code, code_verifier=code_verifier, redirect_uri=redirect_uri
        )

    def refresh(self, refresh_token: str) -> TokenGrant:
        return self._live.refresh(refresh_token)

    def revoke(self, token: str, kind: str) -> RevocationOutcome:
        with self._transaction() as connection:
            self._call(connection, "revoke", "unsupported")
        return "unsupported"

    # --- the HTTP stand-in ------------------------------------------------------------------

    # Answer one request to accounts.salla.sa or api.salla.dev as Salla would. Usable as the
    # live adapter's transport in tests; nothing is contacted.
    def answer(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> api.Reply:
        parts = urlsplit(url)
        if parts.scheme != "https":
            return _refused(400)
        if parts.netloc == "accounts.salla.sa" and parts.path == "/oauth2/token":
            if method != "POST":
                return _refused(405)
            return self._token_answer(body or b"")
        prefix = "/admin/v2/"
        if parts.netloc == "api.salla.dev" and parts.path.startswith(prefix) and method == "GET":
            named = {name.lower(): value for name, value in headers.items()}
            return self._api_answer(
                parts.path[len(prefix) :],
                dict(parse_qsl(parts.query, keep_blank_values=True)),
                named.get("authorization", ""),
            )
        return _refused(404)

    def _token_answer(self, body: bytes) -> api.Reply:
        form = dict(parse_qsl(body.decode(errors="replace")))
        with self._transaction() as connection:
            secret = connection.execute(
                "SELECT value FROM behaviors WHERE name = 'client_secret'"
            ).fetchone()[0]
            kind = form.get("grant_type")
            operation = "exchange" if kind == "authorization_code" else "refresh"
            behavior = self._behavior(connection, operation)
            if (
                form.get("client_id") != CLIENT_ID
                or form.get("client_secret") != secret
                or (behavior == "client_rejected")
            ):
                self._call(connection, operation, "client_rejected")
                return _reply(401, {"error": "invalid_client"})
            if behavior == "retryable":
                self._call(connection, operation, "retryable")
                return _refused(503)
            if kind == "authorization_code":
                return self._exchange(connection, form)
            if kind == "refresh_token":
                return self._refresh(connection, form, behavior)
            self._call(connection, operation, "unsupported_grant_type")
            return _reply(400, {"error": "unsupported_grant_type"})

    def _tokens(
        self, connection: sqlite3.Connection, grant_id: int, scopes: str
    ) -> dict[str, object]:
        access, _ = self._issue(connection, grant_id, "access_token", ACCESS_SECONDS)
        refresh, _ = self._issue(connection, grant_id, "refresh_token", REFRESH_SECONDS)
        connection.execute(
            "INSERT INTO refresh_uses (digest, grant_id) VALUES (?, ?)",
            (_digest(refresh), grant_id),
        )
        return {
            "access_token": access,
            "token_type": "bearer",
            "expires": ACCESS_SECONDS - 1,
            "refresh_token": refresh,
            "scope": scopes,
        }

    def _exchange(self, connection: sqlite3.Connection, form: Mapping[str, str]) -> api.Reply:
        code = form.get("code", "")
        row = connection.execute(
            "SELECT redirect_uri, scopes, account, expires_at, used, label, kind FROM codes "
            "WHERE digest = ?",
            (_digest(code),),
        ).fetchone()
        connection.execute("UPDATE codes SET used = 1 WHERE digest = ?", (_digest(code),))
        valid = (
            row is not None
            and not row[4]
            and datetime.fromisoformat(row[3]) > _now()
            and row[0] == form.get("redirect_uri")
        )
        if not valid:
            self._call(connection, "exchange", "invalid_grant")
            return _reply(400, {"error": "invalid_grant"})
        connection.execute("UPDATE stores SET installed = 1 WHERE id = ?", (row[2],))
        grant_id = connection.execute(
            "INSERT INTO grants (account, label, kind, scopes) VALUES (?, ?, ?, ?)",
            (row[2], row[5], row[6], row[1]),
        ).lastrowid
        self._call(connection, "exchange", "ok", row[2])
        return _reply(200, self._tokens(connection, grant_id, row[1]))

    # A refresh token is single-use: its second use revokes the installation (section 1).
    def _refresh(
        self, connection: sqlite3.Connection, form: Mapping[str, str], behavior: str
    ) -> api.Reply:
        digest = _digest(form.get("refresh_token", ""))
        row = connection.execute(
            "SELECT u.grant_id, u.used, g.revoked, g.scopes FROM refresh_uses u "
            "JOIN grants g ON g.id = u.grant_id WHERE u.digest = ?",
            (digest,),
        ).fetchone()
        if row is not None and row[1]:
            connection.execute("UPDATE grants SET revoked = 1 WHERE id = ?", (row[0],))
            self._call(connection, "refresh", "reused")
            return _reply(400, {"error": "invalid_grant"})
        if row is None or row[2] or behavior == "invalid_grant":
            self._call(connection, "refresh", "invalid_grant")
            return _reply(400, {"error": "invalid_grant"})
        connection.execute("UPDATE refresh_uses SET used = 1 WHERE digest = ?", (digest,))
        self._call(connection, "refresh", "ok")
        answer = self._tokens(connection, row[0], row[3])
        answer["expires_in"] = answer.pop("expires")
        return _reply(200, answer)

    def _limits(self, connection: sqlite3.Connection, now: datetime) -> dict[str, str]:
        exhausted = self._behavior(connection, "ratelimit") == "exhausted"
        return {
            "x-ratelimit-limit": "120",
            "x-ratelimit-remaining": "0" if exhausted else "119",
            "x-ratelimit-reset": str(int(now.timestamp()) + 30),
        }

    def _api_answer(self, resource: str, query: Mapping[str, str], authorization: str) -> api.Reply:
        with self._transaction() as connection:
            now = self._clock(connection)
            connection.execute(
                "INSERT INTO api_reads (resource, query) VALUES (?, ?)",
                (resource, json.dumps(dict(query), sort_keys=True)),
            )
            limits = self._limits(connection, now)
            if resource == "orders":
                outcome, seconds = self._read_outcome(connection)
                self._call(connection, "fetch", outcome, query.get("page"))
                if outcome == "rate_limited":
                    return _reply(429, None, {**limits, "retry-after": str(seconds or 60)})
                if outcome != "ok":
                    return _refused(STATUSES[outcome])
            token = authorization[7:] if authorization.startswith("Bearer ") else ""
            found = self._grant(connection, token, "access_token")
            usable = (
                found is not None
                and not found[1]
                and (found[2] is None or datetime.fromisoformat(found[2]) > _now())
            )
            if not usable:
                return _refused(401)
            assert found is not None
            grant_id = found[0]
            store, scopes = connection.execute(
                "SELECT account, scopes FROM grants WHERE id = ?", (grant_id,)
            ).fetchone()
            info = connection.execute(
                "SELECT id, name, type, installed FROM stores WHERE id = ?", (store,)
            ).fetchone()
            if info is None or not info[3]:
                return _refused(401)
            if resource == "store/info":
                data: dict[str, object] = {
                    "id": int(info[0]),
                    "name": info[1],
                    "domain": "https://synthetic-salla.invalid/store",
                    "currency": "SAR",
                    "email": "owner@example.invalid",
                    "mobile": "+966500000000",
                }
                if info[2] is not None:
                    data["type"] = info[2]
                return _reply(200, {"status": 200, "success": True, "data": data}, limits)
            # A missing scope answers 401, the only refusal Salla's pages show.
            if "orders.read" not in scopes.split():
                return _refused(401)
            if resource == "orders":
                return self._list(connection, grant_id, store, query, now, limits)
            matched = ORDER_PATH.fullmatch(resource)
            if matched is not None:
                if query.get("format") != "light":
                    return _refused(400)
                row = connection.execute(
                    "SELECT id, slug, method, currency, zone, created_at, updated_at FROM orders "
                    "WHERE store = ? AND id = ? AND deleted = 0",
                    (store, int(matched.group(1))),
                ).fetchone()
                if row is None:
                    return _refused(404)
                data = self._order_json(row)
                data["updated_at"] = _date(row[6], row[4])
                return _reply(200, {"status": 200, "success": True, "data": data}, limits)
            return _refused(404)

    @staticmethod
    def _order_json(row: tuple) -> dict[str, object]:
        order_id, slug, method, currency, zone, created, updated = row
        total: dict[str, object] = {"amount": 16.39}
        if currency is not None:
            total["currency"] = currency
        return {
            "id": order_id,
            "reference_id": 10_000 + order_id,
            "total": total,
            "date": _date(created, zone),
            "status": {
                "id": 566146469,
                "name": "Synthetic status",
                "slug": slug,
                "customized": {"id": 1, "name": "Synthetic status"},
            },
            "payment_method": method,
            "payment_methods": [
                {
                    "amount": "16.39",
                    "payment_method": method,
                    "transaction_reference": "synthetic-reference",
                }
            ],
            "is_pending_payment": False,
            "items": [{"name": "Synthetic item", "quantity": 1}],
            "customer": {
                "id": 1,
                "first_name": "Synthetic",
                "email": "buyer@example.invalid",
                "updated_at": _date(updated, zone),
            },
        }

    # GET /orders: pages read in sequence within the 15-minute window (section 2).
    def _list(
        self,
        connection: sqlite3.Connection,
        grant_id: int,
        store: str,
        query: Mapping[str, str],
        now: datetime,
        limits: Mapping[str, str],
    ) -> api.Reply:
        sort = query.get("sort_by", "id-desc")
        field, _, direction = sort.partition("-")
        if field not in ("id", "created_at", "updated_at") or direction not in ("asc", "desc"):
            return _refused(422)
        page_text, per_text = query.get("page", "1"), query.get("per_page", str(DEFAULT_PER_PAGE))
        if not (page_text.isdigit() and per_text.isdigit()) or int(page_text) < 1:
            return _refused(422)
        page, per_page = int(page_text), min(max(int(per_text), 1), MAX_PER_PAGE)
        filters = json.dumps(
            [query.get("from_date"), query.get("to_date"), per_page], separators=(",", ":")
        )
        listing = connection.execute(
            "SELECT page, started FROM listings WHERE grant_id = ? AND sort = ? AND filters = ?",
            (grant_id, sort, filters),
        ).fetchone()
        if page == 1:
            connection.execute(
                "INSERT INTO listings (grant_id, sort, filters, page, started) "
                "VALUES (?, ?, ?, 1, ?) ON CONFLICT (grant_id, sort, filters) DO UPDATE "
                "SET page = 1, started = excluded.started",
                (grant_id, sort, filters, now.isoformat()),
            )
        elif (
            listing is None
            or listing[0] not in (page - 1, page)
            or now - datetime.fromisoformat(listing[1]) > WINDOW
        ):
            return _reply(200, {"status": 200, "success": True, "data": []}, limits)
        else:
            connection.execute(
                "UPDATE listings SET page = ? WHERE grant_id = ? AND sort = ? AND filters = ?",
                (page, grant_id, sort, filters),
            )
        if self._behavior(connection, "sort") == "reversed":
            direction = "asc" if direction == "desc" else "desc"
        order = "DESC" if direction == "desc" else "ASC"
        rows = connection.execute(
            "SELECT id, slug, method, currency, zone, created_at, updated_at FROM orders "
            f"WHERE store = ? AND deleted = 0 ORDER BY {field} {order}, id {order}",
            (store,),
        ).fetchall()
        # from_date and to_date filter the creation date in the order's own zone.
        start, end = query.get("from_date"), query.get("to_date")
        if start or end:
            kept = []
            for row in rows:
                local = datetime.fromisoformat(row[5].replace("Z", "+00:00")).astimezone(
                    ZoneInfo(row[4] or "UTC")
                )
                day = local.date().isoformat()
                if (not start or day >= start) and (not end or day <= end):
                    kept.append(row)
            rows = kept
        total = len(rows)
        pages = math.ceil(total / per_page)
        chunk = rows[(page - 1) * per_page : page * per_page]
        following = None
        if page < pages:
            following = "https://api.salla.dev/admin/v2/orders?" + urlencode(
                {**dict(query), "page": str(page + 1)}
            )
        return _reply(
            200,
            {
                "status": 200,
                "success": True,
                "data": [self._order_json(row) for row in chunk],
                "pagination": {
                    "count": len(chunk),
                    "total": total,
                    "perPage": per_page,
                    "currentPage": page,
                    "totalPages": pages,
                    "links": {"next": following} if following else [],
                },
            },
            limits,
        )

    # --- reads and webhooks -----------------------------------------------------------------

    def fetch_page(
        self,
        access_token: str,
        *,
        stream: str,
        cursor: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> ProviderPage:
        return self._live.fetch_page(
            access_token, stream=stream, cursor=cursor, since=since, until=until
        )

    def verify_webhook(
        self, headers: Mapping[str, str], body: bytes, now: datetime
    ) -> WebhookDelivery:
        return api.verify_webhook(headers, body, [self.webhook_secret()])

    def verify_signed_request(self, signed_request: str, now: datetime) -> SignedRequest:
        raise WebhookRejected("signature_invalid")

    def verify_callback(self, query: tuple[tuple[str, str], ...], account: str) -> None:
        return None

    def confirm_deleted(
        self, access_token: str, *, stream: str, object_ids: tuple[str, ...]
    ) -> tuple[str, ...]:
        return ()

    def describe_account(self, access_token: str, account: str) -> AccountSnapshot:
        raise ProviderError(ErrorKind.PERMANENT, "no_named_account")

    def send_event(
        self,
        access_token: str,
        *,
        dataset: str,
        event: Mapping[str, object],
        test_event_code: str | None,
    ) -> DeliveryAnswer:
        raise ProviderError(ErrorKind.PERMANENT, "no_delivery")


__all__ = ["AUTHORIZE_BASE", "CLIENT_ID", "SyntheticSallaProvider"]
