"""Live Salla store adapter (specification 021-B2.1, D-127 and D-141 (4)), off by default.

It follows the fact sheet (specs/021-growth-backlog/fact-sheet-021-b2-1-salla.md, Salla's pages
read 2026-12-06 and 2026-12-08) through app.commerce.salla_api, the contract it shares with the
synthetic twin:

- Custom Mode authorization (SA-1): accounts.salla.sa/oauth2/auth with Connect's one-time
  state and the scope offline_access, then the code exchange at /oauth2/token. The exchange
  reads GET /store/info with the new token: the store's ID binds the connection (no account is
  named before the exchange), and its name and type are kept.
- Tokens: an access token is treated as valid for 7 days and a refresh token for 28 (the shortest
  month); refresh tokens are single-use, and the 009 runtime refreshes only under the
  connection's claim. Salla documents no revocation call: revocation is unsupported.
- Reads: GET requests to https://api.salla.dev/admin/v2 with a bearer token, at least one
  second apart, through SallaClient: HTTPS to Salla's two hosts only, redirects refused, one
  30-second deadline and a 4 MiB answer limit per request. A 429 defers the run by its
  Retry-After, and an answer whose X-RateLimit-Remaining is zero defers the token's next request
  until X-RateLimit-Reset.
- Webhooks are verified with the hex HMAC-SHA256 of the raw body under the app's webhook secret;
  a delivery only queues the store's next read.

Posting is gated (SA-2): every order is recorded as unconfirmed and nothing posts.

B2.1 makes no live call: the setting TRACKING_CONNECTOR_SALLA_ENABLED stays off, and the tests
drive this adapter through the synthetic store's HTTP stand-in as its transport and the
SallaClient through loopback servers that only the tests allow.
"""

import hashlib
import http.client
import json
import math
import socket
import ssl
import threading
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from urllib.parse import urlencode, urlsplit

from app.commerce import salla_api as api
from app.connectors.contracts import (
    AccountSnapshot,
    Capability,
    DeliveryAnswer,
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
from app.security import now_utc

CHUNK = 65536
HOSTS = frozenset({"api.salla.dev", "accounts.salla.sa"})
USER_AGENT = "Connect-Salla/1"
# One request costs one unit; a page is at most a list read and its probe, and the first page
# of a pass also reads the store's information.
BUCKET = QuotaBucket("salla_admin", "request", daily_quota=1_000_000, connection_daily=10_000)

# One request: method, URL, headers and body, answered with a Reply.
Transport = Callable[[str, str, Mapping[str, str], bytes | None], api.Reply]


def capability(provider: str, version: str) -> Capability:
    return Capability(
        provider=provider,
        version=version,
        pkce=None,
        refresh=True,
        revocation_scope="unsupported",
        scopes=api.SCOPES,
        stream="orders",
        cost_unit="request",
        daily_quota=None,
        freshness_hours=2,
        webhooks=True,
        streams=(
            StreamSpec(
                "orders",
                interval_hours=1,
                history_days=api.HISTORY_DAYS,
                overlap_days=0,
                cost={BUCKET.name: 3},
                storage="commerce",
            ),
        ),
        require_all_scopes=True,
        refresh_ahead_seconds=7200,
        buckets=(BUCKET,),
    )


class SallaClient:
    """HTTPS requests to Salla's two hosts (fact sheet section 6).

    connect_to, port and context_factory exist for loopback tests only; the live adapter
    connects to the host itself on port 443 with the system trust store.
    """

    clock: Callable[[], float] = staticmethod(time.monotonic)

    def __init__(
        self,
        *,
        connect_to: str | None = None,
        port: int = 443,
        context_factory: Callable[[], ssl.SSLContext] = ssl.create_default_context,
        seconds: float = api.REQUEST_SECONDS,
        limit: int = api.MAX_ANSWER,
    ) -> None:
        self.connect_to, self.port = connect_to, port
        self.context_factory = context_factory
        self.seconds, self.limit = seconds, limit

    def _left(self, deadline: float) -> float:
        left = deadline - self.clock()
        if left <= 0:
            raise ProviderError(ErrorKind.RETRYABLE, "timeout")
        return left

    def send(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> api.Reply:
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or parts.hostname not in HOSTS
            or parts.netloc != parts.hostname
            or parts.fragment
        ):
            raise ProviderError(ErrorKind.PERMANENT, "invalid_address")
        host = parts.hostname
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        deadline = self.clock() + self.seconds
        context = self.context_factory()
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        connection = http.client.HTTPSConnection(
            host, self.port, timeout=self._left(deadline), context=context
        )
        if self.connect_to is not None:
            address = self.connect_to

            def connect() -> None:
                raw = socket.create_connection((address, self.port), self._left(deadline))
                try:
                    connection.sock = context.wrap_socket(raw, server_hostname=host)
                except BaseException:
                    raw.close()
                    raise

            connection.connect = connect  # type: ignore[method-assign]
        try:
            connection.request(
                method,
                target,
                body=body,
                headers={**headers, "User-Agent": USER_AGENT},
            )
            # The socket the response reads from, kept: the connection may hand it over.
            sock = connection.sock
            response = connection.getresponse()
            declared = response.getheader("Content-Length")
            if declared is not None and declared.isdigit() and int(declared) > self.limit:
                raise ProviderError(ErrorKind.PERMANENT, "answer_too_large")
            raw_body = bytearray()
            while True:
                left = self._left(deadline)
                if sock is not None and sock.fileno() != -1:
                    sock.settimeout(left)
                chunk = response.read1(CHUNK)
                if not chunk:
                    break
                raw_body.extend(chunk)
                if len(raw_body) > self.limit:
                    raise ProviderError(ErrorKind.PERMANENT, "answer_too_large")
            self._left(deadline)
            status = response.status
            answer = {name.lower(): value for name, value in response.getheaders()}
        except ProviderError:
            raise
        except (ssl.SSLCertVerificationError, ssl.CertificateError):
            raise ProviderError(ErrorKind.PERMANENT, "tls_invalid") from None
        except TimeoutError:
            raise ProviderError(ErrorKind.RETRYABLE, "timeout") from None
        except (ssl.SSLError, http.client.HTTPException, OSError):
            raise ProviderError(ErrorKind.RETRYABLE, "network") from None
        finally:
            connection.close()
        try:
            parsed = json.loads(bytes(raw_body)) if raw_body else None
        except (ValueError, UnicodeDecodeError):
            parsed = None
        return api.Reply(status, parsed, answer)


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class SallaProvider:
    # transport None sends through a SallaClient, made when each call is made. pause and
    # monotonic pace the reads; tests replace them.
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        webhook_secret: str,
        *,
        transport: Transport | None = None,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        pause: Callable[[float], None] = time.sleep,
        provider: str = "salla",
        version: str = api.ADAPTER_VERSION,
    ) -> None:
        self._client_id, self._secret, self._webhook_secret = (
            client_id,
            client_secret,
            webhook_secret,
        )
        self._transport, self._clock = transport, clock or now_utc
        self._monotonic, self._pause = monotonic, pause
        self._lock = threading.Lock()
        self._last: float | None = None
        self._blocked: dict[str, float] = {}
        self.capability = capability(provider, version)

    def __repr__(self) -> str:
        return "SallaProvider()"

    def _send(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> api.Reply:
        return (self._transport or SallaClient().send)(method, url, headers, body)

    # A token whose last answer reported no remaining requests waits for the reset (section 6).
    def _wait(self, key: str) -> None:
        with self._lock:
            until = self._blocked.get(key)
            if until is None:
                return
            left = until - self._monotonic()
            if left <= 0:
                del self._blocked[key]
                return
        raise ProviderError(
            ErrorKind.RATE_LIMITED, "rate_limited", retry_after=max(1, math.ceil(left))
        )

    def _note(self, key: str, reply: api.Reply) -> None:
        remaining = reply.headers.get("x-ratelimit-remaining", "").strip()
        if remaining != "0":
            return
        retry = reply.headers.get("retry-after", "").strip()
        reset = reply.headers.get("x-ratelimit-reset", "").strip()
        seconds = api.THROTTLE_DEFAULT
        if retry.isascii() and retry.isdigit():
            seconds = int(retry)
        elif reset.isascii() and reset.isdigit():
            seconds = int(reset) - int(self._clock().timestamp())
        now = self._monotonic()
        with self._lock:
            self._blocked = {name: until for name, until in self._blocked.items() if until > now}
            self._blocked[key] = now + min(max(seconds, 1), 3600)

    # One Merchant API read, paced at least PACE_SECONDS after the previous one.
    def _get(self, token: str, resource: str, query: Mapping[str, str]) -> object:
        if api.TOKEN.fullmatch(token) is None:
            raise ProviderError(ErrorKind.UNAUTHORIZED, "unauthorized")
        key = _key(token)
        self._wait(key)
        with self._lock:
            if self._last is not None:
                left = api.PACE_SECONDS - (self._monotonic() - self._last)
                if left > 0:
                    self._pause(left)
            self._last = self._monotonic()
        url = f"{api.API_BASE}/{resource}" + (f"?{urlencode(dict(query))}" if query else "")
        reply = self._send(
            "GET", url, {"Authorization": f"Bearer {token}", "Accept": "application/json"}, None
        )
        self._note(key, reply)
        error = api.http_error(reply.status, reply.headers.get("retry-after"))
        if error is not None:
            raise error
        if not isinstance(reply.body, dict):
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
        return reply.body

    def _token(self, form: Mapping[str, str]) -> api.TokenAnswer:
        reply = self._send(
            "POST",
            api.TOKEN_URL,
            {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            urlencode(dict(form)).encode(),
        )
        error = api.token_error(reply.status, reply.body, reply.headers.get("retry-after"))
        if error is not None:
            raise error
        answer = api.parse_token(reply.body)
        # Refresh tokens are single-use: a grant without a new one cannot be kept up.
        if answer.refresh_token is None:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
        return answer

    def _grant(self, answer: api.TokenAnswer, store: api.StoreInfo | None) -> TokenGrant:
        now = self._clock()
        return TokenGrant(
            answer.access_token,
            answer.refresh_token,
            now + timedelta(days=api.ACCESS_DAYS),
            answer.scopes,
            store.store_id if store is not None else "",
            store.name if store is not None else None,
            store.kind if store is not None else None,
            now + timedelta(days=api.REFRESH_DAYS),
        )

    def authorization_url(
        self,
        *,
        state: str,
        code_challenge: str | None,
        redirect_uri: str,
        scopes: tuple[str, ...],
    ) -> str:
        return api.authorize_url(self._client_id, state=state, redirect_uri=redirect_uri)

    # The code exchange, then the store the new token belongs to (section 7).
    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        answer = self._token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "client_id": self._client_id,
                "client_secret": self._secret,
                "redirect_uri": redirect_uri,
                "scope": api.REQUEST_SCOPE,
            }
        )
        store = api.parse_store(self._get(answer.access_token, "store/info", {}))
        return self._grant(answer, store)

    # The token answer names no store: the runtime keeps the connection's.
    def refresh(self, refresh_token: str) -> TokenGrant:
        answer = self._token(
            {
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": self._client_id,
                "client_secret": self._secret,
            }
        )
        return self._grant(answer, None)

    # Salla documents no revocation call; the store's owner removes the app in Salla.
    def revoke(self, token: str, kind: str) -> RevocationOutcome:
        return "unsupported"

    # One page of a pass (salla_api.read_page). The first page of a pass reads the store's ID
    # and type, which every page of the pass reports.
    def fetch_page(
        self,
        access_token: str,
        *,
        stream: str,
        cursor: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> ProviderPage:
        if stream != "orders":
            raise ProviderError(ErrorKind.PERMANENT, "unknown_stream")

        def get(resource: str, query: Mapping[str, str]) -> object:
            return self._get(access_token, resource, query)

        now = self._clock()
        if cursor is None:
            store = api.parse_store(get("store/info", {}))
            position = api.first_position(since, until, now, store)
        else:
            position = api.decode_position(cursor)
        return api.read_page(get, position, now)

    def verify_webhook(
        self, headers: Mapping[str, str], body: bytes, now: datetime
    ) -> WebhookDelivery:
        return api.verify_webhook(headers, body, [self._webhook_secret])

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


__all__ = ["BUCKET", "SallaClient", "SallaProvider", "Transport", "capability"]
