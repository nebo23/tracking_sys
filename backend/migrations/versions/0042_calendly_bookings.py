"""Calendly bookings connections and booking sources

Revision ID: 0042_calendly_bookings
Revises: 0041_clickfunnels_forms
Created: 2026-12-01

Specification 021-A4.1 (D-122 WA-4; specs/021-growth-backlog/fact-sheet-021-a4-1-calendly.md
section 2). The connector providers gain calendly and synthetic_calendly on the tables whose
provider is checked. integration_sources accepts the kind calendly: a Calendly source belongs to
one bookings connection (connection_id), keeps the UUID of the webhook subscription Connect
created on that connection's user (provider_ref, set in the transaction that creates or turns on
the source) and, while active, is the only active Calendly source of its connection (a partial
unique index). bookings and booking_events accept the provider calendly.

The runtime role may update provider_ref, since turning a Calendly source on again creates a new
subscription; the checks above still bind every kind's value. No table or purge step changes. The
downgrade refuses every Calendly source, booking and
booking event and every stored calendly connection, transaction, delivery, deletion request or
usage record.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0042_calendly_bookings"
down_revision: str | Sequence[str] | None = "0041_clickfunnels_forms"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# The lists of earlier migrations, reused unchanged. A merged migration is never edited.
def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        f"migration_{name}", Path(__file__).with_name(f"{name}.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M0040 = _load("0040_typeform_forms")
M0041 = _load("0041_clickfunnels_forms")
BOOKINGS = ("synthetic_calendly", "calendly")
CHECKED = M0040.CHECKED
UNCHECKED = M0040.UNCHECKED
OLD_PROVIDERS = M0040.NEW_PROVIDERS
NEW_PROVIDERS = OLD_PROVIDERS[:-1] + ", 'synthetic_calendly', 'calendly')"
OLD_KINDS = M0041.NEW_KINDS
NEW_KINDS = OLD_KINDS + ", 'calendly'"
CALENDLY_RESOURCE = "^[A-Za-z0-9-]{1,64}$"
OLD_PROVIDER_REF = M0041.NEW_PROVIDER_REF
NEW_PROVIDER_REF = (
    "(kind = 'calendly' "
    "OR (kind IN ('tally', 'typeform', 'clickfunnels')) = (provider_ref IS NOT NULL)) "
    f"AND (kind <> 'tally' OR provider_ref ~ '{M0041.TALLY_FORM}') "
    f"AND (kind <> 'typeform' OR provider_ref ~ '{M0041.TYPEFORM_FORM}') "
    f"AND (kind <> 'clickfunnels' OR provider_ref ~ '{M0041.CF_ID}') "
    f"AND (kind <> 'calendly' OR provider_ref IS NULL OR provider_ref ~ '{CALENDLY_RESOURCE}')"
)
OLD_CONNECTION = "(kind = 'typeform') = (connection_id IS NOT NULL)"
NEW_CONNECTION = "(kind IN ('typeform', 'calendly')) = (connection_id IS NOT NULL)"
OLD_BOOKING_PROVIDERS = "provider IN ('cal_com', 'signed_webhook')"
NEW_BOOKING_PROVIDERS = "provider IN ('cal_com', 'signed_webhook', 'calendly')"


def _values(items: tuple[str, ...]) -> str:
    return ", ".join(f"'{item}'" for item in items)


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    for table in CHECKED:
        _swap(table, "valid_provider", NEW_PROVIDERS)
    _swap("integration_sources", "valid_kind", f"kind IN ({NEW_KINDS})")
    _swap("integration_sources", "valid_provider_ref", NEW_PROVIDER_REF)
    _swap("integration_sources", "valid_connection", NEW_CONNECTION)
    op.create_index(
        "uq_integration_sources_calendly_connection",
        "integration_sources",
        ["connection_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'calendly' AND status = 'active'"),
    )
    for table in ("bookings", "booking_events"):
        _swap(table, "valid_provider", NEW_BOOKING_PROVIDERS)
    op.execute("GRANT UPDATE (provider_ref) ON integration_sources TO tracking_app")


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in (*CHECKED, *UNCHECKED, "integration_sources", "bookings", "booking_events"):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    bookings = _values(BOOKINGS)
    stored = (
        "EXISTS (SELECT 1 FROM integration_sources WHERE kind = 'calendly')",
        "EXISTS (SELECT 1 FROM bookings WHERE provider = 'calendly')",
        "EXISTS (SELECT 1 FROM booking_events WHERE provider = 'calendly')",
        *(
            f"EXISTS (SELECT 1 FROM {table} WHERE provider IN ({bookings}))"
            for table in (*CHECKED, *UNCHECKED)
        ),
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored Calendly state; use a forward fix.")
    op.execute("REVOKE UPDATE (provider_ref) ON integration_sources FROM tracking_app")
    for table in ("bookings", "booking_events"):
        _swap(table, "valid_provider", OLD_BOOKING_PROVIDERS)
    op.drop_index("uq_integration_sources_calendly_connection", table_name="integration_sources")
    _swap("integration_sources", "valid_connection", OLD_CONNECTION)
    _swap("integration_sources", "valid_provider_ref", OLD_PROVIDER_REF)
    _swap("integration_sources", "valid_kind", f"kind IN ({OLD_KINDS})")
    for table in CHECKED:
        _swap(table, "valid_provider", OLD_PROVIDERS)
