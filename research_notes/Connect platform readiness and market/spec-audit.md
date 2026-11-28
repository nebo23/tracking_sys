# Connect specification and repository readiness

Research date: 2026-11-29, Africa/Cairo. Reviewed checkout: `C:/Code/Tracking-system`, branch `codex/local-live-accounts`, commit `9c3187e`. This is a specification, implementation-surface and verification audit, not a claim to have independently security-reviewed every line or rerun every database/browser scenario. All project notes are in English under the working agreement.

## What has actually been implemented, and what is still in progress?

### Takeaway

Connect already contains the principal multi-agency social analytics and attribution product, including persisted identity, revenue, attribution, reports, billing backend and most customer-facing screens. It is a substantial local development product; public commercial readiness is a different milestone and is not yet established. The remaining frontend round is active work, while quality/release readiness and production operations remain draft specifications.

### Cited Findings

The following matrix reconciles the specifications with their later decisions and implementation records. A historical `spec.md` heading alone is not reliable when it conflicts with a subsequent approved implementation and merge. The parent independently verified the GitHub PR states and remote refs; the local checks found `HEAD...origin/codex/local-live-accounts = 0/0` and `main...origin/main = 0/0`. Main is `b368874`, the merge of PR 23. No branch was switched or merged by this researcher. [Specification index](C:/Code/Tracking-system/specs/README.md:23), [working agreement](C:/Code/Tracking-system/AGENTS.md:2), [PR 23](https://github.com/nebo23/tracking_sys/pull/23).

| Spec | Implemented capability and evidence | Current status and commercial boundary |
|---|---|---|
| 000 | Discovery, the inventory of 109 source features and 16 ideas, decision register. [Spec](C:/Code/Tracking-system/specs/000-discovery/spec.md:7) | Planning record; original launch platform, customer-load, legal and feature-subset questions are not all closed. Later decisions selectively resolve parts. |
| 001 | FastAPI, PostgreSQL/SQLAlchemy/Alembic, settings, health/readiness, isolated dependencies and Docker. [Spec](C:/Code/Tracking-system/specs/001-foundation/spec.md:13) | Merged in PR 1; infrastructure foundation is not production hosting. |
| 002 | Agencies/clients, membership and roles, email/password, verification OTP, Google sign-in, invitations, API keys and audit records. [Spec](C:/Code/Tracking-system/specs/002-tenancy-access/spec.md:7) | Merged, with downstream permissions enforced in later slices; production mail and public OAuth configuration are separate. |
| 003 | Consent, minimization, token encryption, tombstones, deletion and recovery contracts. [Spec](C:/Code/Tracking-system/specs/003-privacy-data-policy/spec.md:2) | Contract-level completion and consumers implemented in later specs; a real backup/restore deletion-journal drill remains 019/020 work. Do not claim legal certification. |
| 004 | Browser/server event contracts, scoped deduplication, signature and payload checks, consent and event diagnostics. [Spec](C:/Code/Tracking-system/specs/004-event-collection/spec.md:7) | Merged PR 3; browser purchase signals do not prove payment. Public customer intake has remaining commercial/privacy/hosting gates. |
| 005 | Managed links, UTM/campaign/content registry, redirects, custom-domain verification, strict-consent website tracker and form minimization. [Spec](C:/Code/Tracking-system/specs/005-links-tracker/spec.md:11) | Merged PR 4; public DNS/TLS and actual customer-site deployment are not proven by fixture tests. No social publishing/scheduling feature. |
| 006 | Client-scoped pseudonymous people, deterministic trusted identity assertions, journeys, merge/unmerge, conflicts, erasure. [Joint evidence](C:/Code/Tracking-system/specs/006-identity-journey/joint-evidence.md), [identity guide](C:/Code/Tracking-system/docs/engineering/identity-and-ledger.md) | Implemented with 007-B/C and merged PR 15. The old `spec.md` still says draft; that is stale. The People UI is part of active remaining-screen work, not missing backend identity. |
| 007 | Exact-money ledger, payment/refund/chargeback/reversal/reconciliation, persisted projection and sale-to-person association. [Guide](C:/Code/Tracking-system/docs/engineering/identity-and-ledger.md:67) | 007-A and 007-B/C merged. Currency totals stay separate; no approved universal FX provider. Known rebuilding cost A3 requires capacity work. |
| 008 | Persisted First Click, Last Click and Linear attribution, 30-day default window, versioned credit/rebuild/refund handling and reconciliation. [Spec](C:/Code/Tracking-system/specs/008-attribution-engine/spec.md:2), [guide](C:/Code/Tracking-system/docs/engineering/attribution.md) | 008-A/B merged. Model credit is an evidence-based allocation, not proof that viewing content caused a sale. |
| 009 | OAuth lifecycle, sealed tokens, workers/checkpoints, retries/backoff/quotas, coverage, freshness and webhooks. [Spec](C:/Code/Tracking-system/specs/009-connector-runtime/spec.md:2) | Merged; bounded worker passes exist. Durable production scheduling, monitoring and service objectives remain 020. |
| 010 | Instagram professional-account adapter, account/media/story metrics, synthetic fixtures and an owner-test live feasibility run. [Spec](C:/Code/Tracking-system/specs/010-instagram/spec.md:2) | Adapter implemented; D-110 additionally authorizes the owner's real account locally. Customer-account access/App Review/Advanced Access remain separate. See connector diagnosis for actual local blockers. |
| 011 | YouTube Data + Analytics adapters, channel days and video totals, coverage/delay rules, deletion/reconnect controls and owner-test live evidence. [Spec](C:/Code/Tracking-system/specs/011-youtube/spec.md:2) | Implemented and merged PR 11; Phase 4 has a separate published worktree. Customer OAuth verification/use remains distinct from the owner's local account. |
| 012 | LinkedIn proposal. [Spec](C:/Code/Tracking-system/specs/012-linkedin/spec.md:2) | Intentionally deferred by D-063 and the owner's current request. Do not work on it or count it as an immediate defect. |
| 013 | X proposal. [Spec](C:/Code/Tracking-system/specs/013-x/spec.md:2) | Intentionally deferred; access economics require a future decision. |
| 014 | Meta spend ingestion, consented verified-conversion outbox/deduplication, live adapter code and ROAS contracts. [Spec](C:/Code/Tracking-system/specs/014-ad-spend-capi/spec.md:2) | Merged PR 12; verified against synthetic Meta-shaped fixtures only, live Meta advertising calls remain off/gated. This is not evidence of live CAPI delivery. |
| 015 | Paymob evidence/callbacks, CSV/manual fallback, Cal.com bookings, neutral signed CRM events and WhatsApp ad-referral capture. [Spec](C:/Code/Tracking-system/specs/015-business-integrations/spec.md:2), [correction tracker](C:/Code/Tracking-system/specs/015-business-integrations/review-corrections-tracker.md) | Merged PR 13; synthetic senders/fixtures, no real payments. WhatsApp stores ad referrals, not a general chat inbox or conversational CRM. Named CRM native connectors are not implemented merely because the neutral webhook exists. |
| 016 | Social/spend/revenue reports, previous-period comparisons, attribution/model comparison, ROAS/CPL/funnel, bounded CSV, retained exports, schedules and branding. [Guide](C:/Code/Tracking-system/docs/engineering/reporting.md:4) | A/B/C merged. Reports read stored evidence; scheduled report execution still needs the production scheduler/mail. PDF and external-recipient reporting are not included. |
| 017 | Plans/limits, 30-day closure grace, offboarding export/purge, agreements, Paddle billing backend, 14-day trial, hold/cancellation/invoices. [Spec](C:/Code/Tracking-system/specs/017-saas-lifecycle/spec.md:2), [billing guide](C:/Code/Tracking-system/docs/engineering/billing.md), [PR 22](https://github.com/nebo23/tracking_sys/pull/22) | A/B/C merged. Paddle account, real prices and live sandbox verification are not yet commercial readiness evidence. Current development plan limits are not approved sale prices. |
| 018 | English/Arabic React application, light/dark, agency/client navigation, auth, clients/team/keys/audit, connections, links/tracking/integrations, analytics/attribution/settings/reports. [Frontend guide](C:/Code/Tracking-system/frontend/README.md:4), [screens](C:/Code/Tracking-system/specs/018-react-workspace/screens-a-to-z.md:15) | A-G merged PR 23. D-109 sign-in changes are on the local-live branch. Remaining-screen branch has P1 committed and active local changes: billing, People/privacy and viewer branding must not be called completed without phase evidence. |
| 019 | System-level quality, load/security, recovery, data reconciliation and owner acceptance. [Spec](C:/Code/Tracking-system/specs/019-quality-security/spec.md:2) | Draft, not implemented as a release gate. Existing unit/integration/browser tests are substantial but do not replace this stage. |
| 020 | Staging/production, secrets/key custody, TLS/DNS, scheduler, monitoring/alerts, migrations, backup/restore, rollback and release sign-off. [Spec](C:/Code/Tracking-system/specs/020-production/spec.md:2) | Draft. No general production-ready/deployed claim is supportable. |
| 021 | Growth backlog preserving deferred features: native SDKs, replay, AI, SSO, payouts and causal measurement require separate experiments/specifications. [Spec](C:/Code/Tracking-system/specs/021-growth-backlog/spec.md:7) | Backlog, not implicit launch scope or implementation approval. |

The current contract contains **185 HTTP operations across 150 paths**, counted directly from `contracts/openapi.json`; the migrations folder has **34 revisions**, with head `0034_saas_billing`. These are inventory counts, not a quality metric. [Contract](C:/Code/Tracking-system/contracts/openapi.json), [migration head](C:/Code/Tracking-system/backend/migrations/versions/0034_saas_billing.py:38).

The committed remaining-screen phase P1 adds the offboarding download, `membership_id`, export-permission wording and agreement-version safeguards. Its existing record reports 628 frontend tests and 1,030 backend unit tests; those are historical phase evidence, not today's rerun. The parent observed substantial uncommitted billing/People UI work in that worktree; it was preserved. [Remaining-screen plan](C:/Code/Tracking-system/.worktrees/spec-018-remaining/specs/018-react-workspace/entry-review-remaining.md:11), [P1 evidence](C:/Code/Tracking-system/.worktrees/spec-018-remaining/specs/018-react-workspace/evidence-018-remaining.md:5).

### Inferences

- A truthful development demo can show an agency managing clients, reading sourced social performance, creating tracked links, following consented first-party leads, reconciling verified revenue/refunds, comparing attribution models, and producing client reports. The demonstration must say which numbers come from synthetic fixtures and which from an authorized real account.
- The most coherent first customer is a small agency or creator-led business with a website and measurable lead/payment events. A creator who only wants public view counts gets less differentiation from the existing attribution investment.
- The number of connector names understates implemented work: website tracking, CSV, signed generic integration events, Paymob, Cal.com and WhatsApp referral capture are data inputs too. Conversely, synthetic connector support must not be counted as production onboarding availability.

### Gaps

- There is no exhaustive line-by-line audit of every implementation or independent penetration test in this review.
- No migrations, integration tests, live provider calls, customer data intake or account changes were performed by this researcher. Native database and current connector diagnosis are owned by the companion investigation.
- This audit did not execute the remaining worktree's uncommitted code or alter that worktree.

## What does the platform measure, and what can it honestly promise?

### Takeaway

The product combines two evidence streams: platform-reported aggregate performance, and first-party visits/leads/payments that can be linked under consent. It cannot identify every social viewer or prove that every view caused a sale. Its defensible value is showing measured performance and traceable business outcomes together while making unknown and unavailable data explicit.

### Cited Findings

- The Instagram catalog covers account reach/views/interactions and content-specific counts, watch-time/skip-rate fields where supported. The YouTube catalog covers channel/video views, engaged views, watch duration/percentage, interactions, subscribers and playlists, plus separate public totals. These are the repository's implemented catalogs, not a fresh assertion that every field is available for every account today. [Catalog](C:/Code/Tracking-system/backend/app/reporting/catalog.py:155).
- Daily activity is distinct from the lifetime performance of content published during a selected period; the latter is not falsely presented as views earned during that period. Coverage, missing/unsupported, stale and provisional states are explicit. [Reporting guide](C:/Code/Tracking-system/docs/engineering/reporting.md:38), [social views](C:/Code/Tracking-system/docs/engineering/reporting.md:75).
- The API exposes social, spend, revenue, attribution, ROAS and funnel reports; it does not silently sum currencies or non-additive reach, or collapse model results into a single fabricated result. [Report routes](C:/Code/Tracking-system/backend/app/api/reports.py:835), [revenue contract](C:/Code/Tracking-system/docs/engineering/reporting.md:82), [attribution contract](C:/Code/Tracking-system/docs/engineering/reporting.md:90).
- The identity scope explicitly excludes fingerprinting, IP-based merging and identifying every viewer. Attribution excludes causal claims and unsupported independent view-through attribution. YouTube's scope excludes individual viewer identification and causal revenue per video minute. [Identity spec](C:/Code/Tracking-system/specs/006-identity-journey/spec.md:17), [attribution spec](C:/Code/Tracking-system/specs/008-attribution-engine/spec.md:10), [YouTube spec](C:/Code/Tracking-system/specs/011-youtube/spec.md:10).
- Search, PDFs/printable reports and legal texts remain outside the active remaining-screen round; People, privacy and agency viewer branding are already approved there and should not be proposed as brand-new missing work. [Remaining decisions](C:/Code/Tracking-system/.worktrees/spec-018-remaining/specs/018-react-workspace/entry-review-remaining.md:27).
- Current reporting explicitly lacks agency-wide rollups, a channel dimension (`utm_source`, `utm_medium`), person-cohort funnels, richer segmentation and per-group comparisons. Some documentation also still lists Reports UI as absent despite its subsequent completion, so each claimed gap needs reconciliation. [Reporting limitations](C:/Code/Tracking-system/docs/engineering/reporting.md:195).

### Inferences

- Suggested positioning: “Connect helps agencies show which content performs, which tracked journeys produce qualified leads and verified net revenue, and how reliable each result is, in Arabic and English.” This is a proposed commercial statement, not an already approved brand claim.
- A clear pipeline to explain to customers is: authorized platform metrics → content/UTM link → consented website visit → trusted lead/identity evidence → signed verified payment/refund → model-labelled credit → client report. Aggregate social viewers and identified first-party people are separate populations.
- Before adding many providers, make one real Instagram + YouTube + tracked website + payment journey reliable, then prioritize additional connectors by customer demand and API feasibility. LinkedIn and X should remain deferred as requested.
- Potential high-value gaps to compare against market research: agency portfolio overview; installation/connect diagnostics; backfill controls; source-health alerts; content tagging/groups and channel comparisons; easier payment/e-commerce onboarding; client-ready report narratives with evidence. These are recommendations requiring decisions, not authorization to implement.

### Gaps

- The audit cannot establish competitive price advantage without actual operating-cost/customer-load assumptions. Q-004, Q-011, final prices and provider approvals remain open. [Decision questions](C:/Code/Tracking-system/docs/planning/decisions.md:133).
- No live customer retention, willingness-to-pay, support burden or acquisition-cost evidence was available in the repository.

## What was verified now, and what should block a public launch?

### Takeaway

The current frontend, backend non-integration and tracker checks pass, after addressing Codex's sandbox path and loopback restrictions without changing application code. The largest documented risks are not simply missing connectors: production configuration is intentionally blocked, release/security/recovery evidence is unfinished, provider customer approval is incomplete, and capacity assumptions remain untested.

### Cited Findings

Fresh checks on `9c3187e`, using the existing `.venv` and local `node_modules`, with no package installations or app-source edits:

| Check | Observed result |
|---|---|
| `git rev-list --left-right --count HEAD...origin/codex/local-live-accounts` | `0 0`; local current branch already equals fetched remote. |
| `git rev-list --left-right --count main...origin/main` | `0 0`; local main already equals fetched remote. |
| `python -m ruff check .` in backend | Passed. |
| `python -m ruff format --check .` in backend | Passed; 366 files already formatted. |
| `python -m pip check` | No broken requirements. |
| Frontend `npm run typecheck` and `npm run lint` | Passed. |
| Frontend `npm run api:check` | Passed with process-local TEMP/TMP inside the workspace. First attempt failed while the CLI wrote into Codex's special sandbox temp path; it was not contract drift. |
| Frontend `npm test` | 36 files, 622 tests passed. |
| Frontend `npm run build` | Passed; Vite warns that the entry chunk exceeds 500 kB. |
| Frontend `npm run build:check` | Passed; 155 files/3,167 KiB scanned, no secret/key/token/backend setting detected; first page loads 7 scripts/777.30 kB uncompressed. |
| Tracker `npm test` | 73 passed, 0 failed/skipped. |
| Backend `python -m pytest -m 'not integration' -q --tb=short` | **1,078 passed, 876 deselected in 50.75 seconds**, outside the sandbox with process-local workspace TEMP/TMP. No integration tests or real provider requests. |

These command results were observed in this review; the relevant command definitions are in the [frontend manifest](C:/Code/Tracking-system/frontend/package.json:10), [tracker manifest](C:/Code/Tracking-system/packages/tracker-js/package.json:19), and [backend pytest configuration](C:/Code/Tracking-system/backend/pyproject.toml:1). Build size is a performance review item, not proof of a slow user experience without field measurement.

The build check regenerated ignored `frontend/dist`, not the running sandbox's files. A read-only process check confirmed the active Vite preview on port 5183 uses `--outDir C:/Code/Tracking-system/frontend/.e2e/app`, matching the sandbox launcher. No running process was stopped or reconfigured, and no restoration was necessary. The audit's temporary directories were removed after the checks. [Sandbox build and preview paths](C:/Code/Tracking-system/frontend/tests/browser/support/stack.ts:302).

The first backend non-integration attempt was **interrupted** after failures in sandboxed local HTTP/TLS helpers and a local authorization helper stopped progressing. A short repeat gave `210 passed, 1 failed, 876 deselected`, with `test_billing_paddle.py::test_transport_bounds_its_answer_and_hides_failures` raising `provider_unavailable` against its own `127.0.0.1` test server. That exact test then **passed outside the sandbox**, using synthetic data only. The complete non-integration suite subsequently passed outside the sandbox. Its test and transport code are unchanged from main. This is evidence of an execution-environment limitation, not a confirmed Paddle defect. No live Paddle request was made. [Synthetic server/test](C:/Code/Tracking-system/backend/tests/test_billing_paddle.py:181), [transport](C:/Code/Tracking-system/backend/app/billing/paddle.py:136).

Prioritized release findings:

| Priority | Finding and evidence | Action proposed |
|---|---|---|
| Launch blocker | Production settings deliberately raise an error; 020 is draft. [Guard](C:/Code/Tracking-system/backend/app/config.py:307), [020](C:/Code/Tracking-system/specs/020-production/spec.md:13) | Approve and implement production environment, mail, scheduler/supervision, secrets, HTTPS, monitoring and recovery before public rollout. Do not bypass the guard. |
| Launch blocker | Terms/privacy are not published; default versions are `draft-1`. [Frontend guide](C:/Code/Tracking-system/frontend/README.md:11), [settings](C:/Code/Tracking-system/backend/app/config.py:119) | Obtain reviewed texts and market/retention decisions before customer intake; this audit is not legal advice. |
| Launch blocker | Public provider permissions and real billing/payment verification are separate from synthetic code completion. [010](C:/Code/Tracking-system/specs/010-instagram/spec.md:2), [011](C:/Code/Tracking-system/specs/011-youtube/spec.md:31), [017](C:/Code/Tracking-system/specs/017-saas-lifecycle/spec.md:28) | Treat owner-local connection, public customer OAuth approval, and live payment verification as separate acceptance items. |
| Release gate | No `.github/workflows` exists at reviewed head. Previous documentation states no CI/required checks; the parent reports no PR-triggered runs. [Quality gates](C:/Code/Tracking-system/docs/engineering/quality-gates.md:28) | Approve and activate reproducible CI, then establish branch/review checks; an empty check list does not mean passing CI. Current branch protection was not independently re-read by this researcher. |
| Release gate | 019 still lacks final system-level evidence and approved load/SLO/RPO/RTO targets. [019](C:/Code/Tracking-system/specs/019-quality-security/spec.md:13), [questions](C:/Code/Tracking-system/docs/planning/decisions.md:136) | Run the two-agency end-to-end journey, failure/replay, privacy/revocation, security, load and recovery matrix with explicit targets. |
| Capacity risk | Ledger rebuild cost is documented as quadratic; 200 rows took about 1.2 seconds in an old development measurement. Attribution at 1,000 conversions took about 16 seconds per pass and 15 seconds per rebuild. [Ledger](C:/Code/Tracking-system/docs/engineering/identity-and-ledger.md:85), [attribution](C:/Code/Tracking-system/docs/engineering/attribution.md:186) | Measure representative workloads, eliminate quadratic scaling where required, and set priced usage limits from evidence. Do not extrapolate these tiny old samples into a monthly capacity promise. |
| Known unresolved quality issue | Browser journey 19's CRM count failed in three of six recorded runs; traces were not retained, root cause open. [Completion evidence](C:/Code/Tracking-system/specs/018-react-workspace/evidence-018-completion.md:101) | Reproduce deterministically with retained traces and distinguish asynchronous lag/test race from application defect before release. Not independently reproduced today. |
| Known follow-up | Prior 008-B review notes erasure overlap in run-response release and mixed-moment status reads; no blocking defect was declared in that review. [Review](C:/Code/Tracking-system/specs/008-attribution-engine/merge-review-008b.md:43) | Reassess during 019 privacy/concurrency validation. Treat as recorded observations, not newly proven defects. |
| Documentation consistency | README/spec index still describe merged PRs 22/23 as open and quote old migration/route counts; 006 still has a draft heading; D-110 means local-live on root and remaining-screen preparation on the other branch. [README](C:/Code/Tracking-system/README.md:2), [006](C:/Code/Tracking-system/specs/006-identity-journey/spec.md:6), [root decision](C:/Code/Tracking-system/docs/planning/decisions.md:128), [remaining agreement](C:/Code/Tracking-system/.worktrees/spec-018-remaining/AGENTS.md:106) | Reconcile current status and decision identifiers before merging branches. Preserve historical evidence rather than replacing it with new claims. |

Local trial paths are deliberately different:

1. **Safe synthetic demonstration:** from `C:/Code/Tracking-system/frontend`, run `npm run sandbox`. It uses a disposable PostgreSQL container, API `http://127.0.0.1:8010`, application `http://127.0.0.1:5183`, synthetic connected accounts and captured mail. Its stand-in providers have no real authorization page; it is not the path for a real Instagram connection. `npm run sandbox:google` enables only the owner's Google sign-in smoke test, not live social adapters. [Frontend setup](C:/Code/Tracking-system/frontend/README.md:23).
2. **Owner-local real accounts:** after the approved backup/role/migration/provider-console prerequisites, from `C:/Code/Tracking-system/backend` run `..\.venv\Scripts\python.exe -m app.local_live`. It checks schema/settings/providers/ports before starting API 8000, frontend 5173, HTTPS relay 443 and bounded workers. This audit did not start it, upgrade the database or change provider consoles. [Local live guide](C:/Code/Tracking-system/docs/engineering/local-live.md:54).
3. **Remaining frontend development:** the separate `C:/Code/Tracking-system/.worktrees/spec-018-remaining` contains active uncommitted work. It must be reviewed/verified by its implementing workstream before use as a complete release; do not overwrite it with a fetch, checkout, reset or broad cleanup. [Remaining phase evidence](C:/Code/Tracking-system/.worktrees/spec-018-remaining/specs/018-react-workspace/evidence-018-remaining.md:3).

### Inferences

- The immediate order should be: complete the active frontend slice; finish the owner's real connection path; fix release-critical failures; make the measured journey demonstrable; execute 019; implement 020; then onboard a deliberately limited customer cohort after the required provider and legal gates.
- For the under-USD-100 ambition, operational limits matter as much as feature count. Agency/client/account counts, event allowance, backfill, sync frequency, export size, support and compute must be bounded and costed before a price is promised.
- A short single-source current-status page would materially reduce confusion created by accumulated historical “current work” paragraphs and duplicated decision IDs.

### Gaps

- Today's audit did not rerun database integration or browser E2E tests; those remain historical evidence and the current unfinished frontend work has its own checks.
- No production SLO, restore drill, load benchmark, specialist penetration test, actual pricing unit economics or customer-provider approval was established here.
- The 1,078-test passing backend result covers the current local-live branch, including its local runner and callback relay tests; it does not certify the active remaining-screen worktree or provider-console configuration.
