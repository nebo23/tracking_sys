# Spec 021-A3.0: evidence for one-time form references

Date: 2026-12-01, Africa/Cairo. Authority: D-129 (the token-free route, built before A3.2), with D-130 and D-131 recorded in the same unit. Branch: `codex/spec-021a30-form-references` from `main` at `2e8643e` (PR 31 merged), with the Wave B and Wave C preparation (`542e681`, D-127) merged in. Facts and contract: [fact sheet](fact-sheet-021-a3-0-form-references.md). Owner checks: [Tally](../../docs/engineering/live-checks/tally.md) and [Cal.com](../../docs/engineering/live-checks/cal-com.md) live-check guides.

## 1. What changed

| Change | Files |
|---|---|
| The issue route `POST /collect/v1/{public_key}/continuity-references`, its CORS grant and the one-time reference (`tsr_`, 60 minutes, at most 10 open per subject and tool); redemption with a named reason | `backend/app/api/continuity.py`, `backend/app/api/public_cors.py`, `backend/app/services/continuity.py`, `backend/app/models/continuity.py` |
| Tally reads only `ts_ref` and creates the lead in the redemption's transaction; Cal.com links a booking through `responses.ts_ref`; a token in these tools' fields is never read; `admit()` takes a resolved subject (`ResolvedEnvelope`) | `backend/app/services/integrations.py`, `backend/app/integrations/bookings.py`, `backend/app/collection/contract.py`, `backend/app/services/collection.py` |
| Migration `0039_form_references` (destination and reason checks only) and the delivery reasons | `backend/migrations/versions/0039_form_references.py`, `backend/app/models/integrations.py` |
| Provider rules of `tally.webhooks` and `calcom.webhooks` name the reference | `backend/app/privacy/providers.py` |
| Tracker 0.8.0: `continuityReference(destination)` | `packages/tracker-js/src/tracker.js`, `README.md`, `package.json`, `package-lock.json`, `examples/install.js` |
| The Forms and Bookings setup dialogs name `ts_ref` and the tracker call, in English and Arabic; the install snippets name tracker 0.8.0 | `frontend/src/features/integrations/FormsTab.tsx`, `BookingsTab.tsx`, `frontend/src/features/tracking/rules.ts`, `frontend/src/i18n/en.json`, `ar.json` |
| Contract and client types | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| Tests: `test_form_references.py` (R0-01 to R0-10), the Tally and Cal.com parser cases, the tracker's `form-references.test.js`; booking link tests that used a token in a Cal.com field now use the signed contract's body token; head 0039 | `backend/tests/...`, `packages/tracker-js/test/...`, `frontend/tests/...` |
| Records: D-129 to D-131, the tracker, the Wave C status, the A2 design section 8, guides | `AGENTS.md`, `docs/planning/decisions.md`, `specs/021-growth-backlog/...`, `docs/engineering/...` |

No new dependency; nothing calls Tally, Typeform or Cal.com.

## 2. Checks run on this workstation

Disposable PostgreSQL `tracking-021-test` on 127.0.0.1:55433 (the committed integration guard, unchanged); frontend journeys on the stack `tracking-e2e-h1` (56464, 8040, 5213). Node 24.17.0.

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed |
| Backend unit suite | 1,246 passed |
| New unit cases fail at `2e8643e` (the parsers read `ts_subject`) | `test_calcom_events_keep_only_booking_fields`, `test_calcom_reads_only_a_one_time_reference_never_a_token`, `test_only_the_form_submission_time_and_hidden_reference_are_read` fail there and pass here |
| `test_form_references.py`, `test_tally.py` | 10 and 8 passed |
| `test_bookings_crm`, `test_continuity`, `test_collection` | 84 passed |
| Migration, policy and purge modules (`test_postgres`, `test_data_policy_schema`, `test_agency_offboarding_migration`, `test_identity_ledger_migrations`, `test_attribution_models`, `test_billing_migration`, `test_report_delivery_migration`, `test_saas_plans`, `test_integration_migrations`) | 52 passed |
| `test_agency_export`, `test_lifecycle`, `test_identity_lifecycle`, `test_agency_offboarding` | 44 passed |
| `test_tracker_journey` (real Chromium, tracker 0.8.0) | 3 passed |
| Full integration suite, 15 batches of at most about 70 cases on one fresh database | Batches 1 to 7 passed (426 passed, 7 skipped: `test_access_api` to `test_connector_youtube_live` in alphabetical order). Batch 8 was stopped by Claude Code while it ran, because the workstation fell to about 1.5 GB of free memory; batches 8 to 15 were not run here (see section 4). Every module this unit touches ran in the targeted rows above |
| Mutation check (`mutations_a30.py`, 15 mutants over the issue checks, the cap, redemption, the parsers, the CORS route and the downgrade guard) | 15 of 15 caught |
| Tracker unit tests | 79 passed (3 new) |
| Tracker browser tests (Chromium and Firefox) | 50 passed |
| Frontend `api:check`, `typecheck`, `lint`, `build`, `build:check` | Passed (no secret in the build) |
| Frontend unit suite | 831 of 832 passed in the full run; the failing A1-11 focus case (`connections.test.tsx`, a file this unit does not touch) passed twice when its file ran alone, as noted in earlier reviews (O-4) |
| Journeys 19 (integrations, with the Tally setup step naming `ts_ref`) and 10 (accessibility) | Passed in Chromium (23) and Firefox (1 and 22) |

## 3. Failures found and fixed during the unit

| Failure | Found by | Fix |
|---|---|---|
| A heredoc turned the escape `\n` of a new test value into a line break | Unit collection | The value was written with the editor |
| `r0_08` issued its reference through the consent helper, which the disabled source refuses | `test_form_references.py` | The case issues with the subject token it already holds |

## 4. Not run here

- Batches 8 to 15 of the full integration suite (`test_connectors` to `test_whatsapp`), stopped for low memory and not restarted, as D-125 provides; Claude runs the full suite during the review (D-131). The modules of those batches that this unit touches (`test_continuity`, `test_data_policy_schema`, `test_form_references`, `test_integration_migrations`, `test_lifecycle`, `test_postgres`, `test_saas_plans`, `test_tally`, `test_tracker_journey`) passed in the targeted runs.
- The owner's live checks (a Tally account and the owner's Cal.com account with a public HTTPS tunnel; see the guides).
- A real-browser journey through a third-party form: the tools are not called; the tracker's real-browser journey and the CORS preflight case cover the new public route.

## 5. Limits

- A reference in an address can be copied; the first submission within its window creates the one lead association, and nothing else is reachable with it.
- A delivery later than 60 minutes after the reference was issued records `reference_expired` and no lead.
- Typeform consumes the reference from unit A3.2 on (`form_response.hidden.ts_ref`).
