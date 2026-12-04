# Spec 019-A: approval request for the two-agency acceptance journey

Prepared: 2026-12-04, Africa/Cairo, under D-134 (prepared only: nothing is implemented). Spec 019 is a draft without an approved scope ([spec](spec.md)). This request asks for the smallest slice that verifies acceptance criterion 1, plus the duplicate-delivery part of criterion 2.

## 1. Why a request is needed

An inventory of the existing tests on `main` at `e60f5fa`, made for D-134, found that each step of the journey is tested, but never all of them together:
- **Sales in the reports.** Every attribution, funnel and report test stores its "verified" sales and refunds directly (`append_evidence`). None goes through a signed payment webhook.
- **Webhook payments and people.** The payment tests (Paymob, Stripe, Shopify, now Whop) check the ledger read, never a person or the attribution report.
- **Two agencies.** No test runs the chain in two agencies side by side. Isolation is tested per report (`test_reports.py` V01, `test_attribution_reports.py` BV01, 403 for the other agency's owner).
- **Duplicates.** A duplicate payment and refund are checked against the ledger read (`test_paymob.py`), not against the revenue, attribution or funnel reports.
- **The browser.** Journey 21 shows a credited lead without a verified payment. Journey 28 shows a Shopify refund on the Revenue page without a lead.

Criterion 1 belongs to Spec 019, and its tasks name it as the first verification. The implementing model may not add it without an approved scope.

## 2. Proposed slice 019-A

| Part | Proposal |
|---|---|
| Scope | Tests only, against current `main`: one backend integration module on disposable PostgreSQL and one browser journey in Chromium and Firefox. No application change, endpoint, schema, migration or dependency. A defect the tests expose is corrected in the slice with a regression, and reported first if the fix needs a decision. |
| Two agencies | Agency A (client A1) and agency B (client B1) run the same chain at the same time, with different amounts. |
| The chain, per agency | 1. A stand-in Instagram connection with one synced content item (the social data).<br>2. A managed link whose campaign and content reference point at that item.<br>3. A visitor follows the link, gives consent, and their page view reaches the public collect API.<br>4. A signed Tally submission carries the visitor's one-time continuity reference and becomes a trusted lead.<br>5. A signed Stripe charge (synthetic) is verified revenue.<br>6. It is associated with the person through the 007-C association route.<br>7. A signed partial refund of that charge follows.<br>8. The attribution worker runs. |
| Duplicates | The charge and the refund are each delivered twice, and the attribution worker runs twice. |
| What is asserted | For each agency's client:<br>• `/reports/revenue`: net = charge − refund, counted once;<br>• `/reports/attribution`: credit on the content's campaign equals that net, and the lead is credited;<br>• `/reports/funnel`: one visit, one lead and one customer;<br>• `/reports/social`: the content's figures.<br>Across agencies: agency B's owner gets 403 on every A1 report, and each agency's figures contain nothing of the other. |
| The browser journey | The same chain for agency A, ending on the Revenue, Attribution and Content pages of A1. It is built with the existing stand-in support of journeys 19, 21 and 28. |
| Evidence | A matrix of each transition and the test that covers it. Commands, results and the commit are recorded. |

## 3. Decisions requested

| # | Question | Recommendation | Alternative |
|---|---|---|---|
| A-1 | Approve slice 019-A as above: tests only, AC1 and the duplicate part of AC2 | Approve | Approve the backend module only; the browser journey later |
| A-2 | The payment provider of the chain | Stripe (synthetic, merged, international; its refund events are ordinary) | Paymob (synthetic, the Egyptian provider) |
| A-3 | Branch and pull request | `codex/spec-019a-acceptance-journey` from current `main`, one pull request for review, not merged by the implementing model | Keep it local until the owner asks |

**Not requested now:**
- the crash-replay part of AC2 beyond duplicate deliveries;
- AC3 (load) and AC4 (backups and restoration);
- owner acceptance testing;
- Spec 020.

Each is its own later slice. Live providers, the native `tracking_sys` migration and deployment stay gated.
