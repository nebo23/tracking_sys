# Spec 021-A3.2: evidence for Typeform forms

Date: 2026-12-01, Africa/Cairo. Authority: D-122 (GP-02, WA-2 and WA-12 approved as recommended) with the one-time form reference of D-129. Branch: `codex/spec-021a32-typeform`, stacked on unit A3.0 (`codex/spec-021a30-form-references`, PR 32, head `768d146`), because its migration `0040_typeform_forms` follows A3.0's `0039_form_references` and Typeform redeems A3.0's references. Facts and contract: [fact sheet](fact-sheet-021-a3-2-typeform.md). Owner check: [live-check guide](../../docs/engineering/live-checks/typeform.md).

## 1. What changed

| Change | Files |
|---|---|
| The live adapter `typeform` (OAuth, `/me`, forms, webhooks, no stream) and its stand-in `synthetic_typeform`; the capability flag `intake`; the manifest family `forms` | `backend/app/connectors/typeform.py`, `synthetic_typeform.py`, `contracts.py`, `manifest.py`, `backend/app/api/connectors.py` |
| Typeform sources: the forms list, Connect-registered webhooks with sealed secrets, the token refresh in its own transaction, removal on disable, the disconnect hook | `backend/app/services/typeform_forms.py`, `backend/app/services/integrations.py`, `backend/app/services/connectors.py`, `backend/app/api/integrations.py` |
| The Typeform callback (raw-body signature, the response token, `hidden.ts_ref`, 410 for a retired source) and its 256 KiB body bound; the shared form-lead step of Tally and Typeform | `backend/app/services/integrations.py`, `backend/app/api/integrations.py`, `backend/app/api/middleware.py` |
| Migration `0040_typeform_forms`, models, data policy, export columns, provider rules `typeform.oauth_api` and `typeform.webhooks`, settings and `.env.example` | `backend/migrations/versions/0040_typeform_forms.py`, `backend/app/models/...`, `backend/app/data_policy.py`, `backend/app/services/agency_exports.py`, `backend/app/privacy/providers.py`, `backend/app/config.py`, `.env.example` |
| The Typeform card of the Forms tab, the forms offer of the connect dialog and its return to the Forms tab, English and Arabic | `frontend/src/features/integrations/FormsTab.tsx`, `BookingsTab.tsx`, `frontend/src/features/connections/ConnectDialog.tsx`, `ConnectionCompletePage.tsx`, `pendingConnection.ts`, `providers.ts`, `frontend/src/api/integrations.ts`, `frontend/src/i18n/en.json`, `ar.json` |
| Contract and client types | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| Tests: the conformance subjects and the kit's forms check, the adapter and intake contract, `test_typeform.py` (T2-01 to T2-08), the catalog lists, head 0040, the frontend card, journey 19's Typeform step with the stand-in helpers | `backend/tests/...`, `frontend/tests/...` |

No new dependency; nothing calls Typeform.

## 2. Checks run on this workstation

Disposable PostgreSQL `tracking-021-test` on 127.0.0.1:55433 (committed guard). Journeys on the stack `tracking-e2e-h1` (56464, 8040, 5213), which now sets `TRACKING_INTEGRATIONS_PUBLIC_ORIGIN` to its API. Node 24.17.0.

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed |
| Backend unit suite | 1,262 passed (12 Typeform contract cases, the conformance subjects `typeform` and `synthetic_typeform`) |
| `test_typeform.py` | 8 passed (T2-02 with the non-forms connection case added after the mutation check) |
| Migration, policy and form modules (`test_postgres`, `test_data_policy_schema`, `test_agency_offboarding_migration`, `test_identity_ledger_migrations`, `test_attribution_models`, `test_billing_migration`, `test_report_delivery_migration`, `test_saas_plans`, `test_integration_migrations`, `test_tally`, `test_form_references`) | 70 passed |
| `test_connectors`, `test_connection_providers`, `test_agency_export`, `test_agency_offboarding`, `test_continuity` | 59 passed and 5 passed (the catalog test after adding Typeform to its lists) |
| `test_connector_sync`, `test_lifecycle`, `test_agency_closure` | 39 passed |
| Mutation check (`mutations_a32.py`, 11 mutants) | 10 caught. One survives by design: without the response-token check, a retried response still records nothing new, because its delivery row has the same unique key, its reference was already used and its event ID is derived from the source and the token. "A forms connection is not required" first survived; T2-02 now checks that a connection of another family lists no forms and binds no source, which catches it |
| Frontend `api:check`, `typecheck`, `lint`, `build`, `build:check` | Passed (no secret in the build) |
| Frontend unit suite | 836 passed (4 new Typeform cases) |
| Journeys 19 (with the Typeform step: connect, choose a form, signed responses), 10 (accessibility) and 14 (connections) | Passed in Chromium and Firefox |

## 3. Failures found and fixed during the unit

| Failure | Found by | Fix |
|---|---|---|
| Creating a source waited three seconds and answered 503: the request's insert holds a KEY SHARE lock on its connection through the new foreign key, and the token step asked for FOR UPDATE | `test_typeform.py` | The token step takes FOR NO KEY UPDATE |
| Responses dated three hours ahead were refused by the 004 admission | `test_typeform.py` | The test dates responses a minute ago |
| The message-format test had no sample value for `{option}` | `i18n.test.ts` | The sample value was added |

## 4. Not run here

- The full integration suite: the workstation's memory stopped it during unit A3.0 (D-125); every module this unit touches ran above, and Claude runs the full suite during the review (D-131).
- The owner's live check: it needs a Typeform OAuth app, a paid Typeform plan (spending, asked separately) and the owner's approval of the webhook write (D-120 (4)).

## 5. Limits

- `GET /me` fields are not stated by Typeform: the adapter takes `user_id` or `account_id` and otherwise refuses the connect; the live check records the shape.
- Forms in the EU Responses Data Center are refused.
- Typeform states no token revocation: a disconnect destroys Connect's copy, and the owner removes the app in Typeform.
