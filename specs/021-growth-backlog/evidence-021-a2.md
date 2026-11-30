# Spec 021-A2: evidence for installation checks and source continuity

Date: 2026-11-30, Africa/Cairo. Authority: D-116 (A2.0 and the A2 packet, recorded on `main` with this unit), D-120 and D-122, which approved GP-03 (H-02) and H-01 as recommended. Branch: `codex/spec-021a2-hybrid-attribution`, the D-116 preparation `3979092` brought up to date with `main` at `ef16cf9` in `81507b2` (conflicted planning files take `main`'s versions; the six A2 packet files are kept). Facts: [fact sheet](fact-sheet-021-a2.md). Contract as built: [design](design-021-a2-hybrid.md) section 7.

## 1. What changed

| Change | Files |
|---|---|
| Probe and continuity tables, migration `0037_installation_continuity` (purge function with the two tables first, grants, guarded downgrade) | `backend/app/models/continuity.py`, `backend/migrations/versions/0037_installation_continuity.py` |
| Probe creation, reading and intake; continuity issue, redemption (for A4.1) and removal | `backend/app/services/continuity.py`, `backend/app/api/continuity.py` |
| Withdrawal or denial of attribution and erasure delete a subject's handoffs | `backend/app/services/collection.py` |
| Lifecycle deletion one hour after a row ends; data policy rows (D-122); public CORS for the two routes | `backend/app/services/lifecycle.py`, `backend/app/data_policy.py`, `backend/app/api/public_cors.py` |
| Tracker 0.7.0: `installationProbe(capability)` and the opt-in Calendly listener | `packages/tracker-js/src/tracker.js`, README, example, version pins |
| Install dialog: configuration states, exact site comparison, uncovered link destinations, probe, own observations, support summary, Framer, Webflow and WordPress guides, the no-social-account route | `frontend/src/features/tracking/InstallChecks.tsx`, `rules.ts`, `SourcesCard.tsx`, `api/tracking.ts`, `styles/app.css`, `i18n/en.json`, `i18n/ar.json` |
| Contract and client types | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| Head 0037 and two more tables in the head-dependent tests; a probe and a handoff in the offboarding fixture | `backend/tests/...` |

No new dependency. No provider was called and no provider account was used.

## 2. Checks run on this workstation

Disposable PostgreSQL: the Compose project `tracking-021-test` on 127.0.0.1:55433 (the committed integration guard, unchanged), recreated at the start. Browser journeys: the disposable stack `tracking-e2e-h1` (56464, 8040, 5213) through `run_journeys.py`, Playwright 1.64.1 browsers.

| Check | Command | Result |
|---|---|---|
| Backend lint and format | `ruff check .`, `ruff format --check .` | Passed |
| Backend unit suite | `pytest -m "not integration"` | 1,220 passed |
| A2 integration module | `tests/integration/test_continuity.py` | 9 passed (A21-01 to A21-03, A22-01 to A22-03, and the 0037 downgrade guard) |
| Migration, policy and purge modules | `test_postgres`, `test_data_policy_schema`, `test_agency_offboarding_migration`, `test_identity_ledger_migrations`, `test_attribution_models`, `test_billing_migration`, `test_report_delivery_migration`, `test_saas_plans` | 46 passed |
| Collection, lifecycle, identity and offboarding modules | `test_collection`, `test_lifecycle`, `test_identity_lifecycle`, `test_agency_export`, `test_agency_offboarding`, `test_identity` | 106 passed |
| Tracker journey through a real browser and the real API, with the probe (its JSON request is preflighted) | `test_tracker_journey.py` with `TRACKING_RUN_BROWSER_TESTS=1` | 3 passed (Chromium and Firefox) |
| Mutation check of the A2 safeguards | `mutations_a2.py` (13 mutants) | 13 caught |
| Tracker unit and browser tests | `npm test`, `npm run test:browser` | 76 passed; 50 passed |
| Frontend static and build | `typecheck`, `lint`, `api:check`, `build`, `build:check` | Passed |
| Frontend unit suite | `vitest run` | 830 passed. A1-11 (a connections focus test, unrelated to A2) failed once in the first full run, then passed alone three times and in two full runs |
| Journeys | `18-tracking` and `10-accessibility` (collect pages in English and Arabic, light and dark, and the phone width) | Passed in Chromium and Firefox |

## 3. Regressions that failed before their fix

| Defect found during A2 | Test that failed first | Fix |
|---|---|---|
| The address check's inner form submitted the install dialog's own form, so the dialog closed in a real browser (jsdom did not show it) | Journey 18 at the address check (Chromium) | A plain button runs the check |
| The checks' description list overflowed the dialog by 35 px at 390 px (its label column is `max-content`) | Journey 10, phone width (`install checks dialog at 390`) | A wrapping check list (`.a-checks`) |
| A Calendly reference with a trailing newline was accepted (Python's `$`) | `test_continuity_contract.py` | `fullmatch` |
| Two safeguards had no test of their own (a grant that lapsed without withdrawal; extra path segments in an invitee URI) | Mutants survived | `test_a22_03_an_expired_attribution_grant_never_redeems` and the reference unit cases |

## 4. Not run here

- The full integration suite (memory is low on this workstation, D-125); Claude runs it during the review.
- The other frontend journeys, which A2 does not touch.
- No owner live check yet: A2 needs no provider account. The probe can be tried on the owner's own site after the merge ([live-test checklist](live-tests-wave-a.md)). The Calendly association needs unit A4.1.

## 5. Limits that stay

- A received probe shows that the tracker file is served by the site and that the site's origin reaches the collector; it does not prove site ownership, consent handling or event storage, and an HTTP client can forge an Origin.
- A continuity handoff associates nothing until A4.1's signed Calendly webhook redeems it. Plain Calendly iframes post no events.
- The owner upgrades the native `tracking_sys` to `0037_installation_continuity` personally, only after this pull request merges.
