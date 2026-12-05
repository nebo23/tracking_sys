"""Reads and assembly of the content funnel report (specification 021-A7, D-122 GP-05).

Every input is read in one REPEATABLE READ snapshot. The funnel by content comes first
(read_funnel_inputs, already limited to lead credit without finance:read). Every other read
starts from its pointers, or from the client's own sources and connections, and never from
another credit query, so a sale that the reader may not see shapes no item, connection or bound
(R016B-02). The release check reads the same inputs again in a fresh snapshot, and any change
refuses the response.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, and_, func, or_, select
from sqlalchemy.orm import Session

from app.connectors.contracts import ConnectorProvider
from app.models import (
    Booking,
    CollectedEvent,
    ConnectorConnection,
    ConnectorRecord,
    IngestionSource,
    IntegrationDelivery,
    IntegrationSource,
    LedgerProjectionState,
    LedgerTransaction,
)
from app.models.integrations import BOOKING_PROVIDERS
from app.reporting.catalog import FAMILIES, family_of
from app.reporting.common import DEPENDENCIES, MAX_SOURCE_ROWS, ReportError
from app.reporting.content_funnel import (
    BASES,
    FORM_KINDS,
    ConnectionState,
    ContentItem,
    FormDeliveries,
    LedgerAmounts,
    connection_view,
    health_block,
    ledger_freshness,
    revenue_block,
    semantic,
    stages_block,
    with_items,
)
from app.reporting.credit import BASIS as CREDIT_BASIS
from app.reporting.credit import AttributionContext, GroupMeta
from app.reporting.digest import Digest
from app.reporting.funnel import VisitInputs, funnel_report
from app.reporting.periods import Period
from app.reporting.social import SocialRecord
from app.services.access import ScopedAccess
from app.services.attribution_reports import (
    REPORTABLE,
    Bounds,
    FunnelInputs,
    funnel_release_digest,
    read_context,
    read_funnel_inputs,
    read_meta,
)
from app.services.reporting import (
    Report,
    ReportQuery,
    _connection_digest,
    _published,
    _record_digest,
    _revision,
    _social_record,
    _stream_digest,
    _stream_rows,
    _stream_states,
    report_snapshot,
)

MAX_POINTERS = MAX_SOURCE_ROWS  # content pointers a report reads records for
MAX_CONNECTIONS = 200  # reportable social connections of one client
SOCIAL_PROVIDERS = tuple(
    sorted(provider for family in FAMILIES.values() for provider in family.providers)
)


@dataclass(frozen=True)
class ContentParts:
    """Everything the report reads besides the funnel, with its digest tokens."""

    items: dict[str, tuple[ContentItem, ...]]  # by content reference
    connections: tuple[ConnectionState, ...]  # every reportable social connection
    named: tuple[UUID, ...]  # the connections that an item names, in order
    amounts: tuple[LedgerAmounts, ...]
    ledger_times: tuple[datetime | None, datetime | None]
    booking_source: bool
    bookings: int
    sources: tuple[tuple[UUID, str], ...]
    forms: tuple[FormDeliveries, ...]
    digest: str


def _connections(
    session: Session,
    registry: Mapping[str, ConnectorProvider],
    access: ScopedAccess,
    now: datetime,
    target: Digest,
) -> tuple[dict[UUID, ConnectorConnection], tuple[ConnectionState, ...]]:
    rows = list(
        session.scalars(
            select(ConnectorConnection)
            .where(
                ConnectorConnection.agency_id == access.agency_id,
                ConnectorConnection.client_id == access.client_id,
                ConnectorConnection.provider.in_(SOCIAL_PROVIDERS),
                ConnectorConnection.status.in_(REPORTABLE),  # read_meta's own filter
            )
            .order_by(ConnectorConnection.created_at, ConnectorConnection.id)
            .limit(MAX_CONNECTIONS + 1)
        )
    )
    if len(rows) > MAX_CONNECTIONS:
        raise ReportError("report_too_large", 422)
    states = []
    for row in rows:
        family = family_of(row.provider)
        assert family is not None
        names = list(family.content_streams)
        if family.publication_stream is not None:
            names.append(family.publication_stream)
        stream_rows = _stream_rows(session, access, row.id, names)
        _connection_digest(target, row, registry.get(row.provider))
        _stream_digest(target, stream_rows)
        states.append(
            ConnectionState(
                connection_id=row.id,
                provider=row.provider,
                family=family,
                status=row.status,
                last_success=row.last_successful_sync_at,
                streams=_stream_states(stream_rows, now),
            )
        )
    return {row.id: row for row in rows}, tuple(states)


def _items(
    session: Session,
    access: ScopedAccess,
    meta: GroupMeta,
    connections: Mapping[UUID, ConnectorConnection],
    target: Digest,
) -> dict[str, tuple[ContentItem, ...]]:
    """One item per connection and content ID that the funnel's pointers name."""
    if sum(len(pointers) for pointers in meta.pointers.values()) > MAX_POINTERS:
        raise ReportError("report_too_large", 422)
    wanted: dict[UUID, set[str]] = {}
    for pointers in meta.pointers.values():
        for pointer in pointers:
            wanted.setdefault(pointer["connection_id"], set()).add(pointer["content_id"])
    found: dict[tuple[UUID, str, str], ConnectorRecord] = {}
    for connection_id in sorted(wanted, key=str):
        connection = connections[connection_id]  # a pointer names only reportable connections
        family = family_of(connection.provider)
        assert family is not None
        names = list(family.content_streams)
        if family.publication_stream is not None:
            names.append(family.publication_stream)
        ids = sorted(wanted[connection_id])
        for start in range(0, len(ids), 1000):
            for row in session.scalars(
                select(ConnectorRecord).where(
                    ConnectorRecord.agency_id == access.agency_id,
                    ConnectorRecord.client_id == access.client_id,
                    ConnectorRecord.connection_id == connection_id,
                    ConnectorRecord.connection_generation == connection.generation,
                    ConnectorRecord.stream.in_(names),
                    ConnectorRecord.provider_object_id.in_(ids[start : start + 1000]),
                )
            ):
                found[connection_id, row.stream, row.provider_object_id] = row
    items: dict[str, tuple[ContentItem, ...]] = {}
    for ref in sorted(meta.pointers):
        keys = sorted(
            {(str(item["connection_id"]), item["content_id"]) for item in meta.pointers[ref]}
        )
        group: list[ContentItem] = []
        for connection_text, content_id in keys:
            connection = connections[UUID(connection_text)]
            group.extend(_content_items(connection, content_id, found))
        for item in group:
            target.add([ref, item.connection_id, item.stream, _record_digest(item.record)])
        items[ref] = tuple(group)
    return items


def _content_items(
    connection: ConnectorConnection,
    content_id: str,
    found: Mapping[tuple[UUID, str, str], ConnectorRecord],
) -> list[ContentItem]:
    family = family_of(connection.provider)
    assert family is not None
    published = None
    if family.publication_stream is not None:
        listing = found.get((connection.id, family.publication_stream, content_id))
        if listing is not None:
            published = _published((listing.attributes or {}).get("published_at"))
    result = []
    for stream in sorted(family.content_streams):
        row = found.get((connection.id, stream, content_id))
        if row is not None:
            moment = published if family.publication_stream is not None else row.observed_at
            record = _social_record(row, moment)
        elif family.publication_stream is not None and len(family.content_streams) == 1:
            # A video listed without its totals record: its values are missing (no_record).
            record = SocialRecord(
                stream=stream,
                object_id=content_id,
                observed_at=None,
                fetched_at=None,
                published_at=published,
                present=False,
            )
        else:
            continue
        result.append(ContentItem(connection.id, connection.provider, family, stream, record))
    return result


def _amounts(
    session: Session, access: ScopedAccess, context: AttributionContext, bounds: Bounds
) -> tuple[LedgerAmounts, ...]:
    """The ledger's sums of the period's sales, on the basis of read_ledger: the sale's date and
    the published generation, with each sale's later adjustments."""
    transaction = LedgerTransaction
    query = (
        select(
            transaction.currency,
            transaction.currency_exponent,
            func.sum(transaction.captured),
            func.sum(transaction.refunded),
            func.sum(transaction.charged_back),
            func.sum(transaction.reversed),
            func.sum(transaction.corrected),
        )
        .where(
            transaction.agency_id == access.agency_id,
            transaction.client_id == access.client_id,
            transaction.generation == context.current["ledger_generation"],
            transaction.sale_effective_at >= bounds.split,
            transaction.sale_effective_at < bounds.high,
        )
        .group_by(transaction.currency, transaction.currency_exponent)
        .order_by(transaction.currency)
    )
    return tuple(
        LedgerAmounts(code, exponent, *(int(value) for value in sums))
        for code, exponent, *sums in session.execute(query)
    )


def _quiet_sources(
    session: Session, access: ScopedAccess, bounds: Bounds
) -> tuple[tuple[UUID, str], ...]:
    """Active ingestion sources created before the period ends with no collected event first
    received in the period."""
    active = list(
        session.execute(
            select(IngestionSource.id, IngestionSource.kind)
            .where(
                IngestionSource.agency_id == access.agency_id,
                IngestionSource.client_id == access.client_id,
                IngestionSource.status == "active",
                IngestionSource.created_at < bounds.high,
            )
            .order_by(IngestionSource.kind, IngestionSource.id)
        )
    )
    if not active:
        return ()
    seen = set(
        session.scalars(
            select(CollectedEvent.source_id)
            .where(
                CollectedEvent.agency_id == access.agency_id,
                CollectedEvent.client_id == access.client_id,
                CollectedEvent.first_received_at >= bounds.split,
                CollectedEvent.first_received_at < bounds.high,
                CollectedEvent.source_id.in_([row.id for row in active]),
            )
            .distinct()
        )
    )
    return tuple((row.id, row.kind) for row in active if row.id not in seen)


def _failed_forms(
    session: Session, access: ScopedAccess, bounds: Bounds
) -> tuple[FormDeliveries, ...]:
    """Form deliveries of the period that did not link: invalid, or applied without a link."""
    delivery, source = IntegrationDelivery, IntegrationSource
    query = (
        select(delivery.source_id, source.kind, delivery.outcome, delivery.reason, func.count())
        .join(
            source,
            (source.id == delivery.source_id)
            & (source.agency_id == delivery.agency_id)
            & (source.client_id == delivery.client_id),
        )
        .where(
            delivery.agency_id == access.agency_id,
            delivery.client_id == access.client_id,
            source.kind.in_(FORM_KINDS),
            delivery.received_at >= bounds.split,
            delivery.received_at < bounds.high,
            or_(
                delivery.outcome == "invalid",
                and_(delivery.outcome == "applied", delivery.reason.is_distinct_from("linked")),
            ),
        )
        .group_by(delivery.source_id, source.kind, delivery.outcome, delivery.reason)
        .order_by(source.kind, delivery.source_id, delivery.outcome, delivery.reason)
    )
    return tuple(
        FormDeliveries(source_id, kind, outcome, reason, int(number))
        for source_id, kind, outcome, reason, number in session.execute(query)
    )


def read_parts(
    session: Session,
    registry: Mapping[str, ConnectorProvider],
    access: ScopedAccess,
    context: AttributionContext,
    meta: GroupMeta,
    bounds: Bounds,
    *,
    finance: bool,
    manage: bool,
    now: datetime,
) -> ContentParts:
    target = Digest("content-funnel-parts")
    target.add(["grants", finance, manage])
    connections, states = _connections(session, registry, access, now, target)
    items = _items(session, access, meta, connections, target)
    named_ids = {item.connection_id for group in items.values() for item in group}
    named = tuple(state.connection_id for state in states if state.connection_id in named_ids)
    amounts: tuple[LedgerAmounts, ...] = ()
    times: tuple[datetime | None, datetime | None] = (None, None)
    if finance:
        if context.current["ledger"] == "available":
            amounts = _amounts(session, access, context, bounds)
        found = session.execute(
            select(LedgerProjectionState.updated_at, LedgerProjectionState.last_received_at).where(
                LedgerProjectionState.agency_id == access.agency_id,
                LedgerProjectionState.client_id == access.client_id,
            )
        ).one_or_none()
        if found is not None:
            times = (found[0], found[1])
        target.add(["ledger", [list(item.__dict__.values()) for item in amounts], list(times)])
    booking_source = (
        session.scalar(
            select(IntegrationSource.id)
            .where(
                IntegrationSource.agency_id == access.agency_id,
                IntegrationSource.client_id == access.client_id,
                IntegrationSource.kind.in_(BOOKING_PROVIDERS),
            )
            .limit(1)
        )
        is not None
    )
    bookings = int(
        session.scalar(
            select(func.count())
            .select_from(Booking)
            .where(
                Booking.agency_id == access.agency_id,
                Booking.client_id == access.client_id,
                Booking.status != "merged",
                Booking.first_received_at >= bounds.split,
                Booking.first_received_at < bounds.high,
            )
        )
        or 0
    )
    target.add(["stages", booking_source, bookings])
    sources: tuple[tuple[UUID, str], ...] = ()
    forms: tuple[FormDeliveries, ...] = ()
    if manage:
        sources = _quiet_sources(session, access, bounds)
        forms = _failed_forms(session, access, bounds)
        target.add(["health", [list(item) for item in sources]])
        target.add(["forms", [list(item.__dict__.values()) for item in forms]])
    return ContentParts(
        items=items,
        connections=states,
        named=named,
        amounts=amounts,
        ledger_times=times,
        booking_source=booking_source,
        bookings=bookings,
        sources=sources,
        forms=forms,
        digest=target.hexdigest(),
    )


def _digest(funnel_digest: str, parts_digest: str) -> str:
    target = Digest("content-funnel-inputs")
    target.add([funnel_digest, parts_digest])
    return target.hexdigest()


def _bounds(period: Period) -> Bounds:
    return Bounds.of(period.bounds("UTC"), None)


def build_content_funnel(
    engine: Engine,
    registry: Mapping[str, ConnectorProvider],
    access: ScopedAccess,
    query: ReportQuery,
    now: datetime,
    base: dict[str, Any],
    period: Period,
    *,
    finance: bool,
    manage: bool,
) -> Report:
    bounds = _bounds(period)
    with report_snapshot(engine) as session:
        funnel: FunnelInputs = read_funnel_inputs(
            session,
            access,
            version_id=query.model_version,
            group_by="content",
            bounds=bounds,
            finance=finance,
        )
        stored = funnel.attribution
        parts = read_parts(
            session,
            registry,
            access,
            stored.context,
            stored.meta,
            bounds,
            finance=finance,
            manage=manage,
            now=now,
        )
    result = funnel_report(
        stored.context,
        "content",
        bounds.labels,
        stored.credit,
        stored.counts,
        stored.recipient_counts,
        VisitInputs(funnel.visits, funnel.totals, funnel.supported),
        stored.ledger_state,
        stored.ledger,
        stored.meta,
        finance,
    )
    version_id = None if stored.context.version is None else UUID(str(stored.context.version["id"]))
    by_id = {state.connection_id: state for state in parts.connections}
    body = {
        **base,
        "day_zone": "UTC",
        "basis": CREDIT_BASIS,
        **{key: value for key, value in result.body.items() if key != "group_by"},
        "bases": dict(BASES),
        "comparison": None,
        "revenue": revenue_block(
            stored.context,
            version_id,
            stored.credit,
            stored.ledger_state,
            stored.ledger,
            parts.amounts,
            finance,
        ),
        "stages": stages_block(parts.booking_source, parts.bookings),
        "freshness": {
            "ledger": ledger_freshness(finance, stored.ledger_state, *parts.ledger_times),
            "connections": [connection_view(by_id[item], now) for item in parts.named],
        },
        "health": health_block(manage, parts.sources, parts.forms, parts.connections, now),
    }
    digest = _digest(stored.digest, parts.digest)
    source = ["content_funnel", list(stored.selected)]
    meaning = semantic(finance, manage, parts.items, parts.connections, now)
    revision = _revision(access, query, source, digest, meaning)
    body["revision"] = revision
    body["dependencies"] = [dict(item) for item in DEPENDENCIES]
    return Report(
        body,
        revision,
        result.total_rows,
        lambda: with_items(result.rows(), parts.items, now),
        digest,
        finance,
        funnel.refs,
        manage,
    )


def content_funnel_release_digest(
    session: Session,
    registry: Mapping[str, ConnectorProvider],
    access: ScopedAccess,
    query: ReportQuery,
    report: Report,
    now: datetime,
) -> str:
    period, _ = query.periods()
    bounds = _bounds(period)
    funnel_digest = funnel_release_digest(
        session,
        access,
        version_id=query.model_version,
        group_by="content",
        bounds=bounds,
        refs=report.refs,
    )
    context = read_context(session, access, query.model_version).context
    named = tuple(ref for ref in report.refs if ref is not None)
    meta = read_meta(session, access, "content", named)
    parts = read_parts(
        session,
        registry,
        access,
        context,
        meta,
        bounds,
        finance=report.finance,
        manage=report.manage,
        now=now,
    )
    return _digest(funnel_digest, parts.digest)
