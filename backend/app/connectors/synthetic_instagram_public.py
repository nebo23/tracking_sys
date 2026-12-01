"""Synthetic twin of the Instagram public-profile reader (specification 021-IG-P, D-122).

It answers like the reader of app.connectors.instagram_public with made-up accounts kept in a
SQLite file shared by the API and the worker, and contacts nobody. Its consent page is stood in
for by approve(), which returns the code the provider would send to the callback; its public
profiles are defined by define_profile() and add_media(). A count defined as None is hidden by
the account's owner (likes, comments and views) or not returned (follows), as Business
Discovery omits them. Development and tests only.
"""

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
from app.connectors.instagram_public import (
    CAPABILITY as LIVE,
)
from app.connectors.instagram_public import (
    MEDIA_LIMIT,
    SCOPES,
    Count,
    Discovery,
    PublicMedia,
    valid_username,
)

AUTHORIZE_URL = "https://synthetic-facebook.invalid/v27.0/dialog/oauth"
CONFIG_ID = "synthetic-public-config"
CODE_SECONDS = 60
TOKEN_SECONDS = 60 * 86400
OUTCOMES = {"ok", "rate_limited", "unauthorized", "retryable"}
CAPABILITY = Capability(
    provider="synthetic_instagram_public",
    version="synthetic-instagram-public-1",
    pkce=LIVE.pkce,
    refresh=LIVE.refresh,
    revocation_scope=LIVE.revocation_scope,
    scopes=LIVE.scopes,
    cost_unit=LIVE.cost_unit,
    daily_quota=LIVE.daily_quota,
    require_all_scopes=LIVE.require_all_scopes,
    reader=True,
)
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS codes (code TEXT PRIMARY KEY, account TEXT, label TEXT, "
    "pages INTEGER, expires_at TEXT, used INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS tokens (token TEXT PRIMARY KEY, account TEXT, expires_at TEXT)",
    "CREATE TABLE IF NOT EXISTS profiles (username TEXT PRIMARY KEY, account_id TEXT, "
    "followers INTEGER, follows INTEGER, media_count INTEGER, unavailable INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS media (username TEXT, media_id TEXT, media_type TEXT, "
    "product TEXT, published_at TEXT, permalink TEXT, likes INTEGER, comments INTEGER, "
    "views INTEGER, PRIMARY KEY (username, media_id))",
    "CREATE TABLE IF NOT EXISTS behaviors (name TEXT PRIMARY KEY, value TEXT)",
    "CREATE TABLE IF NOT EXISTS calls (seq INTEGER PRIMARY KEY, username TEXT, outcome TEXT)",
)


def _now() -> datetime:
    return datetime.now(UTC)


class SyntheticInstagramPublicProvider:
    capability = CAPABILITY

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        with self._transaction() as connection:
            for statement in SCHEMA:
                connection.execute(statement)

    def __repr__(self) -> str:
        return "SyntheticInstagramPublicProvider()"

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

    # Script the outcomes of the next reads ("rate_limited", "unauthorized", "retryable" or
    # "ok"), comma-separated, consumed in order.
    def set_behavior(self, name: str, value: str) -> None:
        if name != "discover_script" or not all(
            item in OUTCOMES for item in filter(None, value.split(","))
        ):
            raise ValueError("Unknown synthetic behavior.")
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO behaviors (name, value) VALUES (?, ?) "
                "ON CONFLICT (name) DO UPDATE SET value = excluded.value",
                (name, value),
            )

    # A public Business or Creator account. unavailable stands for an age-gated, personal or
    # private account, which Business Discovery does not return.
    def define_profile(
        self,
        username: str,
        *,
        account_id: str = "17841400000000901",
        followers: int | None = 1200,
        follows: int | None = None,
        media_count: int | None = 3,
        unavailable: bool = False,
    ) -> None:
        if not valid_username(username) or not account_id.isdigit():
            raise ValueError("Invalid synthetic profile.")
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO profiles (username, account_id, followers, follows, media_count, "
                "unavailable) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (username) DO UPDATE SET "
                "account_id = excluded.account_id, followers = excluded.followers, follows = "
                "excluded.follows, media_count = excluded.media_count, unavailable = "
                "excluded.unavailable",
                (username, account_id, followers, follows, media_count, int(unavailable)),
            )

    def add_media(
        self,
        username: str,
        media_id: str,
        *,
        product: str = "FEED",
        media_type: str = "IMAGE",
        published_at: datetime | None = None,
        likes: int | None = 10,
        comments: int | None = 2,
        views: int | None = None,
    ) -> None:
        moment = (published_at or _now()).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S+0000")
        with self._transaction() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO media (username, media_id, media_type, product, "
                "published_at, permalink, likes, comments, views) VALUES (?, ?, ?, ?, ?, ?, ?, "
                "?, ?)",
                (
                    username,
                    media_id,
                    media_type,
                    product,
                    moment,
                    f"https://www.instagram.com/p/syn{media_id}/",
                    likes,
                    comments,
                    views,
                ),
            )

    def calls(self) -> list[tuple[str, str]]:
        with self._transaction() as connection:
            return [
                (row[0], row[1])
                for row in connection.execute("SELECT username, outcome FROM calls ORDER BY seq")
            ]

    # Stand-in for Facebook's consent page: approve the authorization URL for one Instagram
    # professional account linked to pages Pages (1, or 0 and 2 to test the refusals).
    def approve(
        self, authorization_url: str, account: str, label: str | None = None, *, pages: int = 1
    ) -> str:
        parts = urlsplit(authorization_url)
        if f"{parts.scheme}://{parts.netloc}{parts.path}" != AUTHORIZE_URL:
            raise ValueError("Not a synthetic Facebook authorization URL.")
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if query.get("config_id") != CONFIG_ID or query.get("response_type") != "code":
            raise ValueError("The synthetic reader expects a Login for Business request.")
        code = "syn_public_code_" + secrets.token_urlsafe(24)
        expires = (_now() + timedelta(seconds=CODE_SECONDS)).isoformat()
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO codes (code, account, label, pages, expires_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (code, account, label, pages, expires),
            )
        return code

    # --- provider protocol ------------------------------------------------------------------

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
            "state": state,
            "config_id": CONFIG_ID,
            "response_type": "code",
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT account, label, pages, expires_at, used FROM codes WHERE code = ?", (code,)
            ).fetchone()
            if row is None or row[4] or datetime.fromisoformat(row[3]) < _now():
                raise ProviderError(ErrorKind.PERMANENT, "invalid_grant")
            connection.execute("UPDATE codes SET used = 1 WHERE code = ?", (code,))
            account, label, pages = row[0], row[1], row[2]
            token = "syn_public_at_" + secrets.token_urlsafe(32)
            expires_at = _now() + timedelta(seconds=TOKEN_SECONDS)
            connection.execute(
                "INSERT INTO tokens (token, account, expires_at) VALUES (?, ?, ?)",
                (token, account, expires_at.isoformat()),
            )
        if pages != 1:
            refusal = "no_professional_account" if pages == 0 else "several_accounts"
            return TokenGrant(token, None, expires_at, SCOPES, "", refusal=refusal)
        return TokenGrant(token, None, expires_at, SCOPES, account, label)

    def refresh(self, refresh_token: str) -> TokenGrant:
        raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")

    def revoke(self, token: str, kind: str) -> RevocationOutcome:
        return "unsupported"

    def _outcome(self, connection: sqlite3.Connection) -> str:
        row = connection.execute(
            "SELECT value FROM behaviors WHERE name = 'discover_script'"
        ).fetchone()
        items = [item for item in (row[0] if row else "").split(",") if item]
        if not items:
            return "ok"
        connection.execute(
            "UPDATE behaviors SET value = ? WHERE name = 'discover_script'", (",".join(items[1:]),)
        )
        return items[0]

    def discover(self, access_token: str, reader_account: str, username: str) -> Discovery:
        profile, rows = None, []
        with self._transaction() as connection:
            outcome = self._outcome(connection)
            token = connection.execute(
                "SELECT account, expires_at FROM tokens WHERE token = ?", (access_token,)
            ).fetchone()
            usable = token is not None and datetime.fromisoformat(token[1]) >= _now()
            if not usable or token[0] != reader_account:
                outcome = "unauthorized"
            connection.execute(
                "INSERT INTO calls (username, outcome) VALUES (?, ?)", (username, outcome)
            )
            if outcome == "ok" and valid_username(username):
                profile = connection.execute(
                    "SELECT account_id, followers, follows, media_count, unavailable "
                    "FROM profiles WHERE username = ?",
                    (username,),
                ).fetchone()
                rows = connection.execute(
                    "SELECT media_id, media_type, product, published_at, permalink, likes, "
                    "comments, views FROM media WHERE username = ? "
                    "ORDER BY published_at DESC LIMIT ?",
                    (username, MEDIA_LIMIT),
                ).fetchall()
        # The scripted outcome and the call are committed before an error is raised.
        if outcome == "rate_limited":
            raise ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", 900)
        if outcome == "unauthorized":
            raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_token")
        if outcome == "retryable":
            raise ProviderError(ErrorKind.RETRYABLE, "unavailable")
        if profile is None or profile[4]:
            return Discovery("unavailable")

        def count(value: int | None, hideable: bool) -> Count:
            if value is None:
                return Count(None, "hidden" if hideable else "not_returned")
            return Count(value, "observed")

        media = tuple(
            PublicMedia(
                media_id=row[0],
                media_type=row[1],
                product_type=row[2],
                published_at=datetime.strptime(row[3], "%Y-%m-%dT%H:%M:%S%z"),
                permalink=row[4],
                likes=count(row[5], True),
                comments=count(row[6], True),
                views=count(row[7], row[2] == "REELS"),
            )
            for row in rows
        )
        return Discovery(
            "observed",
            profile[0],
            count(profile[1], False),
            count(profile[2], False),
            count(profile[3], False),
            media,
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
