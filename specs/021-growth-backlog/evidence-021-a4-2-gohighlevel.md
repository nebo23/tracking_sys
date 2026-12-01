# Spec 021-A4.2: evidence for the HighLevel CRM

Date: 2026-12-01, Africa/Cairo.

**Authority:**
- D-122: GP-02 and WA-5 approved as recommended.
- D-133 (1): built as the fact sheet proposes (one app-level URL routed by `locationId`, read-through, won recorded as the stage). D-133 (3): the live check is deferred without spending.
- D-131 for the review.

**Branch:** `codex/spec-021a42-gohighlevel`. The fact sheet was prepared at `7f990fe`, stacked on A4.1. After PR 34 and PR 36 merged, `main` at `a59626a` was merged into the branch (`0be6f8d`, no rewrite of pushed history), so the unit's pull request is against `main` with nothing stacked under it.

**Related documents:** the [fact sheet](fact-sheet-021-a4-2-gohighlevel.md) (facts, contract and section 4, as built) and the [live-check guide](../../docs/engineering/live-checks/gohighlevel.md) (deferred).

## 1. What changed

| Change | Files |
|---|---|
| The HighLevel adapter and its stand-in. A `crm` connector family: Location OAuth without PKCE, Company tokens refused, rotating refresh tokens, no revocation endpoint, the location's name, and reads of one opportunity or appointment. The conformance kit checks CRM connections (`check_crm`) | `backend/app/connectors/gohighlevel.py`, `synthetic_gohighlevel.py`, `manifest.py`, `backend/app/api/connectors.py`, `backend/app/models/connectors.py`, `backend/tests/connector_kit.py`, `backend/tests/gohighlevel_api.py` |
| The `gohighlevel` source and the app-level route:<br>• the source bound to its connection's location, without a secret;<br>• one active source per location in the whole platform;<br>• `POST /integrations/gohighlevel/webhook` with the pinned Ed25519 key, the raw body then its re-serialization;<br>• routing by `locationId` to a source of the verifying key's provider;<br>• the read-through and its ordering;<br>• deals, bookings and `UNINSTALL` | `backend/app/services/gohighlevel_crm.py`, `backend/app/services/integrations.py`, `backend/app/api/integrations.py`, `backend/app/api/middleware.py` |
| Migration `0043_gohighlevel_crm`, the models, the two `gohighlevel.*` rules, the switch and settings, `.env.example`, and the `provider_ref` trigger of the A4.1 review's O-1 | `backend/migrations/versions/0043_gohighlevel_crm.py`, `backend/app/models/integrations.py`, `backend/app/privacy/providers.py`, `backend/app/config.py`, `.env.example` |
| The HighLevel card of the Bookings tab:<br>• connect a sub-account (the connect dialog offers CRM accounts only and returns to the Bookings tab);<br>• receive its events;<br>• the setup steps: the one app-level address, the six events, the read-through, the won rule and the uninstall;<br>• rename, turn off or on.<br><br>The Connections page does not offer CRM accounts. English and Arabic | `frontend/src/features/integrations/HighLevelCard.tsx`, `BookingsTab.tsx`, `frontend/src/features/connections/ConnectDialog.tsx`, `ConnectionCompletePage.tsx`, `pendingConnection.ts`, `providers.ts`, `frontend/src/i18n/en.json`, `ar.json` |
| The A3.3 review's O-1: the ClickFunnels setup step names Replace secret | `frontend/src/features/integrations/FormsTab.tsx`, `frontend/src/i18n/en.json`, `ar.json` |
| Contract and client types | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| Tests:<br>• `test_gohighlevel_contract.py` (18);<br>• `test_gohighlevel.py` (A42-01 to A42-17);<br>• the conformance subjects `gohighlevel` and `synthetic_gohighlevel`;<br>• every registered-provider list: `test_connector_contracts`, `test_connection_providers`, `test_connector_instagram_login`, `test_provider_catalog`;<br>• the rule count;<br>• head `0043`;<br>• the frontend card (5 cases) and the ClickFunnels step;<br>• the i18n sample values;<br>• journey 19's HighLevel step | `backend/tests/...`, `frontend/tests/...` |

No new dependency: Ed25519 uses `cryptography` (pinned 50.0.2). Nothing calls HighLevel. The live adapter's tests answer from a fake transport, and the stand-in signs with a key from a public seed.

## 2. Checks run on this workstation

The integration modules ran against the disposable PostgreSQL `tracking-021-test` on 127.0.0.1:55433 (committed guard; Windows reserved 55058-55157 that day, not 55433). The journeys ran on the stack `tracking-e2e-h1` (56464, 8040, 5213).

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed |
| Backend unit suite | 1,304 passed |
| `test_gohighlevel.py` (A42-01 to A42-17) | 17 passed |
| Intake and booking modules on this base: `test_gohighlevel`, `test_calendly` (its downgrade now passes through 0043), `test_bookings_crm`, `test_integration_migrations`, `test_tally`, `test_typeform`, `test_clickfunnels`, `test_form_references`, `test_continuity` | 99 passed |
| Provider lists, schema and head pins: `test_connection_providers`, `test_connector_instagram_login`, `test_tenancy` (model and migration comparison), `test_postgres`, `test_data_policy_schema`, `test_agency_export`, `test_identity_ledger_migrations`, `test_attribution_models`, `test_billing_migration`, `test_report_delivery_migration`, `test_saas_plans`, `test_agency_offboarding_migration` | 105 passed |
| `test_agency_offboarding`, `test_agency_offboarding_journey`, `test_lifecycle`, `test_identity_lifecycle`, `test_report_exports` | 58 passed |
| Mutation check (`mutations_a42.py`). 18 mutants over:<br>• the key-to-provider binding and the stand-in key's switch;<br>• the read ordering and the per-delivery rows;<br>• won in the place of the stage;<br>• the uninstall;<br>• the re-serialization;<br>• the no-show, a throttle's 503, the unknown deleted appointment and another location's object;<br>• the taken location on creation and on turning on, and the absent secret;<br>• the refused agency install;<br>• the unique index, the `provider_ref` trigger and the downgrade guard | 18 of 18 caught. The first run left one survivor, an agency install accepted when its answer also names a location; the fake gained that answer and the contract test refuses it, and the rerun caught it |
| Frontend `api:check`, `typecheck`, `lint`, `build`, `build:check` | Passed (no secret in the build) |
| Frontend unit suite | 853 passed (5 new HighLevel cases, the ClickFunnels step assertion) |
| Journey 19, with the HighLevel step | Passed in Chromium and Firefox |
| Journey 10 (accessibility) | All 22 cases passed in Chromium; the four collect-pages cases, which hold the Bookings tab, passed in Firefox |

## 3. Failures found and fixed during the unit

| Failure | Found by | Fix |
|---|---|---|
| The conformance kit allowed intake only for the forms and bookings families | The declaration checks | The kit accepts the `crm` family and checks it with `check_crm` |
| A refused agency install was read as a redirect with `result` | A42-02 | The test reads the documented `error=account_unavailable` |
| The i18n test had no sample values for `{events}`, `{stage}` and `{action}` | The frontend unit suite | Sample values added |
| An agency (Company) token whose answer also named a location was refused only because the fake left `locationId` out | The mutation check ("an agency install is accepted" survived) | The fake answers that shape too, and the contract test refuses it by its `userType` |

## 4. Not run here

- **The full integration suite.** Memory on this workstation stopped it during unit A3.0 (D-125). Every module this unit touches ran above, and Claude runs the full suite during the review (D-131).
- **The owner's live check.** Deferred without spending (D-133 (3)); the guide is ready.

## 5. Limits

- **Signed bytes.** HighLevel does not say whether it signs the raw body or a re-serialization; Connect tries both and records the basis that matched. The live check records which one HighLevel uses.
- **Event shapes.** The read-through makes Connect independent of the event's own fields beyond `type`, `locationId` and the object ID, so the published examples' `"type": "AppointmentCreate"` on Update and Delete does no harm.
- **Stage time.** A deal's stage time is when Connect read it: HighLevel's events carry no change time.
- **Scopes.** The event pages do not name the scopes of the subscriptions; the live check records the scopes the app needs.
