"""Zid-shaped synthetic store provider for local development and tests (021-B2.2, D-145).

It reproduces the shapes that Zid's documentation describes (fact sheet
specs/021-growth-backlog/fact-sheet-021-b2-2-zid.md, read 2026-12-09 and 2026-12-12), never the
live service:

- Authorization: the stand-in consent page (under the reserved .invalid domain) answers with a
  code and the state. The token answer carries the authorization, the manager token and a
  refresh token, and names no scope. A refresh rotates all three and revokes the old refresh
  token.
- The Merchant API: GET /v1/managers/account/store and GET /v1/managers/store/orders, whose
  dates carry no zone and whose filter takes instants. Answers carry fields that Connect never
  keeps (customer, totals, the store's contacts).
- Errors: Zid's envelope with Arabic descriptions, so that nothing depends on them. The behavior
  "session" makes every Merchant API call answer one of the documented refusals, and the list
  reads follow a script of outcomes as for the 009 provider.

What the pages do not state can be turned either way: the zone the dates are written in
("dates"), and a filter that honours only the date ("filter").

answer() is the HTTP stand-in for Zid's two hosts; the provider methods delegate to the live
adapter (app.connectors.zid) with answer() as its transport, so the twin runs the live code.
State lives in its own SQLite file, shared by the API and the worker, through the storage of the
009 synthetic provider. Behaviors and the define methods are test controls.
"""

import json
import secrets
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, urlsplit
from zoneinfo import ZoneInfo

from app.commerce import zid_api as api
from app.commerce.salla_api import Reply, iso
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
from app.connectors.synthetic import CODE_SECONDS, FETCH_OUTCOMES, SyntheticProvider, _digest, _now
from app.connectors.zid import ZidProvider

CLIENT_ID = "synthetic-zid-client-0001"
AUTHORIZE_BASE = "https://synthetic-zid.invalid/oauth/authorize"
ACCESS_SECONDS = 94_608_000
REFRESH_SECONDS = 365 * 86400
BOUND = "%Y-%m-%dT%H:%M:%S.%f%z"
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS stores (id TEXT PRIMARY KEY, title TEXT, zone TEXT, "
    "installed INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS orders (store TEXT, id INTEGER, status TEXT, method TEXT, "
    "currency TEXT, created_at TEXT, updated_at TEXT, raw TEXT, PRIMARY KEY (store, id))",
    "CREATE TABLE IF NOT EXISTS api_reads (seq INTEGER PRIMARY KEY, resource TEXT, query TEXT)",
)
# The documented refusals of a Merchant API call (section 4): status and message.code.
REFUSALS = {
    "expired": (401, "ERROR_SESSION_INVALID"),
    "scope_missing": (401, None),
    "consent_pending": (403, "APP_PERMISSIONS_PENDING_APPROVAL"),
    "permission_removed": (403, "APP_PERMISSION_REMOVED"),
    "inactive": (403, "SUBSCRIPTION_NOT_ACTIVE"),
    "store_missing": (404, "ERROR_SESSION_INVALID"),
}
OUTCOMES = {
    "unauthorized": (401, "ERROR_SESSION_INVALID"),
    "forbidden": (403, "SUBSCRIPTION_NOT_ACTIVE"),
    "retryable": (503, "MSG_HIDDEN"),
    "permanent": (422, "ERROR_POPUP_OK"),
}
BEHAVIORS = {
    "exchange": {"ok", "retryable"},
    "refresh": {"ok", "invalid_grant", "invalid_request", "retryable"},
    "fetch": FETCH_OUTCOMES,
    "session": {"ok", *REFUSALS},
    "orders_scope": {"ok", "missing"},
    "dates": {"ok", "utc"},
    "filter": {"ok", "day_only"},
}


def _envelope(code: str | None) -> dict[str, object]:
    return {
        "status": "error",
        "message": {"type": "error", "code": code, "name": "عذراً", "description": "طلب مرفوض"},
    }


def _refused(status: int, code: str | None = None, retry_after: str | None = None) -> Reply:
    return Reply(status, _envelope(code), {"retry-after": retry_after} if retry_after else {})


class SyntheticZidProvider(SyntheticProvider):
    def __init__(self, path: Path, redirect_uri: str) -> None:
        super().__init__(path)
        with self._transaction() as connection:
            for statement in SCHEMA:
                connection.execute(statement)
            connection.execute(
                "INSERT OR IGNORE INTO behaviors (name, value) VALUES ('client_secret', ?)",
                (secrets.token_urlsafe(32),),
            )
        self._live = ZidProvider(
            CLIENT_ID,
            self.client_secret(),
            redirect_uri,
            transport=self.answer,
            clock=self.now,
            pause=lambda seconds: None,
            provider="synthetic_zid",
            version="synthetic-zid-1",
        )
        self.capability = self._live.capability

    def __repr__(self) -> str:
        return "SyntheticZidProvider()"

    def client_secret(self) -> str:
        with self._transaction() as connection:
            return self._behavior(connection, "client_secret")

    def now(self) -> datetime:
        with self._transaction() as connection:
            clock = self._behavior(connection, "clock")
        return _now() if clock == "ok" else datetime.fromisoformat(clock)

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

    def define_store(
        self, store_id: str, *, title: str = "Synthetic Zid Store", zone: str = "Asia/Riyadh"
    ) -> str:
        if api.STORE_ID.fullmatch(store_id) is None:
            raise ValueError("Invalid synthetic store.")
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO stores (id, title, zone) VALUES (?, ?, ?) ON CONFLICT (id) DO UPDATE "
                "SET title = excluded.title, zone = excluded.zone",
                (store_id, title, zone),
            )
        return store_id

    # An order of the store. raw replaces fields of its list entry, for the unusual answers.
    def add_order(
        self,
        store: str,
        order_id: int,
        *,
        created_at: datetime,
        updated_at: datetime | None = None,
        status: str = "paid",
        method: str = "zidpay",
        currency: str | None = "SAR",
        raw: Mapping[str, object] | None = None,
    ) -> str:
        with self._transaction() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO orders (store, id, status, method, currency, created_at, "
                "updated_at, raw) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    store,
                    order_id,
                    status,
                    method,
                    currency,
                    iso(created_at),
                    iso(updated_at or created_at),
                    json.dumps(dict(raw or {})),
                ),
            )
        return api.order_ref(order_id)

    # Test control for load cases: `count` orders numbered from `first`, created and updated
    # evenly between start and end, written in one transaction.
    def add_orders(
        self, store: str, first: int, count: int, *, start: datetime, end: datetime
    ) -> None:
        step = (end - start) / max(count, 1)
        moments = [iso(start + step * index) for index in range(count)]
        with self._transaction() as connection:
            connection.executemany(
                "INSERT INTO orders (store, id, status, method, currency, created_at, updated_at, "
                "raw) VALUES (?, ?, 'paid', 'zidpay', 'SAR', ?, ?, '{}')",
                [(store, first + index, at, at) for index, at in enumerate(moments)],
            )

    # Test control standing in for the store's owner removing the app in Zid: every grant of the
    # store ends, and its refresh tokens with it.
    def uninstall(self, store: str) -> None:
        with self._transaction() as connection:
            connection.execute("UPDATE stores SET installed = 0 WHERE id = ?", (store,))
            connection.execute("UPDATE grants SET revoked = 1 WHERE account = ?", (store,))

    # Test inspection: the resource and query of every Merchant API read in order.
    def api_reads(self) -> list[tuple[str, dict[str, str]]]:
        with self._transaction() as connection:
            rows = connection.execute(
                "SELECT resource, query FROM api_reads ORDER BY seq"
            ).fetchall()
        return [(row[0], json.loads(row[1])) for row in rows]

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

    # Stand-in for Zid's consent page: a user of the store activates the app (or declines).
    # Returns the callback query.
    def approve(
        self, authorization_url: str, *, store: str, approved: bool = True
    ) -> list[tuple[str, str]]:
        parts = urlsplit(authorization_url)
        if f"{parts.scheme}://{parts.netloc}{parts.path}" != AUTHORIZE_BASE:
            raise ValueError("Not a synthetic Zid authorization URL.")
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if query.get("client_id") != CLIENT_ID or query.get("response_type") != "code":
            raise ValueError("The synthetic Zid provider expects an authorization code request.")
        state = query.get("state", "")
        if not approved:
            return [("error", "access_denied"), ("state", state)]
        code = "szd_code_" + secrets.token_urlsafe(24)
        with self._transaction() as connection:
            found = connection.execute("SELECT title FROM stores WHERE id = ?", (store,)).fetchone()
            if found is None:
                raise ValueError("Unknown synthetic store.")
            connection.execute(
                "INSERT INTO codes (digest, challenge, redirect_uri, scopes, account, label, kind, "
                "expires_at) VALUES (?, '', ?, '', ?, ?, NULL, ?)",
                (
                    _digest(code),
                    query.get("redirect_uri", ""),
                    store,
                    found[0],
                    (_now() + timedelta(seconds=CODE_SECONDS)).isoformat(),
                ),
            )
        return [("code", code), ("state", state)]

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

    # Answer one request to oauth.zid.sa or api.zid.sa as Zid would. Usable as the live adapter's
    # transport in tests; nothing is contacted.
    def answer(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        parts = urlsplit(url)
        named = {name.lower(): value for name, value in headers.items()}
        if url == api.TOKEN_URL and method == "POST":
            return self._token_answer(body or b"")
        prefix = "/v1/"
        if (
            parts.scheme == "https"
            and parts.netloc == "api.zid.sa"
            and parts.path.startswith(prefix)
            and method == "GET"
        ):
            return self._api_answer(
                parts.path[len(prefix) :],
                dict(parse_qsl(parts.query, keep_blank_values=True)),
                named,
            )
        return _refused(404)

    def _token_answer(self, body: bytes) -> Reply:
        form = dict(parse_qsl(body.decode(errors="replace")))
        with self._transaction() as connection:
            exchanging = form.get("grant_type") == "authorization_code"
            operation = "exchange" if exchanging else "refresh"
            behavior = self._behavior(connection, operation)
            if behavior == "retryable":
                self._call(connection, operation, "retryable")
                return _refused(503, "MSG_HIDDEN")
            if behavior == "invalid_request":
                # The second documented shape, an RFC 6749 body.
                self._call(connection, operation, "invalid_request")
                return Reply(400, {"error": "invalid_request", "error_description": "مرفوض"})
            grant = None
            if (
                form.get("client_id") == CLIENT_ID
                and form.get("client_secret") == self._behavior(connection, "client_secret")
                and behavior == "ok"
            ):
                grant = (self._exchanged if exchanging else self._refreshed)(connection, form)
            if grant is None:
                self._call(connection, operation, "invalid_grant")
                return _refused(400)
            self._call(connection, operation, "ok")
            return Reply(200, self._tokens(connection, grant))

    def _tokens(self, connection: sqlite3.Connection, grant: int) -> dict[str, object]:
        values = {
            kind: self._issue(connection, grant, kind, seconds)[0]
            for kind, seconds in (
                ("authorization", ACCESS_SECONDS),
                ("access_token", ACCESS_SECONDS),
                ("refresh_token", REFRESH_SECONDS),
            )
        }
        return {"token_type": "Bearer", "expires_in": ACCESS_SECONDS, **values}

    def _exchanged(self, connection: sqlite3.Connection, form: Mapping[str, str]) -> int | None:
        digest = _digest(form.get("code", ""))
        row = connection.execute(
            "SELECT redirect_uri, account, label, expires_at, used FROM codes WHERE digest = ?",
            (digest,),
        ).fetchone()
        connection.execute("UPDATE codes SET used = 1 WHERE digest = ?", (digest,))
        if (
            row is None
            or row[4]
            or row[0] != form.get("redirect_uri")
            or datetime.fromisoformat(row[3]) <= _now()
        ):
            return None
        connection.execute("UPDATE stores SET installed = 1 WHERE id = ?", (row[1],))
        return connection.execute(
            "INSERT INTO grants (account, label, scopes) VALUES (?, ?, '')", (row[1], row[2])
        ).lastrowid

    # A refresh ends the old refresh token.
    def _refreshed(self, connection: sqlite3.Connection, form: Mapping[str, str]) -> int | None:
        token = form.get("refresh_token", "")
        found = self._grant(connection, token, "refresh_token")
        if found is None or found[1] or not form.get("redirect_uri"):
            return None
        connection.execute("DELETE FROM tokens WHERE digest = ?", (_digest(token),))
        return found[0]

    # The store of a valid token pair: both tokens must belong to one grant that has not ended.
    def _store_of(self, connection: sqlite3.Connection, headers: Mapping[str, str]) -> tuple | None:
        bearer = headers.get("authorization", "").removeprefix("Bearer ")
        first = self._grant(connection, bearer, "authorization")
        second = self._grant(connection, headers.get("x-manager-token", ""), "access_token")
        if first is None or second is None or first[0] != second[0] or first[1]:
            return None
        return connection.execute(
            "SELECT s.id, s.title, s.zone FROM stores s JOIN grants g ON g.account = s.id "
            "WHERE g.id = ? AND s.installed = 1",
            (first[0],),
        ).fetchone()

    def _api_answer(
        self, resource: str, query: Mapping[str, str], headers: Mapping[str, str]
    ) -> Reply:
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO api_reads (resource, query) VALUES (?, ?)",
                (resource, json.dumps(dict(query), sort_keys=True)),
            )
            listing = resource == api.ORDERS_RESOURCE
            # The connect probe asks for one order and takes nothing from the script.
            if listing and query.get("per_page") != "1":
                outcome, seconds = self._read_outcome(connection)
                self._call(connection, "fetch", outcome, query.get("page"))
                if outcome == "rate_limited":
                    return _refused(429, "MSG_HIDDEN", str(seconds or 60))
                if outcome != "ok":
                    return _refused(*OUTCOMES[outcome])
            session = self._behavior(connection, "session")
            if session != "ok":
                return _refused(*REFUSALS[session])
            store = self._store_of(connection, headers)
            if store is None:
                return _refused(401, api.SESSION_INVALID)
            if resource == api.STORE_RESOURCE:
                return Reply(
                    200,
                    {
                        "status": "object",
                        "store": {
                            "id": int(store[0]),
                            "uuid": "00000000-0000-4000-8000-000000000000",
                            "title": store[1],
                            "phone": "+966500000000",
                            "email": "owner@example.invalid",
                            "url": "https://synthetic-zid.invalid/store",
                            "timezone": store[2],
                        },
                        "message": {"type": "object", "code": None},
                    },
                )
            if listing:
                if self._behavior(connection, "orders_scope") == "missing":
                    return _refused(401)
                return self._list(connection, store, query)
            return _refused(404)

    def _order_json(self, store: tuple, row: tuple, zone: ZoneInfo | None) -> dict[str, object]:
        order_id, status, method, currency, created, updated, raw = row

        def wall(value: str) -> str:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return moment.astimezone(zone or UTC).strftime("%Y-%m-%d %H:%M:%S")

        return {
            "id": order_id,
            "code": f"SYN{order_id}",
            "store_id": int(store[0]),
            "order_total": "124.15",
            "transaction_amount": 124.1499994817,
            "currency_code": currency,
            "payment_status": status,
            "payment": {"method": {"name": "طريقة", "code": method}, "invoice": []},
            "order_status": {"code": "new", "name": "جديد"},
            "customer": {"id": 1, "name": "Synthetic", "email": "buyer@example.invalid"},
            "created_at": wall(created),
            "updated_at": wall(updated),
            **json.loads(raw),
        }

    # GET /v1/managers/store/orders: the filter by an instant, its sort by creation time and the
    # pages by number.
    def _list(
        self, connection: sqlite3.Connection, store: tuple, query: Mapping[str, str]
    ) -> Reply:
        page, size = query.get("page", ""), query.get("per_page", "")
        field = query.get("date_attribute", "created_at")
        if (
            not (page.isdigit() and size.isdigit() and int(page) >= 1 and 1 <= int(size) <= 100)
            or field not in ("created_at", "updated_at")
            or query.get("order_by", "created_at") != "created_at"
            or query.get("sort_by", "asc") not in ("asc", "desc")
        ):
            return _refused(422, "ERROR_POPUP_OK")
        bounds = [query.get("date_from"), query.get("date_to")]
        try:
            start, end = (
                iso(datetime.strptime(bound, BOUND)) if bound else None for bound in bounds
            )
        except ValueError:
            return _refused(422, "ERROR_POPUP_OK")
        if self._behavior(connection, "filter") == "day_only":
            start = start[:10] + "T00:00:00Z" if start else None
            end = end[:10] + "T23:59:59Z" if end else None
        conditions, values = ["store = ?"], [store[0]]
        for sign, bound in ((">=", start), ("<=", end)):
            if bound is not None:
                conditions.append(f"{field} {sign} ?")
                values.append(bound)
        where = " AND ".join(conditions)
        order = query.get("sort_by", "asc").upper()
        count = f"SELECT count(*) FROM orders WHERE {where}"
        total = connection.execute(count, values).fetchone()[0]
        rows = connection.execute(
            "SELECT id, status, method, currency, created_at, updated_at, raw FROM orders "
            f"WHERE {where} ORDER BY created_at {order}, id {order} LIMIT ? OFFSET ?",
            (*values, int(size), (int(page) - 1) * int(size)),
        ).fetchall()
        zone = None if self._behavior(connection, "dates") == "utc" else ZoneInfo(store[2])
        return Reply(
            200,
            {
                "status": "object",
                "orders": [self._order_json(store, row, zone) for row in rows],
                "grand_total": total,
                "total_order_count": total,
                "message": {"type": "object", "code": None},
            },
        )

    # --- reads ------------------------------------------------------------------------------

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
        raise WebhookRejected("signature_invalid")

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


__all__ = ["AUTHORIZE_BASE", "CLIENT_ID", "SyntheticZidProvider"]
