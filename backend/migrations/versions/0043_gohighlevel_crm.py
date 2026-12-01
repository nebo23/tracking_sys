"""HighLevel CRM connections and location sources

Revision ID: 0043_gohighlevel_crm
Revises: 0042_calendly_bookings
Created: 2026-12-01

Specification 021-A4.2 (D-122 WA-5, D-133 (1); specs/021-growth-backlog/fact-sheet-021-a4-2-
gohighlevel.md section 2). The connector providers gain gohighlevel and synthetic_gohighlevel on
the tables whose provider is checked. integration_sources accepts the kind gohighlevel: a HighLevel
source belongs to one CRM connection (connection_id), keeps that connection's location ID
(provider_ref), and, while active, is the only active HighLevel source of its location in the
whole platform (a partial unique index), because HighLevel delivers every location's events to one
app-level URL. bookings and booking_events accept the provider gohighlevel, and
integration_deliveries the reasons object_missing, location_mismatch, read_failed and uninstalled.
crm_deals already accepts a source of any kind.

The A4.1 review's O-1: 0042 let the runtime role update provider_ref for every kind, while only a
Calendly source needs it (a subscription created again). A trigger now refuses a change of
provider_ref on any other kind, for every role, which restores the binding of a Tally, Typeform,
ClickFunnels or HighLevel source to its form, workspace or location in the database.

No table or purge step changes. The downgrade refuses every HighLevel source, booking, booking
event and delivery with a new reason, and every stored gohighlevel connection, transaction,
delivery, deletion request or usage record.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0043_gohighlevel_crm"
down_revision: str | Sequence[str] | None = "0042_calendly_bookings"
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


M0039 = _load("0039_form_references")
M0041 = _load("0041_clickfunnels_forms")
M0042 = _load("0042_calendly_bookings")
CRM = ("synthetic_gohighlevel", "gohighlevel")
CHECKED = M0042.CHECKED
UNCHECKED = M0042.UNCHECKED
OLD_PROVIDERS = M0042.NEW_PROVIDERS
NEW_PROVIDERS = OLD_PROVIDERS[:-1] + ", 'synthetic_gohighlevel', 'gohighlevel')"
OLD_KINDS = M0042.NEW_KINDS
NEW_KINDS = OLD_KINDS + ", 'gohighlevel'"
GHL_LOCATION = "^[A-Za-z0-9]{1,64}$"
OLD_PROVIDER_REF = M0042.NEW_PROVIDER_REF
NEW_PROVIDER_REF = (
    "(kind = 'calendly' "
    "OR (kind IN ('tally', 'typeform', 'clickfunnels', 'gohighlevel')) "
    "= (provider_ref IS NOT NULL)) "
    f"AND (kind <> 'tally' OR provider_ref ~ '{M0041.TALLY_FORM}') "
    f"AND (kind <> 'typeform' OR provider_ref ~ '{M0041.TYPEFORM_FORM}') "
    f"AND (kind <> 'clickfunnels' OR provider_ref ~ '{M0041.CF_ID}') "
    "AND (kind <> 'calendly' OR provider_ref IS NULL "
    f"OR provider_ref ~ '{M0042.CALENDLY_RESOURCE}') "
    f"AND (kind <> 'gohighlevel' OR provider_ref ~ '{GHL_LOCATION}')"
)
OLD_CONNECTION = M0042.NEW_CONNECTION
NEW_CONNECTION = "(kind IN ('typeform', 'calendly', 'gohighlevel')) = (connection_id IS NOT NULL)"
OLD_BOOKING_PROVIDERS = M0042.NEW_BOOKING_PROVIDERS
NEW_BOOKING_PROVIDERS = "provider IN ('cal_com', 'signed_webhook', 'calendly', 'gohighlevel')"
OLD_REASONS = M0039.NEW_REASONS
ADDED_REASONS = "'object_missing', 'location_mismatch', 'read_failed', 'uninstalled'"
NEW_REASONS = f"{OLD_REASONS}, {ADDED_REASONS}"
GUARD = (
    """
    CREATE FUNCTION integration_sources_provider_ref_guard() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF NEW.provider_ref IS DISTINCT FROM OLD.provider_ref AND OLD.kind <> 'calendly' THEN
            RAISE EXCEPTION 'provider_ref is fixed for this source kind'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER integration_sources_provider_ref_guard
    BEFORE UPDATE OF provider_ref ON integration_sources
    FOR EACH ROW EXECUTE FUNCTION integration_sources_provider_ref_guard()
    """,
)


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
        "uq_integration_sources_gohighlevel_location",
        "integration_sources",
        ["provider_ref"],
        unique=True,
        postgresql_where=sa.text("kind = 'gohighlevel' AND status = 'active'"),
    )
    for table in ("bookings", "booking_events"):
        _swap(table, "valid_provider", NEW_BOOKING_PROVIDERS)
    _swap("integration_deliveries", "valid_reason", f"reason IS NULL OR reason IN ({NEW_REASONS})")
    for statement in GUARD:
        op.execute(statement)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in (
        *CHECKED,
        *UNCHECKED,
        "integration_sources",
        "integration_deliveries",
        "bookings",
        "booking_events",
    ):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    crm = _values(CRM)
    stored = (
        "EXISTS (SELECT 1 FROM integration_sources WHERE kind = 'gohighlevel')",
        "EXISTS (SELECT 1 FROM bookings WHERE provider = 'gohighlevel')",
        "EXISTS (SELECT 1 FROM booking_events WHERE provider = 'gohighlevel')",
        f"EXISTS (SELECT 1 FROM integration_deliveries WHERE reason IN ({ADDED_REASONS}))",
        *(
            f"EXISTS (SELECT 1 FROM {table} WHERE provider IN ({crm}))"
            for table in (*CHECKED, *UNCHECKED)
        ),
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored HighLevel state; use a forward fix.")
    op.execute("DROP TRIGGER integration_sources_provider_ref_guard ON integration_sources")
    op.execute("DROP FUNCTION integration_sources_provider_ref_guard()")
    _swap("integration_deliveries", "valid_reason", f"reason IS NULL OR reason IN ({OLD_REASONS})")
    for table in ("bookings", "booking_events"):
        _swap(table, "valid_provider", OLD_BOOKING_PROVIDERS)
    op.drop_index("uq_integration_sources_gohighlevel_location", table_name="integration_sources")
    _swap("integration_sources", "valid_connection", OLD_CONNECTION)
    _swap("integration_sources", "valid_provider_ref", OLD_PROVIDER_REF)
    _swap("integration_sources", "valid_kind", f"kind IN ({OLD_KINDS})")
    for table in CHECKED:
        _swap(table, "valid_provider", OLD_PROVIDERS)
