"""One-time form references for Tally, Typeform and Cal.com hidden fields

Revision ID: 0039_form_references
Revises: 0038_tally_forms
Created: 2026-12-01

Specification 021-A3.0 (D-129; specs/021-growth-backlog/fact-sheet-021-a3-0-form-references.md
section 2). continuity_handoffs accepts the destinations tally, typeform and cal_com: a one-time
reference that Connect issues to a consented browser subject, which the page places in the tool's
hidden ts_ref field and the tool's signed webhook redeems once within sixty minutes. The row keeps
the reference's SHA-256 digest only, as A2's Calendly handoffs do. integration_deliveries gains
the reasons reference_missing, reference_unknown, reference_used and reference_expired.

No table, column, grant or purge step changes: the purge function of 0038 already deletes
continuity_handoffs, and tracking_lifecycle already deletes their ended rows. The downgrade
refuses every stored form reference and every delivery with a new reason.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

revision: str = "0039_form_references"
down_revision: str | Sequence[str] | None = "0038_tally_forms"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_DESTINATIONS = "'calendly'"
NEW_DESTINATIONS = "'calendly', 'tally', 'typeform', 'cal_com'"
OLD_REASONS = (
    "'unsupported_event', 'invalid_booking', 'invalid_deal', 'merged', "
    "'subject_unknown', 'consent_missing', 'linked', 'form_mismatch', 'invalid_submission'"
)
ADDED_REASONS = "'reference_missing', 'reference_unknown', 'reference_used', 'reference_expired'"
NEW_REASONS = f"{OLD_REASONS}, {ADDED_REASONS}"


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    _swap("continuity_handoffs", "valid_destination", f"destination IN ({NEW_DESTINATIONS})")
    _swap("integration_deliveries", "valid_reason", f"reason IS NULL OR reason IN ({NEW_REASONS})")


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in ("continuity_handoffs", "integration_deliveries"):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stored = (
        f"EXISTS (SELECT 1 FROM continuity_handoffs WHERE destination NOT IN ({OLD_DESTINATIONS}))",
        f"EXISTS (SELECT 1 FROM integration_deliveries WHERE reason IN ({ADDED_REASONS}))",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored form references; use a forward fix.")
    _swap("integration_deliveries", "valid_reason", f"reason IS NULL OR reason IN ({OLD_REASONS})")
    _swap("continuity_handoffs", "valid_destination", f"destination IN ({OLD_DESTINATIONS})")
