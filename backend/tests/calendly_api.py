"""A fake Calendly API for the live adapter's tests (specification 021-A4.1).

It answers the documented shapes of the fact sheet (the OAuth token with PKCE and rotating refresh
tokens, the revocation, /users/me and the webhook subscriptions) for one synthetic user, records
every request, and can fail the next one. It contacts nobody.
"""

import base64
import json
import urllib.parse
from collections.abc import Mapping
from typing import Any

from app.connectors.calendly import Reply

CLIENT_ID = "cal-synthetic-client"
CLIENT_SECRET = "cal-synthetic-secret-0123456789"
CODE = "cal-kit-code"
ACCOUNT = "KITUSER0000000001"
ORGANIZATION = "KITORG00000000001"
USER_URI = f"https://api.calendly.com/users/{ACCOUNT}"
ORGANIZATION_URI = f"https://api.calendly.com/organizations/{ORGANIZATION}"


class FakeCalendly:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Mapping[str, str], bytes | None]] = []
        self.failures: list[tuple[int, dict[str, Any], Mapping[str, str]]] = []
        self.subscriptions: dict[str, dict[str, Any]] = {}
        self.refresh_tokens = {"cal-refresh-1"}
        self.revoked: list[str] = []
        self.issued = 1
        self.me: dict[str, Any] = {
            "resource": {
                "uri": USER_URI,
                "name": "Kit Calendly User",
                "email": "kit-user@example.test",
                "current_organization": ORGANIZATION_URI,
            }
        }

    def fail_next(self, status: int, body: dict[str, Any] | None = None, **headers: str) -> None:
        self.failures.append((status, body or {}, headers))

    def _token(self) -> Reply:
        self.issued += 1
        refresh = f"cal-refresh-{self.issued}"
        self.refresh_tokens.add(refresh)
        return Reply(
            200,
            {
                "token_type": "Bearer",
                "access_token": f"cal-access-{self.issued}",
                "refresh_token": refresh,
                "created_at": 1764547200,
                "expires_in": 7200,
                "owner": USER_URI,
                "organization": ORGANIZATION_URI,
            },
        )

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> Reply:
        self.calls.append((method, url, headers, body))
        if self.failures:
            status, answer, extra = self.failures.pop(0)
            return Reply(status, answer, {name.lower(): value for name, value in extra.items()})
        parts = urllib.parse.urlsplit(url)
        path = parts.path
        if parts.netloc == "auth.calendly.com":
            form = dict(urllib.parse.parse_qsl((body or b"").decode()))
            if path == "/oauth/revoke":
                if form.get("client_id") != CLIENT_ID or form.get("client_secret") != CLIENT_SECRET:
                    return Reply(401, {"error": "invalid_client"})
                self.revoked.append(form.get("token", ""))
                return Reply(200, {})
            basic = "Basic " + base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
            if path != "/oauth/token" or headers.get("Authorization") != basic:
                return Reply(401, {"error": "invalid_client"})
            if form.get("grant_type") == "authorization_code":
                if form.get("code") == CODE and form.get("code_verifier"):
                    return self._token()
            if form.get("grant_type") == "refresh_token":
                held = form.get("refresh_token")
                if held in self.refresh_tokens:
                    self.refresh_tokens.discard(held)  # single use (rotation)
                    return self._token()
            return Reply(400, {"error": "invalid_grant"})
        if not str(headers.get("Authorization", "")).startswith("Bearer cal-access-"):
            return Reply(401, {"title": "Unauthenticated"})
        if path == "/users/me" and method == "GET":
            return Reply(200, self.me)
        if path == "/webhook_subscriptions" and method == "POST":
            data = json.loads(body or b"{}")
            if any(item["callback_url"] == data.get("url") for item in self.subscriptions.values()):
                return Reply(409, {"title": "Already Exists"})
            uuid = f"KITSUB{len(self.subscriptions) + 1:011d}"
            resource = {
                "uri": f"https://api.calendly.com/webhook_subscriptions/{uuid}",
                "callback_url": data.get("url"),
                "state": "active",
                "events": data.get("events"),
                "scope": data.get("scope"),
                "organization": data.get("organization"),
                "user": data.get("user"),
                "signing_key": data.get("signing_key"),
            }
            self.subscriptions[uuid] = resource
            return Reply(201, {"resource": resource})
        if path.startswith("/webhook_subscriptions/") and method == "DELETE":
            uuid = path.rsplit("/", 1)[1]
            if self.subscriptions.pop(uuid, None) is None:
                return Reply(404, {"title": "Resource Not Found"})
            return Reply(204, {})
        return Reply(404, {"title": "Resource Not Found"})
