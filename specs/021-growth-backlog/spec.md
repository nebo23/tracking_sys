# 021-growth-backlog — Growth and advanced feature backlog
Status: D-112 selects the program; D-114 prepares the implementation packet. Frontend prerequisite satisfied by PR 24/D-113. A1 is implemented/reviewed and published at `81376cc`, not merged. D-116 starts the [A2/hybrid continuation](entry-review-021-a2-hybrid.md), with A2.0 authorized but not implemented by this packet. Remaining concrete GP/H protocols, schemas and suppliers are pending where specified. Original inventory prepared: 2026-10-28. Updated: 2026-11-29.

## Sources
Deferred PDF/IDEA rows and the owner's D-112 direction. See the [feature register](../../docs/product/feature-register.md) and the [selected post-frontend program](post-frontend-program.md). D-112 selects that program, not every historical backlog item or a requirement to finish every selected feature before launch.

## Objective and proposed scope
Preserve the remaining source features and all 16 ideas; document each item's hypothesis, value, feasibility, data requirements, and cost before creating a separate specification.

D-112 selects content and advertising expansion, the discussed creator-revenue gaps, ecommerce integrations and audience intelligence after the frontend. PR 24 satisfies that prerequisite. The [entry review](entry-review.md), [shared design](design.md), [decision packet](decision-packet.md), [execution tracker](execution-tracker.md) and [agent prompt](implementation-prompt.md) turn the selected G01-G22 inventory into reviewable delivery slices. They preserve review of concrete contracts, permissions, privacy rules, costs and dependencies.

## Out of scope
Treating this backlog as authorization to implement all items or as their permanent rejection.

## Acceptance criteria
1. Every deferred item retains traceability and status; scope does not grow without an owner decision.
2. Each new idea requires evidence, a bounded experiment, and a success measure before a roadmap commitment.
3. Native mobile SDKs, replay, AI, SSO, payouts, and causal measurement receive separate specifications and security/privacy reviews when selected.

## Required design contracts
Functional specifications and shared invariants are prepared in the [D-114 packet](entry-review.md). [021-A1](first-slice-021-a1.md) uses existing API contracts and is implemented under GP-01/D-115. Later slices include explicit provider/API/schema/data-policy prerequisites; no final unreviewed schema or automatic implementation authorization is implied.

## Dependencies and open decisions
Development entry for the selected D-112 program: the [018 frontend](../018-react-workspace/spec.md) prerequisite is satisfied by PR 24; each slice still needs its concrete reviewed prerequisites. Public release continues to depend on [019 quality and security](../019-quality-security/spec.md) and [020 production](../020-production/spec.md). Unselected backlog items retain their own progression decisions.

Open decisions: concrete API/schema, data classification/retention, dependencies, scoring rules, provider feasibility and operating costs for each selected slice. See the [decision register](../../docs/planning/decisions.md). Do not ask the owner to repeat the already recorded capability selection.

## Owner approval
D-112 records the selected capabilities and frontend-first order; D-114 requests this detailed preparation and agent handoff. GP-01 is approved under D-115; GP-02 through GP-12 remain recommendations. Unrelated native SDKs, enterprise SSO, payouts, global listening/discovery and causal experimentation are not selected merely because they remain in the historical backlog.
