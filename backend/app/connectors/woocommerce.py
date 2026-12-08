"""Live WooCommerce store adapter (specification 021-B1.2, D-127 WB-1 and WB-2, D-141), off by
default.

It follows the fact sheet (specs/021-growth-backlog/fact-sheet-021-b1-2-woocommerce.md, sources
read 2026-12-06 and 2026-12-08) through app.commerce.woocommerce_api, the contract it shares with
the synthetic twin:

- Authorization through the store's /wc-auth/v1/authorize with scope read. The store posts the
  key to Connect's key route and the browser returns with success and user_id; the held key is
  the grant (exchange contacts nobody), and the first orders read confirms it. There is no
  refresh, and with the read scope Connect cannot delete its key: revocation is unsupported and
  the disconnect confirmation tells the person to revoke the key in WooCommerce.
- Reads are wc/v3 GET requests with HTTP Basic credentials, under the address rules of WB-2
  (StoreClient): HTTPS on port 443 only; every A and AAAA answer of the store's name must be a
  public address, and the connection goes to the checked address with the store's name for SNI
  and for the certificate; redirects are refused; each request has one 30-second deadline and
  a 4 MiB answer limit counted as the bytes arrive.

B1.2 makes no live call: the setting TRACKING_CONNECTOR_WOOCOMMERCE_ENABLED stays off, and the
tests drive this adapter through the synthetic store's REST stand-in as its transport and the
StoreClient through loopback servers that only the tests allow.
"""

import http.client
import json
import socket
import ssl
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from urllib.parse import urlencode

from app.commerce import woocommerce_api as api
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
from app.connectors.synthetic_woocommerce import capability
from app.links.verification import DnsResolver, Resolver, VerificationUnavailable, is_global_address
from app.security import now_utc

CHUNK = 65536

# One read: the store address, the wc/v3 resource, its query and the Authorization header,
# answered with the parsed JSON body; an HTTP failure raises its ProviderError.
Transport = Callable[[str, str, Mapping[str, str], str], object]


class _PinnedConnection(http.client.HTTPSConnection):
    """An HTTPS connection to an address checked beforehand, verified against the store's name."""

    def __init__(
        self, host: str, address: str, port: int, timeout: float, context: ssl.SSLContext
    ) -> None:
        super().__init__(host, port, timeout=timeout, context=context)
        self._address = address

    def connect(self) -> None:
        raw = socket.create_connection((self._address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


class StoreClient:
    """GET requests to a store under the WB-2 address rules (fact sheet section 7).

    port, context_factory and address_allowed exist for loopback tests only; the live adapter
    uses port 443, the system trust store and public addresses.
    """

    clock: Callable[[], float] = staticmethod(time.monotonic)

    def __init__(
        self,
        *,
        resolver: Resolver | None = None,
        address_allowed: Callable[[str], bool] = is_global_address,
        port: int = 443,
        context_factory: Callable[[], ssl.SSLContext] = ssl.create_default_context,
        seconds: float = api.REQUEST_SECONDS,
        limit: int = api.MAX_ANSWER,
    ) -> None:
        self.resolver = resolver
        self.address_allowed, self.port = address_allowed, port
        self.context_factory = context_factory
        self.seconds, self.limit = seconds, limit

    def _left(self, deadline: float) -> float:
        left = deadline - self.clock()
        if left <= 0:
            raise ProviderError(ErrorKind.RETRYABLE, "timeout")
        return left

    def get(
        self, address: str, resource: str, query: Mapping[str, str], authorization: str
    ) -> object:
        if api.normalize_address(address) != address:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_store")
        host = api.host_of(address)
        path = address.removeprefix("https://" + host)
        target = f"{path}{api.API_PATH}/{resource}"
        if query:
            target += "?" + urlencode(dict(query))
        deadline = self.clock() + self.seconds
        resolver = self.resolver or DnsResolver()
        try:
            addresses = resolver.addresses(host, deadline)
        except VerificationUnavailable:
            raise ProviderError(ErrorKind.RETRYABLE, "network") from None
        if not addresses:
            raise ProviderError(ErrorKind.RETRYABLE, "network")
        if not all(self.address_allowed(item) for item in addresses):
            raise ProviderError(ErrorKind.PERMANENT, "address_not_allowed")
        context = self.context_factory()
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        connection = _PinnedConnection(
            host, sorted(addresses)[0], self.port, self._left(deadline), context
        )
        try:
            connection.request(
                "GET",
                target,
                headers={
                    "Authorization": authorization,
                    "Accept": "application/json",
                    "User-Agent": "Connect-WooCommerce/1",
                },
            )
            # The socket the response reads from, kept: the connection may hand it over.
            sock = connection.sock
            response = connection.getresponse()
            error = api.http_error(response.status, response.getheader("Retry-After"))
            if error is not None:
                raise error
            declared = response.getheader("Content-Length")
            if declared is not None and declared.isdigit() and int(declared) > self.limit:
                raise ProviderError(ErrorKind.PERMANENT, "answer_too_large")
            body = bytearray()
            while True:
                # A response that closes its connection (HTTP/1.0, Connection: close) closes
                # the socket once its last byte is read; the next read then returns nothing.
                left = self._left(deadline)
                if sock is not None and sock.fileno() != -1:
                    sock.settimeout(left)
                chunk = response.read1(CHUNK)
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > self.limit:
                    raise ProviderError(ErrorKind.PERMANENT, "answer_too_large")
            self._left(deadline)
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
            return json.loads(bytes(body))
        except (ValueError, UnicodeDecodeError):
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer") from None


class WooCommerceProvider:
    # transport None reads through a StoreClient, made when each call is made.
    def __init__(
        self,
        *,
        transport: Transport | None = None,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._transport, self._clock, self._monotonic = transport, clock or now_utc, monotonic
        self.capability = capability("woocommerce", api.ADAPTER_VERSION)

    def __repr__(self) -> str:
        return "WooCommerceProvider()"

    def _get(self, address: str, resource: str, query: Mapping[str, str], token: str) -> object:
        authorization = api.basic_auth(token)
        if authorization is None:
            raise ProviderError(ErrorKind.UNAUTHORIZED, "unauthorized")
        return (self._transport or StoreClient().get)(address, resource, query, authorization)

    @staticmethod
    def _address(account: str | None) -> str:
        if account is None or api.normalize_address(account) != account:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_store")
        return account

    def authorization_url(
        self,
        *,
        state: str,
        code_challenge: str | None,
        redirect_uri: str,
        scopes: tuple[str, ...],
        account: str | None = None,
    ) -> str:
        return api.authorize_url(
            self._address(account),
            state=state,
            return_url=redirect_uri,
            callback_url=api.origin_of(redirect_uri) + api.KEYS_PATH,
        )

    def verify_callback(self, query: tuple[tuple[str, str], ...], account: str) -> None:
        return None

    # The held key is the grant; the first read (describe_account) confirms it.
    def exchange(
        self,
        *,
        code: str,
        code_verifier: str | None,
        redirect_uri: str,
        account: str | None = None,
    ) -> TokenGrant:
        address = self._address(account)
        if api.basic_auth(code) is None:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_grant")
        return TokenGrant(code, None, None, (api.SCOPE,), address, None, "store")

    def refresh(self, refresh_token: str, account: str | None = None) -> TokenGrant:
        raise ProviderError(ErrorKind.PERMANENT, "refresh_unsupported")

    # With the read scope Connect cannot delete its key (fact sheet section 4).
    def revoke(self, token: str, kind: str, account: str | None = None) -> RevocationOutcome:
        return "unsupported"

    def describe_account(self, access_token: str, account: str) -> AccountSnapshot:
        address = self._address(account)
        api.parse_orders(self._get(address, "orders", {"per_page": "1"}, access_token))
        return AccountSnapshot(address, None, "store", None, {"store": api.store_key(address)})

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
        address = self._address(account)
        position = (
            api.decode_position(cursor)
            if cursor is not None
            else api.first_position(since, until, self._clock())
        )
        return api.read_page(
            lambda resource, query: self._get(address, resource, query, access_token),
            position,
            api.store_key(address),
            self._monotonic,
        )

    # WooCommerce deliveries use their own route (app.services.woocommerce).
    def verify_webhook(
        self, headers: Mapping[str, str], body: bytes, now: datetime
    ) -> WebhookDelivery:
        raise WebhookRejected("signature_invalid")

    def verify_signed_request(self, signed_request: str, now: datetime) -> SignedRequest:
        raise WebhookRejected("signature_invalid")

    def confirm_deleted(
        self, access_token: str, *, stream: str, object_ids: tuple[str, ...]
    ) -> tuple[str, ...]:
        return ()


__all__ = ["StoreClient", "Transport", "WooCommerceProvider"]
