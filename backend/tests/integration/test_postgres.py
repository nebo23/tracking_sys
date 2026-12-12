"""Run only against an explicitly enabled disposable foundation database."""

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from app.config import BACKEND_ROOT, Settings
from app.main import create_app

pytestmark = pytest.mark.integration


def test_postgresql_migration_cycle_and_runtime_permissions(
    database_settings: Settings, migration_engine: Engine
) -> None:
    try:
        with migration_engine.connect() as connection:
            tables = set(
                connection.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                ).scalars()
            )
            assert tables <= {
                "alembic_version",
                "agencies",
                "users",
                "agency_memberships",
                "client_workspaces",
                "client_grants",
                "audit_events",
                "password_credentials",
                "auth_sessions",
                "auth_tokens",
                "auth_rate_limits",
                "security_events",
                "mail_outbox",
                "agency_invitations",
                "invitation_client_grants",
                "service_credentials",
                "service_client_grants",
                "external_identities",
                "oauth_transactions",
                "verification_challenges",
                "ingestion_sources",
                "ingestion_source_secrets",
                "collection_forms",
                "collection_subjects",
                "consent_records",
                "collected_events",
                "event_diagnostics",
                "deletion_requests",
                "deletion_tombstones",
                "link_campaigns",
                "link_content_references",
                "link_utm_templates",
                "link_destination_origins",
                "link_domains",
                "managed_links",
                "connector_connections",
                "connector_oauth_transactions",
                "connector_token_secrets",
                "connector_sync_runs",
                "connector_records",
                "connector_checkpoints",
                "connector_usage_records",
                "connector_webhook_deliveries",
                "connector_deletion_requests",
                "ad_accounts",
                "ad_objects",
                "ad_spend_facts",
                "conversion_destinations",
                "conversion_deliveries",
                "conversion_acknowledgements",
                "revenue_evidence",
                "payment_sources",
                "payment_source_secrets",
                "payment_callback_diagnostics",
                "revenue_imports",
                "integration_sources",
                "integration_source_secrets",
                "integration_deliveries",
                "bookings",
                "booking_events",
                "crm_stage_rules",
                "crm_deals",
                "whatsapp_numbers",
                "whatsapp_messages",
                "identity_erasure_holds",
                "identity_changes",
                "identity_feed_state",
                "identity_handoffs",
                "identity_links",
                "identity_assertion_receipts",
                "identity_assertions",
                "identity_keys",
                "identity_merges",
                "identity_subjects",
                "identity_key_secrets",
                "ledger_reconciliation_actions",
                "ledger_transactions",
                "ledger_movements",
                "ledger_receipts",
                "ledger_projection_state",
                "revenue_identity_bindings",
                "attribution_credit_changes",
                "attribution_allocations",
                "attribution_runs",
                "attribution_conversions",
                "attribution_model_versions",
                "attribution_consumer_state",
                "saas_plans",
                "agency_plan_assignments",
                "agency_closures",
                "user_agreements",
                "report_exports",
                "report_export_contents",
                "report_schedules",
                "report_schedule_recipients",
                "agency_branding",
                "agency_exports",
                "agency_export_parts",
                "agency_purges",
                "billing_prices",
                "agency_billing",
                "agency_subscriptions",
                "billing_checkouts",
                "billing_events",
                "billing_payments",
                "billing_adjustments",
                "billing_actions",
                "commerce_transactions",
                "commerce_gateways",
                "commerce_privacy_requests",
                "public_profiles",
                "public_profile_observations",
                "public_media",
                "public_media_observations",
                "installation_probes",
                "continuity_handoffs",
                "manychat_referrals",
            }, "Refuse an unknown database schema."
            # 0031 seeds the development plan and 0034 the billing_hold plan; they are the
            # only rows an empty database holds.
            for table in tables - {"alembic_version"}:
                rows = "saas_plans WHERE reason <> 'seed'" if table == "saas_plans" else table
                assert not connection.execute(
                    text(f"SELECT EXISTS (SELECT 1 FROM {rows})")
                ).scalar_one(), "Refuse to downgrade a populated database."
            version = int(connection.execute(text("SHOW server_version_num")).scalar_one())
            assert 180000 <= version < 190000

        config = Config(str(BACKEND_ROOT / "alembic.ini"))
        command.downgrade(config, "base")

        with TestClient(create_app(database_settings)) as client:
            assert client.get("/health/live").status_code == 200
            assert client.get("/health/ready").status_code == 503

            command.upgrade(config, "head")
            command.upgrade(config, "head")
            assert client.get("/health/ready").status_code == 200

            with client.app.state.engine.connect() as connection:
                role = connection.execute(
                    text(
                        "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls "
                        "FROM pg_roles WHERE rolname = current_user"
                    )
                ).one()
                assert tuple(role) == (False, False, False, False)
                assert (
                    connection.execute(
                        text("SELECT has_schema_privilege(current_user, 'public', 'CREATE')")
                    ).scalar_one()
                    is False
                )
                assert (
                    connection.execute(
                        text(
                            "SELECT has_table_privilege(current_user, 'alembic_version', 'UPDATE')"
                        )
                    ).scalar_one()
                    is False
                )

            with pytest.raises(DBAPIError):
                with client.app.state.engine.begin() as connection:
                    connection.execute(text("UPDATE alembic_version SET version_num = 'tampered'"))

            command.downgrade(config, "base")
            assert client.get("/health/ready").status_code == 503
            command.upgrade(config, "head")
            assert client.get("/health/ready").status_code == 200
    finally:
        migration_engine.dispose()
