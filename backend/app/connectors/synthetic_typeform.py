"""Synthetic twin of the Typeform forms connection (specification 021-A3.2, D-122 WA-2).

It answers like app.connectors.typeform with made-up accounts and forms kept in a SQLite file
shared by the API and the worker, and contacts nobody. Its consent page is stood in for by
approve(), which returns the code Typeform would send to the callback; forms are defined by
define_form(), and the webhooks Connect registers are read back with webhooks(). A synthetic
webhook can also sign a submission the way Typeform does (sign()). Development and tests only.
"""

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from app.connectors.contracts import (
    AccountSnapshot,
    Capability,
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
from app.connectors.typeform import (
    CAPABILITY as LIVE,
)
from app.connectors.typeform import (
    FORM_PAGE,
    SCOPES,
    FormDetail,
    FormItem,
    valid_form_id,
)

AUTHORIZE_URL = "https://synthetic-typeform.invalid/oauth/authorize"
CODE_SECONDS = 60
ACCESS_SECONDS = 7 * 86400
OUTCOMES = {"ok", "rate_limited", "unauthorized", "retryable", "forbidden"}
CAPABILITY = Capability(
    provider="synthetic_typeform",
    version="synthetic-typeform-1",
    pkce=LIVE.pkce,
    refresh=LIVE.refresh,
    revocation_scope=LIVE.revocation_scope,
    scopes=LIVE.scopes,
    cost_unit=LIVE.cost_unit,
    daily_quota=LIVE.daily_quota,
    require_all_scopes=LIVE.require_all_scopes,
    authorization_check_days=LIVE.authorization_check_days,
    buckets=LIVE.buckets,
    intake=True,
)
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS codes (code TEXT PRIMARY KEY, account TEXT, label TEXT, "
    "expires_at TEXT, used INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS tokens (token TEXT PRIMARY KEY, kind TEXT, account TEXT, "
    "expires_at TEXT, revoked INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS forms (form_id TEXT PRIMARY KEY, account TEXT, title TEXT, "
    "hidden TEXT, region TEXT)",
    "CREATE TABLE IF NOT EXISTS webhooks (form_id TEXT, tag TEXT, url TEXT, secret TEXT, "
    "enabled INTEGER, PRIMARY KEY (form_id, tag))",
    "CREATE TABLE IF NOT EXISTS behaviors (name TEXT PRIMARY KEY, value TEXT)",
    "CREATE TABLE IF NOT EXISTS calls (seq INTEGER PRIMARY KEY, operation TEXT, outcome TEXT)",
)
FAILURES = {
    "rate_limited": ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", 60),
    "unauthorized": ProviderError(ErrorKind.UNAUTHORIZED, "invalid_token"),
    "forbidden": ProviderError(ErrorKind.FORBIDDEN, "permission"),
    "retryable": ProviderError(ErrorKind.RETRYABLE, "unavailable"),
}


def _now() -> datetime:
    return datetime.now(UTC)


# Typeform's signature of a delivery: sha256= and the base64 HMAC-SHA256 of the raw body.
def sign(body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).digest()
    return "sha256=" + base64.b64encode(digest).decode()


class SyntheticTypeformProvider:
    capability = CAPABILITY

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        with self._transaction() as connection:
            for statement in SCHEMA:
                connection.execute(statement)

    def __repr__(self) -> str:
        return "SyntheticTypeformProvider()"

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.execute("COMMIT")
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    # --- test controls ----------------------------------------------------------------------

    # Script the outcomes of the next forms or webhook calls, comma-separated, consumed in order.
    def set_behavior(self, name: str, value: str) -> None:
        if name != "api_script" or not all(
            item in OUTCOMES for item in filter(None, value.split(","))
        ):
            raise ValueError("Unknown synthetic behavior.")
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO behaviors (name, value) VALUES (?, ?) "
                "ON CONFLICT (name) DO UPDATE SET value = excluded.value",
                (name, value),
            )

    # A form of an account; hidden lists its hidden field names; region "eu" stands for the EU
    # Responses Data Center, which Connect does not support.
    def define_form(
        self,
        account: str,
        form_id: str,
        title: str = "Synthetic lead form",
        *,
        hidden: tuple[str, ...] = ("ts_ref",),
        region: str = "default",
    ) -> None:
        if not valid_form_id(form_id) or region not in {"default", "eu"}:
            raise ValueError("Invalid synthetic form.")
        with self._transaction() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO forms (form_id, account, title, hidden, region) "
                "VALUES (?, ?, ?, ?, ?)",
                (form_id, account, title, json.dumps(list(hidden)), region),
            )

    # The webhooks registered on a form: (tag, url, secret, enabled).
    def webhooks(self, form_id: str) -> list[tuple[str, str, str, bool]]:
        with self._transaction() as connection:
            return [
                (row[0], row[1], row[2], bool(row[3]))
                for row in connection.execute(
                    "SELECT tag, url, secret, enabled FROM webhooks WHERE form_id = ? ORDER BY tag",
                    (form_id,),
                )
            ]

    def calls(self) -> list[tuple[str, str]]:
        with self._transaction() as connection:
            return [
                (row[0], row[1])
                for row in connection.execute("SELECT operation, outcome FROM calls ORDER BY seq")
            ]

    # Stand-in for Typeform's consent page: approve the authorization URL for one account.
    def approve(self, authorization_url: str, account: str, label: str | None = None) -> str:
        parts = urlsplit(authorization_url)
        if f"{parts.scheme}://{parts.netloc}{parts.path}" != AUTHORIZE_URL:
            raise ValueError("Not a synthetic Typeform authorization URL.")
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if set(query.get("scope", "").split()) != set(SCOPES):
            raise ValueError("The synthetic Typeform app expects its scopes.")
        code = "syn_tf_code_" + secrets.token_urlsafe(24)
        expires = (_now() + timedelta(seconds=CODE_SECONDS)).isoformat()
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO codes (code, account, label, expires_at) VALUES (?, ?, ?, ?)",
                (code, account, label, expires),
            )
        return code

    # --- provider protocol ------------------------------------------------------------------

    def _issue(self, connection: sqlite3.Connection, account: str) -> tuple[str, str, datetime]:
        access = "syn_tf_at_" + secrets.token_urlsafe(32)
        refresh = "syn_tf_rt_" + secrets.token_urlsafe(32)
        expires_at = _now() + timedelta(seconds=ACCESS_SECONDS)
        connection.execute(
            "INSERT INTO tokens (token, kind, account, expires_at) VALUES (?, 'access', ?, ?)",
            (access, account, expires_at.isoformat()),
        )
        connection.execute(
            "INSERT INTO tokens (token, kind, account, expires_at) VALUES (?, 'refresh', ?, '')",
            (refresh, account),
        )
        return access, refresh, expires_at

    def authorization_url(
        self,
        *,
        state: str,
        code_challenge: str | None,
        redirect_uri: str,
        scopes: tuple[str, ...],
    ) -> str:
        query = {
            "client_id": "tracking-synthetic",
            "redirect_uri": redirect_uri,
            "scope": " ".join(scopes),
            "state": state,
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT account, label, expires_at, used FROM codes WHERE code = ?", (code,)
            ).fetchone()
            if row is None or row[3] or datetime.fromisoformat(row[2]) < _now():
                raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")
            connection.execute("UPDATE codes SET used = 1 WHERE code = ?", (code,))
            access, refresh, expires_at = self._issue(connection, row[0])
        return TokenGrant(access, refresh, expires_at, SCOPES, row[0], row[1], "account")

    # A refresh invalidates the refresh token it used (rotation).
    def refresh(self, refresh_token: str) -> TokenGrant:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT account FROM tokens WHERE token = ? AND kind = 'refresh' AND revoked = 0",
                (refresh_token,),
            ).fetchone()
            if row is None:
                raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")
            connection.execute("UPDATE tokens SET revoked = 1 WHERE token = ?", (refresh_token,))
            access, refresh, expires_at = self._issue(connection, row[0])
        return TokenGrant(access, refresh, expires_at, SCOPES, "")

    def revoke(self, token: str, kind: str) -> RevocationOutcome:
        return "unsupported"

    # The account of a live access token, after the scripted outcome of this call.
    def _account(self, connection: sqlite3.Connection, token: str, operation: str) -> str:
        row = connection.execute("SELECT value FROM behaviors WHERE name = 'api_script'").fetchone()
        items = [item for item in (row[0] if row else "").split(",") if item]
        outcome = items[0] if items else "ok"
        if items:
            connection.execute(
                "UPDATE behaviors SET value = ? WHERE name = 'api_script'", (",".join(items[1:]),)
            )
        connection.execute(
            "INSERT INTO calls (operation, outcome) VALUES (?, ?)", (operation, outcome)
        )
        if outcome in FAILURES:
            raise FAILURES[outcome]
        found = connection.execute(
            "SELECT account, expires_at FROM tokens WHERE token = ? AND kind = 'access' "
            "AND revoked = 0",
            (token,),
        ).fetchone()
        if found is None or datetime.fromisoformat(found[1]) <= _now():
            raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_token")
        return found[0]

    def list_forms(self, access_token: str) -> tuple[FormItem, ...]:
        with self._transaction() as connection:
            account = self._account(connection, access_token, "list_forms")
            rows = connection.execute(
                "SELECT form_id, title FROM forms WHERE account = ? ORDER BY form_id LIMIT ?",
                (account, FORM_PAGE * 5),
            ).fetchall()
        return tuple(FormItem(row[0], row[1]) for row in rows)

    def form(self, access_token: str, form_id: str) -> FormDetail | None:
        with self._transaction() as connection:
            account = self._account(connection, access_token, "form")
            row = connection.execute(
                "SELECT title, hidden, region FROM forms WHERE form_id = ? AND account = ?",
                (form_id, account),
            ).fetchone()
        if row is None:
            return None
        return FormDetail(form_id, row[0], tuple(json.loads(row[1])), row[2])

    def put_webhook(self, access_token: str, form_id: str, tag: str, url: str, secret: str) -> None:
        with self._transaction() as connection:
            account = self._account(connection, access_token, "put_webhook")
            owned = connection.execute(
                "SELECT 1 FROM forms WHERE form_id = ? AND account = ?", (form_id, account)
            ).fetchone()
            if owned is None:
                raise ProviderError(ErrorKind.PERMANENT, "rejected")
            if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
                raise ProviderError(ErrorKind.PERMANENT, "rejected")
            connection.execute(
                "INSERT INTO webhooks (form_id, tag, url, secret, enabled) VALUES (?, ?, ?, ?, 1) "
                "ON CONFLICT (form_id, tag) DO UPDATE SET url = excluded.url, "
                "secret = excluded.secret, enabled = 1",
                (form_id, tag, url, secret),
            )

    def delete_webhook(self, access_token: str, form_id: str, tag: str) -> bool:
        with self._transaction() as connection:
            self._account(connection, access_token, "delete_webhook")
            connection.execute("DELETE FROM webhooks WHERE form_id = ? AND tag = ?", (form_id, tag))
        return True

    def fetch_page(
        self,
        access_token: str,
        *,
        stream: str,
        cursor: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> ProviderPage:
        raise ProviderError(ErrorKind.PERMANENT, "no_stream")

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
