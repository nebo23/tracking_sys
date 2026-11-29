# 021-C: audience, intent and observed customer value

Status: functional specification prepared under D-114; GP-07/08 and exact schemas/policies remain pending. Covers G12-G15 and G22. The owner's commercial question is addressed through different evidence levels, not an inferred personal wealth score.

## C1: aggregate audience intelligence — G12

**Story:** an agency understands which reported audience segments consume its content, and what the connected platforms cannot reveal.

Candidate dimensions include geography, age bands, gender, device, traffic source and new/returning behavior only where the exact platform/report supports them. These dimensions are descriptive aggregates, not inputs to an individual's budget-fit decision. Begin with the verified YouTube channel report combinations and Instagram account insights compatible with the actual login route; do not promise all dimensions for every Reel/video.

Proposed record/report vocabulary: provider/account, optional supported content reference, report type, source period/time zone, dimension and category, measure/unit, numerator/denominator where actually supplied, source observation time, suppression/availability, definition version and provenance. Never derive counts from rounded percentages unless labelled as an estimate under a reviewed rule; the recommended first release uses provider values only.

Rules:

- Respect provider thresholds and dimension compatibility. Small samples, suppressed rows, incompatible filters, missing scopes and unavailable history are explicit states.
- Keep account-level insights separate from content-level insights. Do not show follower demographics as the actual audience of a specific Reel.
- Do not sum platform audiences as unique people or join demographic aggregates to identified customers. No named viewer inventory, deanonymization or income inference.
- Use privacy-safe comparisons at compatible scope/period. Retention and cache invalidation must satisfy current provider policy; GP-07's proposed 13 months is not an override.

Acceptance: account-only data never appears as video-level; suppressed dimensions never become zero; percentage and count denominators remain distinct; revoked permissions and erasure/closure remove the appropriate stored/derived data; reports cannot recover named-person traits from an aggregate.

## C2: explainable intent and declared offer fit — G13

**Story:** a salesperson can see why a consented known lead appears interested and whether the lead voluntarily stated a budget suitable for a particular offer.

Recommended first release is deterministic, not predictive. Proposed output is four independent fields: `intent`, `declared_offer_fit`, `evidence_status` and `observed_value` supplied separately by C3. No combined "can pay" score.

Proposed rule version `intent-v1`, pending GP-08 review:

| Result | Eligible evidence within proposed trailing 30 days | Meaning |
|---|---|---|
| `unknown` | No usable consent-qualified evidence, or required source unavailable | Insufficient evidence; never "poor lead" |
| `observed_interest` | At least one eligible visit or content-origin lead event | Some observed interest, not purchase likelihood |
| `considering` | A voluntarily submitted offer-specific inquiry OR visits to an owner-configured pricing page in two distinct eligible sessions | Explicit inquiry or repeated commercial exploration |
| `action_taken` | A verified active booking or supported server-confirmed checkout-start event | A concrete action, not a confirmed sale |

Choose the strongest currently valid rule; invalidated/cancelled events cannot keep a lead in an action state by themselves. A purchase does not automatically imply current intent to buy again. Repeated event retries, bots identified by existing rules and arbitrary client-supplied event names must not inflate a category. An unsupported checkout-start source supplies no evidence. Explain each result with eligible evidence references, time window, as-of time and rule version; no false probability percentage.

Proposed declared-fit inputs: selected offer, voluntarily declared budget band and currency, stated need/use case and optional buying timing. Offer price/range and owner-defined qualification rules are versioned configuration. No budget answer defaults to a negative.

- `unknown`: absent, withdrawn, expired or incompatible-currency declaration.
- `declared_match`: the entire supplied band meets the reviewed offer-price condition and requested use case.
- `declared_mismatch`: the declaration explicitly falls outside that condition.
- `needs_clarification`: overlapping bands, contradictory declarations or incomplete offer parameters.

Always say self-reported fit, not verified affordability. Do not convert currencies without an approved FX rule. Re-evaluate on offer/rule changes without altering historical reports silently. The proposed 90-day expiry is an upper bound for new declarations, subject to purpose/withdrawal and review. No age, gender, religion, ethnicity, geography, accent, device price, appearance or platform-view history may infer a person's wealth or fill a missing budget.

Before implementation: GP-08 plus exact configurable predicates, identity/data purpose, field storage, consent presentation, retention and API/schema addendum. Review who may configure rules and view person-level results under existing access policies. No new machine-learning dependency in the first slice.

Acceptance: lead A visits pricing twice and supplies no budget: `considering` + `unknown` fit; lead B declares an eligible budget: labelled declared match; lead C has a refunded purchase: historical value updates without inventing current wealth. Consent withdrawal, erasure, event expiry and booking cancellation recalculate or remove derived results. Changing demographic/device data never changes fit or intent.

## C3: observed value and cohorts — G14

Use ledger-qualified customer association to show net purchases to date, order count, observed average order value, repeat purchase, refunds and elapsed observation period. Separate currencies. Distinguish original and later refund periods; choose a documented cohort/accounting basis in the final report contract.

Cohorts may group acquisition/content/campaign source, first eligible purchase date, product/offer when supported, and observation age. Compare cohorts at equal maturity (for example a reviewed 30-day observation window), accounting for incomplete recent cohorts. A customer may have multiple attributed touches, but customer counts and sales must not duplicate across a total.

No predicted LTV, creditworthiness, personal ability-to-pay or profit claim follows from this slice. A missing historical backfill makes value partial, not complete lifetime spending. Person-level values require financial and people access; group reports remain subject to relevant permission and suppression policies.

Acceptance: two purchases and a partial refund reconcile to the ledger by currency; late refund revises the appropriate views; incomplete cohorts are marked; shared/contested identifiers never combine customers across clients; withdrawn association does not survive in cached person-value or cohort exports.

## C4: content intelligence — G15

Add client-owned campaign/topic/format tags and explicit mappings, with authorship and change history. Automatic suggestions are later optional AI output, never silently applied labels. Define per-platform engagement denominators and content-age windows before sorting or recommending.

Provide equal-age comparison (candidate 7/30/90-day views where supported), outcome-oriented content groups and rule-based opportunities such as strong visits but incomplete downstream evidence. Each recommendation names the metric, scope, baseline, period, evidence and missing-data caveat. Do not call a source "best" from unequal ages, hidden currency sums or tiny/incomplete samples; numeric minimums and confidence rules require a reviewed calibration packet.

Acceptance: a two-day-old Reel is not ranked against a year-old video's lifetime totals without explicit age normalization; unsupported saves/watch-time remain unavailable; changing a tag does not rewrite immutable attribution facts; recommendations can be reproduced from the cited query and rule version.

## Proposed presentation

Use separate sections for Audience profile, Lead intent, Declared offer fit and Recorded customer value. Show scope/coverage at the point of comparison and drill down only with the relevant permission. Reuse Connect components and localization. Prepare any new major screen behavior/contract for review before building; this packet contains functional requirements, not owner-approved new screen drawings.

## Wave exit

Demonstrate aggregate-only and person-level fixtures side by side without linking them. Test unknown/suppressed data, voluntary answers, contradictory/expired declarations, money permissions, changes to rules/offers and lifecycle propagation. Report predictive work as absent until separately calibrated and approved.
