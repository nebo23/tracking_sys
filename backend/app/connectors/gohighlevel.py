"""HighLevel (GoHighLevel) CRM connections (specification 021-A4.2, D-122 WA-5, D-133 (1)).

A HighLevel connection authorizes Connect, through the owner's Private Marketplace app, to read
one sub-account (a location): its name, and the opportunity or appointment that a signed webhook
names (read-through, D-133 (1)). The webhook URL is configured once in the app, so every location
that installed it delivers to one app-level route (app.services.gohighlevel_crm), which routes an
event by its locationId. The connection itself reads no stream. Every shape below comes from
HighLevel's official documentation read on 2026-12-01
(specs/021-growth-backlog/fact-sheet-021-a4-2-gohighlevel.md); none was observed live:
- The install link opens /oauth/chooselocation with state, without PKCE (PKCE is not supported for
  Marketplace installs). POST services.leadconnectorhq.com/oauth/token takes client_id,
  client_secret, grant_type, code or refresh_token, user_type and redirect_uri, and answers
  access_token, expires_in, refresh_token, scope, userType, companyId, userId and, for a Location
  token, locationId. Access tokens last about 24 hours; a refresh token lasts a year or until it
  is used. No revocation endpoint is documented: access ends when the location uninstalls the app.
- GET /locations/{id} (Version 2021-07-28) answers the location's name; GET /opportunities/{id}
  (Version 2021-07-28) and GET /calendars/events/appointments/{id} (Version 2021-04-15) answer the
  current object.
- 100 requests per 10 seconds and 200,000 per day per app and location; a 429 has no Retry-After.
- Webhooks are signed with HighLevel's Ed25519 key in X-GHL-Signature; PUBLIC_KEY below is the key
  the documentation publishes. The legacy RSA X-WH-Signature is not accepted.
Only a Location token is accepted; a Company (agency) token is refused with location_required.
Nothing here logs a URL, token or answer, and no contact, name, note, address, user or monetary
value is read into Connect.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key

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

MARKETPLACE = "https://marketplace.gohighlevel.com"
API = "https://services.leadconnectorhq.com"
TIMEOUT = 20
SCOPES = ("locations.readonly", "opportunities.readonly", "calendars/events.readonly")
VERSION = "gohighlevel-api-2026-12-01"
LOCATIONS_VERSION = "2021-07-28"
OPPORTUNITIES_VERSION = "2021-07-28"
APPOINTMENTS_VERSION = "2021-04-15"
# HighLevel identifiers (locations, opportunities, pipelines, stages, appointments, calendars).
IDENTIFIER = re.compile(r"[A-Za-z0-9]{1,64}")
LABEL_LIMIT = 200
THROTTLE_WAIT = 10
OPPORTUNITY_STATUSES = ("open", "won", "lost", "abandoned")
APPOINTMENT_STATUSES = ("new", "confirmed", "cancelled", "showed", "noshow", "invalid")
# HighLevel's published webhook verification key ("Current", fact sheet section 1, point 4).
PUBLIC_KEY_PEM = (
    b"-----BEGIN PUBLIC KEY-----\n"
    b"MCowBQYDK2VwAyEAi2HR1srL4o18O8BRa7gVJY7G7bupbN3H9AwJrHCDiOg=\n"
    b"-----END PUBLIC KEY-----\n"
)
CAPABILITY = Capability(
    provider="gohighlevel",
    version=VERSION,
    pkce=None,
    refresh=True,
    revocation_scope="unsupported",
    scopes=SCOPES,
    cost_unit="request",
    daily_quota=None,
    require_all_scopes=True,
    intake=True,
)


def public_key() -> Ed25519PublicKey:
    key = load_pem_public_key(PUBLIC_KEY_PEM)
    assert isinstance(key, Ed25519PublicKey)
    return key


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


# The current state of one opportunity: only its identifiers and status are kept (D-133 (1)).
@dataclass(frozen=True)
class Opportunity:
    opportunity_id: str
    location_id: str | None
    pipeline_id: str
    stage_id: str
    status: str


# The current state of one appointment: its identifiers, status and schedule only.
@dataclass(frozen=True)
class Appointment:
    appointment_id: str
    location_id: str | None
    calendar_id: str | None
    status: str
    start_at: datetime | None
    end_at: datetime | None


# The extra operations of a CRM connection (021-A4.2); the synthetic twin has them too. A read
# answers None when the object does not exist (HighLevel answers 404).
class CrmApi(Protocol):
    def opportunity(self, access_token: str, opportunity_id: str) -> Opportunity | None: ...

    def appointment(self, access_token: str, appointment_id: str) -> Appointment | None: ...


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


def identifier(value: Any) -> str | None:
    return value if isinstance(value, str) and IDENTIFIER.fullmatch(value) else None


def moment(value: Any) -> datetime | None:
    if not isinstance(value, str) or not 10 <= len(value) <= 40:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else None


# One opportunity of GET /opportunities/{id}, or None when the answer cannot be read. The name,
# contact, monetary value, assigned user and source are never read.
def opportunity_of(body: Any) -> Opportunity | None:
    item = body.get("opportunity") if isinstance(body, dict) else None
    if not isinstance(item, dict):
        return None
    found = identifier(item.get("id"))
    pipeline, stage = identifier(item.get("pipelineId")), identifier(item.get("pipelineStageId"))
    status = item.get("status")
    location = item.get("locationId")
    if found is None or pipeline is None or stage is None or status not in OPPORTUNITY_STATUSES:
        return None
    if location is not None and identifier(location) is None:
        return None
    return Opportunity(found, location, pipeline, stage, status)


# One appointment of GET /calendars/events/appointments/{id}, or None when it cannot be read.
# The title, notes, address, contact and users are never read.
def appointment_of(body: Any) -> Appointment | None:
    item = body.get("appointment") if isinstance(body, dict) else None
    if not isinstance(item, dict):
        item = body.get("event") if isinstance(body, dict) else None
    if not isinstance(item, dict):
        return None
    found = identifier(item.get("id"))
    status = item.get("appointmentStatus")
    location, calendar = item.get("locationId"), item.get("calendarId")
    start, end = item.get("startTime"), item.get("endTime")
    start_at = moment(start) if start is not None else None
    end_at = moment(end) if end is not None else None
    if found is None or status not in APPOINTMENT_STATUSES:
        return None
    if (location is not None and identifier(location) is None) or (
        calendar is not None and identifier(calendar) is None
    ):
        return None
    if (start is not None and start_at is None) or (end is not None and end_at is None):
        return None
    return Appointment(found, location, calendar, status, start_at, end_at)


class GoHighLevelProvider:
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
        return "GoHighLevelProvider()"

    def _call(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> Reply:
        return (self._transport or http_send)(method, url, headers, body)

    def _api(self, path: str, token: str, version: str) -> Reply:
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "Version": version,
        }
        return self._call("GET", f"{API}{path}", headers, None)

    def _token(self, form: Mapping[str, str]) -> tuple[TokenGrant, dict[str, Any]]:
        reply = self._call(
            "POST",
            f"{API}/oauth/token",
            {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            urllib.parse.urlencode(
                {"client_id": self._client_id, "client_secret": self._secret, **form}
            ).encode(),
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
        grant = TokenGrant(
            token,
            refresh if isinstance(refresh, str) and refresh else None,
            self._clock() + timedelta(seconds=seconds) if valid else None,
            tuple(scope.split()) if isinstance(scope, str) else (),
            "",
        )
        return grant, body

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
            "client_id": self._client_id,
            "scope": " ".join(scopes),
            "state": state,
        }
        return f"{MARKETPLACE}/oauth/chooselocation?{urllib.parse.urlencode(query)}"

    # Exchange the install's code for a Location token. A Company token, or an answer without a
    # usable locationId, is refused (location_required); the label is the location's name.
    def exchange(self, *, code: str, code_verifier: str | None, redirect_uri: str) -> TokenGrant:
        grant, body = self._token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "user_type": "Location",
                "redirect_uri": redirect_uri,
            }
        )
        location = identifier(body.get("locationId"))
        if body.get("userType") != "Location" or location is None:
            return TokenGrant(
                grant.access_token,
                grant.refresh_token,
                grant.access_expires_at,
                grant.scopes,
                "",
                refusal="location_required",
            )
        return TokenGrant(
            grant.access_token,
            grant.refresh_token,
            grant.access_expires_at,
            grant.scopes,
            location,
            self.location_name(grant.access_token, location),
            "location",
        )

    def refresh(self, refresh_token: str) -> TokenGrant:
        grant, _ = self._token(
            {"grant_type": "refresh_token", "refresh_token": refresh_token, "user_type": "Location"}
        )
        return grant

    # HighLevel documents no revocation; Connect destroys its own copy of the tokens.
    def revoke(self, token: str, kind: str) -> RevocationOutcome:
        return "unsupported"

    def location_name(self, access_token: str, location: str) -> str | None:
        reply = self._api(f"/locations/{location}", access_token, LOCATIONS_VERSION)
        error = http_error(reply)
        if error is not None:
            raise error
        item = reply.body.get("location") if isinstance(reply.body, dict) else None
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or not name.strip():
            return None
        return " ".join(name.split())[:LABEL_LIMIT]

    def _read(self, path: str, token: str, version: str) -> object | None:
        reply = self._api(path, token, version)
        if reply.status == 404:
            return None
        error = http_error(reply)
        if error is not None:
            raise error
        return reply.body

    def opportunity(self, access_token: str, opportunity_id: str) -> Opportunity | None:
        if identifier(opportunity_id) is None:
            return None
        body = self._read(f"/opportunities/{opportunity_id}", access_token, OPPORTUNITIES_VERSION)
        if body is None:
            return None
        found = opportunity_of(body)
        if found is None or found.opportunity_id != opportunity_id:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
        return found

    def appointment(self, access_token: str, appointment_id: str) -> Appointment | None:
        if identifier(appointment_id) is None:
            return None
        body = self._read(
            f"/calendars/events/appointments/{appointment_id}", access_token, APPOINTMENTS_VERSION
        )
        if body is None:
            return None
        found = appointment_of(body)
        if found is None or found.appointment_id != appointment_id:
            raise ProviderError(ErrorKind.PERMANENT, "invalid_answer")
        return found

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
