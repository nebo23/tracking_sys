"""Calendly bookings through OAuth (specification 021-A4.1, D-122 WA-4).

A Calendly connection authorizes Connect to create, for the person's own Calendly user, a webhook
subscription whose deliveries arrive on a Calendly integration source
(app.services.calendly_bookings). The connection itself reads no stream. Every shape below comes
from Calendly's official documentation read on 2026-12-01
(specs/021-growth-backlog/fact-sheet-021-a4-1-calendly.md); none was observed live:
- Authorization code with PKCE S256, which Calendly requires, at auth.calendly.com/oauth/authorize
  and /oauth/token (client credentials by HTTP Basic). Access tokens last two hours; a refresh
  token does not expire until it is used and is revoked by its use (rotation). POST /oauth/revoke
  revokes a token.
- GET /users/me (users:read) answers the user's uri, its canonical identifier, and the URI of its
  current organization; the user's UUID is the last segment of the uri.
- POST /webhook_subscriptions (webhooks:write) with url, events, organization, user, scope "user"
  and an optional signing_key answers the subscription's uri; 409 means a subscription with this
  URL exists. DELETE /webhook_subscriptions/{uuid} answers 204.
- Requests are limited to 50 per user per minute on the Free plan (500 on paid plans); a 429
  defers.
Nothing here logs a URL, token, key or answer.
"""

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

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
from app.security import now_utc

AUTH = "https://auth.calendly.com"
API = "https://api.calendly.com"
TIMEOUT = 20
SCOPES = ("users:read", "webhooks:read", "webhooks:write", "scheduled_events:read")
EVENTS = ("invitee.created", "invitee.canceled")
VERSION = "calendly-api-2026-12-01"
# A Calendly resource UUID, the last segment of its URI.
RESOURCE = re.compile(r"[A-Za-z0-9-]{1,64}")
USER_URI = re.compile(r"https://api[.]calendly[.]com/users/([A-Za-z0-9-]{1,64})")
ORGANIZATION_URI = re.compile(r"https://api[.]calendly[.]com/organizations/([A-Za-z0-9-]{1,64})")
SUBSCRIPTION_URI = re.compile(
    r"https://api[.]calendly[.]com/webhook_subscriptions/([A-Za-z0-9-]{1,64})"
)
LABEL_LIMIT = 200
THROTTLE_WAIT = 60
CAPABILITY = Capability(
    provider="calendly",
    version=VERSION,
    pkce="S256",
    refresh=True,
    revocation_scope="token",
    scopes=SCOPES,
    cost_unit="request",
    daily_quota=None,
    require_all_scopes=True,
    intake=True,
)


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


@dataclass(frozen=True)
class CalendlyUser:
    user_uri: str
    organization_uri: str


# The extra operations of a bookings connection (021-A4.1); the synthetic twin has them too.
class BookingsApi(Protocol):
    def current_user(self, access_token: str) -> CalendlyUser: ...

    def create_subscription(
        self, access_token: str, user: CalendlyUser, url: str, signing_key: str
    ) -> str: ...

    def delete_subscription(self, access_token: str, subscription: str) -> bool: ...


def http_error(reply: Reply) -> ProviderError | None:
    if reply.status < 400:
        return None
    if reply.status == 401:
        return ProviderError(ErrorKind.UNAUTHORIZED, "invalid_token")
    if reply.status == 403:
        return ProviderError(ErrorKind.FORBIDDEN, "permission")
    if reply.status == 429:
        return ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", THROTTLE_WAIT)
    if reply.status >= 500:
        return ProviderError(ErrorKind.RETRYABLE, "unavailable")
    return ProviderError(ErrorKind.PERMANENT, "rejected")


def user_of(body: Any) -> tuple[CalendlyUser | None, str | None]:
    resource = body.get("resource") if isinstance(body, dict) else None
    if not isinstance(resource, dict):
        return None, None
    uri, organization = resource.get("uri"), resource.get("current_organization")
    if not (isinstance(uri, str) and USER_URI.fullmatch(uri)):
        return None, None
    if not (isinstance(organization, str) and ORGANIZATION_URI.fullmatch(organization)):
        return None, None
    name = resource.get("name")
    label = " ".join(name.split())[:LABEL_LIMIT] if isinstance(name, str) and name.strip() else None
    return CalendlyUser(uri, organization), label


def user_uuid(user_uri: str) -> str:
    match = USER_URI.fullmatch(user_uri)
    assert match is not None
    return match.group(1)


class CalendlyProvider:
    capability = CAPABILITY

    # transport None sends real requests through http_send, looked up when each call is made.
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        transport: Transport | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._client_id, self._secret = client_id, client_secret
        self._transport, self._clock = transport, clock or now_utc

    def __repr__(self) -> str:
        return "CalendlyProvider()"

    def _call(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> Reply:
        return (self._transport or http_send)(method, url, headers, body)

    def _api(
        self, method: str, path: str, token: str, body: Mapping[str, Any] | None = None
    ) -> Reply:
        headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        return self._call(method, f"{API}{path}", headers, data)

    def _basic(self) -> str:
        pair = f"{self._client_id}:{self._secret}".encode()
        return "Basic " + base64.b64encode(pair).decode()

    def _token(self, form: Mapping[str, str]) -> TokenGrant:
        reply = self._call(
            "POST",
            f"{AUTH}/oauth/token",
            {
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "Authorization": self._basic(),
            },
            urllib.parse.urlencode(form).encode(),
        )
        body = reply.body if isinstance(reply.body, dict) else {}
        token = body.get("access_token")
        if reply.status in (400, 401) or (reply.status < 400 and not isinstance(token, str)):
            raise ProviderError(ErrorKind.UNAUTHORIZED, "invalid_grant")
        error = http_error(reply)
        if error is not None:
            raise error
        assert isinstance(token, str)
        seconds = body.get("expires_in")
        valid = isinstance(seconds, int) and not isinstance(seconds, bool) and seconds > 0
        refresh = body.get("refresh_token")
        scope = body.get("scope")
        return TokenGrant(
            token,
            refresh if isinstance(refresh, str) and refresh else None,
            self._clock() + timedelta(seconds=seconds) if valid else None,
            tuple(scope.split()) if isinstance(scope, str) else SCOPES,
            "",
        )

    def authorization_url(
        self,
        *,
        state: str,
        code_challenge: str | None,
        redirect_uri: str,
        scopes: tuple[str, ...],
    ) -> str:
        if code_challenge is None:
            raise ProviderError(ErrorKind.PERMANENT, "pkce_required")
        query = {
            "client_id": self._client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": code_challenge,
        }
        return f"{AUTH}/oauth/authorize?{urllib.parse.urlencode(query)}"

    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
        if code_verifier is not None:
            form["code_verifier"] = code_verifier
        grant = self._token(form)
        user, label = self.current_user_and_label(grant.access_token)
        if user is None:
            return TokenGrant(
                grant.access_token,
                grant.refresh_token,
                grant.access_expires_at,
                grant.scopes,
                "",
                refusal="account_unknown",
            )
        return TokenGrant(
            grant.access_token,
            grant.refresh_token,
            grant.access_expires_at,
            grant.scopes,
            user_uuid(user.user_uri),
            label,
            "user",
        )

    def refresh(self, refresh_token: str) -> TokenGrant:
        return self._token({"grant_type": "refresh_token", "refresh_token": refresh_token})

    def revoke(self, token: str, kind: str) -> RevocationOutcome:
        reply = self._call(
            "POST",
            f"{AUTH}/oauth/revoke",
            {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            urllib.parse.urlencode(
                {"client_id": self._client_id, "client_secret": self._secret, "token": token}
            ).encode(),
        )
        if reply.status == 200:
            return "done"
        error = http_error(reply)
        if error is not None and error.kind in (ErrorKind.RETRYABLE, ErrorKind.RATE_LIMITED):
            raise error
        return "failed"

    def current_user_and_label(self, access_token: str) -> tuple[CalendlyUser | None, str | None]:
        reply = self._api("GET", "/users/me", access_token)
        error = http_error(reply)
        if error is not None:
            raise error
        return user_of(reply.body)

    def current_user(self, access_token: str) -> CalendlyUser:
        user, _ = self.current_user_and_label(access_token)
        if user is None:
            raise ProviderError(ErrorKind.PERMANENT, "account_unknown")
        return user

    # Create the user-scope subscription of invitee.created and invitee.canceled; its UUID.
    def create_subscription(
        self, access_token: str, user: CalendlyUser, url: str, signing_key: str
    ) -> str:
        reply = self._api(
            "POST",
            "/webhook_subscriptions",
            access_token,
            {
                "url": url,
                "events": list(EVENTS),
                "organization": user.organization_uri,
                "user": user.user_uri,
                "scope": "user",
                "signing_key": signing_key,
            },
        )
        if reply.status == 409:
            raise ProviderError(ErrorKind.PERMANENT, "subscription_exists")
        error = http_error(reply)
        if error is not None:
            raise error
        resource = reply.body.get("resource") if isinstance(reply.body, dict) else None
        uri = resource.get("uri") if isinstance(resource, dict) else None
        match = SUBSCRIPTION_URI.fullmatch(uri) if isinstance(uri, str) else None
        if match is None:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
        return match.group(1)

    # True when the subscription is gone (204, or 404 because it no longer exists).
    def delete_subscription(self, access_token: str, subscription: str) -> bool:
        if not RESOURCE.fullmatch(subscription):
            return True
        reply = self._api("DELETE", f"/webhook_subscriptions/{subscription}", access_token)
        if reply.status in (204, 404):
            return True
        error = http_error(reply)
        if error is not None:
            raise error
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
