# Spec 021-A3.1: evidence for Tally forms

Date: 2026-11-30, Africa/Cairo. Authority: D-120 and D-122 (GP-02, WA-1 and WA-12 approved as recommended). Branch: `codex/spec-021a31-tally`, stacked on unit A2 (`codex/spec-021a2-hybrid-attribution`, PR 30) because its migration `0038_tally_forms` follows A2's `0037_installation_continuity`. Facts and contract: [fact sheet](fact-sheet-021-a3-1-tally.md). Owner check: [live-check guide](../../docs/engineering/live-checks/tally.md).

## 1. What changed

| Change | Files |
|---|---|
| Migration `0038_tally_forms` and models: the kind `tally` with its form ID, the signature basis and two delivery reasons, events from an integration source, the purge order | `backend/migrations/versions/0038_tally_forms.py`, `backend/app/models/integrations.py`, `backend/app/models/collection.py` |
| Tally verification (raw body, then the JavaScript-style re-serialization), submission parsing and the trusted lead | `backend/app/services/integrations.py`, `backend/app/services/collection.py` (`Channel.integration_source_id`) |
| Source creation with the form ID; `POST /integrations/tally/{key}` | `backend/app/api/integrations.py` |
| Switch `TRACKING_INTEGRATIONS_TALLY_ENABLED` (off), provider rule `tally.webhooks` (current until 2027-11-30), data policy and export columns | `backend/app/config.py`, `.env.example`, `backend/app/privacy/providers.py`, `backend/app/data_policy.py`, `backend/app/services/agency_exports.py` |
| The Forms tab (owners and admins): add a Tally form, setup steps, replace secret, rename, turn off; Tally sources leave the Bookings list | `frontend/src/features/integrations/FormsTab.tsx`, `BookingsTab.tsx`, `IntegrationsPage.tsx`, `tabs.ts`, `api/integrations.ts`, `i18n/en.json`, `i18n/ar.json` |
| Contract and client types | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| Tests: head 0038, teardown order, an event from an integration source in the offboarding fixture, the rule count | `backend/tests/...`, `frontend/tests/...` |

No new dependency; nothing calls Tally.

## 2. Checks run on this workstation

Disposable PostgreSQL `tracking-021-test` on 127.0.0.1:55433 (recreated once after the teardown-order fix below). Journeys on the stack `tracking-e2e-h1` (56464, 8040, 5213), which now switches Tally on.

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed |
| Backend unit suite | 1,242 passed (22 Tally contract cases added) |
| `test_tally.py` | 8 passed (signature bases, refusals, outcomes, permissions and switch, erasure and disabled source, delivery lifecycle, the 0038 downgrade guard) |
| Migration, policy and purge modules (`test_postgres`, `test_data_policy_schema`, `test_agency_offboarding_migration`, `test_identity_ledger_migrations`, `test_attribution_models`, `test_billing_migration`, `test_report_delivery_migration`, `test_saas_plans`, `test_integration_migrations`) | 52 passed |
| `test_tally`, `test_continuity`, `test_bookings_crm`, `test_collection`, `test_lifecycle`, `test_identity_lifecycle`, `test_agency_export`, `test_agency_offboarding`, `test_identity` | 147 passed |
| Mutation check (`mutations_a31.py`, 11 mutants) | 9 caught; 2 survive by design: removing the submission check leaves the delivery's unique key and the derived event ID, which still make a retry a no-op (a second layer), and removing the header-shape pre-filter gives the same 401 through the HMAC comparison |
| Frontend `typecheck`, `lint`, `api:check`, `build`, `build:check` | Passed |
| Frontend unit suite | 832 passed |
| Journeys 19 (integrations, with the Tally step) and 10 (collect pages in English and Arabic, light and dark, and the phone width) | Passed in Chromium and Firefox |

## 3. Failures found and fixed during the unit

| Failure | Found by | Fix |
|---|---|---|
| The integration-test teardown emptied `integration_sources` before `collected_events`, which now references it | `test_tally.py` teardown | Events come before the integration-source tables in the conftest order, as in the purge function |
| A new `{form}` placeholder had no sample value in the message-format test | `i18n.test.ts` | The sample value was added |
| The accessibility journey clicked integration tabs by position, which the new Forms tab shifts | Reading `10-accessibility.spec.ts` | The Forms tab and its dialog are checked at their own position |

## 4. Not run here

- The full integration suite (low memory, D-125); Claude runs it during the review.
- The owner's live check (needs a free Tally account and a public HTTPS address to the local API; see the guide).

## 5. Limits

- Tally fills hidden fields from an address, so a real visitor's `ts_subject` would travel in one (fact sheet, Limit). Without it, submissions are recorded without leads.
- `utm_*` hidden fields are not stored.
- Delivery rows keep the 015 retention of 30 days; the lead itself follows the 004 event retention.
