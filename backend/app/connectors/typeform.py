"""Typeform forms through OAuth (specification 021-A3.2, D-122 WA-2).

A Typeform connection authorizes Connect to list the person's forms and to register, on one form
of the person's own account, a webhook whose submissions arrive on a Typeform integration source
(app.services.typeform_forms). The connection itself reads no stream. Every shape below comes
from Typeform's official documentation read on 2026-12-01
(specs/021-growth-backlog/fact-sheet-021-a3-2-typeform.md); none was observed live:
- Authorization code grant at api.typeform.com/oauth/authorize (client_id, redirect_uri, a
  space-delimited scope, state) and /oauth/token with the client secret. PKCE is not stated, so
  none is sent. An access token lasts one week; the offline scope adds a refresh token, and a
  refresh invalidates the old refresh token (rotation). No revocation endpoint is stated.
- GET /me (accounts:read) "retrieve[s] basic information": its fields are not stated, so the
  account is identified by user_id or account_id when the answer has one, and the connect is
  refused (account_unknown) otherwise; the live check records the answer's shape. No email is
  kept.
- GET /forms (forms:read) pages of at most 200 forms; GET /forms/{id} lists the form's hidden
  field names (hidden) and its responses address (_links.responses), whose host names the
  region: the EU Responses Data Center (api.typeform.eu) is not supported.
- PUT and DELETE /forms/{id}/webhooks/{tag} (webhooks:write) register and remove the form's
  webhook with Connect's URL and a secret Connect generated; DELETE answers 204, or 404 when the
  webhook is gone.
- The Create API allows two requests per second per account; a 429 defers.
Nothing here logs a URL, token, secret or answer.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal, Protocol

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
    TokenGrant,
    WebhookDelivery,
    WebhookRejected,
)
from app.security import now_utc

API = "https://api.typeform.com"
TIMEOUT = 20
SCOPES = ("forms:read", "webhooks:read", "webhooks:write", "accounts:read", "offline")
VERSION = "typeform-api-2026-12-01"
# A form ID as it appears in a form's address and in form_response.form_id.
FORM_ID = re.compile(r"[A-Za-z0-9]{1,32}")
# The account identity of GET /me: letters, digits, dashes and underscores.
ACCOUNT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
FORM_PAGE = 200
FORM_PAGES = 5
TITLE_LIMIT = 200
THROTTLE_WAIT = 60
BUCKET = QuotaBucket("typeform_api", "request", daily_quota=100_000, connection_daily=1_000)
CAPABILITY = Capability(
    provider="typeform",
    version=VERSION,
    pkce=None,
    refresh=True,
    revocation_scope="unsupported",
    scopes=SCOPES,
    cost_unit="request",
    daily_quota=None,
    require_all_scopes=True,
    # The worker refreshes a token unused for five days, before the one-week access token ends,
    # which also keeps the rotating refresh token in use.
    authorization_check_days=5,
    buckets=(BUCKET,),
    intake=True,
)
Region = Literal["default", "eu"]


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
class FormItem:
    form_id: str
    title: str | None


@dataclass(frozen=True)
class FormDetail:
    form_id: str
    title: str | None
    hidden: tuple[str, ...]
    region: Region


# The extra operations of a forms connection (021-A3.2); the synthetic twin has them too.
class FormsApi(Protocol):
    def list_forms(self, access_token: str) -> tuple[FormItem, ...]: ...

    def form(self, access_token: str, form_id: str) -> FormDetail | None: ...

    def put_webhook(
        self, access_token: str, form_id: str, tag: str, url: str, secret: str
    ) -> None: ...

    def delete_webhook(self, access_token: str, form_id: str, tag: str) -> bool: ...


def valid_form_id(value: object) -> bool:
    return isinstance(value, str) and FORM_ID.fullmatch(value) is not None


def http_error(reply: Reply) -> ProviderError | None:
    if reply.status < 400:
        return None
    if reply.status == 401:
        return ProviderError(ErrorKind.UNAUTHORIZED, "invalid_token")
    if reply.status == 403:
        return ProviderError(ErrorKind.FORBIDDEN, "permission")
    if reply.status == 429:
        wait = reply.headers.get("retry-after", "")
        seconds = int(wait) if wait.isdigit() and 0 < int(wait) <= 86400 else THROTTLE_WAIT
        return ProviderError(ErrorKind.RATE_LIMITED, "rate_limited", seconds)
    if reply.status >= 500:
        return ProviderError(ErrorKind.RETRYABLE, "unavailable")
    return ProviderError(ErrorKind.PERMANENT, "rejected")


def _title(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text[:TITLE_LIMIT] if text else None


# The region of a form from the host of its responses address (fact sheet section 1, point 8).
def region_of(links: Any) -> Region:
    address = links.get("responses") if isinstance(links, dict) else None
    host = urllib.parse.urlsplit(address).hostname if isinstance(address, str) else None
    return "eu" if host is not None and host.endswith("typeform.eu") else "default"


def parse_forms(body: Any) -> tuple[tuple[FormItem, ...], int]:
    items = body.get("items") if isinstance(body, dict) else None
    count = body.get("page_count") if isinstance(body, dict) else None
    forms = tuple(
        FormItem(item["id"], _title(item.get("title")))
        for item in (items if isinstance(items, list) else [])
        if isinstance(item, dict) and valid_form_id(item.get("id"))
    )
    pages = count if isinstance(count, int) and not isinstance(count, bool) and count > 0 else 1
    return forms, pages


def parse_form(body: Any, form_id: str) -> FormDetail | None:
    if not isinstance(body, dict) or body.get("id") != form_id:
        return None
    hidden = body.get("hidden")
    names = tuple(
        item for item in (hidden if isinstance(hidden, list) else []) if isinstance(item, str)
    )
    return FormDetail(form_id, _title(body.get("title")), names, region_of(body.get("_links")))


# The account identity of GET /me (fields not stated: user_id or account_id), or None.
def account_of(body: Any) -> tuple[str | None, str | None]:
    if not isinstance(body, dict):
        return None, None
    for name in ("user_id", "account_id"):
        value = body.get(name)
        if isinstance(value, int) and not isinstance(value, bool):
            value = str(value)
        if isinstance(value, str) and ACCOUNT_ID.fullmatch(value):
            alias = body.get("alias")
            return value, _title(alias) if isinstance(alias, str) else None
    return None, None


class TypeformProvider:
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
        return "TypeformProvider()"

    def _send(
        self, method: str, path: str, token: str | None, body: Mapping[str, Any] | None = None
    ) -> Reply:
        headers = {"Accept": "application/json"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        return (self._transport or http_send)(method, f"{API}{path}", headers, data)

    def _token(self, form: Mapping[str, str]) -> TokenGrant:
        reply = (self._transport or http_send)(
            "POST",
            f"{API}/oauth/token",
            {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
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
        scopes = tuple(scope.split()) if isinstance(scope, str) else ()
        return TokenGrant(
            token,
            refresh if isinstance(refresh, str) and refresh else None,
            self._clock() + timedelta(seconds=seconds) if valid else None,
            scopes,
            "",
        )

    def _identified(self, grant: TokenGrant) -> TokenGrant:
        reply = self._send("GET", "/me", grant.access_token)
        error = http_error(reply)
        if error is not None:
            raise error
        account, alias = account_of(reply.body)
        # The token answer may name no scope; the authorized ones are those requested, which the
        # runtime checks (require_all_scopes).
        scopes = grant.scopes or SCOPES
        if account is None:
            return TokenGrant(
                grant.access_token,
                grant.refresh_token,
                grant.access_expires_at,
                scopes,
                "",
                refusal="account_unknown",
            )
        return TokenGrant(
            grant.access_token,
            grant.refresh_token,
            grant.access_expires_at,
            scopes,
            account,
            alias,
            "account",
        )

    def authorization_url(
        self,
        *,
        state: str,
        code_challenge: str | None,
        redirect_uri: str,
        scopes: tuple[str, ...],
    ) -> str:
        query = {
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(scopes),
            "state": state,
        }
        return f"{API}/oauth/authorize?{urllib.parse.urlencode(query)}"

    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        grant = self._token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "client_id": self._client_id,
                "client_secret": self._secret,
                "redirect_uri": redirect_uri,
            }
        )
        return self._identified(grant)

    def refresh(self, refresh_token: str) -> TokenGrant:
        grant = self._token(
            {
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": self._client_id,
                "client_secret": self._secret,
            }
        )
        return TokenGrant(
            grant.access_token,
            grant.refresh_token,
            grant.access_expires_at,
            grant.scopes or SCOPES,
            "",
        )

    # No revocation endpoint is stated; the person removes Connect in Typeform's settings.
    def revoke(self, token: str, kind: str) -> RevocationOutcome:
        return "unsupported"

    def list_forms(self, access_token: str) -> tuple[FormItem, ...]:
        forms: list[FormItem] = []
        page, pages = 1, 1
        while page <= min(pages, FORM_PAGES):
            query = urllib.parse.urlencode({"page": page, "page_size": FORM_PAGE})
            reply = self._send("GET", f"/forms?{query}", access_token)
            error = http_error(reply)
            if error is not None:
                raise error
            found, pages = parse_forms(reply.body)
            forms.extend(found)
            page += 1
        return tuple(forms)

    def form(self, access_token: str, form_id: str) -> FormDetail | None:
        if not valid_form_id(form_id):
            return None
        reply = self._send("GET", f"/forms/{form_id}", access_token)
        if reply.status == 404:
            return None
        error = http_error(reply)
        if error is not None:
            raise error
        return parse_form(reply.body, form_id)

    def put_webhook(self, access_token: str, form_id: str, tag: str, url: str, secret: str) -> None:
        if not valid_form_id(form_id):
            raise ProviderError(ErrorKind.PERMANENT, "invalid_form")
        reply = self._send(
            "PUT",
            f"/forms/{form_id}/webhooks/{urllib.parse.quote(tag, safe='')}",
            access_token,
            {
                "url": url,
                "enabled": True,
                "secret": secret,
                "verify_ssl": True,
                "event_types": {"form_response": True},
            },
        )
        error = http_error(reply)
        if error is not None:
            raise error

    # True when the webhook is gone (204, or 404 because it no longer exists).
    def delete_webhook(self, access_token: str, form_id: str, tag: str) -> bool:
        if not valid_form_id(form_id):
            return True
        reply = self._send(
            "DELETE", f"/forms/{form_id}/webhooks/{urllib.parse.quote(tag, safe='')}", access_token
        )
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
