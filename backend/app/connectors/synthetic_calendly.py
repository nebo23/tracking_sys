"""Synthetic twin of the Calendly bookings connection (specification 021-A4.1, D-122 WA-4).

It answers like app.connectors.calendly with made-up users kept in a SQLite file shared by the
API and the worker, and contacts nobody. Its consent page is stood in for by approve(), which
checks the S256 PKCE challenge and returns the code Calendly would send to the callback; the
subscriptions Connect creates are read back with subscriptions(), and sign() signs a delivery the
way Calendly does. Development and tests only.
"""

import hashlib
import hmac
import secrets
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from app.connectors.calendly import (
    CAPABILITY as LIVE,
)
from app.connectors.calendly import (
    SCOPES,
    CalendlyUser,
)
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
from app.connectors.synthetic import s256

AUTHORIZE_URL = "https://synthetic-calendly.invalid/oauth/authorize"
CODE_SECONDS = 60
ACCESS_SECONDS = 2 * 3600
OUTCOMES = {"ok", "rate_limited", "unauthorized", "retryable", "forbidden"}
CAPABILITY = Capability(
    provider="synthetic_calendly",
    version="synthetic-calendly-1",
    pkce=LIVE.pkce,
    refresh=LIVE.refresh,
    revocation_scope=LIVE.revocation_scope,
    scopes=LIVE.scopes,
    cost_unit=LIVE.cost_unit,
    daily_quota=LIVE.daily_quota,
    require_all_scopes=LIVE.require_all_scopes,
    intake=True,
)
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS codes (code TEXT PRIMARY KEY, challenge TEXT, account TEXT, "
    "label TEXT, expires_at TEXT, used INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS tokens (token TEXT PRIMARY KEY, kind TEXT, account TEXT, "
    "expires_at TEXT, revoked INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS subscriptions (uuid TEXT PRIMARY KEY, account TEXT, url TEXT, "
    "signing_key TEXT, events TEXT, scope TEXT)",
    "CREATE TABLE IF NOT EXISTS behaviors (name TEXT PRIMARY KEY, value TEXT)",
)
FAILURES = {
    "rate_limited": ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", 60),
    "unauthorized": ProviderError(ErrorKind.UNAUTHORIZED, "invalid_token"),
    "forbidden": ProviderError(ErrorKind.FORBIDDEN, "permission"),
    "retryable": ProviderError(ErrorKind.RETRYABLE, "unavailable"),
}


def _now() -> datetime:
    return datetime.now(UTC)


def user_uri(account: str) -> str:
    return f"https://api.calendly.com/users/{account}"


def organization_uri(account: str) -> str:
    return f"https://api.calendly.com/organizations/org-{account}"


# Calendly's signature of a delivery: t=<seconds>,v1=<hex HMAC-SHA256 of "t.body">.
def sign(body: bytes, key: str, at: int | None = None) -> str:
    stamp = str(int(_now().timestamp()) if at is None else at)
    digest = hmac.new(key.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return f"t={stamp},v1={digest}"


class SyntheticCalendlyProvider:
    capability = CAPABILITY

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        with self._transaction() as connection:
            for statement in SCHEMA:
                connection.execute(statement)

    def __repr__(self) -> str:
        return "SyntheticCalendlyProvider()"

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

    # Script the outcomes of the next API calls, comma-separated, consumed in order.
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

    # The subscriptions Connect created: (uuid, account, url, signing_key).
    def subscriptions(self) -> list[tuple[str, str, str, str]]:
        with self._transaction() as connection:
            return [
                (row[0], row[1], row[2], row[3])
                for row in connection.execute(
                    "SELECT uuid, account, url, signing_key FROM subscriptions ORDER BY uuid"
                )
            ]

    # Stand-in for Calendly's consent page: approve the authorization URL for one user.
    def approve(self, authorization_url: str, account: str, label: str | None = None) -> str:
        parts = urlsplit(authorization_url)
        if f"{parts.scheme}://{parts.netloc}{parts.path}" != AUTHORIZE_URL:
            raise ValueError("Not a synthetic Calendly authorization URL.")
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if query.get("code_challenge_method") != "S256" or not query.get("code_challenge"):
            raise ValueError("Calendly requires S256 PKCE.")
        code = "syn_cal_code_" + secrets.token_urlsafe(24)
        expires = (_now() + timedelta(seconds=CODE_SECONDS)).isoformat()
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO codes (code, challenge, account, label, expires_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (code, query["code_challenge"], account, label, expires),
            )
        return code

    # --- provider protocol ------------------------------------------------------------------

    def _issue(self, connection: sqlite3.Connection, account: str) -> tuple[str, str, datetime]:
        access = "syn_cal_at_" + secrets.token_urlsafe(32)
        refresh = "syn_cal_rt_" + secrets.token_urlsafe(32)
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
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": code_challenge or "",
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT challenge, account, label, expires_at, used FROM codes WHERE code = ?",
                (code,),
            ).fetchone()
            if (
                row is None
                or row[4]
                or datetime.fromisoformat(row[3]) < _now()
                or code_verifier is None
                or not secrets.compare_digest(row[0], s256(code_verifier))
            ):
                raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")
            connection.execute("UPDATE codes SET used = 1 WHERE code = ?", (code,))
            access, refresh, expires_at = self._issue(connection, row[1])
        return TokenGrant(access, refresh, expires_at, SCOPES, row[1], row[2], "user")

    # A refresh revokes the refresh token it used (rotation).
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
        with self._transaction() as connection:
            connection.execute("UPDATE tokens SET revoked = 1 WHERE token = ?", (token,))
        return "done"

    # The scripted outcome of this call, consumed in a transaction of its own, so a scripted
    # failure is used up even though the call's own transaction then rolls back.
    def _scripted(self) -> None:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT value FROM behaviors WHERE name = 'api_script'"
            ).fetchone()
            items = [item for item in (row[0] if row else "").split(",") if item]
            if items:
                connection.execute(
                    "UPDATE behaviors SET value = ? WHERE name = 'api_script'",
                    (",".join(items[1:]),),
                )
        if items and items[0] in FAILURES:
            raise FAILURES[items[0]]

    def _account(self, connection: sqlite3.Connection, token: str) -> str:
        found = connection.execute(
            "SELECT account, expires_at FROM tokens WHERE token = ? AND kind = 'access' "
            "AND revoked = 0",
            (token,),
        ).fetchone()
        if found is None or datetime.fromisoformat(found[1]) <= _now():
            raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_token")
        return found[0]

    def current_user(self, access_token: str) -> CalendlyUser:
        self._scripted()
        with self._transaction() as connection:
            account = self._account(connection, access_token)
        return CalendlyUser(user_uri(account), organization_uri(account))

    def create_subscription(
        self, access_token: str, user: CalendlyUser, url: str, signing_key: str
    ) -> str:
        self._scripted()
        with self._transaction() as connection:
            account = self._account(connection, access_token)
            if user.user_uri != user_uri(account):
                raise ProviderError(ErrorKind.FORBIDDEN, "permission")
            if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
                raise ProviderError(ErrorKind.PERMANENT, "rejected")
            taken = connection.execute(
                "SELECT 1 FROM subscriptions WHERE url = ?", (url,)
            ).fetchone()
            if taken is not None:
                raise ProviderError(ErrorKind.PERMANENT, "subscription_exists")
            uuid = "sub-" + secrets.token_hex(12)
            connection.execute(
                "INSERT INTO subscriptions (uuid, account, url, signing_key, events, scope) "
                "VALUES (?, ?, ?, ?, 'invitee.created,invitee.canceled', 'user')",
                (uuid, account, url, signing_key),
            )
        return uuid

    def delete_subscription(self, access_token: str, subscription: str) -> bool:
        self._scripted()
        with self._transaction() as connection:
            self._account(connection, access_token)
            connection.execute("DELETE FROM subscriptions WHERE uuid = ?", (subscription,))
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
