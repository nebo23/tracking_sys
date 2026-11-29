"""Operator command for store compliance requests (specification 021-B1.1, D-118).

Usage (platform operator, from backend/ with the project virtual environment):

    python -m app.commerce_requests list [--outcome pending|completed|applied|no_data|all]
    python -m app.commerce_requests show --request <uuid>
    python -m app.commerce_requests complete --request <uuid> --confirm

Shopify's customers/data_request asks the app to give the store owner the data it holds about
one customer's orders within 30 days. Connect holds no customer field: `show` prints, for each
listed order still held, the transaction facts Connect keeps (kind, status, gateway, amount and
currency, times and outcome), which the operator sends to the store owner; `complete` records
the answer and clears the order list. Only IDs and counts are printed for `list`.
"""

import argparse
import json
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.advertising.currencies import decimal_text
from app.config import Settings
from app.database import create_database_engine
from app.logging_config import configure_logging
from app.models import CommercePrivacyRequest, CommerceTransaction
from app.security import now_utc

OUTCOMES = ("pending", "completed", "applied", "no_data", "all")


def _summary(row: CommercePrivacyRequest) -> dict[str, object]:
    return {
        "request": str(row.id),
        "provider": row.provider,
        "topic": row.topic,
        "agency_id": str(row.agency_id) if row.agency_id else None,
        "client_id": str(row.client_id) if row.client_id else None,
        "connection_id": str(row.connection_id) if row.connection_id else None,
        "orders": row.orders_count,
        "outcome": row.outcome,
        "received_at": row.received_at.isoformat(),
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
    }


def run(
    engine: Engine, command: str, *, request: UUID | None = None, outcome: str = "pending"
) -> tuple[int, object]:
    with Session(engine) as session, session.begin():
        if command == "list":
            query = select(CommercePrivacyRequest).order_by(
                CommercePrivacyRequest.received_at, CommercePrivacyRequest.id
            )
            if outcome != "all":
                query = query.where(CommercePrivacyRequest.outcome == outcome)
            return 0, [_summary(row) for row in session.scalars(query.limit(500))]
        row = session.scalar(
            select(CommercePrivacyRequest)
            .where(CommercePrivacyRequest.id == request)
            .with_for_update()
        )
        if row is None:
            return 1, {"error": "request_not_found"}
        if command == "show":
            facts = []
            if row.connection_id is not None and row.order_refs:
                facts = [
                    {
                        "order": item.order_ref,
                        "transaction": item.transaction_ref,
                        "kind": item.kind,
                        "status": item.status,
                        "gateway": item.gateway,
                        "amount": decimal_text(item.amount_minor, item.currency_exponent)
                        if item.amount_minor is not None and item.currency_exponent is not None
                        else None,
                        "currency": item.currency,
                        "processed_at": item.processed_at.isoformat(),
                        "outcome": item.outcome,
                    }
                    for item in session.scalars(
                        select(CommerceTransaction)
                        .where(
                            CommerceTransaction.connection_id == row.connection_id,
                            CommerceTransaction.order_ref.in_(row.order_refs),
                        )
                        .order_by(CommerceTransaction.order_ref, CommerceTransaction.processed_at)
                    )
                ]
            return 0, {**_summary(row), "facts": facts}
        if row.outcome != "pending":
            return 1, {"error": "request_not_pending"}
        row.outcome, row.order_refs, row.completed_at = "completed", [], now_utc()
        return 0, _summary(row)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.commerce_requests",
        description="List, show and complete store compliance requests (platform operator).",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="List requests (pending by default).")
    listing.add_argument("--outcome", choices=OUTCOMES, default="pending")
    show = commands.add_parser("show", help="Show the facts held for a data request's orders.")
    show.add_argument("--request", required=True, type=UUID)
    complete = commands.add_parser("complete", help="Record a data request as answered.")
    complete.add_argument("--request", required=True, type=UUID)
    complete.add_argument("--confirm", action="store_true", help="Required to act.")
    args = parser.parse_args(argv)
    if args.command == "complete" and not args.confirm:
        parser.error("--confirm is required to complete a request.")
    configure_logging()
    engine = create_database_engine(Settings())
    try:
        code, result = run(
            engine,
            args.command,
            request=getattr(args, "request", None),
            outcome=getattr(args, "outcome", "pending"),
        )
    finally:
        engine.dispose()
    print(json.dumps(result))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
