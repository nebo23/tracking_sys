"""Connector connection routes (specification 009, D-048, D-049).

Owner/Admin browser sessions start connect and reconnect authorizations, request a sync, and
request disconnection; readers with client:read inspect status. The provider redirects to the
single fixed callback, the only connector route that accepts protocol values (code, state,
error) in its query string. Responses and redirects never contain a token, authorization code,
or state; the completion URL receives at most a fixed result code and the connection ID.

010-A (D-053) adds stream-aware sync requests and reads, and the public provider routes for a
signed deauthorize or data deletion request and the deletion status page.

011-A (D-058, D-060) adds the YouTube-shaped synthetic provider, the agent approval a connect
or reconnect carries (D13), the grant expiry of a connection, metric markers, per-bucket costs,
record attributes and the widened product types.

021-B1.2 (D-127 WB-1, D-141) adds WooCommerce: the key route where a store posts the read key
it created for a request, the store's return to the callback (success, user_id), the
per-connection webhook route and the connection's webhook secret.
"""

from datetime import date, datetime
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlencode
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Path, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import Field

from app.api.dependencies import BrowserDep, RawBody, ReaderDep, SessionDep
from app.api.schemas import PLAN_LIMIT, AuthorizationURL, ErrorResponse, Input, Output
from app.commerce import privacy as commerce_privacy
from app.commerce import woocommerce_api
from app.config import Settings
from app.connectors.contracts import SignedRequest, WebhookRejected
from app.models.commerce import PRIVACY_PROVIDERS
from app.security import now_utc
from app.services.access import Principal, resolve_scope
from app.services.auth import enforce_rate_limit
from app.services.connector_callbacks import deletion_status, receive_signed_request
from app.services.connector_coverage import coverage, records
from app.services.connector_webhooks import receive_delivery
from app.services.connectors import (
    CALLBACK_ERRORS,
    TRANSACTION_SECONDS,
    ConnectorAdmin,
    ConnectorError,
    can_manage,
    complete_authorization,
    connection_view,
    get_connection,
    list_connections,
    provider_catalog,
    provider_for,
    stream_names,
)
from app.services.woocommerce import (
    WebhookAdmin,
    hold_key,
    key_delivery_registered,
    receive_webhook,
)

router = APIRouter(tags=["Connectors"])
callback_router = APIRouter(prefix="/connectors/oauth", tags=["Connectors"])
webhook_router = APIRouter(prefix="/connectors/webhooks", tags=["Connectors"])
provider_router = APIRouter(prefix="/connectors", tags=["Connectors"])
Stream = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[a-z_]+$")]


# The agent approval of D13 (011-A): the person authorizing the account approves the agency and
# the client's members as agents under the named disclosure version. Customer-facing wording
# waits for the owner's brief (D-039).
class AgentApproval(Input):
    approved: Literal[True]
    disclosure: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")


# 014 (D2): an advertising connect names its ad account (act_<digits>) or dataset (<digits>).
# 021-B1.1 (D-118): a store connect names the store's .myshopify.com address.
# 021-B1.2 (WB-2): a WooCommerce connect names the store's https:// address, which the service
# normalizes and checks.
# 021-H1 (D-120, HE-02): the provider is one the connection-provider catalog lists as
# connectable; it is checked against the registered adapters, so a new provider needs no change
# here. A provider that is not registered answers provider_unavailable.
class ConnectInput(Input):
    provider: str = Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_]{0,31}$")
    agent_approval: AgentApproval | None = None
    account: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=(
            r"^((act_)?[1-9][0-9]{0,19}|[A-Za-z0-9][A-Za-z0-9-]{0,99}\.myshopify\.com"
            r"|https://[!-~]{1,120})$"
        ),
    )


class ReconnectInput(Input):
    agent_approval: AgentApproval | None = None


# The connection-provider catalog (021-H1, D-120 HE-02; hybrid connect engine section 6.3).
class ProviderRequirements(Output):
    # The account a connect names: an ad account, a dataset, a Shopify store (014, 021-B1.1) or
    # a WooCommerce store's address (021-B1.2).
    account: Literal["ad_account", "dataset", "shop", "store_url"] | None
    # The version of the agent approval a connect carries (011 D13).
    approval: str | None
    # The professional account types the account must have (Instagram Login).
    account_types: list[Literal["business", "creator"]]


class ConnectionProviderItem(Output):
    provider: str
    family: Literal[
        "social",
        "advertising",
        "conversions",
        "commerce",
        "public",
        "forms",
        "bookings",
        "crm",
        "test",
    ]
    lane: Literal["authorized", "guided", "public_profile", "import"]
    availability: Literal["available", "test_accounts_only", "not_enabled", "plan_limit_reached"]
    reason: Literal["switched_off", "rules_not_current"] | None
    requirements: ProviderRequirements
    synthetic: bool


class AccountReference(Output):
    external_account_id: str
    label: str | None


class DisconnectState(Output):
    requested_at: datetime
    completed_at: datetime | None
    revocation: Literal["pending", "done", "unsupported", "failed", "shared"]
    secret_destruction: Literal["pending", "done"]
    data_purge: Literal["pending", "done"]
    purge_due_at: datetime
    deadline_met: bool | None


class ConnectionActions(Output):
    reconnect: bool
    disconnect: bool


class ConnectionResponse(Output):
    id: UUID
    provider: str
    account: AccountReference | None
    status: Literal["active", "reconnect_required", "disconnecting", "disconnected"]
    status_reason: str | None
    granted_scopes: list[str]
    connected_at: datetime
    last_successful_sync_at: datetime | None
    actions: ConnectionActions
    disconnect: DisconnectState | None
    grant_expires_at: datetime | None


# A sync request (009-B, D-049 decision D12): an incremental read, the default, or a backfill
# extending the stored history `days` further back, within the provider's history limit.
# 010-A: `stream` names one of the provider's streams; the first stream is the default.
class SyncInput(Input):
    kind: Literal["incremental", "backfill"] = "incremental"
    days: int | None = Field(default=None, ge=1, le=3650)
    stream: Stream | None = None


class SyncRequestResponse(Output):
    run_id: UUID
    kind: Literal["incremental", "backfill"]
    status: Literal["queued", "running"]
    stream: str


# Coverage and provenance (009-C, D-049 decisions D16 and D17). Every value is paired with an
# explicit state; the cost block covers only the connection's own allocation.
class ConnectionSource(Output):
    provider: str
    adapter_version: str
    account_kind: str | None


class SyncState(Output):
    state: Literal["idle", "queued", "running", "delayed", "budget_stopped", "failed"]
    kind: Literal["incremental", "backfill"] | None
    reason: str | None
    next_attempt_at: datetime | None


class StreamCoverage(Output):
    stream: str
    state: Literal["not_synced", "partial", "complete"]
    covered_from: datetime | None
    complete_through: datetime | None
    history_limit_days: int
    # 021-B1.1 (A2): the grant lacks the scope of the provider's full history.
    history_limited: bool = False
    sync: SyncState


class MetricAvailability(Output):
    name: str
    unit: str
    stream: str
    product_types: list[str] | None
    availability: Literal["available", "unsupported", "missing", "stale", "not_synced"]
    latest_observed_at: datetime | None
    additive: bool
    definition_changes: list[date]


# The connection's own use of one quota bucket on the bucket's local day (011-A, D10).
class BucketCost(Output):
    bucket: str
    unit: str
    period_start: datetime
    consumed: int
    allocation: int
    remaining: int
    state: Literal["available", "exhausted"]


class CostState(Output):
    unit: str
    period_start: datetime
    consumed: int
    allocation: int
    remaining: int
    state: Literal["available", "exhausted"]
    reason: Literal["connection_allocation", "provider_quota"] | None
    buckets: list[BucketCost]


class CoverageResponse(Output):
    connection_id: UUID
    source: ConnectionSource
    status: Literal["active", "reconnect_required", "disconnecting", "disconnected"]
    last_successful_sync_at: datetime | None
    freshness: Literal["fresh", "stale", "never_synced"]
    freshness_hours: int
    sync: SyncState
    streams: list[StreamCoverage]
    metrics: list[MetricAvailability]
    cost: CostState


# A missing value carries the provider's closed reason when it gave one (010-A, D7).
class MetricValue(Output):
    state: Literal["observed", "missing", "unsupported", "stale"]
    value: int | float | None
    reason: Literal["not_returned", "below_threshold"] | None


class RecordSource(Output):
    provider: str
    adapter_version: str | None
    run_id: UUID | None


class RecordItem(Output):
    provider_object_id: str
    stream: str
    product_type: (
        Literal["FEED", "REELS", "STORY", "SHORTS", "VIDEO_ON_DEMAND", "LIVE_STREAM", "UNSPECIFIED"]
        | None
    )
    observed_at: datetime
    fetched_at: datetime
    provisional: bool
    source: RecordSource
    metrics: dict[str, MetricValue]
    attributes: dict[str, str | int | bool | None]
    attributes_refreshed_at: datetime | None


class RecordPage(Output):
    records: list[RecordItem]
    next_after: str | None


class DeliveryResult(Output):
    result: Literal["accepted", "duplicate"]


# 021-B1.2: the answer WooCommerce needs (200) before it keeps the key it created.
class KeyDeliveryResult(Output):
    result: Literal["accepted"]


# 021-B1.2: a verified order topic is accepted, another topic ignored, the unsigned ping answered.
class StoreDeliveryResult(Output):
    result: Literal["accepted", "ignored", "ping"]


# 021-B1.2: the webhook secret, shown only in this answer, and the delivery address to enter in
# WooCommerce with it.
class WebhookSecretResponse(Output):
    secret: str
    delivery_url: str
    topics: list[str]


class SignedRequestResult(Output):
    result: Literal["accepted"]


# Meta's documented data deletion callback answer: the status URL and confirmation code.
class DeletionReceiptResponse(Output):
    url: str
    confirmation_code: str


class DeletionStatus(Output):
    confirmation_code: str
    status: Literal["pending", "completed"]
    received_at: datetime
    completed_at: datetime | None


def _admin(request: Request, session: SessionDep, browser: BrowserDep) -> ConnectorAdmin:
    return ConnectorAdmin(
        session,
        browser.user.id,
        request.app.state.settings,
        request.app.state.connector_providers,
    )


# The action flags depend on the caller: only Owner/Admin sessions are offered mutations.
def _response(row, manage: bool) -> ConnectionResponse:
    return ConnectionResponse.model_validate(connection_view(row, manage=manage))


# Bind the authorization to this browser with a short-lived HttpOnly cookie limited to the
# callback path. SameSite=Lax lets the top-level redirect back from the provider include it.
def _binding_cookie(response: Response, settings: Settings, binding: str) -> None:
    response.set_cookie(
        settings.connector_cookie_name,
        binding,
        max_age=TRANSACTION_SECONDS,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/connectors/oauth",
    )


# Decorator dependency: persistent per-peer limit for the unauthenticated callback.
def _callback_limit(request: Request) -> None:
    settings = request.app.state.settings
    enforce_rate_limit(
        request.app.state.security_engine,
        settings,
        "connector-ip",
        request.client.host if request.client else "unknown",
        limit=settings.auth_requests_per_minute,
        period=60,
    )


# Start connecting a provider account to the client (Owner/Admin) within the plan's connection
# limit. The response carries the provider authorization URL for the browser to open.
@router.post(
    "/agencies/{agency_id}/clients/{client_id}/connections",
    response_model=AuthorizationURL,
    responses=PLAN_LIMIT,
)
def connect(
    agency_id: UUID,
    client_id: UUID,
    data: ConnectInput,
    request: Request,
    response: Response,
    session: SessionDep,
    browser: BrowserDep,
) -> AuthorizationURL:
    approval = data.agent_approval
    url, binding = _admin(request, session, browser).begin(
        agency_id,
        client_id,
        data.provider,
        browser.token,
        agent_disclosure=approval.disclosure if approval is not None else None,
        account=data.account,
    )
    _binding_cookie(response, request.app.state.settings, binding)
    return AuthorizationURL(authorization_url=url)


# Start reauthorizing a connection that requires reconnection (Owner/Admin).
@router.post(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/reconnect",
    response_model=AuthorizationURL,
)
def reconnect(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    request: Request,
    response: Response,
    session: SessionDep,
    browser: BrowserDep,
    data: Annotated[ReconnectInput | None, Body()] = None,
) -> AuthorizationURL:
    approval = data.agent_approval if data is not None else None
    url, binding = _admin(request, session, browser).begin(
        agency_id,
        client_id,
        "",
        browser.token,
        connection_id,
        agent_disclosure=approval.disclosure if approval is not None else None,
    )
    _binding_cookie(response, request.app.state.settings, binding)
    return AuthorizationURL(authorization_url=url)


# The providers a client's members may be offered when connecting an account, with each one's
# availability and requirements (021-H1), for readers with client:read. No secret, setting
# value or provider message is returned.
@router.get(
    "/agencies/{agency_id}/clients/{client_id}/connection-providers",
    response_model=list[ConnectionProviderItem],
)
def list_connection_providers(
    agency_id: UUID, client_id: UUID, request: Request, session: SessionDep, principal: ReaderDep
) -> list[ConnectionProviderItem]:
    resolve_scope(session, principal, agency_id, client_id)
    state = request.app.state
    return [
        ConnectionProviderItem(
            provider=entry.provider,
            family=entry.family,
            lane=entry.lane,
            availability=entry.availability,
            reason=entry.reason,
            requirements=ProviderRequirements(
                account=entry.account,
                approval=entry.approval,
                account_types=list(entry.account_types),
            ),
            synthetic=entry.synthetic,
        )
        for entry in provider_catalog(session, state.settings, state.connector_providers, agency_id)
    ]


@router.get(
    "/agencies/{agency_id}/clients/{client_id}/connections",
    response_model=list[ConnectionResponse],
)
def list_client_connections(
    agency_id: UUID, client_id: UUID, session: SessionDep, principal: ReaderDep
) -> list[ConnectionResponse]:
    access = resolve_scope(session, principal, agency_id, client_id)
    manage = can_manage(session, principal, agency_id)
    return [_response(row, manage) for row in list_connections(session, access)]


@router.get(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}",
    response_model=ConnectionResponse,
)
def read_connection(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    session: SessionDep,
    principal: ReaderDep,
) -> ConnectionResponse:
    access = resolve_scope(session, principal, agency_id, client_id)
    manage = can_manage(session, principal, agency_id)
    return _response(get_connection(session, access, connection_id), manage)


# Coverage of one connection for readers with client:read (009-C).
@router.get(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/coverage",
    response_model=CoverageResponse,
)
def read_coverage(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    request: Request,
    session: SessionDep,
    principal: ReaderDep,
) -> CoverageResponse:
    access = resolve_scope(session, principal, agency_id, client_id)
    state = request.app.state
    return CoverageResponse.model_validate(
        coverage(
            session, state.settings, state.connector_providers, access, connection_id, now_utc()
        )
    )


# Stored records of one connection with provenance and per-metric states, at most `limit` per
# page ordered by provider object ID; `after` continues from the previous page's next_after.
@router.get(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/records",
    response_model=RecordPage,
)
def read_records(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    request: Request,
    session: SessionDep,
    principal: ReaderDep,
    after: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    stream: Annotated[str | None, Query(min_length=1, max_length=32, pattern=r"^[a-z_]+$")] = None,
) -> RecordPage:
    access = resolve_scope(session, principal, agency_id, client_id)
    items, following = records(
        session,
        request.app.state.connector_providers,
        access,
        connection_id,
        now_utc(),
        after=after,
        limit=limit,
        stream=stream,
    )
    return RecordPage.model_validate({"records": items, "next_after": following})


# Queue a synchronization of an active connection (Owner/Admin). An open run of the same kind
# is returned; an open run of the other kind answers 409 sync_in_progress.
@router.post(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/sync",
    status_code=202,
    response_model=SyncRequestResponse,
)
def request_sync(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
    data: Annotated[SyncInput | None, Body()] = None,
) -> SyncRequestResponse:
    data = data or SyncInput()
    run = _admin(request, session, browser).request_sync(
        agency_id, client_id, connection_id, data.kind, data.days, data.stream
    )
    return SyncRequestResponse(
        run_id=run.id,
        kind=run.kind,  # type: ignore[arg-type]
        status=run.status,  # type: ignore[arg-type]
        stream=run.stream,
    )


# Request disconnection (Owner/Admin); the worker revokes, destroys, and purges. Repeated
# requests return the current state without changing the deadline.
@router.post(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/disconnect",
    status_code=202,
    response_model=ConnectionResponse,
)
def disconnect(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> ConnectionResponse:
    row = _admin(request, session, browser).disconnect(agency_id, client_id, connection_id)
    session.flush()
    return _response(row, can_manage(session, Principal("user", browser.user.id), agency_id))


# 021-B1.2 (WB-1): issue a WooCommerce connection's webhook secret (Owner/Admin), replacing the
# previous one at once. The secret is shown only in this answer, with the delivery address and
# the order topics to enter in WooCommerce; the hourly reads cover the switch. Audited.
@router.put(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/woocommerce/webhook-secret",
    response_model=WebhookSecretResponse,
)
def replace_webhook_secret(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> WebhookSecretResponse:
    state = request.app.state
    admin = WebhookAdmin(session, browser.user.id, state.settings, state.connector_providers)
    secret = admin.replace_secret(agency_id, client_id, connection_id)
    origin = woocommerce_api.origin_of(state.settings.connector_redirect_uri)
    return WebhookSecretResponse(
        secret=secret,
        delivery_url=f"{origin}/connectors/webhooks/woocommerce/{connection_id}",
        topics=sorted(woocommerce_api.TOPICS),
    )


# 021-B1.2 (WB-1): turn a WooCommerce connection's webhook off (Owner/Admin): its secret is
# destroyed, deliveries answer 401 and the hourly reads continue. Audited when a secret existed.
@router.delete(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/woocommerce/webhook-secret",
    status_code=204,
)
def remove_webhook_secret(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> Response:
    state = request.app.state
    admin = WebhookAdmin(session, browser.user.id, state.settings, state.connector_providers)
    admin.remove_secret(agency_id, client_id, connection_id)
    return Response(status_code=204)


# The provider redirects here. The single-use state, the session-bound binding cookie, and
# PKCE protect the callback; it requires no Origin header. The browser is always redirected
# (303) to the completion URL with a fixed result code and, on success, the connection ID.
@callback_router.get(
    "/callback",
    status_code=303,
    response_class=RedirectResponse,
    dependencies=[Depends(_callback_limit)],
)
def callback(
    request: Request,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    state: Annotated[str | None, Query(max_length=128)] = None,
    error: Annotated[str | None, Query(max_length=256)] = None,
    # 021-B1.2: a WooCommerce store returns success (1 or 0) and the request's state as user_id.
    success: Annotated[str | None, Query(max_length=8)] = None,
    user_id: Annotated[str | None, Query(max_length=128)] = None,
) -> RedirectResponse:
    settings = request.app.state.settings
    result: dict[str, str] = {}
    delivered = success is not None or user_id is not None
    if error and not delivered:
        result["error"] = "connection_cancelled"
    elif delivered and (code or state or error or not user_id or success not in ("0", "1")):
        result["error"] = "connection_failed"
    elif not delivered and (not code or not state):
        result["error"] = "connection_failed"
    else:
        try:
            outcome = complete_authorization(
                request.app.state.engine,
                settings,
                request.app.state.connector_providers,
                (user_id if delivered else state) or "",
                request.cookies.get(settings.connector_cookie_name),
                code or "",
                request.cookies.get(settings.cookie_name),
                query=tuple(request.query_params.multi_items()),
                success=(success == "1") if delivered else None,
            )
        except ConnectorError as failure:
            known = failure.code in CALLBACK_ERRORS
            result["error"] = failure.code if known else "connection_failed"
        else:
            result["result"] = "connected" if outcome.purpose == "connect" else "reconnected"
            result["connection_id"] = str(outcome.connection_id)
    target = settings.connector_completion_url
    separator = "&" if "?" in target else "?"
    response = RedirectResponse(f"{target}{separator}{urlencode(result)}", status_code=303)
    response.delete_cookie(settings.connector_cookie_name, path="/connectors/oauth")
    return response


# Provider webhook (009-D, D-049 decisions D18 and D19). The adapter verifies its signature over
# the exact raw body before reading it (the synthetic adapter reuses the Spec 004 scheme in
# X-Synthetic-Signature); a refused delivery stores and queues nothing. The only effect of a
# verified delivery is a coalesced incremental sync for each active connection of the named
# account; the response is the same whether or not any connection matched. Bodies above 16 KiB
# are refused before routing (413 request_too_large).
@webhook_router.post(
    "/{provider}",
    response_model=DeliveryResult,
    responses={
        400: {"model": ErrorResponse, "description": "A verified body the adapter cannot read."},
        401: {"model": ErrorResponse, "description": "Missing, invalid, or expired signature."},
    },
)
def provider_webhook(
    provider: Annotated[str, Path(min_length=1, max_length=32)],
    request: Request,
    body: RawBody,
) -> DeliveryResult:
    state = request.app.state
    adapter = provider_for(state.connector_providers, provider)
    if not adapter.capability.webhooks:
        raise ConnectorError("provider_unavailable", 404)
    enforce_rate_limit(
        state.security_engine,
        state.settings,
        "connector-webhook",
        f"{provider}:{request.client.host if request.client else 'unknown'}",
        limit=state.settings.ingest_trusted_per_minute,
        period=60,
    )
    try:
        delivery = adapter.verify_webhook(request.headers, body, now_utc())
    except WebhookRejected as rejection:
        status = 400 if rejection.reason == "invalid_delivery" else 401
        raise ConnectorError(rejection.reason, status) from None
    # 021-B1.1: store notifications carry a topic (read triggers, uninstall, compliance).
    # WooCommerce deliveries never reach this route (capability.webhooks is false): they use
    # the per-connection route below.
    if provider in PRIVACY_PROVIDERS:
        return DeliveryResult(
            result=commerce_privacy.receive(
                state.engine,
                state.settings,
                provider,
                delivery,
                now_utc(),
                stream_names(adapter),
            )
        )
    return DeliveryResult(
        result=receive_delivery(state.engine, provider, delivery, now_utc(), stream_names(adapter))
    )


# 021-B1.2 (WB-1): a WooCommerce order webhook for one connection, verified with that
# connection's own secret (X-WC-Webhook-Signature, the base64 HMAC-SHA256 of the raw body). A
# verified order topic brings the orders stream's incremental run forward (an open run absorbs
# it); the payload is never read or stored. The unsigned ping is answered without effect. The
# route answers 404 while no WooCommerce provider is registered. Bodies above 512 KiB are
# refused before routing.
@webhook_router.post(
    "/woocommerce/{connection_id}",
    response_model=StoreDeliveryResult,
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid signature."},
        404: {"model": ErrorResponse, "description": "WooCommerce is not enabled."},
    },
)
def woocommerce_webhook(
    connection_id: UUID,
    request: Request,
    body: RawBody,
) -> StoreDeliveryResult:
    state = request.app.state
    if not key_delivery_registered(state.connector_providers):
        raise ConnectorError("provider_unavailable", 404)
    enforce_rate_limit(
        state.security_engine,
        state.settings,
        "connector-webhook",
        f"woocommerce:{request.client.host if request.client else 'unknown'}",
        limit=state.settings.ingest_trusted_per_minute,
        period=60,
    )
    return StoreDeliveryResult(
        result=receive_webhook(
            state.engine,
            state.settings,
            state.connector_providers,
            connection_id,
            request.headers,
            body,
        )
    )


# Verify a provider's signed_request, sent as the form field `signed_request`, before reading
# it. The rate limit is per provider and peer at the trusted intake rate.
def _signed_request(request: Request, provider: str, body: bytes, kind: str) -> SignedRequest:
    state = request.app.state
    adapter = provider_for(state.connector_providers, provider)
    if not adapter.capability.signed_requests:
        raise ConnectorError("provider_unavailable", 404)
    enforce_rate_limit(
        state.security_engine,
        state.settings,
        f"connector-{kind}",
        f"{provider}:{request.client.host if request.client else 'unknown'}",
        limit=state.settings.ingest_trusted_per_minute,
        period=60,
    )
    try:
        fields = parse_qs(body.decode("ascii"), max_num_fields=4, strict_parsing=True)
    except (UnicodeDecodeError, ValueError):
        raise ConnectorError("invalid_delivery", 400) from None
    values = fields.get("signed_request", [])
    if len(values) != 1:
        raise ConnectorError("invalid_delivery", 400)
    try:
        return adapter.verify_signed_request(values[0], now_utc())
    except WebhookRejected as rejection:
        status = 400 if rejection.reason == "invalid_delivery" else 401
        raise ConnectorError(rejection.reason, status) from None


SIGNED_RESPONSES: dict[int | str, dict[str, object]] = {
    400: {"model": ErrorResponse, "description": "A verified request the adapter cannot read."},
    401: {"model": ErrorResponse, "description": "Missing, invalid, or expired signature."},
}


# 021-B1.2 (WB-1): the key a WooCommerce store created for a request (its user_id is the
# request's state). The key is held, sealed to that request, until the browser returns to the
# callback; it is accepted once, for an unexpired and unused request, with read permissions
# only. Every refusal answers 400, which makes the store delete the key. The route answers 404
# while no WooCommerce provider is registered.
@provider_router.post(
    "/woocommerce/keys",
    response_model=KeyDeliveryResult,
    responses={
        400: {"model": ErrorResponse, "description": "The key was not accepted."},
        404: {"model": ErrorResponse, "description": "WooCommerce is not enabled."},
    },
    dependencies=[Depends(_callback_limit)],
)
def woocommerce_keys(request: Request, body: RawBody) -> KeyDeliveryResult:
    state = request.app.state
    if not key_delivery_registered(state.connector_providers):
        raise ConnectorError("provider_unavailable", 404)
    hold_key(state.engine, state.settings, state.connector_providers, body)
    return KeyDeliveryResult(result="accepted")


# Provider deauthorize callback (010-A, D-053 decision D5): every live connection of the named
# account starts disconnecting. The answer does not reveal whether any connection matched.
@provider_router.post(
    "/{provider}/deauthorize", response_model=SignedRequestResult, responses=SIGNED_RESPONSES
)
def provider_deauthorize(
    provider: Annotated[str, Path(min_length=1, max_length=32)],
    request: Request,
    body: RawBody,
) -> SignedRequestResult:
    signed = _signed_request(request, provider, body, "deauthorize")
    state = request.app.state
    receive_signed_request(state.engine, state.settings, provider, "deauthorize", signed, now_utc())
    return SignedRequestResult(result="accepted")


# Provider data deletion callback (010-A, D-053 decision D5): disconnects and purges every
# connection of the named account and answers with a status URL and confirmation code.
@provider_router.post(
    "/{provider}/data-deletion",
    response_model=DeletionReceiptResponse,
    responses=SIGNED_RESPONSES,
)
def provider_data_deletion(
    provider: Annotated[str, Path(min_length=1, max_length=32)],
    request: Request,
    body: RawBody,
) -> DeletionReceiptResponse:
    signed = _signed_request(request, provider, body, "deletion")
    state = request.app.state
    receipt = receive_signed_request(
        state.engine, state.settings, provider, "deletion", signed, now_utc()
    )
    assert receipt is not None
    return DeletionReceiptResponse(url=receipt.url, confirmation_code=receipt.confirmation_code)


# Public status of a data deletion request, identified only by its confirmation code.
@provider_router.get(
    "/{provider}/data-deletion/{code}",
    response_model=DeletionStatus,
    responses={404: {"model": ErrorResponse, "description": "Unknown confirmation code."}},
)
def provider_deletion_status(
    provider: Annotated[str, Path(min_length=1, max_length=32)],
    code: Annotated[str, Path(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")],
    request: Request,
) -> DeletionStatus:
    status = deletion_status(request.app.state.engine, provider, code)
    if status is None:
        raise ConnectorError("deletion_request_not_found", 404)
    return DeletionStatus.model_validate(status)
