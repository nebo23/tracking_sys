"""Integration routes (specification 015, D-068 decisions E2 to E5, E7, E10 and E11).

Owner and Admin sessions manage a client's integration sources: a Cal.com source takes the secret
the client set in Cal.com, and a signed webhook source returns a platform-issued secret once.
Each change is audited. The public callback routes verify the provider's signature before
anything is stored and answer every verified delivery with 200; an invalid signature or an
unknown, malformed or disabled source key receives the same 401 and stores nothing. While a
source kind is off, its sources cannot be created and its callbacks answer 503. Readers with
client:read see a client's bookings, never a personal field.
"""

from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import Field

from app.api.dependencies import BrowserDep, RawBody, ReaderDep, SessionDep
from app.api.schemas import ErrorResponse, Input, Output
from app.models.integrations import REFUSAL_REASONS
from app.security import now_utc
from app.services.access import resolve_scope
from app.services.auth import enforce_rate_limit
from app.services.calendly_bookings import register_subscription, remove_subscription
from app.services.collection import require_token_keys
from app.services.gohighlevel_crm import receive_gohighlevel, signing_keys, verify_gohighlevel
from app.services.integrations import (
    DELIVERY_DAYS,
    CrmRuleAdmin,
    IntegrationAdmin,
    IntegrationError,
    Unverifiable,
    body_digest,
    bookings_view,
    callback_path,
    deals_view,
    live_secrets,
    live_source,
    receive_booking,
    receive_calendly,
    receive_clickfunnels,
    receive_deal,
    receive_tally,
    receive_typeform,
    require_kind,
    verify_calcom,
    verify_calendly,
    verify_clickfunnels,
    verify_signed,
    verify_tally,
    verify_typeform,
)
from app.services.manychat import receive_manychat, referrals_view, verify_key
from app.services.typeform_forms import (
    list_forms,
    register_webhook,
    remove_webhook,
    retired_source,
)

router = APIRouter(tags=["Integrations"])
callback_router = APIRouter(prefix="/integrations", tags=["Integration callbacks"])
ClientSecret = Annotated[str, Field(min_length=16, max_length=256, pattern=r"^[!-~]+$")]
SOURCES = "/agencies/{agency_id}/clients/{client_id}/integration-sources"
CALLBACK_RESPONSES = {
    401: {"model": ErrorResponse, "description": "Invalid signature or unknown source."},
    503: {"model": ErrorResponse, "description": "The integration kind is not enabled."},
}


class SourceInput(Input):
    kind: Literal[
        "cal_com",
        "signed_webhook",
        "tally",
        "typeform",
        "clickfunnels",
        "calendly",
        "gohighlevel",
        "manychat",
    ]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    secret: ClientSecret | None = None
    # 021-A3.1 and A3.2: the Tally or Typeform form this source accepts (the ID in the form's
    # address); a Typeform form also names the forms connection whose account holds it.
    # 021-A4.1: a Calendly source names only its bookings connection; 021-A4.2: a HighLevel
    # source names only its CRM connection, whose location it receives.
    form_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9]{1,32}$")] | None = None
    connection_id: UUID | None = None
    # 021-A3.3: a ClickFunnels source's workspace ID travels in form_id; it may name a funnel.
    funnel_id: Annotated[str, Field(pattern=r"^[0-9]{1,19}$")] | None = None


class SourceUpdate(Input):
    name: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    status: Literal["active", "disabled"] | None = None


class SecretInput(Input):
    secret: ClientSecret | None = None


class SourceView(Output):
    id: UUID
    kind: str
    name: str
    status: str
    callback_path: str
    form_id: str | None = None
    connection_id: UUID | None = None
    funnel_id: str | None = None
    created_at: datetime
    updated_at: datetime


class IssuedSource(Output):
    source: SourceView
    signing_secret: str | None
    # 021-A3.2: hidden_field_missing when the Typeform form declares no hidden field ts_ref, so
    # its responses link no visitor.
    warnings: list[Literal["hidden_field_missing"]] = Field(default_factory=list)


class FormChoiceView(Output):
    id: str
    title: str | None


class FormChoices(Output):
    forms: list[FormChoiceView]


class Received(Output):
    status: Literal["received"]


class BookingTotals(Output):
    requested: int
    scheduled: int
    cancelled: int
    rejected: int
    completed: int
    linked: int


class BookingView(Output):
    id: UUID
    provider: str
    status: str
    event_type_ref: str | None
    start_at: datetime | None
    end_at: datetime | None
    reschedule_count: int
    linked: bool
    updated_at: datetime


class BookingReport(Output):
    totals: BookingTotals
    bookings: list[BookingView]


def _admin(request: Request, session, browser) -> IntegrationAdmin:
    return IntegrationAdmin(session, browser.user.id, request.app.state.settings)


def _view(source) -> SourceView:
    return SourceView(
        id=source.id,
        kind=source.kind,
        name=source.name,
        status=source.status,
        callback_path=callback_path(source),
        # 021-A4.1: a Calendly source's provider_ref is its subscription, not a form; 021-A4.2: a
        # HighLevel source's is its location, which its connection already names.
        form_id=source.provider_ref if source.kind not in {"calendly", "gohighlevel"} else None,
        connection_id=source.connection_id,
        funnel_id=source.provider_scope,
        created_at=source.created_at,
        updated_at=source.updated_at,
    )


# Create a Cal.com source with the client's Cal.com secret, or a signed webhook source whose
# issued secret is returned once.
@router.post(SOURCES, status_code=201, response_model=IssuedSource)
def create_integration_source(
    agency_id: UUID,
    client_id: UUID,
    data: SourceInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> IssuedSource:
    admin = _admin(request, session, browser)
    source, issued = admin.create(
        agency_id,
        client_id,
        kind=data.kind,
        name=data.name,
        secret=data.secret,
        form_id=data.form_id,
        connection_id=data.connection_id,
        funnel_id=data.funnel_id,
    )
    warnings: list[Literal["hidden_field_missing"]] = []
    if admin.registered_secret is not None and source.kind == "calendly":
        # 021-A4.1: create the subscription last, so nothing else can fail after Calendly has it.
        register_subscription(
            request.app.state.engine,
            request.app.state.settings,
            request.app.state.connector_providers,
            source,
            admin.registered_secret,
            now_utc(),
        )
        session.flush()  # keep the subscription's UUID through the refresh below
    elif admin.registered_secret is not None:
        # 021-A3.2: register the webhook last, so nothing else can fail after Typeform has it.
        registered = register_webhook(
            request.app.state.engine,
            request.app.state.settings,
            request.app.state.connector_providers,
            source,
            admin.registered_secret,
            now_utc(),
        )
        if not registered.hidden_field:
            warnings.append("hidden_field_missing")
    session.refresh(source)
    return IssuedSource(source=_view(source), signing_secret=issued, warnings=warnings)


# 021-A3.2: the forms of a client's Typeform connection, to choose the one a source accepts.
@router.get(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/forms",
    response_model=FormChoices,
    responses={
        404: {"model": ErrorResponse, "description": "Not a forms connection of the client."},
        409: {"model": ErrorResponse, "description": "The connection needs a reconnect."},
        503: {"model": ErrorResponse, "description": "Typeform is unavailable or not enabled."},
    },
)
def read_connection_forms(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> FormChoices:
    admin = _admin(request, session, browser)
    admin._manager(agency_id, write=True)
    admin.get_client(agency_id, client_id)
    forms = list_forms(
        request.app.state.engine,
        request.app.state.settings,
        request.app.state.connector_providers,
        agency_id,
        client_id,
        connection_id,
        now_utc(),
    )
    return FormChoices(forms=[FormChoiceView(id=item.form_id, title=item.title) for item in forms])


@router.get(SOURCES, response_model=list[SourceView])
def list_integration_sources(
    agency_id: UUID, client_id: UUID, request: Request, session: SessionDep, browser: BrowserDep
) -> list[SourceView]:
    return [_view(item) for item in _admin(request, session, browser).list(agency_id, client_id)]


# W4 (D-138 4.9): what one source's verified deliveries of the last 30 days became.
class IntegrationOutcomeCounts(Output):
    applied: int
    ignored: int
    invalid: int


class IntegrationDeliveryReason(Output):
    outcome: Literal["ignored", "invalid"]
    reason: Literal[REFUSAL_REASONS]  # type: ignore[valid-type]
    count: int


class IntegrationDeliveryCounts(Output):
    # The deliveries' retention: always 30.
    days: int
    # Every outcome of the window's verified deliveries, 0 included; a repeat leaves no row.
    outcomes: IntegrationOutcomeCounts
    # One entry per refusal outcome and reason, sorted; applied deliveries carry none here.
    reasons: list[IntegrationDeliveryReason]


@router.get(SOURCES + "/{source_id}/delivery-counts", response_model=IntegrationDeliveryCounts)
def integration_delivery_counts(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> IntegrationDeliveryCounts:
    result = _admin(request, session, browser).delivery_counts(agency_id, client_id, source_id)
    return IntegrationDeliveryCounts(
        days=DELIVERY_DAYS,
        outcomes=IntegrationOutcomeCounts(**result.counts),
        reasons=[
            IntegrationDeliveryReason(outcome=outcome, reason=reason, count=count)  # type: ignore[arg-type]
            for outcome, reason, count in result.reasons
        ],
    )


# Replace the signing secret; the previous one stays accepted for 24 hours.
@router.put(SOURCES + "/{source_id}/secret", response_model=IssuedSource)
def replace_integration_secret(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    data: SecretInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> IssuedSource:
    source, issued = _admin(request, session, browser).replace_secret(
        agency_id, client_id, source_id, data.secret
    )
    return IssuedSource(source=_view(source), signing_secret=issued)


@router.patch(SOURCES + "/{source_id}", response_model=SourceView)
def update_integration_source(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    data: SourceUpdate,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> SourceView:
    if not data.model_fields_set:
        raise ValueError("An update field is required.")
    admin = _admin(request, session, browser)
    before = None
    if data.status == "disabled":
        before = admin._source(agency_id, client_id, source_id).status
    source = admin.update(agency_id, client_id, source_id, name=data.name, status=data.status)
    if source.kind in {"typeform", "calendly"}:
        engine, settings = request.app.state.engine, request.app.state.settings
        registry = request.app.state.connector_providers
        register, remove = (
            (register_subscription, remove_subscription)
            if source.kind == "calendly"
            else (register_webhook, remove_webhook)
        )
        if admin.registered_secret is not None:
            register(engine, settings, registry, source, admin.registered_secret, now_utc())
        elif data.status == "disabled" and before == "active":
            remove(engine, settings, registry, source, now_utc())
    return _view(source)


def _limit(request: Request, scope: str, subject: str) -> None:
    settings = request.app.state.settings
    enforce_rate_limit(
        request.app.state.security_engine,
        settings,
        scope,
        subject,
        limit=settings.ingest_trusted_per_minute,
        period=60,
    )


def _source(request: Request, session, kind: str, public_key: str):
    settings = request.app.state.settings
    now = now_utc()
    require_kind(settings, kind, now.date())
    peer = request.client.host if request.client else "unknown"
    _limit(request, "integration-peer", peer)
    _limit(request, "integration-key", public_key[:100])
    require_token_keys(settings)  # before the lookup, for known and unknown keys alike
    source = live_source(session, kind, public_key)
    if source is None:
        raise IntegrationError("invalid_signature", 401)
    return source, live_secrets(session, settings, source, now), now


# Cal.com booking webhooks (E2): x-cal-signature-256 over the body under the client's secret.
@callback_router.post(
    "/cal-com/{public_key}",
    response_model=Received,
    responses=CALLBACK_RESPONSES,
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}}
    },
)
def calcom_callback(
    public_key: str, request: Request, session: SessionDep, body: RawBody
) -> Received:
    source, secrets, _ = _source(request, session, "cal_com", public_key)
    try:
        payload = verify_calcom(body, request.headers.get("x-cal-signature-256"), secrets)
    except Unverifiable as error:
        raise IntegrationError("invalid_signature", 401) from error
    receive_booking(session, source, payload, body_digest(body))
    return Received(status="received")


# The provider-neutral signed webhook (E5): X-Tracking-Signature with the 004 scheme, carrying
# booking.* or deal.stage_changed events of the documented contract.
@callback_router.post(
    "/webhook/{public_key}",
    response_model=Received,
    responses=CALLBACK_RESPONSES,
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}},
        "parameters": [
            {
                "name": "X-Tracking-Signature",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "t=<unix seconds>,v1=<hex HMAC-SHA256 of '<t>.<raw body>'>",
            }
        ],
    },
)
def signed_callback(
    public_key: str, request: Request, session: SessionDep, body: RawBody
) -> Received:
    source, secrets, now = _source(request, session, "signed_webhook", public_key)
    try:
        payload = verify_signed(body, request.headers.get("x-tracking-signature"), secrets, now)
    except Unverifiable as error:
        raise IntegrationError("invalid_signature", 401) from error
    if str(payload.get("type", "")).startswith("deal."):
        keyring = require_token_keys(request.app.state.settings)
        receive_deal(session, source, payload, body_digest(body), keyring)
    else:
        receive_booking(session, source, payload, body_digest(body))
    return Received(status="received")


# Tally form submissions (021-A3.1, WA-1): Tally-Signature (base64 HMAC-SHA256) under the form
# owner's signing secret, over the raw body or Tally's re-serialized JSON. A submission of
# another form, an unsupported event or an unlinked submission is recorded and answered 200, so
# Tally does not retry it.
@callback_router.post(
    "/tally/{public_key}",
    response_model=Received,
    responses=CALLBACK_RESPONSES,
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}},
        "parameters": [
            {
                "name": "Tally-Signature",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "base64 HMAC-SHA256 of the body under the form's signing secret",
            }
        ],
    },
)
def tally_callback(
    public_key: str, request: Request, session: SessionDep, body: RawBody
) -> Received:
    source, secrets, _ = _source(request, session, "tally", public_key)
    try:
        payload, basis = verify_tally(body, request.headers.get("tally-signature"), secrets)
    except Unverifiable as error:
        raise IntegrationError("invalid_signature", 401) from error
    receive_tally(session, request.app.state.settings, source, payload, basis, body_digest(body))
    return Received(status="received")


# Typeform form responses (021-A3.2, WA-2): Typeform-Signature (sha256= and the base64
# HMAC-SHA256 of the raw body) under the secret Connect registered with the webhook. A delivery
# to a source that was turned off, or whose connection was disconnected, answers 410, so Typeform
# turns that webhook off; an unknown key answers 401 as for every other kind.
@callback_router.post(
    "/typeform/{public_key}",
    response_model=Received,
    responses={
        **CALLBACK_RESPONSES,
        410: {"model": ErrorResponse, "description": "The source no longer takes deliveries."},
    },
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}},
        "parameters": [
            {
                "name": "Typeform-Signature",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "sha256=<base64 HMAC-SHA256 of the raw body>",
            }
        ],
    },
)
def typeform_callback(
    public_key: str, request: Request, session: SessionDep, body: RawBody
) -> Received:
    try:
        source, secrets, _ = _source(request, session, "typeform", public_key)
    except IntegrationError as error:
        if error.status == 401 and retired_source(session, public_key):
            raise IntegrationError("source_gone", 410) from None
        raise
    try:
        payload = verify_typeform(body, request.headers.get("typeform-signature"), secrets)
    except Unverifiable as error:
        raise IntegrationError("invalid_signature", 401) from error
    receive_typeform(session, request.app.state.settings, source, payload, body_digest(body))
    return Received(status="received")


# ClickFunnels opt-in form submissions (021-A3.3, WA-3): X-Webhook-ClickFunnels-Signature, the hex
# HMAC-SHA256 of "timestamp.raw body" under the endpoint's secret, with its timestamp within 600
# seconds. Another event, another workspace or funnel and an unlinked submission are recorded and
# answered 200, so ClickFunnels does not retry them.
@callback_router.post(
    "/clickfunnels/{public_key}",
    response_model=Received,
    responses=CALLBACK_RESPONSES,
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}},
        "parameters": [
            {
                "name": "X-Webhook-ClickFunnels-Signature",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "hex HMAC-SHA256 of '<timestamp>.<raw body>'",
            },
            {
                "name": "X-Webhook-ClickFunnels-Timestamp",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "Unix seconds, within 600 seconds of Connect's clock",
            },
        ],
    },
)
def clickfunnels_callback(
    public_key: str, request: Request, session: SessionDep, body: RawBody
) -> Received:
    source, secrets, now = _source(request, session, "clickfunnels", public_key)
    try:
        payload = verify_clickfunnels(body, request.headers, secrets, now)
    except Unverifiable as error:
        raise IntegrationError("invalid_signature", 401) from error
    receive_clickfunnels(session, request.app.state.settings, source, payload, body_digest(body))
    return Received(status="received")


# ManyChat External Requests (021-A5, D-138 (3), D-143): the flow sends the source's key in
# X-Connect-Key, compared in constant time with every live key; a missing or wrong key gets the
# same 401 as an unknown or disabled source. The request is unsigned, so the source is a
# custom sender. A verified request answers 200 at once (Connect never calls out), including a
# repeat of an event_key and a body it cannot read, so ManyChat does not retry it.
@callback_router.post(
    "/manychat/{public_key}",
    response_model=Received,
    responses=CALLBACK_RESPONSES,
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}},
        "parameters": [
            {
                "name": "X-Connect-Key",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "The source's key (mck_ and 43 characters), shown once",
            }
        ],
    },
)
def manychat_callback(
    public_key: str, request: Request, session: SessionDep, body: RawBody
) -> Received:
    source, keys, _ = _source(request, session, "manychat", public_key)
    try:
        verify_key(request.headers.get("x-connect-key"), keys)
    except Unverifiable as error:
        raise IntegrationError("invalid_signature", 401) from error
    receive_manychat(session, request.app.state.settings, source, body, body_digest(body))
    return Received(status="received")


class ManychatReferralGroup(Output):
    flow: str | None
    campaign: str | None
    content: str | None
    ad_id: str | None
    referrals: int


class ManychatReferralReport(Output):
    since: date
    until: date
    total: int
    # At most 500 groups, the largest first; truncated says that more exist.
    groups: list[ManychatReferralGroup]
    truncated: bool


# A client's ManyChat referrals (021-A5) over UTC days since..until (until excluded, at most 92
# days; the last 30 days by default), grouped by flow, campaign, content and ad ID. A referral
# never names a person (D-068).
@router.get(
    "/agencies/{agency_id}/clients/{client_id}/manychat/referrals",
    response_model=ManychatReferralReport,
)
def read_manychat_referrals(
    agency_id: UUID,
    client_id: UUID,
    session: SessionDep,
    principal: ReaderDep,
    since: Annotated[date | None, Query()] = None,
    until: Annotated[date | None, Query()] = None,
) -> ManychatReferralReport:
    resolve_scope(session, principal, agency_id, client_id, "client:read")
    end = until or (now_utc().date() + timedelta(days=1))
    start = since or (end - timedelta(days=30))
    return ManychatReferralReport.model_validate(
        referrals_view(session, agency_id, client_id, start, end)
    )


# A client's bookings (E10): totals by status, the linked count and the newest bookings.
@router.get("/agencies/{agency_id}/clients/{client_id}/bookings", response_model=BookingReport)
def read_bookings(
    agency_id: UUID, client_id: UUID, session: SessionDep, principal: ReaderDep
) -> BookingReport:
    resolve_scope(session, principal, agency_id, client_id, "client:read")
    return BookingReport.model_validate(bookings_view(session, agency_id, client_id))


# --- CRM stage rules and deals (E6, E10) ----------------------------------------------------

Name = Annotated[str, Field(min_length=1, max_length=128)]
RULES = "/agencies/{agency_id}/clients/{client_id}/crm/stage-rules"


class RuleInput(Input):
    pipeline: Name
    stage: Name
    outcome: Literal["won", "lost"]


class RuleUpdate(Input):
    outcome: Literal["won", "lost"] | None = None
    status: Literal["active", "disabled"] | None = None


class RuleView(Output):
    id: UUID
    pipeline: str
    stage: str
    outcome: str
    status: str
    created_at: datetime
    updated_at: datetime


class DealTotals(Output):
    open: int
    won_verified: int
    won_unverified: int
    lost: int


# The deal's ID is never returned: Connect keeps it only as a keyed digest (W4, D-138 4.9).
class DealView(Output):
    id: UUID
    pipeline: str
    stage: str
    previous_stage: str | None
    stage_at: datetime
    status: Literal["open", "won_verified", "won_unverified", "lost"]
    amount: str | None = None
    currency: str | None = None
    linked_sale: str | None = None


class DealReport(Output):
    # Totals cover every deal of the client; deals is one page (R008).
    totals: DealTotals
    deals: list[DealView]
    has_more: bool
    # The cursor of the next page; present only when has_more is true.
    next_after: str | None = None


def _rules(session, browser) -> CrmRuleAdmin:
    return CrmRuleAdmin(session, browser.user.id)


# Approve a won or lost stage for a pipeline (E6); audited.
@router.post(RULES, status_code=201, response_model=RuleView)
def create_stage_rule(
    agency_id: UUID, client_id: UUID, data: RuleInput, session: SessionDep, browser: BrowserDep
) -> RuleView:
    item = _rules(session, browser).create(
        agency_id, client_id, pipeline=data.pipeline, stage=data.stage, outcome=data.outcome
    )
    session.refresh(item)
    return RuleView.model_validate(item)


@router.get(RULES, response_model=list[RuleView])
def list_stage_rules(
    agency_id: UUID, client_id: UUID, session: SessionDep, browser: BrowserDep
) -> list[RuleView]:
    return [
        RuleView.model_validate(item)
        for item in _rules(session, browser).list(agency_id, client_id)
    ]


@router.patch(RULES + "/{rule_id}", response_model=RuleView)
def update_stage_rule(
    agency_id: UUID,
    client_id: UUID,
    rule_id: UUID,
    data: RuleUpdate,
    session: SessionDep,
    browser: BrowserDep,
) -> RuleView:
    if not data.model_fields_set:
        raise ValueError("An update field is required.")
    item = _rules(session, browser).update(
        agency_id, client_id, rule_id, outcome=data.outcome, status=data.status
    )
    session.flush()
    return RuleView.model_validate(item)


# A client's deals with their rule-based status; amounts and the linked sale need finance:read.
# The totals cover every deal; the rows are paged newest first received, by at most 500, and
# next_after continues after the last row (R008).
@router.get(
    "/agencies/{agency_id}/clients/{client_id}/crm/deals",
    response_model=DealReport,
    response_model_exclude_none=True,
)
def read_deals(
    agency_id: UUID,
    client_id: UUID,
    session: SessionDep,
    principal: ReaderDep,
    include_amounts: Annotated[bool, Query()] = False,
    after: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 500,
) -> DealReport:
    permission = "finance:read" if include_amounts else "client:read"
    resolve_scope(session, principal, agency_id, client_id, permission)
    return DealReport.model_validate(
        deals_view(
            session,
            agency_id,
            client_id,
            include_amounts=include_amounts,
            after=after,
            limit=limit,
        )
    )


# Calendly invitee.created and invitee.canceled (021-A4.1, WA-4): Calendly-Webhook-Signature,
# t=<seconds>,v1=<hex HMAC-SHA256 of "t.body">, under the key Connect gave the subscription or,
# when configured, the OAuth app's key, within 180 seconds. A delivery to a source that was turned
# off, or whose connection was disconnected, answers 410; an unknown key answers 401.
@callback_router.post(
    "/calendly/{public_key}",
    response_model=Received,
    responses={
        **CALLBACK_RESPONSES,
        410: {"model": ErrorResponse, "description": "The source no longer takes deliveries."},
    },
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}},
        "parameters": [
            {
                "name": "Calendly-Webhook-Signature",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "t=<unix seconds>,v1=<hex HMAC-SHA256 of '<t>.<body>'>",
            }
        ],
    },
)
def calendly_callback(
    public_key: str, request: Request, session: SessionDep, body: RawBody
) -> Received:
    try:
        source, secrets, now = _source(request, session, "calendly", public_key)
    except IntegrationError as error:
        if error.status == 401 and retired_source(session, public_key, "calendly"):
            raise IntegrationError("source_gone", 410) from None
        raise
    app_key = request.app.state.settings.calendly_webhook_signing_key.get_secret_value()
    keys = [*secrets, app_key] if app_key else secrets
    try:
        payload = verify_calendly(
            body, request.headers.get("calendly-webhook-signature"), keys, now
        )
    except Unverifiable as error:
        raise IntegrationError("invalid_signature", 401) from error
    receive_calendly(session, source, payload, body_digest(body))
    return Received(status="received")


# HighLevel events (021-A4.2, WA-5, D-133 (1)): one app-level URL for every location that
# installed the owner's app. X-GHL-Signature must verify under HighLevel's published Ed25519 key
# (or, in development and tests, the stand-in's key), over the raw body or its re-serialization;
# the legacy RSA X-WH-Signature is not accepted. The event reaches its location's one active
# source, whose connection reads the opportunity or appointment it names; an event of a location
# without one is answered and nothing is stored. A temporary read failure answers 503 so that
# HighLevel sends the event again.
@callback_router.post(
    "/gohighlevel/webhook",
    response_model=Received,
    responses={
        401: {"model": ErrorResponse, "description": "Invalid signature."},
        503: {"model": ErrorResponse, "description": "Not enabled, or HighLevel unavailable."},
    },
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}},
        "parameters": [
            {
                "name": "X-GHL-Signature",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "base64 Ed25519 signature of the body under HighLevel's key",
            }
        ],
    },
)
def gohighlevel_callback(request: Request, session: SessionDep, body: RawBody) -> Received:
    settings = request.app.state.settings
    now = now_utc()
    require_kind(settings, "gohighlevel", now.date())
    _limit(request, "integration-peer", request.client.host if request.client else "unknown")
    try:
        payload, provider, basis = verify_gohighlevel(
            body, request.headers.get("x-ghl-signature"), signing_keys(settings, now.date())
        )
    except Unverifiable as error:
        raise IntegrationError("invalid_signature", 401) from error
    location = payload.get("locationId")
    if isinstance(location, str):
        _limit(request, "integration-key", ("ghl:" + location)[:100])
    receive_gohighlevel(
        session,
        request.app.state.engine,
        settings,
        request.app.state.connector_providers,
        payload,
        provider,
        basis,
        body,
        now,
    )
    return Received(status="received")
