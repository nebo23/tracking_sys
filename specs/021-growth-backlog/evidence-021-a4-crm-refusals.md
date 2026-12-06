# Spec 021 Wave A completion, W4: evidence for the refused CRM and booking deliveries and the keyed deal IDs

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- D-138, item 4.9 of the [completion request](wave-a-completion.md), approved as recommended.
- W4 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md).
- The [contract](contract-021-a4-crm-refusals.md), written and pushed before any code.

**Branch:** `codex/spec-021a4-crm-refusals`, stacked on W1 (`dd818d3`, PR 48) and brought up to date with `main` after PR 48 and PR 49 merged. Migration `0047_crm_deal_keys`. Its pull request is [PR 50](https://github.com/nebo23/tracking_sys/pull/50).

| Commit | Content |
|---|---|
| `4bdb7c0` | The contract: the route, the closed refusal codes, the deal key, the migration, the measurement and its stop threshold |
| `c32fe76` | Backend: the route and service, the deal key on both deal paths, migration `0047`, the export and data-policy rows, the OpenAPI snapshot and the integration cases |
| `2e954f8` | Frontend: the shared counts block, the block on each booking and CRM source row, the sentences in English and Arabic, the client types and the unit and rule tests |
| `620a7ff` | The test helper writes the deal key's domain itself, so a change of the service's domain fails |
| `bc46b8b` | The step of journey 19: a long numeric deal ID and an unreadable deal change |
| `ace87c6` | W4-10 also checks that a sibling source's counts stay its own |
| `dfd67bb` | The delivery counts and the keyed deal ID in the integrations guide |
| `bd5a380` | `main` at `9a58402` (PR 48 and PR 49) merged in; journey 19 runs W4's step, then W3's |
| `a4249c5` | The tracker row and this evidence |
| The commit that adds this row | Pull request 50 named here and in the tracker |

## 1. What changed

| Change | Files |
|---|---|
| `GET /agencies/{agency_id}/clients/{client_id}/integration-sources/{source_id}/delivery-counts`:<br>• for signed-in Owners and Admins of the agency, with access to the client (`_manager`, then `get_client`);<br>• every other caller, a source of another client or agency and an unknown source get the same `403 access_denied`; a malformed ID gets `422`;<br>• it counts the source's `integration_deliveries` rows of the last 30 days (the table's retention) by outcome, and the `ignored` and `invalid` rows by the closed reasons of `REFUSAL_REASONS`;<br>• no identifier, digest, delivery time or payload | `backend/app/models/integrations.py`, `backend/app/services/integrations.py`, `backend/app/api/integrations.py` |
| The deal key: `deal_key = keyed_identifier(matching_key, "crm_deal:v1", client_id, "deal", <ID>)`, opened under the client lock the path already holds. The signed webhook and HighLevel look up and write a deal by its key; a row stored with a plain `deal_ref` converts on its next delivery. The card-number rule no longer applies to the deal ID and still applies to the pipeline, the stage, the previous stage and the payment reference | `backend/app/services/integrations.py`, `backend/app/integrations/deals.py`, `backend/app/integrations/gohighlevel_crm.py`, `backend/app/models/crm.py` |
| Migration `0047_crm_deal_keys` (contract section 4): `deal_key` with its check, `deal_ref` nullable, `one_deal_ref`, the unique `(source_id, deal_key)`, the trigger `crm_deals_ref_guard` and the runtime role's `UPDATE (deal_key, deal_ref)`. The downgrade refuses while a keyed row exists | `backend/migrations/versions/0047_crm_deal_keys.py` |
| `DealView` drops `deal_ref`. The 017-B export keeps the column `deal_ref`, empty for a keyed deal, and excludes `deal_key`; the data-policy registry lists `deal_key` under `crm.deal` | `backend/app/api/integrations.py`, `backend/app/services/agency_exports.py`, `backend/app/privacy/data_policy.py` |
| `IntegrationDeliveryCounts`, `IntegrationOutcomeCounts` and `IntegrationDeliveryReason` in the contract, and the client types generated again | `contracts/openapi.json`, `frontend/src/api/schema.d.ts`, `frontend/src/api/integrations.ts` |
| Each source row of the Calendly, HighLevel, and booking and CRM sources cards shows Deliveries in the last 30 days: Counted, then Not counted by reason with the sentence of each code, and Not counted, no reason recorded, when the refusals exceed their named reasons. Nothing for an empty window, and the quiet line when the read fails. W1's block became one shared `CountsBlock` that the payment and integration sources fill with their own outcomes and sentences | `frontend/src/features/integrations/shared.tsx`, `BookingsTab.tsx`, `CalendlyCard.tsx`, `HighLevelCard.tsx`, `frontend/src/i18n/en.json`, `ar.json` |
| Tests | `backend/tests/integration/test_crm_refusals.py`, `crm_support.py`, and the cases named in section 4; `frontend/tests/unit/features/integrations.test.tsx`, `frontend/tests/browser/19-integrations.spec.ts` |
| Documents: the delivery counts and the deal key in the integrations guide | `docs/engineering/integrations.md` |

No table, dependency, setting, keyring or provider call is added. The native `tracking_sys` needs the owner's upgrade to `0047` after the merge and a verified backup.

## 2. The measurement (contract section 5)

The threshold was written in the contract before the run: the route ships without an index if the median of five reads is at most 0.5 s and no read exceeds 1.0 s.

| Rows in the window | Spread | Seeding | Median of five reads | Slowest |
|---|---|---|---|---|
| 1,000,000 | 2 agencies, 100 sources | 23.9 s | 0.027 s | 0.029 s |

The opt-in case `test_w4_12` with `TRACKING_REPORT_MEASURE=1`, on the disposable database, through the route's query as the runtime role. The read is within the threshold, so no index is proposed and there is no stop point.

## 3. Regressions at the base

The new and changed cases were copied onto a checkout of W4's base, `dd818d3` (W1's head), and run there on an empty disposable database. W4-11 was expected to pass there, because the signed webhook already needed the keyring, and the measurement W4-12 is skipped by design.

- **Backend:** 13 failed, 1 passed (W4-11), 1 skipped (W4-12):
  - W4-01: the 16-digit deal ID is refused, so no deal is stored;
  - W4-02 and W4-04: the stored row holds the plain ID (`'Deal-Alpha-77'`, `'Deal-Old-1'`) and no key;
  - W4-03, W4-05 and W4-06: no matching key is ever created for a deal, so its key cannot be computed;
  - W4-07 to W4-10 and the Tally counts assertion: the route answers `404 {"detail":"Not Found"}`;
  - the HighLevel counts case: the stored deal holds the opportunity ID as its plain `deal_ref`, before the case reaches the counts;
  - W4-13: the database stays at `0046_kashier_payments`, without `deal_key`.
- **The export:** `test_ov02_export_contents_match_the_catalog_and_manifest` fails, because the data it exports now includes a keyed deal and the base has no `deal_key` column (`UndefinedColumn` while the case fills the database). The unit cases of `test_agency_export_contract.py` pass at the base: W4 only adds `deal_key` to the excluded keyed columns. 1 failed, 4 passed.
- **Frontend:** 4 failed, 60 passed: the three block cases and the rule test of `integrations.test.tsx`. The two role cases, which check that nothing is asked, and the 58 existing cases pass.

At the head, all of them pass. The database was created empty again before the head's runs.

## 4. Cases and mutants

| Contract rule | Cases |
|---|---|
| A 16-digit Luhn-valid deal ID is stored and counted as `applied`; a card-like pipeline, stage, previous stage or payment reference is still refused as `invalid`/`invalid_deal` and counted | W4-01 |
| One deal stays one row; the stored row holds the key and no plain ID, in no column; the deals report has no `deal_ref` | W4-02, and the existing case of `test_bookings_crm.py` |
| The key is stable across a rewrap of the token keyring | W4-03 |
| A legacy row with a plain `deal_ref` converts on its next delivery and stays one deal; a legacy row without a delivery keeps its plain ID | W4-04 |
| The trigger refuses a changed key and a new plain ID under the runtime and migration roles, and allows the conversion | W4-05 |
| The same deal ID in two clients gives two keys | W4-06 |
| Each refusal of the signed webhook is counted by its reason | W4-07 |
| The 30-day window (a minute inside counts, a minute outside does not), the sums, and the reasons of `applied` rows left out | W4-08 |
| Owners and Admins read their own source. An Analyst, a client viewer, another agency's Owner, an Admin of another agency through its own path, a source of another client, a source of another agency and an unknown source all get the same `403`; a malformed ID gets `422`. On hold the counts stay readable; a suspended agency gets `403` | W4-09 |
| An empty window, no identifier in the answer, a disabled source keeps its counts, and a sibling source shows only its own | W4-10 |
| A missing token keyring answers `503`, so the sender retries | W4-11 (it passes at the base too: the signed webhook already needed the keyring) |
| The migration up from `0046` and down to it, with the downgrade refused while a keyed row exists | W4-13 and `test_integration_migrations.py` |
| HighLevel: an opportunity is kept by its key, and each refusal (`object_missing`, `read_failed`, `unsupported_event`, `invalid_deal`, `location_mismatch`) is counted on its source | `test_w4_highlevel_refusals_are_counted_on_their_source` and the updated cases of `test_gohighlevel.py` |
| Tally's refusals (`unsupported_event`, `form_mismatch`, `invalid_submission`) are counted on their source | The counts assertion of `test_other_forms_unlinked_and_unconsented_submissions_record_no_lead` |
| The offboarding purge removes the keyed deals and the delivery rows; the export of a keyed deal has an empty `deal_ref` and no `deal_key` | `offboarding_support.py` now fills a keyed deal, so the purge cases of `test_agency_offboarding.py` cover it; `test_ov02` of `test_agency_export.py` checks the export; `test_agency_export_contract.py` lists `deal_key` as excluded |
| The block on the three cards, the reason-not-recorded line, nothing for an empty answer, the quiet line for a failed read, Arabic, no request for an Analyst or a client viewer | The W4 cases of `integrations.test.tsx` |
| Every code of `REFUSAL_REASONS` has a sentence in English and Arabic | The rule test, which reads `REFUSAL_REASONS` from `backend/app/models/integrations.py` |
| In the browser: a long numeric deal ID counts in the CRM figures, an unreadable deal change shows under Not counted on its source, and the ID appears nowhere on the page | Journey 19, with the accessibility check |

The mutants (`mutants_w4.py`), each with its detectors declared before the run, after a clean baseline of 13 backend cases (`test_crm_refusals.py`) and 64 frontend cases (`integrations.test.tsx`). A mutant counts only when a declared detector fails, and every mutated source was written back and checked by SHA-256. 18 of 18 caught:

| Mutant | Declared detectors that failed |
|---|---|
| W4-1, the deal key's domain changes | W4-01, W4-02, W4-03, W4-04, W4-06, W4-13 |
| W4-2, the key takes the agency instead of the client | W4-01, W4-02, W4-06 |
| W4-3, the key ignores the deal ID | W4-01, W4-02, W4-04 |
| W4-4, a stored plain deal ID is never found again (no conversion) | W4-04, W4-13 |
| W4-5, the card-number rule still applies to the deal ID | W4-01 |
| W4-6, the card-number rule no longer applies to any field | W4-01, W4-10 |
| W4-7, the window is 31 days | W4-08 |
| W4-8, any member reads the counts | W4-09 |
| W4-9, the counts are not limited to the source | W4-10 |
| W4-10, a source of another client is read through this client's path | W4-09 |
| W4-11, the reasons of `applied` deliveries are listed | W4-08 |
| W4-F1, an all-zero answer is drawn | The block case "shows on each source what was counted" |
| W4-F2, refusals without a reason get no line | The block case and the Arabic case |
| W4-F3, a failed read draws nothing | The case "says when the counts of a source could not be loaded" |
| W4-F4, the refusals take the payment sentences | The block case and the Arabic case |
| W4-F5, Counted shows the ignored deliveries | The block case and the failed-read case |
| W4-F6, the HighLevel card leaves the counts out | The block case and the failed-read case |
| W4-F7, a refusal code has no sentence | The rule test and the block case |

## 5. Checks run on this workstation

The integration modules ran against the disposable PostgreSQL `tracking-w4-test` (image `postgres:18.6-bookworm`) on 127.0.0.1:55433, created empty for the full suite and again for each later run. The browser journeys ran on their own disposable stack `tracking-e2e-h1` (56464, 8040, 5213) with Playwright 1.64.1. Python is 3.12.4 and Node is 24.17.0.

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check`, at the merged head | Passed (458 files) |
| Backend unit suite (`-m "not integration"`), at the merged head | 1,462 passed |
| Full backend integration suite: 1,061 cases in 17 foreground batches of at most 70, on one disposable database, at `c32fe76` | **1,048 passed, 0 failed, 13 skipped:**<br>• 10 opt-in measurement cases, skipped by design (BV19, AV16, T18, the 006/007 review measurement, W1's and W4's own);<br>• the 3 browser journeys of the tracker, which need the browser flag |
| The affected integration modules again at the merged head: `test_crm_refusals.py`, `test_gohighlevel.py`, `test_tally.py`, `test_bookings_crm.py`, `test_integration_migrations.py`, `test_agency_export.py`, `test_calendly.py` | 88 passed, 1 skipped (W4-12) |
| The measurement W4-12 with `TRACKING_REPORT_MEASURE=1` | Within the threshold (section 2) |
| OpenAPI snapshot, generated again | The semantic diff adds the path and the three schemas, removes `deal_ref` from `DealView`, and changes nothing else |
| Frontend `typecheck`, `lint`, `api:check`, at the merged head | Passed. The contract types match `contracts/openapi.json` |
| Frontend unit suite, at the merged head | 45 files, 896 tests passed |
| Frontend `build`, `build:check`, at the merged head | Passed: 164 files, 3,540 KiB. The build gives only the existing chunk-size warning, and the bundle check found no secret, key, token or backend setting |
| Journey 19 (integrations), `--trace off` | Before the merge: Chromium 1 of 1, Firefox 1 of 1. At the merged head, with W3's Connections step after W4's step: Chromium 1 of 1, Firefox 1 of 1 |
| Mutation check | 18 of 18 caught (section 4) |

**The tested tree.** The merge of `main` at `9a58402` (PR 48 and PR 49) changed only frontend files and documents. `git diff --stat c32fe76 HEAD -- backend/app backend/migrations contracts` is empty, so the application code, the migrations and the contract at the merged head equal `c32fe76`, where the full integration suite ran. After that suite, only two test files changed on the backend (`crm_support.py` in `620a7ff`, `test_crm_refusals.py` in `ace87c6`); the affected modules, the unit suite and `ruff` ran again at the merged head. The frontend checks and journey 19 ran again at the merged head. `a4249c5` and later commits change documents only. The window's cutoff is read from the database clock (`IntegrationAdmin._now()` selects `clock_timestamp()`), as contract section 2 states.

## 6. Not run here, and why

- **The tracker's three browser journeys** were skipped in the integration suite. W4 does not change the tracker package, collection or its routes.
- **Journey 19's new step at the base** was not run. It looks for a block that does not exist at `dd818d3`; the unit cases prove the failure at the base.
- **No live check.** The counts read only Connect's own rows, and no provider is called. The owner's Calendly check (D-133) shows its deliveries on the Calendly source row once the owner runs it again.

## 7. Notes

- **The diagnostics store already existed.** The prompt assumed none did; `integration_deliveries` holds one row per verified delivery with its outcome and reason, and its retention and purge. The unit therefore adds no table, a smaller change than foreseen (contract section 1).
- **The deal ID leaves the API.** D-138 4.9 keeps the deal ID, "which the interface never displays", as a keyed digest. `DealView.deal_ref` is therefore dropped: no screen read it, and the report's cursor uses `first_received_at` and `id`. The 017-B export gives a keyed deal an empty `deal_ref`, since the plain ID is not stored.
- **A reason outside the closed set never fails the route.** The service lists only `ignored` and `invalid` rows whose reason is in `REFUSAL_REASONS`; any other refusal still counts in `outcomes`, and the card shows it on the reason-not-recorded line. So a later code that is not added to the set shows as unexplained instead of answering 500 (compare O-3 of the [W1 merge review](merge-review-021-a6-delivery-counts.md)). The rule test keeps the set and the sentences together.
- **Unverified requests are not counted.** A delivery whose signature fails, whose key is unknown or whose HighLevel location has no source writes no row, as before; counting them would let anyone change an agency's counts.
- **Rows without a delivery keep their plain ID.** A deal stored before `0047` that receives nothing more keeps its plain `deal_ref` until `tracking_lifecycle` deletes it, 395 days after its last update. No retention rule changes.
