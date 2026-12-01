"""A fake HighLevel API for the live adapter's tests (specification 021-A4.2).

It answers the documented shapes of the fact sheet (the OAuth token of a Location or Company
install with rotating refresh tokens, GET /locations/{id}, GET /opportunities/{id} and GET
/calendars/events/appointments/{id}, each with its Version header) for one synthetic location,
records every request, and can fail the next one. It contacts nobody.
"""

import urllib.parse
from collections.abc import Mapping
from typing import Any

from app.connectors.gohighlevel import Reply

CLIENT_ID = "ghl-synthetic-client-0001"
CLIENT_SECRET = "ghl-synthetic-secret-0123456789"
CODE = "ghl-kit-code"
COMPANY_CODE = "ghl-kit-company-code"
# An agency (Company) token whose answer still names a location: it is refused all the same.
MIXED_CODE = "ghl-kit-mixed-code"
LOCATION = "KITLOC0000000000001"
OPPORTUNITY = "KITOPP0000000000001"
APPOINTMENT = "KITAPT0000000000001"
SCOPE = "locations.readonly opportunities.readonly calendars/events.readonly"
VERSIONS = {"locations": "2021-07-28", "opportunities": "2021-07-28", "calendars": "2021-04-15"}


class FakeHighLevel:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Mapping[str, str], bytes | None]] = []
        self.failures: list[tuple[int, dict[str, Any]]] = []
        self.refresh_tokens = {"ghl-refresh-1"}
        self.issued = 1
        self.opportunities: dict[str, dict[str, Any]] = {
            OPPORTUNITY: {
                "id": OPPORTUNITY,
                "name": "Kit deal (never read)",
                "monetaryValue": 500,
                "pipelineId": "KITPIPE000000000001",
                "pipelineStageId": "KITSTAGE00000000001",
                "assignedTo": "KITUSER000000000001",
                "status": "open",
                "source": "kit",
                "contactId": "KITCONTACT000000001",
                "locationId": LOCATION,
            }
        }
        self.appointments: dict[str, dict[str, Any]] = {
            APPOINTMENT: {
                "id": APPOINTMENT,
                "calendarId": "KITCAL0000000000001",
                "contactId": "KITCONTACT000000001",
                "title": "Kit call (never read)",
                "appointmentStatus": "confirmed",
                "startTime": "2026-12-03T10:00:00+02:00",
                "endTime": "2026-12-03T10:30:00+02:00",
                "notes": "never read",
                "locationId": LOCATION,
            }
        }

    def fail_next(self, status: int, body: dict[str, Any] | None = None) -> None:
        self.failures.append((status, body or {}))

    def _token(self, company: bool = False, location: bool | None = None) -> Reply:
        self.issued += 1
        refresh = f"ghl-refresh-{self.issued}"
        self.refresh_tokens.add(refresh)
        body: dict[str, Any] = {
            "access_token": f"ghl-access-{self.issued}",
            "token_type": "Bearer",
            "expires_in": 86399,
            "refresh_token": refresh,
            "scope": SCOPE,
            "userType": "Company" if company else "Location",
            "companyId": "KITCOMPANY000000001",
            "userId": "KITUSER000000000001",
        }
        if (not company) if location is None else location:
            body["locationId"] = LOCATION
        return Reply(200, body)

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        self.calls.append((method, url, headers, body))
        if self.failures:
            status, answer = self.failures.pop(0)
            return Reply(status, answer)
        parts = urllib.parse.urlsplit(url)
        if parts.netloc != "services.leadconnectorhq.com":
            return Reply(404, {})
        path = parts.path
        if path == "/oauth/token" and method == "POST":
            form = dict(urllib.parse.parse_qsl((body or b"").decode()))
            if form.get("client_id") != CLIENT_ID or form.get("client_secret") != CLIENT_SECRET:
                return Reply(401, {"error": "invalid_client"})
            if form.get("grant_type") == "authorization_code" and form.get("redirect_uri"):
                if form.get("code") == CODE and form.get("user_type") == "Location":
                    return self._token()
                if form.get("code") == COMPANY_CODE:
                    return self._token(company=True)
                if form.get("code") == MIXED_CODE:
                    return self._token(company=True, location=True)
            if form.get("grant_type") == "refresh_token":
                held = form.get("refresh_token")
                if held in self.refresh_tokens:
                    self.refresh_tokens.discard(held)  # used once (rotation)
                    return self._token()
            return Reply(400, {"error": "invalid_grant"})
        if not str(headers.get("Authorization", "")).startswith("Bearer ghl-access-"):
            return Reply(401, {"message": "Invalid JWT"})
        section = path.strip("/").split("/", 1)[0]
        if headers.get("Version") != VERSIONS.get(section):
            return Reply(400, {"message": "version header missing"})
        if path == f"/locations/{LOCATION}" and method == "GET":
            return Reply(200, {"location": {"id": LOCATION, "name": "  Kit   Location  "}})
        if path.startswith("/opportunities/") and method == "GET":
            found = self.opportunities.get(path.rsplit("/", 1)[1])
            return Reply(200, {"opportunity": found}) if found else Reply(404, {})
        if path.startswith("/calendars/events/appointments/") and method == "GET":
            found = self.appointments.get(path.rsplit("/", 1)[1])
            return Reply(200, {"appointment": found}) if found else Reply(404, {})
        return Reply(404, {})
