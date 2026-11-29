# 021-A1 connection recovery: execution evidence

Status: Phase 0 complete at `24d4dc8`; GP-01 approved as recommended on 2026-11-29 (D-115); implementation in progress on `codex/spec-021a1-connection-recovery`. Results below are only those actually observed; later phases append their own sections.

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

## 6. Proposed delivery (subject to GP-01)

- Branch: `codex/spec-021a1-connection-recovery`, created from the preparation head, whose application tree equals `main` `59b338c`, so the Spec 021 packet and its records come along without application changes (D-023).
- Files: `frontend/src/api/connections.ts`; `frontend/src/features/connections/ConnectionCard.tsx`, a new `SyncDialog.tsx`, a new pure `syncRules.ts`, `coverage.ts`, `errors.ts`; `frontend/src/i18n/en.json` and `ar.json`; tests in `frontend/tests/unit/` and journey `frontend/tests/browser/14-connections.spec.ts`; this evidence file, the tracker and the decision register.
- Not changed: backend, `contracts/openapi.json`, `frontend/src/api/schema.d.ts`, migrations, packages, environment files, live accounts.

## 7. Planned checks (not yet run)

Unit and component cases for A1-01 to A1-12; `npm run typecheck`, `npm run lint`, `npm run api:check`, `npm run build`, `npm run build:check`; journey 14 and the adjacent journeys that touch connections, in Chromium and Firefox; `git diff --check`, a link check and a diff review for secrets and unintended API, schema or dependency changes.
