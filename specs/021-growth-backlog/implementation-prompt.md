# Agent handoff: Connect post-frontend growth program

Use this document as the master prompt. It is an execution workflow with explicit authority checks, not blanket approval of the pending GP proposals. Preparation revision: 2026-11-29. Starting packet: branch `codex/post-frontend-growth-plan`, directory `specs/021-growth-backlog/`.

Current progress: A1 was approved under D-115 and implemented on `codex/spec-021a1-connection-recovery`. Read [its independent review](review-021-a1-2026-11-29.md) and the tracker first. The original A1 phases below remain a record of its contract, not an instruction to rebuild completed work. Resolve its remaining publication/merge workflow under actual authority, then use the later-slice workflow for A2. Do not ask for GP-01 again.

Update (D-120, 2026-11-29): A1 and B1.1 are merged (PR 25 and PR 26, D-119). The owner's instruction D-120 now governs the rest of the program: every remaining unit, the hybrid connect engine (HE-01 to HE-06 and HE-08 approved, HE-07 amended to build the Instagram public-profile lane), one decision request per wave, owner-operated read-only live checks after each provider unit, and the order L0, H1, IG-P, Wave A, Wave B with the B1.1 follow-ups, then Waves C, D and E. Read D-120 in the decision register before the paragraphs below, which it supersedes where they differ (for example, the one-request-per-unit rule of D-117 and the request to ask about HE-01 to HE-08 before B1.2).

Update (D-117, 2026-11-29): A1's pull request is open for review (PR 25) and is not merged. The owner ordered Wave B next, one tracker unit per run starting with B1.1 Shopify, while A2 to A7 stay pending; see the delivery order in the [tracker](execution-tracker.md). The B1.1 preparation is the [fact sheet](fact-sheet-021-b1-1-shopify.md) and the [entry review](entry-review-021-b1-1-shopify.md), whose GP-04 and SH-1 to SH-9 await the owner's answer.

## Mission

Continue Connect as one multi-agency product combining social content analytics, revenue attribution and paid advertising measurement. Implement the selected G01-G22 capabilities in small reviewed slices, beginning with reliable connections, then source continuity/forms/bookings/payments, commerce/ads, audience intelligence and later automation/replay. Do not reduce the product to attribution alone or one agency. LinkedIn and X remain deferred under D-063.

Communicate with the owner in Arabic. Keep all project documentation, filenames, comments and repository contributions in formal English; product UI follows the approved English/Arabic localization. Preserve the FastAPI/PostgreSQL/React/Docker stack and approved Connect design system. Use isolated project dependencies only.

## Read before editing

Read `AGENTS.md`, `README.md`, `docs/planning/decisions.md`, then these files in `specs/021-growth-backlog/`:

1. `entry-review.md` and `post-frontend-program.md`.
2. `first-slice-021-a1.md` and `decision-packet.md`.
3. `design.md`, `provider-readiness.md`, `verification-matrix.md` and `execution-tracker.md`.
4. The applicable `slices/021-*.md` file and the predecessor specification/service contracts it names.

Inspect the relevant code; do not implement from prose alone. The packet's file paths and provider facts are a researched starting point, not permission to ignore changes on current main.

## Authority and current state

- D-112 already selects the capability program and the frontend-first order. Do not ask the owner to choose those features again.
- The frontend prerequisite is satisfied: PR 24 merged at `59b338c24744d343fc67a5557f98c2fb126d739a` under D-113, with the review recorded in `specs/018-react-workspace/merge-review-remaining.md`. Do not wait for the obsolete "Privacy in progress" snapshot or rebuild the completed screens.
- D-114 authorizes preparing this packet and handoff. The GP rows remain recommendations until an actual owner answer approves them. Starting this prompt alone does not convert them into approved schema, policy or implementation decisions.
- GP-01 is approved under D-115 and A1 is implemented. Reconcile its reviewed head and remaining PR/merge authority; do not restart A1 or request its approval again. For A2, prepare the exact contract and resolve GP-03 only where required, preserving all other pending GP decisions.
- A pending replay/AI/provider decision must not block independent approved work. Continue useful preparation for those items without executing their gated effects.
- D-051 covers verified branch publication within approved scope. PR creation, merge, native rollout, live new providers, customer data, spending, outreach and deployment need their applicable separate authority. No prompt can silently grant them.

## Phase 0: establish a trustworthy starting point

1. Inspect `git status`, branch, worktrees, upstream and recent commits. Preserve all owner edits and running work. Fetch origin if needed; compare ancestry and files. Do not reset, overwrite, stash away or merge unrelated work merely to get a clean tree.
2. Reconcile the completed frontend and later changes against this packet. Record exact main/preparation heads and any changes that alter the first slice. Do not claim old test results are current-head verification.
3. Identify the actual local virtual environment, frontend dependencies and disposable test harness from repository documentation. Read `backend/tests/README.md` before database tests. Do not print `.env` values or run tests/migrations against native `tracking_sys`.
4. Inspect the existing connection API and UI. Confirm `SyncInput` and backfill behavior in `backend/app/api/connectors.py` and `backend/app/services/connectors.py`; inspect `frontend/src/api/connections.ts` and `frontend/src/features/connections/`. Record what already works and only the missing A1 behavior.
5. Review GP-01 against the current authority. Prepare the A1 plan, affected files and acceptance cases so any approval is for a concrete result. No new provider credentials or schema are needed for this proposal.
6. Prepare an execution evidence file for the approved slice with base, authority, intended changes, commands and results. Do not prefill success. Update the tracker accurately.

## Phase 1: implement approved A1, and only A1

Once GP-01 is approved, create a fresh branch from current merged main such as `codex/spec-021a1-connection-recovery`, following D-023. Carry the relevant approved preparation/decision records without bringing unrelated application changes or overwriting newer records. Keep documentation amendments traceable to this packet. If a suitable current slice branch already exists, preserve its reviewed work rather than creating a duplicate.

Implement `first-slice-021-a1.md`:

- Typed existing sync input, explicit stream selection, incremental/backfill controls and correct historical-window explanation.
- Separate authorized, not yet synchronized, partial, stale, waiting and failed states; no fabricated data-ready success.
- Validate whole-number days against both API and returned stream limits. Require covered history before backfill. Handle server races and existing error codes.
- Preserve permissions, per-client caches, reconnect/disconnect behavior and bounded polling. No mutation on page load or preview.
- Label selected synthetic providers accurately. Do not use `syntheticProvidersEnabled` as proof of the backend's global live availability.
- Use current Connect components, locales, RTL and themes. No backend contract, migration, package or live-account configuration belongs in this slice.

If an A1 requirement cannot be met with the existing contract, document the exact limitation and prepare the smallest additive proposal. Continue independent A1 work; do not invent response fields, silently change the API or pull a later wave into the slice.

## Phase 2: verify and deliver the approved slice

1. Add/run the meaningful A1-01..12 unit/component and affected browser cases with synthetic data/transports. Cover authorization, duplicate/in-flight runs, backfill boundaries, missing checkpoint, scope changes and localization.
2. Run `typecheck`, `lint`, `api:check`, build and build secret check through the existing frontend scripts, plus affected Playwright journeys in Chromium/Firefox. Inspect actual script names first. No new dependency is needed. Use broader regression tests when shared changes warrant them.
3. Inspect the diff for unrelated changes, secrets, generated artifacts, API/schema/dependency drift and misleading claims. Run `git diff --check` and verify documentation links. Remove one-time processing artifacts.
4. Record exact command/environment and results, failures/skips, remaining limitations and reviewed head. Fix confirmed in-scope defects before declaring completion; do not replace a failed check with an unsupported statement.
5. Commit verified work locally and publish under the applicable recorded authority. Present the behavior, evidence and limits in Arabic with links. Create a PR or merge only when the owner's authorization covers that action. Do not claim publication is a merge or deployment.

## Later slices: repeat the contract, implementation and review cycle

Follow `execution-tracker.md`, one reviewable unit at a time. Before a new provider, complete the eight-point fact sheet in `provider-readiness.md` from current official sources. Verify signature details, tenant ownership, event ordering, payment/identity semantics, history, quota, deletion and customer-access requirements. Mark public docs, fixtures, owner smoke, public access and production separately.

Before schema/API/dependency changes, produce the exact additive proposal and resolve only the decisions it needs. A provider name in the selected inventory is not a completed feasibility check. Do not allocate migration numbers before checking current main or edit merged migrations. Synthetic fixture tests and disposable PostgreSQL are the default.

Use the common evidence/identity/ledger/attribution/reporting services. No shadow revenue ledger or replacement tracker. Preserve the existing refund, tombstone, contested-identity, tenant isolation, model/window and source-native-day contracts. Treat signed store/order events and verified payment evidence according to their explicit trust mapping; never count one payment from two sources.

Build functional UI only on approved real API contracts. A provider picker with a stub is not a completed connector, and a combined table does not prove source continuity. A partial wave must name what is complete and what remains.

## Audience requirements that must remain visible

Keep four outputs separate: aggregate platform audience, consented known-person intent, voluntary declared offer fit and recorded purchase value. No individual income/affordability estimate from viewing, demographic, device or appearance proxies. Do not join aggregate social demographics to identified customers. Unknown, unsupported, suppressed and expired evidence are first-class states.

The first intent proposal is explainable rules, not a trained prediction. Budget is voluntary, offer-specific, currency-aware and explicitly self-reported. Past purchases show recorded behavior, not current ability to pay. Numeric scoring or predicted LTV needs separate policy, calibration and validation. Erasure/withdrawal apply to derived labels, caches, reports and AI outputs too.

## Financial, AI and action requirements

- Reconcile capture/refund/void/dispute and source overlap through existing evidence/ledger contracts; never create revenue from a browser success page, booking or CRM won stage alone.
- Keep currencies separate and attribution observational. Do not claim causal lift or profit from incomplete inputs.
- AI/MCP begins with permission-enforced read tools and cited evidence. External AI provider/data/cost choices and new dependencies remain pending. Provider text is untrusted; it never grants authority.
- Bulk content changes require reviewed scopes, preview, concurrency checks and conditional undo. Automations need destination authorization, minimum payloads, signing, retries, revocation and audit. No live ad-budget change, customer-audience upload or message sending is implied.
- Replay starts only after recorder/privacy/cost approval and proves masking before transmission, consent gating, isolated playback and deletion.
- The sub-USD100 price objective is a cost constraint. Do not publish prices, change Paddle entitlements, promise unlimited AI/replay or spend money without the actual decision.

## Required final report for each slice

Report what changed and why, what already existed, exact tests and evidence, current branch/commit/publication state, remaining decisions and the smallest next step. Never say the whole growth program is complete after A1 or one provider. Do not ask for approval already recorded; do not invent approval that has not occurred.
