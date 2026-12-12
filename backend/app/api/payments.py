"""Payment routes (specification 015-B, D-067 decisions D3, D4, D10, D12 and D13).

Owner and Admin sessions create, list, rename, disable and re-activate a client's Paymob sources,
declare and change their live integration IDs (D-070) and replace their merchant HMAC secret,
each audited. Only a callback whose signed integration_id is a declared live integration can
post; any other verified callback counts as test_mode. The secret is accepted once and never
returned. The public callback route verifies Paymob's documented HMAC before anything is stored
and answers every verified callback with 200, so Paymob stops retrying; an invalid signature, an
unknown, disabled or malformed source key all receive the same 401 and store nothing. While the
Paymob source type is off or its provider rules are not current, sources cannot be created and
callbacks are answered 503. The browser response redirect (GET) is never accepted.

021-A6.1 (D-122 GP-04, WA-7): Owners and Admins add Stripe sources with the endpoint's
signing secret and a read-only restricted key, replace either, and read back the last 30 days
with the restricted key; Stripe's signed events arrive on their own callback route.

021-A6.2 (D-122 GP-04, WA-8): Owners and Admins add Whop sources bound to one business and one
environment, with the webhook's ws_ secret and an Account API key, replace either, and read back
the payments of the last 30 days with the key; Whop's Standard Webhooks events arrive on their
own callback route, and every event of a sandbox source posts nothing.

021-A6.3 (D-122 GP-04, WA-9, D-136): Owners and Admins add Kashier sources bound to a declared
merchant ID and mode, with the mode's Payment API Key, and replace that key. Kashier's signed
events arrive on their own callback route and are answered 200 without a body; no Kashier
amount posts until the owner confirms its unit, and the read-back refuses a Kashier source.

W1 of the Wave A completion (D-138 4.3, 4.4): Owners and Admins read the counts of any payment
source's verified deliveries over the last 30 days, by outcome and closed reason, without an
amount, an identifier or a single delivery.

021-A6.4 (D-138 (3), D-143): Owners and Admins save a Paymob source's API key (its read key) and
look up one transaction by its ID, or an order's last transaction, which is recorded exactly as
its verified callback would be. The answer names whether it was found, its kind and its closed
outcome and reason, never an amount or an ID.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Request, Response
from pydantic import Field
from sqlalchemy.orm import Session, object_session

from app.api.dependencies import BrowserDep, BrowserTokenDep, RawBody, SessionDep
from app.api.schemas import ErrorResponse, Input, Output
from app.models.payments import REASONS
from app.payments import kashier, stripe, whop
from app.payments.paymob import Unverifiable, verify
from app.security import now_utc
from app.services.auth import enforce_rate_limit
from app.services.collection import require_token_keys
from app.services.ledger_store import is_behind, run_catch_up
from app.services.payments import (
    DIAGNOSTIC_DAYS,
    PaymentError,
    PaymentReconciler,
    PaymentSourceAdmin,
    PaymobLookup,
    callback_path,
    live_secrets,
    live_source,
    receive_callback,
    receive_kashier,
    receive_stripe,
    receive_whop,
    require_kashier,
    require_paymob,
    require_stripe,
    require_whop,
    sources_with_read_key,
)

router = APIRouter(tags=["Payments"])
callback_router = APIRouter(prefix="/payments", tags=["Payment callbacks"])
HmacSecret = Annotated[str, Field(min_length=16, max_length=256, pattern=r"^[!-~]+$")]
# The merchant's live-mode integration IDs from the Paymob dashboard (D-070).
IntegrationIds = Annotated[
    list[Annotated[int, Field(gt=0, lt=2**63, strict=True)]],
    Field(min_length=1, max_length=20),
]


class PaymentSourceInput(Input):
    provider: Literal["paymob"]
    region: Literal["egypt"]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    hmac_secret: HmacSecret
    live_integration_ids: IntegrationIds
    # 021-B1.1 (D-118 A1): the Owner or Admin confirms that the payments of this source do
    # not also reach a store gateway with store authority.
    confirm_no_overlap: bool = False


class PaymentSourceUpdate(Input):
    name: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    status: Literal["active", "disabled"] | None = None
    live_integration_ids: IntegrationIds | None = None
    confirm_no_overlap: bool = False


class SecretInput(Input):
    hmac_secret: HmacSecret


# 021-A6.1: the endpoint's signing secret and a read-only restricted key, as Stripe shows them.
StripeSecret = Annotated[str, Field(min_length=22, max_length=256, pattern=r"^whsec_[!-~]+$")]
StripeKey = Annotated[
    str, Field(min_length=18, max_length=256, pattern=r"^rk_(test|live)_[A-Za-z0-9]+$")
]


class StripeSourceInput(Input):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    webhook_secret: StripeSecret
    restricted_key: StripeKey
    confirm_no_overlap: bool = False


class StripeKeysInput(Input):
    webhook_secret: StripeSecret | None = None
    restricted_key: StripeKey | None = None


# 021-A6.2: the webhook's ws_ secret as Whop shows it, an Account API key with
# payment:basic:read, the receiving business and the environment.
WhopSecret = Annotated[str, Field(min_length=11, max_length=253, pattern=r"^ws_[!-~]+$")]
WhopKey = Annotated[str, Field(min_length=16, max_length=512, pattern=r"^[!-~]+$")]
BusinessId = Annotated[str, Field(min_length=5, max_length=64, pattern=r"^biz_[A-Za-z0-9]+$")]


class WhopSourceInput(Input):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    business_id: BusinessId
    environment: Literal["live", "sandbox"]
    # D-135: without it the source starts disabled, so its webhook address can be registered
    # first; turning it on needs a saved secret (409 webhook_secret_required).
    webhook_secret: WhopSecret | None = None
    api_key: WhopKey
    confirm_no_overlap: bool = False


class WhopKeysInput(Input):
    webhook_secret: WhopSecret | None = None
    api_key: WhopKey | None = None


# 021-A6.3: the mode's Payment API Key as Kashier shows it, and the merchant ID in the shape of
# Kashier's documented example (MID-XXXXX-XXX).
KashierKey = Annotated[str, Field(min_length=8, max_length=256, pattern=r"^[!-~]+$")]
MerchantId = Annotated[
    str,
    Field(min_length=5, max_length=64, pattern=r"^MID-[A-Za-z0-9]+(-[A-Za-z0-9]+)*$"),
]


class KashierSourceInput(Input):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    # Declared, not verified: Kashier's events carry no merchant ID and no mode.
    merchant_id: MerchantId
    mode: Literal["live", "test"]
    payment_api_key: KashierKey
    confirm_no_overlap: bool = False


class KashierKeyInput(Input):
    payment_api_key: KashierKey


# 021-A6.4: the merchant's API key from the Paymob dashboard, and the ID a lookup asks for.
PaymobApiKey = Annotated[str, Field(min_length=16, max_length=2048, pattern=r"^[!-~]+$")]
PaymobId = Annotated[str, Field(min_length=1, max_length=19, pattern=r"^[1-9][0-9]{0,18}$")]


class PaymobReadKeyInput(Input):
    api_key: PaymobApiKey


# Exactly one of the two.
class PaymobLookupInput(Input):
    transaction_id: PaymobId | None = None
    order_id: PaymobId | None = None


class PaymobLookupResult(Output):
    # Whether Paymob found the transaction, or the order's last transaction.
    found: bool
    # sale or refund when the transaction mapped to a posting; null otherwise.
    kind: Literal["sale", "refund"] | None
    # The closed outcome and reason of a found transaction, as its callback would give them;
    # unmapped with account_mismatch when Paymob answered for another ID or order.
    outcome: Literal["stored", "duplicate", "not_posted", "unmapped", "test_mode"] | None
    reason: str | None
    # The ledger projection catches up after this answer.
    deferred: bool


class ReconcileInput(Input):
    days: Annotated[int, Field(ge=1, le=30, strict=True)] = 30


class ReconcileCounts(Output):
    stored: int
    duplicate: int
    not_posted: int
    unmapped: int
    test_mode: int


# O-4 of the A6.2 review (D-136): why objects were not counted. The closed code of the mapper
# and how many objects gave it; never an ID, an amount or a business.
class ReconcileReason(Output):
    outcome: Literal["not_posted", "unmapped", "test_mode"]
    reason: str
    count: int


# W1 of the Wave A completion (D-138 4.4): one closed code of the diagnostics and how many of a
# source's verified deliveries gave it in the window; never an ID, an amount or a delivery.
class PaymentDeliveryReason(Output):
    outcome: Literal["not_posted", "unmapped", "test_mode"]
    reason: Literal[REASONS]  # type: ignore[valid-type]
    count: int


class PaymentDeliveryCounts(Output):
    # The diagnostics' retention: always 30.
    days: int
    # Every outcome of the window's verified deliveries, 0 included.
    outcomes: ReconcileCounts
    # One entry per outcome and reason, sorted; stored and duplicate carry none.
    reasons: list[PaymentDeliveryReason]


class ReconcileResult(Output):
    # Stripe sources: the charges, refunds and disputes read (0 for a Whop source).
    charges: int
    refunds: int
    disputes: int
    outcomes: ReconcileCounts
    # One entry per outcome and reason, sorted; the entries of not_posted and unmapped add
    # up to their counts.
    reasons: list[ReconcileReason]
    # More objects than ten pages of each list were created in the window.
    truncated: bool
    # The ledger projection catches up after this answer.
    deferred: bool
    # 021-A6.2: the payments a Whop source read; null for a Stripe source.
    payments: int | None = None


class PaymentSourceResponse(Output):
    id: UUID
    provider: str
    region: str
    name: str
    status: str
    callback_path: str
    live_integration_ids: list[int]
    # 021-A6.2: a Whop source's business (biz_) and environment; 021-A6.3: a Kashier source's
    # declared merchant ID and mode (test or live); null for other sources.
    account_ref: str | None
    environment: Literal["live", "sandbox", "test"] | None
    # 021-A6.4: whether the source holds a read key that has not retired (always true for
    # Stripe and Whop sources, which need one; a Paymob source's lookup needs one).
    read_key_saved: bool
    created_at: datetime
    updated_at: datetime


class CallbackReceived(Output):
    status: Literal["received"]


def _admin(request: Request, session, browser) -> PaymentSourceAdmin:
    return PaymentSourceAdmin(session, browser.user.id, request.app.state.settings)


def _view(source, read_key: bool | None = None) -> PaymentSourceResponse:
    if read_key is None:
        session = object_session(source)
        read_key = session is not None and source.id in sources_with_read_key(session, [source.id])
    return PaymentSourceResponse(
        id=source.id,
        provider=source.provider,
        region=source.region,
        name=source.name,
        status=source.status,
        callback_path=callback_path(source),
        live_integration_ids=list(source.live_integration_ids),
        account_ref=source.account_ref,
        environment=source.environment,
        read_key_saved=read_key,
        created_at=source.created_at,
        updated_at=source.updated_at,
    )


SOURCES = "/agencies/{agency_id}/clients/{client_id}/payment-sources"


# Create a Paymob source with the merchant's HMAC secret (entered once, sealed, never returned).
@router.post(SOURCES, status_code=201, response_model=PaymentSourceResponse)
def create_payment_source(
    agency_id: UUID,
    client_id: UUID,
    data: PaymentSourceInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentSourceResponse:
    source = _admin(request, session, browser).create(
        agency_id,
        client_id,
        provider=data.provider,
        region=data.region,
        name=data.name,
        hmac_secret=data.hmac_secret,
        live_integration_ids=data.live_integration_ids,
        confirm_no_overlap=data.confirm_no_overlap,
    )
    session.refresh(source)
    return _view(source)


@router.get(SOURCES, response_model=list[PaymentSourceResponse])
def list_payment_sources(
    agency_id: UUID, client_id: UUID, request: Request, session: SessionDep, browser: BrowserDep
) -> list[PaymentSourceResponse]:
    items = _admin(request, session, browser).list(agency_id, client_id)
    keyed = sources_with_read_key(session, [item.id for item in items])
    return [_view(item, item.id in keyed) for item in items]


# W1 of the Wave A completion (D-138 4.3, 4.4): the last 30 days' verified deliveries of one
# source by outcome and reason, for Owners and Admins; a refund that failed after it succeeded
# shows as not_posted/failed while the refund stays posted.
@router.get(SOURCES + "/{source_id}/delivery-counts", response_model=PaymentDeliveryCounts)
def payment_delivery_counts(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentDeliveryCounts:
    result = _admin(request, session, browser).delivery_counts(agency_id, client_id, source_id)
    return PaymentDeliveryCounts(
        days=DIAGNOSTIC_DAYS,
        outcomes=ReconcileCounts(**result.counts),
        reasons=[
            PaymentDeliveryReason(outcome=outcome, reason=reason, count=count)  # type: ignore[arg-type]
            for outcome, reason, count in result.reasons
        ],
    )


# Replace the merchant HMAC secret; the previous one stays accepted for 24 hours.
@router.put(SOURCES + "/{source_id}/secret", response_model=PaymentSourceResponse)
def replace_payment_secret(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    data: SecretInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentSourceResponse:
    source = _admin(request, session, browser).replace_secret(
        agency_id, client_id, source_id, data.hmac_secret
    )
    return _view(source)


@router.patch(
    SOURCES + "/{source_id}",
    response_model=PaymentSourceResponse,
    responses={
        409: {
            "model": ErrorResponse,
            "description": "overlap_confirmation_required, or webhook_secret_required when a Whop "
            "source is turned on before its webhook secret is saved (021-A6.2, D-135).",
        }
    },
)
def update_payment_source(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    data: PaymentSourceUpdate,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentSourceResponse:
    if not data.model_fields_set:
        raise ValueError("An update field is required.")
    source = _admin(request, session, browser).update(
        agency_id,
        client_id,
        source_id,
        name=data.name,
        status=data.status,
        live_integration_ids=data.live_integration_ids,
        confirm_no_overlap=data.confirm_no_overlap,
    )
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


# Paymob's transaction processed callback (D4). The gate comes first, then the per-peer and
# per-key rates (applied to any key, known or not, so a 429 reveals nothing), then the source,
# the bounded JSON body and the documented HMAC. Only a verified callback is recorded.
@callback_router.post(
    "/paymob/callback/{public_key}",
    response_model=CallbackReceived,
    responses={
        401: {"model": ErrorResponse, "description": "Invalid signature or unknown source."},
        503: {"model": ErrorResponse, "description": "Paymob sources are not enabled."},
    },
    openapi_extra={
        "parameters": [
            {
                "name": "hmac",
                "in": "query",
                "required": True,
                "schema": {"type": "string"},
                "description": "HMAC-SHA512 of the documented transaction fields (hex).",
            }
        ],
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": {"type": "object"}}},
        },
    },
)
def paymob_callback(
    public_key: str,
    request: Request,
    background: BackgroundTasks,
    session: SessionDep,
    body: RawBody,
) -> CallbackReceived:
    settings = request.app.state.settings
    now = now_utc()
    require_paymob(settings, now.date())
    peer = request.client.host if request.client else "unknown"
    _limit(request, "paymob-peer", peer)
    _limit(request, "paymob-key", public_key[:100])
    # A missing keyring answers 503 before the source lookup, for known and unknown keys alike.
    require_token_keys(settings)
    source = live_source(session, public_key)
    if source is None:
        raise PaymentError("invalid_signature", 401)
    try:
        verified = verify(
            body, request.query_params.get("hmac"), live_secrets(session, settings, source, now)
        )
    except Unverifiable as error:
        raise PaymentError("invalid_signature", 401) from error
    receive_callback(session, source, verified)
    # A callback stored while the projection is behind waits for the catch-up (R0607-11).
    if is_behind(session, source.agency_id, source.client_id):
        background.add_task(
            run_catch_up, request.app.state.engine, source.agency_id, source.client_id
        )
    return CallbackReceived(status="received")


# 021-A6.1: create a Stripe source; both secrets are sealed at once and never returned.
@router.post(SOURCES + "/stripe", status_code=201, response_model=PaymentSourceResponse)
def create_stripe_source(
    agency_id: UUID,
    client_id: UUID,
    data: StripeSourceInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentSourceResponse:
    source = _admin(request, session, browser).create_stripe(
        agency_id,
        client_id,
        name=data.name,
        webhook_secret=data.webhook_secret,
        restricted_key=data.restricted_key,
        confirm_no_overlap=data.confirm_no_overlap,
    )
    session.refresh(source)
    return _view(source)


# 021-A6.1: replace a Stripe source's signing secret (the previous stays valid 24 hours), its
# restricted key (the previous is retired at once), or both.
@router.put(SOURCES + "/{source_id}/stripe-keys", response_model=PaymentSourceResponse)
def replace_stripe_keys(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    data: StripeKeysInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentSourceResponse:
    source = _admin(request, session, browser).replace_stripe_keys(
        agency_id,
        client_id,
        source_id,
        webhook_secret=data.webhook_secret,
        restricted_key=data.restricted_key,
    )
    return _view(source)


# 021-A6.2 (WA-8): create a Whop source bound to its business and environment; the webhook
# secret and the API key are sealed at once and never returned.
@router.post(SOURCES + "/whop", status_code=201, response_model=PaymentSourceResponse)
def create_whop_source(
    agency_id: UUID,
    client_id: UUID,
    data: WhopSourceInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentSourceResponse:
    source = _admin(request, session, browser).create_whop(
        agency_id,
        client_id,
        name=data.name,
        business_id=data.business_id,
        environment=data.environment,
        webhook_secret=data.webhook_secret,
        api_key=data.api_key,
        confirm_no_overlap=data.confirm_no_overlap,
    )
    session.refresh(source)
    return _view(source)


# 021-A6.2: replace a Whop source's webhook secret (the previous stays valid 24 hours), its API
# key (the previous is retired at once), or both.
@router.put(SOURCES + "/{source_id}/whop-keys", response_model=PaymentSourceResponse)
def replace_whop_keys(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    data: WhopKeysInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentSourceResponse:
    source = _admin(request, session, browser).replace_whop_keys(
        agency_id,
        client_id,
        source_id,
        webhook_secret=data.webhook_secret,
        api_key=data.api_key,
    )
    return _view(source)


# 021-A6.3 (WA-9): create a Kashier source bound to its declared merchant ID and mode; the
# Payment API Key is sealed at once and never returned.
@router.post(SOURCES + "/kashier", status_code=201, response_model=PaymentSourceResponse)
def create_kashier_source(
    agency_id: UUID,
    client_id: UUID,
    data: KashierSourceInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentSourceResponse:
    source = _admin(request, session, browser).create_kashier(
        agency_id,
        client_id,
        name=data.name,
        merchant_id=data.merchant_id,
        mode=data.mode,
        payment_api_key=data.payment_api_key,
        confirm_no_overlap=data.confirm_no_overlap,
    )
    session.refresh(source)
    return _view(source)


# 021-A6.3: replace a Kashier source's Payment API Key; the previous one stays valid 24 hours.
@router.put(SOURCES + "/{source_id}/kashier-key", response_model=PaymentSourceResponse)
def replace_kashier_key(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    data: KashierKeyInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentSourceResponse:
    source = _admin(request, session, browser).replace_kashier_key(
        agency_id, client_id, source_id, data.payment_api_key
    )
    return _view(source)


# 021-A6.4 (D-143): save or replace a Paymob source's API key, its read key. The previous one
# retires at once; it is sealed apart from the HMAC secret, never returned and never verifies a
# callback.
@router.put(
    SOURCES + "/{source_id}/paymob-read-key",
    response_model=PaymentSourceResponse,
    responses={
        409: {"model": ErrorResponse, "description": "provider_mismatch: not a Paymob source."},
        503: {"model": ErrorResponse, "description": "Paymob sources are not enabled."},
    },
)
def replace_paymob_read_key(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    data: PaymobReadKeyInput,
    request: Request,
    session: SessionDep,
    browser: BrowserDep,
) -> PaymentSourceResponse:
    source = _admin(request, session, browser).replace_paymob_read_key(
        agency_id, client_id, source_id, data.api_key
    )
    return _view(source)


# 021-A6.4 (D-138 (3), D-143): look up one Paymob transaction by its ID, or an order's last
# transaction, with the source's read key, and record it as its verified callback would be. At
# most 10 lookups per source every 10 minutes. The route takes no request transaction: the
# service authorizes in one transaction, reads Paymob holding no lock and records in another
# after rechecking the actor and the source (review of PR 55, D-144).
@router.post(
    SOURCES + "/{source_id}/paymob-lookup",
    response_model=PaymobLookupResult,
    responses={
        409: {
            "model": ErrorResponse,
            "description": "provider_mismatch, source_inactive, read_key_required, "
            "read_key_rejected or source_changed (the source's read key, region or live "
            "integration IDs changed while Paymob answered; nothing was recorded).",
        },
        429: {"model": ErrorResponse, "description": "More than 10 lookups in 10 minutes."},
        503: {
            "model": ErrorResponse,
            "description": "payments_unavailable (lookups are off) or provider_unavailable.",
        },
    },
)
def paymob_lookup(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    data: PaymobLookupInput,
    request: Request,
    background: BackgroundTasks,
    session_token: BrowserTokenDep,
) -> PaymobLookupResult:
    state = request.app.state
    result = PaymobLookup(
        state.engine,
        state.settings,
        state.security_engine,
        getattr(state, "paymob_transport", None),
    ).run(
        session_token,
        agency_id,
        client_id,
        source_id,
        transaction_id=data.transaction_id,
        order_id=data.order_id,
    )
    with Session(state.engine) as session:
        deferred = is_behind(session, agency_id, client_id)
    if deferred:
        background.add_task(run_catch_up, state.engine, agency_id, client_id)
    return PaymobLookupResult(
        found=result.found,
        kind=result.kind,  # type: ignore[arg-type]
        outcome=result.outcome,  # type: ignore[arg-type]
        reason=result.reason,
        deferred=deferred,
    )


# 021-A6.1 (WA-7): read back the charges, refunds and disputes of the last `days` days with a
# Stripe source's restricted key; 021-A6.2 (WA-8): read back a Whop source's payments with its
# API key. At most once per source every 10 minutes. The route takes no request transaction: the
# service authorizes in one transaction, reads the provider holding no lock and records in
# another after rechecking the actor and the source (D-145), as the Paymob lookup does.
@router.post(
    SOURCES + "/{source_id}/reconcile",
    response_model=ReconcileResult,
    responses={
        409: {
            "model": ErrorResponse,
            "description": "provider_mismatch (not a Stripe or Whop source), source_inactive, "
            "read_key_rejected or source_changed (the source's read key changed while the "
            "provider answered; nothing was recorded).",
        },
        429: {"model": ErrorResponse, "description": "Read back less than 10 minutes ago."},
        503: {"model": ErrorResponse, "description": "The provider is off or did not answer."},
    },
)
def reconcile_stripe_source(
    agency_id: UUID,
    client_id: UUID,
    source_id: UUID,
    data: ReconcileInput,
    request: Request,
    background: BackgroundTasks,
    session_token: BrowserTokenDep,
) -> ReconcileResult:
    state = request.app.state
    result = PaymentReconciler(
        state.engine,
        state.settings,
        state.security_engine,
        getattr(state, "stripe_transport", None),
        getattr(state, "whop_transport", None),
    ).run(session_token, agency_id, client_id, source_id, data.days)
    with Session(state.engine) as session:
        behind = result.deferred or is_behind(session, agency_id, client_id)
    if behind:
        background.add_task(run_catch_up, state.engine, agency_id, client_id)
    return ReconcileResult(
        charges=result.charges,
        refunds=result.refunds,
        disputes=result.disputes,
        outcomes=ReconcileCounts(**result.counts),
        reasons=[
            ReconcileReason(outcome=outcome, reason=reason, count=count)  # type: ignore[arg-type]
            for outcome, reason, count in result.reasons
        ],
        truncated=result.truncated,
        deferred=result.deferred,
        payments=result.payments,
    )


# Stripe events (021-A6.1, WA-7): Stripe-Signature with t within 300 seconds and v1, the hex
# HMAC-SHA256 of "t.raw body" under one of the source's signing secrets. Every verified event is
# recorded and answered 200; an invalid signature or an unknown, disabled or malformed key gets
# the same 401 and stores nothing.
@callback_router.post(
    "/stripe/callback/{public_key}",
    response_model=CallbackReceived,
    responses={
        401: {"model": ErrorResponse, "description": "Invalid signature or unknown source."},
        503: {"model": ErrorResponse, "description": "Stripe sources are not enabled."},
    },
    openapi_extra={
        "parameters": [
            {
                "name": "Stripe-Signature",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "t=<unix seconds>,v1=<hex HMAC-SHA256 of '<t>.<raw body>'>",
            }
        ],
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": {"type": "object"}}},
        },
    },
)
def stripe_callback(
    public_key: str,
    request: Request,
    background: BackgroundTasks,
    session: SessionDep,
    body: RawBody,
) -> CallbackReceived:
    settings = request.app.state.settings
    now = now_utc()
    require_stripe(settings, now.date())
    peer = request.client.host if request.client else "unknown"
    _limit(request, "stripe-peer", peer)
    _limit(request, "stripe-key", public_key[:100])
    require_token_keys(settings)
    source = live_source(session, public_key, "stripe")
    if source is None:
        raise PaymentError("invalid_signature", 401)
    try:
        event = stripe.verify(
            body,
            request.headers.get("stripe-signature"),
            live_secrets(session, settings, source, now),
            now,
        )
    except stripe.Unverifiable as error:
        raise PaymentError("invalid_signature", 401) from error
    receive_stripe(session, source, event)
    if is_behind(session, source.agency_id, source.client_id):
        background.add_task(
            run_catch_up, request.app.state.engine, source.agency_id, source.client_id
        )
    return CallbackReceived(status="received")


# Whop events (021-A6.2, WA-8): Standard Webhooks headers, with a webhook-timestamp within 300
# seconds and a v1 entry that is the base64 HMAC-SHA256 of "webhook-id.timestamp.raw body" under
# one of the source's ws_ secrets. Every verified event is recorded and answered 200 at once (Whop
# allows 5 seconds); an invalid signature or an unknown, disabled or malformed key gets the same
# 401 and stores nothing. The route takes no request transaction, so that none is open while
# Whop's production API confirms a live payment (D-145).
@callback_router.post(
    "/whop/callback/{public_key}",
    response_model=CallbackReceived,
    responses={
        401: {"model": ErrorResponse, "description": "Invalid signature or unknown source."},
        503: {
            "model": ErrorResponse,
            "description": "Whop sources are not enabled, or Whop's production API could not "
            "confirm a live payment, or the source's API key was replaced meanwhile (Whop "
            "delivers the event again).",
        },
    },
    openapi_extra={
        "parameters": [
            {
                "name": "webhook-id",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "The delivery's ID, the same on every retry.",
            },
            {
                "name": "webhook-timestamp",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "Unix seconds; within 300 seconds of Connect's clock.",
            },
            {
                "name": "webhook-signature",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "Space-separated v1,<base64 HMAC-SHA256 of "
                "'<webhook-id>.<webhook-timestamp>.<raw body>'> entries.",
            },
        ],
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": {"type": "object"}}},
        },
    },
)
def whop_callback(
    public_key: str,
    request: Request,
    background: BackgroundTasks,
    body: RawBody,
) -> CallbackReceived:
    state = request.app.state
    settings = state.settings
    now = now_utc()
    require_whop(settings, now.date())
    peer = request.client.host if request.client else "unknown"
    _limit(request, "whop-peer", peer)
    _limit(request, "whop-key", public_key[:100])
    require_token_keys(settings)
    source = receive_whop(
        state.engine,
        settings,
        public_key,
        body,
        {name: request.headers.get(name) for name in whop.HEADERS},
        now,
        getattr(state, "whop_transport", None),
    )
    with Session(state.engine) as session:
        behind = is_behind(session, source.agency_id, source.client_id)
    if behind:
        background.add_task(run_catch_up, state.engine, source.agency_id, source.client_id)
    return CallbackReceived(status="received")


# Kashier events (021-A6.3, WA-9, D-136): x-kashier-signature is the hex HMAC-SHA256, under one of
# the source's Payment API Keys, of the sorted signatureKeys fields of data as key=value pairs with
# RFC 3986 encoded values, joined by &. Every verified event is recorded and answered 200 without a
# body, as Kashier asks; an invalid signature or an unknown, disabled or malformed key gets the same
# 401 and stores nothing. No Kashier amount posts until the owner confirms its unit.
@callback_router.post(
    "/kashier/callback/{public_key}",
    status_code=200,
    response_class=Response,
    responses={
        200: {"description": "Received; no body, as Kashier asks."},
        401: {"model": ErrorResponse, "description": "Invalid signature or unknown source."},
        503: {"model": ErrorResponse, "description": "Kashier sources are not enabled."},
    },
    openapi_extra={
        "parameters": [
            {
                "name": "x-kashier-signature",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
                "description": "Hex HMAC-SHA256 of the sorted signatureKeys fields of data as "
                "key=value pairs with RFC 3986 encoded values, joined by &.",
            }
        ],
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": {"type": "object"}}},
        },
    },
)
def kashier_callback(
    public_key: str,
    request: Request,
    session: SessionDep,
    body: RawBody,
) -> Response:
    settings = request.app.state.settings
    now = now_utc()
    require_kashier(settings, now.date())
    peer = request.client.host if request.client else "unknown"
    _limit(request, "kashier-peer", peer)
    _limit(request, "kashier-key", public_key[:100])
    require_token_keys(settings)
    source = live_source(session, public_key, "kashier")
    if source is None:
        raise PaymentError("invalid_signature", 401)
    try:
        event = kashier.verify(
            body,
            request.headers.get(kashier.HEADER),
            live_secrets(session, settings, source, now),
        )
    except kashier.Unverifiable as error:
        raise PaymentError("invalid_signature", 401) from error
    receive_kashier(session, source, event)
    return Response(status_code=200)
