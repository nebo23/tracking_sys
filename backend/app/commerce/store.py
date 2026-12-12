"""Store pages as commerce facts and ledger evidence (specification 021-B1.1, D-118).

store_page runs inside the runtime's fenced page transaction (app.services.connectors
._store_page), so a page's facts, its evidence and the checkpoint cursor commit together and a
failed or superseded page leaves nothing behind. It takes the client's revenue lock (the
receipt clock of every evidence row of the page) and then the store's gateway rows, in that
order, after the runtime's agency, client and connection locks.

For each transaction, in processed order, the fact is stored (allow-listed fields only, SH-4),
its gateway gets an authority row the first time it is seen (unassigned), and
app.commerce.mapping decides its outcome. A posting decision appends one 007-A evidence record:
the transaction ID is both delivery and operation ID under the source account of the
connection's store profile (app.commerce.profiles: shopify:<shop ID>, or woocommerce:<address>
since 021-B1.2) and with its intake, so a re-read is an exact redelivery and is stored once; the
first posting of a gateway locks its authority (GP-04). Before the page itself, facts that a
later choice can change are decided again, oldest first, at most HELD_BATCH per page: those held
by a gateway that has since been decided, those another source covered for a gateway the store
now records, and refunds that wait for a parent that can still change. A refund whose parent can
never post (an authorization, a failed or unsupported transaction) is not selected again, so it
cannot crowd the batch (merge review R021B11-01 and R021B11-02).

Receipts are applied inline while the work stays small, as for a CSV commit; otherwise the
projection catches up after the page (after_page) and ledger reads fail closed meanwhile.

021-B1.2 (fact sheet section 4): a store may delete what Connect already read. A deletion
record (a trashed WooCommerce order) marks every fact of its order source_deleted_at, and a
sale that names its order's current refunds marks a stored refund of that order that is no
longer named. The ledger is unchanged; a marked fact is no longer selected for release, and a
fact read again (a restored order) is unmarked.

021-B2.1 (fact sheet sections 4 and 7, D-141 (4)) and 021-B2.2 (D-145): a gated store (Salla,
Zid) posts nothing. Its facts
are stored with the outcome of app.commerce.mapping.gated, it gets no gateway authority rows,
nothing of it is held or released, and _Page refuses to append its evidence. A backfill page
carries the creation-time span of its orders: a stored sale created strictly inside that span
that the page does not list was deleted at the source and is marked. Every page must name the
connection's own store, and its store type refreshes the connection's kind.
"""

import logging
from collections.abc import Iterable
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Engine, and_, exists, false, func, or_, select, update
from sqlalchemy.orm import Session, aliased

from app.advertising.currencies import currency as allowed_currency
from app.advertising.currencies import decimal_text
from app.commerce.mapping import (
    FOLLOWED,
    POSTED,
    SALE_KINDS,
    Decision,
    Fact,
    InvalidFact,
    Parent,
    decide,
    fact_of,
    gated,
    money_of,
)
from app.commerce.profiles import SHOPIFY, Profile, profile_of
from app.commerce.shopify_api import instant
from app.connectors.contracts import ProviderPage
from app.ledger import Evidence
from app.models import CommerceGateway, CommerceTransaction, ConnectorConnection, RevenueEvidence
from app.services.declarations import INLINE_RECEIPT_WORK
from app.services.revenue import append_evidence, content_digest, lock_revenue

HELD_BATCH = 500
# Parent outcomes after which a refund that waited for its parent may decide differently.
RESOLVING = POSTED | FOLLOWED | {"pending"}
logger = logging.getLogger("tracking")


def source_account(shop_id: str, profile: Profile = SHOPIFY) -> str:
    return profile.source_account(shop_id)


def _parent(row: CommerceTransaction | None) -> Parent | None:
    if row is None:
        return None
    declared = row.outcome == "declared"
    return Parent(row.kind, row.outcome, "manual_declaration" if declared else "confirmed_capture")


def _fact_of_row(row: CommerceTransaction, shop_id: str) -> Fact:
    amount = (
        decimal_text(row.amount_minor, row.currency_exponent)
        if row.amount_minor is not None and row.currency_exponent is not None
        else None
    )
    return Fact(
        ref=row.transaction_ref,
        shop_id=shop_id,
        order_ref=row.order_ref,
        order_updated_at=row.order_updated_at,
        order_test=False,
        kind=row.kind,
        status=row.status,
        test=row.test,
        gateway=row.gateway,
        manual=row.manual_gateway,
        amount=amount,
        currency=row.currency,
        parent_ref=row.parent_ref,
        processed_at=row.processed_at,
        truncated=row.outcome == "transactions_truncated",
    )


class _Page:
    def __init__(
        self, session: Session, connection: ConnectorConnection, received: datetime, size: int
    ) -> None:
        self.session, self.connection, self.received = session, connection, received
        self.profile = profile_of(connection.provider)
        history = session.scalar(
            select(func.count())
            .select_from(RevenueEvidence)
            .where(RevenueEvidence.client_id == connection.client_id)
        )
        self.history = history or 0
        # Inline projection while rows x (history + rows) stays small (007-B, as for a CSV
        # commit); a client's very first evidence is always projected, so its projection exists.
        self.inline = size * (self.history + size) <= INLINE_RECEIPT_WORK
        self.appended = 0

    def _project(self) -> bool:
        return self.inline or (self.history == 0 and self.appended == 0)

    def _evidence(self, fact: Fact, decision: Decision) -> Evidence:
        assert decision.money is not None and decision.operation is not None
        assert decision.classification is not None
        return Evidence(
            delivery_id=fact.ref,
            agency_id=self.connection.agency_id,
            client_id=self.connection.client_id,
            source_account_id=self.profile.source_account(fact.shop_id),
            operation_id=fact.ref,
            kind=decision.operation,
            classification=decision.classification,
            amount=decision.money,
            effective_at=fact.processed_at,
            received_at=self.received,
            parent_operation_id=decision.parent_operation,
            reason=decision.reason,
            source_reference=fact.order_ref,
        )

    def _append(self, fact: Fact, decision: Decision) -> UUID:
        # 021-B2.1 (D-141 (4)): the gate holds at the one place evidence is written.
        if self.profile.gated:
            raise RuntimeError("A gated store posts nothing.")
        item = self._evidence(fact, decision)
        append_evidence(
            self.session, item, self.profile.intake, self.connection.id, project=self._project()
        )
        self.appended += 1
        found = self.session.scalar(
            select(RevenueEvidence.id).where(
                RevenueEvidence.client_id == item.client_id,
                RevenueEvidence.source_account_id == item.source_account_id,
                RevenueEvidence.delivery_id == item.delivery_id,
                RevenueEvidence.content_digest == content_digest(item),
            )
        )
        assert found is not None
        return found

    # Apply a decision to a stored fact. A fact that has posted keeps its outcome and first
    # evidence row; its re-read is appended again, which stores nothing for the same content and
    # lets the ledger report a changed one (delivery_id_reused).
    def apply(
        self,
        row: CommerceTransaction,
        fact: Fact,
        decision: Decision,
        gateway: CommerceGateway,
        now: datetime,
    ) -> None:
        if row.outcome in POSTED and row.evidence_id is not None:
            if decision.outcome in POSTED:
                self._append(fact, decision)
            return
        if decision.outcome in POSTED:
            row.evidence_id = self._append(fact, decision)
            row.outcome = decision.outcome
            if gateway.posted_at is None and gateway.authority == "store":
                gateway.posted_at = now
                gateway.updated_at = now
            return
        row.outcome, row.evidence_id = decision.outcome, None


def _stored_money(fact: Fact) -> tuple[str | None, int | None, int | None]:
    money = money_of(fact)
    if isinstance(money, str):
        unit = allowed_currency(fact.currency)
        code = fact.currency if isinstance(fact.currency, str) and len(fact.currency) == 3 else None
        code = code if code is not None and code.isascii() and code.isupper() else None
        return code, unit.exponent if unit is not None else None, None
    return money.currency.code, money.currency.exponent, money.minor


def _upsert(
    session: Session,
    connection: ConnectorConnection,
    fact: Fact,
    row: CommerceTransaction | None,
    now: datetime,
) -> CommerceTransaction:
    currency, exponent, minor = _stored_money(fact)
    values = {
        "order_ref": fact.order_ref,
        "kind": fact.kind,
        "status": fact.status,
        "gateway": fact.gateway,
        "manual_gateway": fact.manual,
        "test": fact.test or fact.order_test,
        "currency": currency,
        "currency_exponent": exponent,
        "amount_minor": minor,
        "parent_ref": fact.parent_ref,
        "processed_at": fact.processed_at,
        "order_updated_at": fact.order_updated_at,
        "last_read_at": now,
        # 021-B1.2: a fact read again is no longer deleted at the source (a restored order).
        "source_deleted_at": None,
        "source_status": fact.source_status,
    }
    if row is None:
        row = CommerceTransaction(
            id=uuid4(),
            agency_id=connection.agency_id,
            client_id=connection.client_id,
            connection_id=connection.id,
            transaction_ref=fact.ref,
            outcome="pending",
            first_seen_at=now,
            **values,
        )
        session.add(row)
    else:
        for name, value in values.items():
            setattr(row, name, value)
    return row


def _gateways(
    session: Session, connection: ConnectorConnection, facts: Iterable[Fact], now: datetime
) -> dict[str, CommerceGateway]:
    seen: dict[str, bool] = {}
    for fact in facts:
        seen[fact.gateway] = seen.get(fact.gateway, False) or fact.manual
    rows = {
        row.gateway: row
        for row in session.scalars(
            select(CommerceGateway)
            .where(CommerceGateway.connection_id == connection.id)
            .order_by(CommerceGateway.gateway)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    for name, manual in sorted(seen.items()):
        row = rows.get(name)
        if row is None:
            row = CommerceGateway(
                id=uuid4(),
                agency_id=connection.agency_id,
                client_id=connection.client_id,
                connection_id=connection.id,
                gateway=name,
                authority="unassigned",
                manual_gateway=manual,
                first_seen_at=now,
                updated_at=now,
            )
            session.add(row)
            rows[name] = row
        elif manual and not row.manual_gateway:
            row.manual_gateway, row.updated_at = True, now
    session.flush()
    return rows


# The facts of decided gateways that their choice can still change, oldest first, at most
# HELD_BATCH: held facts, facts another source covered for a gateway the store now records,
# and refunds whose parent is not stored yet or can still post.
def _held(
    session: Session, connection: ConnectorConnection, gateways: dict[str, CommerceGateway]
) -> list[CommerceTransaction]:
    decided = [name for name, row in gateways.items() if row.authority != "unassigned"]
    if not decided:
        return []
    recorded = [name for name, row in gateways.items() if row.authority == "store"]
    fact = CommerceTransaction
    parent = aliased(CommerceTransaction)
    same_parent = and_(
        parent.connection_id == fact.connection_id, parent.transaction_ref == fact.parent_ref
    )
    waiting = and_(
        fact.outcome == "parent_unresolved",
        fact.parent_ref.is_not(None),
        or_(
            ~exists().where(same_parent),
            exists().where(same_parent, parent.kind.in_(SALE_KINDS), parent.outcome.in_(RESOLVING)),
        ),
    )
    covered = (
        and_(fact.outcome == "covered_elsewhere", fact.gateway.in_(recorded))
        if recorded
        else false()
    )
    return list(
        session.scalars(
            select(fact)
            .where(
                fact.connection_id == connection.id,
                fact.gateway.in_(decided),
                fact.source_deleted_at.is_(None),
                or_(fact.outcome == "held_authority", waiting, covered),
            )
            .order_by(fact.processed_at, fact.transaction_ref)
            .limit(HELD_BATCH)
        )
    )


def _release_held(
    page: _Page,
    gateways: dict[str, CommerceGateway],
    stored: dict[str, CommerceTransaction],
    shop_id: str,
    rows: list[CommerceTransaction],
    now: datetime,
) -> None:
    parents = {row.parent_ref for row in rows if row.parent_ref} - set(stored)
    if parents:
        for row in page.session.scalars(
            select(CommerceTransaction).where(
                CommerceTransaction.connection_id == page.connection.id,
                CommerceTransaction.transaction_ref.in_(parents),
            )
        ):
            stored[row.transaction_ref] = row
    for row in rows:
        stored[row.transaction_ref] = row
        fact = _fact_of_row(row, shop_id)
        parent = _parent(stored.get(row.parent_ref)) if row.parent_ref else None
        decision = decide(fact, gateways[row.gateway].authority, parent)
        page.apply(row, fact, decision, gateways[row.gateway], now)


# 021-B1.2: mark the facts the store deleted after Connect read them: every fact of a deleted
# order, and each stored refund of an order whose sale no longer names it.
def _mark_deleted(
    session: Session,
    connection: ConnectorConnection,
    orders: set[str],
    refunds: dict[str, set[str]],
    now: datetime,
) -> None:
    fact = CommerceTransaction
    live = and_(fact.connection_id == connection.id, fact.source_deleted_at.is_(None))
    if orders:
        session.execute(
            update(fact)
            .where(live, fact.order_ref.in_(sorted(orders)))
            .values(source_deleted_at=now)
            .execution_options(synchronize_session=False)
        )
    for order, named in sorted(refunds.items()):
        query = update(fact).where(live, fact.kind == "refund", fact.order_ref == order)
        if named:
            query = query.where(fact.transaction_ref.not_in(sorted(named)))
        session.execute(
            query.values(source_deleted_at=now).execution_options(synchronize_session=False)
        )


def _deletions(
    records: Iterable[object], profile: Profile
) -> tuple[set[str], dict[str, set[str]], set[str]]:
    orders: set[str] = set()
    refunds: dict[str, set[str]] = {}
    stores: set[str] = set()
    for record in records:
        attributes = getattr(record, "attributes", {})
        named = attributes.get("refunds")
        if attributes.get("deleted") is True:
            ref = attributes.get("order")
            if isinstance(ref, str) and profile.reference.fullmatch(ref):
                orders.add(ref)
                stores.add(attributes.get("store"))
        elif attributes.get("kind") == "sale" and isinstance(named, str):
            ref = attributes.get("order")
            parts = {part for part in named.split(",") if part}
            if (
                isinstance(ref, str)
                and profile.reference.fullmatch(ref)
                and all(profile.reference.fullmatch(part) for part in parts)
            ):
                refunds[ref] = parts
    return orders, refunds, stores


# 021-B2.1: the creation-time spans of a backfill page ((from, to) of its oldest and newest
# orders) and the stores they name. A span with an invalid bound is ignored, never widened.
def _spans(
    records: Iterable[object], profile: Profile
) -> tuple[list[tuple[datetime, datetime]], set[str]]:
    spans: list[tuple[datetime, datetime]] = []
    stores: set[str] = set()
    for record in records:
        attributes = getattr(record, "attributes", {})
        if attributes.get("span") is not True:
            continue
        start, end = instant(attributes.get("from")), instant(attributes.get("to"))
        if start is not None and end is not None and start < end:
            spans.append((start, end))
            stores.add(attributes.get("store_id"))
    return spans, stores


# Mark the stored sales created strictly inside a span that the page does not list (section 4
# of the B2.1 fact sheet). A gated store's sale carries its order's creation time as its
# processed time.
def _mark_spans(
    session: Session,
    connection: ConnectorConnection,
    spans: list[tuple[datetime, datetime]],
    listed: set[str],
    now: datetime,
) -> None:
    fact = CommerceTransaction
    for start, end in spans:
        query = update(fact).where(
            fact.connection_id == connection.id,
            fact.source_deleted_at.is_(None),
            fact.kind == "sale",
            fact.processed_at > start,
            fact.processed_at < end,
        )
        if listed:
            query = query.where(fact.transaction_ref.not_in(sorted(listed)))
        session.execute(
            query.values(source_deleted_at=now).execution_options(synchronize_session=False)
        )


def _refresh_kind(connection: ConnectorConnection, profile: Profile, page: ProviderPage) -> None:
    name = profile.kind_attribute
    if name is None or name not in page.account_attributes:
        return
    kind = page.account_attributes[name]
    valid = isinstance(kind, str) and 1 <= len(kind) <= 32 and kind.isascii() and kind.islower()
    connection.account_kind = kind if valid else None


def store_page(
    session: Session,
    connection: ConnectorConnection,
    run_id: UUID,
    page: ProviderPage,
    now: datetime,
) -> None:
    profile = profile_of(connection.provider)
    deleted, named_refunds, deleting = _deletions(page.records, profile)
    spans, spanning = _spans(page.records, profile)
    facts = []
    for record in page.records:
        if record.attributes.get("deleted") is True or record.attributes.get("span") is True:
            continue
        try:
            facts.append(
                fact_of(record.provider_object_id, record.observed_at, record.attributes, profile)
            )
        except InvalidFact:
            logger.warning("commerce_fact_invalid")
    facts.sort(key=lambda item: (item.processed_at, item.ref))
    shops = {fact.shop_id for fact in facts}
    if len(shops) > 1:
        raise ValueError("A store page carries one store.")
    received = lock_revenue(session, connection.client_id)
    # 021-B2.1: no authority is asked for while nothing can post.
    gateways = {} if profile.gated else _gateways(session, connection, facts, now)
    refs = {fact.ref for fact in facts} | {fact.parent_ref for fact in facts if fact.parent_ref}
    stored = (
        {
            row.transaction_ref: row
            for row in session.scalars(
                select(CommerceTransaction).where(
                    CommerceTransaction.connection_id == connection.id,
                    CommerceTransaction.transaction_ref.in_(refs),
                )
            )
        }
        if refs
        else {}
    )
    known = page.account_attributes.get(profile.account_attribute)
    shop_id = known if profile.valid_key(known) else None
    named = shops | deleting | spanning
    if named and named != {shop_id}:
        raise ValueError("A store page carries its own store.")
    # 021-B2.1: a store whose key is the connection's account reads only that store.
    if profile.bound_account and shop_id is not None and shop_id != connection.external_account_id:
        raise ValueError("A store page carries the connection's store.")
    _refresh_kind(connection, profile, page)
    if profile.gated:
        for fact in facts:
            row = _upsert(session, connection, fact, stored.get(fact.ref), now)
            # A page that lists one order twice updates one row (R054-01).
            stored[fact.ref] = row
            row.outcome, row.evidence_id = gated(fact).outcome, None
    else:
        # The page appends its own facts and the held facts it releases: both count toward
        # the inline projection bound, so a large release is projected after the page, outside
        # the client's revenue lock (D-076, R0607-11).
        held = _held(session, connection, gateways) if shop_id is not None else []
        writer = _Page(session, connection, received, len(facts) + len(held))
        if shop_id is not None and held:
            _release_held(writer, gateways, stored, shop_id, held, now)
        for fact in facts:
            row = _upsert(session, connection, fact, stored.get(fact.ref), now)
            session.flush()
            stored[fact.ref] = row
            parent = _parent(stored.get(fact.parent_ref)) if fact.parent_ref else None
            decision = decide(fact, gateways[fact.gateway].authority, parent)
            writer.apply(row, fact, decision, gateways[fact.gateway], now)
    session.flush()
    if shop_id is not None and (deleted or named_refunds):
        _mark_deleted(session, connection, deleted, named_refunds, now)
        session.flush()
    if shop_id is not None and spans:
        _mark_spans(session, connection, spans, {fact.ref for fact in facts}, now)
        session.flush()


# After a stored page, outside the page transaction: apply deferred receipts for a short
# while; reads fail closed until the projection has caught up, which the next page, the next
# intake or the worker's catch-up step continues. A failure is logged by name only.
def after_page(engine: Engine, agency_id: UUID, client_id: UUID) -> None:
    from app.services import ledger_store

    try:
        with Session(engine) as session:
            behind = ledger_store.is_behind(session, agency_id, client_id)
        if behind:
            ledger_store.catch_up(engine, agency_id, client_id, budget=10.0)
    except Exception:  # noqa: BLE001 - the page is stored; the catch-up continues later
        logger.error("commerce_catch_up_failed")


__all__ = ["after_page", "source_account", "store_page"]
