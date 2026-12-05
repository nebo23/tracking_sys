"""Content funnel and tracking health (specification 021-A7, D-122: GP-05 and WA-11).

The funnel by content of 016-B (D-089 D8) is kept as it is, and three things are added.

- Each content group carries its synchronized items, one per connection and content ID. Each
  item has its publication on the provider's own day and its latest stored lifetime values. The
  values come from the same cell rules as the social report's content cohort rows. Native values
  are never added across items or providers, nor to UTC conversion counts.
- The period's verified net is split between content credit, other credit and any
  reconciliation difference. The split is in minor units, and a difference is never counted as
  unassigned. The ledger's captured, refunded, charged back, reversed and corrected sums are
  given beside it, never as an identity with the net.
- The client's stages and four tracking-health checks. A stage without a source is
  unsupported or unavailable, never 0. The two source-level checks are for Owners and Admins
  only. Click counts are unsupported because a redirect stores nothing (005).

Nothing here reads the database: app.services.content_funnel_reports reads every input in one
snapshot.
"""

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from app.reporting.catalog import Family, view_entries
from app.reporting.common import amount
from app.reporting.credit import (
    NOT_READY,
    AttributionContext,
    CreditRow,
    LedgerTotal,
    check_currencies,
)
from app.reporting.periods import local_date
from app.reporting.social import (
    SocialRecord,
    StreamState,
    content_cell,
    content_definition_since,
    content_provisional,
    stream_freshness,
)

BASES = {
    "visits": "received_date",
    "leads": "conversion_date",
    "sales": "conversion_date",
    "revenue": "conversion_date",
    "social": "latest_lifetime",
    "bookings": "first_received_date",
}
MAX_ITEMS = 100  # items listed per health check; the total counts every one
FORM_KINDS = ("tally", "typeform", "clickfunnels")
UNAVAILABLE = {"state": "permission_unavailable", "reason": None, "total": None, "items": None}


@dataclass(frozen=True)
class ContentItem:
    """One synchronized item of a content reference, on one connection."""

    connection_id: UUID
    provider: str
    family: Family
    stream: str  # the content stream whose values the item shows
    record: SocialRecord  # present=False for a YouTube video listed without its totals record


@dataclass(frozen=True)
class ConnectionState:
    """A reportable Instagram or YouTube connection of the client with its stream states."""

    connection_id: UUID
    provider: str
    family: Family
    status: str
    last_success: datetime | None
    streams: Mapping[str, StreamState]


@dataclass(frozen=True)
class LedgerAmounts:
    """The ledger's sums of the period's sales in one currency."""

    currency: str
    exponent: int
    captured: int
    refunded: int
    charged_back: int
    reversed: int
    corrected: int


@dataclass(frozen=True)
class FormDeliveries:
    """Deliveries of one form source in the period that did not link, per outcome and reason."""

    source_id: UUID
    kind: str
    outcome: str
    reason: str | None
    count: int


def health_streams(family: Family) -> tuple[str, ...]:
    """The streams whose freshness the report shows: the content streams and YouTube's list."""
    names = list(family.content_streams)
    if family.publication_stream is not None:
        names.append(family.publication_stream)
    return tuple(sorted(names))


def item_view(item: ContentItem, now: datetime) -> dict[str, Any]:
    record, family = item.record, item.family
    published = record.published_at
    measures = []
    for entry in view_entries(family, "content"):
        if entry.stream != item.stream:
            continue
        cell = content_cell(family, record, entry, now)
        measures.append(
            {
                "metric": entry.metric,
                "unit": entry.unit,
                "metric_class": entry.metric_class.value,
                "value": cell.value,
                "availability": cell.availability,
                "reason": cell.reason,
                "provisional": cell.provisional,
                "definition_since": content_definition_since(family, record, entry),
                "observed_at": record.observed_at,
                "fetched_at": record.fetched_at,
            }
        )
    return {
        "connection_id": item.connection_id,
        "provider": item.provider,
        "stream": item.stream,
        "content_id": record.object_id,
        "product_type": record.product_type,
        "published_at": published,
        "published_date": None if published is None else local_date(published, family.day_zone),
        "day_zone": family.day_zone,
        "measures": measures,
    }


def _stream_view(family: Family, name: str, state: StreamState | None, now: datetime) -> dict:
    return {
        "stream": name,
        "freshness": stream_freshness(family, state, now),
        "freshness_hours": family.freshness_hours,
        "last_stream_success_at": None if state is None else state.last_success_at,
        "complete_through": None if state is None else state.complete_through,
    }


def connection_view(connection: ConnectionState, now: datetime) -> dict[str, Any]:
    family = connection.family
    return {
        "connection_id": connection.connection_id,
        "provider": connection.provider,
        "status": connection.status,
        "day_zone": family.day_zone,
        "last_successful_sync_at": connection.last_success,
        "streams": [
            _stream_view(family, name, connection.streams.get(name), now)
            for name in health_streams(family)
        ],
    }


def revenue_block(
    context: AttributionContext,
    version_id: UUID | None,
    credit: Sequence[CreditRow],
    ledger_state: str,
    ledger: Sequence[LedgerTotal],
    amounts: Sequence[LedgerAmounts],
    finance: bool,
) -> dict[str, Any]:
    """The period's verified net split between content credit, other credit and the rest."""
    if not finance:
        return {"state": "permission_unavailable", "reason": None, "ledger": None, "items": None}
    if version_id is None or not context.ready():
        return {"state": "not_ready", "reason": NOT_READY, "ledger": ledger_state, "items": None}
    if ledger_state == "unavailable":
        return {
            "state": "unavailable",
            "reason": "ledger_unavailable",
            "ledger": ledger_state,
            "items": None,
        }
    check_currencies([*credit, *ledger, *amounts])
    behind = context.blocked()
    content: dict[tuple[str, int], int] = {}
    other: dict[tuple[str, int], int] = {}
    for row in credit:
        if row.version_id != version_id or row.period != "current" or row.kind != "sale":
            continue
        assert row.currency is not None and row.exponent is not None
        named = row.recipient == "campaign" and row.ref is not None
        target = content if named else other
        key = (row.currency, row.exponent)
        target[key] = target.get(key, 0) + (row.minor or 0)
    booked = {
        (item.currency, item.exponent): item.net_minor
        for item in ledger
        if item.period == "current"
    }
    sums = {(item.currency, item.exponent): item for item in amounts}
    items = []
    for code, exponent in sorted(set(content) | set(other) | set(booked) | set(sums)):
        key = (code, exponent)
        net, mine, theirs = booked.get(key, 0), content.get(key, 0), other.get(key, 0)
        rest = net - mine - theirs
        detail = sums.get(key)
        items.append(
            {
                "currency": code,
                "exponent": exponent,
                **{
                    name: amount(0 if detail is None else getattr(detail, name), exponent)
                    for name in ("captured", "refunded", "charged_back", "reversed", "corrected")
                },
                "ledger_net": amount(net, exponent),
                "content_credit": amount(mine, exponent),
                "unassigned_credit": amount(theirs, exponent),
                "unreconciled": amount(rest, exponent),
                "state": "reconciled" if rest == 0 else "difference",
                "reason": None if rest == 0 else (behind or "unexplained_difference"),
            }
        )
    return {"state": "available", "reason": None, "ledger": ledger_state, "items": items}


def stages_block(booking_source: bool, bookings: int) -> dict[str, Any]:
    return {
        "bookings": {
            "state": "available" if booking_source else "no_source",
            "count": bookings if booking_source else None,
            "by_content": {"state": "unsupported", "reason": "bookings_not_credited"},
        },
        "qualified_leads": {"state": "unavailable", "reason": "qualification_not_available"},
    }


def ledger_freshness(
    finance: bool,
    ledger_state: str,
    updated_at: datetime | None,
    last_received_at: datetime | None,
) -> dict[str, Any]:
    if not finance:
        return {
            "state": "permission_unavailable",
            "ledger": None,
            "updated_at": None,
            "last_received_at": None,
        }
    return {
        "state": "available",
        "ledger": ledger_state,
        "updated_at": updated_at,
        "last_received_at": last_received_at,
    }


def _listed(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {"state": "available", "reason": None, "total": len(items), "items": items[:MAX_ITEMS]}


def health_block(
    manage: bool,
    sources: Iterable[tuple[UUID, str]],
    forms: Iterable[FormDeliveries],
    connections: Iterable[ConnectionState],
    now: datetime,
) -> dict[str, Any]:
    if manage:
        quiet = _listed([{"source_id": item, "kind": kind} for item, kind in sources])
        grouped: dict[tuple[str, str], dict[str, Any]] = {}
        for row in forms:
            entry = grouped.setdefault(
                (row.kind, str(row.source_id)),
                {"source_id": row.source_id, "kind": row.kind, "deliveries": []},
            )
            entry["deliveries"].append(
                {"outcome": row.outcome, "reason": row.reason, "count": row.count}
            )
        failed = _listed([grouped[key] for key in sorted(grouped)])
    else:
        quiet, failed = dict(UNAVAILABLE), dict(UNAVAILABLE)
    stale = []
    for connection in connections:
        view = connection_view(connection, now)
        streams = [
            {
                "stream": item["stream"],
                "freshness": item["freshness"],
                "last_stream_success_at": item["last_stream_success_at"],
            }
            for item in view["streams"]
            if item["freshness"] != "fresh"
        ]
        if streams:
            stale.append(
                {
                    "connection_id": connection.connection_id,
                    "provider": connection.provider,
                    "status": connection.status,
                    "streams": streams,
                }
            )
    return {
        "sources_without_events": quiet,
        "forms_with_failed_deliveries": failed,
        "stale_connections": _listed(stale),
        "links_without_visits": {
            "state": "unsupported",
            "reason": "redirect_clicks_not_stored",
            "total": None,
            "items": None,
        },
    }


def with_items(
    rows: Iterator[dict[str, Any]],
    items: Mapping[str, Sequence[ContentItem]],
    now: datetime,
) -> Iterator[dict[str, Any]]:
    """The funnel's rows by content, each campaign row with its items in place of pointers."""
    for row in rows:
        if row["content_items"] is not None:
            ref = row["group_ref"]
            found = items.get(ref, ()) if ref is not None else ()
            row = {**row, "content_items": [item_view(item, now) for item in found]}
        yield row


def semantic(
    finance: bool,
    manage: bool,
    items: Mapping[str, Sequence[ContentItem]],
    connections: Iterable[ConnectionState],
    now: datetime,
) -> dict[str, Any]:
    """What the clock decides: provisional items and stream freshness, bound into the revision."""
    provisional = sorted(
        f"{item.connection_id}:{item.stream}:{item.record.object_id}"
        for group in items.values()
        for item in group
        if content_provisional(item.family, item.record, now)
    )
    freshness = sorted(
        [str(connection.connection_id), stream["stream"], stream["freshness"]]
        for connection in connections
        for stream in connection_view(connection, now)["streams"]
    )
    return {
        "finance": finance,
        "manage": manage,
        "provisional": provisional,
        "freshness": freshness,
    }
