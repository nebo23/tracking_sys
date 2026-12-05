# Spec 021-A6 follow-up: merge review of pull request 45 (the read-back reasons)

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- D-131: Claude reviews and merges every Spec 021 pull request as soon as the review confirms it. The two-hourly check found this pull request open.
- D-136 (1): "the display of read-back results and of the reasons a payment did not post is completed within a stated contract". The implementing model built this follow-up under it and does not merge it.

**Reviewed head:** `ef4b90a`, [PR 45](https://github.com/nebo23/tracking_sys/pull/45): the reasons of the Stripe and Whop read-back summary, O-4 of the [A6.2 merge review](merge-review-021-a6-2-whop.md). It follows its [contract](contract-021-a6-readback-reasons.md) and [evidence](evidence-021-a6-readback-reasons.md).

**Base:** `main` at `4b898e4`, the merge of PR 44, which the branch took at `9a29122`. It was still the head of `main` during the review, so the checks ran on the tree that lands on `main`, apart from this record.

**Status:** no blocking defect. PR 45 merges with this record. N-2 and N-3 of the evidence are decisions for the owner later (section 3).

## 1. Scope and method

The change was read against D-136 (1) and the contract. The files read:
- the service (`app/services/payments.py`: `_append`, `_post` and `Reconciled`) and the route's schemas (`app/api/payments.py`);
- the mappers `app/payments/stripe.py` and `app/payments/whop.py`, to establish which codes a read-back can give;
- the cards, `NotCounted` and `readTone` (`frontend/src/features/integrations/`), and the messages in English and Arabic;
- the integration cases A61-09, A61-10, A61-13, A62-05, A62-09 and A62-20, the card and rule tests, the new step of journey 19 and its N-1 correction, and the documents the branch changes.

### The answer

- `_post` returns the mapper's result unchanged when nothing posts. `append_evidence` answers only `stored` or `duplicate`, without a reason. So a reason reaches `reasons` only from a mapper, for an object that was not counted.
- Every `not_posted` and `unmapped` result of the read paths carries a code written in the source:
  - Stripe: `map_charge`, `map_refund` and `map_dispute`;
  - Whop: `map_read`, which calls `map_payment`;
  - the two amount helpers (Stripe's `_amount_reason` and Whop's `_money`), each of which returns one of two written codes.

  So each outcome's entries add up to its count, and no reason can carry provider text, an ID, an amount, a currency or a business.
- Neither read path gives `test_mode` a reason, so a test key or a sandbox source answers an empty list (A61-10, A62-05).
- There is at most one entry per outcome and code from a closed set, so the list is bounded: eleven entries at most for these two providers.
- The route still needs a signed-in Owner or Admin (`_manager` with `write=True`). The list shows a manager nothing beyond what that manager could already read.
- Mapping, posting, refusal, the rate limit and the audit are unchanged. There is no migration, table, dependency, setting or provider call.

### The cards

- `NotCounted` lists the entries in the answer's order with their counts. It uses the definition-list pattern of the Shopify store card (`c-dl` with `a-contents` groups). It draws nothing for an empty list, and it shows a code without a sentence as it is, in monospace.
- `readTone` makes the summary a warning when the read was truncated or `unmapped` is above 0. Otherwise it stays a success, since pending, authorized, failed and disputed objects are expected states.
- The eleven codes of `readReasons` are exactly the codes that the two read paths can give, as traced above. The rule test reads them from the mappers, so a new code without a sentence fails the frontend suite.
- Messages:
  - twelve new keys, without placeholders;
  - English and Arabic hold the same 2,645 keys;
  - the Arabic word for a chargeback matches the setup text of both cards (استرداد قسري).

  Every value passed to a message in the changed screens was compared with the English and Arabic placeholders. Result: 76 messages, no mismatch.

### N-1, journey 19's deal ID (test only)

`deal-${Date.now().toString(36)}` is about eight characters and can never hold a run of 13 digits, so the 015 card-number rule cannot refuse it. The commit changes only the test, and it is kept.

## 2. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements, which this pull request does not change;
- the pinned PostgreSQL 18.6 image as the disposable `tracking_foundation_test`, with synthetic secrets and the repository's role script. The image was pulled through Google's Docker Hub mirror (`mirror.gcr.io`) at the same pinned digest, as in the A7 review;
- the frontend packages from their lockfile under Node 24.

Nothing contacted a provider, and no native database was used.

| Check | Result at `ef4b90a` |
|---|---|
| Ruff check and format | Passed (448 files) |
| Backend unit suite | 1,368 passed, the contract snapshot test included |
| Backend integration suite | 1,015 passed, 11 skipped, 1 failed (O-1), in 33 minutes. The 11 are the 8 opt-in measurement cases and the 3 tracker browser journeys |
| The branch's six new and changed backend cases, run against `main` at `4b898e4` | All six fail with `KeyError: 'reasons'`. At `ef4b90a` the two modules pass, 33 of 33 |
| Frontend unit suite | 873 of 873 passed (45 files), A1-11 included |
| Typecheck, lint, `api:check` | Passed; the contract types match `contracts/openapi.json` |
| Build and bundle check | Passed, with the existing chunk-size warning only; no secret in the build |

Not run here:
- Journey 19. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran it at `6405caa`: Chromium 1 of 1, Firefox 3 of 3 ([evidence](evidence-021-a6-readback-reasons.md), section 3).
- The mutation checks: 7 of 7 backend and 9 of 9 frontend mutants caught, and the journey mutant, as recorded in the evidence.

## 3. Observations

- **O-1, environment-only failure.** `test_a_real_archive_of_the_migrated_database_is_verified` fails here because this container's `pg_dump` is 16.15 and the server is 18.6. It passes with a PostgreSQL 18 client, as in the implementing model's run (1,016 passed, 0 failed).
- **O-2, webhook deliveries that post nothing are not shown (N-2 of the evidence).**
  - Each verified Stripe, Whop or Paymob delivery leaves a diagnostic row with its outcome and code, but no route or card reads them. A delivery that is refused, held or ignored therefore says nothing on its card.
  - The evidence recommends a bounded read of the last 30 days' counts per source, by outcome and code, shown under the card in the same Not counted pattern. It needs a route but no table. This review agrees that it is the natural next step.
  - It needs its own contract and the owner's decision. Until then, Read the last 30 days shows why read-back objects were not counted.
- **O-3, a signed deal with a long numeric value is refused without a visible trace (N-3 of the evidence).**
  - The 015 deal rule (D-068 E5) refuses a deal whose ID, pipeline, stage, previous stage or payment reference holds a Luhn-valid run of 13 to 19 digits. The rule works as approved, and this pull request does not change it.
  - The webhook still answers 200, so the CRM does not retry, and the Bookings and CRM tab shows nothing. For a CRM that numbers its deals with 13 to 19 digits, about one deal in ten would be lost this way.
  - This review recommends deciding it before such a CRM sends real deals. Both of the evidence's changes need their own contract: showing refused deliveries, and keeping the deal ID as a keyed digest. The digest changes what is stored, so it may need a migration.
- **O-4, no owner live check can show a reason.** The owner's checks use Stripe's and Whop's sandboxes only (D-120 (4)), and test mode is decided before every other rule. So a sandbox read lists nothing under Not counted, as both live-check guides now state. Reasons appear only for live sources, which stay gated.

## 4. After the merge

- There is no migration. The owner's native `tracking_sys` needs no upgrade for this follow-up, and no provider or live check is involved.
- After updating the local checkout to `main`, Read the last 30 days on a Stripe or Whop card lists what was not counted and why. A sandbox source lists nothing (O-4).
- The refund that fails after it succeeded remains the owner's open decision (O-2 of the [A6.1 merge review](merge-review-021-a6-1-stripe.md), O-3 of the A6.2 review). The ledger is unchanged.
