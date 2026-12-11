# Spec 021-A6.4: Paymob reads fact sheet and contract

Read: 2026-12-11, Africa/Cairo, from Paymob's official developer portal and the Postman collection those pages link to. Each page was requested once and answered HTTP 200 with server-rendered text. The earlier attempts of 2026-11-30 and 2026-12-06 ([wave-a-preparation.md](wave-a-preparation.md), section 11) received a JavaScript shell or a 403; nothing was bypassed.

Approved: the A6.4 contract of section 11 of the Wave A preparation, approved in advance by D-138 (3); resumed by D-143 (1) after its deferral by D-139. The D-070 rules and amendment A1 of D-067 apply unchanged.

Status: built on `codex/spec-021a-wave-a-resumed` (D-143) against a synthetic Paymob-shaped transport, and corrected under D-144 so that no lock is held while Paymob answers. Paymob was not called, no Paymob account was used and no payment was made.

## 1. Facts

1. **Retrieval by transaction ID** ([by transaction ID](https://developers.paymob.com/paymob-docs/developers/transaction-inquiry-apis/by-transaction-id), last updated June 28, 2026).
   - "Retrieve transaction details by transaction ID." `GET` with the path parameter `transaction_id`. "You should send a valid auth token as a Bearer Token."
   - The 200 answer is one object. Its documented attributes include every field that the processed callback carries and Connect keeps: `id`, `pending`, `amount_cents`, `success`, `is_auth`, `is_capture`, `is_standalone_payment`, `is_voided`, `is_refunded`, `is_3d_secure`, `integration_id`, `has_parent_transaction`, `order` (an object), `created_at` (a string), `currency`, `is_void`, `is_refund`, `error_occured`, `is_live`, `owner` and `parent_transaction` (a string).
   - It also lists billing data, `source_data`, fees, settlement and reconciliation fields, which Connect never keeps.
2. **Inquiry by order ID** ([by order ID or reference](https://developers.paymob.com/paymob-docs/developers/transaction-inquiry-apis/by-order-id-or-reference), last updated June 28, 2026).
   - "You can retrieve the last transaction related to an order ID or a Merchant Order ID." The body takes `auth_token` (required), and `order_id` or `merchant_order_id`: "At least one of the two parameters ... should be passed."
   - The 200 answer is one object. Its documented attributes stop at `pre_conversion_amount_cents`. They **do not list** `is_live`, `is_refund`, `is_void`, `parent_transaction`, `error_occured` or `owner`.
3. **Authentication** ([authentication request](https://developers.paymob.com/paymob-docs/developers/authentication-request-generate-auth-token-1), last updated June 1, 2026). "You'll need to pass your API Key in the body of the request." The body is `{"api_key": ...}`, and the answer carries `token` and a `profile` object.
4. **The Postman collection** ([Transaction Inquiry API](https://github.com/PaymobAccept/API-Postman-Collections/blob/main/Transaction%20Inquiry%20API.postman_collection.json), Paymob's GitHub organisation, linked from both inquiry pages). It names the paths and the host:
   - `base_url` is `https://accept.paymob.com`;
   - `POST {{base_url}}/api/auth/tokens` with `{"api_key": ...}`;
   - `POST {{base_url}}/api/ecommerce/orders/transaction_inquiry` with `{"order_id": ...}` (a string) and the token as a Bearer header, not in the body;
   - `GET {{base_url}}/api/acceptance/transactions/{{transaction_id}}` with the token as a Bearer header.
5. **Test and live.** The pages' "Base URL, Production, Sandbox" boxes are filled by JavaScript and were empty in the served text. The collection names one host. Test and live transactions of one merchant are told apart by their integration IDs (D-070) and by `is_live`, as for callbacks.
6. **Limits.** None of the pages states a rate limit or the token's lifetime.

## 2. Unstated facts and their consequences

| Fact | Consequence in this unit | Settled by |
|---|---|---|
| Whether the order inquiry expects the token in the body (page) or as a Bearer header (collection). | The order inquiry sends both. Neither is harmful: it is the merchant's own token, sent to the same host. | The owner's test-mode check (live-check guide, step 5). |
| The order inquiry's answer omits `is_live`, `is_refund`, `is_void` and `parent_transaction`. | The order inquiry is used only to find the order's last transaction ID. Connect then reads that transaction by ID and maps only that answer, so D-070 decides on the full field set. | Documented; the check confirms the fields. |
| The token's lifetime. | A new token is requested for every lookup and is never stored, logged or reused. | Not needed. |
| A separate sandbox host, and whether test and live share one API key. | One host, `https://accept.paymob.com`. A test transaction posts nothing (`test_mode`) whatever key read it. | The check reads a test-mode transaction. |
| Rate limits. | Connect allows 10 lookups per source every 10 minutes, and a 429 from Paymob answers 503 with nothing stored. | Not needed for a bounded lookup. |
| Whether `created_at` has the same text in a read as in the callback. | The evidence key uses the instant, not the text, so another text form of the same instant counts once. A different instant is stored as a second delivery of the same operation, and the ledger keeps the first and opens a `conflicting_evidence` review item; nothing is counted twice. | The check compares both texts. |
| Whether a refund shares its parent's order ID (D-070), and the answers to an unknown ID or a wrong key. | Already an approved rule (D-070); a 404 is "not found", 401 and 403 are a refused key, anything else is an outage. | The check. |

None of these facts changes the approved contract, so no decision goes back to the owner.

## 3. Contract of the unit (as built)

- **Gate.** The new setting `TRACKING_PAYMENTS_PAYMOB_READS_ENABLED` (off by default) and the new provider rule `paymob.reads` (verified 2026-12-11, review due 2027-12-11), on top of the Paymob gate (`TRACKING_PAYMENTS_PAYMOB_ENABLED`, `payments.processor_records`, `paymob.accept`). While it is closed, a lookup answers 503 `payments_unavailable` before any call to Paymob; callbacks are unaffected. Saving a read key needs only the Paymob gate, so an owner can store the key before lookups are switched on.
- **The read credential.** `PUT /agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/paymob-read-key` with `{"api_key": ...}` (16 to 2,048 printable characters), for Owners and Admins.
  - A Paymob source only; any other answers 409 `provider_mismatch`.
  - The key is sealed with the purpose `read` and the context kind `paymob_read_key`, apart from the HMAC secret (`paymob_hmac`). It is never returned or logged, and it never verifies a callback.
  - A replaced key retires at once, as Stripe's and Whop's read keys do. The audit action is `payment_source.secret_replaced`.
  - Every source response gains `read_key_saved`: whether the source holds an unretired read key.
- **The lookup.** `POST .../payment-sources/{source_id}/paymob-lookup` with exactly one of `transaction_id` or `order_id`, each 1 to 19 digits without a leading zero, for Owners and Admins; anything else answers 422.
  - Refusals, in this order: another provider 409 `provider_mismatch`; a disabled source 409 `source_inactive`; the lookup gate closed 503 `payments_unavailable`; no read key 409 `read_key_required`; more than 10 lookups for the source in 10 minutes 429 with `Retry-After`. None of them calls Paymob.
  - Calls, made before any lock: the token request, then either the transaction by ID or the order inquiry followed by the transaction by ID of the order's last transaction. Nothing else: no list, no refund, void or capture.
  - **No lock while Paymob answers** (D-144, review of PR 55 at `910f2e8`). The refusals above run in a first transaction, which authenticates the browser session, takes no agency, source or revenue lock and commits before Paymob is called. A second transaction authenticates the session again and, under the agency lock that every change of a membership, client, source or key takes, requires the same actor and membership with the Owner or Admin role, the active client and source, and the same read key version, region and declared live integration IDs. Otherwise Paymob's answer is discarded: a lost permission or an archived client answers 403 `access_denied`, a disabled source 409 `source_inactive` and another change 409 `source_changed`; nothing is recorded or audited, and a later lookup records the payment once. The record below is then made under the client's revenue lock.
  - Answers: a 404 is "not found" (`found: false`) and stores nothing. A refused token or read (400, 401 or 403) answers 409 `read_key_rejected`. A timeout, 429, another status or an unreadable body answers 503 `provider_unavailable`; nothing is stored, and a retry later counts the payment once.
  - **Binding checks.** The transaction answer's `id` must equal the requested ID; for an order lookup, the order answer's `order.id` must equal the requested order, and the transaction read next must carry the same `id` and order. Otherwise the outcome is `unmapped` with the reason `account_mismatch`, and nothing is stored.
  - **One interpretation.** The answer is minimized (`minimize`), mapped (`map_transaction` with the source's region and declared live integration IDs), checked against a stored parent sale (`_parent_bound`, D-070) and appended with the intake `paymob` under the client's revenue lock, exactly as a verified callback. A callback and a read of the same transaction state give the same delivery ID, so whichever arrives second is a `duplicate`. A read whose state differs from the stored callback (another amount, for instance) is stored as a second record of the same operation, which the ledger counts once and lists for review as `conflicting_evidence`. A test transaction or an undeclared integration is `test_mode`; a failed, pending or authorization-only transaction is `not_posted`.
  - **Result.** `found`, `kind` (`sale` or `refund`, or null), `outcome`, `reason` and `deferred`. Never an amount, an order or a transaction ID. Each completed lookup leaves the audit action `payment_source.reconciled`; it leaves no callback diagnostic row, so the delivery counts stay a count of callbacks.
- **Interface.** The Paymob card shows whether a read key is saved and offers "Save read key" (or "Replace read key") and, for an active source with a key, "Look up a payment" by transaction or order ID. The result is one notice per outcome and reason, in English and Arabic, never with an ID or an amount. A lookup refreshes the client's figures.
- **Migration.** None. `payment_source_secrets.purpose` already allows `read` (0044), and the audit actions, outcomes and reasons used already exist.
- **Not in this unit.** Lookups by merchant order ID (`merchant_order_id` is the merchant's own free text); a scheduled read; reading other transactions of an order than the last one.

## 4. The required integration cases (section 11 of the preparation)

- A sale delivered by its callback, then looked up: the lookup is a `duplicate`, and the ledger total is unchanged.
- A sale looked up first, then delivered: the callback is a `duplicate`.
- A refund delivered and looked up, in either order: it adjusts its own order's sale once (D-070).
- Also: account mismatch, test mode, a missing record, a provider outage followed by a successful retry, a refused key, the rate limit, two agencies' isolation, and the unchanged callback flow.

## 5. Verification (2026-12-11)

All of it ran against the synthetic transport `backend/tests/paymob_reads_api.py`; Paymob was not called.

- `backend/tests/test_paymob_reads_contract.py`: 35 passed. The reader: a new token per lookup, the order path reading the last transaction again by ID, not found, mismatches by transaction and by order, refused keys, outages, malformed answers and the ID and key shapes.
- `backend/tests/integration/test_paymob_reads.py` on disposable PostgreSQL: 12 passed. Cases `a64_01` to `a64_12`:
  - the sealed read key, apart from the HMAC secret and retired at once;
  - callback then lookup, and lookup then callback, for a sale and a refund, counted once;
  - a refund looked up before its sale;
  - the same instant written differently;
  - a disagreeing read counted once and listed for review;
  - mismatch, test mode and undeclared integrations;
  - not found, outages, a refused key and the retry;
  - gates, rules and refusals;
  - the rate limit;
  - two agencies' isolation;
  - a read key that signs no callback, with nothing leaked.
- D-144 (2026-12-12, tested at `613ac28`): cases `a64_13` to `a64_15` add 8 cases (20 in the module). An unrelated change of the agency, by another manager and by the same Owner in a second session, finishes while Paymob holds its answer. Disabling the source, changing its live integration IDs, replacing its read key, lowering the actor's role or archiving the client during that wait discards the answer, with nothing recorded or audited, and a later lookup records the sale once. The route keeps the cookie, Origin and CSRF checks. The seven lock cases fail at `910f2e8`: the change waits for the agency lock and answers 503 `temporarily_unavailable` after the 3-second lock timeout.
- The 22 cases of `backend/tests/integration/test_paymob.py` (the unchanged callback flow) pass with the shared recording step.
- Frontend: 10 cases in `frontend/tests/unit/features/integrations.test.tsx` (one for `source_changed`, D-144), and a step of journey 19. The step saves a read key through the real API and shows that lookups stay off in the disposable stack, which sets `TRACKING_PAYMENTS_PAYMOB_READS_ENABLED=false`.

The owner's live check, in Paymob's test mode only, is [docs/engineering/live-checks/paymob-reads.md](../../docs/engineering/live-checks/paymob-reads.md).
