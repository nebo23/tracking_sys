"""Keyed CRM deal IDs

Revision ID: 0047_crm_deal_keys
Revises: 0046_kashier_payments
Created: 2026-12-06

Specification 021 Wave A completion, W4 (D-138 4.9; specs/021-growth-backlog/contract-021-a4-crm-
refusals.md section 4). A deal is kept by deal_key, a keyed digest of its ID under the client's
matching key (64 lowercase hexadecimal characters), instead of the plain deal_ref, so the
card-number rule no longer applies to the ID. No row is rewritten and no key is needed here:
deal_ref becomes nullable, a row holds exactly one of the two, and a row that still holds a plain
ID converts on its next delivery or is deleted by tracking_lifecycle 395 days after its last
update, as before. uq_crm_deals_deal stays for those rows; uq_crm_deals_deal_key keeps one keyed
row per deal of a source. The runtime role may update deal_key and deal_ref only for the
conversion: the trigger crm_deals_ref_guard refuses, for every role, any change of either column
other than setting the key of a row that has none and clearing its plain ID, so a deal's identity
stays fixed, as 0024's privileges kept it. The downgrade refuses while any row holds a key,
because the plain IDs cannot be restored.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

revision: str = "0047_crm_deal_keys"
down_revision: str | Sequence[str] | None = "0046_kashier_payments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "crm_deals"
OLD_TEXT = (
    "length(deal_ref) BETWEEN 1 AND 128 AND length(pipeline) BETWEEN 1 AND 128 "
    "AND length(stage) BETWEEN 1 AND 128 "
    "AND (previous_stage IS NULL OR length(previous_stage) BETWEEN 1 AND 128) "
    "AND (payment_reference IS NULL OR length(payment_reference) BETWEEN 1 AND 128)"
)
NEW_TEXT = (
    "(deal_ref IS NULL OR length(deal_ref) BETWEEN 1 AND 128) "
    "AND length(pipeline) BETWEEN 1 AND 128 "
    "AND length(stage) BETWEEN 1 AND 128 "
    "AND (previous_stage IS NULL OR length(previous_stage) BETWEEN 1 AND 128) "
    "AND (payment_reference IS NULL OR length(payment_reference) BETWEEN 1 AND 128)"
)
VALID_KEY = "deal_key IS NULL OR deal_key ~ '^[0-9a-f]{64}$'"
ONE_REF = "num_nonnulls(deal_ref, deal_key) = 1"
RUNTIME_GRANTS = (f"GRANT UPDATE (deal_key, deal_ref) ON {TABLE} TO tracking_app",)
GUARD = (
    """
    CREATE FUNCTION crm_deals_ref_guard() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF NEW.deal_key IS DISTINCT FROM OLD.deal_key AND OLD.deal_key IS NOT NULL THEN
            RAISE EXCEPTION 'deal_key is fixed once set'
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.deal_ref IS DISTINCT FROM OLD.deal_ref AND NEW.deal_ref IS NOT NULL THEN
            RAISE EXCEPTION 'deal_ref can only be cleared'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END;
    $$
    """,
    """
    CREATE TRIGGER crm_deals_ref_guard
    BEFORE UPDATE OF deal_key, deal_ref ON crm_deals
    FOR EACH ROW EXECUTE FUNCTION crm_deals_ref_guard()
    """,
)


def _swap(name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, type_="check")
    op.create_check_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, condition)


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("deal_key", sa.String(length=64), nullable=True))
    op.alter_column(TABLE, "deal_ref", existing_type=sa.String(length=128), nullable=True)
    _swap("valid_text", NEW_TEXT)
    op.create_check_constraint(op.f(f"ck_{TABLE}_valid_key"), TABLE, VALID_KEY)
    op.create_check_constraint(op.f(f"ck_{TABLE}_one_deal_ref"), TABLE, ONE_REF)
    op.create_unique_constraint("uq_crm_deals_deal_key", TABLE, ["source_id", "deal_key"])
    for statement in GUARD:
        op.execute(statement)
    for statement in RUNTIME_GRANTS:
        op.execute(statement)


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-state check.")
    connection = op.get_bind()
    connection.execute(sa.text(f"LOCK TABLE {TABLE} IN ACCESS EXCLUSIVE MODE"))
    keyed = connection.execute(
        sa.text(f"SELECT EXISTS (SELECT 1 FROM {TABLE} WHERE deal_key IS NOT NULL)")
    ).scalar_one()
    if keyed:
        raise RuntimeError("Refuse to remove keyed CRM deals; use a forward fix.")
    for statement in RUNTIME_GRANTS:
        op.execute(statement.replace("GRANT", "REVOKE", 1).replace(" TO ", " FROM "))
    op.execute(f"DROP TRIGGER crm_deals_ref_guard ON {TABLE}")
    op.execute("DROP FUNCTION crm_deals_ref_guard()")
    op.drop_constraint("uq_crm_deals_deal_key", TABLE, type_="unique")
    op.drop_constraint(op.f(f"ck_{TABLE}_one_deal_ref"), TABLE, type_="check")
    op.drop_constraint(op.f(f"ck_{TABLE}_valid_key"), TABLE, type_="check")
    _swap("valid_text", OLD_TEXT)
    op.alter_column(TABLE, "deal_ref", existing_type=sa.String(length=128), nullable=False)
    op.drop_column(TABLE, "deal_key")
