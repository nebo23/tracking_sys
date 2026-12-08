"""Store erasure at disconnect (specification 021-B1.1, SH-7 as approved under D-118).

When a store connection's teardown finishes (a Connect disconnect, an uninstall, an agency
closure or shop/redact), erase_connection runs in the teardown's transaction, with the
connection locked and still disconnecting:

1. It takes the client's revenue lock, so no intake interleaves.
2. It cancels the open Meta conversion deliveries of the store's sales (sale_reversed), found
   by their deterministic event IDs (D-065), and revokes the client's retained exports, which
   may contain the store's sales.
3. It calls erase_commerce_connection (migration 0035, extended to WooCommerce by 0049), which
   deletes the store's facts, gateways and evidence (the evidence of the connection's own
   intake), the attribution conversions of its sales and their sale associations, every ledger
   row of the client and the reconciliation actions that name the erased evidence, and resets
   the client's projection under a new generation.

after_erasure then lets the ledger catch up from the remaining evidence for a bounded time,
outside the transaction; reads fail closed until the new generation covers every row, and
persisted attribution rebuilds when it sees the new ledger generation. The worker's ledger step
continues a rebuild that needs longer.
"""

import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import Session

from app.advertising.outbox import DESTROYED
from app.commerce.profiles import profile_of
from app.models import ConnectorConnection, ConversionDelivery, RevenueEvidence
from app.services.delivery import event_id_of
from app.services.revenue import lock_revenue

DELIVERY_PROVIDERS = ("synthetic_meta_capi", "meta_capi")
REBUILD_BUDGET = 30.0
logger = logging.getLogger("tracking")


def _cancel_deliveries(session: Session, connection: ConnectorConnection, now: datetime) -> int:
    sales = session.execute(
        select(RevenueEvidence.source_account_id, RevenueEvidence.operation_id).where(
            RevenueEvidence.agency_id == connection.agency_id,
            RevenueEvidence.client_id == connection.client_id,
            RevenueEvidence.intake == profile_of(connection.provider).intake,
            RevenueEvidence.intake_id == connection.id,
            RevenueEvidence.kind == "sale",
        )
    ).all()
    datasets = [
        account
        for account in session.scalars(
            select(ConnectorConnection.external_account_id).where(
                ConnectorConnection.agency_id == connection.agency_id,
                ConnectorConnection.client_id == connection.client_id,
                ConnectorConnection.provider.in_(DELIVERY_PROVIDERS),
            )
        )
        if account
    ]
    events = {
        event_id_of(connection.client_id, dataset, source, operation)
        for source, operation in sales
        for dataset in datasets
    }
    if not events:
        return 0
    result = session.execute(
        update(ConversionDelivery)
        .where(
            ConversionDelivery.agency_id == connection.agency_id,
            ConversionDelivery.client_id == connection.client_id,
            ConversionDelivery.ended_at.is_(None),
            ConversionDelivery.event_id.in_(sorted(events)),
        )
        .values(
            status="cancelled",
            reason="sale_reversed",
            rejection_class=None,
            ended_at=now,
            updated_at=now,
            **DESTROYED,
        )
    )
    return result.rowcount


def erase_connection(
    session: Session, connection: ConnectorConnection, now: datetime
) -> dict[str, object]:
    from app.services.report_exports import revoke_exports

    lock_revenue(session, connection.client_id)
    cancelled = _cancel_deliveries(session, connection, now)
    session.flush()
    result = session.execute(
        text("SELECT public.erase_commerce_connection(:connection)"),
        {"connection": connection.id},
    ).scalar_one()
    revoke_exports(session, connection.agency_id, connection.client_id, "disconnection")
    return {**dict(result), "deliveries_cancelled": cancelled}


def after_erasure(engine: Engine, connection_id: UUID) -> None:
    from app.services import ledger_store

    try:
        with Session(engine) as session:
            row = session.execute(
                select(ConnectorConnection.agency_id, ConnectorConnection.client_id).where(
                    ConnectorConnection.id == connection_id
                )
            ).first()
            if row is None:
                return
            agency_id, client_id = row
            behind = ledger_store.is_behind(session, agency_id, client_id)
        if behind:
            ledger_store.catch_up(engine, agency_id, client_id, budget=REBUILD_BUDGET)
    except Exception:  # noqa: BLE001 - the erasure is committed; the rebuild continues later
        logger.error("commerce_rebuild_failed")


# The worker's ledger step: let the projections of clients with store connections catch up
# after an erasure, at most `limit` clients per pass, each for a bounded time. Returns counts
# by outcome (caught_up, interrupted, not_ready), empty when no client is behind.
def continue_rebuilds(engine: Engine, *, limit: int = 5) -> dict[str, int]:
    from app.models import LedgerProjectionState
    from app.models.connectors import COMMERCE_PROVIDERS
    from app.services import ledger_store

    with Session(engine) as session:
        clients = session.execute(
            select(LedgerProjectionState.agency_id, LedgerProjectionState.client_id)
            .where(
                LedgerProjectionState.status == "ready",
                LedgerProjectionState.client_id.in_(
                    select(ConnectorConnection.client_id).where(
                        ConnectorConnection.provider.in_(COMMERCE_PROVIDERS)
                    )
                ),
            )
            .order_by(LedgerProjectionState.updated_at)
        ).all()
        behind = [
            (agency, client)
            for agency, client in clients
            if ledger_store.is_behind(session, agency, client)
        ][:limit]
    counts: dict[str, int] = {}
    for agency, client in behind:
        try:
            outcome = ledger_store.catch_up(engine, agency, client, budget=REBUILD_BUDGET)
        except Exception:  # noqa: BLE001 - one client's failure does not stop the others
            logger.error("commerce_rebuild_failed")
            outcome = "failed"
        counts[outcome] = counts.get(outcome, 0) + 1
    return counts


__all__ = ["after_erasure", "continue_rebuilds", "erase_connection"]
