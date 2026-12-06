# Spec 021-A6 follow-up: the delivery counts of a payment source, contract

Prepared: 2026-12-06, Africa/Cairo, on `codex/spec-021a6-delivery-counts` (unit W1 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md)). Base: `main` at `82890a5`, migration head `0046_kashier_payments`.

**Authority:**
- D-138 approves items 4.3 and 4.4 of the [Wave A completion request](wave-a-completion.md) as recommended.
- 4.4: "a bounded read for Owners and Admins of the last 30 days' counts per payment source, by outcome and reason, without amounts, identifiers or payloads. Each card shows it in the existing Not counted pattern, in English and Arabic. One route, no table, no migration."
- 4.3: the posted refund stays, and the card shows the later failure through these counts, so that the Owner or Admin knows to check the merchant's alternative refund. No ledger change.

Nothing here changes how a delivery is verified, mapped, posted or refused. It adds no migration, table, index, setting or dependency, and calls no provider.

## 1. What the base gives

| Finding on the base | Consequence |
|---|---|
| Every verified Paymob, Stripe, Whop or Kashier delivery adds one `payment_callback_diagnostics` row: the source, a delivery digest, `received_at`, `outcome` and `reason` (`app/services/payments.py`, `_receive` and `receive_callback`) | The counts exist in the database; no route reads them (N-2 of the [read-back evidence](evidence-021-a6-readback-reasons.md)) |
| `outcome` is one of `OUTCOMES` and `reason` is null or one of `REASONS` (`app/models/payments.py`, checks `valid_outcome` and `valid_reason`) | The answer is bounded by these two closed sets |
| `tracking_lifecycle` deletes the rows 30 days after receipt (015 D14) | The window is the table's retention |
| `tracking_app` holds `SELECT` on the table (`0021`), and the table has no row security | No grant, so no migration |
| The table's only index is `received_at` | The read walks the window table-wide; section 5 bounds and measures it |
| `ReconcileCounts` describes the five outcomes for the read-back. `ReconcileReason.reason` is a plain string | The route reuses `ReconcileCounts`. It adds its own reason model with the closed set, and leaves the read-back's schema unchanged |
| `NotCounted` draws reasons for the read-back (`frontend/src/features/integrations/shared.tsx`) and knows only the Stripe and Whop read-back codes | The cards reuse the component, widened to every code |
| A refund that fails after it succeeded stays posted; its failure is `not_posted` with `failed` (`test_a61_14`, `test_a62_21`) | 4.3 needs only the sentence of `failed` |

## 2. Route

`GET /agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/delivery-counts`

- **Who.** A signed-in Owner or Admin of the agency, with access to the client. The membership check is the read path (`_manager(agency_id)` without `write`), as the list of sources uses, then `get_client`.
- **Refusals.** A Member, a client viewer, another agency's manager, an unknown source and a source of another client all get the same `403 access_denied`, so a caller cannot probe which sources exist.
- **Which sources.** Any payment source of the client: Paymob, Stripe, Whop or Kashier, active or disabled. A disabled source keeps its diagnostics until they expire.
- **Reading is not writing.** The read takes no agency lock, and the source is read with a plain select, never `FOR UPDATE`. A hold (017-C) refuses new creations only, so the counts stay readable on hold. Like every route of the agency, they are refused once it is closing or closed (017-A), because only an active agency works. Nothing is audited, because nothing changes.
- **No provider call, no lock, no rate limit.** The read is one bounded aggregate over the source's rows.

### Response `PaymentDeliveryCounts`

```text
days: 30
outcomes: { stored, duplicate, not_posted, unmapped, test_mode }     (ReconcileCounts)
reasons: [ PaymentDeliveryReason { outcome: "not_posted" | "unmapped" | "test_mode", reason: <REASONS>, count } ]
```

The rules:
- **The window.** The database clock is read once per request (`clock_timestamp()` as a scalar), and the cutoff, that time minus 30 days, is bound into the query: a row counts when `received_at >= cutoff`. `clock_timestamp()` is never written inside the `WHERE` clause, where it would be evaluated once per row. `days` is always 30.
- **`outcomes`.** Every outcome of `OUTCOMES`, with 0 when the window holds none.
- **`reasons`.** One entry per pair of outcome and non-null reason, with `count` of at least 1, sorted by outcome, then by reason. The reason is typed as the closed set `REASONS`, so the OpenAPI contract lists the 16 codes.
  - `stored` and `duplicate` never carry a reason, so they appear only in `outcomes`.
  - Every current mapper gives a reason with `not_posted` and `unmapped`, so their entries add up to `outcomes.not_posted` and `outcomes.unmapped`. A row without a reason still counts in `outcomes`.
  - `test_mode` appears in `reasons` only with a reason: Paymob's `undeclared_integration`. Other test deliveries stay a count in `outcomes.test_mode`.
- **Never in the answer.** An amount, a currency, a payment, order, transaction or event ID, a delivery digest, the time of a single delivery, a payload, a business or merchant ID, or a key.
- **An empty window.** Every count is 0 and `reasons` is empty.

Errors: `403 access_denied` as above; `422` for a malformed UUID.

## 3. The codes and their sentences

The cards give a sentence in English and Arabic for **every** code of `REASONS`, not only those a read-back gives, because a delivery can carry any of them. Stripe, Whop, Paymob and Kashier give these:

| Code | Outcome | Given by | Sentence (meaning) |
|---|---|---|---|
| `authorization` | `not_posted` | Paymob, Stripe, Whop | Authorized, not captured yet |
| `pending` | `not_posted` | All four | Not settled yet |
| `failed` | `not_posted` | All four | **Either a payment that failed, or a refund that failed after it was issued.** For a refund, the refund stays recorded, and the merchant must arrange the customer's refund another way, as Stripe states |
| `dispute_held` | `not_posted` | Stripe, Whop | A dispute that is still open |
| `dispute_closed` | `not_posted` | Stripe, Whop | A dispute that closed without a chargeback |
| `amount_unit_unconfirmed` | `not_posted` | Kashier | Held until the owner's test-mode check confirms the unit of Kashier's amounts |
| `card_token` | `unmapped` | Paymob | A card-token callback, which records no sale |
| `unsupported_event` | `unmapped` | Stripe, Whop | An event Connect does not read |
| `unsupported_state` | `unmapped` | All four | A state Connect does not read, or no readable ID |
| `unsupported_currency` | `unmapped` | All four | A currency Connect does not hold |
| `invalid_amount` | `unmapped` | All four | An amount that is not exact in its currency |
| `invalid_time` | `unmapped` | Paymob, Stripe, Whop | No readable time |
| `invalid_parent` | `unmapped` | Paymob, Stripe, Whop | A refund or dispute without its own sale |
| `account_mismatch` | `unmapped` | Whop | Another business than the source's: check the source's business ID |
| `unsigned_field` | `unmapped` | Kashier | A field Connect relies on was not signed |
| `undeclared_integration` | `test_mode` | Paymob | An integration ID the source does not declare live |

The read-back's existing sentences are the same sentences: one sentence per code serves both summaries. The sentence of `failed` names both cases for the read-back too, because a read can also meet a refund that failed.

## 4. Interface

- **Where.** Each source of the Paymob, Stripe, Whop and Kashier cards asks for its counts. The Payments tab is shown only to Owners and Admins, so only they make the request.
- **The block.** When the window holds at least one delivery, the source adds a block "Deliveries in the last 30 days":
  - the counts of `stored`, `duplicate` and `test_mode`, each with its sentence;
  - a "Not counted, by reason" list in the `NotCounted` pattern, with the sentence of each code and its count;
  - if a `not_posted` or `unmapped` count is larger than the sum of its reasons, a line for the deliveries whose reason was not recorded, so that no count disappears.
- **An answer whose counts are all 0 draws nothing.**
- **A failed read** draws one quiet line, "Delivery counts could not be loaded", so that it is never mistaken for an empty window. The rest of the source stays usable.
- **The tone stays neutral.** Pending, authorized, failed and disputed deliveries are expected states; the sentence of each code says what to check.
- **A code without a sentence** is shown in a monospace face, as `NotCounted` already does. The rule test of section 6 keeps that from shipping.
- **Reuse.** The block is one shared component, so that the CRM and booking counts of W4 can use the same pattern.

## 5. Bounds and the measurement

- **The answer.** At most 5 outcomes and 16 reasons, so it holds at most 21 counts.
- **The cost is table-wide.** `payment_callback_diagnostics` has only the `received_at` index, and the lifecycle job keeps it at 30 days. Each read therefore walks every tenant's rows of the window and filters them by source.
- **The fan-out is per source.** Every source of the Payments tab makes its own read, so a tab with ten sources makes ten table-wide reads.
- **The measurement, written before it runs.** An opt-in case (`TRACKING_REPORT_MEASURE=1`) seeds 1,000,000 rows inside the window, as the migration role. That is about 33,000 verified deliveries a day across the platform. The rows are spread over 2 agencies and 100 sources, because only the window's size matters to a read that the `received_at` index cannot narrow by source. The case then times five reads of one source through the route and records the median and the slowest run. The runtime role's sessions have a 3-second statement timeout.
- **The stop point.** The route ships without an index if the median of the five reads is at most 0.5 s and no read exceeds 1.0 s. Otherwise the fix is an index on `(source_id, received_at)`, a migration that 4.4 did not approve, so the owner decides it first, and the unit stops before its pull request.

## 6. Verification

Backend integration (`test_payment_delivery_counts.py`, disposable PostgreSQL):
- **Each provider's codes.** Signed Paymob, Stripe, Whop and Kashier deliveries through their callbacks, each giving the codes its mapper gives, appear with their counts, and the sums hold.
- **The late refund.** A Stripe refund that succeeded and then failed, and a Whop refund that succeeded and then failed, show `stored` and `not_posted`/`failed` in the counts. The ledger keeps the net, and `test_a61_14` and `test_a62_21` pass unchanged.
- **The window.** Rows at 30 days minus a minute count; rows at 30 days plus a minute do not.
- **Isolation.** The same codes in another client's source and in another agency's source never appear. Another agency's Owner and a source of another client get `403`.
- **Roles.** A Member and a client viewer get `403`.
- **Standing.** An agency on hold still reads its counts; a suspended agency gets `403`, like a stranger.
- **Empty.** A source with no delivery answers all zeros and no reasons.
- **No identifiers.** The answer's JSON holds none of the test's IDs, digests or amounts.
- **The measurement** of section 5, opt in.

Frontend:
- unit tests of the cards: the block with its counts and sentences; the reason-not-recorded line; nothing for an all-zero answer; the quiet line for a failed read;
- **the rule test:** it reads `REASONS` from `backend/app/models/payments.py` and fails when a code has no sentence in English or Arabic, next to the existing test of the read-back codes;
- journey 19 (integrations) in Chromium and Firefox.

Mutation check: mutants of the window, the scope (agency, client, source), the role check, the merging of entries, the omission of `test_mode` reasons and the card's empty-answer rule, each with its detector declared before the run.

## 7. The distinct code that 4.3 does not build

The diagnostics give a failed payment and a refund that failed after it succeeded the same `failed` reason. A distinct code would change `valid_reason`, which is a migration that D-138 does not approve. The shared sentence names both cases. The closing report says whether that is enough.
