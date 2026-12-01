"""Instagram public profiles through Business Discovery (specification 021-IG-P, D-122).

The reader connection ("instagram_public") is a Facebook Login for Business authorization of an
Instagram professional account linked to a Facebook Page; with its token, Business Discovery
reads the public profile and the recent media of another Instagram Business or Creator account
by its username. Every shape below comes from Meta's official documentation read on 2026-11-30
(specs/021-growth-backlog/fact-sheet-021-igp.md); none was observed live:

- Login: the dialog takes the login configuration ID (a user-token configuration granting
  instagram_basic, pages_show_list, pages_read_engagement and instagram_manage_insights) and
  response_type=code. The code exchange answers a short-lived user token, which the
  fb_exchange_token grant turns into the 60-day long-lived token; debug_token with the app token
  reports the granted permissions. /me/accounts names the Pages and their
  instagram_business_account: exactly one is required, so the reader is never ambiguous.
- No refresh token and no documented revocation for these tokens: the reader reconnects before
  the 60 days end, and the person removes the app in Facebook's settings.
- Business Discovery (fact sheet section 2): GET /<reader IG user ID>?fields=business_discovery.
  username(<username>){...} on graph.facebook.com v27.0 with the allowlisted fields only.
  follows_count is not marked public and may be absent; like_count, comments_count and
  view_count are omitted when the owner hides them; view_count is for reels. An answer without
  business_discovery, an age-gated account or a refused username is "unavailable", never zero.
- Throttling: Platform Rate Limiting with X-App-Usage (codes 4, 17, 32, 613 or HTTP 429); a usage
  of 80 percent or more defers before Meta throttles (D-122 IP-5).

The reader has no stream of its own: the capability is a reader, so the runtime schedules no
synchronization for it, and nothing of the reader's own account is stored. Nothing here logs a
URL, token or answer.
"""

import re
import urllib.parse
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol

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
from app.connectors.meta_ads import (
    GRAPH,
    GRAPH_VERSION,
    THROTTLE_WAIT,
    Reply,
    Transport,
    error_of,
    http_send,
    usage_percent,
)

DIALOG_URL = f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth"
SCOPES = (
    "instagram_basic",
    "pages_show_list",
    "pages_read_engagement",
    "instagram_manage_insights",
)
MEDIA_LIMIT = 25
USAGE_PAUSE = 80
LONG_LIVED_SECONDS = 60 * 86400
# An Instagram username: 1 to 30 letters, digits, periods and underscores (D-122 IP-3).
USERNAME = re.compile(r"[a-z0-9._]{1,30}")
# What migration 0036 stores: an account or media ID of 1 to 24 digits, a permalink on
# instagram.com or one of its subdomains (its check constraint), and a count within a bigint. An
# answer's value outside them is not kept, so it cannot fail the store of the whole read and
# stop the worker's pass (R029-02).
NUMERIC_ID = re.compile(r"[0-9]{1,24}")
PERMALINK = re.compile(r"https://([a-z0-9-]+[.])*instagram[.]com/")
COUNT_DIGITS = 19
COUNT_MAX = 2**63 - 1
ACCOUNT_FIELDS = ("followers_count", "follows_count", "media_count")
MEDIA_FIELDS = ("like_count", "comments_count", "view_count")
MEDIA_TYPES = frozenset({"IMAGE", "VIDEO", "CAROUSEL_ALBUM"})
PRODUCT_TYPES = frozenset({"AD", "FEED", "STORY", "REELS"})

CAPABILITY = Capability(
    provider="instagram_public",
    version=f"instagram-business-discovery-{GRAPH_VERSION}",
    pkce=None,
    refresh=False,
    revocation_scope="unsupported",
    scopes=SCOPES,
    cost_unit="call",
    daily_quota=None,
    require_all_scopes=True,
    reader=True,
)

MetricState = Literal["observed", "hidden", "not_returned"]


@dataclass(frozen=True)
class Count:
    value: int | None
    state: MetricState


@dataclass(frozen=True)
class PublicMedia:
    media_id: str
    media_type: str | None
    product_type: str | None
    published_at: datetime | None
    permalink: str | None
    likes: Count
    comments: Count
    views: Count


@dataclass(frozen=True)
class Discovery:
    """One Business Discovery read of one username, or the reason it returned nothing."""

    state: Literal["observed", "unavailable"]
    account_id: str | None = None
    followers: Count = Count(None, "not_returned")
    follows: Count = Count(None, "not_returned")
    media_count: Count = Count(None, "not_returned")
    media: tuple[PublicMedia, ...] = ()


# What the public-profile worker needs from a reader provider beyond the connector protocol.
class ProfileReader(Protocol):
    capability: Capability

    def discover(self, access_token: str, reader_account: str, username: str) -> Discovery: ...


def valid_username(value: object) -> bool:
    return isinstance(value, str) and USERNAME.fullmatch(value) is not None


def _count(value: Any, *, hideable: bool) -> Count:
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = int(value) if len(value) <= COUNT_DIGITS else None
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= COUNT_MAX:
        return Count(value, "observed")
    # The owner can hide likes, comments and views; then the field is not returned at all.
    return Count(None, "hidden" if hideable else "not_returned")


def _identifier(value: Any) -> str | None:
    return value if isinstance(value, str) and NUMERIC_ID.fullmatch(value) else None


def _text(value: Any, limit: int) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= limit else None


def _instant(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("+0000", "+00:00").replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else None


# A post's address only as the stored rule accepts it: https on instagram.com or a subdomain.
def _permalink(value: Any) -> str | None:
    text = _text(value, 512)
    return text if text is not None and PERMALINK.match(text) else None


# Read one discovered media object: only the allowlisted fields, each count with its state. A
# reel carries view_count; another product type has no views, which is "not_returned".
def _media(item: Mapping[str, Any]) -> PublicMedia | None:
    media_id = _identifier(item.get("id"))
    if media_id is None:
        return None
    product = item.get("media_product_type")
    product = product if product in PRODUCT_TYPES else None
    media_type = item.get("media_type")
    views = _count(item.get("view_count"), hideable=product == "REELS")
    return PublicMedia(
        media_id=media_id,
        media_type=media_type if media_type in MEDIA_TYPES else None,
        product_type=product,
        published_at=_instant(item.get("timestamp")),
        permalink=_permalink(item.get("permalink")),
        likes=_count(item.get("like_count"), hideable=True),
        comments=_count(item.get("comments_count"), hideable=True),
        views=views,
    )


def discovery_of(body: Mapping[str, Any]) -> Discovery:
    found = body.get("business_discovery")
    if not isinstance(found, dict):
        return Discovery("unavailable")
    account_id = _identifier(found.get("id"))
    if account_id is None:
        return Discovery("unavailable")
    media = found.get("media") if isinstance(found.get("media"), dict) else {}
    items = media.get("data") if isinstance(media.get("data"), list) else []
    parsed = tuple(
        entry
        for entry in (_media(item) for item in items[:MEDIA_LIMIT] if isinstance(item, dict))
        if entry is not None
    )
    return Discovery(
        "observed",
        account_id,
        _count(found.get("followers_count"), hideable=False),
        _count(found.get("follows_count"), hideable=False),
        _count(found.get("media_count"), hideable=False),
        parsed,
    )


def discovery_fields(username: str) -> str:
    media = (
        f"media.limit({MEDIA_LIMIT}){{id,media_type,media_product_type,timestamp,permalink,"
        "like_count,comments_count,view_count}"
    )
    return f"business_discovery.username({username}){{id,{','.join(ACCOUNT_FIELDS)},{media}}}"


class InstagramPublicProvider:
    capability = CAPABILITY

    # transport None sends real requests through http_send, looked up when each call is made.
    def __init__(
        self,
        app_id: str,
        app_secret: str,
        config_id: str,
        *,
        transport: Transport | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._app_id, self._app_secret, self._config_id = app_id, app_secret, config_id
        self._transport, self._clock = transport, clock

    def __repr__(self) -> str:
        return "InstagramPublicProvider()"

    def _send(self, method: str, url: str) -> Reply:
        return (self._transport or http_send)(method, url, None)

    # One Graph read. A refused read raises its mapped error; with pause, an answered read whose
    # usage reached USAGE_PAUSE percent defers before Meta starts throttling (IP-5). A connect
    # is not refused for its usage alone.
    def _get(self, path: str, params: Mapping[str, str], *, pause: bool = False) -> dict[str, Any]:
        reply = self._send(
            "GET", f"{GRAPH}/{GRAPH_VERSION}/{path}?{urllib.parse.urlencode(params)}"
        )
        if reply.status >= 400 or not isinstance(reply.body, dict):
            raise error_of(reply)
        usage = usage_percent(reply.headers) if pause else None
        if usage is not None and usage >= USAGE_PAUSE:
            raise ProviderError(ErrorKind.RATE_LIMITED, "usage", THROTTLE_WAIT)
        return reply.body

    # Facebook Login for Business with the reader's user-token configuration; scope is not used.
    def authorization_url(
        self,
        *,
        state: str,
        code_challenge: str | None,
        redirect_uri: str,
        scopes: tuple[str, ...],
    ) -> str:
        query = {
            "client_id": self._app_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "config_id": self._config_id,
            "response_type": "code",
        }
        return f"{DIALOG_URL}?{urllib.parse.urlencode(query)}"

    def _token(self, params: Mapping[str, str]) -> tuple[str, int | None]:
        reply = self._send(
            "GET", f"{GRAPH}/{GRAPH_VERSION}/oauth/access_token?{urllib.parse.urlencode(params)}"
        )
        body = reply.body if isinstance(reply.body, dict) else {}
        token = body.get("access_token")
        if reply.status >= 400 or not isinstance(token, str) or not token:
            error = error_of(reply)
            if error.kind in {ErrorKind.UNAUTHORIZED, ErrorKind.FORBIDDEN, ErrorKind.PERMANENT}:
                error = ProviderError(ErrorKind.PERMANENT, "invalid_grant")
            raise error
        seconds = body.get("expires_in")
        valid = isinstance(seconds, int) and not isinstance(seconds, bool) and seconds > 0
        return token, seconds if valid else None

    # The code exchange, the long-lived exchange, debug_token for the granted permissions and
    # the one Instagram professional account of the granted Pages.
    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        short, _ = self._token(
            {
                "client_id": self._app_id,
                "client_secret": self._app_secret,
                "redirect_uri": redirect_uri,
                "code": code,
            }
        )
        token, seconds = self._token(
            {
                "grant_type": "fb_exchange_token",
                "client_id": self._app_id,
                "client_secret": self._app_secret,
                "fb_exchange_token": short,
            }
        )
        inspected = self._get(
            "debug_token",
            {"input_token": token, "access_token": f"{self._app_id}|{self._app_secret}"},
        )
        data = inspected.get("data") if isinstance(inspected.get("data"), dict) else {}
        if data.get("is_valid") is not True or str(data.get("app_id", "")) != self._app_id:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_grant")
        scopes = tuple(item for item in data.get("scopes", []) if isinstance(item, str))
        expires_at = self._clock() + timedelta(seconds=seconds or LONG_LIVED_SECONDS)
        pages = self._get(
            "me/accounts",
            {"fields": "instagram_business_account{id,username}", "access_token": token},
        )
        accounts = [
            page["instagram_business_account"]
            for page in pages.get("data", [])
            if isinstance(page, dict) and isinstance(page.get("instagram_business_account"), dict)
        ]
        # /me/accounts does not say whether the account is a Business or a Creator account, so
        # the grant names no account kind.
        if len(accounts) != 1:
            refusal = "no_professional_account" if not accounts else "several_accounts"
            return TokenGrant(token, None, expires_at, scopes, "", refusal=refusal)
        account = accounts[0]
        account_id = account.get("id")
        if not (isinstance(account_id, str) and account_id.isascii() and account_id.isdigit()):
            return TokenGrant(
                token, None, expires_at, scopes, "", refusal="no_professional_account"
            )
        label = account.get("username")
        return TokenGrant(
            token,
            None,
            expires_at,
            scopes,
            account_id,
            label if isinstance(label, str) and valid_username(label) else None,
        )

    # A long-lived user token has no refresh token: the reader reconnects before it ends.
    def refresh(self, refresh_token: str) -> TokenGrant:
        raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")

    # No revocation endpoint is used for these tokens; the person removes the app in Facebook.
    def revoke(self, token: str, kind: str) -> RevocationOutcome:
        return "unsupported"

    # Read one username's public profile and recent media with the reader's token. A target
    # that Meta refuses or does not return is "unavailable"; a token, permission or rate
    # failure raises, so the runtime defers or asks for a reconnect.
    def discover(self, access_token: str, reader_account: str, username: str) -> Discovery:
        if not (reader_account.isascii() and reader_account.isdigit()):
            raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_token")
        if not valid_username(username):
            return Discovery("unavailable")
        try:
            body = self._get(
                reader_account,
                {"fields": discovery_fields(username), "access_token": access_token},
                pause=True,
            )
        except ProviderError as error:
            if error.kind is ErrorKind.PERMANENT:
                return Discovery("unavailable")
            raise
        return discovery_of(body)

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
