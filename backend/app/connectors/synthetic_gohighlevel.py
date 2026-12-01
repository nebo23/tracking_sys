"""Synthetic twin of the HighLevel CRM connection (specification 021-A4.2, D-122 WA-5).

It answers like app.connectors.gohighlevel with made-up locations, opportunities and appointments
kept in a SQLite file shared by the API and the worker, and contacts nobody. Its install page is
stood in for by approve(), which returns the code HighLevel would send to the callback (a Company
install can be chosen to check the refusal); put_opportunity() and put_appointment() change the
objects that the read-through answers, and sign() signs a delivery with the twin's own Ed25519
key the way HighLevel signs with its key. That key is derived from a fixed public seed: it proves
nothing outside development and tests, and the webhook route accepts it only while the synthetic
providers are configured, and only for a source of a synthetic connection.
"""

import base64
import hashlib
import secrets
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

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
from app.connectors.gohighlevel import CAPABILITY as LIVE
from app.connectors.gohighlevel import SCOPES, Appointment, Opportunity, identifier

AUTHORIZE_URL = "https://synthetic-gohighlevel.invalid/oauth/chooselocation"
CODE_SECONDS = 300
ACCESS_SECONDS = 24 * 3600
OUTCOMES = {"ok", "rate_limited", "unauthorized", "retryable", "forbidden"}
# A public seed, not a secret: deliveries signed with this key are synthetic by definition.
SEED = hashlib.sha256(b"connect-synthetic-gohighlevel-webhook-key-v1").digest()
CAPABILITY = Capability(
    provider="synthetic_gohighlevel",
    version="synthetic-gohighlevel-1",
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
    "CREATE TABLE IF NOT EXISTS codes (code TEXT PRIMARY KEY, account TEXT, label TEXT, "
    "user_type TEXT, expires_at TEXT, used INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS tokens (token TEXT PRIMARY KEY, kind TEXT, account TEXT, "
    "expires_at TEXT, revoked INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS opportunities (id TEXT PRIMARY KEY, location TEXT, "
    "pipeline TEXT, stage TEXT, status TEXT)",
    "CREATE TABLE IF NOT EXISTS appointments (id TEXT PRIMARY KEY, location TEXT, "
    "calendar TEXT, status TEXT, start_at TEXT, end_at TEXT)",
    "CREATE TABLE IF NOT EXISTS behaviors (name TEXT PRIMARY KEY, value TEXT)",
)
FAILURES = {
    "rate_limited": ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", 10),
    "unauthorized": ProviderError(ErrorKind.UNAUTHORIZED, "invalid_token"),
    "forbidden": ProviderError(ErrorKind.FORBIDDEN, "permission"),
    "retryable": ProviderError(ErrorKind.RETRYABLE, "unavailable"),
}


def _now() -> datetime:
    return datetime.now(UTC)


def private_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(SEED)


def public_key() -> Ed25519PublicKey:
    return private_key().public_key()


# The X-GHL-Signature of a delivery: the base64 Ed25519 signature of the exact body.
def sign(body: bytes) -> str:
    return base64.b64encode(private_key().sign(body)).decode()


class SyntheticGoHighLevelProvider:
    capability = CAPABILITY

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        with self._transaction() as connection:
            for statement in SCHEMA:
                connection.execute(statement)

    def __repr__(self) -> str:
        return "SyntheticGoHighLevelProvider()"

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

    # Stand-in for HighLevel's install page: approve the install link for one location, or for a
    # whole agency (user_type "Company"), whose token Connect refuses.
    def approve(
        self,
        authorization_url: str,
        account: str,
        label: str | None = None,
        user_type: str = "Location",
    ) -> str:
        parts = urlsplit(authorization_url)
        if f"{parts.scheme}://{parts.netloc}{parts.path}" != AUTHORIZE_URL:
            raise ValueError("Not a synthetic HighLevel install link.")
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if not query.get("state") or "code_challenge" in query:
            raise ValueError("HighLevel installs carry state and no PKCE.")
        if identifier(account) is None or user_type not in {"Location", "Company"}:
            raise ValueError("A synthetic location ID is 1-64 letters and digits.")
        code = "syn_ghl_code_" + secrets.token_urlsafe(24)
        expires = (_now() + timedelta(seconds=CODE_SECONDS)).isoformat()
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO codes (code, account, label, user_type, expires_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (code, account, label, user_type, expires),
            )
        return code

    # Create or change an opportunity of a location (the CRM side of a test).
    def put_opportunity(
        self, location: str, opportunity_id: str, pipeline: str, stage: str, status: str = "open"
    ) -> None:
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO opportunities (id, location, pipeline, stage, status) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET "
                "location = excluded.location, pipeline = excluded.pipeline, "
                "stage = excluded.stage, status = excluded.status",
                (opportunity_id, location, pipeline, stage, status),
            )

    def put_appointment(
        self,
        location: str,
        appointment_id: str,
        status: str = "confirmed",
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        calendar: str = "cal1",
    ) -> None:
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO appointments (id, location, calendar, status, start_at, end_at) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET "
                "location = excluded.location, calendar = excluded.calendar, "
                "status = excluded.status, start_at = excluded.start_at, end_at = excluded.end_at",
                (
                    appointment_id,
                    location,
                    calendar,
                    status,
                    start_at.isoformat() if start_at else None,
                    end_at.isoformat() if end_at else None,
                ),
            )

    def delete_object(self, object_id: str) -> None:
        with self._transaction() as connection:
            connection.execute("DELETE FROM opportunities WHERE id = ?", (object_id,))
            connection.execute("DELETE FROM appointments WHERE id = ?", (object_id,))

    # --- provider protocol ------------------------------------------------------------------

    def _issue(self, connection: sqlite3.Connection, account: str) -> tuple[str, str, datetime]:
        access = "syn_ghl_at_" + secrets.token_urlsafe(32)
        refresh = "syn_ghl_rt_" + secrets.token_urlsafe(32)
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
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "client_id": "tracking-synthetic",
            "scope": " ".join(scopes),
            "state": state,
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT account, label, user_type, expires_at, used FROM codes WHERE code = ?",
                (code,),
            ).fetchone()
            if row is None or row[4] or datetime.fromisoformat(row[3]) < _now():
                raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")
            connection.execute("UPDATE codes SET used = 1 WHERE code = ?", (code,))
            access, refresh, expires_at = self._issue(connection, row[0])
        if row[2] != "Location":
            return TokenGrant(access, refresh, expires_at, SCOPES, "", refusal="location_required")
        return TokenGrant(access, refresh, expires_at, SCOPES, row[0], row[1], "location")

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
        return "unsupported"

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

    def opportunity(self, access_token: str, opportunity_id: str) -> Opportunity | None:
        self._scripted()
        with self._transaction() as connection:
            account = self._account(connection, access_token)
            row = connection.execute(
                "SELECT location, pipeline, stage, status FROM opportunities WHERE id = ?",
                (opportunity_id,),
            ).fetchone()
        if row is None:
            return None
        if row[0] != account:
            raise ProviderError(ErrorKind.FORBIDDEN, "permission")
        return Opportunity(opportunity_id, row[0], row[1], row[2], row[3])

    def appointment(self, access_token: str, appointment_id: str) -> Appointment | None:
        self._scripted()
        with self._transaction() as connection:
            account = self._account(connection, access_token)
            row = connection.execute(
                "SELECT location, calendar, status, start_at, end_at FROM appointments "
                "WHERE id = ?",
                (appointment_id,),
            ).fetchone()
        if row is None:
            return None
        if row[0] != account:
            raise ProviderError(ErrorKind.FORBIDDEN, "permission")
        return Appointment(
            appointment_id,
            row[0],
            row[1],
            row[2],
            datetime.fromisoformat(row[3]) if row[3] else None,
            datetime.fromisoformat(row[4]) if row[4] else None,
        )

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
