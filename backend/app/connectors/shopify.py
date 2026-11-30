"""Live Shopify store adapter (specification 021-B1.1, D-118), off by default.

It follows the fact sheet (specs/021-growth-backlog/fact-sheet-021-b1-1-shopify.md, Shopify's
official pages read 2026-11-29) through app.commerce.shopify_api, the contract it shares with
the synthetic twin:

- Authorization code grant per store, with the callback query verified before the exchange
  and an expiring offline token (expiring=1): one hour, with a 90-day refresh token that
  rotates at every refresh. The store's name builds every URL; no merchant-supplied address
  is ever fetched.
- GraphQL Admin API 2026-10 (POST https://<store>/admin/api/2026-10/graphql.json with
  X-Shopify-Access-Token): the orders query by update time with the allow-listed transaction
  fields, a single-order read for an order with 20 transactions or more, and the shop query.
- Revocation is appUninstall: with a fresh token from the refresh token, or with the access
  token; a refused token is already unusable.
- Webhooks are verified with the base64 HMAC-SHA256 of the raw body under the client secret.

B1.1 makes no live call: the setting TRACKING_CONNECTOR_SHOPIFY_ENABLED stays off, and the tests
drive this adapter through the in-memory transport of backend/tests/shopify_admin.py.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.commerce import shopify_api as api
from app.connectors.contracts import (
    AccountSnapshot,
    ErrorKind,
    ProviderError,
    ProviderPage,
    RevocationOutcome,
    SignedRequest,
    TokenGrant,
    WebhookDelivery,
    WebhookRejected,
)
from app.connectors.synthetic_shopify import capability, orders_page
from app.security import now_utc

TIMEOUT = 20


@dataclass
class Reply:
    status: int
    body: object
    headers: Mapping[str, str] = field(default_factory=dict)


# Send one request. A network failure is a retryable provider error that carries neither the
# URL nor any provider message. Header names are lower-cased.
def http_send(method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> Reply:
    request = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            status, raw, answer = response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as error:
        status, raw, answer = error.code, error.read(), dict(error.headers or {})
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ProviderError(ErrorKind.RETRYABLE, "network") from None
    try:
        parsed = json.loads(raw or b"{}")
    except ValueError:
        parsed = {}
    return Reply(status, parsed, {name.lower(): value for name, value in answer.items()})


Transport = Callable[[str, str, Mapping[str, str], bytes | None], Reply]


class ShopifyProvider:
    # transport None sends real requests through http_send, looked up when each call is made.
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        all_orders: bool = False,
        transport: Transport | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._client_id, self._secret = client_id, client_secret
        self._transport, self._clock = transport, clock or now_utc
        self.capability = capability("shopify", api.ADAPTER_VERSION, all_orders)

    def __repr__(self) -> str:
        return "ShopifyProvider()"

    def _send(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> Reply:
        return (self._transport or http_send)(method, url, headers, body)

    @staticmethod
    def _shop(account: str | None) -> str:
        if not api.valid_shop(account):
            raise ProviderError(ErrorKind.PERMANENT, "invalid_shop")
        assert account is not None
        return account

    def _token_request(self, shop: str, form: Mapping[str, str]) -> api.TokenAnswer:
        reply = self._send(
            "POST",
            f"https://{shop}/admin/oauth/access_token",
            {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            urllib.parse.urlencode(form).encode(),
        )
        if reply.status in (400, 401) and isinstance(reply.body, dict):
            code = reply.body.get("error")
            if code in ("invalid_client", "unauthorized_client"):
                raise ProviderError(ErrorKind.PERMANENT, "client_rejected")
            raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")
        error = api.http_error(reply.status, reply.headers.get("retry-after"))
        if error is not None:
            raise error
        if not isinstance(reply.body, dict):
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
        return api.parse_token(reply.body)

    def _grant(self, shop: str, answer: api.TokenAnswer) -> TokenGrant:
        now = self._clock()
        return TokenGrant(
            answer.access_token,
            answer.refresh_token,
            now + timedelta(seconds=answer.expires_in) if answer.expires_in is not None else None,
            answer.scopes,
            shop,
            None,
            "store",
            (
                now + timedelta(seconds=answer.refresh_expires_in)
                if answer.refresh_expires_in is not None
                else None
            ),
        )

    def _graphql(
        self, shop: str, token: str, query: str, variables: Mapping[str, object] | None = None
    ) -> Mapping[str, object]:
        reply = self._send(
            "POST",
            f"https://{shop}/admin/api/{api.API_VERSION}/graphql.json",
            {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-Shopify-Access-Token": token,
            },
            json.dumps({"query": query, "variables": dict(variables or {})}).encode(),
        )
        error = api.http_error(reply.status, reply.headers.get("retry-after"))
        if error is not None:
            raise error
        if not isinstance(reply.body, dict):
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
        return reply.body

    def authorization_url(
        self,
        *,
        state: str,
        code_challenge: str | None,
        redirect_uri: str,
        scopes: tuple[str, ...],
        account: str | None = None,
    ) -> str:
        query = {
            "client_id": self._client_id,
            "scope": ",".join(scopes),
            "redirect_uri": redirect_uri,
            "state": state,
        }
        return (
            f"https://{self._shop(account)}/admin/oauth/authorize?{urllib.parse.urlencode(query)}"
        )

    def verify_callback(self, query: tuple[tuple[str, str], ...], account: str) -> None:
        api.verify_callback(query, [self._secret], account)

    def exchange(
        self,
        *,
        code: str,
        code_verifier: str | None,
        redirect_uri: str,
        account: str | None = None,
    ) -> TokenGrant:
        shop = self._shop(account)
        answer = self._token_request(
            shop,
            {
                "client_id": self._client_id,
                "client_secret": self._secret,
                "code": code,
                "expiring": "1",
            },
        )
        return self._grant(shop, answer)

    def refresh(self, refresh_token: str, account: str | None = None) -> TokenGrant:
        shop = self._shop(account)
        answer = self._token_request(
            shop,
            {
                "client_id": self._client_id,
                "client_secret": self._secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
        )
        return self._grant(shop, answer)

    def describe_account(self, access_token: str, account: str) -> AccountSnapshot:
        info = api.parse_shop(self._graphql(self._shop(account), access_token, api.SHOP_QUERY))
        return AccountSnapshot(
            info.domain,
            info.name,
            "development" if info.development else "store",
            info.zone,
            {"currency": info.currency, "shop_id": info.shop_id},
        )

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
        if stream != "orders":
            raise ProviderError(ErrorKind.PERMANENT, "unknown_stream")
        shop = self._shop(account)
        position = (
            api.decode_position(cursor)
            if cursor is not None
            else api.first_position(since, until, self._clock())
        )
        page = api.parse_orders(
            self._graphql(shop, access_token, api.ORDERS_QUERY, api.orders_variables(position))
        )
        rereads = {
            order.ref: api.parse_order(
                self._graphql(shop, access_token, api.ORDER_QUERY, {"id": order.ref})
            )
            for order in page.orders
            if order.truncated
        }
        return orders_page(page, position, rereads)

    # appUninstall (fact sheet section 1). A refresh token is first exchanged for a fresh
    # access token, because the stored one may have expired; a refused refresh, or a refused
    # access token, means the grant is already unusable.
    def revoke(self, token: str, kind: str, account: str | None = None) -> RevocationOutcome:
        shop = self._shop(account)
        access = token
        if kind == "refresh_token":
            try:
                access = self.refresh(token, shop).access_token
            except ProviderError as error:
                if error.kind is ErrorKind.UNAUTHORIZED:
                    return "done"
                raise
        try:
            payload = self._graphql(shop, access, api.UNINSTALL_MUTATION)
        except ProviderError as error:
            if error.kind is ErrorKind.UNAUTHORIZED:
                return "done"
            raise
        error = api.uninstall_error(payload)
        if error is not None:
            raise error
        return "done"

    def verify_webhook(
        self, headers: Mapping[str, str], body: bytes, now: datetime
    ) -> WebhookDelivery:
        return api.verify_webhook(headers, body, [self._secret])

    def verify_signed_request(self, signed_request: str, now: datetime) -> SignedRequest:
        raise WebhookRejected("signature_invalid")

    def confirm_deleted(
        self, access_token: str, *, stream: str, object_ids: tuple[str, ...]
    ) -> tuple[str, ...]:
        return ()


__all__ = ["Reply", "ShopifyProvider", "Transport", "http_send"]
