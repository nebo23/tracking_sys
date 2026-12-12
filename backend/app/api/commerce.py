"""Store commerce routes (specification 021-B1.1, D-118).

Readers with finance:read read a store connection's summary: its history limit (A2), last
read, counts per transaction outcome, posted, declared and held amounts per currency, and each
payment gateway with its authority. An Owner or Admin session chooses a gateway's authority
(GP-04); store authority while the client has an active payment source needs
confirm_no_overlap (A1). Service keys and client viewers never change an authority.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import Field

from app.api.dependencies import BrowserDep, ReaderDep, SessionDep
from app.api.schemas import ErrorResponse, Input, Output
from app.services.access import resolve_scope
from app.services.commerce import CommerceAdmin, store_summary

router = APIRouter(tags=["Commerce"])

Gateway = Annotated[str, Field(min_length=1, max_length=64)]


class StoreReference(Output):
    domain: str | None
    # 021-B2.1: the store's ID for a store bound by its ID (Salla, Zid); null otherwise.
    store_id: str | None
    name: str | None
    development: bool
    # 021-B2.1: the store's type as the provider states it (Salla: demo, development or
    # live; null when not stated).
    kind: str | None


class StoreHistory(Output):
    limited: bool
    limit_days: int
    reason: Literal["read_all_orders_not_granted"] | None


class StoreAmount(Output):
    block: Literal["verified", "declared", "held"]
    kind: Literal["sales", "adjustments"]
    currency: str
    exponent: int
    amount: str


class StoreGateway(Output):
    gateway: str
    authority: Literal["unassigned", "store", "other_source"]
    payment_source_id: UUID | None
    manual: bool
    first_seen_at: datetime
    decided_at: datetime | None
    overlap_confirmed_at: datetime | None
    locked: bool
    outcomes: dict[str, int]


# 021-B1.2: the optional order webhook of a WooCommerce store.
class StoreWebhook(Output):
    secret_set: bool


class StoreSummary(Output):
    connection_id: UUID
    provider: str
    store: StoreReference
    history: StoreHistory
    last_read_at: datetime | None
    outcomes: dict[str, int]
    amounts: list[StoreAmount]
    gateways: list[StoreGateway]
    active_payment_sources: int
    # 021-B1.2: facts the store deleted after Connect read them; the ledger is unchanged.
    deleted_at_source: int
    # 021-B1.2: null for a store without an optional webhook (Shopify).
    webhook: StoreWebhook | None
    # 021-B2.1 (D-141 (4)): posting is gated: every fact is recorded and nothing posts.
    gated: bool


class GatewayInput(Input):
    gateway: Gateway
    authority: Literal["store", "other_source"]
    payment_source_id: UUID | None = None
    confirm_no_overlap: bool = False


class GatewayResponse(Output):
    gateway: str
    authority: Literal["unassigned", "store", "other_source"]
    payment_source_id: UUID | None
    decided_at: datetime | None
    overlap_confirmed_at: datetime | None
    locked: bool


REFUSALS: dict[int | str, dict[str, object]] = {
    404: {"model": ErrorResponse, "description": "The gateway was not seen on this store."},
    409: {
        "model": ErrorResponse,
        "description": "authority_locked, overlap_confirmation_required or connection_not_active.",
    },
}


@router.get(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/commerce",
    response_model=StoreSummary,
)
def read_store_summary(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    request: Request,
    session: SessionDep,
    principal: ReaderDep,
) -> StoreSummary:
    access = resolve_scope(session, principal, agency_id, client_id, "finance:read")
    return StoreSummary.model_validate(
        store_summary(session, request.app.state.connector_providers, access, connection_id)
    )


@router.put(
    "/agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/commerce/gateways",
    response_model=GatewayResponse,
    responses=REFUSALS,
)
def set_gateway_authority(
    agency_id: UUID,
    client_id: UUID,
    connection_id: UUID,
    data: GatewayInput,
    session: SessionDep,
    browser: BrowserDep,
) -> GatewayResponse:
    row = CommerceAdmin(session, browser.user.id).set_gateway(
        agency_id,
        client_id,
        connection_id,
        gateway=data.gateway,
        authority=data.authority,
        payment_source_id=data.payment_source_id,
        confirm_no_overlap=data.confirm_no_overlap,
    )
    return GatewayResponse(
        gateway=row.gateway,
        authority=row.authority,  # type: ignore[arg-type]
        payment_source_id=row.payment_source_id,
        decided_at=row.decided_at,
        overlap_confirmed_at=row.overlap_confirmed_at,
        locked=row.posted_at is not None,
    )
