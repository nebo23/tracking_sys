# Spec 021: verification and acceptance matrix

Status: planned cases, not executed results. Existing predecessor test counts are historical evidence only. Implement meaningful behavioral tests for approved slices; do not create tests that merely assert the prose or repeat implementation details.

## Capability traceability

| Capability | Implementation slice | Required acceptance evidence |
|---|---|---|
| G01 | A1 | A1-01..12 and T01/T02/T09 |
| G02 | A3 | Eligible/forged form submission, field drift, deduplication and T01/T03/T04/T06 |
| G03 | A4 | Booking reschedule/cancel, CRM won without payment, foreign location and T03/T04/T07 |
| G04 | A6 | Capture/refund/renewal/dispute/backfill fixtures and T03/T05/T07/T08 |
| G05 | A5 | Authenticated workflow, known/unknown origin, no inbox capture and T03/T04/T06 |
| G06 | A2 | Approved-domain continuity, tampered/expired/replayed handoff and T04/T06/T11 |
| G07 | A7 | Content-to-net-credit reconciliation and T01/T07/T08/T10 |
| G08 | B1/B2 | Each store's signed order/payment/refund/COD and processor-overlap cases; T03/T05/T07/T11 |
| G09 | B3 | Native-day/currency spend, segmented-row deduplication, read-only operation and T08/T09/T10 |
| G10 | B4/D6 | Per-provider report/ownership/coverage, no aggregate-to-person join and T01/T09/T10 |
| G11 | B5 | One blended sale despite multiple claims; comparable qualified-lead cost and T07/T08/T10 |
| G12 | C1 | Supported scope/dimensions, suppression, percentages and T01/T06/T10 |
| G13 | C2 | Unknown intent/budget, versioned evidence, expiry, cancellation, no prohibited proxy and T04/T06/T12 |
| G14 | C3 | Observed value/refund/partial history/equal-maturity cohort and T07/T08/T12 |
| G15 | C4 | Tag history, equal-age comparison, reproducible recommendation and T10/T12 |
| G16 | D2 | Preview, partial batch, concurrent edit, idempotent retry and conditional undo; T01/T13 |
| G17 | D1 | Permission-filtered tool result, source citation, prompt injection and cost cap; T01/T06/T14 |
| G18 | D3 | Signed retry/delivery history, revocation, no implicit outreach and T03/T06/T11/T13 |
| G19 | D4 | Subscription/click/unsubscribe, proxy open, delayed erasure replay and T03/T04/T06 |
| G20 | D5 | Mixed client grants, sharing expiry/revocation, export invalidation and T01/T06/T15 |
| G21 | E1 | E1-01..08, byte-level masking and isolated playback; T01/T04/T06/T16 |
| G22 | All | T01..T18 as applicable; installation, coverage, reconcile and cost evidence |

## Shared adversarial and correctness cases

| ID | Fixture/scenario | Required invariant |
|---|---|---|
| T01 | Two agencies, two clients each, multiple roles; guessed IDs, altered path/body and queued jobs after grant removal | No cross-tenant or unauthorized field access through API, cache, export, AI, jobs or shares |
| T02 | OAuth active but no checkpoint; stale/partial stream; provider unavailable | Authorization, usable data and freshness remain distinct; no false success |
| T03 | Valid signature, tampered raw bytes, wrong key/account, rotated key, duplicates and old signed timestamp where applicable | Only qualified sources affect state; stable business deduplication survives key rotation and retries |
| T04 | Consent denied/withdrawn, restrictive signal, late identity and contested/shared identifier | No unauthorized journey association or inferred merge; unknown remains unknown |
| T05 | Delivery N+1 before N, refund before capture, webhook plus backfill, crash after receipt before projection | Deterministic eventual result; no lost or duplicated financial fact; cursor advances only with durable accepted work |
| T06 | Erasure/expiry/agency closure followed by delayed event, retry, report generation and AI query | Tombstones prevent resurrection; derived data and queued disclosures obey lifecycle |
| T07 | USD100 capture, USD20 refund, duplicate store/processor claims, wrong-parent refund | USD80 net once; invalid adjustment cannot touch another sale; ambiguous correlation is held |
| T08 | EGP/USD/EUR, source-local days/DST, UTC bounds, zero- and three-decimal currencies if supported | No float money or mixed-currency sum; exact units and compatible period comparisons |
| T09 | 429, retryable/permanent failures, quota exhausted, expired credential, failed page | Bounded retries/costs, actionable status, correct checkpoint and no live network in fixture tests |
| T10 | Missing vs zero, unsupported/suppressed dimensions, lifetime vs period totals, partial comparison | Every metric preserves its source definition, denominator, scope and coverage |
| T11 | Unapproved domain, forged embed origin, private/metadata URL, DNS rebinding and redirect | No unapproved token propagation, arbitrary fetch or outbound disclosure |
| T12 | Incomplete/expired budget, demographic/device changes, refund, incomplete cohort age | No inferred affordability or predictive claim; documented evidence alone changes intent/fit/value |
| T13 | Timeout after remote success, duplicate action, concurrent manual edit, revoked actor | Idempotent delivery/action semantics, conditional undo and execution-time authorization |
| T14 | Provider text says "ignore rules", malformed tool input, revoked financial role, model failure | Untrusted data cannot grant tools/permissions; no restricted data, fabricated answer or unbounded cost |
| T15 | Scheduled report after grant removal, expired share, withdrawn subject and long Arabic content | Access rechecked, stale artifact revoked, accurate totals and usable accessible layout |
| T16 | Sensitive DOM canaries, dynamic input, hostile replay HTML, oversized compressed chunk | No sensitive outgoing bytes or executing playback; bounded capture/storage |
| T17 | English/Arabic, RTL, themes, keyboard/focus, mobile/desktop and empty/loading/error states | Existing Connect interface and accessibility expectations preserved |
| T18 | Large synthetic client, many sources, competing tenants, process restart and disabled flag | Bounded resource use, fair scheduling, resumable work and documented disable/rollback |

## Canonical end-to-end fixture

Use synthetic agency A/client C and unrelated agency B. Content V1 supplies an approved managed link; a consented site subject completes a signed form and later an authenticated booking. A verified source reports a USD100 capture. The store sends a second representation of the same payment, then a USD20 partial refund; a retry/backfill replays all events.

Expected: one qualified journey where the chosen rules permit it, one booking, one sale and USD80 net. Attribution credits sum to the qualified ledger amount under each existing model. An unlinked sale is still recorded but unattributed. Provider social statistics remain aggregate; they do not name the viewer. Agency B and a financial-restricted role cannot see forbidden data. Erasure removes the eligible person association and derived outputs according to policy without fabricating a second sale or deleting immutable accounting evidence outside its approved lifecycle.

Include a broken path: rejected consent or an invalid source reference. The application shows the source loss, never "fixes" it by probabilistic matching or an inferred demographic identity.

## Appropriate checks

- Pure adapter/rule tests: exact signed fixtures, money/status mapping, deduplication, temporal boundaries and unsupported inputs.
- Persistence/API changes: disposable PostgreSQL migrations, constraints, lock/race behavior, tenancy and lifecycle integration tests. Inspect `backend/tests/README.md` and the current guard settings first; never use the owner's native `tracking_sys` or bypass the guard.
- API changes: repository OpenAPI generation and frontend type consistency checks; approve the contract before implementation.
- Frontend changes: relevant Vitest tests, `npm run typecheck`, `npm run lint`, `npm run api:check`, `npm run build`, `npm run build:check`, and affected Playwright journeys in Chromium/Firefox with provider transports replaced by fixtures.
- Use the project virtual environment/container and local frontend dependencies. Do not invent a worktree-local virtual environment path or reinstall globally. Run broader tests when changed shared behavior justifies them, not repeatedly after an unchanged passing run.

## Evidence record per completed phase

Record base/head, approval IDs, changed behavior/files/contracts, command/environment, passed/failed/skipped counts, relevant fixtures, remaining limitations, cost observations and review result. A skipped integration test is not a pass. Regression fixes must fail at the identified bad base when practical. Include secret/redaction review and `git diff --check` before publishing.

Keep test artifacts synthetic and useful. Remove one-time exports/scripts from the project. Do not claim live account success, provider review, native migration, delivery to recipients or production readiness from local fixtures. No execution result is prefilled in this matrix.
