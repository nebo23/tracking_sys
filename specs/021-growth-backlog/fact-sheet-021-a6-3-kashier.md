# Spec 021-A6.3: Kashier fact sheet and contract

Read: 2026-12-05, Africa/Cairo, from Kashier's official developer pages only. Every page loaded.
- The first reading was for the Wave A request ([wave-a-preparation.md](wave-a-preparation.md), section 10).
- The second was made before any code.
- The third, for this revision 2, added the signature samples, the signed-field rule and the printed signature example (section 1, items 2 and 4).

Approved: GP-04 and WA-9 (D-122), with the conditions of D-136 (1) and (4):
- Kashier events are verified over `signatureKeys` with the Payment API Key of the source's mode.
- No Kashier amount posts until its unit is confirmed by reliable documentary evidence or by a test-mode check the owner agrees to.
- A refund adjusts only a sale of its own `kashierOrderId`.
- Merchant, environment and original-order bindings hold, and nothing is counted twice.

Status: revision 2, on `codex/spec-021a63-kashier`. The branch is stacked on the head of the read-back reasons ([PR 45](https://github.com/nebo23/tracking_sys/pull/45), `ef4b90a`), because both touch the payment cards, the message files, the integrations unit tests and journey 19. No Kashier account was used, and Kashier was not called.
- The documentation still does not state the unit of the webhook `amount` (section 2).
- The third reading found that Kashier does not sign a webhook's operation (`event`) (section 1, item 4).
- The unit is built with every amount gated (section 4).
- The owner's agreement to the test-mode experiment of section 3 is requested. That one run now settles the operation and the mode as well as the unit.

## 1. Facts

1. **Keys and modes** ([API keys](https://developers.kashier.io/docs/get-started/api-keys), [secret keys](https://developers.kashier.io/docs/get-started/secret-keys)).
   - "Payment and Secret Keys differ for each mode". "All API requests exist in either test or live mode, so one mode cannot interact with objects in the other."
   - "Put the raw key in the `Authorization` header. Do not add a `Bearer` prefix." Secret keys start with `ksk_test_` for the test hosts and `ksk_live_` for the live hosts, and a test key never works on a live host.
   - Secret key permissions:

     | Permission | Read | Write |
     |---|---|---|
     | Transactions | "View transactions and their details, export them, view fees" | "Refund transactions" |
     | Webhooks log | "View sent webhooks" | "Resend webhooks" |

     A later confirmation read needs only the two read permissions.
2. **Signature** ([webhooks](https://developers.kashier.io/docs/webhooks), [manage](https://developers.kashier.io/docs/webhooks/manage)).
   - "Kashier signs every webhook request with SHA256 HMAC so you can verify it wasn't tampered with in transit." The header is `x-kashier-signature`, and the key is the mode's Payment API Key: "Hash the signature payload with your Payment API Key", "not your Secret Key".
   - The signed string: "sort the elements of the `signatureKeys` array in the `data` payload alphabetically", write `key=value` pairs, "Join each pair with `=` and all pairs with `&`", and "Ensure that only the values of the keys are URL-encoded, not the entire string".
   - **What the signature covers.** "The signature covers the fields listed in `signatureKeys` and nothing else." "Reject the event if a field you rely on is missing from the list." "Treat any field outside `signatureKeys` as informational."
   - **The page's three samples.**
     - Node.js sorts `data.signatureKeys`, picks those fields from `data` and writes them with the `query-string` package's `stringify`. The page does not name its options.
     - PHP writes the pairs in the sorted order with `http_build_query(..., PHP_QUERY_RFC3986)`.
     - C# sorts with `StringComparer.Ordinal` and escapes each value with `Uri.EscapeDataString`.

     The PHP and C# encoders are RFC 3986: every byte of the UTF-8 value except `A-Z`, `a-z`, `0-9`, `-`, `.`, `_` and `~` becomes `%XX`, and a space becomes `%20`.
   - **Output.** The HMAC is hex. The page compares it "byte-for-byte, case-insensitive". It also says to "ignore any `hash` field in the payload; verify with `x-kashier-signature`."
   - **The printed example.**
     - Step 4 prints the signed string of a trimmed `data` object whose `amount` is the JSON number `1`.
     - Step 5 prints its digest "Using the same illustrative key (`11111`) as the Request hashing examples": `9610477b2255b2a8ef84fd89adfaa5f1305ff9c20324205851890f1ea03109f4`.
     - Checked on 2026-12-05: the string rebuilt from the printed object equals the printed string. The rebuild sorts the keys, encodes the values under RFC 3986 and writes the number as `1`. Its HMAC-SHA256 with `11111` equals the printed digest. Connect's tests use this example as a known answer.
   - **Not stated.** The pages do not say how a number other than `1`, a boolean, null or an object is written into the string. The three samples would write them differently.
   - "Transfer events are signed with your **Transfer API Key**." Transfers are payouts, outside this unit ([payouts webhook](https://developers.kashier.io/docs/payouts/webhook)).
3. **Delivery** ([webhooks](https://developers.kashier.io/docs/webhooks), [manage](https://developers.kashier.io/docs/webhooks/manage)).
   - "Kashier treats HTTP `200` and HTTP `409 Conflict` as acknowledged". "Any other status code counts as unacknowledged, as does a slow response." No time limit is stated, and the guide says "Don't send a response body" and "return `200` first and do the work afterwards".
   - "Kashier retries an unacknowledged event for a limited time." No count or schedule is stated.
   - "Events may be delivered more than once; make your handler idempotent." "Key your processing on `transactionId` + `status`". "Return `409` for an event you have already processed. Kashier counts `409` as delivered and stops retrying."
   - **Limits.** The address must be "a public `https` URL". There are at most 5 webhooks per mode. Repeated resends are rate-limited (`429`). The pages publish no sender addresses.
4. **Events and fields** ([payloads](https://developers.kashier.io/docs/webhooks/payloads), [manage](https://developers.kashier.io/docs/webhooks/manage)).
   - **`event` is not signed.** A body has two top-level fields, `event` and `data`. "The `event` field is the transaction operation, set verbatim." It sits outside `data`, so it is outside the signature.
   - **Operations.**
     - The operations are `pay`, `authorize`, `capture`, `refund`, `partial_refund`, `void`, `reject` and `reversal`. The pages do not define them.
     - Webhooks subscribe to `pay`, `authorize`, `capture`, `refund`, `void` and `reversal`. "A transaction whose operation is `partial_refund` does not match a `refund` subscription."
     - A per-session `serverWebhook` is not filtered by event.
   - "`event` is not a success signal": `data.status` is `SUCCESS`, `FAILURE` or `PENDING`.
   - **Signed fields.** The example `signatureKeys` holds `amount`, `channel`, `currency`, `kashierOrderId`, `merchantOrderId`, `method`, `orderReference`, `status`, `transactionId` and `transactionResponseCode`.
   - **Merchant and mode.**
     - The payload has no merchant ID and no mode. In the example, `data.merchantDetails` holds only a business email.
     - A webhook object of the management API has a `merchantId` (example `MID-XXXXX-XXX`) and a `mode`, and "the webhook only receives events emitted in this mode."
     - So the signature binds an event to whoever holds the source's Payment API Key. The merchant ID and the mode are declared by the Owner or Admin, not verified.
   - "Compare `amount` and `currency` with the order in your own system before you fulfil it."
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

**Purpose.** One run in Kashier's test mode settles three things:
- the unit of `data.amount`, in a payment's webhook and in a refund's;
- how Connect can trust the operation, which Kashier does not sign (section 1, item 4);
- whether a source's mode can be told from its keys.

**Conditions:**
- Test mode, test keys and a test card only.
- Nothing is given to Connect, and no public callback is needed (Spec 020 stays gated).
- No key, card or customer data is shared with anyone.

**Steps.**
1. In the Kashier dashboard, switch to test mode. Add a test webhook for the events `pay` and `refund`. It can point to any HTTPS address you choose: nothing needs to receive it, because Kashier records the body of every attempt.
2. Create a test payment of exactly **123.45 EGP**, an amount with non-zero piasters that differs from the documentation's examples. Use a payment link in the test dashboard, or a payment session with `"amount": "123.45"` and `"currency": "EGP"`. Pay it with a test card from Kashier's testing page.
   - If you create a payment session, you may also set its `serverWebhook` to the same address. A per-session webhook is not filtered by event, so it also receives the partial refund.
3. From the dashboard's page for that transaction, still in test mode, refund **23.45 EGP** of it as a partial refund.
4. With the **test** secret key, read the following. Send the key raw in `Authorization`, with no `Bearer`. It needs only the Webhooks log and Transactions read permissions.
   - `GET https://test-api.kashier.io/v2/webhooks/records/transaction/<payment transactionId>`, and the same for the refund's `transactionId`;
   - `GET https://test-api.kashier.io/v3/payment/orders?search=<merchantOrderId>`.
5. Send back only these values:
   - **From each record's `payload`:** `event`; `data.status`; `data.amount` exactly as written, with or without quotes and decimals; `data.currency`; and `data.signatureKeys`.
   - **From each record:** its `mode`.
   - **Whether the refund had a record at all.** A partial refund does not match a `refund` subscription, so an empty answer for the refund is itself a result.
   - **Whether the refund's payload names the payment.** Answer yes or no: does it carry the same `kashierOrderId` and `merchantOrderId` as the payment, with a `transactionId` of its own?
   - **From the order read:**
     - `amount`, `totalCapturedAmount` and `totalRefundedAmount`;
     - for each entry of `transactions[]`: `operation`, `status` and `amount`, and whether its `transactionId` is the payment's or the refund's.
   - **The two Payment API Keys.** Answer yes or no: does the test Payment API Key differ from the live one? Compare them in the dashboard, and never send either key.

   Never send a key, a card number, a customer's details or a whole payload.

**Decision rule** (the record of the owner's answer adopts it; nothing is guessed):

| Question | Answer from the run | What Connect does |
|---|---|---|
| Unit | Payment `12345`, refund `2345` | Minor units: the integer, with EGP's exponent 2 |
| Unit | Payment `123.45` or `"123.45"`, refund `23.45` or `"23.45"` | Major units: the exact decimal times 100. More than two decimals is refused and held |
| Unit | Anything else | Still unsettled; nothing posts |
| Operation | An operation field appears in `signatureKeys` | Connect relies on that signed field |
| Operation | No operation field is signed | Before an event posts, Connect confirms it with the order read in the source's mode, with the source's Secret Key. It takes the operation, status and amount from Kashier's copy in `transactions[]`, as Whop's live confirmation does (D-135). The Secret Key then becomes required for a live source |
| Partial refunds | The partial refund had no record | The webhook alone would miss partial refunds, so the order read of the previous row is required |
| Mode | The test and live Payment API Keys differ | A source verifies only events of its own mode |
| Mode | They are the same | The mode is confirmed by the order read on the declared mode's host |

The gate of section 4 opens only through a reviewed code change and a recorded owner decision that settles all three questions, never through a setting. When that change adds the Secret Key, Connect refuses a key whose prefix (`ksk_test_` or `ksk_live_`) contradicts the source's declared mode.

**What the run cannot show.** The record holds no headers, so it cannot show how a decimal amount is written in the signed string. Connect verifies the signature over each `signatureKeys` value exactly as it appears in the body, never over a reformatted number. The owner's live-check guide verifies a real delivery once Connect's callback is reachable from Kashier (Spec 020).

## 4. Contract of the unit (revision 2, as built)

- **Source.**
  - The kind `kashier` in `payment_sources`, in the region `egypt`, bound to a declared merchant ID and a declared mode (`test` or `live`).
  - The payload carries neither, so both are **declared, not verified** (section 1, item 4). The interface never presents them as verified.
  - The merchant ID follows the documented example: `MID-` and letters or digits in hyphen-separated groups, at most 64 characters. The API checks this pattern; the database only bounds it.
  - The source holds the mode's Payment API Key, sealed with the purpose `signing`. A replaced key stays valid for 24 hours, as a Paymob secret does.
  - The Secret Key is not collected in this unit, because nothing here reads Kashier. The change that adds the confirmation read adds it (section 3).
  - GP-04's overlap confirmation applies in both orders, as for Stripe and Whop (`0044`, `0045`).
- **Callback.** `POST /payments/kashier/callback/{public_key}`.
  - **Verification.**
    - The verifier takes the `signatureKeys` of `data`, removes duplicates and sorts them by code point. Each must be a key of letters, digits or `_`.
    - Each value is written as follows:
      - a JSON string as it is;
      - a JSON number as its text in the body, never reformatted;
      - a key absent from `data` is left out, as the Node.js sample's pick does.
    - Each value is encoded under RFC 3986. The pairs are joined with `=` and `&`.
    - The string is hashed with HMAC-SHA256 under each live Payment API Key of the source. The hex digest is compared case-insensitively in constant time.
    - A body is unverifiable when:
      - a boolean, null, object or array is among the signed values;
      - `signatureKeys` is missing, empty or holds something other than such keys;
      - the signature is invalid;
      - the body is malformed.

      These cases, an unknown or disabled key and a key of another provider all get the same 401, and nothing is stored.
  - **Answers.** Every verified delivery is answered 200 without a body (section 1, item 3) and leaves one diagnostic row.
  - **Fields Connect relies on.** These are `transactionId`, `status`, `kashierOrderId`, `amount` and `currency`. If one is missing from `signatureKeys`, or from `data`, the delivery is recorded as `unmapped` with the new reason `unsigned_field`.
  - **`event` is never read** to decide anything.
- **Outcomes.** They branch on signed fields only, in this order:
  1. A test-mode source: `test_mode`.
  2. An unsigned relied-upon field: `unmapped`, `unsigned_field`.
  3. `status`:
     - `PENDING`: `not_posted`, `pending`;
     - `FAILURE`: `not_posted`, `failed`;
     - any other value: `unmapped`, `unsupported_state`.
  4. For `SUCCESS`:
     - a currency that is not an ISO 4217 code with zero or two decimals, as for Whop (WA-8): `unmapped`, `unsupported_currency`;
     - an amount that is not a positive decimal number of at most 18 digits before the point and 6 after it: `unmapped`, `invalid_amount`;
     - otherwise, **the gate**: `not_posted`, with the new reason `amount_unit_unconfirmed`, whatever the unsigned `event` says.

  No outcome posts, and this unit has no code path that posts a Kashier amount.
- **Replays.**
  - The diagnostic row is keyed by a digest of the received signature, as a Paymob callback's is. It holds no amount and no identifier.
  - Nothing in this unit marks a delivery as processed, so no delivery is ever answered 409 and a repeat simply leaves another row. Once the gate opens, a delivery that Kashier sends again is processed then, once: the posting's delivery ID is derived from the source, `transactionId` and `status`, as the documentation asks.
  - **Retention.** Diagnostic rows are deleted 30 days after receipt (015 D14), and they hold no amount. A payment received while the gate is closed can be counted later only if Kashier delivers it again. Kashier's resend is rate-limited, and its window is not documented. **Payments received while the gate is closed may therefore never be counted.** The card and the live-check guide say so.
- **Not in this unit.**
  - The bounded read: its filters are unverified, and unknown query keys answer 400.
  - The confirmation read of section 3, and the Secret Key it needs.
  - A view of the deliveries (N-2 of the [read-back evidence](evidence-021-a6-readback-reasons.md), an owner decision).
  - The Kashier card offers no "Read the last 30 days", and the read-back route refuses a Kashier source (`409 provider_mismatch`).
- **Migration.** `0046_kashier_payments`. It brings:
  - the provider `kashier` (region `egypt`, no live integration IDs);
  - its binding: a merchant ID of 1 to 64 printable characters in `account_ref`, and the mode `test` or `live` in `environment`;
  - the reasons `amount_unit_unconfirmed` and `unsigned_field`.

  Raw bodies are never kept (WA-12). The revenue evidence intake `kashier` is added only when the gate opens.
