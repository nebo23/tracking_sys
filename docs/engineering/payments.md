# Payments and declared revenue (specification 015, first round)
Status: 015-A (the evidence store and the ledger read), 015-B (Paymob sources and signed processed callbacks, off by default) and 015-C (transaction CSV imports and manual declarations) are implemented under D-066 and D-067 against a synthetic Paymob-shaped sender and fixture tests. No call to Paymob has been made, no real payment was involved, and no migration has run on the native `tracking_sys`. Live callbacks need an HTTPS-hosted API (020) and an owner sandbox account, which remain separate decisions. Design: [design-015a.md](../../specs/015-business-integrations/design-015a.md); evidence: [evidence.md](../../specs/015-business-integrations/evidence.md).

## Revenue evidence and the ledger read (015-A)
Every intake path appends 007-A evidence records to `revenue_evidence`, one row per received record of one client, under the client's revenue lock. The lock's database clock read is the receipt time, so the receipts of one client increase in commit order. The ledger is never stored: each read runs the 007-A calculation over the client's records in receipt order.

| Intake | Source account | Evidence class | Verified |
|---|---|---|---|
| Paymob processed callback | `paymob-egypt` | `confirmed_capture` (sales and captures), `confirmed_adjustment` (refunds and voids) | Yes |
| CSV import | `declared` | `manual_declaration` | No |
| Manual declaration | `declared` | `manual_declaration` | No |
| Shopify store (021-B1.1, [commerce guide](commerce.md)) | `shopify:<shop ID>` | `confirmed_capture` and its adjustments for a processing gateway; `manual_declaration` for a manual gateway such as cash on delivery | Processing gateways only |

An exact redelivery (same source account, delivery ID and content) is stored once. A reused delivery ID with other content is stored and reported as `delivery_id_reused`. The runtime role may insert and read evidence, never update or delete it. Evidence is kept for the life of the client workspace (D14, provisional; legal retention is pending Q-012 and Q-003).

`GET /agencies/{agency_id}/clients/{client_id}/revenue` needs `finance:read`: Owners and Admins, members with the financial grant, or read keys with their financial grant. Ingest keys are refused. The answer has:
- `verified`: per-currency totals (captured, refunded, charged back, reversed, corrected and net) and the transactions with their entries;
- `declared`: the declared items and per-currency declared sales and refunds, never part of `verified`;
- `pending`: adjustments waiting for their parent (`parent_missing`, `parent_unresolved`), and Paymob refunds held back because their stored parent sale carries another signed order ID (`parent_order_mismatch`, D-070);
- `reconciliation`: disagreements (`conflicting_evidence`, `delivery_id_reused`, `exceeds_outstanding` and the other 007-A reasons).

Amounts are decimal strings in their own currency; currencies are never added together. Lists are bounded to 1,000 items, newest first, with a `truncated` flag; totals cover every record.

## Paymob sources (015-B)
A Paymob source belongs to one client. Owners and Admins manage sources, and every change is audited:

| Route | Body | Audit |
|---|---|---|
| `POST /agencies/{a}/clients/{c}/payment-sources` | `{"provider": "paymob", "region": "egypt", "name": ..., "hmac_secret": ..., "live_integration_ids": [...]}` | `payment_source.created` |
| `GET /agencies/{a}/clients/{c}/payment-sources` | | |
| `PUT /agencies/{a}/clients/{c}/payment-sources/{id}/secret` | `{"hmac_secret": ...}` | `payment_source.secret_replaced` |
| `PATCH /agencies/{a}/clients/{c}/payment-sources/{id}` | Any of `{"name": ...}`, `{"status": "active" \| "disabled"}` and `{"live_integration_ids": [...]}`; `null` leaves a field unchanged | `payment_source.updated` |

**Overlap with a store (021-B1.1, D-118 A1).** While a store of the client has a payment method whose payments the store records (see the [commerce guide](commerce.md#who-records-a-payment-method-gp-04)), creating a source or turning a disabled one on answers `409 overlap_confirmation_required` until the request carries `"confirm_no_overlap": true`, the Owner's or Admin's confirmation that the same payments do not also reach the store's records; the confirmation is audited `payment_source.overlap_confirmed`. The flag defaults to `false` and changes nothing else.

**Live integration IDs (D-070).** Paymob's processed callback does not sign `is_live`, so a holder of one signed test-mode callback could otherwise change it to `true` without breaking the signature (review finding R001). Paymob issues separate integration IDs for test and live mode (the dashboard's integration table changes with the mode), and `integration_id` is signed. Each source therefore lists the merchant's live integration IDs: 1 to 20 positive integers, copied from the dashboard in live mode. Only a callback whose signed `integration_id` is in the list and whose `is_live` is true can post; any other verified callback counts as `test_mode` (with the reason `undeclared_integration` when the integration is not listed). Never list a test integration: its test payments would then count as verified revenue. The declaration is the source's owner's assertion, audited like every source change.

The merchant's HMAC secret comes from the Paymob dashboard (API keys page, visible to the main account user only). It is entered once, sealed under the token keyring, and never returned, logged or included in an error. A replaced secret stays valid for 24 hours, then the lifecycle runner deletes it. Each source answers with its `callback_path`, `/payments/paymob/callback/ppk_<43 characters>`. The client sets the API's HTTPS origin followed by that path as the processed callback (webhook) URL of its Paymob integration, or as the intention's `notification_url`. The key is unguessable; treat the full URL as confidential.

Only the `egypt` region exists in this round. Times without an offset are read as Cairo local time, the first occurrence for a repeated hour. The other regions (Oman, Saudi Arabia, the United Arab Emirates) need their own verification.

## Callbacks
`POST /payments/paymob/callback/{public_key}?hmac=<hex>` is public. The steps:
1. While `TRACKING_PAYMENTS_PAYMOB_ENABLED` is false, or the `payments.processor_records` or `paymob.accept` rule is stale or past its review date (2027-11-21), the route answers `503 payments_unavailable` before anything else.
2. The trusted intake rate (`TRACKING_INGEST_TRUSTED_PER_MINUTE`) applies per peer address and per key, known or not; a 429 carries `Retry-After`.
3. An unknown, malformed or disabled key, a body that is not a JSON object with `type` and `obj`, a missing field, and a signature that matches no live secret all answer `401 invalid_signature`. Nothing is stored.
4. A verified callback is reduced at once to the allowed fields: the transaction, order and integration IDs, the amount, the currency, the state flags and the time. Card, billing, shipping, customer, item and token data are never stored or logged.
5. Every verified callback answers `200 {"status": "received"}`, so Paymob stops retrying, and leaves one diagnostic row.

The signature is HMAC-SHA512 of the concatenated values of `amount_cents`, `created_at`, `currency`, `error_occured`, `has_parent_transaction`, `id`, `integration_id`, `is_3d_secure`, `is_auth`, `is_capture`, `is_refunded`, `is_standalone_payment`, `is_voided`, `order.id`, `owner`, `pending`, `source_data.pan`, `source_data.sub_type`, `source_data.type` and `success`, with booleans as `true` or `false`. The text of a null value is not documented; it is read as an empty string until the live check confirms it. Card token callbacks (`type` `TOKEN`) are verified with their own documented list and post nothing. The browser response redirect (GET) is never accepted.

## States and mapping

| Callback | Outcome |
|---|---|
| `is_live` not true (test mode) | `test_mode`, nothing posted |
| Signed `integration_id` not among the source's live integration IDs | `test_mode` (`undeclared_integration`), nothing posted |
| `success` false or `error_occured` true | `not_posted` (`failed`) |
| `pending` true | `not_posted` (`pending`) |
| `is_auth` true | `not_posted` (`authorization`) |
| Standalone payment, no parent | Sale (`confirmed_capture`), operation = transaction ID |
| Capture of an authorization (`is_capture`, with a parent) | Sale (`confirmed_capture`), operation = capture transaction ID |
| Refund or void (`is_refund` or `is_void`, with a parent) | Refund (`confirmed_adjustment`) of the parent; reason `void` for a void |
| Anything else, an amount, currency or time that cannot be read | `unmapped` with a closed reason, nothing posted |

The parent transaction re-sent after a refund or void maps to the same sale and is an exact redelivery. A refund that arrives before its sale stays pending until the sale arrives.

**Refund binding (D-070).** The `parent_transaction` that names a refund's or void's sale is not signed, so a holder of one signed refund could otherwise point it at another sale of the same client (review finding R001). The signed `order.id` binds them instead: a refund or void adjusts only a sale that carries the same signed order ID. When the named sale is already stored with another order ID, the callback is `unmapped` (`invalid_parent`) and stores nothing. When the refund arrives first and its sale then arrives with another order ID, every ledger read holds the refund back: it appears in `pending` as `parent_order_mismatch` and never reaches verified totals, the journal, attribution or conversion delivery. That a refund carries its parent's order ID is not stated in the Paymob pages read on 2026-11-22; the live check confirms it, and until then a refund whose order differs stays visibly pending rather than silently adjusting a sale. A refund that references an authorization instead of its capture, and a void of an authorization that was never captured, stay pending and never change verified totals. Chargebacks have no documented callback and are not mapped. Only currencies with two decimals are mapped from `amount_cents`.

## Diagnostics
`payment_callback_diagnostics` holds, per verified callback, the source, a SHA-256 digest of the received signature, the receipt time and the outcome (`stored`, `duplicate`, `not_posted`, `unmapped`, `test_mode`) with its reason. It holds no payload. The lifecycle runner deletes rows 30 days after receipt.

**Delivery counts (W1, D-138 4.4).** `GET /agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/delivery-counts` answers an Owner or Admin of the agency the counts of one source's rows of the last 30 days: one count per outcome, and one entry per outcome and closed reason, without an amount, an identifier, a digest or the time of a single delivery. Every other caller, and a source of another client or agency, gets the same `403 access_denied`. Each payment card shows these counts under Deliveries in the last 30 days, and draws nothing when the window is empty ([contract](../../specs/021-growth-backlog/contract-021-a6-delivery-counts.md)). A refund that fails after it succeeded stays posted, and its delivery is counted under `not_posted` with the reason `failed`, whose sentence says that the merchant must refund the customer another way (4.3).

## CSV import (015-C)
A transaction CSV file is UTF-8 (a leading byte order mark is ignored), comma separated and quoted as RFC 4180, with a header row. Columns:

| Column | Required | Content |
|---|---|---|
| `operation_id` | Yes | 1-128 printable characters, unique within the file |
| `kind` | Yes | `sale` or `refund` |
| `amount` | Yes | A positive decimal in major units, at most the currency's decimals (`1500.00`) |
| `currency` | Yes | An allow-listed ISO 4217 code (the 014 currency table) |
| `effective_at` | Yes | ISO 8601 with an offset, not later than one day after receipt |
| `parent_operation_id` | For refunds | The refunded sale; absent for a sale |
| `source_reference` | No | At most 256 characters |
| `reason` | No | At most 1,024 characters |

The file is refused as a whole (`422`) with `invalid_encoding`, `invalid_csv`, `empty_file`, `missing_column`, `duplicate_column`, `unknown_column`, `personal_data_column` (a header naming a name, email, phone, address, street, city or postal code) or `too_many_rows` (above 10,000 data rows). A body above 2 MiB is answered `413` before it is parsed. Row error codes: `wrong_field_count`, `formula_cell` (a cell beginning with `=`, `+`, `-`, `@`, a tab or a carriage return), `missing_value`, `invalid_operation_id`, `invalid_kind`, `invalid_amount`, `unsupported_currency`, `invalid_time`, `invalid_parent`, `value_too_long`, `invalid_text`, `prohibited_value` (an email address, an international phone number or a card number in the reason or source reference) and `duplicate_row`. No answer echoes a rejected value.

| Route | Answer |
|---|---|
| `POST /agencies/{a}/clients/{c}/revenue-imports/preview` (body `text/csv`) | `import_id` (the SHA-256 of the file), the counts and each row's status and codes; nothing is stored |
| `POST /agencies/{a}/clients/{c}/revenue-imports/{import_id}` (the same body) | `201` with the import record and the row results; `200` with the same record for a repeated commit, which stores nothing; `422 import_mismatch` when the body differs |

Both need an Owner or Admin session. A commit stores each valid row once as unverified evidence and records an audit event `revenue_import.committed`. The file is never kept: `revenue_imports` holds its digest and counts, and the lifecycle runner deletes the record 13 months (395 days) after the commit. The evidence stays. A row committed again through another file is an exact redelivery.

## Manual declarations
`POST /agencies/{a}/clients/{c}/revenue-declarations` with `{"operation_id", "kind", "amount", "currency", "effective_at", "parent_operation_id"?, "source_reference"?, "reason"}` declares one sale or refund. It has the CSV row rules, a required reason, the declaring user as actor and an audit event `revenue.declared`, and answers `201` with `stored` or `duplicate`. A refusal answers `422` with the first closed code. Declarations are unverified: they never enter verified totals, and conversion delivery (014-B) never enqueues them. Audited corrections, which change verified totals, belong to 007-B.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `TRACKING_PAYMENTS_PAYMOB_ENABLED` | `false` | The Paymob source type; off is the kill switch for source creation and callbacks |
| `TRACKING_PAYMENTS_PAYMOB_READS_ENABLED` | `false` | Paymob lookups by transaction or order ID (021-A6.4); off answers 503 before any call to Paymob. Saving a read key needs only the Paymob setting |
| `TRACKING_PAYMENTS_STRIPE_ENABLED` | `false` | The Stripe source type (021-A6.1); off is the kill switch for source creation, callbacks and read-backs |
| `TRACKING_PAYMENTS_WHOP_ENABLED` | `false` | The Whop source type (021-A6.2); off is the kill switch for source creation, callbacks and read-backs |
| `TRACKING_PAYMENTS_KASHIER_ENABLED` | `false` | The Kashier source type (021-A6.3); off is the kill switch for source creation and callbacks |
| `TRACKING_TOKEN_KEYRING`, `TRACKING_TOKEN_KEYRING_ACTIVE` | blank | Seal merchant HMAC secrets; routes that need them answer 503 while unset |
| `TRACKING_INGEST_TRUSTED_PER_MINUTE` | 600 | The callback rate per peer and per key |
| `TRACKING_PAYMENT_DIAGNOSTIC_RETENTION_DAYS` (lifecycle runner) | 30 | Diagnostic rows; a deployment may shorten it, not extend it |
| `TRACKING_REVENUE_IMPORT_RETENTION_DAYS` (lifecycle runner) | 395 | Import records; a deployment may shorten it, not extend it |

## Lifecycle
`python -m app.lifecycle` deletes, as `tracking_lifecycle`: callback diagnostics 30 days after receipt, retired payment source secrets, and revenue import records 395 days after the commit. It never reads or deletes evidence.

## Before any live use
- An HTTPS-hosted API (020) and an owner Paymob sandbox account for a live callback check, separately approved. The check confirms the null text form in the signature, the references of refunds after captures, that a refund or void carries its parent's order ID (D-070), that test and live integration IDs differ, and the retry behavior.
- A legal review (Q-012) of whether a merchant may direct callbacks that carry the last four digits of a card to this platform under Paymob's terms.
- Native `tracking_sys` migration of `0020` to `0022`, and deployment, which remain separate owner decisions.

## Stripe sources (specification 021-A6.1, D-122 GP-04 and WA-7)
- **Source.** `POST .../payment-sources/stripe` takes a name, the endpoint's `whsec_` signing secret and a restricted key (`rk_test_` or `rk_live_`) with Read on charges, refunds and disputes. Both are sealed in `payment_source_secrets`, told apart by `purpose` (`signing`, `read`), and never returned. `PUT .../stripe-keys` replaces either: the previous signing secret stays valid 24 hours, the previous restricted key retires at once. A Stripe source has region `global` and no live integration IDs. GP-04's overlap confirmation applies in both orders, as for Paymob.
- **Callback.** `POST /payments/stripe/callback/{public_key}` (up to 256 KiB) needs `Stripe-Signature` with `t` within 300 seconds and a `v1` that is the hex HMAC-SHA256 of `t.raw body` under a live signing secret, compared in constant time; `v0` and the debug entries are ignored. Stripe signs the whole body, so every field of a verified event is trusted. The same 401 answers an invalid signature and an unknown, disabled or non-Stripe key.
- **Mapping.** Test mode (`livemode: false`) posts nothing. A captured, paid and succeeded charge is one sale of `amount_captured`; a succeeded refund adjusts its own `charge`; a dispute is held (`dispute_held`) and only a lost one posts, as a chargeback of its charge (`won`, `warning_closed` and `prevented` are `dispute_closed`). Other events are `unsupported_event`. ISO zero- and two-decimal currencies are taken; ISK, UGX and three-decimal currencies are refused. Delivery IDs come from the object's posted state, so a repeated event, Stripe's rare second event for one change and a read-back store nothing new. Intake `stripe`, source account `stripe`.
- **Read-back.** `POST .../payment-sources/{id}/reconcile` with `days` (1 to 30) reads `GET /v1/charges`, `/v1/refunds` and `/v1/disputes` created in that window with the restricted key, 100 a page and at most 10 pages each (`truncated` beyond), and maps every object as its event; a test key's objects are test mode. The answer's `reasons` names why each object that was not counted was left out: one entry per outcome and closed code, with its count, never an ID or an amount ([contract](../../specs/021-growth-backlog/contract-021-a6-readback-reasons.md), D-136). Once per source every 10 minutes; a refused key answers 409 `read_key_rejected`, a throttle or outage 503. Audited as `payment_source.reconciled`.
- **No lock while the provider answers** (D-145, as D-144 for Paymob lookups). The read-back route of Stripe and Whop sources takes no request transaction. A first transaction authenticates the session and runs the refusals and the rate limit, then commits; the provider is read holding no lock. A second transaction authenticates the session again and, under the agency lock, requires the same actor and membership with the Owner or Admin role, the active client and source, and the same read key and binding, before the recording under the client's revenue lock. A change made meanwhile discards the answer: 403 for a lost permission or an archived client, 409 `source_inactive` for a disabled source, 409 `source_changed` otherwise; nothing is recorded or audited. The read counts against the source's limit when it starts, so a discarded or failed read is repeated after 10 minutes.
- **Before live use.** The owner's check runs in a Stripe sandbox with test keys only (D-120 (4); [guide](live-checks/stripe.md)); live keys, real payments, the native migration and deployment stay gated.

## Whop sources (specification 021-A6.2, D-122 GP-04 and WA-8)
- **Source.** `POST .../payment-sources/whop` takes a name, the receiving business (`biz_...`), the environment (`live` or `sandbox`; the card starts in `sandbox`), an API key with `payment:basic:read` and, optionally, the webhook's `ws_` secret. The business and the environment are stored in `account_ref` and `environment` and never change; every other source has neither. Both secrets are sealed by purpose (`signing`, `read`) and never returned. `PUT .../whop-keys` replaces either: the previous webhook secret stays valid 24 hours, the previous API key retires at once. GP-04's overlap confirmation applies in both orders.
- **Secret first (D-135).** A source added without its secret starts `disabled`, so that its callback address can be registered in Whop first. Turning it on answers 409 `webhook_secret_required` until `PUT .../whop-keys` has saved a secret; the card then says to choose Replace keys, paste the secret and choose Turn on.
- **Version (D-135).** Every read sends `Api-Version-Date: 2026-12-04-1`, a version listed in Whop's changelog whose payment, refund, dispute and list shapes are the ones mapped here. The webhook is created through Whop's API (`POST /api/v1/webhooks` with `api_version_date` `2026-12-04-1`, a key with `developer:manage_webhook`), because Whop keeps an unpinned webhook on its initial payload shape. The setup steps give the address and the version in English and Arabic.
- **Callback.** `POST /payments/whop/callback/{public_key}` (up to 256 KiB) needs the Standard Webhooks headers: `webhook-id`, `webhook-timestamp` within 300 seconds, and `webhook-signature` with a `v1,<base64>` entry. The entry is the HMAC-SHA256 of `webhook-id.webhook-timestamp.raw body` under a live `ws_` secret, whose text is the key. It is compared in constant time, and several space-separated entries are accepted. The same 401 answers an invalid signature and an unknown, disabled or non-Whop key.
- **Mapping.**
  - Every event of a `sandbox` source is test mode, and nothing calls Whop's production API for it.
  - The envelope's `api_version_date` must be `2026-12-04-1`; another version, or none, is `unsupported_event`.
  - The envelope's `account_id` and a payment's own `account_id` must be the source's business; otherwise the outcome is `account_mismatch`.
  - `payment.succeeded` with status `paid` is one sale of `total`, converted exactly from its decimal string. `decimals` must equal the currency's exponent, and only ISO zero- and two-decimal currencies are taken. Other payment events and states post nothing.
  - A succeeded refund adjusts its own `payment_id`.
  - A dispute is held. Only a lost one posts, as a chargeback of its amount (a number in whole units, read exactly) against `payment.id`.
  - Membership events and every other type are `unsupported_event`.
  - Delivery IDs come from the object's posted state, so a retry, a second event for one change and a read-back store nothing new. Intake `whop`, source account `whop`.
- **Live confirmation (D-135).** Before a live event posts, the source's API key reads the payment from `api.whop.com` (`GET /payments/{id}`, at most 4 seconds, inside Whop's 5-second delivery budget). A `payment.succeeded` is read through: its sale is mapped from Whop's copy, as the read-back maps it, so both store one delivery. A refund or a lost dispute needs its parent payment. A 404 or another business's copy is `account_mismatch` and posts nothing, as a final answer, so that a stray event cannot get the merchant's webhook disabled by retries. A refused key (`read_key_rejected`) or an outage (`provider_unavailable`) answers 503 and stores nothing, so Whop delivers the event again and the retry posts once. This costs one provider read per live delivery that would post; events that post nothing are not checked. No transaction is open while Whop answers (D-145): the event is verified in one transaction and recorded in another, which reads the source again. A source turned off meanwhile answers 401, as its next delivery will, and an API key replaced meanwhile answers 503 `source_changed`, so Whop's next delivery is confirmed with the new key.
- **Read-back.** The same `POST .../payment-sources/{id}/reconcile` reads `GET /payments` created in the last 1 to 30 days with the API key, on `api.whop.com` or `sandbox-api.whop.com` by the source's environment. It reads 100 a page, at most 10 pages, and `truncated` is set beyond that. A page without `page_info`, a missing, empty or oversized cursor, or a cursor already seen also ends the read as `truncated`, never as complete. Each payment is mapped as `payment.succeeded`, and `payments` in the answer counts them; `reasons` names why the others were not counted, as for Stripe (a payment of another business is `account_mismatch`). Once per source every 10 minutes; a refused key answers 409 `read_key_rejected`, a throttle or outage 503. Refunds and disputes come from the webhook only.
- **Before live use.** The owner's check uses Whop's sandbox only (D-120 (4); [guide](live-checks/whop.md)). A live source of a real business, real payments, the native migration and deployment stay gated. A refund that fails after it succeeded is the open decision O-2 of the Stripe merge review.

## Kashier sources (specification 021-A6.3, D-122 GP-04 and WA-9, D-136)
The facts, the gate and the experiment that would open it are in the [fact sheet](../../specs/021-growth-backlog/fact-sheet-021-a6-3-kashier.md). **No Kashier amount posts in this unit.** Kashier's documentation does not state the unit of a webhook's `amount`, and D-136 (4) forbids guessing it.
- **Source.** `POST .../payment-sources/kashier` takes a name, the merchant ID (`MID-` and hyphen-separated groups of letters or digits, at most 64 characters), the mode (`test` or `live`; the card starts in `test`) and the mode's Payment API Key (8 to 256 printable characters). The merchant ID and the mode are stored in `account_ref` and `environment` and never change. Kashier's events carry neither, so both are declared by the Owner or Admin, not verified, and the card says so. The key is sealed with the purpose `signing` and never returned. `PUT .../kashier-key` replaces it; the previous key stays valid 24 hours. The Secret Key is not collected: nothing in this unit reads Kashier. A Kashier source has the region `egypt` and no live integration IDs. GP-04's overlap confirmation applies in both orders.
- **Callback.** `POST /payments/kashier/callback/{public_key}` (up to 64 KiB) needs `x-kashier-signature`: the hex HMAC-SHA256, under a live Payment API Key of the source, of the keys of `data.signatureKeys`, once each and sorted, written as `key=value` pairs joined with `&`. Each value is a JSON string as it is or a JSON number exactly as the body writes it, encoded under RFC 3986. The digest is compared without regard to case and in constant time; the documentation's printed example is a known answer of the tests. A boolean, null, object or array among the signed values, a malformed `signatureKeys`, a malformed body, an invalid signature and an unknown, disabled or non-Kashier key all get the same 401, and nothing is stored.
- **Answers.** Kashier asks for no body, and treats 200 and 409 as acknowledged. Every verified delivery is answered 200 with an empty body and leaves one diagnostic row keyed by a digest of the received signature. Nothing is marked processed, so a repeat is answered 200 again and is never a duplicate.
- **Mapping.** It reads signed fields only; the operation (`event`) is outside `data` and unsigned, so it decides nothing. In order:
  - every event of a `test` source is test mode;
  - a missing signed `transactionId`, `status`, `kashierOrderId`, `amount` or `currency` is `unmapped` with the reason `unsigned_field`;
  - `PENDING` is `not_posted` (`pending`), `FAILURE` is `not_posted` (`failed`) and any other status is `unmapped` (`unsupported_state`);
  - a `SUCCESS` with a currency that is not an ISO zero- or two-decimal code is `unsupported_currency`, and one whose amount is not a positive decimal of at most 18 digits and 6 decimals is `invalid_amount`;
  - every other `SUCCESS` is held by the gate: `not_posted` with the reason `amount_unit_unconfirmed`.
- **The gate.** No outcome posts and no code path posts a Kashier amount; the revenue evidence intake `kashier` does not exist yet. The gate opens only through a reviewed code change and a recorded owner decision on the fact sheet's experiment (section 3), never through a setting. Diagnostic rows hold no amount and are deleted after 30 days, so **a payment received while the gate is closed may never be counted**: it can be counted later only if Kashier delivers it again.
- **No read-back.** The card offers no read, and `POST .../payment-sources/{id}/reconcile` refuses a Kashier source with 409 `provider_mismatch`.
- **Before live use.** The owner's check is the test-mode experiment of the [guide](live-checks/kashier.md); it gives Connect nothing and needs no public callback. A live source, real payments, a callback reachable from Kashier (Kashier sends only to a public HTTPS address; Spec 020), the native migration and deployment stay gated.

## Paymob lookups (specification 021-A6.4, D-138 (3), D-143)
The facts and the contract are in the [fact sheet](../../specs/021-growth-backlog/fact-sheet-021-a6-4-paymob-reads.md).
- **Read key.** `PUT .../payment-sources/{id}/paymob-read-key` with `api_key` (the merchant's API key, 16 to 2,048 printable characters), for Owners and Admins of a Paymob source; another provider answers 409 `provider_mismatch`. The key is sealed with the purpose `read` and the context kind `paymob_read_key`, apart from the HMAC secret, so it can never verify a callback; a replaced key retires at once. It is never returned or logged. Every source response carries `read_key_saved`.
- **Lookup.** `POST .../payment-sources/{id}/paymob-lookup` with exactly one of `transaction_id` or `order_id` (1 to 19 digits, no leading zero). Before any lock, it requests a token with the read key (`POST /api/auth/tokens`), then reads the transaction (`GET /api/acceptance/transactions/{id}`), or asks the order inquiry (`POST /api/ecommerce/orders/transaction_inquiry`) for the order's last transaction and reads that one by ID; the inquiry's own answer lacks the D-070 fields and is never mapped. A new token per lookup, never stored or logged.
- **No lock while Paymob answers** (D-144). The route takes no request transaction. A first transaction authenticates the session and runs the refusals and the rate limit, then commits; Paymob is read holding no lock. A second transaction authenticates the session again and, under the agency lock, requires the same actor and membership with the Owner or Admin role, the active client and source, and the same read key version, region and live integration IDs, before the recording below. A change made meanwhile discards the answer: 403 for a lost permission or an archived client, 409 `source_inactive` for a disabled source, 409 `source_changed` otherwise; nothing is recorded or audited.
- **Recording.** The answer must name the requested transaction and order, or the result is `unmapped` with the reason `account_mismatch` and nothing is stored. Otherwise it is minimized, mapped and recorded exactly as a verified callback (one shared step with the parent-order check of D-070), so a callback and a lookup of the same state count once, in either order. A read that disagrees with a stored callback is counted once and listed for review (`conflicting_evidence`). Lookups write no callback diagnostic and are audited as `payment_source.reconciled`.
- **Answers.** `found`, `kind`, `outcome`, `reason` and `deferred`, never an ID or an amount. A 404 from Paymob is `found: false`; a refused token or read answers 409 `read_key_rejected`; any other failure answers 503 `provider_unavailable` with nothing stored, so the lookup can be retried. Refusals before any call: 409 `source_inactive`, 503 `payments_unavailable` (the setting off or the rules `paymob.accept`, `payments.processor_records` or `paymob.reads` not current), 409 `read_key_required`, and 429 beyond 10 lookups per source every 10 minutes. After Paymob's answer: 403, 409 `source_inactive` or 409 `source_changed` when the permission or the source changed meanwhile (D-144).
- **Before live use.** The owner's check runs in Paymob's test mode ([guide](live-checks/paymob-reads.md)); test-mode transactions never post. Live payments stay gated with production (020).
