# Spec 021-B1.1: Shopify and the shared commerce contract, entry review

Prepared: 2026-11-29, Africa/Cairo, under D-117 on `codex/spec-021b1-shopify`. Status: **approved under D-118 with four amendments** (below). The sections that follow were the proposal; where an amendment changes one, the amendment governs and the section says so. This document authorizes no Shopify account or app, live call, real store data, native `tracking_sys` migration or spending.

## Owner decision (D-118, 2026-11-29)

GP-04 and SH-1 to SH-9 are approved as recommended, with these amendments:

| Amendment | Effect on this design |
|---|---|
| A1, reverse overlap (GP-04) | Giving a gateway store authority while the client has an active payment source (such as Paymob), and adding a payment source to a client whose store has gateways with store authority, both answer `409 overlap_confirmation_required` until the request carries `"confirm_no_overlap": true`. The interface shows a warning that asks the Owner or Admin to confirm that the same payments do not also reach that source. Reactivating a disabled payment source is treated as adding one, because it starts posting again. The confirmation is audited. Both orders are tested (sections 5.4 and 8.1). |
| A2, store history (SH-3) | `read_all_orders` is requested only while `TRACKING_SHOPIFY_ALL_ORDERS_APPROVED` is true, the operator's statement that Shopify approved the scope. Otherwise the adapter requests `read_orders` alone and accepts that grant. A connection whose grant lacks `read_all_orders` is limited: its store card, its commerce summary, its coverage and the revenue coverage state that history is limited to 60 days and that later refunds or captures may be missing, and a backfill answers `409 history_limited`. The smoke check therefore never waits for Shopify's approval (sections 4.1, 6.1 and 8.3). |
| A3, cash on delivery (SH-5) | As recommended for B1.1: manual gateways post as declared revenue. How cash on delivery becomes verified for Egyptian stores (an audited per-store attestation or a courier source confirming collection) is the open decision **Q-015**, settled before any real store connects. |
| A4, disconnect wording (SH-7) | A store's disconnect confirmation states that disconnecting erases the store's sales and refunds from Connect and recalculates attribution (section 9). |

Base: the reviewed A1 head `81376cc`, because A1 is not merged (its pull request is open under D-117). Merged main is `59b338c`. Provider facts: [fact sheet](fact-sheet-021-b1-1-shopify.md), read on 2026-11-29. Slice requirements: [021-B](slices/021-b-commerce-advertising.md#b1-shopify-and-woocommerce--g08). Shared rules: [design](design.md), [GP-04](decision-packet.md), [verification matrix](verification-matrix.md).

## 1. Outcome

If the recommendations are approved, an Owner or Admin connects a client's Shopify store from Connections: they enter the store's `.myshopify.com` address, approve on Shopify's own page and return to a connected store whose first read has started. Connect reads the store's orders (60 days at connect, older history on request), turns successful payments and refunds into ledger evidence and keeps them current through Shopify's notifications and a scheduled read. The existing revenue reports then show the store's verified sales, refunds and net per currency. Payments that another connected source already records, such as a Paymob source of the same client, are never posted twice. Uninstalling the app or disconnecting the store stops new work and erases the store's data (SH-7).

Not in B1.1: journey association of store orders (SH-8), product reports (SH-4), WooCommerce (B1.2), Salla and Zid (B2), disputes and chargebacks, gift card and store credit accounting, Shopify's own attribution fields (`customerJourneySummary`), the Shopify app and every live call, native migration and deployment.

## 2. Base inspected

- `origin/main` `59b338c`; `codex/spec-021a1-connection-recovery` `81376cc`, seven commits ahead of main and mergeable without conflict.
- Migrations end at `0034_saas_billing`. On 2026-11-29 no fetched branch (`origin/*`) or local branch holds or mentions a `0035` migration, so this proposal allocates **`0035_shopify_commerce`**. The number is checked again before implementation, and renumbered before the pull request if another branch reaches main first. No merged migration is edited.
- Inspected: `backend/app/connectors/contracts.py`, `backend/app/services/connectors.py` (connect, callback, install, refresh, teardown), `backend/app/services/connector_webhooks.py`, `backend/app/api/connectors.py`, `backend/app/api/middleware.py`, `backend/app/models/connectors.py`, `backend/app/models/revenue.py`, `backend/app/services/payments.py` (the Paymob intake), `backend/app/ledger/calculation.py`, `backend/app/services/ledger_store.py`, `backend/app/ledger_backfill.py`, `backend/app/services/attribution_store.py`, `backend/app/services/attribution_scrub.py`, `backend/app/reporting/revenue.py`, `backend/app/privacy/providers.py`, `backend/app/data_policy.py`, `frontend/src/features/connections/providers.ts`, and the guides [connectors](../../docs/engineering/connectors.md), [advertising](../../docs/engineering/advertising.md), [payments](../../docs/engineering/payments.md), [integrations](../../docs/engineering/integrations.md) and [identity and ledger](../../docs/engineering/identity-and-ledger.md).

What already exists and is reused unchanged:

| Need | Existing implementation |
|---|---|
| Connect, single-use state, session-bound browser binding, server-side exchange, refused-grant disposal | 009-A runtime |
| A connect that names its account, described after the exchange | 014 named accounts (`account`, `describe_account`) |
| Refresh that stores a rotated refresh token and destroys the previous one | `_store_refreshed` |
| Store-wide grants that a reconnect replaces without revocation | 011-A revocation scope `account` |
| Paged windows, opaque cursors, fenced pages, coverage, freshness, budgets and deferrals | 009-B/C |
| Signed provider webhooks that only queue reads, deduplicated by a digest | 009-D |
| Teardown that revokes, destroys and purges, and the agency closure that uses it | 009-A, 017-B |
| Append-only evidence with exact-redelivery handling under the client revenue lock | 015-A (`append_evidence`, `lock_revenue`) |
| Persisted ledger, generations and the operator rebuild | 007-B (`ledger_backfill`) |
| Attribution that follows the ledger generation | 008-B |
| Verified and declared revenue reports per currency | 016-A |
| The plan's connection limit (a store counts as one connection) | 017-A |

## 3. One runtime, one ledger (SH-1)

```mermaid
flowchart LR
  C[Connect dialog: store address] --> A[009 authorization: shop URL, state, binding]
  A --> S[Shopify approval page]
  S --> K[Callback: signed query, store binding check, exchange, describe]
  K --> R[Store connection: sealed rotating tokens]
  W[Signed Shopify notification] --> Q[Queue a read of the store]
  R --> Q
  Q --> G[GraphQL Admin API 2026-10: orders and transactions]
  G --> M[Mapping and payment gateway authority]
  M --> E[revenue_evidence, intake shopify]
  M --> F[commerce_transactions: minimal facts and outcomes]
  E --> L[Existing ledger, attribution and reports]
```

Shopify becomes two providers of the 009 runtime: `shopify` (the live adapter, off by default) and `synthetic_shopify` (the development twin, from the existing synthetic state setting with the suffix `-shopify`). Every Shopify-specific behavior is declared in the adapter's `Capability`, so the [hybrid connect engine](https://github.com/nebo23/tracking_sys/blob/claude/modest-hypatia-ewl0rf/specs/021-growth-backlog/hybrid-connect-engine.md) proposal can later list Shopify from a manifest (section 10). New runtime extensions, each off for every existing provider:

| Capability field | Meaning |
|---|---|
| `named_account = "shop"` | The connect names the store; its authorization and exchange URLs are built from that validated name. |
| `callback_signature = True` | The callback's query is verified by the adapter (HMAC, store name) before the code is exchanged. |
| `exclusive_account = True` | A store can be live in only one connection of the whole platform; the check runs before the exchange (section 4.1). |
| `storage = "commerce"` | Pages are stored as commerce facts and ledger evidence, never in `connector_records`, whose read route needs only `client:read`. |
| `revocation_scope = "account"` (existing value) | The installation is store-wide: a reconnect revokes nothing, a disconnect uninstalls the app. |

Webhooks only trigger reads. The state is always read from the Admin API under the connection's own token, fence and limits, so duplicate, missing and unordered notifications cannot change the result (fact sheet section 4).

## 4. Connection lifecycle

### 4.1 Connect

1. `POST /agencies/{a}/clients/{c}/connections` with `{"provider": "shopify", "account": "example-store.myshopify.com"}`. The name is lowercased and must match Shopify's documented pattern, anchored, at most 128 characters; otherwise `422 invalid_account`. The plan's connection limit applies (017-A). The answer reveals nothing about other tenants: a store already connected elsewhere is refused only after the merchant has approved on Shopify (step 3).
2. The adapter builds `https://<store>/admin/oauth/authorize` with the client ID, the scopes of SH-3, the registered callback and the state; never `grant_options[]=per-user`.
3. On `GET /connectors/oauth/callback`, after the existing state and browser-binding checks, the adapter verifies the query HMAC (sorted parameters without `hmac`, HMAC-SHA256 with the client secret, hexadecimal, constant time) and that `shop` equals the store named at step 1. Then, holding a per-store advisory lock, the runtime refuses with `account_already_connected` when any connection that is not `disconnected` holds the store, other than the connection being reconnected. **No code is exchanged in that case**, because an exchange would retire the existing connection's tokens.
4. Still under the lock, the code is exchanged with `expiring=1`. The required scope is `read_orders`, with `read_all_orders` as well while the approval setting is on (A2); a grant without the required scopes is refused (`scopes_missing`) and disposed of. The adapter reads `shop { id myshopifyDomain name currencyCode ianaTimezone plan { partnerDevelopment } }`; a store that cannot be read ends the connect with `account_unavailable`.
5. The connection is installed as today, with the store domain as its account reference, the store name as its label, `development` as its account kind for a development store and the store's time zone as its day zone. A partial unique index on `(provider, external_account_id)` for live commerce connections backs the check of step 3 against races. The first read is queued.

### 4.2 Tokens

The access token lasts one hour and the refresh token 90 days, rotating at every refresh. A run refreshes when the access token expires within 5 minutes and stores both new tokens (existing behavior). A refused refresh makes the connection `reconnect_required` (`credential_expired`), keeping its data; a rejected client (the client secret changed in the Dev Dashboard) fails runs with `client_rejected` and keeps connections active, as for YouTube (R011-14). A connection left unsynchronized for 90 days needs a reconnect.

### 4.3 Reconnect

A reconnect must return the same store (`account_mismatch` otherwise). The previous tokens are not revoked (`not_required`): Shopify retires them when the new code is exchanged.

### 4.4 Disconnect, uninstall and closure

| Trigger | Effect |
|---|---|
| Owner or Admin disconnect in Connect | Teardown refreshes once to obtain a valid token and calls `appUninstall`; a refused refresh means the grant is already unusable and counts as revoked. Then the store's data is erased (SH-7). |
| `app/uninstalled` notification | Every live connection of the store starts disconnecting with the reason `deauthorized`; the teardown finds the tokens unusable and erases the data. |
| `shop/redact` notification | Backstop: a connection of the store that is still live starts disconnecting with `deletion_requested`; otherwise the request is recorded as already satisfied. |
| Agency closure (017-B) | The existing `agency_closed` disconnect, with the same teardown and erasure. |

### 4.5 Store answers

| Shopify answer | Runtime outcome |
|---|---|
| `401` | One refresh, then `reconnect_required` |
| `402` (store frozen), `423` (store locked) | Retryable with the closed code `store_unavailable`: the run is deferred and, after the existing five deferrals, fails; the connection stays active and the next scheduled read tries again |
| `403` (store marked fraudulent, or a request outside the IP allowlist) | `failed` with `forbidden`; the connection stays active |
| `200` with `THROTTLED` | Deferred until the cost bucket has refilled, computed from `throttleStatus` |
| `200` with `ACCESS_DENIED` | `failed` with `forbidden` (a missing scope) |
| `5xx`, network errors | Retryable with the existing backoff |

## 5. Normalized facts and money mapping

### 5.1 Fields read and kept (SH-4)

| Object | Fields read | Kept |
|---|---|---|
| Order | `id`, `updatedAt`, `test` | The order ID on each transaction fact; nothing else |
| Transaction | `id`, `kind`, `status`, `test`, `gateway`, `manualPaymentGateway`, `processedAt`, `createdAt`, `amountSet.presentmentMoney`, `parentTransaction.id` | All of these, as one row per transaction (section 8.2) |
| Shop | `id`, `myshopifyDomain`, `name`, `currencyCode`, `ianaTimezone`, `plan.partnerDevelopment` | On the connection: domain, name, day zone, account kind |

Never requested: customer, email, phone, name, billing or shipping address, note, custom attributes, line items, products, discounts, `receiptJson`, `paymentDetails`, `authorizationCode`, `paymentId` and `customerJourneySummary`. Level 2 protected fields are never requested, so they cannot be returned.

### 5.2 Mapping (GP-04)

Rows apply in order: the first that matches decides.

| Shopify transaction | Condition | Evidence appended | Fact outcome |
|---|---|---|---|
| Any, when the order or the transaction is a test | — | None | `test_mode` |
| `SALE` or `CAPTURE`, `SUCCESS` | Gateway `gift_card` | None: the money was collected when the card was sold | `stored_value` |
| `SALE` or `CAPTURE`, `SUCCESS` | Gateway authority `unassigned` | None until an Owner or Admin chooses | `held_authority` |
| `SALE` or `CAPTURE`, `SUCCESS` | Gateway authority `other_source` | None: another connected source records it | `covered_elsewhere` |
| `SALE` or `CAPTURE`, `SUCCESS` | Gateway authority `store`, `manualPaymentGateway` true (COD, bank transfer, mark as paid) | Sale, `manual_declaration` (SH-5) | `declared` |
| `SALE` or `CAPTURE`, `SUCCESS` | Gateway authority `store`, a processing gateway | Sale, `confirmed_capture`; operation = transaction ID | `posted` |
| `REFUND`, `SUCCESS` | Its parent is a stored sale or capture | Refund of the parent, in the parent's class and authority | As the parent |
| `REFUND`, `SUCCESS` | Its parent is an authorization or unknown | None; shown as an exception, never guessed | `parent_unresolved` |
| `VOID`, `SUCCESS` | Its parent is an authorization | None: no money moved | `not_money` |
| `VOID`, `SUCCESS` | Its parent is a stored sale or capture | Refund of the parent, reason `void` | As the parent |
| `CHANGE`, `SUCCESS` | Cash change returned | Refund of the parent, reason `change` | As the parent |
| `AUTHORIZATION`, `EMV_AUTHORIZATION`, `SUGGESTED_REFUND` | — | None | `not_money` |
| Status `PENDING`, `AWAITING_RESPONSE`, `UNKNOWN` | — | None; read again later | `pending` |
| Status `FAILURE`, `ERROR` | — | None | `failed` |
| An amount with more decimals than its currency, or a currency outside the allow-list | — | None | `invalid_amount`, `unsupported_currency` |
| Any other kind or status | — | None | `unsupported` |

Order status, fulfillment, cancellation and refund objects never post money. Partial captures and several payments of one order post one sale each. The gateway value `gift_card` is not stated in the pages read on 2026-11-29; the owner smoke check confirms it, and the Payments panel warns against assigning a gift card or store credit gateway to the store. A refund's parent comes from Shopify's signed answer, not from the merchant; whether Shopify names the capture or the authorization as a refund's parent is confirmed by the owner smoke check, and until then a refund of an authorization stays visibly unresolved.

### 5.3 Evidence fields

| Field | Value |
|---|---|
| `source_account_id` | `shopify:<numeric shop ID>`, so operations of different stores never meet |
| `operation_id`, `delivery_id` | The transaction ID (`gid://shopify/OrderTransaction/...`); a re-read of the same transaction is an exact redelivery and is stored once |
| `parent_operation_id` | The parent transaction ID, for adjustments |
| `effective_at` | `processedAt`, or `createdAt` when it is absent |
| `source_reference` | The order ID |
| `reason` | `void` or `change` where the mapping says so |
| `intake`, `intake_id` | `shopify` and the connection ID (new intake value) |

### 5.4 Payment gateway authority (GP-04)

Each gateway name that a store's transactions carry gets one row per connection with an authority:

- `unassigned` when first seen: its transactions are kept as facts with the outcome `held_authority` and post nothing.
- `store`: an Owner or Admin states that Shopify records these payments. The next read of the store first posts the held facts of that gateway, from the stored facts and in their processed order, then reads new pages.
- `other_source`: an Owner or Admin states that another connected source records them, optionally naming the client's payment source (for example its Paymob source). Shopify then posts nothing for that gateway.

Store authority while the client has an active payment source, and a payment source added while a store has store-authority gateways, both need the overlap confirmation of amendment A1. Once a gateway has posted evidence its authority can no longer change (`409 authority_locked`): already appended evidence cannot be withdrawn, and the remedy is a disconnect (which erases under SH-7) and a new connect. No Shopify transaction is matched to a Paymob callback by amount, time, email or order number. Shopify documents no field in which a payment app such as Paymob records its own reference, and Paymob's documentation could not be read (fact sheet section 5), so an automatic match is a later option once the owner smoke check shows a stable reference.

### 5.5 Currency (SH-6)

The evidence amount is the presentment amount: the currency the customer paid, which Shopify also uses for every refund of that payment. The shop currency is not stored. Reports keep each currency apart, as they already do; nothing is converted.

### 5.6 Unsupported in B1.1, reported rather than dropped

Disputes and chargebacks (a Shopify Payments object with its own scope), gift card redemption and store credit (stored value), payouts and fees, Shopify's provider-reported attribution, order edits other than their new transactions, and any transaction kind or status outside the lists above. Each such transaction keeps a fact with its outcome, so the store's summary shows what was not counted and why.

## 6. Synchronization and notifications

### 6.1 Stream `orders`

- Windows over `updatedAt`, read one UTC day at a time with `sortKey: UPDATED_AT`, so no query reaches Shopify's 25,000-object pagination cap. The opaque cursor carries the day and Shopify's end cursor (`<day>:<cursor>`); any other cursor is refused as `invalid_cursor`. A day whose read still reaches the cap is split into hours, and an hour that reaches it fails the run as `permanent` with `window_too_large`, never silently.
- At connect: the last 60 days. Incremental reads start one day before `complete_through` and run every 6 hours as well as after each notification, so a notification that coalesces with a running read waits at most 6 hours. Backfill: up to 730 days (SH-3), the existing connector history limit, for a connection whose grant includes `read_all_orders`; a limited connection refuses every backfill with `409 history_limited` and reports a 60-day history limit (A2).
- A page asks for 10 orders with up to 20 transactions each (about 811 cost points of Shopify's 1,000 per query); an order that returns 20 is read again alone with up to 200; an order with 200 or more keeps a `transactions_truncated` outcome and posts nothing.
- Each page's facts, its evidence and the checkpoint cursor commit together under the run's fence (the 009-B rule), so a failed or superseded page never advances coverage and a repeated page stores nothing twice.

### 6.2 Cost and fairness

Shopify limits each app and store separately, so there is no provider-wide daily quota. The adapter paces itself from `throttleStatus` and defers on `THROTTLED`. A `shopify_admin` bucket counts pages: each connection may use 2,000 pages per UTC day (about 20,000 orders), and the nominal provider-wide cap of 1,000,000 pages only satisfies the runtime's bucket model. These are development values, not commercial budgets (Q-004); the fixture load case measures them (T18).

### 6.3 Notifications

The owner's Shopify app declares, in its configuration with `api_version = "2026-10"`, the topics `orders/create`, `orders/updated`, `order_transactions/create` and `refunds/create` with identifier-only payloads (`include_fields`), `app/uninstalled`, and the compliance topics `customers/data_request`, `customers/redact` and `shop/redact`, all on `POST /connectors/webhooks/shopify`.

| Delivery | Answer and effect |
|---|---|
| Valid HMAC over the raw body, an order, transaction or refund topic | `200 accepted`; one coalesced `orders` read for each active connection of the store named by `X-Shopify-Shop-Domain` |
| Same `X-Shopify-Webhook-Id` again | `200 duplicate`; nothing |
| `app/uninstalled`, compliance topics | `200 accepted`; section 4.4 and section 7 |
| Valid HMAC, another topic | `200 accepted`; nothing |
| Missing or invalid signature, or a missing Shopify header | `401 signature_invalid`; nothing is stored |
| Body above 256 KiB | `413 request_too_large` |

The answer is the same whether or not any connection matched. Bodies are never stored; `connector_webhook_deliveries` keeps the provider, a digest of the webhook ID, the receipt time and the count notified, for 7 days. The customer ID, email and phone that Shopify includes in the compliance payloads are not used, stored or logged; only the store and the order IDs are read.

## 7. Privacy, retention and erasure (SH-7)

| Data | Kept | Removed |
|---|---|---|
| Transaction facts (`commerce_transactions`) | While the store is connected, at most 395 days after their last read (development value, Q-012) | At disconnect, uninstall, closure or `shop/redact`; by the lifecycle runner after 395 days |
| Gateway authorities (`commerce_gateways`) | While the store is connected | At disconnect |
| Posted evidence (`revenue_evidence`, intake `shopify`) | While the store is connected (SH-7 recommendation) | At disconnect, uninstall, closure or `shop/redact`, with a rebuild of the client's ledger |
| Compliance request receipts (`commerce_privacy_requests`) | 395 days after receipt; a data request's order list only until the operator completes it | Lifecycle runner |
| Checkpoints, tokens, webhook digests | Existing rules | Existing rules |

- **Store erasure.** The teardown calls a database function, owned by the migration role and executable by the worker, that refuses any connection that is not a commerce connection in `disconnecting`. It deletes the store's facts, gateway rows and evidence, every ledger row that references that evidence in any generation and the reconciliation actions whose issue names it, and marks the client's projection for rebuild. Reconciliation actions on other sources' issues stay. The worker then rebuilds the client's ledger from the remaining evidence in bounded, resumable batches (the operator backfill's routine, run as a worker step); revenue reads answer the existing `503 ledger_projection_unavailable` until the new generation is published, and persisted attribution follows that generation as it does after an operator backfill. Open Meta conversion deliveries of the erased sales are cancelled (`sale_reversed`), and the client's retained revenue exports are revoked. The 017-B agency purge function is extended to the new tables.
- **`customers/redact`.** Connect holds no Shopify customer identifier. For the listed orders it removes every 007-C sale association and the attribution pointers to a person (the existing F1 scrub). The facts and evidence of those orders carry no customer field and stay; deleting them as well would need a ledger rebuild for every customer request, which this proposal does not recommend.
- **`customers/data_request`.** A receipt keeps the store, the request time and the listed order IDs. The platform operator answers the store owner within 30 days with the facts Connect holds for those orders, using `python -m app.commerce_requests list|show|complete`; completion clears the order list.

## 8. API, schema and settings

### 8.1 API (contract changes, all additive)

| Change | Who |
|---|---|
| `ConnectInput.provider` adds `shopify` and `synthetic_shopify`; `account` also accepts a `.myshopify.com` name (at most 128 characters) | Owner or Admin session (existing) |
| `GET /connectors/oauth/callback` accepts Shopify's additional query parameters (`shop`, `hmac`, `host`, `timestamp`) and passes them to the adapter | Public, state and binding protected (existing) |
| `GET /agencies/{a}/clients/{c}/connections/{id}/commerce`: the store's summary: last read, counts per fact outcome, held and posted amounts per currency, and each gateway with its authority, manual flag and counts | `finance:read` |
| `PUT /agencies/{a}/clients/{c}/connections/{id}/commerce/gateways`: `{"gateway", "authority": "store" \| "other_source", "payment_source_id"?, "confirm_no_overlap"?}`; audited `commerce_gateway.updated`; `409 authority_locked` once posted; `409 overlap_confirmation_required` for store authority while the client has an active payment source, until confirmed (A1) | Owner or Admin session |
| `POST .../payment-sources` and `PATCH .../payment-sources/{id}` (reactivation) accept `"confirm_no_overlap"`; `409 overlap_confirmation_required` while a store of the client has gateways with store authority, until confirmed (A1) | Owner or Admin session (existing) |
| `POST /connectors/webhooks/shopify` (existing route) with a 256 KiB body limit | Public, HMAC verified |

The records route returns nothing for a store connection, as for advertising streams.

### 8.2 Migration `0035_shopify_commerce` (disposable PostgreSQL only)

1. Provider checks of `connector_connections`, `connector_webhook_deliveries` and `connector_deletion_requests` accept `shopify` and `synthetic_shopify` (constraint-only, as HE-03 proposes per provider).
2. A partial unique index on `connector_connections (provider, external_account_id)` where the provider is a commerce provider and the status is not `disconnected`.
3. `revenue_evidence.valid_intake` accepts `shopify`.
4. `commerce_transactions`: agency, client and connection (scoped foreign key), order ID, transaction ID, kind, status, gateway, manual and test flags, currency, exponent, amount in minor units (null when unparseable), parent transaction ID, processed time, outcome (closed list of section 5.2), the evidence row it posted (scoped foreign key, nullable) and times; unique per connection and transaction.
5. `commerce_gateways`: agency, client and connection, gateway name (1 to 64 characters), authority (`unassigned`, `store`, `other_source`), optional payment source of the same client (composite foreign key), manual flag, first seen, decided time and deciding membership; unique per connection and gateway.
6. `commerce_privacy_requests`: provider, topic, receipt time, connection scope (nullable), a digest of Shopify's request reference, the order count and order list (cleared at completion), completion time and outcome. No customer field.
7. The guarded erasure function of section 7, with `EXECUTE` for the runtime role only, and the extension of `purge_agency_batch` to the new tables.
8. Grants: the runtime role inserts, reads and updates facts and gateways, inserts and completes requests, and deletes store data only through the guarded erasure function; it never deletes evidence otherwise. The lifecycle role deletes expired facts and requests.

The data class registry (`app.data_policy`), the PostgreSQL table inventory test and the downgrade guard (refusing a downgrade while Shopify rows exist) change with it.

### 8.3 Settings

| Setting | Default | Meaning |
|---|---|---|
| `TRACKING_CONNECTOR_SHOPIFY_ENABLED` | `false` | Registers the live adapter when the client ID and secret are set and its provider rules are current; off is the kill switch |
| `TRACKING_SHOPIFY_CLIENT_ID`, `TRACKING_SHOPIFY_CLIENT_SECRET` | blank | The Connect app's credentials, in the ignored `.env` only |
| `TRACKING_SHOPIFY_ALL_ORDERS_APPROVED` | `false` | The operator's statement that Shopify approved `read_all_orders` for the app; only then is the scope requested and required (A2) |
| `TRACKING_COMMERCE_FACT_RETENTION_DAYS`, `TRACKING_COMMERCE_REQUEST_RETENTION_DAYS` | 395 | Lifecycle periods; a deployment may shorten them, not extend them |

The API version `2026-10` is fixed in the adapter (`shopify-admin-graphql-2026-10`). Two provider rules, `shopify.admin_api` and `shopify.privacy_webhooks`, record this fact sheet with a review date of **2027-09-30**, before the version's end of support on 2027-10-16, so the live adapter leaves the registry if nobody re-verifies it in time.

### 8.4 Permissions

| Operation | Boundary |
|---|---|
| Connect, reconnect, disconnect a store, request a read, set gateway authority | Owner or Admin browser session; never a service key or client viewer |
| Read the connection's status and coverage | Existing `client:read` |
| Read the commerce summary with amounts | `finance:read` |
| Notifications and compliance topics | Public, HMAC verified, no tenant input trusted from the body |
| Compliance request command | Platform operator (migration role), as `app.whatsapp_binding` |
| Store erasure | The worker's teardown only, through the guarded function |

## 9. Interface (SH-9)

In the existing Connections surfaces, with existing components, English and Arabic, both themes:

- Shopify in the connect dialog, with a "Store address" field (`your-store.myshopify.com`), its validation and a sentence on what Connect reads. The development twin is labelled as a stand-in, as A1 does.
- The store's card: name, state, last read and per-stream sync controls (A1).
- A Payments panel for readers with financial access: each gateway with its authority, manual flag and counts, held items as an exception, and for Owners and Admins the choice "Shopify records these payments" or "Another connected source records these payments", with an optional payment source, behind a confirmation that says the choice is final once payments post.
- A plain store icon until Shopify's brand rules for its mark are reviewed (third-party notices).
- A limited store (no `read_all_orders`) says on its card that history is limited to 60 days and that later refunds or captures may be missing (A2).
- The disconnect confirmation of a store says that disconnecting erases the store's sales and refunds from Connect and recalculates attribution (A4).
- Giving a gateway store authority while the client has an active payment source asks for the overlap confirmation (A1).

## 10. Compatibility with the hybrid connect engine

The proposal (HE-01 to HE-08) is not approved and is not implemented here. B1.1 stays compatible with it: Shopify is an "authorized connection" lane provider of the 009 runtime; its differences are `Capability` fields that a manifest can carry; and the places it touches (the API literal, the provider checks, `build_providers` and `LIVE_RULES`, the frontend provider list) are exactly those that H1 would replace by a catalog, one entry each. Before B1.2, B3 and B4 the owner is asked whether HE-01 to HE-08 are decided.

## 11. Decisions requested

| ID | Recommendation | Alternative and tradeoff |
|---|---|---|
| GP-04 (for B1.1) | Store transactions follow the mapping of section 5.2. Each payment gateway of a store has one financial authority, chosen by an Owner or Admin: the store (Shopify posts it) or another connected source (Shopify posts nothing). A gateway seen for the first time is held, visibly, until chosen, and the choice is final once it posts. Nothing is matched by amount, time or order number; adjustments follow their parent's authority and class. | Separate, uncombined source totals: Shopify posts every successful payment and reports never combine it with other sources. Simpler, but a store paid through Paymob shows its money twice unless the reader subtracts it, and unified revenue and ROAS are weaker. |
| SH-1 | Connect Shopify through the 009 runtime as `shopify` (live, off) and `synthetic_shopify`, with a commerce storage target that appends ledger evidence (intake `shopify`) and minimal transaction facts; notifications only trigger reads. | A 015-style store source outside the runtime, with a pasted credential and its own notification URL: duplicates OAuth, refresh and teardown, and stores do not join the same connection experience. |
| SH-2 | One Connect app with public distribution: one client ID and secret, expiring offline tokens, GraphQL Admin API 2026-10, app-configured notifications and the three compliance topics, protected customer data Level 1 only. B1.1 builds it against the synthetic twin; creating the app (the distribution choice is irreversible), Shopify's review, the listing and its fee, `read_all_orders` approval, the IP allowlist and hosting stay with the owner and later decisions. | Custom distribution, one Connect-created app per pilot store: no Shopify review and protected data always available, but one store (or one Plus organization) per app, credentials per store (sealed per connection, more schema), an install link per store and no listing. Workable for a few pilots, not for a multi-agency product. |
| SH-3 | Require `read_orders` and `read_all_orders`; a grant without both is refused. Read 60 days at connect; backfill up to 730 days on request. Refunds and captures that arrive more than 60 days after their order are still seen. | `read_orders` only: no Shopify approval, but history stops at 60 days, and a refund or capture on an order created more than 60 days earlier is invisible, so net revenue can stay overstated; coverage would state the limit. |
| SH-4 | Keep transaction-level facts only (section 5.1): no customer, address, email, phone, name, note, custom attribute, line item, product or payment detail. | Also keep product and variant references with quantities for product revenue reports: more value, more Level 1 data and retention to justify; better as a later reviewed addition. |
| SH-5 | Manual payment gateways (COD, bank transfer, mark as paid and other manual methods) post as declared revenue: visible in the reports' declared block, never in verified totals, attribution credit, ROAS or Meta conversion delivery. | An Owner or Admin attests per store, audited, that the store marks manual payments as paid only after collection; they then post as verified captures and count everywhere. More value for COD-heavy stores, but the merchant's own record becomes verified revenue. |
| SH-6 | The evidence amount is the presentment amount, the currency the customer paid and Shopify refunds in; currencies stay separate. | The shop-currency amount: one currency per store, but it is Shopify's conversion at each transaction's rate, so a full refund can differ from its sale and leave a residue or an `exceeds_outstanding` reconciliation. |
| SH-7 | Uninstall, disconnect, agency closure and `shop/redact` erase all store-derived data, including its posted evidence; the client's ledger is rebuilt without it, attribution follows the new generation, open conversion deliveries of those sales are cancelled and retained revenue exports revoked. `customers/redact` removes every person link of the listed orders. Meets Shopify's "erase data for that store"; revenue reads wait during the rebuild, whose cost grows with the client's history (the open A3 limitation). | Keep the store's posted evidence, which has no customer field, for the life of the client workspace, as Paymob evidence is kept (D14), and erase everything else: smaller, but at odds with Shopify's documented requirement unless a legal retention duty applies, so a public listing would wait for a legal review. |
| SH-8 | No journey association in B1.1: store sales are recorded and reported, and stay unattributed until A2's continuity contract (storefront tracker and an order reference) is reviewed. Existing 007-C associations still work for a sale whose operation ID a client backend names. | Read a Connect subject reference from an order attribute written by the storefront tracker and associate the sale under the existing consent checks: earlier attribution, but a new identity input before A2's review. |
| SH-9 | Build the minimal interface of section 9 in the existing Connections surfaces, verified in Chromium and Firefox. | API only in B1.1 and the interface later, for example with the H1 catalog: a smaller unit, but gateway authority can then be set only through the API. |

A single answer such as "approve GP-04 and SH-1 to SH-9 as recommended" covers the whole unit; any row may be amended on its own.

## 12. Verification plan

Cases are written against the synthetic twin and an in-memory Shopify transport (`backend/tests/shopify_admin.py`); nothing contacts Shopify.

| Area | Cases | Matrix |
|---|---|---|
| Callback | Valid HMAC; a tampered, missing or extra parameter; wrong secret; hexadecimal case; store mismatch; malformed and unanchored names; expired or reused state; another browser's binding | T03, T11 |
| Binding | A store bound to another agency's client is refused before any exchange (the transport records no exchange); two concurrent callbacks for one store: one installs, the other is refused before exchanging; reconnect with the same store, and a mismatch | T01, T03 |
| Tokens | Refresh ahead of expiry stores both rotated tokens; a refused refresh requires reconnection; a rejected client keeps the connection active | T02, T09 |
| Reads | 60 days at connect; incremental overlap; backfill bounds; day cursor and resumption; a failed or throttled page moves no coverage; truncation; the 25,000 split; throttling and budget deferrals; `402`, `403`, `423` | T05, T09 |
| Money | Every row of the mapping; partial captures; USD 100 capture and USD 20 refund give USD 80 net once; refund before its capture; duplicate and out-of-order reads; test orders; COD declared; gift cards; EGP, USD, EUR and a three-decimal currency; unparseable amounts | T05, T07, T08 |
| Overlap | A client with a Paymob source and a store whose gateway is `other_source`: the Paymob callback posts once and Shopify posts nothing; an unassigned gateway holds and later posts in order; a locked authority refuses changes | T07 |
| Notifications | Valid, tampered, wrong-secret and duplicate deliveries; unknown topic; a store of no connection gets the same answer; `app/uninstalled`; the three compliance topics; body limit | T03, T06 |
| Erasure | Disconnect uninstalls and erases facts, gateways and evidence; the ledger rebuild republishes; attribution follows; deliveries cancelled; exports revoked; a late notification or re-read after erasure resurrects nothing; the guard refuses an active connection | T06 |
| Access | Two agencies and clients: guessed IDs, `client:read` without finance, client viewers, service keys, a grant removed before a queued read | T01 |
| Scale | A synthetic store of 20,000 orders beside another tenant: bounded runs, fair turns, cost measured | T18 |
| Interface | Unit tests of the dialog, card and Payments panel; one journey in Chromium and Firefox, English and Arabic, both themes, keyboard and axe | T17 |

Checks: backend unit and integration suites through `backend/tests/README.md`; OpenAPI regeneration and `npm run api:check`; `npm run typecheck`, `lint`, `build`, `build:check`; the affected Playwright journeys; `git diff --check` and document links; mutation checks of the binding check, the HMAC checks, the authority hold and the erasure guard. Results go to `evidence-021-b1-1-shopify.md`.

## 13. Gates that stay closed

A Shopify Partner organization and Dev Dashboard app (with its irreversible distribution choice); a development store; an owner smoke check; Shopify's app review, protected customer data review and `read_all_orders` approval; the IP allowlist with fixed egress addresses and public HTTPS callback and notification URLs (020); the privacy policy, the legal texts and the retention period for store-derived data (Q-012); the App Store listing and its fee; whether Paddle billing of agencies is acceptable to the App Store review; the Paymob reference on Shopify orders; real merchant data; the native `tracking_sys` migration; merge and deployment.

## 14. Phases if approved

| Phase | Content |
|---|---|
| P0 | Record the answer; re-check main, the A1 pull request and the migration number |
| P1 | Migration `0035`, models, grants, data classes, provider rules and settings |
| P2 | Synthetic twin, live adapter and the runtime extensions of section 3 |
| P3 | Mapping, evidence intake, gateway authority and the commerce API |
| P4 | Notifications, compliance topics, uninstall and store erasure with the ledger rebuild |
| P5 | Interface (SH-9) |
| P6 | Full verification, the commerce guide and the connector guide, evidence, tracker, one pull request against main |

Each verified phase is pushed under D-051. The unit's pull request states its base (A1's `81376cc`, or merged main if A1 merges first) and is not merged without the owner.

## 15. Implementation notes (2026-11-29)

Recorded after the implementation; the approved decisions above are unchanged. The checks and their results are in the [evidence](evidence-021-b1-1-shopify.md).

- **Reads (section 6.1).** Instead of UTC-day windows with a `<day>:<cursor>` cursor, a read keeps one window and re-anchors at the last order's update time after 24,000 orders, before Shopify's 25,000-object pagination cap; the cursor is `v1|<since>|<until>|<anchor>|<count>|<cursor>`. The guarantee is the same: no query reaches the cap. A window that cannot move, because 24,000 orders share the anchor's update time, fails the run as `permanent` with `window_too_large`.
- **Audit (section 8.1).** The overlap confirmation of a gateway is audited as `commerce_gateway.no_overlap`, because `audit_events.action` holds 32 characters; a payment source's confirmation is `payment_source.overlap_confirmed`.
- **Schema (section 8.2).** `0035_shopify_commerce` also widens `connector_oauth_transactions.requested_account` from 32 to 128 characters: the browser journey showed that a store address longer than 32 characters failed the connect.
- **Posting (section 5.4).** A page counts the held facts it releases toward the 007-B inline projection bound, so a large release is projected after the page, outside the client's revenue lock (found by the T18 measurement).
- **Interface (section 9).** The icon set has no store icon, so a store is drawn with the plain tag icon.
- **Scale (section 12, T18).** Reading a 20,000-order store took 2,000 pages, the whole daily allocation, and another agency's first read waited for it in a single worker process; the 007-B projection of a store's backlog grows faster than linearly. Both are follow-ups before a large real store connects.
