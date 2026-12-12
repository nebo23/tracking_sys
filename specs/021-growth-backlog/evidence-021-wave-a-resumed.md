# Spec 021 Wave A resumed: evidence (D-143)

This branch is `codex/spec-021a-wave-a-resumed`, started from `main` at `644d9c3` (migration head `0050_salla_commerce`). Its [PR 55](https://github.com/nebo23/tracking_sys/pull/55) carries the whole batch: A5 ManyChat, A6.4 Paymob reads and the check of the Kashier gate (W7). Under D-143 (3) the owner reviewed it once, and the owner merged it at `550ec1d` on 2026-12-12 (D-145). The merge's tree equals the tree of the pull request's head `29d599e`; section 7 records the full verification of that tree.

Everything ran on this workstation on 2026-12-11 and 2026-12-12 against synthetic providers:

- Integration cases ran on the disposable PostgreSQL 18.6 of the Compose project `tracking-wa-test` (127.0.0.1:55433), in sequential batches because memory is limited.
- Journeys ran on the disposable stack of `frontend/tests/browser/support/stack.ts`.
- No test, migration or command touched the native `tracking_sys`, the owner's `.env` or the owner's local run.
- No provider was called, no payment was made and no dependency was added.
- `npm ci` in `packages/tracker-js` installed the package's locked development dependency (Playwright 1.64.1) into its ignored `node_modules`. The tracker's browser tests used the Playwright 1.64.1 browsers already installed for the frontend, through a local link inside that ignored folder.

## 1. Commits

| Commit | Content |
|---|---|
| `7d50338` | D-143, the A6.4 and A5 fact sheets |
| `26133cb` | A6.4: the Paymob read key, the lookup by transaction or order ID, the card, the live-check guide |
| `a4ad527` | Journey 19 waits for the provider list before Continue (a race that load exposed) |
| `1e58fe8` | A5 backend: migration `0051_manychat_referrals`, the issued key, the intake, deduplication, the report, retention, export, purge and data policy; the contract and client types |
| `c59fb71` | A5 interface and tracker 0.10.0: the ManyChat tab, `continuityReference("manychat")`, the docs and the live-check guide |
| `57cfc3a` | The execution tracker and the closure addendum |
| `e961632` | Two test expectations corrected (section 3); journey 10 checks the ManyChat tab |
| `bb36ca4` | This evidence, the A5 fact sheet's journey line and the tracker's link to it |
| `910f2e8` | The README line and the local live guide's links to the ManyChat and Paymob reads guides (the reviewed head) |
| `613ac28` | D-144: the lookup holds no lock while Paymob answers (section 6) |
| The commit after it | D-144's records, this section 6 and the corrected pull request body |

## 2. What each unit proves

### A5 ManyChat (`1e58fe8`, `c59fb71`)

- **The retry property.** `test_a5_02` sends one referral, then:
  - the same body;
  - another body with the same `event_key` and a fresh reference;
  - the body again after the delivery rows are deleted.

  The result is one referral, one lead and, after 008-B settles, exactly one lead conversion; the second reference stays open. `test_a5_03` sends four concurrent repeats: one `applied` and three `duplicate`.
- **Mutation.** With the duplicate check of the referral insert removed, both tests fail: `test_a5_02` gets an extra applied delivery with `reference_used`, and `test_a5_03` gets four `applied`. The service was restored, and both pass.
- **Tenant isolation.**
  - `test_a5_06`: agency A's key on agency B's path and the reverse, unknown keys and malformed keys all get the same 401 and store nothing.
  - `test_a5_09`: the same `event_key` at agency B is counted apart, a viewer of the client reads the report, and another agency's owner is refused.
  - `test_a5_04`: another client's reference is unknown.
- **The gate.** `test_a5_07`: the callback answers 503 before any lookup in three cases: with the setting off, with the stale rule of `main`, and with an overdue review. Journey 19 switches the setting on in the disposable stack and shows the same refusal in the dialog and at the callback.
- **Data.**
  - `test_a5_12` reads six tables and finds no key, event key, reference, token or extra field.
  - `test_a5_10`: a referral 396 days old is deleted, and its `event_key` is then accepted again.
  - `test_a5_11`: the downgrade is refused while ManyChat state exists.
- **Accessibility.** Journey 10 finds no serious or critical accessibility finding in either browser on the ManyChat tab or in its add dialog showing errors.
- **Provider facts.** Not verified: ManyChat's help center refused automated reading, so the provider rule stays stale ([fact sheet](fact-sheet-021-a5-manychat.md), section 2).

### A6.4 Paymob reads (`26133cb`)

See the [fact sheet](fact-sheet-021-a6-4-paymob-reads.md). The coverage is:

- 35 reader unit cases;
- 12 lookup and 22 callback integration cases: both arrival orders count once, an account mismatch, test mode, a missing record, a refused key, and a provider failure followed by a retry;
- since D-144, 8 more lookup cases (20 in all): nothing is locked while Paymob answers, and a change made meanwhile discards the answer (section 6);
- the card in English and Arabic;
- journey 19's step that saves a read key and shows that lookups are off in the stack.

### W7 Kashier gate: blocked on evidence

The owner's test-mode values have not arrived. They were checked for on 2026-12-11 in the conversation, on `main` at `644d9c3` and in the Kashier records, so no W7 code is written. Section 3 of the [Kashier fact sheet](fact-sheet-021-a6-3-kashier.md) needs these values, all still missing:

1. `data.amount` exactly as written in the payment's and in the refund's webhook record, with `event`, `data.status`, `data.currency` and `data.signatureKeys`;
2. each record's `mode`;
3. whether the partial refund had a record, and whether its payload carries the payment's `kashierOrderId` and `merchantOrderId` with its own `transactionId`;
4. the order read's `amount`, `totalCapturedAmount` and `totalRefundedAmount`, and for each entry of `transactions[]` its `operation`, `status` and `amount` and whose `transactionId` it is;
5. whether the test and live Payment API Keys differ (yes or no, never the keys).

**Consequence.**

- Every verified Kashier success stays `not_posted` with `amount_unit_unconfirmed`.
- No Kashier revenue evidence intake exists.
- Payments received while the gate is closed may never be counted.

The planned 123.45 EGP payment and 23.45 EGP refund are a plan, not a result.

At `910f2e8`, `test_kashier.py` (11 integration cases) and `test_kashier_contract.py` (94 unit cases) pass:

- `test_a63_03` delivers a signed sale of 125 and a refund of 25, then repeats the sale twice. It finds four `not_posted`/`amount_unit_unconfirmed` diagnostics, no revenue evidence and an empty ledger. The stored rows have no amount column and contain none of the delivery's texts.
- `test_a63_04` finds nothing posted for test-mode, pending, failed and unsigned events.

## 3. Checks of the batch at `910f2e8`

The application code of `910f2e8` is the code of `c59fb71`. Commits between them change only records and tests. Every check below ran on that code, with the test files of `e961632`. The D-144 correction at `613ac28` changes application code; its checks are in section 6.

| Check | Result |
|---|---|
| Backend unit suite (`pytest -m "not integration"`), including the OpenAPI snapshot test `test_contract.py` | 1,752 passed in 58 s |
| `ruff check`, `ruff format --check` | Passed; 483 files already formatted |
| Integration suite on the disposable PostgreSQL, eight sequential batches, 1,121 cases | First run: 1,106 passed, 13 skipped, 2 failed (below). Both failures were corrected in `e961632`, and their two modules were rerun: 19 passed |
| Tracker journeys with browsers (`test_tracker_journey.py` with `TRACKING_RUN_BROWSER_TESTS=1`) | 3 passed (the 3 cases that the batch run skipped) |
| Alembic | One head, `0051_manychat_referrals`; the disposable database is at that head (`alembic heads`, `alembic current`). The upgrade runs in every integration fixture, and the downgrade guards run in their own cases |
| Ledger deduplication and two-agency isolation | Ran within the integration suite: `test_a5_02`, `test_a5_03`, `test_a5_06` and `test_a5_09`; `test_paymob_reads.py` (both arrival orders count once, account mismatch); `test_acceptance_journey.py` (019-A, two agencies); `test_ledger_persistence.py`; `test_form_references.py` |
| `npm run api:check` | The contract types match `contracts/openapi.json` |
| Frontend unit (`vitest run`) | 45 files, 966 passed |
| `npm run typecheck`, `npm run lint` | Passed |
| `npm run build`, `npm run build:check` | Built, with Vite's existing notice about chunks larger than 500 kB; the bundle check found no secret, key, token or backend setting |
| Tracker package (`packages/tracker-js`) | 79 unit cases and 50 browser cases (Chromium and Firefox) passed |
| Journey 10, accessibility | 22 passed in Chromium, 22 passed in Firefox |
| Journeys 18 (tracking) and 19 (integrations) | 2 passed in Chromium, 2 passed in Firefox |
| Journeys 28 (stores, which opens the Payments tab) and 30 (019-A acceptance, which uses the tracker helper) | 4 passed in Chromium, 4 passed in Firefox |

The two failures of the first run:

- `test_data_policy_schema.py::test_migrated_schema_matches_registry` expected 116 tables and found 117. The registry already listed `manychat_referrals` (no registry problem was reported); only the table-count pin had not been updated for `0051`.
- `test_gohighlevel.py::test_a42_05` searched a text dump of `crm_deals` for the event's value `900`. It found the value inside a stored time (`...57.873900`). The defect is in the test and comes from `main`: any run whose microseconds contain `900` fails it. The dump now leaves out identifiers, times and the keyed deal digest, and the check of the remaining columns is unchanged.

## 4. Security review

The new routes and services were read again for this pull request.

**ManyChat**

- The callback compares the key with every live key in constant time and answers one 401 for every failure, after the gate and the rate limits.
- The source's routes require an Owner or Admin of the client, and the report requires `client:read`.
- The key is issued with `secrets.token_urlsafe`, shown once, sealed and never logged. The interface keeps it out of the query cache (`gcTime: 0`, tested).
- The stored row holds no subscriber data, and the digest is keyed with the application secret.

**Paymob reads**

- The read key is sealed with its own purpose, so it never verifies a callback.
- A lookup records only through the callback's mapping and the D-070 parent check, under the client's revenue lock.
- Paymob is read while no lock is held, and the answer is recorded only after the rechecks of section 6.

This reading missed one defect, which the review of `910f2e8` found: the lookup held the agency lock while Paymob answered. It is corrected under D-144 (section 6). The same pattern remains in the merged `PaymentReconciler` and is reported, not changed.

## 5. Not run, skipped or open

- **Live provider checks: none ran.** Nothing was checked against ManyChat, Paymob (reads or callbacks), Kashier test mode, the Stripe or Whop sandboxes, Calendly, Cal.com, Tally, Typeform, ClickFunnels, HighLevel or the Instagram public profiles. The guides are listed in [live-tests-wave-a.md](live-tests-wave-a.md).
- **Skipped measurement cases (10).** These cases record timings and run only with their flags; none is a functional check:
  - BV19: 3 cases;
  - AV16: 3 cases;
  - T18: 1 case;
  - W4: 1 case;
  - W1: 1 case;
  - the 006/007 review measurement: 1 case.
- **Mutation.** Only the A5 duplicate check was mutated; no mutation run was made for A6.4.
- **Other journeys.** Journeys 1 to 9, 11 to 17, 20 to 27 and 29 were not rerun. This batch changes no screen they visit: only journeys 10, 19 and 28 open the Integrations page, and 18 and 30 use the tracker.
- **ManyChat provider facts** are unverified (section 2), so the A5 gate stays closed.
- **W7** is not built (section 2).
- **Migration 0051 is unmerged**, and the native `tracking_sys` stays at its current revision. The planned B2.2 Zid preparation (`codex/spec-021b22-zid`) also names `0051_zid_commerce`; whichever unit merges second renumbers its migration.

## 6. Review correction (D-144, 2026-12-12)

**Finding.** The review of this pull request at `910f2e8` found that `PaymobLookup.run` took the agency row `FOR UPDATE` before reading Paymob, and the request's transaction already held the actor's user and session rows from authentication. Every change of the agency, and every request of the same user, therefore waited for Paymob and failed after the 3-second lock timeout. This contradicted the approved contract, whose calls are "made before any lock".

**Correction (`613ac28`).**

- The lookup route takes no request transaction. The new dependency `browser_token` applies the same cookie, Origin and CSRF checks as `browser_identity`, documents the same inputs, and passes the session token to the service.
- A first transaction authenticates the session, runs every refusal that needs no call in the documented order, and applies the rate limit; then it commits.
- Paymob is read outside any transaction.
- A second transaction authenticates the session again. Under the agency lock, it requires:
  - the same actor and membership, with the Owner or Admin role;
  - the active client and the active source;
  - the same read key version, region and declared live integration IDs.

  Otherwise Paymob's answer is discarded with 403, 409 `source_inactive` or 409 `source_changed`, and nothing is recorded or audited.
- The record is made under the client's revenue lock, as before. Deduplication of callbacks and lookups, the D-070 parent check, the rate limit and the audit of completed lookups are unchanged.
- The contract's 409 description names `source_changed`, and the interface explains it in English and Arabic.

**Regressions.** `test_a64_13` to `test_a64_15` in `backend/tests/integration/test_paymob_reads.py` add 8 cases. A synthetic Paymob transport waits on a `threading.Event` at the transaction read; the test releases it in `finally` and joins the thread.

- `a64_13`: an unrelated change (renaming another client of the agency) finishes while Paymob holds its answer. It runs twice: by another manager, and by the same Owner in a second session. The lookup then records the sale once.
- `a64_14`: one of five changes is made during the wait:
  - disabling the source;
  - adding a live integration ID while keeping the transaction's own;
  - replacing the read key;
  - lowering the actor's role from Admin to Analyst;
  - archiving the client.

  Each discards the answer: no evidence row, no callback diagnostic, no `payment_source.reconciled` audit and no revenue. A later lookup records the sale once.
- `a64_15`: the route keeps the browser checks. A missing cookie, a wrong CSRF token, a wrong Origin and an `Authorization` header are refused before any call to Paymob.

**At the reviewed code.** These cases ran on an extracted copy of `910f2e8` (`git archive`) with only the new test file copied in: 7 failed and 1 passed. Each of the seven lock cases failed because the change made during the wait answered 503 `temporarily_unavailable` (`database_operation_failed`, the lock timeout) instead of 200. `a64_15` passed, because those checks already existed.

**Checks at `613ac28`** (disposable PostgreSQL 18.6, 2026-12-12):

| Check | Result |
|---|---|
| `test_paymob_reads.py`, `test_paymob.py`, `test_payment_delivery_counts.py`, `test_stripe.py`, `test_whop.py` (lookups, callbacks, delivery counts and the payment routes) | 82 passed, 1 skipped (the W1 measurement) |
| `test_ledger_persistence.py`, `test_revenue_evidence.py`, `test_revenue_imports.py`, `test_revenue_identity.py` (ledger deduplication) | 29 passed |
| `test_tenancy.py`, `test_access_api.py`, `test_lock_order.py`, `test_auth.py`, `test_auth_review_regressions.py`, `test_acceptance_journey.py` (tenancy, browser authentication, lock order and the two-agency acceptance case) | 118 passed |
| Backend unit suite, including the OpenAPI snapshot test | 1,752 passed |
| `ruff check`, `ruff format --check` | Passed |
| `contracts/openapi.json` | One line changed: the 409 description of the lookup. Security and parameters are unchanged |
| Frontend unit (`vitest run`), `typecheck`, `lint`, `api:check` | 967 passed (one new case for `source_changed`); passed; passed; match |
| Journey 19 (a real browser's cookie and CSRF token reach the lookup route, which answers the stack's closed gate) | Passed in Chromium and in Firefox |

**Not rerun at `613ac28`:**

- The full integration suite: only the modules above.
- The other journeys and the tracker suites: this correction changes no screen they visit and no tracker code.

**Same pattern elsewhere, not changed.** The merged `PaymentReconciler.run` (the Stripe and Whop read-backs of PR 38 and PR 41) also takes the agency lock before reading the provider, although its comment says "The reads happen before any lock". It is outside this pull request's units and is reported for a separate decision.

This correction followed in its own pull request under D-145: see [its evidence](evidence-021-a6-reconciler-lock.md).

## 7. Complete checks of the merged tree (D-145 (6), 2026-12-12)

Section 6 lists what was not rerun after the D-144 correction. The owner asked for the complete run, and it was made on `29d599e`, the head of this pull request. Its tree is the tree of the merge `550ec1d` (`f88aa9e`), so the results describe `main`.

| Check | Result |
|---|---|
| Full integration suite, 17 sequential batches on the disposable PostgreSQL 18 | 1,119 passed, 10 skipped, 0 failed. The tracker's browser cases are among the passed ones |
| Backend unit suite, including the OpenAPI snapshot | 1,752 passed |
| `ruff check`, `ruff format --check` | Passed |
| Frontend unit (`vitest run`) | 45 files, 967 passed |
| `typecheck`, `lint`, `api:check` | Passed; passed; match |
| `build`, `build:check` | Passed; 164 files checked, no secret found |
| Tracker package | 79 unit cases and 50 browser cases (Chromium and Firefox) passed |
| Frontend journeys 01 to 31, Chromium | The result of the first run was not in PR 56; it is recorded here with the next change (D-145 (1)). 73 of 74 cases passed. Journey 21 failed because its test data had aged: the stand-in ad account's clock stops on 2026-11-10, and the journey read its spend in the last 30 days. The corrected journey passed, and the application was right ([B2.2 evidence](evidence-021-b2-2-zid.md), section 4) |
| Frontend journeys 01 to 31, Firefox | The same: 73 of 74 passed, with the same failure of journey 21 and the same correction |

**Skipped (10).** Every skipped case records a measurement and runs only when its flag is set; none is a functional check:

| Cases | Flag |
|---|---|
| `test_attribution_report_bounds.py` (3), `test_crm_refusals.py` (1), `test_payment_delivery_counts.py` (1) | `TRACKING_REPORT_MEASURE` |
| `test_attribution_store.py` (3) | `TRACKING_ATTRIBUTION_MEASURE` |
| `test_commerce_scale.py` (1) | `TRACKING_COMMERCE_MEASURE` |
| `test_review_006_007.py` (1) | `TRACKING_REVIEW_MEASURE` |

The repository has no CI workflow, so GitHub ran no check.
