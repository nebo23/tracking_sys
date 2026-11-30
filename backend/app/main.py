"""FastAPI application factory for the backend and database foundation."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.advertising import router as advertising_router
from app.api.attribution import router as attribution_router
from app.api.auth import router as auth_router
from app.api.billing import router as billing_router
from app.api.billing import webhook_router as billing_webhook_router
from app.api.branding import router as branding_router
from app.api.collection import public_router as collection_public_router
from app.api.collection import router as collection_router
from app.api.collection import webhook_router as collection_webhook_router
from app.api.commerce import router as commerce_router
from app.api.connectors import callback_router as connector_callback_router
from app.api.connectors import provider_router as connector_provider_router
from app.api.connectors import router as connectors_router
from app.api.connectors import webhook_router as connector_webhook_router
from app.api.continuity import router as continuity_router
from app.api.google import router as google_router
from app.api.identity import router as identity_router
from app.api.integrations import callback_router as integration_callback_router
from app.api.integrations import router as integrations_router
from app.api.links import redirect_router
from app.api.links import router as links_router
from app.api.middleware import RequestBoundary
from app.api.offboarding import router as offboarding_router
from app.api.payments import callback_router as payment_callback_router
from app.api.payments import router as payments_router
from app.api.plans import router as plans_router
from app.api.public_cors import PlatformCors, PublicCollectionCors
from app.api.public_profiles import router as public_profile_router
from app.api.report_delivery import router as report_delivery_router
from app.api.reports import router as reports_router
from app.api.revenue import router as revenue_router
from app.api.schemas import ErrorResponse
from app.api.tenancy import router as tenancy_router
from app.api.whatsapp import router as whatsapp_router
from app.api.whatsapp import webhook_router as whatsapp_webhook_router
from app.billing.paddle import build_billing_provider
from app.config import Settings
from app.database import create_database_engine, expected_revision, readiness_failure
from app.links.verification import DnsResolver, DomainVerifier, PinnedTlsProbe
from app.logging_config import configure_logging
from app.reporting.common import ReportError
from app.security import AuthError, RateLimited
from app.services.agency_closure import ClosureRefused
from app.services.agreements import AgreementRequired
from app.services.attribution_models import AttributionError
from app.services.billing import BillingRefused
from app.services.collection import CollectionError, browser_origins
from app.services.commerce import CommerceError
from app.services.connectors import ConnectorError, build_providers
from app.services.declarations import DeclarationRefused
from app.services.google import GoogleOIDC
from app.services.identity import IdentityError
from app.services.integrations import IntegrationError
from app.services.ledger_store import LedgerConflict, LedgerUnavailable
from app.services.links import LinkConflict
from app.services.payments import PaymentError
from app.services.plans import PlanLimitReached, PlanUnavailable
from app.services.public_profiles import PublicProfileError
from app.services.revenue_identity import AssociationError
from app.services.tenancy import AccessDenied, MembershipConflict
from app.services.whatsapp import WhatsappError


# Liveness body: the process answers HTTP; it says nothing about the database.
class HealthResponse(BaseModel):
    status: Literal["ok"]


# Readiness body: whether the database is reachable at the exact expected migration revision.
class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]


# Build a configured application. Uvicorn calls it with --factory; tests pass explicit
# settings. Without an argument, Settings() reads the environment and root .env and fails
# closed on invalid configuration before any route is served.
def create_app(settings: Settings | None = None) -> FastAPI:
    configuration = settings if settings is not None else Settings()
    logger = configure_logging()

    # Application lifetime: create the request engine and a small separate security engine at
    # startup, read the expected migration head, and dispose of both pools at shutdown. The
    # lifespan does not run migrations or block startup on database availability. Logging is
    # configured again here because a server may apply its own logging configuration after the
    # application object was built; the allowlist must cover the server's loggers as well.
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        application.state.engine = create_database_engine(configuration)
        # Counters/failure events commit independently while a request may hold a user lock.
        # A separate bounded pool prevents concurrent requests starving their own commits.
        application.state.security_engine = create_database_engine(configuration, pool_size=2)
        try:
            application.state.expected_revision = expected_revision()
            logger.info("application_started")
            yield
        finally:
            application.state.engine.dispose()
            application.state.security_engine.dispose()
            logger.info("application_stopped")

    application = FastAPI(
        title="Tracking System API",
        version="0.5.0",
        description=(
            "Agency/client access, email/password authentication, invitations, "
            "scoped service credentials, numeric email verification, and optional Google sign-in. "
            "Facebook sign-in is deferred. "
            "Cookie mutations require an allowed Origin and X-CSRF-Token "
            "from login or /auth/me. "
            "Event collection (specification 004): trusted intake with ingest keys, limited-trust "
            "public intake, generic signed webhooks, consent, erasure, and diagnostics. "
            "Managed links (specification 005): campaigns, content references, UTM templates, "
            "destination origins, custom domains, managed links, safe redirects, and a "
            "non-mutating public consent-state read for the website tracker. "
            "Connectors (specification 009-A): OAuth connection lifecycle with a synthetic "
            "development provider, status, sync requests, and disconnection. "
            "Revenue and payments (specification 015): the client ledger derived from "
            "stored evidence, Paymob sources with signed processed callbacks, and CSV "
            "imports and manual declarations of unverified revenue, Cal.com bookings and "
            "CRM stage changes through signed integration sources, and WhatsApp referrals. "
            "Reports (specification 016-A): social, advertising spend and recorded-revenue "
            "reports over stored facts on source-native days, with previous-period "
            "comparisons, revision-bound pages and bounded CSV downloads. "
            "Plans (specification 017-A): every agency has a plan whose limits the server "
            "enforces on creation, a usage view, agency closure by its Owner with a "
            "30-day grace period, and the record of agreement to the Terms of Service and "
            "the Privacy Policy at registration and every sign-in. "
            "Billing (specification 017-C): the platform's own subscriptions through Paddle "
            "Billing as merchant of record, with prices, a trial, a hold, checkout, plan "
            "changes, cancellation, payments and invoices, and Paddle's signed webhooks."
        ),
        lifespan=lifespan,
        responses={
            code: {"model": ErrorResponse} for code in (400, 401, 403, 409, 413, 422, 429, 503)
        },
    )
    application.state.settings = configuration
    # Google endpoint client (network access, cached discovery and keys); tests substitute it.
    application.state.google = GoogleOIDC(configuration)
    # Connector adapters (specifications 009-A and 010-C): the development synthetic providers
    # when their state file is configured, and the live Instagram adapter only when enabled,
    # configured, and allowed by current provider rules; tests substitute providers in code.
    application.state.connector_providers = build_providers(configuration)
    # The Paddle adapter of platform billing (specification 017-C) when billing is enabled;
    # tests substitute one bound to a synthetic Paddle-shaped server.
    application.state.billing_provider = build_billing_provider(configuration)
    # Custom-domain verifier (specification 005-E): live DNS and TLS only when explicitly
    # enabled; otherwise verification answers 503. Tests substitute synthetic adapters in code.
    application.state.domain_verifier = (
        DomainVerifier(DnsResolver(), PinnedTlsProbe())
        if configuration.link_domain_verification == "live"
        else None
    )
    application.add_middleware(RequestBoundary)
    # Credentialed CORS for the configured platform origins only; it skips public collection
    # routes, whose registered customer origins get uncredentialed, per-source access from the
    # outermost PublicCollectionCors (specification 004, R004-01).
    application.add_middleware(
        PlatformCors,
        allow_origins=configuration.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Authorization"],
        # D11 (017-A): the interface may read how long to wait after a rate limit; no other
        # response header is exposed.
        expose_headers=["Retry-After"],
    )
    application.add_middleware(
        PublicCollectionCors,
        origins=lambda app, public_key: browser_origins(app.state.engine, public_key),
    )

    # The handlers below translate known exceptions into fixed, sanitized JSON error codes.
    # None of them echo exception text, request input, or database details to the caller.

    # Authentication/authorization failures raised with an explicit code and status.
    @application.exception_handler(AuthError)
    async def authentication_error(request: Request, error: AuthError) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # Event collection failures carry a fixed public code; 503 responses invite a retry.
    @application.exception_handler(CollectionError)
    async def collection_error(request: Request, error: CollectionError) -> JSONResponse:
        headers = {"Retry-After": "1"} if error.status == 503 else None
        return JSONResponse({"error": error.code}, status_code=error.status, headers=headers)

    # Connector failures (specification 009-A) carry a fixed public code.
    @application.exception_handler(ConnectorError)
    async def connector_error(request: Request, error: ConnectorError) -> JSONResponse:
        headers = {"Retry-After": "1"} if error.status == 503 else None
        return JSONResponse({"error": error.code}, status_code=error.status, headers=headers)

    # Payment failures (specification 015-B) carry a fixed public code; never a secret or
    # payload.
    # Store commerce refusals (specification 021-B1.1) carry a fixed public code.
    @application.exception_handler(CommerceError)
    async def commerce_error(request: Request, error: CommerceError) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # Public-profile refusals (specification 021-IG-P) carry a fixed public code; a manual read
    # asked within the hour states the wait in Retry-After.
    @application.exception_handler(PublicProfileError)
    async def public_profile_error(request: Request, error: PublicProfileError) -> JSONResponse:
        headers = None if error.retry_after is None else {"Retry-After": str(error.retry_after)}
        return JSONResponse({"error": error.code}, status_code=error.status, headers=headers)

    @application.exception_handler(PaymentError)
    async def payment_error(request: Request, error: PaymentError) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # Refused CSV files and declarations (specification 015-C) carry a closed code and never
    # echo a rejected value.
    @application.exception_handler(DeclarationRefused)
    async def declaration_error(request: Request, error: DeclarationRefused) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # Integration failures (specification 015-D) carry a fixed public code; never a secret.
    @application.exception_handler(IntegrationError)
    async def integration_error(request: Request, error: IntegrationError) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # WhatsApp failures (specification 015-E) carry a fixed public code; never a secret.
    @application.exception_handler(WhatsappError)
    async def whatsapp_error(request: Request, error: WhatsappError) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # Identity refusals (specification 006) carry a closed code; never an identifier.
    @application.exception_handler(IdentityError)
    async def identity_error(request: Request, error: IdentityError) -> JSONResponse:
        headers = {"Retry-After": "1"} if error.status == 503 else None
        return JSONResponse({"error": error.code}, status_code=error.status, headers=headers)

    # The persisted ledger is not ready or is behind its evidence (007-B): retry shortly.
    @application.exception_handler(LedgerUnavailable)
    async def ledger_unavailable(request: Request, error: LedgerUnavailable) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=503, headers={"Retry-After": "1"})

    # Stale or conflicting ledger requests (007-B): a closed code, never a value.
    @application.exception_handler(LedgerConflict)
    async def ledger_conflict(request: Request, error: LedgerConflict) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # Attribution refusals (008-B) carry a closed code; attribution_stale (503) invites a
    # retry. Never a person, an event or a value.
    @application.exception_handler(AttributionError)
    async def attribution_error(request: Request, error: AttributionError) -> JSONResponse:
        headers = {"Retry-After": "1"} if error.status == 503 else None
        return JSONResponse({"error": error.code}, status_code=error.status, headers=headers)

    # Association refusals (007-C) carry a closed code; never a person or a sale.
    @application.exception_handler(AssociationError)
    async def association_error(request: Request, error: AssociationError) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # Report refusals (specification 016-A) carry a closed code; never a rejected value.
    @application.exception_handler(ReportError)
    async def report_error(request: Request, error: ReportError) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # Managed-host or hostname conflicts (specification 005) carry a fixed code.
    @application.exception_handler(LinkConflict)
    async def link_conflict(request: Request, error: LinkConflict) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=409)

    # Tenant policy denials share one response so callers cannot probe resource existence.
    @application.exception_handler(AccessDenied)
    async def access_error(request: Request, error: AccessDenied) -> JSONResponse:
        return JSONResponse({"error": "access_denied"}, status_code=403)

    # A creation beyond a limit of the agency's plan (017-A, D4): the limit, its value and the
    # current use, never a name or an identifier.
    @application.exception_handler(PlanLimitReached)
    async def plan_limit(request: Request, error: PlanLimitReached) -> JSONResponse:
        return JSONResponse(
            {
                "error": PlanLimitReached.code,
                "limit": error.limit,
                "value": error.value,
                "used": error.used,
            },
            status_code=409,
        )

    # A registration or sign-in without the current agreement versions (017-A, D10) is told
    # which versions are current and whether their texts are published.
    @application.exception_handler(AgreementRequired)
    async def agreement_required(request: Request, error: AgreementRequired) -> JSONResponse:
        current = error.current
        return JSONResponse(
            {
                "error": AgreementRequired.code,
                "agreements": {
                    "terms": current.terms,
                    "privacy": current.privacy,
                    "published": current.published,
                },
            },
            status_code=422,
        )

    # Billing refusals (017-C, D-103) carry a closed code; never a secret, a signature or a
    # provider message.
    @application.exception_handler(BillingRefused)
    async def billing_refused(request: Request, error: BillingRefused) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # Agency closure refusals (017-A, D8) carry a closed code.
    @application.exception_handler(ClosureRefused)
    async def closure_refused(request: Request, error: ClosureRefused) -> JSONResponse:
        return JSONResponse({"error": error.code}, status_code=error.status)

    # An agency without a current plan, or no default plan for a new agency (017-A); never
    # expected, because the migration and agency creation assign one.
    @application.exception_handler(PlanUnavailable)
    async def plan_unavailable(request: Request, error: PlanUnavailable) -> JSONResponse:
        return JSONResponse({"error": PlanUnavailable.code}, status_code=409)

    # Allowed requests that would break membership invariants, such as removing a last Owner.
    @application.exception_handler(MembershipConflict)
    async def conflict_error(request: Request, error: MembershipConflict) -> JSONResponse:
        return JSONResponse({"error": "state_conflict"}, status_code=409)

    # Persistent throttles report only the wait time in the standard Retry-After header.
    @application.exception_handler(RateLimited)
    async def rate_error(request: Request, error: RateLimited) -> JSONResponse:
        return JSONResponse(
            {"error": "rate_limited"},
            status_code=429,
            headers={"Retry-After": str(error.retry_after)},
        )

    # Request and domain validation failures return one generic code.
    @application.exception_handler(RequestValidationError)
    @application.exception_handler(ValueError)
    async def validation_error(request: Request, error: Exception) -> JSONResponse:
        # Never echo input/context: those can contain passwords, tokens, or private identifiers.
        return JSONResponse({"error": "validation_failed"}, status_code=422)

    # Database constraint violations, such as concurrent duplicates, map to a state conflict.
    @application.exception_handler(IntegrityError)
    async def integrity_error(request: Request, error: IntegrityError) -> JSONResponse:
        return JSONResponse({"error": "state_conflict"}, status_code=409)

    # Other database failures, including lock timeouts, are logged by event name only and
    # reported as temporary with a short Retry-After.
    @application.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, error: SQLAlchemyError) -> JSONResponse:
        logger.error("database_operation_failed")
        return JSONResponse(
            {"error": "temporarily_unavailable"}, status_code=503, headers={"Retry-After": "1"}
        )

    application.include_router(auth_router)
    application.include_router(google_router)
    application.include_router(tenancy_router)
    application.include_router(plans_router)
    application.include_router(billing_router)
    application.include_router(offboarding_router)
    application.include_router(collection_router)
    application.include_router(collection_public_router)
    application.include_router(collection_webhook_router)
    application.include_router(identity_router)
    application.include_router(continuity_router)
    application.include_router(attribution_router)
    application.include_router(links_router)
    application.include_router(redirect_router)
    application.include_router(connectors_router)
    application.include_router(advertising_router)
    application.include_router(commerce_router)
    application.include_router(public_profile_router)
    application.include_router(revenue_router)
    application.include_router(reports_router)
    application.include_router(report_delivery_router)
    application.include_router(branding_router)
    application.include_router(payments_router)
    application.include_router(payment_callback_router)
    application.include_router(billing_webhook_router)
    application.include_router(integrations_router)
    application.include_router(integration_callback_router)
    application.include_router(whatsapp_router)
    application.include_router(whatsapp_webhook_router)
    application.include_router(connector_callback_router)
    application.include_router(connector_webhook_router)
    application.include_router(connector_provider_router)

    # Liveness: answers while the process runs, even when PostgreSQL is unavailable.
    @application.get("/health/live", response_model=HealthResponse, tags=["Health"])
    def liveness(response: Response) -> HealthResponse:
        """Report process availability independently of database availability."""
        response.headers["Cache-Control"] = "no-store"
        return HealthResponse(status="ok")

    # Readiness: 200 only with database access at the expected revision; otherwise 503 and a
    # logged sanitized reason. A failed probe does not stop the process or change the schema.
    @application.get(
        "/health/ready",
        response_model=ReadinessResponse,
        responses={503: {"model": ReadinessResponse, "description": "Dependency not ready"}},
        tags=["Health"],
    )
    def readiness(request: Request, response: Response) -> ReadinessResponse:
        """Require PostgreSQL access and the exact migration revision for this build."""
        response.headers["Cache-Control"] = "no-store"
        failure = readiness_failure(request.app.state.engine, request.app.state.expected_revision)
        if failure is not None:
            logger.warning("readiness_failed", extra={"reason": failure})
            response.status_code = 503
            return ReadinessResponse(status="not_ready")
        return ReadinessResponse(status="ready")

    return application
