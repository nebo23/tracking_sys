# Spec 021-A7: evidence for the content funnel and tracking health

Date: 2026-12-05, Africa/Cairo.

**Authority:**
- D-122: GP-05 and WA-11 approved as recommended.
- D-136: the owner's instruction of 2026-12-05 to complete every selected Spec 021 unit, with A7 next while the Kashier amount unit is unconfirmed. Section (3) allows verifying, committing, pushing and opening the pull request without a new upload request; the implementing model does not merge it.

**Branch:** `codex/spec-021a7-content-funnel` from `main` at `28746d5`. It also carries the two 019-A record commits of that base: `08a691f` (the 019-A approval request) and `f1d7dd5` (the record of D-136). PR 43 carries the same two commits, so whichever pull request merges first brings them to `main`.

| Commit | Content |
|---|---|
| `8d72c2c` | The read contract, revision 1 |
| `49ff1d9` | Revision 2, corrected against the base before any code |
| `e52cc57` | Backend: the route, the service, the direct CSV, the integration tests, the contract and the client types |
| `7f88076` | Sharpened tests after the first review, the source and connection selection, contract revision 3 |
| `b858dba` | Frontend: the Content to sale tab of the Attribution page and its unit tests |
| `21889dd` | Browser journey 31 and the accessibility journey's new tab |
| `4285c15` | The first version of this evidence and the tracker row |
| The commit that adds this row | The matrix cases T01 and T08 (A7-05, A7-07), two currency mutants, the axe-core checks of journey 31 and this evidence's update |

**Related documents:**
- the [read contract](contract-021-a7-content-funnel.md), revision 3;
- the [verification matrix](verification-matrix.md): G07, with T01, T07, T08 and T10;
- [slice A](slices/021-a-content-to-sale.md) and the [Wave A preparation](wave-a-preparation.md), section 12.

## 1. What changed

| Change | Files |
|---|---|
| The report `GET /agencies/{agency_id}/clients/{client_id}/reports/content-funnel`:<br>• the `content_funnel` family, with `model_version` and without `compare`;<br>• Owners and Admins get the source-level checks, rechecked at release | `backend/app/api/reports.py`, `backend/app/services/reporting.py` |
| The service:<br>• the 016-B funnel by content, read through its finance-filtered pointers;<br>• the synchronized items of each content reference;<br>• the `revenue` block, the stages and the four checks;<br>• the revision and the release digest | `backend/app/services/content_funnel_reports.py`, `backend/app/reporting/content_funnel.py` |
| The social report's content cell rules are shared with the content funnel. The content cohort rows are unchanged | `backend/app/reporting/social.py` |
| The direct CSV `report-content-funnel.csv`, in the funnel's long form:<br>• one `content_item` line per item, with its identity only;<br>• credit written once per row | `backend/app/reporting/credit_csv.py`, `backend/app/reporting/csv_export.py` |
| Contract and client types: one route and its schemas | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| The Content to sale tab of the Attribution page, in English and Arabic. It has:<br>• the content table: posts and videos, page views, leads, credited revenue;<br>• where the verified net went;<br>• the steps not credited to content;<br>• the tracking checks;<br>• where the figures come from;<br>• how each step is counted.<br>The tab is never compared, and its CSV is direct only | `frontend/src/features/attribution/ContentSaleTab.tsx`, `AttributionPage.tsx`, `FunnelTab.tsx`, `states.ts`, `frontend/src/features/analyze/search.ts`, `shared.tsx`, `frontend/src/api/reports.ts`, `frontend/src/i18n/en.json`, `ar.json`, `frontend/src/styles/app.css` |
| Tests:<br>• `test_content_funnel_reports.py` (A7-01 to A7-07);<br>• the attribution unit tests and the rule tests, which read the reason codes from the backend;<br>• browser journey 31, with axe-core on the populated tab;<br>• the accessibility journey's new tab | `backend/tests/integration/`, `frontend/tests/unit/features/attribution.test.tsx`, `frontend/tests/unit/lib/attributionRules.test.ts`, `reportRules.test.ts`, `frontend/tests/browser/31-content-sale.spec.ts`, `10-accessibility.spec.ts` |

No migration, no table and no dependency. Nothing calls a provider: the social records come from the stand-in connectors, and the sale from the synthetic Stripe callback.

## 2. What the contract asks to be shown

| Requirement (contract, section 7) | Where it is proved |
|---|---|
| Two contents share an eligible sale. It is USD 100, received through the signed Stripe callback and delivered twice, then refunded USD 20 (delivered twice). The content credit and the `revenue` block reconcile to the USD 80 ledger net, never USD 100 or a duplicate | `test_a7_02`:<br>• before the refund: ledger net 100.00, all credited to content;<br>• after it, each content is credited half of the sale and USD 40.00;<br>• the `revenue` block shows captured 100.00, refunded 20.00, ledger net 80.00, content credit 80.00, other credit 0 and difference 0, and is `reconciled`;<br>• the totals give 80.00 once.<br>Mutant M7 |
| Missing social history, an absent booking source, unavailable qualification and unassigned revenue are distinct states | `test_a7_03`, with a YouTube video listed without its totals record and a sale of the day before the period, which stays out of the period's ledger amounts. Mutants M8, M9 and M13 |
| Without `finance:read`, no monetary value reaches the answer, the page bounds or the CSV. Two worlds that differ only by a sale credited to another content give identical answers | `test_a7_01`:<br>• the analyst's JSON and CSV are equal before and after the second sale, and hold no amount or currency;<br>• the owner sees the second content, its item and its connection;<br>• at the pointer bound, the hidden content does not count against the analyst.<br>Mutants M2, M5 and M14 |
| Another agency is refused and leaks nothing | `test_a7_05`:<br>• the other agency's owner and an outsider get 403 on agency A's path, and an ingest key is refused;<br>• agency B's own path with agency A's client answers 403 `access_denied`;<br>• B's own client answers without any content reference or connection of A.<br> `test_a7_01` keeps a content, an item and a connection the reader may not see out of every part of the answer |
| The shared row fields equal those of the funnel by content | `test_a7_05`, row by row, with the same totals and row count. Campaign credit without content stays unassigned. Mutant M6 |
| An export or a schedule of this family is refused | `test_a7_05`: `report-exports` and `report-schedules` answer 422. An unknown parameter (`compare`, `group_by`, `connection_id`) answers 422 `unknown_parameter` |
| The checks and who may read them | `test_a7_04`. The checks are:<br>• a quiet ingestion source, and a historical period lists no source created after it;<br>• a Tally delivery that did not link; a linked one is sent and does not count;<br>• a stale stream;<br>• link clicks as `unsupported`.<br>A read key gets `permission_unavailable` on both source-level checks. An Admin demoted before the release gets 403, while keeping the grant with sale values, so only the manager rule refuses. Mutants M1, M3, M4, M10 and M12 |
| Pages, the release check and the CSV | `test_a7_06`:<br>• pages under `expected_revision`, and a later page without it answers 422 `revision_required`;<br>• 409 `report_changed` for JSON and CSV when a bound input changes;<br>• the CSV: its file name, the revenue lines, one `content_item` line per item with its identity only, no social measure and no email address.<br>Mutant M11 |
| Each regression fails before its fix, and a mutation check covers the family's joins and filters | Section 3: 16 backend mutants, 6 frontend mutants and one journey mutant |

The contract also names the matrix rows T01, T07, T08 and T10 (G07):

| Matrix row | Where it is proved | Not proved again here |
|---|---|---|
| T01: two agencies, roles, guessed IDs, altered paths, jobs after grant removal | `test_a7_05`: the other agency's owner, an outsider, an ingest key, and agency B's own path with A's client.<br>`test_a7_01`: an analyst without `finance:read`.<br>`test_a7_04`: a read key, and an Admin demoted before the release | Queued jobs: this family has no kept export and no schedule (both refused), so no job reads it |
| T07: USD 100 capture, USD 20 refund, duplicate claims | `test_a7_02`: each delivered twice through the signed Stripe callback gives USD 80 net once, in the `revenue` block, the credit and the totals | Adjustments of another sale and held correlations, which the intake and the ledger decide:<br>• `test_stripe`: A61-06 (a refund adjusts only its own charge) and A61-07 (a dispute is held until it closes);<br>• `test_paymob`: a refund before a sale of another order stays held;<br>• `test_ledger_persistence`: a held refund keeps its position |
| T08: currencies, days and bounds | `test_a7_07`:<br>• EGP and USD sales in one period give two `revenue` items, each reconciled on its own;<br>• the row's credit and the totals are per currency;<br>• the CSV writes each currency apart, and no line has an amount without its currency.<br>Mutants M15 and M16.<br>`test_a7_03` and `test_a7_05`: a YouTube item's publication on its own day zone (America/Los_Angeles) | Zero- and three-decimal currencies: the ledger's money rules (007, and A6.2's BHD cases) |
| T10: missing against zero, unsupported, lifetime against period | `test_a7_03`: `missing` with `no_record`, `unsupported` bookings by content, `unavailable` qualification, and unassigned revenue.<br>`test_a7_05`: a lifetime cell keeps its `definition_since` and its provisional mark.<br>The bases name `latest_lifetime` for social values | None |

## 3. Checks run on this workstation

The integration modules ran against the disposable PostgreSQL `tracking-a7-test` (image `postgres:18.6-bookworm`) on 127.0.0.1:55433, with the committed guard. The browser journeys ran on their own disposable stack `tracking-e2e-h1` (56464, 8040, 5213). Node is 24.17.0.

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed (448 files) |
| Backend unit suite at `21889dd` | 1,368 passed |
| Report modules while the backend was built:<br>• `test_reports`, `test_funnel_reports`;<br>• `test_attribution_reports`, `test_attribution_report_bounds`;<br>• `test_report_exports`, `test_report_revocation`;<br>• `test_report_schedules` | 29 passed; 19 passed and 3 opt-in measurements skipped; 34 passed; 13 passed |
| Full backend integration suite at `21889dd`: 1,024 cases in 10 foreground batches of at most 120, on one disposable database. After `21889dd` only `test_content_funnel_reports.py` changed among the backend files, and it ran again in full at the final head: 7 passed | **1,013 passed, 0 failed, 11 skipped:**<br>• 8 opt-in measurement cases, skipped by design (BV19, AV16, T18 and the 006/007 review measure);<br>• the 3 browser journeys of the tracker. They then ran with the tracker's Playwright 1.64.1 copy, linked into the worktree for the run and unlinked afterwards: 3 passed |
| Backend mutation check at the final head: 16 mutants of the joins, filters and bindings, each run against the test of `test_content_funnel_reports.py` that names its rule (section 2). They cover:<br>• the manager recheck at release;<br>• items and connections from unfiltered credit;<br>• sources created after the period;<br>• a linked delivery counted as failed;<br>• the pointer bound;<br>• campaign credit without content counted as content credit;<br>• rows without items;<br>• a YouTube item without its publication or its totals record;<br>• a stale stream not reported;<br>• an item's record not bound into the revision;<br>• the source-level checks given to every reader;<br>• the ledger amounts without their period;<br>• the `revenue` block given without `finance:read`;<br>• credit of every currency booked under one currency (M15);<br>• the ledger sums of one currency shown for every currency (M16) | 16 of 16 caught.<br>In the first run, before `7f88076`, M1 and M13 survived, and `7f88076` added the cases that catch them:<br>• M1: the demoted member now keeps the grant with sale values, so only the manager rule can refuse the release;<br>• M13: a sale of the day before the period must stay out of the period's ledger amounts |
| Frontend `api:check`, `typecheck`, `lint` (whole project) | Passed. The contract types match `contracts/openapi.json` |
| Frontend `build`, `build:check` | Passed. The build gives only the existing chunk-size warning, and the bundle check found no secret, key, token or backend setting |
| Frontend unit suite | 45 files, 870 tests passed. Among them are the three Content to sale cases (owner, analyst, page head) and the rule tests |
| Frontend mutation check: 6 mutants, against the attribution unit tests:<br>• a kept export offered;<br>• the comparison switch offered;<br>• a check hidden from the reader read as nothing found;<br>• an unread post not named;<br>• a compared CSV;<br>• a form reason without its sentence | 6 of 6 caught |
| Journey 31 (content to sale), on the real API of the disposable stack. Setup:<br>• a stand-in Instagram account read by one connector pass;<br>• a managed link whose content reference names its first post;<br>• a consented, identified visitor who becomes a lead;<br>• one attribution pass;<br>• a quiet second website source and a Tally submission without a reference.<br>The owner then reads the row, the cards and the checks and downloads the direct CSV. An analyst without financial access reads it in Arabic | Passed in Chromium (15.5 s) and Firefox (17.3 s).<br>With the check display broken (a check the reader may not see read as nothing found), it fails at the analyst's step in Chromium.<br>At the final head, the journey also runs axe-core on the populated tab. The pages it checks are the owner's, in English, light and dark (a post with its figures, warning badges), and the analyst's, in Arabic (the checks for Owners and Admins only, the sale values that need financial access). It passed in Chromium and Firefox with no finding of any impact |
| `10-accessibility`, the analyze pages with the new tab, in English and Arabic, light and dark, and at 390 pixels | Passed in Chromium and Firefox: 0 serious or critical and 0 moderate or minor axe findings. This journey's client has no post linked to content and no warning on this tab, so journey 31 checks the populated states |
| `20-analyze`, `21-attribution`, `23-reports` | Firefox: 3 passed.<br>Chromium: `21-attribution` and `23-reports` passed. `20-analyze` failed once: the Overview's net revenue figure got 503 `temporarily_unavailable`, the API's answer to a database error. It then passed 4 of 4 runs (once alone, then `--repeat-each=3`) |

On the intermittent 503: this unit's changes to the shared report path are skipped for every other family:
- the manager check in `_serve` runs only for `content_funnel`;
- the release recheck runs only when the report was built with `manage`;
- the social cell helpers keep the same rules.

The revenue report behind the Overview is therefore unchanged. It is recorded as an observation (O-2), not attributed to this unit.

## 4. Not covered here

- **Kept exports and schedules of this family.** Migration `0032` pins the six 016 families in `valid_family`, so both refuse `content_funnel` (422). The proposal for a later unit:
  - recommended: an additive migration that amends `valid_family`, with the export's and the schedule's finance rules applied to this family;
  - alternative: keep the family out of kept exports and schedules.
- **Bookings per content and qualified leads.** Bookings per content wait for an approved crediting rule; until then they are reported as a client total, never assigned to content. Qualified leads wait for C2.
- **Link clicks.** Link clicks are not stored (005), so the check is `unsupported`. Counting redirects is a privacy and schema decision that is not made here.
- **Live data.** No provider was called and no real account was used. The owner's native `tracking_sys` needs no upgrade for this unit: it adds no migration.

## 5. Observations

- **O-1.** The 016 CSV long form gives each item one `content_item` line with its identity only. Social measures stay in the social report's CSV, so native lifetime values and UTC conversions never share a line. A reader who wants both joins them on the connection and content ID.
- **O-2.** `20-analyze` failed once in five Chromium runs, with 503 `temporarily_unavailable` on the Overview's net revenue figure. That figure's path is unchanged by this unit. If it recurs, a follow-up should log the database error class behind the 503 in the journey stack and check the revenue report's read path for lock waits.
