# Plan: Spec 021 selected growth program

Status: D-112/D-114 preparation followed by A1 implementation under D-115, published at `81376cc` but not merged. D-116 starts the [A2/hybrid packet](entry-review-021-a2-hybrid.md); its A2.0 increment is authorized and still unimplemented. PR 24/D-113 satisfies the frontend-first prerequisite.

## Delivery order

1. Read the [entry review](entry-review.md), [shared design](design.md) and [decision packet](decision-packet.md).
2. Preserve the reviewed [A1](first-slice-021-a1.md), published at `81376cc`; PR/merge remains separate. Start the independent A2.0 increment using the [A2/hybrid prompt](implementation-prompt-021-a2-hybrid.md), resolving only later dependent H decisions. Do not repeat A1 or wait for its merge to edit disjoint tracking/setup areas.
3. Deliver [Wave A](slices/021-a-content-to-sale.md) in provider-specific units: continuity, forms, bookings/CRM, DM origin, payments and content reporting.
4. Deliver [Wave B](slices/021-b-commerce-advertising.md): Shopify/WooCommerce, Salla/Zid/custom stores, Meta/Google Ads, additional social and organic-paid reporting.
5. Deliver [Wave C](slices/021-c-audience-intelligence.md): aggregate audience, explainable intent, declared fit, observed value/cohorts and content analysis.
6. Deliver [Wave D](slices/021-d-automation-agency.md): read AI/MCP, controlled bulk content work, workflows, email sources, agency reporting and site sources.
7. Evaluate and deliver [Wave E replay](slices/021-e-session-replay.md) only after recorder/privacy/cost decisions.

Dependencies in the [execution tracker](execution-tracker.md) govern the exact order. Do not wait for all integrations before delivering a useful reviewed increment. LinkedIn and X remain deferred; the combined content/advertising multi-agency launch scope is preserved.

## Per-slice workflow

Verify current main and existing capabilities; complete the [provider fact sheet](provider-readiness.md) where needed; finalize the smallest API/schema/data/cost packet; record actual approval; implement one slice; run relevant cases from the [verification matrix](verification-matrix.md); record exact-head evidence; commit and publish under applicable authority; present for review. PR creation, merge and deployment retain their separate gates.

New tables require tenancy, uniqueness, lifecycle and permission review. New dependencies require exact versions and a reason existing approved tools are insufficient. Use synthetic transports and disposable PostgreSQL. Do not modify native `tracking_sys` or make live provider calls as a shortcut.

## Agent entry point

The [master prompt](implementation-prompt.md) contains the starting instructions, A1 implementation phases and continuing workflow. It distinguishes immediate authorized preparation from decisions that must precede application changes. It does not ask the owner to reselect the feature list.

## Release and economics

Specs 019/020 assemble quality, security, operations and release evidence. Their production gates do not prevent independent approved local feature work. Rollout/rollback must preserve immutable evidence and stop new intake safely. Validate per-client provider/compute/storage/AI/replay/support costs before setting sub-USD100 plans; prices and entitlements remain proposals under GP-12.
