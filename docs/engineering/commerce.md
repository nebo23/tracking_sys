# Stores and commerce payments (specification 021-B1.1)

Shopify is the first store connection of the growth program (D-117, D-118). A store connects through the [connector runtime](connectors.md) of specification 009 and posts the payments of its orders into the [revenue evidence store and ledger](payments.md) of specification 015, without a parallel ledger, tracker or runtime. The decisions and their reasons are in the [B1.1 entry review](../../specs/021-growth-backlog/entry-review-021-b1-1-shopify.md); the provider facts and their access dates are in the [fact sheet](../../specs/021-growth-backlog/fact-sheet-021-b1-1-shopify.md); the checks are in the [evidence](../../specs/021-growth-backlog/evidence-021-b1-1-shopify.md).

Everything in this guide runs against the synthetic store (`synthetic_shopify`) and fixtures. The live adapter (`shopify`) is off by default; a Shopify app, a live call, the owner smoke check, real store data, the native `tracking_sys` migration and deployment remain separate owner decisions.

## Providers

| Provider | Module | Purpose |
|---|---|---|
| `synthetic_shopify` | `app.connectors.synthetic_shopify` | The development stand-in. It keeps made-up stores, orders and transactions in the synthetic state file with the suffix `-shopify`, answers with the shapes of Shopify's GraphQL Admin API, signs its callback query and its webhooks with its own client secret, and contacts nobody. Its consent page lives under `https://synthetic-shopify.invalid/<store>/admin/oauth/authorize`. |
| `shopify` | `app.connectors.shopify` | The live adapter: GraphQL Admin API `2026-10`, expiring offline tokens, registered only while `TRACKING_CONNECTOR_SHOPIFY_ENABLED` is true with a client ID and secret and while the provider rules `shopify.admin_api` and `shopify.privacy_webhooks` are current (verified 2026-11-29, reviewed by 2027-09-30, before the pinned version's end of support). |

Both share `app.commerce.shopify_api`: the queries, the parsing of every answer, both HMAC checks, the read positions and the mapping of Shopify's errors to the runtime's error kinds.

## Connecting a store

An Owner or Admin connects a store by its address: `POST /agencies/{a}/clients/{c}/connections` with `{"provider": "shopify", "account": "example-store.myshopify.com"}`. The address is lowercased and must match Shopify's pattern, at most 128 characters (114 in practice); otherwise `422 invalid_account`. The plan's connection limit applies (017-A).

The runtime extensions of the [capability](../../backend/app/connectors/contracts.py) that a store declares:

- **Named store.** `named_account = "shop"`: the store's address builds the authorization, exchange, refresh and revoke calls (`store_arguments`), and a reconnect names the connection's own store.
- **Signed callback.** `callback_signature`: Shopify's return carries `code`, `hmac`, `host`, `shop`, `state` and `timestamp`. After the state and browser-binding checks, the adapter verifies the hexadecimal HMAC-SHA256 of the sorted query without `hmac` in constant time, and that `shop` equals the store named at connect. Any failure answers the fixed outcome `connection_failed`.
- **One live connection per store.** `exclusive_account`: under a PostgreSQL advisory lock for the store (namespace 9118), a store that another connection holds in any state other than `disconnected`, anywhere in Connect, is refused with `account_already_connected` before any code is exchanged, because Shopify retires the tokens of the other grant when a new code is exchanged. The partial unique index `uq_connector_connections_live_store` backs the check against races. The interface names this rule when a store is refused.
- **Limited history.** `limited_history = ("read_all_orders", 60)`: a grant without `read_all_orders` reads 60 days (D-118 A2). `read_all_orders` is requested only while `TRACKING_SHOPIFY_ALL_ORDERS_APPROVED` states that Shopify approved it for the app; otherwise `read_orders` alone is requested and accepted. A limited connection reports `history_limited: true` with a 60-day limit in its coverage and summary, and every backfill answers `409 history_limited`.
- **Commerce storage.** Store pages are stored by `app.commerce.store` under the fence of the run's checkpoint, never in `connector_records`.

Tokens: the access token lasts one hour and the refresh token 90 days, rotating at every refresh; a run refreshes when the access token expires within 5 minutes (`refresh_ahead_seconds = 300`). A refused refresh makes the connection `reconnect_required`.

## Reading orders

The one stream, `orders`, reads orders by `updatedAt` with `sortKey: UPDATED_AT`, 10 orders with up to 20 transactions per page; an order that returns 20 is read again alone with up to 200, and an order that returns 200 again keeps the outcome `transactions_truncated` for its transactions and posts nothing. At connect it reads the last 60 days; incremental reads run every 6 hours with one day of overlap and after each order notification; a backfill reaches up to 730 days for a connection whose grant includes `read_all_orders`.

The read position is opaque to the runtime: `v1|<since>|<until>|<anchor>|<count>|<cursor>`. Shopify stops paginating at 25,000 objects, so after 24,000 orders the read starts a new query at the last order's update time (the anchor) instead of continuing the cursor; orders read twice are stored once. If 24,000 orders share the anchor's update time, no new query can move past them, and the run fails as `permanent` with `window_too_large` instead of reading them again. Shopify's `THROTTLED` answers defer the run; the `shopify_admin` bucket allows each connection 2,000 pages per UTC day (development values, Q-004).

## Payments into the ledger

Each transaction is kept as one minimal fact in `commerce_transactions` (kind, status, gateway, manual flag, test flag, currency, amount in minor units, parent, times and the outcome of its mapping) and, when the mapping says so, posted as one row of `revenue_evidence` with the intake `shopify`:

| Evidence field | Value |
|---|---|
| `source_account_id` | `shopify:<numeric shop ID>` |
| `operation_id`, `delivery_id` | The transaction ID (`gid://shopify/OrderTransaction/...`); a repeated read is an exact redelivery and is stored once |
| `parent_operation_id` | The parent transaction, for refunds, voids and change |
| `effective_at` | `processedAt`, or `createdAt` without it |
| Amount | The presentment amount and currency, which Shopify also uses for every refund of that payment; nothing is converted |

The mapping (`app.commerce.mapping`, section 5.2 of the entry review) decides each transaction in order: test orders and test transactions post nothing (`test_mode`); pending, failed and money-free kinds post nothing; a sale or capture through the `gift_card` gateway is `stored_value`; a sale or capture posts only when an Owner or Admin has given its gateway an authority; a refund, void or change follows its parent, and a refund whose parent is unknown or an authorization is shown as `parent_unresolved`, never guessed. Order status, fulfillment and cancellation never post money.

### Who records a payment method (GP-04)

Each gateway name that a store's transactions carry gets one row in `commerce_gateways`:

| Authority | Effect |
|---|---|
| `unassigned` (when first seen) | Its transactions are kept as `held_authority` and post nothing |
| `store` ("Shopify records these payments") | The next read posts the held facts of that gateway in their processed order, at most 500 per page, then new ones: a processing gateway posts `confirmed_capture` (verified), a manual gateway such as cash on delivery posts `manual_declaration` (declared, SH-5) |
| `other_source` ("Another connected source records these payments") | Nothing posts from the store, optionally naming the client's payment source, for example its Paymob source |

`PUT /agencies/{a}/clients/{c}/connections/{id}/commerce/gateways` with `{"gateway", "authority", "payment_source_id"?, "confirm_no_overlap"}` sets an authority (Owner or Admin session, audited `commerce_gateway.updated`). Once a gateway has posted evidence its authority is final (`409 authority_locked`): the remedy is a disconnect, which erases, and a new connect.

**Ledger projection.** A page appends its evidence under the client's revenue lock and projects it inline only while its rows, the released held facts included, times the client's evidence stay within the 007-B bound (`INLINE_RECEIPT_WORK`); a larger page leaves the projection to the catch-up after the page and to the worker's ledger step, outside the lock, and revenue reads answer `503 ledger_projection_unavailable` meanwhile. The 007-B projection grows with the client's evidence: in the T18 measurement it took about 325 seconds for 2,000 payments of one store (see [Scale](#scale)).

**Overlap (D-118 A1).** No store payment is matched to a Paymob callback by amount, time or order number. Instead, giving a gateway store authority while the client has an active payment source answers `409 overlap_confirmation_required` until the request carries `confirm_no_overlap: true` (audited `commerce_gateway.no_overlap`); and creating or turning on a payment source while a store of the client has gateways with store authority does the same (audited `payment_source.overlap_confirmed`, see [payments](payments.md#paymob-sources-015-b)).

**Cash on delivery (Q-015).** Manual gateways post declared revenue, outside verified totals, attribution credit, ROAS and conversion delivery. How cash on delivery becomes verified for Egyptian stores is the open decision Q-015, settled before any real store connects.

### The store summary

`GET /agencies/{a}/clients/{c}/connections/{id}/commerce` (`finance:read`) answers the store's name and domain, its history limit, its last read, the count of facts per outcome, the counted (`verified`), `declared` and `held` amounts per currency with sales and adjustments apart, each gateway with its authority, manual flag, counts and whether it is final, and the number of the client's active payment sources. The revenue report lists the client's limited stores in `store_history_limits`.

## Notifications

Shopify's notifications only trigger reads: `POST /connectors/webhooks/shopify` (and `/connectors/webhooks/synthetic_shopify`), at most 256 KiB, verified by the base64 HMAC-SHA256 of the raw body with the client secret and deduplicated by `X-Shopify-Webhook-Id`.

| Topic | Effect |
|---|---|
| `orders/create`, `orders/updated`, `order_transactions/create`, `refunds/create` | One coalesced `orders` read for each active connection of the store |
| `app/uninstalled` | Every live connection of the store starts disconnecting with the reason `deauthorized` |
| `shop/redact` | A live connection of the store starts disconnecting with `deletion_requested`; otherwise the request is recorded as already satisfied |
| `customers/redact` | The listed orders lose their sale associations and their attribution pointers to a person (the 007-C and F1 scrub); their facts carry no customer field and stay |
| `customers/data_request` | A pending receipt with the listed order IDs, which the platform operator answers within 30 days |
| Any other verified topic | Nothing |

Bodies are never stored, and the customer ID, email and phone in compliance payloads are never read, stored or logged. `commerce_privacy_requests` keeps the receipts of the three compliance topics.

The operator answers a data request with `python -m app.commerce_requests list [--outcome ...]`, `show --request <id>` (the facts held for its orders, which the operator sends to the store owner) and `complete --request <id> --confirm` (records the answer and clears the order list).

## Disconnect and erasure (SH-7)

Disconnecting a store, Shopify's `app/uninstalled`, `shop/redact` and agency closure end in the runtime's teardown. The teardown refreshes once and calls `appUninstall` (a refused refresh counts as revoked), then `app.commerce.erasure` erases the store under the client's revenue lock:

1. Open Meta conversion deliveries of the store's sales are cancelled (`sale_reversed`), and the client's retained revenue exports are revoked.
2. The database function `erase_commerce_connection(uuid)`, executable by `tracking_app` and refusing any connection that is not a commerce connection in `disconnecting`, deletes the store's facts, gateways and evidence, the reconciliation actions that name that evidence, the attribution conversions of the store's sales with their runs, allocations and credit changes, the sale associations of those sales, and every ledger row of the client, and resets the client's projection under a new generation.
3. The worker rebuilds the client's ledger from the remaining evidence (`after_erasure`, then the bounded `continue_rebuilds` step of `app.connector_worker`); revenue reads answer `503 ledger_projection_unavailable` while the rebuilt projection is behind the client's remaining evidence, and persisted attribution follows the new generation.

The disconnect confirmation of a store says that its sales and refunds are erased and attribution recalculated (D-118 A4). The 017-B agency purge deletes the commerce tables first.

## Scale

The opt-in measurement `tests/integration/test_commerce_scale.py` (T18; `TRACKING_COMMERCE_MEASURE=1`) connects a synthetic store beside a small store of another agency. Observed on 2026-11-29 on the development workstation, against disposable PostgreSQL:

| Orders | Code | Read (pages; daily allocation 2,000) | The other agency's first read | Posting after the choice |
|---|---|---|---|---|
| 1,000 | Before the release fix | 9.3 s (100) | Started when the large read finished, 9.4 s after it began | 137.1 s, projected inline under the revenue lock |
| 2,000 | Before the release fix | 12.2 s (200) | Started when the large read finished, 12.3 s after it began | 437.3 s, projected inline under the revenue lock |
| 2,000 | After the release fix | 17.5 s (200) | Started when the large read finished, 17.6 s after it began | 341.2 s, of which 325.5 s is the 007-B catch-up outside the lock |
| 20,000 | After the release fix, reads only | 373.1 s (2,000, the whole allocation) | Started when the large read finished, 373.2 s after it began | Not measured; at the observed growth, hours |

The release fix: a page that releases held facts counts them toward the inline projection bound, so a large release no longer projects row by row inside the client's revenue lock (a defect found by this measurement, with a regression test).

Two limits follow, both outside this unit's scope and recorded as follow-ups: a run reads until it ends or its daily allocation is spent, so in one worker process another agency's run waits for it (the 009 runtime has no per-run turn); and the 007-B projection of a large backlog of one client takes hours, during which its revenue reads answer `503 ledger_projection_unavailable`. Both need a decision before a large real store connects.

## Retention

| Data | Kept |
|---|---|
| `commerce_transactions` | While the store is connected, at most 395 days after the last read (`TRACKING_COMMERCE_FACT_RETENTION_DAYS`, development value, Q-012) |
| `commerce_gateways` | While the store is connected |
| `revenue_evidence` with intake `shopify` | While the store is connected |
| `commerce_privacy_requests` | 395 days after receipt (`TRACKING_COMMERCE_REQUEST_RETENTION_DAYS`); a data request's order list only until completed |

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `TRACKING_CONNECTOR_SHOPIFY_ENABLED` | `false` | Registers the live adapter; needs the client ID and secret |
| `TRACKING_SHOPIFY_CLIENT_ID`, `TRACKING_SHOPIFY_CLIENT_SECRET` | blank | The Shopify app's credentials, from the Dev Dashboard; the secret also verifies callbacks and webhooks |
| `TRACKING_SHOPIFY_ALL_ORDERS_APPROVED` | `false` | The operator's statement that Shopify approved `read_all_orders` for the app (A2) |
| `TRACKING_CONNECTOR_SYNTHETIC_STATE` | blank | Registers the synthetic store with the other stand-ins |
| `TRACKING_COMMERCE_FACT_RETENTION_DAYS`, `TRACKING_COMMERCE_REQUEST_RETENTION_DAYS` (lifecycle runner) | 395 | A deployment may shorten them, not extend them |

## Interface

The connect dialog offers Shopify, and its stand-in in development builds, with a "Store address" field. A store's card shows a plain tag icon until Shopify's brand rules for its mark are reviewed, says when its history is limited, and holds a Payments panel for readers with financial access: the held payments as an exception, the counted, declared and held amounts per currency, each payment method with who records it, and what was kept without counting and why. Owners and Admins choose who records a method from the panel, with the overlap confirmation when it applies; the Paymob source asks the same question when it is added or turned on. The revenue page names the limited stores.

## Before any live use

- The owner's Shopify app in the Dev Dashboard, with the redirect URL and the webhook subscriptions of the fact sheet on an HTTPS origin (020), and Shopify's review of the protected customer data request (Level 1) and, for older history, of `read_all_orders`.
- The owner smoke check on a development store: the `gift_card` gateway value, whether a refund names the capture or the authorization as its parent, presentment and shop currencies, a partial capture and cash on delivery.
- Q-015 for cash on delivery, and Q-012 for the retention periods.
- The two scale follow-ups of [Scale](#scale): a per-run turn in the connector runtime and a bulk path for the ledger projection.
- The native `tracking_sys` migration of `0035_shopify_commerce` and deployment, which remain separate owner decisions.
