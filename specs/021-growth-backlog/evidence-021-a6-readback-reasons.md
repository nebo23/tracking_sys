# Spec 021-A6.1 and A6.2 follow-up: evidence for the reasons of the read-back summary (O-4)

Date: 2026-12-05, Africa/Cairo.

**Authority:**
- D-136 (1): "the display of read-back results and of the reasons a payment did not post is completed within a stated contract". The [contract](contract-021-a6-readback-reasons.md) is that statement.
- D-136 (3): within these scopes the implementing model corrects defects within approved contracts, verifies, commits, pushes, and opens or updates pull requests after successful checks. It does not merge.
- O-4 of the [A6.2 merge review](merge-review-021-a6-2-whop.md).

**Branch:** `codex/spec-021a6-readback-reasons`, started from the A7 head `1ac01a7` ([PR 44](https://github.com/nebo23/tracking_sys/pull/44)), because both edit the state table of the [execution tracker](execution-tracker.md). PR 44 merged at `4b898e4`, and the branch took `main` after it. Its pull request is [PR 45](https://github.com/nebo23/tracking_sys/pull/45).

| Commit | Content |
|---|---|
| `456695b` | Backend: `reasons` in the read-back answer, the integration cases, the contract, the OpenAPI snapshot and the client types |
| `a326557` | Frontend: Not counted on the Stripe and Whop cards, the unit and rule tests, and the read-back step of journey 19 |
| `6405caa` | Journey 19: a CRM deal ID that the card-number rule cannot refuse (N-1) |
| `253c1a3` | The documents that describe the read-back, two corrections to the contract, this evidence and the tracker rows |
| `9a29122` | The merge of `main` after PR 44 merged. Only the execution tracker conflicted, and both records are kept |
| `b26657e` | The branch's description after PR 44 merged |
| The commit that adds this row | Pull request 45 named here and in the tracker |

## 1. What changed

| Change | Files |
|---|---|
| The answer of `POST .../payment-sources/{source_id}/reconcile` gains `reasons`:<br>• one entry per outcome and closed code, with its count;<br>• sorted by outcome, then code.<br>The mapper already gave a code to every object it did not post. The read-back path now keeps that code, so the entries of `not_posted` and `unmapped` add up to their counts. An entry holds no ID, amount, currency, customer or business. Mapping, posting and refusal are unchanged | `backend/app/services/payments.py`, `backend/app/api/payments.py` |
| `ReconcileReason` and `ReconcileResult.reasons` in the contract, and the client types generated again | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| Not counted on the Stripe and Whop cards:<br>• one line per entry, with its count and a sentence in English and Arabic;<br>• a code without a sentence is shown as it is;<br>• the summary is a warning when the read met objects it could not map, or stopped early | `frontend/src/features/integrations/shared.tsx`, `StripeCard.tsx`, `WhopCard.tsx`, `frontend/src/i18n/en.json`, `ar.json` |
| Tests | `backend/tests/integration/test_stripe.py`, `test_whop.py`, `frontend/tests/unit/features/integrations.test.tsx`, `frontend/tests/browser/19-integrations.spec.ts` |
| Documents:<br>• the read-back's `reasons` in the payments guide, the two live-check guides and the two fact sheets;<br>• in the contract, the `invalid_parent` row (it also covers a refund or dispute without a readable ID of its own) and what journey 19 proves | `docs/engineering/payments.md`, `docs/engineering/live-checks/stripe.md`, `whop.md`, `specs/021-growth-backlog/fact-sheet-021-a6-1-stripe.md`, `fact-sheet-021-a6-2-whop.md`, `contract-021-a6-readback-reasons.md` |

No migration, table, dependency, setting or provider call is added. The native `tracking_sys` needs no upgrade for this branch.

## 2. Cases and mutants

At `1ac01a7`, the six new and changed backend cases fail with `KeyError: 'reasons'`. They pass at `a326557`.

| Contract rule | Cases | Mutants caught |
|---|---|---|
| Each object counted `not_posted` or `unmapped` carries the code its mapper gave, and the entries add up to the counts | A61-09.<br>A61-13 reads every Stripe code at least once.<br>A62-20 reads the O-4 example (three payments of another business give `account_mismatch` 3) and every other Whop code | R1 (A61-09), R3 (A61-13) |
| An entry keeps its outcome | A61-09, A61-13 | R2 (A61-09) |
| Entries are sorted by outcome, then code | A61-13 | R4 (A61-13) |
| A Stripe read and a Whop read both answer all their entries | A61-09, A62-09 | R5 (A62-09), R6 and R7 (A61-09) |
| A test key or a sandbox source gives `test_mode` without a reason | A61-10, A62-05 | None |
| The reasons hold no ID, amount, currency, customer or business | A61-13: no `ch_`, `re_`, `du_`, `12500`, `kwd` or `egp`.<br>A62-20: no `pay_` and neither business ID | None |
| The cards list every entry with its sentence and count, warn when objects could not be mapped, show an unknown code as it is, and list nothing when nothing was left out | The Stripe and Whop card cases of `integrations.test.tsx` | F1 to F9 |
| Every code that the mappers give has an English and an Arabic sentence | The rule test "the reasons of a payment read-back (O-4, D-136)", which reads the codes from `app/payments/stripe.py` and `whop.py` | F2, F5 |
| The Stripe card draws Not counted in the browser, in both themes, without an axe finding | Journey 19, step "a read-back says what it did not count and why" | The journey mutant |

The mutants:
- **Backend** (`mutations_o4.py`), 7 of 7 caught:
  - R1, a reason is never counted;
  - R2, an entry loses its outcome;
  - R3, the objects of one reason are not added up;
  - R4, the entries are not sorted;
  - R5, a Whop read drops its reasons;
  - R6, a Stripe read drops its reasons;
  - R7, the API answers only the first reason.
- **Frontend** (`mutations_o4_fe.py`), 9 of 9 caught:
  - F1, payments that could not be mapped keep the success tone;
  - F2, a reason is shown without its sentence;
  - F3, Not counted is drawn when nothing was left out;
  - F4, every reason reads one;
  - F5, a code is left out of the list of reasons;
  - F6 and F7, the Stripe card and the Whop card leave out what was not counted;
  - F8 and F9, the Stripe card and the Whop card keep the success tone for payments they could not map.
- **Journey**, in Chromium: the Stripe card without Not counted. It is caught at the step's "Not counted" check.

## 3. Checks run on this workstation

The integration modules ran against the disposable PostgreSQL `tracking-o4-test` (image `postgres:18.6-bookworm`) on 127.0.0.1:55433. The browser journeys ran on their own disposable stack `tracking-e2e-h1` (56464, 8040, 5213) with Playwright 1.64.1. Node is 24.17.0. The backend suites ran at `a326557`; the later commits change only documents and journey 19.

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed (448 files) |
| `test_stripe`, `test_whop` and the contract modules, while the change was built | 34 passed |
| Backend unit suite (`-m "not integration"`) | 1,368 passed |
| Full backend integration suite: 1,027 cases in 10 foreground batches of at most 120, on one disposable database. That is A7's 1,025 cases at `1ac01a7` plus the two new cases A61-13 and A62-20 | **1,016 passed, 0 failed, 11 skipped:**<br>• 8 opt-in measurement cases, skipped by design (BV19, AV16, T18 and the 006/007 review measurement);<br>• the 3 browser journeys of the tracker. They then ran with the browser flag and the tracker's Playwright copy, which was linked into the worktree for the run and unlinked afterwards: 3 passed |
| OpenAPI snapshot, generated again | The semantic diff adds `ReconcileReason` and changes only `ReconcileResult` |
| Frontend `api:check`, `typecheck`, `lint` (whole project) | Passed, and again after the correction of journey 19. The contract types match `contracts/openapi.json` |
| Frontend `build`, `build:check` | Passed: 164 files, 3,509 KiB. The build gives only the existing chunk-size warning, and the bundle check found no secret, key, token or backend setting |
| Frontend unit suite | 45 files, 873 tests passed |
| Backend and frontend mutation checks | 7 of 7 and 9 of 9 caught (section 2) |
| Journey 19 (integrations) | See the next table |

Journey 19 runs:

| Tree | Chromium | Firefox |
|---|---|---|
| `a326557` | 1 of 1 passed. The journey mutant was caught | 8 of 10 passed. Twice, the CRM step found no deal (N-1) |
| `a326557` with the deal ID pinned to `deal-1796505999039`, which the card-number rule refuses | Failed at the CRM step, with every CRM figure at 0, as in both Firefox failures | Not run |
| `6405caa` | 1 of 1 passed | 3 of 3 passed |

The batch 9 log has one pydantic `UnsupportedFieldAttributeWarning`: an `alias` of `data` that has no effect. A7's run has the same warning in its batch 4. The first test that builds the affected schema emits it, so it predates this branch.

## 4. Not covered here

- **No owner live check can show a reason.** The owner's checks use Stripe's and Whop's sandboxes only (D-120 (4)). Test mode is decided before every other rule. Every object of a test key or a sandbox source is therefore counted `test_mode` without a reason, and the card lists nothing under Not counted; the live-check guides now say so. Reasons appear only for live sources, which no check here reads.
- **Journey 19 answers the read in the browser**, as journey 24 answers Paddle's checkout, because a real read would call Stripe. It proves the rendering and the accessibility of the list in both themes. The integration cases and `api:check` prove the API path.

## 5. Still outside this follow-up

- **A refund that fails after it succeeded.** This is O-2 of the [A6.1 merge review](merge-review-021-a6-1-stripe.md) and O-3 of the A6.2 review, and it is unchanged. A sale of 125 with a refund of 25 keeps a net of 100 even when the refund later fails. The owner chooses between two options (D-136):
  - keep the refund, show the failure, and record a documented manual correction;
  - post an automatic reversing entry under an approved accounting contract.

  The ledger is not changed before that decision.
- **Webhook deliveries that post nothing are not shown** (N-2).
- **Whop refunds and disputes in the read-back.** They come from the webhook only (WA-8).
- **Paymob has no read-back.** A6.4 waits for its documentation (WA-10).

## 6. Notes

- **N-1, journey 19's CRM step failed twice in ten Firefox runs.**
  - **What the failures showed.** Both screenshots show every CRM figure at 0: open, won and paid, won without a matching payment, and lost. No deal was stored, although the signed webhook answered 200.
  - **Cause.**
    - The step posted `deal-<Date.now()>`.
    - The deal contract (015, D-068 E5) refuses a text value that holds a Luhn-valid run of 13 to 19 digits as a card number (`contains_card_number`).
    - One 13-digit millisecond timestamp in ten passes the Luhn check: 10,000 of 100,000 consecutive milliseconds.
    - A refused deal is answered 200 and recorded only as an `invalid` delivery.
  - **Proof.**
    - Pinned to `deal-1796505999039`, the step fails in Chromium too, so the failure depends on the timestamp, not on the browser.
    - The line dates from `8fe19ee` (Spec 018-D) and does not depend on the read-back step.
    - The deal rule is reached only through `receive_deal`, which serves the signed webhook alone. No other generated value of journey 19 reaches a card-number check: the form submissions carry no number in their fields.
  - **Correction.** `6405caa` builds the ID from the timestamp in base 36. That is eight characters, never a run of 13 digits, and 0 of 100,000 consecutive milliseconds are refused. Only the test changes. A reviewer can drop it without affecting O-4.
- **N-2, webhook deliveries that post nothing are not shown.**
  - **Current behavior.** Each verified Stripe, Whop or Paymob delivery leaves one row in `payment_callback_diagnostics` (30 days) with its outcome and code. No route or card reads that table, so a delivery that is refused, held or ignored says nothing on its card. The read-back now names its reasons; a delivery still does not.
  - **Recommendation.** A bounded read of the last 30 days' delivery counts per source, by outcome and code, shown under the card in the same Not counted pattern. It adds a route, but no table or migration.
  - **Alternative.** Keep the diagnostics for support only, and rely on Read the last 30 days.
  - **Status.** It needs a contract and the owner's decision, so it is not built here.
- **N-3, a signed deal with a long numeric ID is dropped without a trace.**
  - **Current behavior.**
    - The deal contract refuses a deal ID, pipeline, stage, previous stage or payment reference that holds a Luhn-valid run of 13 to 19 digits.
    - For a CRM that numbers its deals with 13 to 19 digits, about one deal in ten would be refused.
    - The webhook answers 200, so the CRM does not retry. The delivery is recorded as `invalid` with `invalid_deal`, and the Bookings and CRM tab shows nothing.
  - **Status.** This is the approved 015 rule working as written, so it is not changed here.
  - **Recommendation.** Two changes:
    - show refused deliveries on the tab, as N-2 proposes for payments;
    - keep the deal ID, which the CRM assigns and the interface does not display, as a keyed digest instead of text, so that the card rule no longer needs to apply to it.
  - **Alternative.** Keep the rule, and state in the signed-webhook guide that deal IDs of 13 or more digits may be refused.
