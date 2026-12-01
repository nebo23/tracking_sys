"""Instagram public profiles read through Business Discovery (specification 021-IG-P, D-122).

An Owner or Admin adds a public Instagram Business or Creator account to a client by its
username (IP-3), at most 10 per client and 50 per agency (IP-5). The agency's reader, its active
instagram_public connection (IP-2), reads each profile once a day in a bounded worker step, and
an Owner or Admin may ask for one more read of a profile per hour. The reader of a profile is the
active reader connected on the profile's own client, or otherwise the agency's earliest connected
active reader; a reader is never named to a client that does not hold it.

A read stores the day's account counts and, for the 25 most recent posts, each post and its
day's counts, every count with its state (observed, hidden or not_returned): a missing count is
never zero. An account that Meta does not return becomes unavailable and keeps its earlier
observations until they expire; an account ID that changes behind a username clears the
observations of the earlier account. A rate limit, or app usage of 80 percent, defers the
reads of that reader provider in this pass (the limit is the Meta app's); an expired or
refused reader token makes the reader require reconnection, and its profiles wait until it
is reconnected or another reader of the agency serves them.

Public data is kept apart from the insights of authorized connections and is never joined to
people, consent, events, the ledger or attribution. Removing a profile deletes all its rows at
once (IP-4); the lifecycle job deletes observations 395 days after their day. Nothing here logs a
username, token or answer.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal, cast
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.config import Settings
from app.connectors.contracts import ConnectorProvider, ErrorKind, ProviderError
from app.connectors.instagram_public import USERNAME, Count, Discovery, ProfileReader
from app.models import (
    Agency,
    ClientWorkspace,
    ConnectorConnection,
    PublicMedia,
    PublicMediaObservation,
    PublicProfile,
    PublicProfileObservation,
)
from app.privacy.token_secrets import LocalKeyring
from app.security import now_utc
from app.services.access import ScopedAccess
from app.services.connectors import (
    _live_secrets,
    _locked_connection,
    _mark_reconnect_required,
    _open,
    can_manage,
    require_keys,
)
from app.services.tenancy import AccessDenied, TenancyService

CLIENT_LIMIT = 10
AGENCY_LIMIT = 50
DAILY = timedelta(days=1)
MANUAL_INTERVAL = timedelta(hours=1)
# A worker that claims a profile and stops before storing its read retries it after this lease.
CLAIM_LEASE = timedelta(minutes=10)
# A profile whose reader is missing, needs reconnecting or failed is tried again after this.
RETRY = timedelta(hours=1)
THROTTLE_WAIT = 900
READ_BATCH = 20
RANGE_DAYS = 90
RECENT_MEDIA = 25

ReaderState = Literal["connected", "missing", "reconnect_required"]


class PublicProfileError(Exception):
    """A refusal with a fixed public code and HTTP status; retry_after for a manual read."""

    def __init__(self, code: str, status: int, retry_after: int | None = None) -> None:
        self.code, self.status, self.retry_after = code, status, retry_after
        super().__init__(code)


@dataclass(frozen=True)
class Reader:
    state: ReaderState
    connection: ConnectorConnection | None = None


@dataclass(frozen=True)
class Claimed:
    profile_id: UUID
    agency_id: UUID
    client_id: UUID
    username: str


def reader_providers(registry: Mapping[str, ConnectorProvider]) -> tuple[str, ...]:
    return tuple(sorted(name for name, item in registry.items() if item.capability.reader))


def normalized_username(value: str) -> str:
    name = value.strip().lower()
    if USERNAME.fullmatch(name) is None:
        raise PublicProfileError("invalid_username", 422)
    return name


# The agency's reader for a profile of client_id among the registered reader providers: the
# active reader of that client, else the agency's earliest connected active reader of an active
# client; without one, whether a reader waits for reconnection or none exists.
def reader_for(
    session: Session, agency_id: UUID, client_id: UUID, providers: tuple[str, ...]
) -> Reader:
    if not providers:
        return Reader("missing")
    rows = list(
        session.scalars(
            select(ConnectorConnection)
            .join(
                ClientWorkspace,
                (ClientWorkspace.agency_id == ConnectorConnection.agency_id)
                & (ClientWorkspace.id == ConnectorConnection.client_id),
            )
            .where(
                ConnectorConnection.agency_id == agency_id,
                ConnectorConnection.provider.in_(providers),
                ConnectorConnection.status.in_(("active", "reconnect_required")),
                ClientWorkspace.status == "active",
            )
            .order_by(ConnectorConnection.connected_at, ConnectorConnection.id)
        )
    )
    active = [row for row in rows if row.status == "active"]
    if active:
        own = [row for row in active if row.client_id == client_id]
        return Reader("connected", (own or active)[0])
    return Reader("reconnect_required" if rows else "missing")


def _count(session: Session, condition: ColumnElement[bool]) -> int:
    query = select(func.count()).select_from(PublicProfile).where(condition)
    return int(session.scalar(query) or 0)


def _profile(
    session: Session, agency_id: UUID, client_id: UUID, profile_id: UUID, *, lock: bool = False
) -> PublicProfile:
    query = select(PublicProfile).where(
        PublicProfile.agency_id == agency_id,
        PublicProfile.client_id == client_id,
        PublicProfile.id == profile_id,
    )
    if lock:
        query = query.with_for_update()
    row = session.scalar(query.execution_options(populate_existing=True))
    if row is None:
        raise PublicProfileError("profile_not_found", 404)
    return row


class PublicProfiles(TenancyService):
    def add(
        self,
        agency_id: UUID,
        client_id: UUID,
        *,
        platform: str,
        username: str,
        now: datetime | None = None,
    ) -> PublicProfile:
        # The agency row lock of every agency mutation serializes the limit checks.
        actor = self._manager(agency_id, write=True)
        client = self.get_client(agency_id, client_id)
        if client.status != "active":
            raise AccessDenied()
        if platform != "instagram":
            raise PublicProfileError("invalid_platform", 422)
        name = normalized_username(username)
        duplicate = self.session.scalar(
            select(PublicProfile.id).where(
                PublicProfile.client_id == client_id,
                PublicProfile.platform == platform,
                PublicProfile.username == name,
            )
        )
        if duplicate is not None:
            raise PublicProfileError("profile_exists", 409)
        if _count(self.session, PublicProfile.client_id == client_id) >= CLIENT_LIMIT:
            raise PublicProfileError("profile_limit_reached", 409)
        if _count(self.session, PublicProfile.agency_id == agency_id) >= AGENCY_LIMIT:
            raise PublicProfileError("profile_limit_reached", 409)
        moment = now or now_utc()
        row = PublicProfile(
            id=uuid4(),
            agency_id=agency_id,
            client_id=client_id,
            platform=platform,
            username=name,
            state="pending",
            added_by_membership_id=actor.id,
            added_at=moment,
            next_read_at=moment,
        )
        self.session.add(row)
        self._audit(agency_id, "public_profile.added", "public_profile", row.id, client_id)
        return row

    # Remove a profile with every observation and post at once (IP-4); audited.
    def remove(self, agency_id: UUID, client_id: UUID, profile_id: UUID) -> None:
        self._manager(agency_id, write=True)
        self.get_client(agency_id, client_id)
        row = _profile(self.session, agency_id, client_id, profile_id, lock=True)
        self._audit(agency_id, "public_profile.removed", "public_profile", row.id, client_id)
        self.session.delete(row)
        self.session.flush()

    # Queue one more read, at most one per hour per profile, while the agency has a reader.
    def request_read(
        self,
        agency_id: UUID,
        client_id: UUID,
        profile_id: UUID,
        registry: Mapping[str, ConnectorProvider],
        now: datetime | None = None,
    ) -> PublicProfile:
        self._manager(agency_id)
        client = self.get_client(agency_id, client_id)
        if client.status != "active":
            raise AccessDenied()
        row = _profile(self.session, agency_id, client_id, profile_id, lock=True)
        moment = now or now_utc()
        if row.manual_read_at is not None and moment < row.manual_read_at + MANUAL_INTERVAL:
            wait = row.manual_read_at + MANUAL_INTERVAL - moment
            raise PublicProfileError("read_too_soon", 429, max(1, int(wait.total_seconds()) + 1))
        reader = reader_for(self.session, agency_id, client_id, reader_providers(registry))
        if reader.state != "connected":
            raise PublicProfileError(f"reader_{reader.state}", 409)
        row.manual_read_at = moment
        row.next_read_at = min(row.next_read_at, moment)
        return row


# ---------------------------------------------------------------------------------- views --


@dataclass(frozen=True)
class CountView:
    value: int | None
    state: str


@dataclass(frozen=True)
class AccountDay:
    observed_on: date
    observed_at: datetime
    followers: CountView
    follows: CountView
    media: CountView


@dataclass(frozen=True)
class MediaView:
    media_id: str
    media_type: str | None
    product_type: str | None
    published_at: datetime | None
    permalink: str | None
    observed_on: date | None
    likes: CountView
    comments: CountView
    views: CountView


@dataclass(frozen=True)
class ReaderView:
    state: ReaderState
    # The reader connection and its account only for the client that holds it.
    connection_id: UUID | None
    account: str | None


@dataclass(frozen=True)
class ProfileView:
    id: UUID
    platform: str
    username: str
    state: str
    added_at: datetime
    last_read_at: datetime | None
    last_outcome: str | None
    next_read_at: datetime
    read_available_at: datetime | None
    latest: AccountDay | None
    actions: dict[str, bool]


@dataclass(frozen=True)
class ProfileList:
    reader: ReaderView
    # The agency's use is shown to Owners and Admins only.
    limits: dict[str, int | None]
    profiles: list[ProfileView]


@dataclass(frozen=True)
class ProfileDetail:
    profile: ProfileView
    days: list[AccountDay]
    media: list[MediaView]


def _reader_view(reader: Reader, client_id: UUID) -> ReaderView:
    connection = reader.connection
    if connection is None or connection.client_id != client_id:
        return ReaderView(reader.state, None, None)
    return ReaderView(reader.state, connection.id, connection.account_label)


def _day(row: PublicProfileObservation) -> AccountDay:
    return AccountDay(
        row.observed_on,
        row.observed_at,
        CountView(row.followers_count, row.followers_state),
        CountView(row.follows_count, row.follows_state),
        CountView(row.media_count, row.media_state),
    )


def _state(row: PublicProfile, reader: Reader) -> str:
    if row.state == "unavailable":
        return "unavailable"
    if reader.state == "missing":
        return "reader_missing"
    if reader.state == "reconnect_required":
        return "reader_reconnect_required"
    return row.state


def _view(
    row: PublicProfile,
    reader: Reader,
    latest: PublicProfileObservation | None,
    manage: bool,
    now: datetime,
) -> ProfileView:
    available = None if row.manual_read_at is None else row.manual_read_at + MANUAL_INTERVAL
    if available is not None and available <= now:
        available = None
    return ProfileView(
        row.id,
        row.platform,
        row.username,
        _state(row, reader),
        row.added_at,
        row.last_read_at,
        row.last_outcome,
        row.next_read_at,
        available,
        None if latest is None else _day(latest),
        {
            "read": manage and reader.state == "connected" and available is None,
            "remove": manage,
        },
    )


def _latest_days(session: Session, profile_ids: list[UUID]) -> dict[UUID, PublicProfileObservation]:
    if not profile_ids:
        return {}
    rows = session.scalars(
        select(PublicProfileObservation)
        .where(PublicProfileObservation.profile_id.in_(profile_ids))
        .ext(distinct_on(PublicProfileObservation.profile_id))
        .order_by(PublicProfileObservation.profile_id, PublicProfileObservation.observed_on.desc())
    )
    return {row.profile_id: row for row in rows}


def list_profiles(
    session: Session,
    registry: Mapping[str, ConnectorProvider],
    access: ScopedAccess,
    now: datetime | None = None,
) -> ProfileList:
    moment = now or now_utc()
    reader = reader_for(session, access.agency_id, access.client_id, reader_providers(registry))
    rows = list(
        session.scalars(
            select(PublicProfile)
            .where(
                PublicProfile.agency_id == access.agency_id,
                PublicProfile.client_id == access.client_id,
            )
            .order_by(PublicProfile.username)
        )
    )
    latest = _latest_days(session, [row.id for row in rows])
    manage = can_manage(session, access.principal, access.agency_id)
    return ProfileList(
        _reader_view(reader, access.client_id),
        {
            "client": CLIENT_LIMIT,
            "agency": AGENCY_LIMIT,
            "agency_used": (
                _count(session, PublicProfile.agency_id == access.agency_id) if manage else None
            ),
        },
        [_view(row, reader, latest.get(row.id), manage, moment) for row in rows],
    )


# One profile of the client in the shape of the list.
def profile_item(
    session: Session,
    registry: Mapping[str, ConnectorProvider],
    access: ScopedAccess,
    profile_id: UUID,
    now: datetime | None = None,
) -> ProfileView:
    row = _profile(session, access.agency_id, access.client_id, profile_id)
    reader = reader_for(session, access.agency_id, access.client_id, reader_providers(registry))
    manage = can_manage(session, access.principal, access.agency_id)
    latest = _latest_days(session, [row.id]).get(row.id)
    return _view(row, reader, latest, manage, now or now_utc())


def profile_detail(
    session: Session,
    registry: Mapping[str, ConnectorProvider],
    access: ScopedAccess,
    profile_id: UUID,
    days: int,
    now: datetime | None = None,
) -> ProfileDetail:
    if not 1 <= days <= RANGE_DAYS:
        raise PublicProfileError("invalid_range", 422)
    moment = now or now_utc()
    row = _profile(session, access.agency_id, access.client_id, profile_id)
    reader = reader_for(session, access.agency_id, access.client_id, reader_providers(registry))
    first = moment.date() - timedelta(days=days - 1)
    observed = list(
        session.scalars(
            select(PublicProfileObservation)
            .where(
                PublicProfileObservation.profile_id == row.id,
                PublicProfileObservation.observed_on >= first,
            )
            .order_by(PublicProfileObservation.observed_on)
        )
    )
    posts = list(
        session.scalars(
            select(PublicMedia)
            .where(PublicMedia.profile_id == row.id)
            .order_by(PublicMedia.published_at.desc().nulls_last(), PublicMedia.media_id.desc())
            .limit(RECENT_MEDIA)
        )
    )
    counts: dict[UUID, PublicMediaObservation] = {}
    if posts:
        counts = {
            item.media_row_id: item
            for item in session.scalars(
                select(PublicMediaObservation)
                .where(PublicMediaObservation.media_row_id.in_([post.id for post in posts]))
                .ext(distinct_on(PublicMediaObservation.media_row_id))
                .order_by(
                    PublicMediaObservation.media_row_id,
                    PublicMediaObservation.observed_on.desc(),
                )
            )
        }
    missing = CountView(None, "not_returned")
    media = []
    for post in posts:
        day = counts.get(post.id)
        media.append(
            MediaView(
                post.media_id,
                post.media_type,
                post.product_type,
                post.published_at,
                post.permalink,
                None if day is None else day.observed_on,
                missing if day is None else CountView(day.like_count, day.like_state),
                missing if day is None else CountView(day.comments_count, day.comments_state),
                missing if day is None else CountView(day.view_count, day.view_state),
            )
        )
    manage = can_manage(session, access.principal, access.agency_id)
    latest = observed[-1] if observed else _latest_days(session, [row.id]).get(row.id)
    return ProfileDetail(
        _view(row, reader, latest, manage, moment), [_day(item) for item in observed], media
    )


# --------------------------------------------------------------------------------- worker --


# Claim at most `limit` due profiles of active agencies and clients, the longest waiting first,
# moving each one's next read past the claim lease so that another worker skips it.
def _claim(engine: Engine, now: datetime, limit: int) -> list[Claimed]:
    with Session(engine) as session, session.begin():
        rows = session.scalars(
            select(PublicProfile)
            .join(Agency, Agency.id == PublicProfile.agency_id)
            .join(
                ClientWorkspace,
                (ClientWorkspace.agency_id == PublicProfile.agency_id)
                & (ClientWorkspace.id == PublicProfile.client_id),
            )
            .where(
                PublicProfile.next_read_at <= now,
                Agency.status == "active",
                ClientWorkspace.status == "active",
            )
            .order_by(PublicProfile.next_read_at, PublicProfile.id)
            .limit(limit)
            .with_for_update(of=PublicProfile, skip_locked=True)
        ).all()
        claimed = []
        for row in rows:
            row.next_read_at = now + CLAIM_LEASE
            claimed.append(Claimed(row.id, row.agency_id, row.client_id, row.username))
        return claimed


# Record a read that stored nothing: its outcome and when to read again.
def _settle(engine: Engine, profile_id: UUID, outcome: str, until: datetime) -> None:
    with Session(engine) as session, session.begin():
        row = session.scalar(
            select(PublicProfile).where(PublicProfile.id == profile_id).with_for_update()
        )
        if row is not None:
            row.last_outcome, row.next_read_at = outcome, until


def _values(count: Count) -> tuple[int | None, str]:
    return count.value, count.state


# Store one read of one profile: the day's counts and each post with its day's counts (the day's
# last read wins), or the account's unavailability. A profile removed meanwhile stores nothing.
def _store(engine: Engine, claimed: Claimed, found: Discovery, now: datetime) -> str:
    with Session(engine) as session, session.begin():
        row = session.scalar(
            select(PublicProfile)
            .where(PublicProfile.id == claimed.profile_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            return "removed"
        row.last_read_at, row.next_read_at = now, now + DAILY
        if found.state != "observed" or found.account_id is None:
            row.state = row.last_outcome = "unavailable"
            return "unavailable"
        if row.external_id is not None and row.external_id != found.account_id:
            # Another account now holds the username: the earlier account's data is cleared.
            session.execute(
                delete(PublicProfileObservation).where(
                    PublicProfileObservation.profile_id == row.id
                )
            )
            session.execute(delete(PublicMedia).where(PublicMedia.profile_id == row.id))
        row.state, row.last_outcome, row.external_id = "active", "observed", found.account_id
        scope = {"agency_id": row.agency_id, "client_id": row.client_id}
        day = now.date()
        followers, follows, media_count = (
            _values(found.followers),
            _values(found.follows),
            _values(found.media_count),
        )
        counts = {
            "observed_at": now,
            "followers_count": followers[0],
            "followers_state": followers[1],
            "follows_count": follows[0],
            "follows_state": follows[1],
            "media_count": media_count[0],
            "media_state": media_count[1],
        }
        session.execute(
            insert(PublicProfileObservation)
            .values(id=uuid4(), profile_id=row.id, observed_on=day, **scope, **counts)
            .on_conflict_do_update(constraint="uq_public_profile_observations_day", set_=counts)
        )
        for post in found.media:
            identity = {
                "media_type": post.media_type,
                "product_type": post.product_type,
                "published_at": post.published_at,
                "permalink": post.permalink,
                "last_seen_at": now,
            }
            media_row = session.execute(
                insert(PublicMedia)
                .values(
                    id=uuid4(),
                    profile_id=row.id,
                    media_id=post.media_id,
                    first_seen_at=now,
                    **scope,
                    **identity,
                )
                .on_conflict_do_update(constraint="uq_public_media_post", set_=identity)
                .returning(PublicMedia.id)
            ).scalar_one()
            likes, comments, views = (
                _values(post.likes),
                _values(post.comments),
                _values(post.views),
            )
            post_counts = {
                "observed_at": now,
                "like_count": likes[0],
                "like_state": likes[1],
                "comments_count": comments[0],
                "comments_state": comments[1],
                "view_count": views[0],
                "view_state": views[1],
            }
            session.execute(
                insert(PublicMediaObservation)
                .values(id=uuid4(), media_row_id=media_row, observed_on=day, **scope, **post_counts)
                .on_conflict_do_update(
                    constraint="uq_public_media_observations_day", set_=post_counts
                )
            )
        return "observed"


@dataclass(frozen=True)
class _Token:
    connection_id: UUID
    provider: str
    generation: int
    account: str
    access_token: str | None


# The reader's live access token, opened, or None when it is missing or past its expiry.
def _token(
    session: Session, keyring: LocalKeyring, reader: ConnectorConnection, now: datetime
) -> _Token:
    access = next(
        (
            row
            for row in _live_secrets(session, reader.id)
            if row.kind == "access_token" and row.status == "active"
        ),
        None,
    )
    usable = access is not None and (
        access.provider_expires_at is None or access.provider_expires_at > now
    )
    return _Token(
        reader.id,
        reader.provider,
        reader.generation,
        reader.external_account_id or "",
        _open(keyring, access) if usable and access is not None else None,
    )


# Make the reader require reconnection under its generation; its profiles wait for it.
def _reconnect(engine: Engine, token: _Token, reason: str, now: datetime) -> None:
    with Session(engine) as session, session.begin():
        connection = _locked_connection(session, token.connection_id)
        _mark_reconnect_required(session, connection, token.generation, reason, now)


def read_public_profiles(
    engine: Engine,
    settings: Settings,
    registry: Mapping[str, ConnectorProvider],
    *,
    limit: int = READ_BATCH,
    now: datetime | None = None,
) -> dict[str, int]:
    providers = reader_providers(registry)
    if not providers:
        return {}
    keyring = require_keys(settings)

    def clock() -> datetime:
        return now if now is not None else now_utc()

    counts: dict[str, int] = {}
    # A reader provider that deferred in this pass, and until when: Meta's limit is the app's.
    throttled: dict[str, datetime] = {}
    for claimed in _claim(engine, clock(), limit):
        outcome = _read(engine, keyring, registry, providers, claimed, clock, throttled)
        counts[outcome] = counts.get(outcome, 0) + 1
    return counts


def _read(
    engine: Engine,
    keyring: LocalKeyring,
    registry: Mapping[str, ConnectorProvider],
    providers: tuple[str, ...],
    claimed: Claimed,
    clock: Callable[[], datetime],
    throttled: dict[str, datetime],
) -> str:
    with Session(engine) as session:
        reader = reader_for(session, claimed.agency_id, claimed.client_id, providers)
        connection = reader.connection
        token = None if connection is None else _token(session, keyring, connection, clock())
    if token is None:
        outcome = "reader_missing" if reader.state == "missing" else "reader_reconnect"
        _settle(engine, claimed.profile_id, outcome, clock() + RETRY)
        return outcome
    if token.provider in throttled:
        _settle(engine, claimed.profile_id, "deferred", throttled[token.provider])
        return "deferred"
    if token.access_token is None:
        _reconnect(engine, token, "credential_expired", clock())
        _settle(engine, claimed.profile_id, "reader_reconnect", clock() + RETRY)
        return "reader_reconnect"
    provider = cast(ProfileReader, registry[token.provider])
    try:
        found = provider.discover(token.access_token, token.account, claimed.username)
    except ProviderError as error:
        moment = clock()
        if error.kind is ErrorKind.RATE_LIMITED:
            wait = min(max(error.retry_after or THROTTLE_WAIT, 60), 86400)
            throttled[token.provider] = moment + timedelta(seconds=wait)
            _settle(engine, claimed.profile_id, "deferred", throttled[token.provider])
            return "deferred"
        if error.kind in (ErrorKind.UNAUTHORIZED, ErrorKind.FORBIDDEN):
            reason = (
                "credential_expired"
                if error.kind is ErrorKind.UNAUTHORIZED
                else "authorization_lost"
            )
            _reconnect(engine, token, reason, moment)
            _settle(engine, claimed.profile_id, "reader_reconnect", moment + RETRY)
            return "reader_reconnect"
        _settle(engine, claimed.profile_id, "failed", moment + RETRY)
        return "failed"
    return _store(engine, claimed, found, clock())


__all__ = [
    "AGENCY_LIMIT",
    "CLIENT_LIMIT",
    "PublicProfileError",
    "PublicProfiles",
    "list_profiles",
    "normalized_username",
    "profile_detail",
    "profile_item",
    "read_public_profiles",
    "reader_for",
]
