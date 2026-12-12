"""Installation probe and continuity handoff routes (specification 021-A2, D-122).

Owners and Admins create and read probes of a client's browser source (H-01). The two public
routes derive their client from the source's public key, require an Origin on its exact allowed
list (app.api.collection._browser_source, which also lets that origin read the answer and applies
the per-source rate limit) and read a JSON or text/plain body. Neither public route echoes a
capability, token or reference, and the continuity route answers every refusal with the same
`unavailable` body (GP-03). The form reference route (021-A3.0, D-129) returns the reference it
issued, once, to the page that asked, and also answers every refusal with `unavailable`.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.api.collection import PublicKey, _browser_source, _limit, _public_body
from app.api.dependencies import BrowserDep, RawBody, SessionDep
from app.api.identity import _body
from app.api.schemas import ErrorResponse
from app.services.collection import lock_client, require_live_source
from app.services.continuity import (
    CAPABILITY,
    ProbeAdmin,
    ProbeView,
    issue_continuity,
    issue_reference,
    receive_probe,
)

router = APIRouter(tags=["Installation and continuity"])
Origin = Annotated[str, Field(min_length=8, max_length=200)]
Version = Annotated[str, Field(pattern=r"^[0-9]{1,3}[.][0-9]{1,3}[.][0-9]{1,3}$")]


class ProbeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: UUID
    origin: Origin


class ProbeResponse(BaseModel):
    id: UUID
    source_id: UUID
    origin: str
    status: Literal["pending", "received", "origin_mismatch", "expired"]
    created_at: datetime
    expires_at: datetime
    consumed_at: datetime | None
    # Reported by the page's tracker; Connect does not verify it.
    reported_version: str | None


class IssuedProbe(BaseModel):
    probe: ProbeResponse
    # Shown once; never logged or placed in an address.
    capability: str


class ProbeIntake(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capability: Annotated[str, Field(pattern=CAPABILITY.pattern)]
    tracker_version: Version | None = None


class ProbeReceipt(BaseModel):
    status: Literal["received", "origin_mismatch"]


class ContinuityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_token: Annotated[str, Field(min_length=8, max_length=128)]
    destination: Literal["calendly"]
    reference: Annotated[str, Field(min_length=1, max_length=300)]


class ContinuityResponse(BaseModel):
    status: Literal["issued", "unavailable"]
    expires_at: datetime | None = None


class ReferenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_token: Annotated[str, Field(min_length=8, max_length=128)]
    destination: Literal["tally", "typeform", "cal_com", "clickfunnels", "manychat"]


class ReferenceResponse(BaseModel):
    status: Literal["issued", "unavailable"]
    # Shown once to the page that asked; it goes only into the tool's hidden ts_ref field.
    reference: str | None = None
    expires_at: datetime | None = None


def _probe(view: ProbeView) -> ProbeResponse:
    probe = view.probe
    return ProbeResponse(
        id=probe.id,
        source_id=probe.source_id,
        origin=probe.origin,
        status=view.status,  # type: ignore[arg-type]
        created_at=probe.created_at,
        expires_at=probe.expires_at,
        consumed_at=probe.consumed_at,
        reported_version=probe.reported_version,
    )


NO_STORE = {"Cache-Control": "no-store"}


# Create a five-minute, one-use probe for one registered origin of an active browser source.
@router.post(
    "/agencies/{agency_id}/clients/{client_id}/installation-probes",
    status_code=201,
    response_model=IssuedProbe,
    responses={
        404: {"model": ErrorResponse, "description": "Unknown browser source."},
        409: {"model": ErrorResponse, "description": "Inactive source or five open probes."},
        422: {"model": ErrorResponse, "description": "Origin not registered on the source."},
    },
)
def create_installation_probe(
    agency_id: UUID,
    client_id: UUID,
    data: ProbeInput,
    session: SessionDep,
    browser: BrowserDep,
) -> JSONResponse:
    view, capability = ProbeAdmin(session, browser.user.id).create(
        agency_id, client_id, data.source_id, data.origin
    )
    body = IssuedProbe(probe=_probe(view), capability=capability)
    return JSONResponse(body.model_dump(mode="json"), 201, headers=NO_STORE)


@router.get(
    "/agencies/{agency_id}/clients/{client_id}/installation-probes/{probe_id}",
    response_model=ProbeResponse,
    responses={404: {"model": ErrorResponse, "description": "Unknown or deleted probe."}},
)
def read_installation_probe(
    agency_id: UUID, client_id: UUID, probe_id: UUID, session: SessionDep, browser: BrowserDep
) -> ProbeResponse:
    return _probe(ProbeAdmin(session, browser.user.id).read(agency_id, client_id, probe_id))


# The probe request of the page's tracker (installationProbe). It writes only the probe's own
# row: no event, consent, subject, identity, ledger, attribution or conversion state.
@router.post(
    "/collect/v1/{public_key}/installation-probe",
    tags=["Public collection"],
    response_model=ProbeReceipt,
    responses={
        404: {"model": ErrorResponse, "description": "Unknown source or capability."},
        409: {"model": ErrorResponse, "description": "The probe was already used."},
        410: {"model": ErrorResponse, "description": "The probe expired."},
    },
    openapi_extra=_body(ProbeIntake, "application/json", "text/plain"),
)
def receive_installation_probe(
    public_key: PublicKey, request: Request, session: SessionDep, body: RawBody
) -> JSONResponse:
    source = _browser_source(request, session, public_key)
    data = _public_body(request, body, ProbeIntake)
    outcome = receive_probe(
        session,
        source,
        request.headers.get("origin", ""),
        data.capability,
        data.tracker_version,
    )
    return JSONResponse({"status": outcome}, 200, headers=NO_STORE)


# Issue a destination-bound continuity handoff for the holder of a browser subject token whose
# attribution consent is effective (GP-03). The first destination is the Calendly embed.
@router.post(
    "/collect/v1/{public_key}/continuity-handoffs",
    tags=["Public collection"],
    response_model=ContinuityResponse,
    status_code=201,
    responses={
        200: {"model": ContinuityResponse, "description": "Unavailable, for every refusal."}
    },
    openapi_extra=_body(ContinuityInput, "application/json", "text/plain"),
)
def issue_continuity_handoff(
    public_key: PublicKey, request: Request, session: SessionDep, body: RawBody
) -> JSONResponse:
    source = _browser_source(request, session, public_key, bucket="consent-state")
    try:
        data = _public_body(request, body, ContinuityInput)
    except ValidationError:
        return JSONResponse({"status": "unavailable"}, 200, headers=NO_STORE)
    settings = request.app.state.settings
    # Per-subject limit; the bucket key is a keyed digest of the token (app.services.auth).
    _limit(request, "continuity-handoff", data.subject_token, settings.consent_state_per_minute)
    now = lock_client(session, source.client_id)
    require_live_source(session, "browser", source.id)
    expires_at = issue_continuity(
        session,
        source,
        subject_token=data.subject_token,
        destination=data.destination,
        reference=data.reference,
        now=now,
    )
    if expires_at is None:
        return JSONResponse({"status": "unavailable"}, 200, headers=NO_STORE)
    return JSONResponse(
        {"status": "issued", "expires_at": expires_at.isoformat()}, 201, headers=NO_STORE
    )


# Issue a one-time form reference for the holder of a browser subject token whose attribution
# consent is effective (021-A3.0, D-129). Only the reference goes into the hidden ts_ref field of
# Tally, Typeform or Cal.com; the tool's signed webhook redeems it once within sixty minutes. The
# subject token stays in this request body.
@router.post(
    "/collect/v1/{public_key}/continuity-references",
    tags=["Public collection"],
    response_model=ReferenceResponse,
    status_code=201,
    responses={200: {"model": ReferenceResponse, "description": "Unavailable, for every refusal."}},
    openapi_extra=_body(ReferenceInput, "application/json", "text/plain"),
)
def issue_continuity_reference(
    public_key: PublicKey, request: Request, session: SessionDep, body: RawBody
) -> JSONResponse:
    source = _browser_source(request, session, public_key, bucket="consent-state")
    try:
        data = _public_body(request, body, ReferenceInput)
    except ValidationError:
        return JSONResponse({"status": "unavailable"}, 200, headers=NO_STORE)
    settings = request.app.state.settings
    # Per-subject limit; the bucket key is a keyed digest of the token (app.services.auth).
    _limit(request, "continuity-reference", data.subject_token, settings.consent_state_per_minute)
    now = lock_client(session, source.client_id)
    require_live_source(session, "browser", source.id)
    issued = issue_reference(
        session, source, subject_token=data.subject_token, destination=data.destination, now=now
    )
    if issued is None:
        return JSONResponse({"status": "unavailable"}, 200, headers=NO_STORE)
    reference, expires_at = issued
    return JSONResponse(
        {"status": "issued", "reference": reference, "expires_at": expires_at.isoformat()},
        201,
        headers=NO_STORE,
    )
