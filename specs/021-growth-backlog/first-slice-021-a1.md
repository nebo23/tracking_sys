# 021-A1: actionable connection status and historical sync

Status: approved as GP-01 (D-115), implemented and independently reviewed with verified corrections on `codex/spec-021a1-connection-recovery` ([review](review-021-a1-2026-11-29.md), [evidence](evidence-021-a1.md)). Publication is authorized; PR creation and merge remain separate. Covers G01 and the connection part of G22. No new endpoint, schema, dependency, provider permission, live call or native migration. Build on the completed Spec 018 interface.

## Problem and outcome

OAuth authorization can succeed while no usable data has arrived. At the original baseline `59b338c`, the connection card showed status, coverage, freshness, quota and errors and permitted incremental sync. The backend supported explicit streams and backfill, but `frontend/src/api/connections.ts` sent `body: null` from `requestSync`. A1 completes these controls and their explanations; do not rebuild Connections or claim the runtime lacks them.

An authorized manager can choose a stream, read what history exists, request an incremental sync or a bounded extension into older history, and understand the resulting pending, delayed, failed or successful state. Read-only users receive accurate status without new mutation privileges.

## Existing API contract: verified at main 59b338c

Use the existing agency/client-scoped connection list, coverage, reconnect, disconnect and sync endpoints. The sync route is:

`POST /agencies/{agency_id}/clients/{client_id}/connections/{connection_id}/sync`

```json
{"kind":"backfill","days":30,"stream":"channel_daily"}
```

`SyncInput.kind` is `incremental` or `backfill`, default incremental; `days` is optional with API range 1..3650; `stream` is optional, defaulting to the provider's first stream. A backfill additionally requires days within that stream's `history_limit_days` and a checkpoint with `covered_from`. It extends further back from the oldest covered time, not "the last N days from today". The runtime applies provider history limits. The response names `run_id`, `kind`, `status` and `stream`; queued is not success.

The same open run kind on the same stream returns the existing run. A different kind conflicts with `sync_in_progress`. Backend errors include `connection_not_active`, `sync_required`, `invalid_stream`, `invalid_backfill`; provider unavailability and permission failures already have safe frontend mappings. Preserve server authority when state races the UI.

## Required behavior

1. Keep authorization, data coverage and freshness separate. An active connection with `not_synced` coverage says authorization succeeded and data is pending; it never says the data is ready. Partial/stale/suppressed states are not zero metrics.
2. Use server-returned stream names and limits. Known stream names are localized; unknown names get a safe text fallback. Do not hard-code YouTube-only behavior into a generic control.
3. Add a compact action/dialog using existing components: stream, action kind and, for backfill, whole-number days. Start with no implicit backfill duration; explain its semantics and show the selected stream's current range and limit before submission.
4. Incremental sync sends `kind: incremental` and the chosen stream. Backfill sends `kind: backfill`, the chosen stream and integer days. Do not invent a bulk "all streams" backend action; request one stream per deliberate action.
5. Backfill is unavailable without `covered_from` or a positive history limit; direct the manager to synchronize that stream first. Accept 1..min(3650, history_limit_days). Treat missing coverage as unknown, not permission to backfill. Still handle the server rejecting a previously valid request.
6. Disable conflicting in-flight action controls and avoid repeated submissions. Honor a returned existing run. A delayed/budget-stopped run shows its actual reason/next attempt when returned; do not create a browser retry loop or bypass quota.
7. Refresh the matching client/connection coverage after the accepted request. Continue the existing bounded polling behavior while work is queued/running. Do not retain results across client changes, disconnection or lost access; clear dialog mutation state on scope change.
8. Use existing manager checks and action constraints. No mutation is triggered by page load, a successful OAuth return, viewing a dialog or a role without permission. Backend enforcement remains decisive.
9. Explain synthetic provider choices explicitly. `syntheticProvidersEnabled` only controls availability of stand-ins; it does not prove that all live providers are disabled. Show a backend provider-unavailable response honestly, without exposing secrets or guessing a configuration value. A new server capabilities/preflight endpoint belongs to a later reviewed slice.
10. Add targeted English/Arabic explanations for reconnect, no initial sync, invalid history request, quota wait and provider unavailable. Reuse approved Connect styling, RTL, keyboard focus, accessible labels and themes. Do not introduce new branding or screen navigation.

## Candidate implementation surface

- Extend the existing `requestSync` function with a typed input from generated `SyncInput`; retain existing caller behavior where no input is supplied.
- Keep `ConnectionCard.tsx` focused; a small local sync dialog/action component is acceptable if it reduces complexity. Reuse existing dialog/form/error components.
- Update `coverage.ts`/`errors.ts` only as needed for explanations, the existing locale catalogs, and connection tests/browser fixtures.
- The API definition must remain unchanged. If a required field is absent, record the limitation and propose an additive contract instead of silently editing the backend.

## Acceptance and verification

| ID | Scenario and expected evidence |
|---|---|
| A1-01 | Active authorization + not-synced coverage: pending-data explanation, no data-ready claim and no background mutation. |
| A1-02 | A multi-stream connection: selecting the non-default stream sends exactly that stream; incremental does not send stale backfill days. |
| A1-03 | Valid 30-day backfill: exact typed body above, correct history explanation and returned run state. |
| A1-04 | Days 0, negative, fractional, blank and above min(API/provider limit): no request; clear validation. Boundary 1 and the limit are accepted. |
| A1-05 | No checkpoint or coverage unavailable: no backfill; server `sync_required` after a race remains actionable. |
| A1-06 | Same-kind repeated result and conflicting-kind 409: no duplicate client requests, no fabricated completed state, coverage refresh. |
| A1-07 | Reconnect required, disconnected, 403/404 and role revoked while dialog is open: mutation denied safely and no stale tenant data shown. |
| A1-08 | Client switch during request/polling: response cannot contaminate the new client's cache/UI. |
| A1-09 | Rate-limit, budget stop, delayed run, unavailable provider and unknown reason: distinct safe explanations; no token or provider payload displayed. |
| A1-10 | Synthetic enabled alongside real providers: correct per-provider label, no false global demo/live diagnosis. |
| A1-11 | English/Arabic, RTL, both themes, keyboard/focus and narrow layout: existing accessibility expectations preserved. |
| A1-12 | Existing reconnect/disconnect and OAuth return journeys still pass; no live provider request or new API/schema/dependency diff. |

Run relevant unit/component cases, the connection browser journeys in Chromium/Firefox, `typecheck`, `lint`, `api:check`, `build` and `build:check` using the repository scripts. Use synthetic routes and the existing disposable harness; do not migrate `tracking_sys` to make a browser test work. Backend tests are required only if an approved backend change enters the scope; that would first need a scope decision.

## Delivery phases and stop conditions

- P0: confirm authority/current base and inventory current tests; reconcile any upstream implementation that already fulfills a requirement.
- P1: typed sync input and validation with behavior tests.
- P2: status/action UI and localized explanations; permission/cache/race tests.
- P3: browser verification, adjacent regression check, documentation and exact-head evidence; commit and publish under the applicable decision.

Do not expand A1 into live-account configuration, policy refresh, native migration, new metrics, automatic onboarding jobs or a new provider. Record those gaps for subsequent slices. A1 is complete only when its acceptance evidence passes and it is reviewed; GP-01 approval and verified publication do not approve merge or deployment.
