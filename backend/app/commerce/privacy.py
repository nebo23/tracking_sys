"""Shopify notifications beyond read triggers (specification 021-B1.1, D-118).

After the adapter verified a delivery's HMAC over the raw body, receive() records it once by a
digest of its webhook ID (connector_webhook_deliveries, 009-D) and applies its topic:

- orders/create, orders/updated, order_transactions/create, refunds/create: one coalesced
  read of each active connection of the store (app.services.connector_webhooks).
- app/uninstalled: every live connection of the store starts disconnecting (deauthorized); the
  teardown finds the tokens unusable and erases the store (SH-7).
- shop/redact: a connection of the store that is still live starts disconnecting
  (deletion_requested); otherwise the erasure has already happened.
- customers/redact: the sale associations of the listed orders' sales are unlinked and the
  person pointers of their attribution conversions scrubbed; the facts and evidence, which
  hold no customer field, stay.
- customers/data_request: a receipt keeps the listed order IDs until the platform operator
  completes it (app.commerce_requests).
- any other topic: accepted, nothing.

Every compliance notification leaves one receipt in commerce_privacy_requests, without a
customer field. The answer never reveals whether a store or connection matched.
"""

import hashlib
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Engine, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.commerce.shopify_api import COMPLIANCE, TOPIC_TRIGGERS, TOPIC_UNINSTALLED
from app.config import Settings
from app.connectors.contracts import WebhookDelivery
from app.models import (
    AttributionConversion,
    CommercePrivacyRequest,
    ConnectorConnection,
    ConnectorWebhookDelivery,
    RevenueEvidence,
    RevenueIdentityBinding,
)
from app.services.connector_webhooks import event_digest, receive_delivery

LIVE = ("active", "reconnect_required")


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _record(session: Session, provider: str, delivery: WebhookDelivery, now: datetime) -> bool:
    created = session.execute(
        insert(ConnectorWebhookDelivery)
        .values(
            id=uuid4(),
            provider=provider,
            event_digest=event_digest(delivery.event_id),
            received_at=now,
        )
        .on_conflict_do_nothing(constraint="uq_connector_webhook_deliveries_event")
        .returning(ConnectorWebhookDelivery.id)
    ).first()
    return created is not None


def _live(session: Session, provider: str, shop: str) -> list[ConnectorConnection]:
    return list(
        session.scalars(
            select(ConnectorConnection)
            .where(
                ConnectorConnection.provider == provider,
                ConnectorConnection.external_account_id == shop,
                ConnectorConnection.status.in_(LIVE),
            )
            .order_by(ConnectorConnection.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )


def _held(session: Session, provider: str, shop: str) -> ConnectorConnection | None:
    return session.scalar(
        select(ConnectorConnection)
        .where(
            ConnectorConnection.provider == provider,
            ConnectorConnection.external_account_id == shop,
            ConnectorConnection.status != "disconnected",
        )
        .order_by(ConnectorConnection.created_at.desc())
        .limit(1)
    )


def _redact_customer(
    session: Session, connection: ConnectorConnection, orders: tuple[str, ...], now: datetime
) -> int:
    from app.services.attribution_scrub import bump, scrub_conversions

    sales = session.execute(
        select(RevenueEvidence.source_account_id, RevenueEvidence.operation_id).where(
            RevenueEvidence.agency_id == connection.agency_id,
            RevenueEvidence.client_id == connection.client_id,
            RevenueEvidence.intake == "shopify",
            RevenueEvidence.intake_id == connection.id,
            RevenueEvidence.kind == "sale",
            RevenueEvidence.source_reference.in_(orders),
        )
    ).all()
    if not sales:
        return 0
    changed = 0
    for source, operation in sorted(set(sales)):
        changed += session.execute(
            update(RevenueIdentityBinding)
            .where(
                RevenueIdentityBinding.client_id == connection.client_id,
                RevenueIdentityBinding.source_account_id == source,
                RevenueIdentityBinding.sale_operation_id == operation,
            )
            .values(
                state="unlinked",
                reason="erased",
                closed_at=func.coalesce(RevenueIdentityBinding.closed_at, now),
                request_id=None,
                request_fingerprint=None,
                assertion_ref=None,
                collection_subject_id=None,
                owner_subject_id=None,
                key_ids=[],
            )
            .execution_options(synchronize_session=False)
        ).rowcount
        conversions = list(
            session.scalars(
                select(AttributionConversion.id).where(
                    AttributionConversion.client_id == connection.client_id,
                    AttributionConversion.kind == "sale",
                    AttributionConversion.source_account_id == source,
                    AttributionConversion.sale_operation_id == operation,
                )
            )
        )
        if conversions:
            changed += scrub_conversions(session, connection.client_id, conversions, now)
    if changed:
        bump(session, connection.agency_id, connection.client_id)
    return changed


def receive(
    engine: Engine,
    settings: Settings,
    provider: str,
    delivery: WebhookDelivery,
    now: datetime,
    streams: tuple[str, ...],
) -> str:
    from app.services.connectors import start_disconnect

    if delivery.topic in TOPIC_TRIGGERS:
        return receive_delivery(engine, provider, delivery, now, streams)
    shop = delivery.external_account_id
    with Session(engine) as session, session.begin():
        if not _record(session, provider, delivery, now):
            return "duplicate"
        if delivery.topic == TOPIC_UNINSTALLED:
            for connection in _live(session, provider, shop):
                start_disconnect(session, settings, connection, "deauthorized", now)
            return "accepted"
        topic = COMPLIANCE.get(delivery.topic or "")
        if topic is None:
            return "accepted"
        connection = _held(session, provider, shop)
        outcome, refs, completed = "no_data", [], now
        if topic == "shop_redact":
            targets = _live(session, provider, shop)
            for target in targets:
                start_disconnect(session, settings, target, "deletion_requested", now)
            outcome = "applied" if targets else "no_data"
        elif topic == "customers_redact" and connection is not None:
            changed = _redact_customer(session, connection, delivery.orders, now)
            outcome = "applied" if changed else "no_data"
        elif topic == "customers_data_request" and connection is not None:
            outcome, refs, completed = "pending", list(delivery.orders), None
        session.execute(
            insert(CommercePrivacyRequest)
            .values(
                id=uuid4(),
                provider=provider,
                topic=topic,
                agency_id=connection.agency_id if connection is not None else None,
                client_id=connection.client_id if connection is not None else None,
                connection_id=connection.id if connection is not None else None,
                reference_digest=_digest(delivery.reference or delivery.event_id),
                orders_count=len(delivery.orders),
                order_refs=refs,
                outcome=outcome,
                received_at=now,
                completed_at=completed,
            )
            .on_conflict_do_nothing(constraint="uq_commerce_privacy_requests_ref")
        )
    return "accepted"


__all__ = ["receive"]
