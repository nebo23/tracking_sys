# Spec 021-A3.3: evidence for ClickFunnels opt-ins

Date: 2026-12-01, Africa/Cairo. Authority: D-122 (GP-02, WA-3 and WA-12 approved as recommended), with the one-time form reference of D-129, and D-131 for the review. Branch: `codex/spec-021a33-clickfunnels` from `main` at `fb50e13` (PR 32 and PR 33 merged). Facts and contract: [fact sheet](fact-sheet-021-a3-3-clickfunnels.md). Owner check: [live-check guide](../../docs/engineering/live-checks/clickfunnels.md).

## 1. What changed

| Change | Files |
|---|---|
| The kind `clickfunnels`: workspace and optional funnel binding, the timestamped hex HMAC with the 600-second window, the parser of `form_submission.created` and the lead through the shared form-lead step | `backend/app/services/integrations.py`, `backend/app/api/integrations.py`, `backend/app/api/middleware.py` |
| The reference destination `clickfunnels` and tracker 0.9.0 | `backend/app/services/continuity.py`, `backend/app/api/continuity.py`, `backend/app/models/continuity.py`, `packages/tracker-js/...` |
| Migration `0041_clickfunnels_forms`, models, data policy, export columns, the `clickfunnels.webhooks` rule, the switch and `.env.example` | `backend/migrations/versions/0041_clickfunnels_forms.py`, `backend/app/models/integrations.py`, `backend/app/data_policy.py`, `backend/app/services/agency_exports.py`, `backend/app/privacy/providers.py`, `backend/app/config.py`, `.env.example` |
| The ClickFunnels card of the Forms tab (add, setup, replace secret, rename, turn off or on), English and Arabic; ClickFunnels sources leave the Bookings list; tracker 0.9.0 in the install snippets | `frontend/src/features/integrations/FormsTab.tsx`, `BookingsTab.tsx`, `frontend/src/api/integrations.ts`, `frontend/src/features/tracking/rules.ts`, `frontend/src/i18n/en.json`, `ar.json` |
| Contract and client types | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| Tests: `test_clickfunnels_contract.py`, `test_clickfunnels.py` (C3-01 to C3-07), the rule count, head 0041, the tracker's ClickFunnels destination, the frontend card, journey 19's ClickFunnels step | `backend/tests/...`, `packages/tracker-js/test/...`, `frontend/tests/...` |

No new dependency; nothing calls ClickFunnels. No connector provider is added, so the registered provider lists of the tests are unchanged.

## 2. Checks run on this workstation

Disposable PostgreSQL `tracking-021-test` on 127.0.0.1:55433 (committed guard). Journeys on the stack `tracking-e2e-h1` (56464, 8040, 5213), which now switches ClickFunnels on. Node 24.17.0.

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed |
| Backend unit suite | 1,269 passed (7 ClickFunnels contract cases) |
| `test_clickfunnels.py` with `test_form_references.py` | 17 passed |
| Migration, policy and form modules (`test_postgres`, `test_data_policy_schema`, `test_agency_offboarding_migration`, `test_identity_ledger_migrations`, `test_attribution_models`, `test_billing_migration`, `test_report_delivery_migration`, `test_saas_plans`, `test_integration_migrations`, `test_tally`, `test_typeform`, `test_clickfunnels`) | 75 passed |
| `test_agency_export`, `test_agency_offboarding`, `test_continuity`, `test_lifecycle`; `test_tracker_journey` (real Chromium, tracker 0.9.0) | 49 passed; 3 passed |
| Mutation check (`mutations_a33.py`, 9 mutants over the signature, the window, the workspace and funnel binding, the switch, the parser and the downgrade guard) | 8 caught. One survives by design, as in A3.1 and A3.2: without the submission check, a repeated submission still records nothing new, because its delivery row has the same unique key, its reference was already used and its event ID is derived from the source and the submission |
| Tracker unit and browser tests | 79 and 50 passed |
| Frontend `api:check`, `typecheck`, `lint`, `build`, `build:check` | Passed (no secret in the build) |
| Frontend unit suite | 838 passed (2 new ClickFunnels cases) |
| Journeys 19 (with the ClickFunnels step) and 10 (accessibility) | Passed in Chromium and Firefox. Journey 19 failed once in Firefox at the known CRM figure ("Won, payment not matched" showed 0 after reload), after the ClickFunnels step had passed, and passed on rerun |

## 3. Failures found and fixed during the unit

| Failure | Found by | Fix |
|---|---|---|
| The message-format test had no sample values for `{event}` and `{funnel}` | Writing the frontend case | The sample values were added |

## 4. Not run here

- The full integration suite: memory on this workstation stopped it during unit A3.0 (D-125); every module this unit touches ran above, and Claude runs the full suite during the review (D-131).
- The owner's live check: ClickFunnels has no free plan (spending, asked separately).

## 5. Limits

- ClickFunnels publishes no example of a `form_submission.created` delivery; the parser takes the submission's own fields first and the envelope's second, and the live check records the real shape.
- How an opt-in page fills the hidden input `ts_ref` is not stated by ClickFunnels; the guide names the URL parameter and page-code routes, confirmed live.
- Orders, contacts and `contact.identified` are not read; orders wait for GP-04.
