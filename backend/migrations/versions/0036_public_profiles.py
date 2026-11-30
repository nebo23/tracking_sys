"""Instagram public profiles: tracked accounts, their daily counts and their recent posts

Revision ID: 0036_public_profiles
Revises: 0035_shopify_commerce
Created: 2026-11-30

Specification 021-IG-P (D-122; specs/021-growth-backlog/entry-review-021-igp.md section 2.4).
The connector provider checks accept synthetic_instagram_public and instagram_public, the
readers of public profiles through Facebook Login for Business. audit_events accepts
public_profile.added and public_profile.removed and the public_profile resource.

New tables: public_profiles (one tracked public Business or Creator account of a client),
public_profile_observations (one day's account counts), public_media (one recent post) and
public_media_observations (one day's counts of a post). Each count has a state (observed,
hidden or not_returned); nothing else of the account or its posts is kept (IP-3). Removing a
profile cascades to its observations, its posts and their observations.

purge_agency_batch deletes the new tables first and is otherwise the function of 0035, which
the downgrade restores.

tracking_app reads and writes the new tables (removing a profile is its deletion, which
cascades). tracking_lifecycle deletes observations and posts past their retention (IP-4). The
downgrade refuses every public profile row and every reader connection.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0036_public_profiles"
down_revision: str | Sequence[str] | None = "0035_shopify_commerce"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The purge function generator of 0034 and the step list of 0035, reused unchanged so that the
# downgrade restores exactly the function of 0035. A merged migration is never edited.
_SPEC = importlib.util.spec_from_file_location(
    "migration_0035_shopify_commerce", Path(__file__).with_name("0035_shopify_commerce.py")
)
assert _SPEC is not None and _SPEC.loader is not None
M0035 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(M0035)
M0034 = M0035.M0034

PROFILES = "public_profiles"
PROFILE_DAYS = "public_profile_observations"
MEDIA = "public_media"
MEDIA_DAYS = "public_media_observations"
TABLES = (MEDIA_DAYS, MEDIA, PROFILE_DAYS, PROFILES)
READERS = ("synthetic_instagram_public", "instagram_public")

CHECKED = M0035.CHECKED
UNCHECKED = M0035.UNCHECKED
OLD_PROVIDERS = M0035.NEW_PROVIDERS
NEW_PROVIDERS = OLD_PROVIDERS[:-1] + ", 'synthetic_instagram_public', 'instagram_public')"
NEW_ACTIONS = ("public_profile.added", "public_profile.removed")
NEW_RESOURCES = ("public_profile",)
# The lists of 0035 after its upgrade (its previous lists plus its new values).
PREVIOUS_ACTIONS = M0035.PREVIOUS_ACTIONS + "".join(f", '{item}'" for item in M0035.NEW_ACTIONS)
PREVIOUS_RESOURCES = M0035.PREVIOUS_RESOURCES + "".join(
    f", '{item}'" for item in M0035.NEW_RESOURCES
)

STATES = ("pending", "active", "unavailable")
OUTCOMES = ("observed", "unavailable", "reader_missing", "reader_reconnect", "deferred", "failed")
METRIC_STATES = ("observed", "hidden", "not_returned")
MEDIA_TYPES = ("IMAGE", "VIDEO", "CAROUSEL_ALBUM")
PRODUCT_TYPES = ("AD", "FEED", "STORY", "REELS")
USERNAME = "^[a-z0-9._]{1,30}$"
NUMERIC_ID = "^[0-9]{1,24}$"

# The purge steps of 0035 with the public profile tables first, children before parents.
AGENCY = "agency_id = p_agency"
PURGE_0036 = tuple((table, AGENCY) for table in TABLES) + M0035.PURGE_0035

RUNTIME_GRANTS = (f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TABLES)} TO tracking_app",)
LIFECYCLE_GRANTS = (
    f"GRANT SELECT (id, observed_on) ON {PROFILE_DAYS} TO tracking_lifecycle",
    f"GRANT DELETE ON {PROFILE_DAYS} TO tracking_lifecycle",
    f"GRANT SELECT (id, observed_on) ON {MEDIA_DAYS} TO tracking_lifecycle",
    f"GRANT DELETE ON {MEDIA_DAYS} TO tracking_lifecycle",
    f"GRANT SELECT (id, last_seen_at) ON {MEDIA} TO tracking_lifecycle",
    f"GRANT DELETE ON {MEDIA} TO tracking_lifecycle",
)


def _values(items: tuple[str, ...]) -> str:
    return ", ".join(f"'{item}'" for item in items)


def _swap(table: str, name: str, condition: str) -> None:
    M0035._swap(table, name, condition)


def _metric(table: str, name: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(
        f"{name}_state IN ({_values(METRIC_STATES)}) "
        f"AND ({name}_count IS NULL) = ({name}_state <> 'observed') "
        f"AND ({name}_count IS NULL OR {name}_count >= 0)",
        name=op.f(f"ck_{table}_valid_{name}"),
    )


def _profiles() -> None:
    op.create_table(
        PROFILES,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("username", sa.String(length=30), nullable=False),
        sa.Column("external_id", sa.String(length=24), nullable=True),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("added_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_outcome", sa.String(length=24), nullable=True),
        sa.Column("next_read_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("manual_read_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("platform IN ('instagram')", name=op.f(f"ck_{PROFILES}_valid_platform")),
        sa.CheckConstraint(f"username ~ '{USERNAME}'", name=op.f(f"ck_{PROFILES}_valid_username")),
        sa.CheckConstraint(
            f"state IN ({_values(STATES)})", name=op.f(f"ck_{PROFILES}_valid_state")
        ),
        sa.CheckConstraint(
            f"external_id IS NULL OR external_id ~ '{NUMERIC_ID}'",
            name=op.f(f"ck_{PROFILES}_valid_external_id"),
        ),
        sa.CheckConstraint(
            f"last_outcome IS NULL OR last_outcome IN ({_values(OUTCOMES)})",
            name=op.f(f"ck_{PROFILES}_valid_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "client_id"],
            ["client_workspaces.agency_id", "client_workspaces.id"],
            name=op.f(f"fk_{PROFILES}_agency_id_client_workspaces"),
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "added_by_membership_id"],
            ["agency_memberships.agency_id", "agency_memberships.id"],
            name="fk_public_profiles_added_by",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{PROFILES}")),
        sa.UniqueConstraint(
            "client_id", "platform", "username", name="uq_public_profiles_username"
        ),
        sa.UniqueConstraint("agency_id", "client_id", "id", name="uq_public_profiles_tenant"),
    )
    op.create_index("ix_public_profiles_due", PROFILES, ["next_read_at"])
    op.create_index("ix_public_profiles_agency", PROFILES, ["agency_id"])


def _profile_days() -> None:
    op.create_table(
        PROFILE_DAYS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("observed_on", sa.Date(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        *(
            column
            for name in ("followers", "follows", "media")
            for column in (
                sa.Column(f"{name}_count", sa.BigInteger(), nullable=True),
                sa.Column(f"{name}_state", sa.String(length=16), nullable=False),
            )
        ),
        _metric(PROFILE_DAYS, "followers"),
        _metric(PROFILE_DAYS, "follows"),
        _metric(PROFILE_DAYS, "media"),
        sa.ForeignKeyConstraint(
            ["agency_id", "client_id", "profile_id"],
            [f"{PROFILES}.agency_id", f"{PROFILES}.client_id", f"{PROFILES}.id"],
            name="fk_public_profile_observations_profile",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{PROFILE_DAYS}")),
        sa.UniqueConstraint("profile_id", "observed_on", name="uq_public_profile_observations_day"),
    )
    op.create_index("ix_public_profile_observations_day", PROFILE_DAYS, ["observed_on"])


def _media() -> None:
    op.create_table(
        MEDIA,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("media_id", sa.String(length=24), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=True),
        sa.Column("product_type", sa.String(length=8), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("permalink", sa.String(length=512), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"media_id ~ '{NUMERIC_ID}'", name=op.f(f"ck_{MEDIA}_valid_media_id")),
        sa.CheckConstraint(
            f"media_type IS NULL OR media_type IN ({_values(MEDIA_TYPES)})",
            name=op.f(f"ck_{MEDIA}_valid_media_type"),
        ),
        sa.CheckConstraint(
            f"product_type IS NULL OR product_type IN ({_values(PRODUCT_TYPES)})",
            name=op.f(f"ck_{MEDIA}_valid_product_type"),
        ),
        sa.CheckConstraint(
            "permalink IS NULL OR permalink ~ '^https://([a-z0-9-]+[.])*instagram[.]com/'",
            name=op.f(f"ck_{MEDIA}_valid_permalink"),
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "client_id", "profile_id"],
            [f"{PROFILES}.agency_id", f"{PROFILES}.client_id", f"{PROFILES}.id"],
            name="fk_public_media_profile",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{MEDIA}")),
        sa.UniqueConstraint("profile_id", "media_id", name="uq_public_media_post"),
        sa.UniqueConstraint("agency_id", "client_id", "id", name="uq_public_media_tenant"),
    )
    op.create_index("ix_public_media_seen", MEDIA, ["last_seen_at"])


def _media_days() -> None:
    op.create_table(
        MEDIA_DAYS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("media_row_id", sa.Uuid(), nullable=False),
        sa.Column("observed_on", sa.Date(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        *(
            column
            for name in ("like", "comments", "view")
            for column in (
                sa.Column(f"{name}_count", sa.BigInteger(), nullable=True),
                sa.Column(f"{name}_state", sa.String(length=16), nullable=False),
            )
        ),
        _metric(MEDIA_DAYS, "like"),
        _metric(MEDIA_DAYS, "comments"),
        _metric(MEDIA_DAYS, "view"),
        sa.ForeignKeyConstraint(
            ["agency_id", "client_id", "media_row_id"],
            [f"{MEDIA}.agency_id", f"{MEDIA}.client_id", f"{MEDIA}.id"],
            name="fk_public_media_observations_post",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{MEDIA_DAYS}")),
        sa.UniqueConstraint("media_row_id", "observed_on", name="uq_public_media_observations_day"),
    )
    op.create_index("ix_public_media_observations_day", MEDIA_DAYS, ["observed_on"])


def upgrade() -> None:
    for table in CHECKED:
        _swap(table, "valid_provider", NEW_PROVIDERS)
    _swap("audit_events", "valid_action", M0034._extended("action", PREVIOUS_ACTIONS, NEW_ACTIONS))
    _swap(
        "audit_events",
        "valid_resource",
        M0034._extended("resource_type", PREVIOUS_RESOURCES, NEW_RESOURCES),
    )
    _profiles()
    _profile_days()
    _media()
    _media_days()
    op.execute(M0034._function(PURGE_0036, billing=True))
    for statement in RUNTIME_GRANTS + LIFECYCLE_GRANTS:
        op.execute(statement)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in (*CHECKED, *UNCHECKED, "audit_events", *TABLES):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    readers = _values(READERS)
    stored = (
        *(f"EXISTS (SELECT 1 FROM {table})" for table in TABLES),
        *(
            f"EXISTS (SELECT 1 FROM {table} WHERE provider IN ({readers}))"
            for table in (*CHECKED, *UNCHECKED)
        ),
        f"EXISTS (SELECT 1 FROM audit_events WHERE action IN ({_values(NEW_ACTIONS)}) "
        f"OR resource_type IN ({_values(NEW_RESOURCES)}))",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored public profile state; use a forward fix.")
    for statement in LIFECYCLE_GRANTS:
        op.execute(statement.replace("GRANT", "REVOKE", 1).replace(" TO ", " FROM "))
    op.execute(M0034._function(M0035.PURGE_0035, billing=True))
    for table in TABLES:
        op.drop_table(table)
    _swap("audit_events", "valid_resource", f"resource_type IN ({PREVIOUS_RESOURCES})")
    _swap("audit_events", "valid_action", f"action IN ({PREVIOUS_ACTIONS})")
    for table in CHECKED:
        _swap(table, "valid_provider", OLD_PROVIDERS)
