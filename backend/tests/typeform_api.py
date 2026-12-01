"""A fake Typeform API for the live adapter's tests (specification 021-A3.2).

It answers the documented shapes of the fact sheet (OAuth token, /me, /forms, /forms/{id} and
the webhooks of a form) for one synthetic account, records every request, and can fail the next
one. It contacts nobody.
"""

import json
import urllib.parse
from collections.abc import Mapping
from typing import Any

from app.connectors.typeform import Reply

CLIENT_ID = "tf-synthetic-client"
CLIENT_SECRET = "tf-synthetic-secret-0123456789"
CODE = "tf-kit-code"
ACCOUNT = "tfacct01"
FORM = "kitForm1"


class FakeTypeform:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Mapping[str, str], bytes | None]] = []
        self.failures: list[tuple[int, dict[str, Any], Mapping[str, str]]] = []
        self.forms: dict[str, dict[str, Any]] = {
            FORM: {
                "id": FORM,
                "title": "Kit lead form",
                "hidden": ["ts_ref", "utm_source"],
                "_links": {"responses": f"https://api.typeform.com/forms/{FORM}/responses"},
            }
        }
        self.webhooks: dict[tuple[str, str], dict[str, Any]] = {}
        self.refresh_tokens = {"tf-refresh-1"}
        self.issued = 1
        self.me: dict[str, Any] = {"alias": "Kit Account", "user_id": ACCOUNT, "language": "en"}

    def fail_next(self, status: int, body: dict[str, Any] | None = None, **headers: str) -> None:
        self.failures.append((status, body or {}, headers))

    def _token(self) -> Reply:
        self.issued += 1
        refresh = f"tf-refresh-{self.issued}"
        self.refresh_tokens.add(refresh)
        return Reply(
            200,
            {
                "access_token": f"tf-access-{self.issued}",
                "token_type": "bearer",
                "expires_in": 604800,
                "refresh_token": refresh,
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
        if path == "/oauth/token":
            form = dict(urllib.parse.parse_qsl((body or b"").decode()))
            if form.get("client_id") != CLIENT_ID or form.get("client_secret") != CLIENT_SECRET:
                return Reply(401, {"code": "invalid_client"})
            if form.get("grant_type") == "authorization_code" and form.get("code") == CODE:
                return self._token()
            if form.get("grant_type") == "refresh_token":
                held = form.get("refresh_token")
                if held in self.refresh_tokens:
                    self.refresh_tokens.discard(held)  # rotation
                    return self._token()
            return Reply(400, {"code": "invalid_grant"})
        if not str(headers.get("Authorization", "")).startswith("Bearer tf-access-"):
            return Reply(401, {"code": "UNAUTHORIZED"})
        if path == "/me" and method == "GET":
            return Reply(200, self.me)
        if path == "/forms" and method == "GET":
            items = [
                {"id": item["id"], "title": item["title"], "_links": {"display": "https://x"}}
                for item in self.forms.values()
            ]
            return Reply(200, {"total_items": len(items), "page_count": 1, "items": items})
        pieces = path.strip("/").split("/")
        if len(pieces) == 2 and pieces[0] == "forms" and method == "GET":
            found = self.forms.get(pieces[1])
            return Reply(200, found) if found else Reply(404, {"code": "FORM_NOT_FOUND"})
        if len(pieces) == 4 and pieces[0] == "forms" and pieces[2] == "webhooks":
            key = (pieces[1], urllib.parse.unquote(pieces[3]))
            if pieces[1] not in self.forms:
                return Reply(404, {"code": "FORM_NOT_FOUND"})
            if method == "PUT":
                self.webhooks[key] = json.loads(body or b"{}")
                return Reply(200, {"form_id": key[0], "tag": key[1], **self.webhooks[key]})
            if method == "DELETE":
                return Reply(204 if self.webhooks.pop(key, None) is not None else 404, {})
        return Reply(404, {"code": "NOT_FOUND"})
