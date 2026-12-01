# Spec 021-A4.1: evidence for Calendly bookings and the Cal.com reconciliation

Date: 2026-12-01, Africa/Cairo.

**Authority:**
- D-122: GP-02, GP-03 with H-01, and WA-4 approved as recommended.
- D-131 for the review.

**Branch:** `codex/spec-021a41-calendly`, stacked on unit A3.3 (`codex/spec-021a33-clickfunnels`, PR 34, head `23e3281`) because PR 34 is not merged yet. That makes two unit pull requests unmerged, the D-120 limit.

**Related documents:** the [fact sheet](fact-sheet-021-a4-1-calendly.md) (facts and contract) and the [live-check guide](../../docs/engineering/live-checks/calendly.md) (owner check).

## 1. What changed

| Change | Files |
|---|---|
| The Calendly adapter and its stand-in. A `bookings` connector family: PKCE S256, rotating refresh tokens, `GET /users/me`, user-scope subscriptions created and deleted. The H1 conformance kit checks bookings connections | `backend/app/connectors/calendly.py`, `synthetic_calendly.py`, `manifest.py`, `backend/app/api/connectors.py`, `backend/app/models/connectors.py`, `backend/tests/connector_kit.py`, `backend/tests/calendly_api.py` |
| The `calendly` source:<br>• the subscription created on creation and on turning on;<br>• the subscription deleted on turning off;<br>• one active source per connection;<br>• the signature with both keys;<br>• the invitee parser and the creator check;<br>• 410 for a retired source | `backend/app/services/calendly_bookings.py`, `backend/app/services/integrations.py`, `backend/app/services/typeform_forms.py` (the shared token step takes the family), `backend/app/integrations/bookings.py`, `backend/app/api/integrations.py`, `backend/app/api/middleware.py` |
| Migration `0042_calendly_bookings`, models, the two `calendly.*` rules, the switch and settings, `.env.example` | `backend/migrations/versions/0042_calendly_bookings.py`, `backend/app/models/integrations.py`, `backend/app/privacy/providers.py`, `backend/app/config.py`, `.env.example` |
| The Calendly card of the Bookings tab:<br>• connect;<br>• receive bookings;<br>• setup;<br>• rename;<br>• turn off or on.<br><br>The connect dialog offers booking tools only, with a lead that speaks of receiving, and returns to the Bookings tab. The Bookings list keeps only Cal.com and the signed webhook. English and Arabic | `frontend/src/features/integrations/CalendlyCard.tsx`, `BookingsTab.tsx`, `frontend/src/features/connections/ConnectDialog.tsx`, `ConnectionCompletePage.tsx`, `pendingConnection.ts`, `providers.ts`, `frontend/src/i18n/en.json`, `ar.json` |
| Contract and client types | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| Tests:<br>• `test_calendly_contract.py` (9);<br>• `test_calendly.py` (C4-01 to C4-09);<br>• the conformance subjects `calendly` and `synthetic_calendly`;<br>• every registered-provider list: `test_connector_contracts`, `test_connection_providers`, `test_connector_instagram_login`, `test_provider_catalog`;<br>• the rule count;<br>• head `0042`;<br>• the `integration_sources` update privileges;<br>• the frontend card (4 cases);<br>• journey 19's Calendly step;<br>• journey 10's Bookings tab, which now opens the Calendly connect dialog | `backend/tests/...`, `frontend/tests/...` |

No new dependency. Nothing calls Calendly. The live adapter's tests answer from a fake transport.

## 2. Checks run on this workstation

The integration modules ran against the disposable PostgreSQL `tracking-021-test` on 127.0.0.1:55433 (committed guard). The journeys ran on the stack `tracking-e2e-h1` (56464, 8040, 5213). Node was 24.17.0.

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed |
| Backend unit suite | 1,282 passed |
| `test_calendly.py` (C4-01 to C4-09) | 9 passed |
| Cal.com reconciliation, the booking modules on this base:<br>• `test_bookings_crm`: 25 cases (015-D signatures, one booking through reschedule and cancellation, every order, consent and erasure links, separate identities per source);<br>• `test_review_001_015`: 12;<br>• `test_form_references`: 10, the Cal.com `ts_ref` cases of A3.0;<br>• `test_continuity`, `test_typeform`, `test_tally`, `test_clickfunnels` | 88 passed together with `test_calendly` |
| Migration, policy and provider-list modules:<br>• `test_integration_migrations`, `test_identity_ledger_migrations`, `test_postgres`, `test_data_policy_schema`;<br>• `test_agency_offboarding_migration`, `test_billing_migration`, `test_report_delivery_migration`, `test_attribution_models`, `test_saas_plans`;<br>• `test_connection_providers`, `test_connector_instagram_login` | 60 passed |
| `test_agency_export`, `test_agency_offboarding`, `test_agency_closure_stops`, `test_lifecycle`, `test_identity_lifecycle`, `test_ad_migrations`, `test_revenue_migrations` | 88 passed |
| Mutation check (`mutations_a41.py`). 13 mutants over:<br>• the window and the signature;<br>• the creator check;<br>• the paired cancellation and the reschedule;<br>• one source per user;<br>• the app key;<br>• the subscription in the view;<br>• the deletion when turned off;<br>• the 410;<br>• the stale subscription when turned on;<br>• the `provider_ref` grant;<br>• the downgrade guard | 13 caught |
| Frontend `api:check`, `typecheck`, `lint`, `build`, `build:check` | Passed (no secret in the build) |
| Frontend unit suite | 842 passed (4 new Calendly cases) |
| Journey 19, with the Calendly step | Passed in Chromium and Firefox |
| Journey 10 (accessibility) | All cases passed in Chromium; the four collect-pages cases passed on the rerun after the fix of section 3. The collect-pages cases, which hold the Bookings tab, also passed in Firefox |
| Journey 14 (connections) | Passed in Chromium and Firefox |

## 3. Failures found and fixed during the unit

| Failure | Found by | Fix |
|---|---|---|
| The subscription's UUID was lost by the refresh of the new source | C4-01 | Flushed before the refresh |
| The runtime role may update only `name`, `status` and `updated_at` of `integration_sources` (0023), so storing the subscription failed (503) | C4-01, the database log | `GRANT UPDATE (provider_ref)` in 0042, asserted by the privilege test |
| The source view showed the subscription's UUID as `form_id` | C4-01 | `form_id` is empty for Calendly |
| The stand-in rolled back the consumption of a scripted failure along with its call, so every later call failed too | C4-05's new case | The script is consumed in its own transaction |
| Turning a source on again failed while an old subscription could not be deleted | C4-05's new case | The deletion is best effort; a subscription that is still there answers 409 at creation |
| The accessibility journey clicked the first card action of the Bookings tab, which is now Connect Calendly, and left for the provider | Journey 10 | The journey opens the Calendly connect dialog without leaving, then the sources card's own action |

## 4. Not run here

- **The full integration suite.** Memory on this workstation stopped it during unit A3.0 (D-125). Every module this unit touches ran above, and Claude runs the full suite during the review (D-131).
- **The owner's live check.** It needs a free Calendly account and an OAuth app, and creating the subscription needs the owner's approval of that write.

## 5. Limits

- **Signing key.** Calendly does not state whether a subscription that an OAuth app created with its own `signing_key` is signed with that key or with the app's key. Connect accepts both, and the live check records which one Calendly uses.
- **Disconnect.** A disconnect turns the sources off but does not delete the subscription at Calendly. Deliveries then answer 410, and Calendly disables the subscription after its 24 hours of retries. Turning a source off deletes the subscription.
- **Not read:** no-shows, routing forms and meeting recaps.
