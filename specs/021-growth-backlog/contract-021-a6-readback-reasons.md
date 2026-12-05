# Spec 021-A6.1 and A6.2 follow-up: the reasons of the read-back summary, contract

Prepared: 2026-12-05, Africa/Cairo, on `codex/spec-021a6-readback-reasons`. The branch started from the head of A7 ([PR 44](https://github.com/nebo23/tracking_sys/pull/44), `1ac01a7`), because both edit the state table of the [execution tracker](execution-tracker.md). PR 44 merged at `4b898e4`, and the branch took `main` after it (`9a29122`).

**Authority:**
- D-136 (1): "the display of read-back results and of the reasons a payment did not post is completed within a stated contract". This document is that contract.
- O-4 of the [A6.2 merge review](merge-review-021-a6-2-whop.md): the summary of Read the last 30 days counts new, already recorded and sandbox payments only, on the Stripe card and on the Whop card. With a mistyped business ID every payment read is `account_mismatch`, and the card shows the payments read but no new ones, without saying why.

Nothing here changes how a payment is mapped, posted or refused. It adds no migration, table or dependency, and calls no provider.

## 1. What the base gives

| Finding on the base | Consequence |
|---|---|
| `POST .../payment-sources/{source_id}/reconcile` answers `ReconcileResult`. Its `outcomes` counts each object read as `stored`, `duplicate`, `not_posted`, `unmapped` or `test_mode` | The counts exist; only the reasons are missing |
| Each mapped object already carries a closed reason code when it posts nothing (`app/payments/stripe.py`, `app/payments/whop.py`). The webhook path stores it in a diagnostic row; the read-back path drops it | The read-back counts the same codes; no new code is introduced |
| The Stripe and Whop cards show `stored`, `duplicate` and `test_mode` only | The cards add the objects that were not counted, with a sentence per reason |
| The Shopify store card already lists what was not counted, one line per outcome with its count, and shows an unknown code as is (`StorePayments.tsx`) | The same pattern, with this contract's codes |

## 2. Response

`ReconcileResult` gains one required field:

```text
reasons: [ { outcome: "not_posted" | "unmapped" | "test_mode", reason: string, count: integer } ]
```

The rules:
- One entry per pair of outcome and reason, with `count` of at least 1, sorted by outcome, then by reason.
- Every object counted `not_posted` or `unmapped` carries a reason. For each of these two outcomes, the counts of its entries add up to `outcomes.<outcome>`.
- `test_mode` appears only with a reason. The Stripe and Whop read-backs give none, so their test objects stay a count in `outcomes.test_mode`.
- An entry holds no payment ID, amount, currency, customer or business ID: only the outcome, the closed code and the count.

The codes a read-back can give:

| Outcome | Code | Stripe objects | Whop payments | Meaning |
|---|---|---|---|---|
| `not_posted` | `authorization` | Charges | Payments | Authorized, not captured |
| `not_posted` | `pending` | Charges, refunds | Payments | Not settled yet |
| `not_posted` | `failed` | Charges, refunds | Payments | Failed, declined or canceled |
| `not_posted` | `dispute_held` | Disputes | (webhook only) | A dispute that is still open |
| `not_posted` | `dispute_closed` | Disputes | (webhook only) | A dispute that closed without a chargeback |
| `unmapped` | `account_mismatch` | None | Payments | A payment of another business than the source's |
| `unmapped` | `invalid_parent` | Refunds, disputes | (webhook only) | No readable ID of its own or of its charge, or the object names itself |
| `unmapped` | `invalid_amount` | All | Payments | The amount is not an exact amount of its currency |
| `unmapped` | `unsupported_currency` | All | Payments | A currency Connect does not hold |
| `unmapped` | `invalid_time` | All | Payments | No readable creation or payment time |
| `unmapped` | `unsupported_state` | Charges | Payments | No readable ID, or a state Connect does not read |

`unsupported_event` and `card_token` belong to webhooks and callbacks, so a read-back never gives them. A code added later reaches the cards as is, and the cards show it in a monospace face until it has a sentence.

## 3. Interface

Both cards keep their sentence of what was read, then add:
- one line per entry, in the order of the answer, with its count, under the heading "Not counted";
- the sentence of each code in English and Arabic. `account_mismatch` asks the reader to check the source's business ID.

The summary's tone is a warning when `outcomes.unmapped` is above 0 or when the read was truncated. Otherwise it stays a success, since pending, authorized, failed and disputed payments are expected states that the read records as they are.

The cards show only these counts. They never show the IDs or amounts of the objects behind them.

## 4. Verification

- **Stripe integration (A61-09):** the existing read-back gives an authorization and an open dispute, so `reasons` is `authorization` 1 and `dispute_held` 1 under `not_posted`, adding up to its count. A new case reads each of the other codes at least once, a test key reads no reason, and the sums hold.
- **Whop integration (A62-09):** the pending payment and the payment of another business give `pending` 1 and `account_mismatch` 1. A new case reads every payment as another business's, the O-4 example. A sandbox read gives no reason.
- **Frontend:**
  - unit tests of both cards: the reasons with their sentences, the warning tone with an unmapped count, an unknown code shown as is, and no reasons list when nothing was left out;
  - a rule test that reads the codes from the backend mappers and checks a sentence in English and Arabic for each;
  - journey 19 (integrations) in Chromium and Firefox. It adds a live Stripe source and answers its read in the browser, as journey 24 answers Paddle's checkout, because a read would call Stripe. It therefore proves the rendering and the accessibility of the list in both themes, not the API path, which the integration cases and `api:check` prove.
- **Mutation check:** mutants of the counting (a reason dropped, the outcome of an entry lost, entries not merged) and of the cards (a reason without its sentence, the success tone kept for an unmapped count).
