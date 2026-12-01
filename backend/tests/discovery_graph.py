"""In-memory Graph API for the Instagram public-profile reader (specification 021-IG-P, D-122).

A transport stand-in built from the shapes of the fact sheet (specs/021-growth-backlog/
fact-sheet-021-igp.md sections 1 and 2): the Login for Business code exchange, the long-lived
fb_exchange_token exchange, debug_token, /me/accounts with each Page's
instagram_business_account, and Business Discovery on the reader's Instagram user. It never
opens a socket. Every request is recorded with its parsed query for assertions. All values are
synthetic.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

from app.connectors.meta_ads import Reply

APP_ID = "1000000000000888"
APP_SECRET = "syntheticpublicappsecret00000000"
CONFIG_ID = "2000000000000888"
CODE = "synthetic-public-code"
SHORT_TOKEN = "EAAsyntheticshortlivedusertoken000"
TOKEN = "EAAsyntheticlonglivedusertoken0000"
READER_ID = "17841400000000555"
READER_NAME = "connect.reader"
SCOPES = [
    "instagram_basic",
    "pages_show_list",
    "pages_read_engagement",
    "instagram_manage_insights",
]
DISCOVERY = re.compile(r"business_discovery\.username\(([^)]*)\)\{(.*)\}$")


@dataclass
class Request:
    method: str
    path: str
    query: dict[str, str]


@dataclass
class DiscoveryGraph:
    scopes: list[str] = field(default_factory=lambda: list(SCOPES))
    # The Pages the person granted, each with its Instagram professional account or None.
    pages: list[dict | None] = field(
        default_factory=lambda: [{"id": READER_ID, "username": READER_NAME}]
    )
    # Public Business or Creator accounts by username: the business_discovery object Meta
    # returns for it (fields the owner hides are left out).
    profiles: dict[str, dict] = field(default_factory=dict)
    queued: list[Reply] = field(default_factory=list)
    requests: list[Request] = field(default_factory=list)
    expires_in: int = 5183944

    # Answer the next request with this reply instead (an error or a usage header).
    def fail_next(self, status: int, body: dict, headers: Mapping[str, str] | None = None) -> None:
        self.queued.append(Reply(status, body, dict(headers or {})))

    def __call__(self, method: str, url: str, form: Mapping[str, str] | None = None) -> Reply:
        parts = urlsplit(url)
        assert parts.scheme == "https" and parts.netloc == "graph.facebook.com", "Graph only"
        assert parts.path.startswith("/v27.0/"), "Graph v27.0 only"
        assert method == "GET" and form is None, "the reader only reads"
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        path = parts.path.removeprefix("/v27.0/")
        self.requests.append(Request(method, path, query))
        if self.queued:
            return self.queued.pop(0)
        if path == "oauth/access_token":
            return self._token(query)
        if path == "debug_token":
            if query.get("access_token") != f"{APP_ID}|{APP_SECRET}":
                return _error(400, 190, "Invalid OAuth access token.")
            return Reply(
                200,
                {
                    "data": {
                        "app_id": APP_ID,
                        "type": "USER",
                        "application": "Synthetic app",
                        "is_valid": query.get("input_token") == TOKEN,
                        "scopes": list(self.scopes),
                    }
                },
            )
        if query.get("access_token") != TOKEN:
            return _error(400, 190, "Invalid OAuth access token.")
        if path == "me/accounts":
            assert query.get("fields") == "instagram_business_account{id,username}"
            data = [
                {
                    "id": f"10000000000000{index}",
                    **({"instagram_business_account": page} if page else {}),
                }
                for index, page in enumerate(self.pages)
            ]
            return Reply(200, {"data": data})
        if path == READER_ID:
            return self._discover(query.get("fields", ""))
        return _error(400, 100, "Unsupported get request.", subcode=33)

    def _token(self, query: Mapping[str, str]) -> Reply:
        if query.get("client_id") != APP_ID or query.get("client_secret") != APP_SECRET:
            return _error(400, 1, "Error validating client secret.")
        if query.get("grant_type") == "fb_exchange_token":
            if query.get("fb_exchange_token") != SHORT_TOKEN:
                return _error(400, 190, "Invalid OAuth access token.")
            return Reply(
                200,
                {"access_token": TOKEN, "token_type": "bearer", "expires_in": self.expires_in},
            )
        if query.get("code") != CODE:
            return _error(400, 100, "Invalid verification code format.")
        return Reply(200, {"access_token": SHORT_TOKEN, "token_type": "bearer", "expires_in": 3600})

    def _discover(self, fields: str) -> Reply:
        match = DISCOVERY.fullmatch(fields)
        assert match is not None, "Business Discovery fields only"
        username, requested = match.group(1), match.group(2)
        assert "media.limit(25)" in requested
        found = self.profiles.get(username)
        if found is None:
            return _error(400, 110, "Invalid user id", subcode=2207013)
        return Reply(200, {"business_discovery": found, "id": READER_ID})

    def paths(self) -> list[str]:
        return [request.path for request in self.requests]


# A public account as Business Discovery returns it, with media in reverse order of publication.
def public_profile(
    account_id: str = "17841400000000901",
    *,
    followers: int | None = 1200,
    follows: int | None = None,
    media_count: int | None = 2,
    media: list[dict] | None = None,
) -> dict:
    found: dict = {"id": account_id, "username": "synthetic.brand"}
    for name, value in (
        ("followers_count", followers),
        ("follows_count", follows),
        ("media_count", media_count),
    ):
        if value is not None:
            found[name] = value
    items = media if media is not None else [post("18000000000000001"), reel("18000000000000002")]
    found["media"] = {"data": items, "paging": {"cursors": {"after": "QVFIUjNsynthetic"}}}
    return found


def post(media_id: str, *, likes: int | None = 40, comments: int | None = 3) -> dict:
    item = {
        "id": media_id,
        "media_type": "IMAGE",
        "media_product_type": "FEED",
        "timestamp": "2026-11-28T10:00:00+0000",
        "permalink": f"https://www.instagram.com/p/Syn{media_id[-4:]}/",
    }
    if likes is not None:
        item["like_count"] = likes
    if comments is not None:
        item["comments_count"] = comments
    return item


def reel(media_id: str, *, views: int | None = 900, likes: int | None = 75) -> dict:
    item = {
        "id": media_id,
        "media_type": "VIDEO",
        "media_product_type": "REELS",
        "timestamp": "2026-11-27T18:30:00+0000",
        "permalink": f"https://www.instagram.com/reel/Syn{media_id[-4:]}/",
        "comments_count": 5,
    }
    if likes is not None:
        item["like_count"] = likes
    if views is not None:
        item["view_count"] = views
    return item


def _error(status: int, code: int, message: str, *, subcode: int | None = None) -> Reply:
    body = {"error": {"message": message, "type": "OAuthException", "code": code}}
    if subcode is not None:
        body["error"]["error_subcode"] = subcode
    body["error"]["fbtrace_id"] = "AsyntheticErrorTrace"
    return Reply(status, body)
