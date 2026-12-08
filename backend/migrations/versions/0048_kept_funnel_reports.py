"""Kept and scheduled content-funnel reports

Revision ID: 0048_kept_funnel_reports
Revises: 0047_crm_deal_keys
Created: 2026-12-07

Specification 021 Wave A completion, W2 (D-138 4.5, D-139, D-140; specs/021-growth-backlog/contract-
021-a7-kept-funnel-reports.md section 2). report_exports and report_schedules accept the family
content_funnel, and a schedule of that family may hold sale values, as attribution and funnel
schedules may. Three checks are recreated under their names: valid_family of both tables and
sale_values_family of report_schedules. Every other check stays unchanged; a content-funnel
export has no connection, so connection_family needs no change. No table, column, index, grant
or setting is added.

The downgrade locks both tables and refuses while either holds a row of the family, whatever its
status; the old checks are then restored.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import context, op

revision: str = "0048_kept_funnel_reports"
down_revision: str | Sequence[str] | None = "0047_crm_deal_keys"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# The lists of 0032, reused unchanged. A merged migration is never edited.
def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        f"migration_{name}", Path(__file__).with_name(f"{name}.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M0032 = _load("0032_report_delivery")
EXPORTS, SCHEDULES = M0032.EXPORTS, M0032.SCHEDULES
OLD_FAMILIES = M0032.FAMILIES
NEW_FAMILIES = "('social', 'spend', 'revenue', 'attribution', 'roas', 'funnel', 'content_funnel')"
OLD_SALE_VALUES = "NOT sale_values OR family IN ('attribution', 'funnel')"
NEW_SALE_VALUES = "NOT sale_values OR family IN ('attribution', 'funnel', 'content_funnel')"


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    _swap(EXPORTS, "valid_family", f"family IN {NEW_FAMILIES}")
    _swap(SCHEDULES, "valid_family", f"family IN {NEW_FAMILIES}")
    _swap(SCHEDULES, "sale_values_family", NEW_SALE_VALUES)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    for table in (EXPORTS, SCHEDULES):
        connection.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    stored = (
        f"EXISTS (SELECT 1 FROM {EXPORTS} WHERE family = 'content_funnel')",
        f"EXISTS (SELECT 1 FROM {SCHEDULES} WHERE family = 'content_funnel')",
    )
    if connection.execute(sa.text("SELECT " + " OR ".join(stored))).scalar_one():
        raise RuntimeError("Refuse to remove stored content-funnel reports; use a forward fix.")
    _swap(SCHEDULES, "sale_values_family", OLD_SALE_VALUES)
    _swap(SCHEDULES, "valid_family", f"family IN {OLD_FAMILIES}")
    _swap(EXPORTS, "valid_family", f"family IN {OLD_FAMILIES}")
