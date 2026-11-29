# Spec 021 selected growth program: entry review

Prepared: 2026-11-29, Africa/Cairo. Authority: D-112 selects the capabilities; D-114 requests the specifications and agent handoff. Current update: GP-01 was approved under D-115 and A1 is implemented; its [independent review](review-021-a1-2026-11-29.md) records the corrections and verification. Later slices remain proposals with their own prerequisites. PR/merge and production are separate.

Current continuation: D-116 starts [A2 and hybrid attribution](entry-review-021-a2-hybrid.md). A2.0 is authorized for existing-contract implementation; the remaining protocol/vendor decisions are explicit in its packet. A1 was published at `81376cc` and remains unmerged; its application code is not in this A2 preparation tree. Use the [A2 agent prompt](implementation-prompt-021-a2-hybrid.md) for the next increment.

## Starting point

Connect is one multi-agency product for social content and advertising measurement. Its advantage must be an inspectable content/ad-to-net-revenue workflow, useful agency operations and affordable delivery. The [selected inventory](post-frontend-program.md) contains G01-G22. It does not select all historical backlog ideas.

The frontend-first dependency is satisfied: [PR 24](https://github.com/nebo23/tracking_sys/pull/24) merged at `59b338c24744d343fc67a5557f98c2fb126d739a` under D-113. Its [review](../018-react-workspace/merge-review-remaining.md) records the six closed findings and verification at `5ded4d0`. This packet incorporates that main through merge `1b5297f`; its application tree matches that main. These are recorded predecessor results, not tests rerun for this document change. Search, PDF, legal texts, live billing, provider access, native rollout and production retain their separate decisions.

## Read the packet in this order

1. [Implementation prompt](implementation-prompt.md): the agent's entry point, authority and phase workflow.
2. [First slice: connection recovery](first-slice-021-a1.md): a concrete, bounded initial implementation proposal using existing endpoints.
3. [Decision packet](decision-packet.md): recommendations and exactly which slices each unresolved choice affects.
4. [Shared design](design.md): evidence, identity, money, authorization and lifecycle contracts.
5. [Wave A](slices/021-a-content-to-sale.md), [Wave B](slices/021-b-commerce-advertising.md), [Wave C](slices/021-c-audience-intelligence.md), [Wave D](slices/021-d-automation-agency.md), [Wave E](slices/021-e-session-replay.md): functional specifications and small delivery units for every selected capability.
6. [Provider readiness](provider-readiness.md): public evidence and the provider-specific facts still required.
7. [Verification matrix](verification-matrix.md) and [execution tracker](execution-tracker.md): acceptance scenarios, dependencies, evidence and completion status.
8. [Preparation verification](preparation-verification.md): checks actually performed on this documentation packet.

## Reuse the product already built

| Existing foundation | Reuse in this program | Do not claim it is missing |
|---|---|---|
| 002/017 tenant membership, grants, plans and offboarding | All new reads, writes, jobs and artifacts | Multi-agency access, billing foundation and closure |
| 003/004/005 consent, lifecycle, collection and links | Source continuity, installation and erasure | A new independent tracker or identity cookie system |
| 006 identity and 007 evidence/ledger | Known journeys, verified purchases, refunds and reconciliation | A second customer database or shadow revenue ledger |
| 008 persisted attribution | Existing First Click, Last Click and Linear; reviewed 1-90-day windows | A new model merely to advertise a 90-day window |
| 009 runtime, 010 Instagram, 011 YouTube, 014 advertising | OAuth, jobs, coverage, cost and provider policies | Reimplementing connection lifecycle or implying public customer access is complete |
| 015 Paymob, CSV/manual, Cal.com, generic CRM and WhatsApp referral | Provider adapters and source evidence | Treating a booking, CRM won stage or browser purchase event as verified revenue |
| 016-A/B/C reports, attribution/ROAS, exports and schedules | Unified content presentation and additional reports | Attribution, ROAS, scheduled CSV or branding as entirely new foundations |
| 018 approved Connect interface | Existing components, English/Arabic, RTL, themes and permissions | A replacement frontend or a new design language |

## Delivery recommendation

The first increment, **021-A1**, is implemented under GP-01/D-115. It addresses the gap between having OAuth permission and having usable synchronized data by exposing the existing per-stream incremental/backfill contract and improving recovery guidance. It adds no migration, package, endpoint or live account. Continue after its review workflow with A2 and one provider at a time.

Next, prepare Tally/Typeform and source-continuity contracts, then booking/CRM and payment adapters. Build the unified report once its evidence exists. Shopify and WooCommerce lead commerce; Meta and Google Ads lead paid measurement. Audience work separates aggregate viewers, known-lead intent, declared offer fit and observed purchases. Automation and replay follow their costs and data reviews.

The recommendations are not delivery dates or an instruction to build every connector in one change. LinkedIn and X remain deferred. The first useful increment does not require completing every wave. Specs 019/020 gate production release, not all local synthetic development.

## Immediate authorized work and remaining decisions

D-114 authorizes preparation and its verified publication under D-051; D-115 subsequently approved GP-01 and its A1 implementation. An agent can inspect current main, reconcile the reviewed A1 state, verify provider documentation and prepare A2's bounded contracts. GP-02 through GP-12 remain pending. Record each actual slice approval and proceed without asking again about its approved scope. Do not let a replay or AI decision block independent authorized work.

No provider account, real customer data, native database, advertising budget, outreach, deployment or merge changes are authorized by this packet. Do not silently borrow the owner's separate local Instagram/YouTube smoke-test authority for new providers.

## Success measures

- Connection completion: authorization followed by an explicitly successful, useful stream sync; report latency separately from failure.
- Evidence coverage: eligible observed conversions with an explainable source, plus explicit unattributed and incomplete counts; never claim all viewers are identified.
- Financial correctness: every posted sale/refund reconciles to source evidence; duplicate paths contribute once.
- Customer usefulness: an agency can explain which content/campaign generated qualified leads and recorded net revenue, with the selected model and missing evidence visible.
- Economics: record provider calls, compute, storage, AI/replay consumption and support effort per active client before adopting a plan below USD100/month. Feature counts are not proof of competitiveness.

## Review handoff

GP-01 is approved under D-115 and A1 is implemented; do not request that approval again or rebuild it. Follow its [review](review-021-a1-2026-11-29.md) and the [execution tracker](execution-tracker.md). D-116 authorizes the independent existing-contract A2.0 increment in the [dedicated prompt](implementation-prompt-021-a2-hybrid.md); later H-01/H-02 decisions concretize the still-pending probe/continuity contracts. Later adapter migrations and API definitions must still be finalized against verified provider facts before implementation.
