# Tasks: 019-quality-security
Status: Not completed; this is a review checklist, not an implementation instruction.

- [ ] Approve the scope and sources for system quality, security, and release readiness.
- [ ] Resolve Q-004, Q-011, Q-012 and record the owner decision.
- [ ] Verify dependencies: 018-react-workspace.
- [ ] Prepare applicable contracts and synthetic data/permission examples.
- [ ] Define independently reviewable local changes for the approved specification.
- [ ] Implement the first approved slice.
- [ ] Verify: A content-to-visit-to-lead-to-payment-to-refund journey is displayed alongside social data in two isolated agencies.
- [ ] Verify: Replaying events/jobs after a crash does not duplicate counts or money; one failed connector does not disable others.
- [ ] Verify: Evidence demonstrates the agreed load and service objectives; performance targets are not invented.
- [ ] Verify: Consent, revocation, export, deletion, backups, restoration, and the authorization matrix are actually tested.
- [ ] Verify: Critical defects are resolved or block release with documented evidence; owner acceptance testing is recorded.
- [ ] Update documentation, limitations, and untested assumptions.
- [ ] Present a reviewable result to the owner.
- [ ] Obtain owner review and upload approval, then push and create or update a PR (D-012).
- [ ] Record owner acceptance before progressing to dependent work.

## Slice 019-A (D-136)
- [x] Approve the slice: A-1 to A-3 of the [approval request](approval-request-019a.md).
- [x] Backend integration module: two agencies run the whole chain with different amounts, each payment and refund is delivered twice, and the agencies stay isolated (`backend/tests/integration/test_acceptance_journey.py`).
- [x] Browser journey 30 for agency A in Chromium and Firefox (`frontend/tests/browser/30-acceptance.spec.ts`).
- [x] Sensitivity check: nine mutants of the chain, all caught.
- [x] Record the [evidence](evidence-019a.md), including what was not verified.
- [x] Owner review of the pull request; the merge is the owner's decision: merged in PR 43 at `bb3af87` under D-138 after Claude's [merge review](merge-review-019a.md).
