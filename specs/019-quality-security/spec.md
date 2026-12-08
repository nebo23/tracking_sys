# 019-quality-security — System quality, security, and release readiness
Status: Draft; only slice 019-A is approved (D-136) and merged (PR 43, D-138), the rest of the specification is not. Level: L7. Prepared: 2026-10-28. English revision: 2026-10-29.

## Sources
Cross-cutting; PDF-082,084,085,099(audit),104..108. See the [feature register](../../docs/product/feature-register.md). Inclusion does not imply launch approval.

## Objective and proposed scope
Verify end-to-end workflows, security, performance under agreed load, failure recovery, data reconciliation, dependencies, and owner acceptance testing.

## Out of scope
Claims of SOC 2 certification, complete test coverage, or a completed specialist penetration test without supporting work.

## Acceptance criteria
1. A content-to-visit-to-lead-to-payment-to-refund journey is displayed alongside social data in two isolated agencies.
2. Replaying events/jobs after a crash does not duplicate counts or money; one failed connector does not disable others.
3. Evidence demonstrates the agreed load and service objectives; performance targets are not invented.
4. Consent, revocation, export, deletion, backups, restoration, and the authorization matrix are actually tested.
5. Critical defects are resolved or block release with documented evidence; owner acceptance testing is recorded.

## Required design contracts
A test evidence matrix; instrumentation starts in earlier specifications, while this stage verifies the complete system.

## Dependencies and open decisions
Dependencies: [018-react-workspace](../018-react-workspace/spec.md)

Specification 003 obligations (D-025): assemble release evidence for all four 003 acceptance criteria from the consuming specifications, including the restore drill (R1-R4) and a recovery attempt with an incomplete journal that stays blocked (R003-03, D-026).

Open decisions: Q-004, Q-011, Q-012. See the [decision register](../../docs/planning/decisions.md).

## Owner approval
Detailed specification approval is pending. Record the owner decision, date, and scope boundaries before implementation.

Slice 019-A was approved on 2026-12-05 (D-136): A-1 to A-3 of the [approval request](approval-request-019a.md) as recommended. Its scope is tests only: one backend integration module on disposable PostgreSQL and one browser journey in Chromium and Firefox. They cover acceptance criterion 1 and the duplicate-delivery part of criterion 2, with the synthetic Stripe as the payment provider and no application change, schema, migration or dependency. Its pull request stays open for the owner's review (D-131 does not merge it). The [evidence](evidence-019a.md) records the matrix, the commands and the results. The rest of the specification, including crash replay, load, restoration and owner acceptance testing, keeps its later slices and decisions, and Spec 019 is not complete after 019-A.
