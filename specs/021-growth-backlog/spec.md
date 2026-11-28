# 021-growth-backlog — Growth and advanced feature backlog
Status: Selected post-frontend program under D-112; individual implementation contracts remain to be reviewed. Original inventory prepared: 2026-10-28. Updated: 2026-11-29.

## Sources
Deferred PDF/IDEA rows and the owner's D-112 direction. See the [feature register](../../docs/product/feature-register.md) and the [selected post-frontend program](post-frontend-program.md). D-112 selects that program, not every historical backlog item or a requirement to finish every selected feature before launch.

## Objective and proposed scope
Preserve the remaining source features and all 16 ideas; document each item's hypothesis, value, feasibility, data requirements, and cost before creating a separate specification.

D-112 selects content and advertising expansion, the discussed creator-revenue gaps, ecommerce integrations and audience intelligence after the current frontend is completed. The program inventory distinguishes existing foundations from new work and preserves review of concrete contracts, permissions, privacy rules, costs and dependencies. No new expansion application code starts during the remaining Spec 018 round.

## Out of scope
Treating this backlog as authorization to implement all items or as their permanent rejection.

## Acceptance criteria
1. Every deferred item retains traceability and status; scope does not grow without an owner decision.
2. Each new idea requires evidence, a bounded experiment, and a success measure before a roadmap commitment.
3. Native mobile SDKs, replay, AI, SSO, payouts, and causal measurement receive separate specifications and security/privacy reviews when selected.

## Required design contracts
A proposed backlog only; no final API schemas or automatic implementation authorization.

## Dependencies and open decisions
Development entry for the selected D-112 program: completion of the active [018 frontend](../018-react-workspace/spec.md) round, followed by each slice's reviewed prerequisites. Public release continues to depend on [019 quality and security](../019-quality-security/spec.md) and [020 production](../020-production/spec.md). Unselected backlog items retain their own progression decisions.

Open decisions: concrete API/schema, data classification/retention, dependencies, scoring rules, provider feasibility and operating costs for each selected slice. See the [decision register](../../docs/planning/decisions.md). Do not ask the owner to repeat the already recorded capability selection.

## Owner approval
D-112 records the selected capabilities and the frontend-first order. The detailed implementation packets remain pending; unrelated native SDKs, enterprise SSO, payouts, global listening/discovery and causal experimentation are not selected merely because they remain in the historical backlog.
