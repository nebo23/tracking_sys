"""Instagram public profiles read through Business Discovery (specification 021-IG-P, D-122).

An Owner or Admin adds a public Instagram Business or Creator account to a client by its
username; the agency's reader connection reads it once a day, and at most once more per hour on
request (IP-5). Each read keeps the day's account counts and, for the 25 most recent posts, the
post's public identity and the day's counts. Every count has a state: observed, hidden by the
account's owner (likes, comments and views) or not returned by Meta (follows); a missing count
is never zero. Nothing else is kept: no caption, biography, website, media file or person
(IP-3). The data is public data, kept apart from the insights of authorized connections and
never joined to people, consent, events, the ledger or attribution. Removing a profile deletes
all its rows at once; observations are deleted 395 days after their day (IP-4); the agency purge
deletes everything (017-B). Reference queries below are manual read-only diagnostics for an
authorized operator; replace the synthetic literals before use.
"""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

CLIENT_FK = (["agency_id", "client_id"], ["client_workspaces.agency_id", "client_workspaces.id"])
PLATFORMS = ("instagram",)
STATES = ("pending", "active", "unavailable")
OUTCOMES = ("observed", "unavailable", "reader_missing", "reader_reconnect", "deferred", "failed")
METRIC_STATES = ("observed", "hidden", "not_returned")
MEDIA_TYPES = ("IMAGE", "VIDEO", "CAROUSEL_ALBUM")
PRODUCT_TYPES = ("AD", "FEED", "STORY", "REELS")
USERNAME = "^[a-z0-9._]{1,30}$"
NUMERIC_ID = "^[0-9]{1,24}$"


def _values(items: tuple[str, ...]) -> str:
    return ", ".join(f"'{item}'" for item in items)


def _metric(name: str) -> CheckConstraint:
    return CheckConstraint(
        f"{name}_state IN ({_values(METRIC_STATES)}) "
        f"AND ({name}_count IS NULL) = ({name}_state <> 'observed') "
        f"AND ({name}_count IS NULL OR {name}_count >= 0)",
        name=f"valid_{name}",
    )


# One tracked public account of one client. next_read_at schedules the daily read;
# manual_read_at holds the last requested read, at most one per hour (IP-5).
# SELECT platform, username, state, last_outcome, last_read_at, next_read_at
# FROM public.public_profiles
# WHERE client_id = '00000000-0000-0000-0000-000000000009'::uuid ORDER BY username LIMIT 100;
class PublicProfile(Base):
    __tablename__ = "public_profiles"
    __table_args__ = (
        ForeignKeyConstraint(*CLIENT_FK),
        ForeignKeyConstraint(
            ["agency_id", "added_by_membership_id"],
            ["agency_memberships.agency_id", "agency_memberships.id"],
            name="fk_public_profiles_added_by",
        ),
        UniqueConstraint("client_id", "platform", "username", name="uq_public_profiles_username"),
        UniqueConstraint("agency_id", "client_id", "id", name="uq_public_profiles_tenant"),
        Index("ix_public_profiles_due", "next_read_at"),
        Index("ix_public_profiles_agency", "agency_id"),
        CheckConstraint(f"platform IN ({_values(PLATFORMS)})", name="valid_platform"),
        CheckConstraint(f"username ~ '{USERNAME}'", name="valid_username"),
        CheckConstraint(f"state IN ({_values(STATES)})", name="valid_state"),
        CheckConstraint(
            f"external_id IS NULL OR external_id ~ '{NUMERIC_ID}'", name="valid_external_id"
        ),
        CheckConstraint(
            f"last_outcome IS NULL OR last_outcome IN ({_values(OUTCOMES)})",
            name="valid_outcome",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    platform: Mapped[str] = mapped_column(String(16))
    username: Mapped[str] = mapped_column(String(30))
    external_id: Mapped[str | None] = mapped_column(String(24))
    state: Mapped[str] = mapped_column(String(16))
    added_by_membership_id: Mapped[UUID] = mapped_column(Uuid)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_outcome: Mapped[str | None] = mapped_column(String(24))
    next_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    manual_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# One day's public counts of one profile; the day's last read wins.
# SELECT observed_on, followers_count, followers_state, follows_count, follows_state,
#        media_count, media_state
# FROM public.public_profile_observations
# WHERE profile_id = '00000000-0000-0000-0000-000000000009'::uuid
# ORDER BY observed_on DESC LIMIT 100;
class PublicProfileObservation(Base):
    __tablename__ = "public_profile_observations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["agency_id", "client_id", "profile_id"],
            ["public_profiles.agency_id", "public_profiles.client_id", "public_profiles.id"],
            name="fk_public_profile_observations_profile",
            ondelete="CASCADE",
        ),
        UniqueConstraint("profile_id", "observed_on", name="uq_public_profile_observations_day"),
        Index("ix_public_profile_observations_day", "observed_on"),
        _metric("followers"),
        _metric("follows"),
        _metric("media"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    profile_id: Mapped[UUID] = mapped_column(Uuid)
    observed_on: Mapped[date] = mapped_column(Date)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    followers_count: Mapped[int | None] = mapped_column(BigInteger)
    followers_state: Mapped[str] = mapped_column(String(16))
    follows_count: Mapped[int | None] = mapped_column(BigInteger)
    follows_state: Mapped[str] = mapped_column(String(16))
    media_count: Mapped[int | None] = mapped_column(BigInteger)
    media_state: Mapped[str] = mapped_column(String(16))


# One public post of one profile: its identity, kind, time and link, as last read.
# SELECT media_id, media_type, product_type, published_at, permalink, last_seen_at
# FROM public.public_media
# WHERE profile_id = '00000000-0000-0000-0000-000000000009'::uuid
# ORDER BY published_at DESC LIMIT 100;
class PublicMedia(Base):
    __tablename__ = "public_media"
    __table_args__ = (
        ForeignKeyConstraint(
            ["agency_id", "client_id", "profile_id"],
            ["public_profiles.agency_id", "public_profiles.client_id", "public_profiles.id"],
            name="fk_public_media_profile",
            ondelete="CASCADE",
        ),
        UniqueConstraint("profile_id", "media_id", name="uq_public_media_post"),
        UniqueConstraint("agency_id", "client_id", "id", name="uq_public_media_tenant"),
        Index("ix_public_media_seen", "last_seen_at"),
        CheckConstraint(f"media_id ~ '{NUMERIC_ID}'", name="valid_media_id"),
        CheckConstraint(
            f"media_type IS NULL OR media_type IN ({_values(MEDIA_TYPES)})", name="valid_media_type"
        ),
        CheckConstraint(
            f"product_type IS NULL OR product_type IN ({_values(PRODUCT_TYPES)})",
            name="valid_product_type",
        ),
        CheckConstraint(
            "permalink IS NULL OR permalink ~ '^https://([a-z0-9-]+[.])*instagram[.]com/'",
            name="valid_permalink",
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    profile_id: Mapped[UUID] = mapped_column(Uuid)
    media_id: Mapped[str] = mapped_column(String(24))
    media_type: Mapped[str | None] = mapped_column(String(16))
    product_type: Mapped[str | None] = mapped_column(String(8))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    permalink: Mapped[str | None] = mapped_column(String(512))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# One day's public counts of one post; the day's last read wins.
# SELECT observed_on, like_count, like_state, comments_count, comments_state, view_count,
#        view_state
# FROM public.public_media_observations
# WHERE media_row_id = '00000000-0000-0000-0000-000000000009'::uuid
# ORDER BY observed_on DESC LIMIT 100;
class PublicMediaObservation(Base):
    __tablename__ = "public_media_observations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["agency_id", "client_id", "media_row_id"],
            ["public_media.agency_id", "public_media.client_id", "public_media.id"],
            name="fk_public_media_observations_post",
            ondelete="CASCADE",
        ),
        UniqueConstraint("media_row_id", "observed_on", name="uq_public_media_observations_day"),
        Index("ix_public_media_observations_day", "observed_on"),
        _metric("like"),
        _metric("comments"),
        _metric("view"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    agency_id: Mapped[UUID] = mapped_column(Uuid)
    client_id: Mapped[UUID] = mapped_column(Uuid)
    media_row_id: Mapped[UUID] = mapped_column(Uuid)
    observed_on: Mapped[date] = mapped_column(Date)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    like_count: Mapped[int | None] = mapped_column(BigInteger)
    like_state: Mapped[str] = mapped_column(String(16))
    comments_count: Mapped[int | None] = mapped_column(BigInteger)
    comments_state: Mapped[str] = mapped_column(String(16))
    view_count: Mapped[int | None] = mapped_column(BigInteger)
    view_state: Mapped[str] = mapped_column(String(16))
