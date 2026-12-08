# 021-B2.1 Salla: execution evidence

Dates: 2026-12-08 and 2026-12-09, Africa/Cairo. The second Firefox run of journey 10, the affected journeys and the tracker's browser journeys ran after midnight, at the same head.

**Authority:**
- D-127: GP-04, WB-3, WB-9 and WB-10 for Salla ([Wave B preparation](wave-b-preparation.md), section 2).
- D-141 (4) answers SA-1 and SA-2 of the [fact sheet](fact-sheet-021-b2-1-salla.md):
  - SA-1: Custom Mode now, for the owner's demo store only, with Connect's one-time state; Easy Mode is decided with Spec 020;
  - SA-2: posting gated. Every live order is recorded as unconfirmed and posts nothing until the owner approves a mapping from the demo-store experiment, opened only through one reviewed pull request.
- D-141 (3), the answer to WooCommerce's WC-1, for cash on delivery.
- D-142: the owner's answer to this unit's note on repeated local hours (section 8), which corrects the reader within D-141 (4).
- D-120 and D-131 for the workflow: one unit per pull request, opened against `main` and never merged by the implementing model.

Every run used the synthetic Salla store, synthetic transports, loopback TLS servers with a test certificate authority, and disposable PostgreSQL. Nothing contacted Salla, no Salla Partners account, app or store was used, and the owner's native `tracking_sys`, `.env`, `local-data` and local run were not used. Only results actually observed are listed.

## 1. Base and commits

**Pull request:** [PR 54](https://github.com/nebo23/tracking_sys/pull/54) against `main`, opened at `bab2096` for Claude's review under D-131 and not merged by the implementing model.

**Branch:** `codex/spec-021b21-salla`. It started from `main` at `4b898e4` and was stacked on B1.2 (merged in `444a2dc` at B1.2's head `5d1ea2e`), whose provider-neutral commerce profiles it extends. PR 53 merged at `323a904` under D-131 with the corrections R053-01 and R053-02, and the branch took `main` at that merge in `b88902e`, so it is no longer stacked. Migration `0050_salla_commerce`, after `0049_woocommerce_commerce`.

| Commit | Content |
|---|---|
| `5ea5958`, `8cc9dfd` | The fact sheet and contract, before any code (no code) |
| `444a2dc` | B1.2's head `5d1ea2e` merged in (the stacked base) |
| `b9dd637` | D-141 (4) recorded as the answer to SA-1 and SA-2, every page read again on 2026-12-08, `0050` allocated |
| `bdcae4e` | The reader's bounds and failures corrected in the fact sheet before any code (fact sheet section 9, second table) |
| `9574b4e` | The shared contract `app.commerce.salla_api`, the live adapter `app.connectors.salla` (off by default), the synthetic twin, the gated mapping and migration `0050` |
| `f7f6f1b` | Salla owner-only in the settings (SA-1), the restart of a pass whose probe is newer than its start, the failure of a backfill bound without progress, the store summary's `store_id`, the conformance kit's two Salla providers, the provider lists, the rule count, the migration head pins and the OpenAPI snapshot |
| `84786fd` | 75 unit cases (contract, gate, reader, pacing, settings and the `SallaClient`) |
| `3f57313` | 13 integration cases on disposable PostgreSQL |
| `c19d2b2` | The interface: the connect dialog, the gated store's Payments panel, the disconnect text, English and Arabic strings, regenerated client types, five unit cases and journey 28's Salla case |
| `5e8b00a` | Three test gaps found by the mutation check and the fact sheet review (section 5) |
| `baa05ff` | The commerce and connector guides, `.env.example`, the local live guide, the [live-check guide](../../docs/engineering/live-checks/salla.md) and the fact sheet's refinements (section 9, third table) |
| `b88902e` | `main` at `323a904` (PR 53) taken in; the only conflict was the tracker's B1.2 and B2.1 rows |
| `94320ed`, `d7f01ae` | One deadline bounds every step of a Salla request, the analogue of R053-01 (section 6); the WooCommerce client's deadline code moves unchanged to a shared module |
| `ffd75b5` | Four cases that pinned the reader's behavior across a repeated local hour (section 8), for the owner's answer |
| `bd5d670` | D-142 recorded in the decision register, AGENTS.md, the fact sheet (sections 4, 5, 8 and 9) and the live-check guide |
| `d374c07` | The reader reads both instants of a repeated local hour (D-142); the four pinning cases become regressions, with backfill cases added (sections 5 and 6) |
| `680af1f` | This evidence, the tracker row and the README line |
| `bab2096` | D-142 in the commerce guide, the span wording aligned, and the evidence's dates and reader-level note |
| The commit that names PR 54 | The pull request's number in this file, the tracker and the README |

## 2. Environment

- **Python.** The repository virtual environment `C:\Code\Tracking-system\.venv`.
- **Integration database.** The Compose project `tracking-021-test`, with `tracking_foundation_test` on `127.0.0.1:55433` and synthetic secrets in a scratch file outside the repository. The runner drops inherited `TRACKING_`, `PG` and `PYTHON` variables.
- **Frontend.** `frontend/node_modules` is a directory junction to the B1.2 worktree's packages, installed there with `npm ci` from the same committed lockfile; Chromium and Firefox for the pinned `@playwright/test` 1.64.1 are inside it, with `PLAYWRIGHT_BROWSERS_PATH=0`. No package or version changed.
- **Browser journeys.** A scratch runner starts the journey stack on its own ports (Compose project `tracking-e2e-h1`, ports 56464, 8040 and 5213) so that no other application on the default ports can answer, and restores `tests/browser/support/stack.ts` afterwards, checked by SHA-256.
- **Workstation.** Free memory was between 1.5 and 2.7 GB, so the integration suite ran in foreground batches of at most 60 cases; C: had about 24 GB free.

## 3. Backend checks

Every check in this table ran at the final code head `d374c07`. The commits after it change only documentation: this file, the tracker, the README, the commerce guide and the fact sheet's wording.

| Check | Result |
|---|---|
| `ruff check .` and `ruff format --check .` in `backend` | Pass; 475 files already formatted |
| The backend unit suite (`pytest tests --ignore=tests/integration`) | 1,664 passed in 48.8 seconds |
| The conformance kit (`tests/test_connector_conformance.py`), with the two Salla providers | 49 passed |
| The Salla and WooCommerce contract modules | 193 passed |
| The 14 D-142 cases against the reader of `ffd75b5` (`at_base_d142.py`, scratch, which restores the file checked by SHA-256) | 11 failed and 3 passed, as section 6 states |
| The full integration suite on disposable PostgreSQL: 1,096 cases in 98 modules, in 21 sequential batches of at most 60 cases | 1,083 passed, 13 skipped, none failed |

The 13 skipped cases are the ten opt-in measurements (section 7) and the three tracker browser journeys of `test_tracker_journey.py`, which need the browser flag and ran on their own (section 4). `test_a42_05` (`test_gohighlevel.py`) passed in its batch (batch 12). The Salla integration module (`test_commerce_salla.py`, 13 cases) ran in batch 8.

Before D-142, the full integration suite also ran at `ffd75b5`, with the same result: 1,083 passed, 13 skipped, none failed.

## 4. Frontend and browser checks

Every check in this table ran at the final code head `d374c07`. The frontend has not changed since `c19d2b2`: `git diff c19d2b2 d374c07 -- frontend` is empty. The backend behind the journeys changed with the deadline correction and D-142. The browser journeys ran on the runner's own stack (section 2), one browser per call.

| Check | Result |
|---|---|
| `npm run typecheck` and `npm run lint` | Pass |
| `npm run api:check` | The contract types match `contracts/openapi.json` |
| `npm run test` (Vitest) | 45 files, 952 tests passed |
| `npm run build` | Built, with Vite's existing notice about chunks larger than 500 kB |
| `npm run build:check` | 164 files; the first page loads 7 script files (973.67 kB); no secret, key, token or backend setting |
| Journey 28 (stores), Chromium | 3 of 3 |
| Journey 28, Firefox | First run: 2 of 3, the WooCommerce case failing at its accessibility step (below). Second run: 3 of 3 |
| Journey 10 (accessibility, English and Arabic, light and dark, and a phone), Chromium | 22 of 22 |
| Journey 10, Firefox | First run: 21 passed, then the scratch runner's own 570-second limit stopped Playwright during case 22, which reported `EBUSY` closing its trace file. Second run, with a 1,100-second limit: 22 of 22 in 9.8 minutes |
| Journeys 13, 14, 19, 22, 29, 30 and 31, Chromium | 10 of 10 |
| Journeys 13, 14, 19, 22, 29, 30 and 31, Firefox | 10 of 10 |
| The tracker's three browser journeys (`test_tracker_journey.py`, with the browser flag, on disposable PostgreSQL) | 3 passed |

**The WooCommerce case in Firefox (journey 28, first run).** Its accessibility step found one serious colour-contrast result, on `.c-card__footer > .c-btn--secondary.c-btn--sm.c-btn`: foreground `#465256` on `#172022`, a ratio of 2.05. These are the dark theme's disabled text and disabled surface, so the finding came from the Arabic dark pass. The store card's Sync button is disabled until the store's coverage has loaded (`ConnectionCard.tsx`), and `.c-btn` animates its background, border and text colours (`connect-ui.css`). The step runs axe as soon as the first table is visible, without waiting for the coverage, so axe measured the button at the start of its change from disabled to enabled. The case is B1.2's (merged in PR 53), and neither it nor the frontend changed in this unit. The Salla case's step already waits for the coverage's **Fresh**. The second run passed, and nothing was retried inside a run. Follow-up for the review: the WooCommerce step should also wait for the coverage before axe.

The runs at `c19d2b2`, before the deadline correction and D-142, gave the same results: journey 28 3 of 3 in both browsers, after the Salla case's first Firefox failure below; journey 10 22 of 22 in both; the affected journeys 10 of 10 in both; Vitest 45 files and 952 tests.

**Journey 28's Salla case.** An owner:
- connects a Salla store without naming it: the connect dialog shows no address field, and the stand-in's consent page approves the owner's app;
- sees the store's Payments panel say that its orders are not counted yet and why, with the store's ID and the type **Live store**;
- after three orders (101 paid, 102 cash on delivery, 103 with `tabby_installment`), sees two under **Orders recorded while counting is on hold** and one under **Not supported yet**, with no payment method to choose;
- checks accessibility with axe in English light and Arabic dark;
- disconnects, with the text that says Connect's app stays installed until it is removed in Salla. The teardown counts one disconnected connection.

**The first Firefox run of journey 28, before `c19d2b2` was committed.** The Salla case failed at the disconnect step: after the reload that ends the accessibility step, the Disconnect button was clicked while the panel and the coverage were still loading, the card's buttons moved, and the confirmation never opened (`b21_j28_firefox_run1_failed.log`, scratch). The step now waits for the store type and the coverage's **Fresh** before it clicks. That wait is part of `c19d2b2`, and the later runs of the case passed in both browsers. The application did not change.

**Intermittent cases (D-141 prompt).** Journey 10 in Firefox, Arabic included, passed 22 of 22 at `c19d2b2` and again at `d374c07`, after the run stopped by the runner's limit. `test_a42_05` (`test_gohighlevel.py`) passed 3 of 3 on its own at `c19d2b2`, and in its integration batch at `ffd75b5` and at `d374c07` (section 3). The WooCommerce case of journey 28 in Firefox failed once at `d374c07`, for the reason stated above.

## 5. Mutation checks

`mutations_b21.py` (scratch, outside the repository) replaced one exact text per mutation, ran the tests named for it, and restored the file byte for byte, checked by SHA-256. Each failure was read in its log to confirm that the expected assertion failed. M01 to M15 ran against the backend cases, M16 to M18 against the frontend unit cases.

| # | Mutation | Result |
|---|---|---|
| M01 | A webhook's signature is not compared | Caught |
| M02 | The Token strategy is accepted | **Survived**, then caught after `5e8b00a` |
| M03 | A gated store's facts go through the ordinary mapping | Caught |
| M04 | A demo store's order is not a test fact | Caught |
| M05 | The store's type is not read again at each pass | Caught |
| M06 | A probe newer than the pass's start does not restart the pass | Caught |
| M07 | A probe newer than the previous page's probe is accepted | Caught |
| M08 | A pass restarts without bound | Caught |
| M09 | A backfill bound without progress succeeds | Caught |
| M10 | A later pass reads beyond its page bound | Caught |
| M11 | A backfill span marks nothing | Caught |
| M12 | A backfill span marks the listed orders too | **Survived**, then caught after `5e8b00a` |
| M13 | Customer access may name the owner-only provider | Caught |
| M14 | An app set up to write orders is accepted | Caught |
| M15 | The summary does not say that the store is gated | Caught |
| M16 | The store card shows no gate | Caught |
| M17 | A demo store's card does not say that its orders are test orders | Caught |
| M18 | The disconnect does not say to remove the app in Salla | Caught |

**M02.** Its first selection (`-k webhook`) missed the strategy test, and the strategy test sent a Token delivery without a valid signature, which the signature check refuses first. `5e8b00a` adds a Token-strategy delivery with a valid signature; M02 is then caught, and survives again when only that case is removed.

**M12.** The backfill case had no listed order inside the span besides its bounds. `5e8b00a` adds order 44 inside the span: it must stay unmarked while order 42, which the page does not list, is marked.

**The D-142 rules.** `mut_d142_b21.py` (scratch) applied sixteen mutations of the corrected reader at `d374c07`, one at a time, each against the whole Salla contract module, and restored the file byte for byte, checked by SHA-256:

| # | Mutation | Result |
|---|---|---|
| N01 | The restart rule uses the latest instant | Caught |
| N02 | The hourly order check uses the probe's latest instant | Caught |
| N03 | The floor uses the earliest instant | Caught |
| N04 | A first pass ended by its bound covers from the earliest instant | Caught |
| N05 | The cursor keeps the probe's earliest instant | Caught |
| N06 | The backfill order check compares with the previous order's earliest instant | Caught |
| N07 | A backfill keeps an order only when its earliest instant is in the window | Caught |
| N08 | A backfill keeps an order only when its latest instant is before the window's end | **Survived**, then caught |
| N09 | A backfill page claims a span whatever its bounds | Caught |
| N10 | The span rule checks only the newest bound | **Survived**, then caught |
| N11 | The span rule checks only the oldest bound | **Survived**, then caught |
| N12 | A backfill ends below its window by the oldest order's earliest instant | Caught |
| N13 | A time names one instant only | Caught |
| N14 | A time that the zone skips names its fold-1 reading | Caught |
| N15 | An hourly fact keeps the probe's latest instant | Caught |
| N16 | An order's creation fact keeps its latest instant | Caught |

The D-142 cases and mutations exercise the reader (`read_page`). Neither the 009 runtime nor the commerce store compares a record's time with the run's window or coverage: they store it, and the deletion marking compares it only with the bounds of a span, which a page with a bound in a repeated hour no longer carries. `test_commerce_salla.py` has no repeated-hour case.

N08, N10 and N11 survived the first run: no case had a window ending inside the repeated hour, and every page with a bound in the hour had both bounds there. Two cases were added before `d374c07` was committed, one window ending at 21:30 UTC and one page whose oldest order alone lies in the hour, and the second run caught all sixteen.

The deadline correction (section 6) is shown by its regressions failing at the commit before it, not by a mutation.

## 6. Defects found by the checks

| Found by | Defect | Correction | Shown by |
|---|---|---|---|
| Writing the reader, before any code | A pass cut short kept its watermark, so every later pass met the same floor and was cut short too | `bdcae4e` (fact sheet), built in `9574b4e`: the first pass ends complete at its bound, and a later pass that cannot reach its floor fails with `backlog_too_large` | Fact sheet section 9, second table; the reader's unit cases |
| The new unit cases, at `9574b4e` | A probe newer than the pass's start (Salla's cached list) was accepted, and a backfill whose bound was reached before any order of its window succeeded without progress | `f7f6f1b` | The two cases fail at `9574b4e` (`84786fd`); M06 and M09 |
| The fact sheet review | Section 9 said that `orders.read_write` was accepted, while section 7 refuses it; the backfill's order check was stated in reverse | `5e8b00a`, `baa05ff`, with a disposable PostgreSQL case for `orders.read_write` | M14 |
| The mutation check | The test gaps of M02 and M12 | `5e8b00a` | M02 and M12 |
| B1.2's merge review (R053-01), read against this unit | `SallaClient` gave connecting and the TLS handshake each the whole 30 seconds, and read the status line, the headers and a chunked answer's trailer with a fresh wait per read, so Salla sending a byte at a time could hold a request, and the connector worker's pass, far beyond 30 seconds | `94320ed` and `d7f01ae`: the WooCommerce correction moves unchanged to `app.connectors.deadline_https`, which both clients use. `backend/app/connectors/woocommerce.py`, merged B1.2 code, changes only by that move | Four cases fail at `b88902e`: an answer's headers and a chunked trailer sent a byte at a time took 3.6 and 4.2 seconds against a limit of 2.0, and a slow handshake took 2.8 seconds on the loopback and on the live path against 2.2. After the correction they end at 0.5, 0.5, 1.5 and 1.5 seconds. The WooCommerce cases of R053-01 pass unchanged |
| B1.2's merge review (R053-02), read against this unit; answered by the owner in D-142 | A local time of an hour that its zone repeats when the clocks go back was read as its first instant only. A list sorted by the true instant across that hour failed the pass permanently (`unsupported_order`), and a probe read an hour early could end a pass before an order (section 8) | `d374c07`: both instants are read; the order check refuses only an earliest instant later than the previous latest; the floor, the coverage and the cursor use the latest instant, the restart rule the earliest, and a fact keeps the earliest; a backfill keeps an order that either instant puts in its window, and a page whose first or last kept order lies in the hour claims no span | 11 of the 14 D-142 cases fail at `ffd75b5`: the reading of both instants, the hourly pass and the backfill across the hour in both list orders, the floor, both coverages, the backfill's end and window, and the span of a page whose oldest order lies in the hour. The other three state rules that did not change (the restart rule, the refusal of an order certainly newer than the previous one, and the span of a page whose bounds name one instant). N01 to N16 (section 5) |

## 7. Not run here, and why

- **The owner live check** ([guide](../../docs/engineering/live-checks/salla.md)): a Salla Partners account, a demo store and the owner's unpublished app in Custom Mode, with the redirect through the local relay (D-121). It is an owner step. Whether Salla accepts `https://localhost` as a redirect is not verified, and no webhook can reach Connect before Spec 020.
- **The SA-2 demo-store experiment.** It needs reads that Connect does not make while the gate holds. It is prepared and reviewed before the gate can open, through one reviewed pull request.
- **The native `tracking_sys` upgrade to `0050_salla_commerce`.** The owner runs it after the merges of PR 53 and this unit's pull request, and a verified backup ([local live guide](../../docs/engineering/local-live.md), step 4).
- **The ten opt-in measurements.** They are skipped by design. B2.1 does not change the measured paths.
- **The tracker's own package checks** (`packages/tracker-js`). B2.1 does not change the tracker. Its three browser journeys in the backend suite ran at `d374c07` (section 4), through a temporary directory junction to the installed Playwright, which was removed afterwards.

## 8. Notes

- **Facts the owner check confirms** (fact sheet sections 2 and 4): the token answer's fields and granted `scope`, the store's type from `/store/info`, that the list's `updated_at` sort matches the details' `updated_at`, and whether a reconnect installs the app once.
- **A zone whose clocks go back (the analogue of R053-02), corrected by D-142.** Salla's dates are wall times with a named zone, and the pages read show only `Asia/Riyadh`, which keeps one offset all year. Whether a store's dates can name another zone is not stated. A wall time of the hour that a zone repeats when its clocks go back does not say which time it was, and the reader read it as the first (fold 0). Four cases over Cairo's repeated hour (2026-10-29, 23:00 to 24:00 local) pinned that behavior at `ffd75b5` for the owner's answer:
  - **A list sorted by local time.** The hourly pass and the backfill accepted it. An order of the hour's second pass was recorded one hour early: as an update time it is still a lower bound, and as a creation time it is wrong by one hour.
  - **A list sorted by the true instant.** The hourly pass failed when two consecutive page probes fell on the two passes of the hour, and the backfill failed when two consecutive orders did, both with the permanent `unsupported_order`. A failed run does not move the stream's watermark, so later hourly passes would read the same hour again and fail whenever their page boundaries fell the same way, and a backfill over that window would fail each time.

  The owner answered with D-142, and `d374c07` corrects the reader (section 6): either list order now passes through the hour, a pass reads more and claims less around it, and a fact keeps the earliest instant, at most one hour from the other reading and, for Cairo, on the same local and UTC day. Which order Salla uses is still not stated. The live-check guide asks the owner for the demo store's time zone and to report any `unsupported_order`, which since D-142 means that an order listed below another is certainly newer than it.
- **Nothing posts.** While the gate holds, a Salla store has no payment methods, GP-04's authority does not apply to it, and its facts write no revenue evidence and no ledger entry.
