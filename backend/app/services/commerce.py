"""Store payment gateway authority and the store summary (specification 021-B1.1, D-118).

An Owner or Admin chooses, for each payment gateway a store's transactions carry, who records
its payments (GP-04): the store (Shopify posts them) or another connected source (Shopify posts
nothing). A gateway's first posting locks the choice (409 authority_locked). Giving a gateway
store authority while the client has an active payment source, such as Paymob, needs the
explicit confirmation that the same payments do not also reach that source (amendment A1,
409 overlap_confirmation_required); the reverse order, a payment source added, reactivated or
given another live integration while a store has store-authority gateways, is checked by
app.services.payments with store_authority_present. Each change and each confirmation is
audited, and the store's next read is queued, which posts the held facts of a decided gateway
first.

The summary, for readers with finance:read, gives the store's history limit (A2), its last read,
the counts per outcome, the posted, declared and held amounts per currency and each gateway
with its authority and counts. Amounts are never added across currencies.

021-B1.2 adds WooCommerce stores: the count of facts the store deleted after Connect read them
(deleted_at_source, without amounts or identifiers) and, for a store with an optional webhook,
whether its secret is set.
"""

from collections import defaultdict
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.advertising.currencies import decimal_text
from app.commerce.profiles import profile_of
from app.commerce.shopify_api import LIMITED_DAYS
from app.connectors.contracts import ConnectorProvider
from app.models import (
    CommerceGateway,
    CommerceTransaction,
    ConnectorConnection,
    ConnectorSyncRun,
    PaymentSource,
)
from app.models.connectors import COMMERCE_PROVIDERS, KEY_DELIVERY_PROVIDERS
from app.security import now_utc
from app.services.access import ScopedAccess
from app.services.tenancy import AccessDenied, TenancyService
from app.services.woocommerce import webhook_secret_set

AMOUNT_BLOCKS = {"posted": "verified", "declared": "declared", "held_authority": "held"}
OPEN_RUNS = ("queued", "running")


class CommerceError(Exception):
    """A refusal with a fixed public code and HTTP status."""

    def __init__(self, code: str, status: int) -> None:
        self.code, self.status = code, status
        super().__init__(code)


def active_payment_sources(session: Session, agency_id: UUID, client_id: UUID) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(PaymentSource)
            .where(
                PaymentSource.agency_id == agency_id,
                PaymentSource.client_id == client_id,
                PaymentSource.status == "active",
            )
        )
        or 0
    )


# Whether a live store connection of the client has a gateway with store authority (A1).
def store_authority_present(session: Session, agency_id: UUID, client_id: UUID) -> bool:
    return (
        session.scalar(
            select(CommerceGateway.id)
            .join(ConnectorConnection, ConnectorConnection.id == CommerceGateway.connection_id)
            .where(
                CommerceGateway.agency_id == agency_id,
                CommerceGateway.client_id == client_id,
                CommerceGateway.authority == "store",
                ConnectorConnection.status != "disconnected",
            )
            .limit(1)
        )
        is not None
    )


def _store_connection(
    session: Session, agency_id: UUID, client_id: UUID, connection_id: UUID, *, lock: bool
) -> ConnectorConnection:
    query = select(ConnectorConnection).where(
        ConnectorConnection.agency_id == agency_id,
        ConnectorConnection.client_id == client_id,
        ConnectorConnection.id == connection_id,
    )
    if lock:
        query = query.with_for_update()
    connection = session.scalar(query.execution_options(populate_existing=True))
    if connection is None or connection.provider not in COMMERCE_PROVIDERS:
        raise AccessDenied()
    return connection


class CommerceAdmin(TenancyService):
    def set_gateway(
        self,
        agency_id: UUID,
        client_id: UUID,
        connection_id: UUID,
        *,
        gateway: str,
        authority: str,
        payment_source_id: UUID | None = None,
        confirm_no_overlap: bool = False,
        now: datetime | None = None,
    ) -> CommerceGateway:
        actor = self._manager(agency_id, write=True)
        client = self.get_client(agency_id, client_id)
        if client.status != "active":
            raise AccessDenied()
        connection = _store_connection(self.session, agency_id, client_id, connection_id, lock=True)
        if connection.status not in ("active", "reconnect_required"):
            raise CommerceError("connection_not_active", 409)
        if authority not in ("store", "other_source"):
            raise CommerceError("invalid_authority", 422)
        if authority == "store" and payment_source_id is not None:
            raise CommerceError("invalid_payment_source", 422)
        row = self.session.scalar(
            select(CommerceGateway)
            .where(
                CommerceGateway.connection_id == connection.id,
                CommerceGateway.gateway == gateway,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise CommerceError("gateway_not_found", 404)
        if payment_source_id is not None:
            source = self.session.scalar(
                select(PaymentSource.id).where(
                    PaymentSource.agency_id == agency_id,
                    PaymentSource.client_id == client_id,
                    PaymentSource.id == payment_source_id,
                )
            )
            if source is None:
                raise CommerceError("invalid_payment_source", 422)
        if row.authority == authority and row.payment_source_id == payment_source_id:
            return row
        if row.posted_at is not None:
            raise CommerceError("authority_locked", 409)
        moment = now or now_utc()
        overlap = authority == "store" and active_payment_sources(
            self.session, agency_id, client_id
        )
        if overlap and not confirm_no_overlap:
            raise CommerceError("overlap_confirmation_required", 409)
        row.authority, row.payment_source_id = authority, payment_source_id
        row.decided_at, row.decided_by_membership_id = moment, actor.id
        row.overlap_confirmed_at = moment if overlap else None
        row.updated_at = moment
        self._audit(agency_id, "commerce_gateway.updated", "commerce_gateway", row.id, client_id)
        if overlap:
            self._audit(
                agency_id,
                "commerce_gateway.no_overlap",
                "commerce_gateway",
                row.id,
                client_id,
            )
        if connection.status == "active":
            self._queue_read(connection)
        return row

    # Queue the store's next read (coalescing with an open one), which posts held facts first.
    def _queue_read(self, connection: ConnectorConnection) -> None:
        from app.services.connectors import _enqueue

        open_run = self.session.scalar(
            select(ConnectorSyncRun.id).where(
                ConnectorSyncRun.connection_id == connection.id,
                ConnectorSyncRun.stream == "orders",
                ConnectorSyncRun.status.in_(OPEN_RUNS),
            )
        )
        if open_run is None:
            _enqueue(self.session, connection, stream="orders")
            self.session.flush()


SALE_KINDS = frozenset({"sale", "capture"})


# Posted, declared and held amounts per currency, sales and adjustments apart.
def _amounts(rows: list[tuple]) -> list[dict]:
    totals: dict[tuple[str, str, str, int], int] = defaultdict(int)
    for kind, outcome, currency, exponent, minor, _count in rows:
        block = AMOUNT_BLOCKS.get(outcome)
        if block is None or currency is None or exponent is None or minor is None:
            continue
        part = "sales" if kind in SALE_KINDS else "adjustments"
        # SUM over bigint is numeric in PostgreSQL; amounts are whole minor units.
        totals[(block, part, currency, exponent)] += int(minor)
    return [
        {
            "block": block,
            "kind": part,
            "currency": currency,
            "exponent": exponent,
            "amount": decimal_text(minor, exponent),
        }
        for (block, part, currency, exponent), minor in sorted(totals.items())
    ]


def store_summary(
    session: Session,
    registry: dict[str, ConnectorProvider],
    access: ScopedAccess,
    connection_id: UUID,
) -> dict[str, Any]:
    if access.permission != "finance:read":
        raise AccessDenied()
    connection = _store_connection(
        session, access.agency_id, access.client_id, connection_id, lock=False
    )
    provider = registry.get(connection.provider)
    capability = provider.capability if provider is not None else None
    limited = capability.history_limited(connection.granted_scopes) if capability else False
    # 021-B2.1: a store bound by its ID (Salla, Zid) is named by that ID, never by a domain.
    bound = profile_of(connection.provider).bound_account
    limit = (
        capability.history_limit("orders", connection.granted_scopes)
        if capability is not None
        else LIMITED_DAYS
    )
    grouped = session.execute(
        select(
            CommerceTransaction.gateway,
            CommerceTransaction.kind,
            CommerceTransaction.outcome,
            CommerceTransaction.currency,
            CommerceTransaction.currency_exponent,
            func.sum(CommerceTransaction.amount_minor),
            func.count(),
        )
        .where(CommerceTransaction.connection_id == connection.id)
        .group_by(
            CommerceTransaction.gateway,
            CommerceTransaction.kind,
            CommerceTransaction.outcome,
            CommerceTransaction.currency,
            CommerceTransaction.currency_exponent,
        )
    ).all()
    deleted = session.scalar(
        select(func.count())
        .select_from(CommerceTransaction)
        .where(
            CommerceTransaction.connection_id == connection.id,
            CommerceTransaction.source_deleted_at.is_not(None),
        )
    )
    outcomes: dict[str, int] = defaultdict(int)
    per_gateway: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for gateway, _kind, outcome, _currency, _exponent, _minor, count in grouped:
        outcomes[outcome] += count
        per_gateway[gateway][outcome] += count
    gateways = [
        {
            "gateway": row.gateway,
            "authority": row.authority,
            "payment_source_id": row.payment_source_id,
            "manual": row.manual_gateway,
            "first_seen_at": row.first_seen_at,
            "decided_at": row.decided_at,
            "overlap_confirmed_at": row.overlap_confirmed_at,
            "locked": row.posted_at is not None,
            "outcomes": dict(sorted(per_gateway[row.gateway].items())),
        }
        for row in session.scalars(
            select(CommerceGateway)
            .where(CommerceGateway.connection_id == connection.id)
            .order_by(CommerceGateway.first_seen_at, CommerceGateway.gateway)
            .limit(100)
        )
    ]
    return {
        "connection_id": connection.id,
        "provider": connection.provider,
        "store": {
            "domain": None if bound else connection.external_account_id,
            "store_id": connection.external_account_id if bound else None,
            "name": connection.account_label,
            "development": connection.account_kind == "development",
            "kind": connection.account_kind,
        },
        "history": {
            "limited": limited,
            "limit_days": limit,
            "reason": "read_all_orders_not_granted" if limited else None,
        },
        "last_read_at": connection.last_successful_sync_at,
        "outcomes": dict(sorted(outcomes.items())),
        "amounts": _amounts([tuple(row[1:]) for row in grouped]),
        "gateways": gateways,
        "active_payment_sources": active_payment_sources(
            session, access.agency_id, access.client_id
        ),
        "deleted_at_source": deleted or 0,
        "webhook": (
            {"secret_set": webhook_secret_set(session, connection.id)}
            if connection.provider in KEY_DELIVERY_PROVIDERS
            else None
        ),
        "gated": profile_of(connection.provider).gated,
    }


# The client's live store connections whose history is limited (A2), for the revenue report.
def history_limits(
    session: Session, registry: dict[str, ConnectorProvider], agency_id: UUID, client_id: UUID
) -> list[dict[str, Any]]:
    limits = []
    for connection in session.scalars(
        select(ConnectorConnection)
        .where(
            ConnectorConnection.agency_id == agency_id,
            ConnectorConnection.client_id == client_id,
            ConnectorConnection.provider.in_(COMMERCE_PROVIDERS),
            ConnectorConnection.status.in_(("active", "reconnect_required")),
        )
        .order_by(ConnectorConnection.created_at, ConnectorConnection.id)
    ):
        provider = registry.get(connection.provider)
        if provider is None or not provider.capability.history_limited(connection.granted_scopes):
            continue
        limits.append(
            {
                "connection_id": connection.id,
                "provider": connection.provider,
                "store": connection.account_label or connection.external_account_id,
                "limit_days": provider.capability.history_limit(
                    "orders", connection.granted_scopes
                ),
                "reason": "read_all_orders_not_granted",
            }
        )
    return limits


__all__ = [
    "CommerceAdmin",
    "CommerceError",
    "active_payment_sources",
    "history_limits",
    "store_authority_present",
    "store_summary",
]
