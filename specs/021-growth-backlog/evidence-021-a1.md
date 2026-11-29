# 021-A1 connection recovery: execution evidence

Status: Phase 0 complete at `24d4dc8`; GP-01 approved as recommended on 2026-11-29 (D-115); implemented at `0b89237` and independently reviewed and corrected on `codex/spec-021a1-connection-recovery` (section 11). Publication is authorized by the owner's review request; no pull request or merge has been performed. Results below are only those actually observed, with original implementation and review evidence distinguished.

## 1. Phase 0 starting point (2026-11-29, Africa/Cairo)

| Item | Observed value |
|---|---|
| `origin/main` | `59b338c24744d343fc67a5557f98c2fb126d739a` (merge of PR 24, D-113) |
| Preparation branch | `codex/post-frontend-growth-plan` at `31d24e6`, worktree `.worktrees/post-frontend-growth-plan`, clean, equal to its remote |
| Application tree of the preparation | `git diff 59b338c 31d24e6 -- backend frontend contracts packages infra` is empty |
| Owner's main checkout | `codex/local-live-accounts` at `9c3187e` with two untracked owner files under `reports/` and `research_notes/`; not touched |
| Highest decision number on any `origin/*` branch | D-114 (this branch); next free number D-115 |
| Running containers | `tracking-e2e-frontend-database-1` (another session's disposable browser stack); not touched |
| Workstation | 6.3 GB free on C:, 2.0 GB free memory |

No upstream change after `59b338c` alters the first slice: the connection files listed in section 3 are identical on `main` and on the preparation branch.

## 2. Environment for later phases

- Python: the repository virtual environment `C:\Code\Tracking-system\.venv` (`backend/tests/README.md`). A1 needs no backend test unless a backend change enters scope, which would first need a scope decision.
- Frontend: local `node_modules` in the worktree, scripts from `frontend/package.json`: `test`, `typecheck`, `lint`, `api:check`, `build`, `build:check`, `test:browser`.
- Browser journeys: Playwright 1.64.1 browsers through `PLAYWRIGHT_BROWSERS_PATH` (see `frontend/README.md`); the disposable stack of `frontend/tests/browser/support/stack.ts`. Because another session's stack already holds its default project and ports, a journey run uses an uncommitted local copy of the stack settings with its own project name and ports, which is restored before any commit and recorded here.
- The owner's native `tracking_sys` and `.env` are not used.

Baseline at `main` `59b338c`, before any A1 change: `npx vitest run tests/unit/features/connections.test.tsx tests/unit/api/errors.test.ts` in `.worktrees/connect-main/frontend`: 2 files, 74 tests passed.

## 3. What already works (verified in code at `59b338c`)

Backend, unchanged by A1:

- `POST /agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/sync` accepts an optional `SyncInput` (`backend/app/api/connectors.py`): `kind` `incremental` (default) or `backfill`, `days` 1..3650, `stream` matching `^[a-z_]+$`, defaulting to the provider's first stream. The answer is `202` with `run_id`, `kind`, `status` (`queued` or `running`) and `stream`.
- `ConnectorAdmin.request_sync` (`backend/app/services/connectors.py`) requires a manager with write access, an active client and an active connection (`409 connection_not_active`), a declared stream (`422 invalid_stream`), and, for a backfill, `days` within the stream's `history_days` (`422 invalid_backfill`) and a checkpoint with `covered_from` (`409 sync_required`). An open run of the same kind on the same stream is returned; another kind answers `409 sync_in_progress`.
- A backfill reads the window from `covered_from - days` to `covered_from`. Adapters apply their own history limit, for example Instagram recomputes it from the current time on every page; the runtime lowers `covered_from` only to the bound the provider reports.
- Authorization enqueues one incremental run for every stream, and `schedule_syncs` enqueues each stream again after its interval. A new connection therefore has queued work before anyone presses a button.
- Coverage (`backend/app/services/connector_coverage.py`) returns per stream `state` (`not_synced`, `partial`, `complete`), `covered_from`, `complete_through`, `history_limit_days` and that stream's latest run (`sync`), and at connection level the freshness and the latest run of any stream. Run reasons stored by the runtime: `unauthorized`, `forbidden`, `rate_limited`, `retryable`, `permanent`, `budget_exhausted`, `fenced`, `client_inactive`, `connection_inactive`.

Frontend at `59b338c`:

- `frontend/src/api/connections.ts` `requestSync` always sends `body: null`, so "Sync now" requests an incremental run of the provider's first stream only (for YouTube the `channel` snapshot, for Instagram `account`).
- `ConnectionCard.tsx` shows status, freshness, the connection-level latest run with its reason and next attempt, each stream's state, range and coverage bar, and the daily allowance; it polls every 5 seconds only while the connection-level run is queued or running. Reconnect, disconnect, the OAuth return and the read-only view for analysts and client viewers work and are covered by `tests/unit/features/connections.test.tsx` and journey `14-connections`.
- Refusal sentences exist for `sync_in_progress`, `sync_required`, `connection_not_active`, `access_denied`, `provider_unavailable` and `connector_not_configured`; `invalid_stream` and `invalid_backfill` share a generic sentence.
- Stand-in providers are labelled "For testing" only in the connect dialog; a connected stand-in card is recognisable only by its "Sample ..." name. `syntheticProvidersEnabled` only decides whether stand-ins are offered.

## 4. What A1 adds (the gaps only)

1. A typed `requestSync` input from the generated `SyncInput`, with the existing call still sending no body.
2. A sync dialog opened from the card: one server-returned stream, the action kind, and for a backfill a blank whole-number days field; one stream per request.
3. Validation of days against 1..min(3650, `history_limit_days`), no backfill without `covered_from`, and no backfill offered for a stream whose limit is one day (the snapshot streams `channel`, `video_totals`, `stories`, `account`/`ad_objects` of Meta ads), with the reason shown.
4. The selected stream's range, history limit and an explanation that a backfill reads older days before the oldest stored day and stops at the provider's limit.
5. Per-stream run state and reason in the stream rows of multi-stream connections, and polling while any stream's run is queued or running.
6. An explicit "authorized, no data read yet" explanation for an active connection that has never synchronized; no data-ready claim.
7. Distinct sentences for `invalid_stream`, `invalid_backfill` and an unknown failure reason; the returned run state ("queued" or "running") in the success notice instead of a completion claim.
8. The "For testing" badge on the card of a stand-in connection, per provider.
9. English and Arabic messages, using the existing components, RTL and themes.

## 5. Contract limitations found (no change proposed for A1)

- L1: coverage does not say whether a stream's stored history already reaches the provider's limit, and the limit is adapter-specific (relative to the current time for Instagram). A1 shows the range and limit and states that the provider stops at its limit; it never promises that a backfill adds days. A later additive field (for example an oldest reachable time) would need its own decision.
- L2: there is no capability or preflight read that tells the browser which providers the server has enabled. A1 reports `provider_unavailable` and `connector_not_configured` honestly when an operation returns them and does not infer server configuration from `syntheticProvidersEnabled`.
- L3: the connection-level `sync` reports only the latest run of any stream. A1 reads the per-stream `sync` already returned; no field is missing.

## 6. Delivery (approved as GP-01, D-115)

- Branch: `codex/spec-021a1-connection-recovery`, created from the preparation head `24d4dc8`, whose application tree equals `main` `59b338c`, so the Spec 021 packet and its records come along without application changes (D-023). D-115 is recorded at `3830fab`.
- Changed: `frontend/src/api/connections.ts`; `frontend/src/features/connections/ConnectionCard.tsx`, the new `SyncDialog.tsx` and `syncRules.ts`, `coverage.ts`, `errors.ts`; `frontend/src/i18n/en.json` and `ar.json`; `frontend/src/styles/app.css` (one rule for a choice that cannot be taken, from existing tokens); `frontend/tests/unit/features/connections.test.tsx`, the new `frontend/tests/unit/lib/syncRules.test.ts`, `frontend/tests/unit/i18n.test.ts`; journeys `frontend/tests/browser/10-accessibility.spec.ts` and `14-connections.spec.ts`; this file, the tracker, the first-slice status, the decision packet and the register.
- Not changed: backend, `contracts/openapi.json`, `frontend/src/api/schema.d.ts`, migrations, `package.json` and the lockfile, the browser stack (`frontend/tests/browser/support`), environment files and live accounts.

## 7. What was built

- `requestSync` takes an optional generated `SyncInput`; without one it still sends no body.
- The card's "Sync" button (Arabic "مزامنة") opens a dialog with the server-returned streams. Each option shows its name (unknown names in the API's own word), its stored range or "Nothing stored yet", and its history limit or "Latest state only". A stream with an open run (queued, running, delayed or paused) cannot be chosen and shows its state; the dialog starts on the first stream that can be read.
- "New data" sends `{"kind":"incremental","stream":...}`. "Older history" sends `{"kind":"backfill","stream":...,"days":n}` and is offered only for a stream with a stored range and a limit above one day; the reason is shown otherwise. The days field starts blank; whole numbers from 1 to min(3650, limit) are accepted, Arabic-Indic digits included; signs, decimals, exponents and text are refused with a sentence and focus, and nothing is sent. The hint names the limit, the oldest stored day and that the provider stops at its own limit.
- The button is disabled while the coverage is not loaded or every stream has an open run. A second submit while a request is on its way is ignored. Refusals (`sync_required`, `sync_in_progress`, `invalid_backfill`, `invalid_stream`, `connection_not_active`, 403, 404) keep the dialog open with a sentence and read the coverage and the list again; when the account stops being active the dialog closes and Sync is no longer offered.
- After an accepted request the card says which stream was asked for, the number of older days, and the returned state ("It is waiting to start" or "It is running now"), never that data is ready. Following R021A1-01, the notice ends when a later coverage read removes the stream or changes its state or kind; the stream row supplies the current state.
- An active connection that was never synchronized says "Connected. No data has been read yet." with whether the first read is under way, failed, or still to be requested (by the person or by an owner or admin).
- A connection with several streams shows each stream's latest run with its reason and next attempt; a failed run whose reason has no sentence says "The sync did not finish." The card asks again every 5 seconds while the connection or any stream has a queued or running run. Following R021A1-02, delayed/budget-stopped runs schedule a coverage read at the earliest valid next attempt, bounded between 5 seconds and the browser's maximum timer; stale open-run coverage also refreshes on return to the tab. These are reads only, never new sync requests or quota overrides.
- A stand-in connection shows "For testing" on its own card.

## 8. Original implementation checks at `0b89237` (2026-11-29)

All commands ran in `.worktrees/spec-021a1-connection-recovery/frontend`, with `node_modules` linked to the `main` worktree's installed copy (same `package-lock.json`). The original implementation tree is `0b89237`; its parent is `3830fab`. This evidence is historical when copied into later preparation branches.

| Check | Result |
|---|---|
| `npx vitest run` (all unit and component tests) | 42 files, 738 tests passed; the connection file has 87 cases, the new rules file 31 |
| `npm run typecheck`, `npm run lint` | passed, no finding |
| `npm run api:check` | "The contract types match contracts/openapi.json." |
| `npm run build`, `npm run build:check` | passed; first page 7 script files, 831.41 kB; "No secret, key, token or backend setting was found." |
| Chromium journeys 10 and 14 together | 24 passed (7.3 min) |
| Chromium journeys 13, 14, 16, 20, 23 | 8 passed (1.8 min) |
| Firefox journey 10, English light and dark | 10 passed (4.4 min) |
| Firefox journey 10 Arabic light and dark and the phone cases, with journey 14 | 14 passed (5.8 min) |
| Firefox journeys 13, 16, 20, 23 | 6 passed (1.3 min) |
| `git diff --check` | passed |

Journey 10 scans the new dialog with axe-core (WCAG 2.2 AA tags) in English and Arabic, light and dark, and at 390 pixels, with no finding and no horizontal overflow. Journey 14 requests a sync of the stand-in provider's one stream, checks that one request was sent, and requests 30 older days of the stand-in channel's days after checking that the snapshot stream offers no older history; the stored range then moves back.

Failures seen on the way, and what was done:

- Unit: the first run of the refusal cases looked for the card through the page that an open dialog hides from assistive technology (`aria-hidden`); the assertion now reads the page text. The i18n sample gained the `stream` and `max` arguments.
- Journey 14, first Chromium run: the success notice kept saying "It is waiting to start" after the run had finished, and Playwright's text match is a substring. The stale sentence was a defect: the notice now ends once a later coverage read shows the stream without an open run (unit case "ends the news of a request"; with the clearing line removed that case fails, checked by a temporary mutation that was reverted). Run-state checks in the journey are now exact.
- Journey 14 after journey 10 in one Chromium run: a worker pass reads at most ten runs of every account of the stack, so the stand-in channel's multi-page first reads were still open when the journey compared ranges. The journey now runs passes until one finds nothing to read before and after the backfill; the order 10 then 14 then passed in both browsers.

Environment deviation: another session's disposable stack (`tracking-e2e-frontend`, ports 56434, 8010, 5183) was running, so a scratch runner outside the repository replaced only the project name, database name and ports in `frontend/tests/browser/support/stack.ts` (`tracking-e2e-a1`, 56444, 8020, 5193) for each run and wrote the original bytes back afterwards, checking the SHA-256. `stack.ts` has no change in the commit. Playwright 1.64.1 browsers came from `PLAYWRIGHT_BROWSERS_PATH` as `frontend/README.md` describes. Each run's global teardown removed its stack; the other session's stack was not touched.

No backend test was run: A1 changes no backend file. No live provider, native `tracking_sys`, `.env` or real account was used.

## 9. Acceptance cases

| ID | Evidence |
|---|---|
| A1-01 | Unit "an account authorized but not read yet": queued, delayed, failed and idle first reads, a member's sentence, no request other than reads; journey 14 before the first read |
| A1-02 | Unit "sends exactly the data chosen, and no days with a read of new data" |
| A1-03 | Unit first sync case and "asks for older history in whole days ..."; journey 14 backfill step |
| A1-04 | Unit refusals of blank, 0, -3, 1.5, 1e2, "30 days", 731 and 3651, and acceptance of 1, 730, 3650 and Arabic-Indic 30; rules test |
| A1-05 | Unit "offers older history only where a stored range can be extended" and the `sync_required` race |
| A1-06 | Unit open-run streams, every stream open, one request for repeated submits, `sync_in_progress`, a running answer and the end of the notice; journey 14 |
| A1-07 | Unit `connection_not_active` while open, 403 and 404; the existing read-only roles case |
| A1-08 | Unit "keeps a late answer for one client off the page of the next client" |
| A1-09 | Unit per-stream delayed, paused and unknown failure, connection-level unknown failure, and an unreadable coverage (`provider_unavailable`) |
| A1-10 | Unit stand-in and product cards; journey 14 |
| A1-11 | Unit Arabic case (RTL, Arabic digits, Escape returns focus); journey 10 in both languages and themes and at 390 pixels |
| A1-12 | Existing reconnect, disconnect and OAuth-return unit cases and journeys 13, 14, 16, 20 and 23 pass; no API, schema or dependency change |

## 10. Remaining limitations and next steps

- L1 to L3 of section 5 remain. A stream already at its provider's limit can accept a backfill that adds no day; the dialog says the provider stops at its limit but cannot say in advance that nothing is left to read.
- The Sync button is not offered while the coverage cannot be read; the card then shows the coverage error with Retry.
- The success notice can end early when a coverage read that started before the request answers after it; the stream's own row still shows the run.
- Independent review and its corrections are recorded in [the review report](review-021-a1-2026-11-29.md). PR creation and merge remain separate decisions (D-115). The next slices of the program keep their own gates (GP-02 to GP-12).

## 11. Independent review corrections (2026-11-29)

The owner requested review and publication if verification succeeds. The [review report](review-021-a1-2026-11-29.md) records R021A1-01 (stale request acknowledgment), R021A1-02 (automatic recovery after a delayed/budget-stopped run), and R021A1-03 (program status reconciliation), including the failing regression evidence and final check results. Its published correction commit is `81376cc`, a child of `0b89237`.

The final full frontend suite passes 750 tests in 42 files, including 95 connection cases and 35 sync-rule cases. Typecheck, lint, API consistency, build and bundle checks pass; the first page remains 831.41 kB. The report distinguishes the two targeted browser passes from the original implementation's wider journey evidence. No backend, schema, API, dependency, provider configuration or live-account change is included.
