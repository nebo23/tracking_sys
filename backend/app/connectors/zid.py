"""Live Zid store adapter (specification 021-B2.2, D-127 and D-145), off by default.

It follows the fact sheet (specs/021-growth-backlog/fact-sheet-021-b2-2-zid.md, Zid's pages read
2026-12-09 and 2026-12-12) through app.commerce.zid_api, the contract it shares with the
synthetic twin:

- Authorization (ZD-1, the owner's own development store only): oauth.zid.sa/oauth/authorize with
  Connect's one-time state, no PKCE and no scope parameter, then the code exchange at
  /oauth/token. The exchange reads the store with the new tokens, whose ID binds the connection
  (no store is named before the exchange), and lists one order. Zid's token answer names no
  scopes, so a refusal of either read leaves its scope out of the grant and the runtime answers
  scopes_missing.
- Tokens: the bearer authorization and the store's manager token are kept as one access token.
  A refresh rotates all three values; it runs when the refresh token is 300 days old or the
  authorization ends within 30 days, under the connection's claim in the 009 runtime. Zid
  documents no revocation call: revocation is unsupported.
- Reads: GET requests to https://api.zid.sa/v1 with both tokens and Accept-Language: en, at least
  1.2 seconds apart, through ZidClient: HTTPS to Zid's two hosts only, redirects refused, one
  30-second deadline per request and a 4 MiB answer limit (app.connectors.salla.SallaClient). A
  429 defers the run by its Retry-After.
- No webhook (ZD-3): no registration, no webhook scope and no route.

Posting is gated (D-145): every order is recorded as unconfirmed and nothing posts.

B2.2 makes no live call: the setting TRACKING_CONNECTOR_ZID_ENABLED stays off, and the tests
drive this adapter through the synthetic store's HTTP stand-in as its transport.
"""

import threading
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from urllib.parse import urlencode

from app.commerce import zid_api as api
from app.commerce.salla_api import Reply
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
from app.connectors.salla import SallaClient, Transport
from app.security import now_utc

# One request costs one unit; a page is one list read, and the first page of a pass also reads
# the store.
BUCKET = QuotaBucket("zid_merchant", "request", daily_quota=1_000_000, connection_daily=10_000)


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
        streams=(
            StreamSpec(
                "orders",
                interval_hours=1,
                history_days=api.HISTORY_DAYS,
                overlap_days=0,
                cost={BUCKET.name: 2},
                storage="commerce",
            ),
        ),
        require_all_scopes=True,
        refresh_ahead_seconds=api.REFRESH_AHEAD_DAYS * 86400,
        authorization_check_days=api.REFRESH_AFTER_DAYS,
        buckets=(BUCKET,),
    )


# HTTPS requests to Zid's two hosts, with the bounds of the Salla client.
class ZidClient(SallaClient):
    hosts = frozenset({"api.zid.sa", "oauth.zid.sa"})
    user_agent = "Connect-Zid/1"


class ZidProvider:
    # transport None sends through a ZidClient, made when each call is made. redirect_uri is
    # Connect's own callback, which Zid also asks for at a refresh. pause and monotonic pace the
    # reads; tests replace them.
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        *,
        transport: Transport | None = None,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        pause: Callable[[float], None] = time.sleep,
        provider: str = "zid",
        version: str = api.ADAPTER_VERSION,
    ) -> None:
        self._client_id, self._secret, self._redirect = client_id, client_secret, redirect_uri
        self._transport, self._clock = transport, clock or now_utc
        self._monotonic, self._pause = monotonic, pause
        self._lock = threading.Lock()
        self._last: float | None = None
        self.capability = capability(provider, version)

    def __repr__(self) -> str:
        return "ZidProvider()"

    def _send(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> Reply:
        return (self._transport or ZidClient().send)(method, url, headers, body)

    # One Merchant API read, paced at least PACE_SECONDS after the previous one.
    def _get(self, tokens: tuple[str, str], resource: str, query: Mapping[str, str]) -> object:
        with self._lock:
            if self._last is not None:
                left = api.PACE_SECONDS - (self._monotonic() - self._last)
                if left > 0:
                    self._pause(left)
            self._last = self._monotonic()
        reply = self._send(
            "GET",
            f"{api.API_BASE}/{resource}" + (f"?{urlencode(dict(query))}" if query else ""),
            {
                "Authorization": f"Bearer {tokens[0]}",
                "X-Manager-Token": tokens[1],
                "Accept": "application/json",
                "Accept-Language": "en",
            },
            None,
        )
        error = api.http_error(reply.status, reply.body, reply.headers.get("retry-after"))
        if error is not None:
            raise error
        return reply.body

    def _token(self, form: Mapping[str, str]) -> api.TokenAnswer:
        reply = self._send(
            "POST",
            api.TOKEN_URL,
            {
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "Accept-Language": "en",
            },
            urlencode(
                {
                    **form,
                    "client_id": self._client_id,
                    "client_secret": self._secret,
                    "redirect_uri": self._redirect,
                }
            ).encode(),
        )
        error = api.token_error(reply.status, reply.body, reply.headers.get("retry-after"))
        if error is not None:
            raise error
        return api.parse_token(reply.body)

    def _grant(
        self, answer: api.TokenAnswer, scopes: tuple[str, ...], store: api.StoreInfo | None
    ) -> TokenGrant:
        now = self._clock()
        return TokenGrant(
            api.pack_tokens(answer.authorization, answer.manager),
            answer.refresh,
            now + timedelta(seconds=answer.expires_in),
            scopes,
            store.store_id if store is not None else "",
            store.title if store is not None else None,
            None,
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

    # The code exchange, then the store the new tokens belong to and one listed order, which
    # prove the two scopes (section 7). The code is sent once, inside the callback.
    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        answer = self._token({"grant_type": "authorization_code", "code": code})
        tokens = (answer.authorization, answer.manager)
        store: api.StoreInfo | None = None
        proved: list[str] = []
        try:
            store = api.parse_store(self._get(tokens, api.STORE_RESOURCE, {}))
            proved.append("third_store_details_read")
            api.parse_probe(self._get(tokens, api.ORDERS_RESOURCE, api.PROBE_QUERY))
            proved.append("orders.read")
        except ProviderError as error:
            if error.kind is not ErrorKind.UNAUTHORIZED:
                raise
        return self._grant(answer, tuple(sorted(proved)), store)

    # The token answer names no store: the runtime keeps the connection's.
    def refresh(self, refresh_token: str) -> TokenGrant:
        answer = self._token({"grant_type": "refresh_token", "refresh_token": refresh_token})
        return self._grant(answer, api.SCOPES, None)

    # Zid documents no revocation call; the store's owner removes the app in Zid.
    def revoke(self, token: str, kind: str) -> RevocationOutcome:
        return "unsupported"

    # One list read of a pass (zid_api.read_page). The first page of a pass reads the store's ID
    # and zone, which the cursor carries through the pass.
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
        tokens = api.unpack_tokens(access_token)

        def get(resource: str, query: Mapping[str, str]) -> object:
            return self._get(tokens, resource, query)

        if cursor is None:
            now = self._clock()
            store = api.parse_store(get(api.STORE_RESOURCE, {}))
            position = api.first_position(since, until, now, store)
        else:
            position = api.decode_position(cursor)
        return api.read_page(get, position)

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


__all__ = ["BUCKET", "ZidClient", "ZidProvider", "capability"]
