# Spec 021-A6.3: Kashier fact sheet and contract

Read: 2026-12-05, Africa/Cairo. The first reading was for the Wave A request ([wave-a-preparation.md](wave-a-preparation.md), section 10). This second reading was made before any code, from Kashier's official developer pages only. Every page loaded.

Approved: GP-04 and WA-9 (D-122), with the conditions of D-136 (1) and (4):
- Kashier events are verified over `signatureKeys` with the Payment API Key of the source's mode.
- No Kashier amount posts until its unit is confirmed by reliable documentary evidence or by a test-mode check the owner agrees to.
- A refund adjusts only a sale of its own `kashierOrderId`.
- Merchant, environment and original-order bindings hold, and nothing is counted twice.

Status: prepared on `codex/spec-021a63-kashier` from `f1d7dd5`. Nothing is implemented, no Kashier account was used and Kashier was not called. The documentation still does not state the unit of the webhook `amount` (section 2). Under WA-9 the unit is still buildable, with its posting gated, and it follows A7 in this round. The owner's agreement to the experiment of section 3 is requested.

## 1. Facts

1. **Keys and modes** ([API keys](https://developers.kashier.io/docs/get-started/api-keys), [secret keys](https://developers.kashier.io/docs/get-started/secret-keys)).
   - "Payment and Secret Keys differ for each mode". "All API requests exist in either test or live mode, so one mode cannot interact with objects in the other."
   - "Put the raw key in the `Authorization` header. Do not add a `Bearer` prefix." Secret keys start with `ksk_test_` for the test hosts and `ksk_live_` for the live hosts, and a test key never works on a live host.
   - Secret key permissions:

     | Permission | Read | Write |
     |---|---|---|
     | Transactions | "View transactions and their details, export them, view fees" | "Refund transactions" |
     | Webhooks log | "View sent webhooks" | "Resend webhooks" |

     Connect needs only the two read permissions.
2. **Signature** ([webhooks](https://developers.kashier.io/docs/webhooks), [manage](https://developers.kashier.io/docs/webhooks/manage)).
   - "Kashier signs every webhook request with SHA256 HMAC so you can verify it wasn't tampered with in transit." The header is `x-kashier-signature`, and the key is the mode's Payment API Key: "Hash the signature payload with your Payment API Key".
   - The signed string: "sort the elements of the `signatureKeys` array in the `data` payload alphabetically", write `key=value` pairs joined by `&`, and "Ensure that only the values of the keys are URL-encoded, not the entire string". The page's example string starts `amount=1&channel=online%20%7C%20e-commerce&currency=EGP`.
   - "Transfer events are signed with your **Transfer API Key**." Transfers are payouts, outside this unit ([payouts webhook](https://developers.kashier.io/docs/payouts/webhook)).
3. **Delivery** ([webhooks](https://developers.kashier.io/docs/webhooks)).
   - "Kashier treats HTTP `200` and HTTP `409 Conflict` as acknowledged". "Any other status code counts as unacknowledged, as does a slow response." No time limit is stated.
   - "Kashier retries an unacknowledged event for a limited time." No count or schedule is stated.
   - "Events may be delivered more than once; make your handler idempotent." "Return `409` for an event you have already processed. Kashier counts `409` as delivered and stops retrying."
4. **Events and fields** ([payloads](https://developers.kashier.io/docs/webhooks/payloads), [manage](https://developers.kashier.io/docs/webhooks/manage)).
   - The events are `pay`, `authorize`, `capture`, `refund`, `partial_refund`, `void`, `reject` and `reversal`. The event name is not a success signal: `data.status` is `SUCCESS`, `FAILURE` or `PENDING`. A `partial_refund` does not match a `refund` subscription.
   - `data` has `merchantOrderId`, `kashierOrderId`, `transactionId`, `amount`, `currency`, `method` and `signatureKeys`. The listed fields include no mode and no merchant ID. The source's key binds both, because each merchant and each mode has its own Payment API Key.
   - "Compare `amount` and `currency` with the order in your own system before you fulfil it." A field outside `signatureKeys` is informational only.
5. **Reading back** ([manage](https://developers.kashier.io/docs/webhooks/manage) and the API reference).
   - `GET /v2/webhooks/records/transaction/:transactionId` on `test-api.kashier.io` or `api.kashier.io` "Returns the delivery log for a given transaction — every webhook attempt made for it, across all your configured webhooks, plus any per-session webhook you passed directly on that transaction" ([reference](https://developers.kashier.io/docs/api-reference/webhooks/getWebhookRecordsForTransaction)). A record has these fields:
     - `payload`: "The request body sent."
     - `responses`: one entry per attempt, with the receiving endpoint's `status`, `body` and `date`.
     - `mode`: `test` or `live`.
     - `status`: `pending`, `delivered`, `retrying` or `failed`.

     No request headers are listed, so the record is not documented to hold `x-kashier-signature`.
   - `GET /v2/webhooks` returns every configured webhook "across both modes" ([reference](https://developers.kashier.io/docs/api-reference/webhooks/listWebhooks)). `POST /v2/webhooks/records/:recordId/resend` "Re-sends a previously recorded delivery to the same URL" ([reference](https://developers.kashier.io/docs/api-reference/webhooks/resendWebhookRecord)).
   - Transactions are listed by `GET /v2/aggregator/transactions`, with a 1-based `page` and a `limit`, and read by `GET /v2/aggregator/transactions/:transactionId` ([transactions](https://developers.kashier.io/docs/accept-payments/transactions), [dashboard API](https://developers.kashier.io/docs/dashboard-api)). "An unrecognized query key is rejected with a `400`", and filter values are case-sensitive. The reference pages give no parameter tables, so the date filters are unverified.
   - Orders are read by `GET /v3/payment/orders` ([order reconciliation](https://developers.kashier.io/docs/accept-payments/order-reconciliation)).
     - Query parameters: `search` (required: "Case-insensitive partial match on your merchant order id"), `status`, `startDate`, `endDate`, `page` (default 1) and `limit` (default 20).
     - Order fields: `amount` and `currency`, `totalCapturedAmount`, `totalRefundedAmount`, `merchantOrderId` and `transactions[]`.
     - Transaction fields: `operation`, `transactionId`, `status`, `amount`, `currency`, `reconcilation` (spelled so, "Match it exactly when you parse") and `merchantWebhookReconciliation`.
6. **Other amounts, for context** ([payment sessions](https://developers.kashier.io/docs/accept-payments/payment-sessions), [refunds](https://developers.kashier.io/docs/accept-payments/refunds), [hashing](https://developers.kashier.io/docs/direct-api/hashing)).
   - A payment session is created with `"amount": "100.00"`.
   - A refund is `PUT /v3/orders/:orderId` with an optional `transaction.amount` (example `3`): "Omit it for a full refund; send it for a partial one."
   - The direct API hashes `/?payment={mid}.{reference}.{amount}.{currency}` with the Payment API Key, as lowercase hex HMAC-SHA256, and its verified test vector writes the amount as `20`.
   - None of these pages states a unit, and none of them is the webhook payload.
7. **Quotas.** Rate limits exist but have no published numbers ([dashboard API](https://developers.kashier.io/docs/dashboard-api)).

## 2. The amount's unit: observations only

| Page | Example | Currency | Unit stated |
|---|---|---|---|
| Webhook payloads | `11334` | EGP | No |
| Webhooks (signature example) | `1` | EGP | No |
| Dashboard API, transaction list | `105` | EGP | No |
| Order reconciliation, order and transactions | `11179.51` | EGP | No |
| Payment sessions, request | `"100.00"` | EGP | No |
| Refunds, request | `3` | none given | No |
| Direct API hashing, test vector | `20` | EGP | No |

The decimals of the order reconciliation and payment session examples suggest major units for those two endpoints. That is an inference about other endpoints, not evidence about the webhook's `data.amount`, which is the value that would post. The unit therefore stays open, and no Kashier amount posts (D-136 (4)).

## 3. The test-mode experiment (requested: the owner runs it)

**Purpose.** Settle the unit of `data.amount` in a payment's webhook and in a partial refund's webhook, with one run in Kashier's test mode.

**Conditions:**
- Test mode, test keys and a test card only.
- Nothing is given to Connect and no public callback is needed (Spec 020 stays gated).
- No key, card or customer data is shared with anyone.

**Steps.**
1. In the Kashier dashboard, switch to test mode. Add a test webhook for the events `pay`, `refund` and `partial_refund`. It can point to any HTTPS address you choose: nothing needs to receive it, because Kashier records the body of every attempt.
2. Create a test payment of exactly **123.45 EGP**, an amount with non-zero piasters that differs from the documentation's examples. Use a payment link in the test dashboard, or a payment session with `"amount": "123.45"` and `"currency": "EGP"`. Pay it with a test card from Kashier's testing page.
3. From the dashboard's page for that transaction, still in test mode, refund **23.45 EGP** of it as a partial refund.
4. With the **test** secret key (raw in `Authorization`, no `Bearer`; Webhooks log and Transactions read permissions only), read:
   - `GET https://test-api.kashier.io/v2/webhooks/records/transaction/<payment transactionId>` and the same for the refund's `transactionId`;
   - `GET https://test-api.kashier.io/v3/payment/orders?search=<merchantOrderId>`.
5. Send back only these values:
   - from each record's `payload`: `event`, `data.status`, `data.amount` exactly as written (with or without quotes and decimals), `data.currency` and `data.signatureKeys`;
   - each record's `mode`;
   - from the order read: `amount`, `totalCapturedAmount` and `totalRefundedAmount`.

   Never send a key, a card number, a customer's details or a whole payload.

**Decision rule** (the record of the owner's answer adopts it; nothing is guessed):

| Payment `data.amount` | Refund `data.amount` | Meaning | Connect posts |
|---|---|---|---|
| `12345` | `2345` | Minor units (piasters) | The integer, with EGP's exponent 2 |
| `123.45` or `"123.45"` | `23.45` or `"23.45"` | Major units | The exact decimal times 100. More than two decimals is refused and held |
| Anything else | Anything else | Still unsettled | Nothing; the unit stays gated |

**What the run cannot show.** The record holds no headers, so it cannot show how a decimal amount is written in the signed string. Connect verifies the signature over each `signatureKeys` value exactly as it appears in the body, never over a reformatted number. The owner's live-check guide verifies a real delivery once Connect's callback is reachable from Kashier (Spec 020).

## 4. Contract of the unit (WA-9, to build after A7)

- **Source.** The kind `kashier` in `payment_sources`, bound to one merchant and one mode (`test` or `live`). The source holds the mode's Payment API Key, sealed with the purpose `signing`, and optionally the mode's Secret Key, sealed with the purpose `read`. This follows the Stripe and Whop sources (`0044`, `0045`), under GP-04's overlap confirmation in both orders. A test-mode source posts nothing.
- **Callback.** `POST /payments/kashier/callback/{public_key}`.
  - A request is verified over `data.signatureKeys` with the source's Payment API Key. An invalid signature, an unknown or disabled key and a malformed body all get the same 401 and store nothing.
  - A verified event is recorded once by `transactionId` and `data.status` and answered `200`. A repeat is answered `409`, which Kashier counts as delivered.
- **Money.**
  - A `pay` or `capture` with `SUCCESS` is a sale keyed by `transactionId` and bound to `kashierOrderId`.
  - A `refund` or `partial_refund` with `SUCCESS` adjusts only the sale of its own `kashierOrderId`. Without one, it is held.
  - `PENDING`, `FAILURE`, `authorize`, `void` and `reject` post nothing. `reversal` is held until its meaning is verified.
- **The gate.** Until the unit is confirmed by a recorded owner decision, every verified `SUCCESS` sale or refund is recorded as `not_posted` with the reason `amount_unit_unconfirmed`. Its `transactionId` stays readable, so that after the decision the bounded read or Kashier's resend can post it once.
- **Reads.** A bounded read of the source's own orders and transactions in its own mode, with the Secret Key, under the A6.1 and A6.2 read limits. The exact filters are verified before use, because unknown query keys answer 400.
- **Migration.** The next free number when the unit is built (`0046` at the time of writing). Delivery rows are kept 13 months and raw bodies never (WA-12).
