# Stores and commerce payments (specifications 021-B1.1, 021-B1.2, 021-B2.1 and 021-B2.2)

Shopify is the first store connection of the growth program (D-117, D-118). A store connects through the [connector runtime](connectors.md) of specification 009 and posts the payments of its orders into the [revenue evidence store and ledger](payments.md) of specification 015, without a parallel ledger, tracker or runtime. The decisions and their reasons are in the [B1.1 entry review](../../specs/021-growth-backlog/entry-review-021-b1-1-shopify.md); the provider facts and their access dates are in the [fact sheet](../../specs/021-growth-backlog/fact-sheet-021-b1-1-shopify.md); the checks are in the [evidence](../../specs/021-growth-backlog/evidence-021-b1-1-shopify.md).

WooCommerce is the second store (021-B1.2); [WooCommerce stores](#woocommerce-stores-021-b12) names what differs, and everything else applies to both stores unless it names Shopify. Salla is the third (021-B2.1): its orders are recorded but never posted while posting is gated (D-141 (4)); [Salla stores](#salla-stores-021-b21) names what differs. Zid is the fourth (021-B2.2), gated the same way (D-145); [Zid stores](#zid-stores-021-b22) names what differs.

Everything in this guide runs against the synthetic stores (`synthetic_shopify`, `synthetic_woocommerce`, `synthetic_salla`, `synthetic_zid`) and fixtures. The live adapters (`shopify`, `woocommerce`, `salla`, `zid`) are off by default; a Shopify app, a live call, the owner smoke check, real store data, the native `tracking_sys` migration and deployment remain separate owner decisions.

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

**Cash on delivery (Q-015).** Manual gateways post declared revenue, outside verified totals, attribution credit, ROAS and conversion delivery. D-127 (WB-9) settled Q-015 and D-141 (3) amended it: a cash-on-delivery order posts nothing until the store records the collected amount as paid, then posts once as verified. WooCommerce applies it ([WooCommerce payments](#woocommerce-payments)); Shopify keeps SH-5 until B1.F applies it.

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
| `revenue_evidence` with intake `shopify` or `woocommerce` | While the store is connected |
| `commerce_privacy_requests` | 395 days after receipt (`TRACKING_COMMERCE_REQUEST_RETENTION_DAYS`); a data request's order list only until completed |

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `TRACKING_CONNECTOR_SHOPIFY_ENABLED` | `false` | Registers the live adapter; needs the client ID and secret |
| `TRACKING_SHOPIFY_CLIENT_ID`, `TRACKING_SHOPIFY_CLIENT_SECRET` | blank | The Shopify app's credentials, from the Dev Dashboard; the secret also verifies callbacks and webhooks |
| `TRACKING_SHOPIFY_ALL_ORDERS_APPROVED` | `false` | The operator's statement that Shopify approved `read_all_orders` for the app (A2) |
| `TRACKING_CONNECTOR_WOOCOMMERCE_ENABLED` | `false` | Registers the live WooCommerce adapter and opens its key and webhook routes; no credential is configured |
| `TRACKING_CONNECTOR_SYNTHETIC_STATE` | blank | Registers the synthetic store with the other stand-ins |
| `TRACKING_COMMERCE_FACT_RETENTION_DAYS`, `TRACKING_COMMERCE_REQUEST_RETENTION_DAYS` (lifecycle runner) | 395 | A deployment may shorten them, not extend them |

## Interface

The connect dialog offers Shopify, and its stand-in in development builds, with a "Store address" field. A store's card shows a plain tag icon until Shopify's brand rules for its mark are reviewed, says when its history is limited, and holds a Payments panel for readers with financial access: the held payments as an exception, the counted, declared and held amounts per currency, each payment method with who records it, and what was kept without counting and why. Owners and Admins choose who records a method from the panel, with the overlap confirmation when it applies; the Paymob source asks the same question when it is added or turned on. The revenue page names the limited stores.

## WooCommerce stores (021-B1.2)

WooCommerce is the second store connection (D-127 WB-1, WB-2 and WB-10; D-141 (3)). It reuses everything above: the commerce facts, GP-04's authority with the overlap confirmation in both orders, the store summary, the ledger projection and the disconnect erasure. This section names only what differs. The provider facts and their access dates are in the [fact sheet](../../specs/021-growth-backlog/fact-sheet-021-b1-2-woocommerce.md); the checks are in the [evidence](../../specs/021-growth-backlog/evidence-021-b1-2-woocommerce.md); the owner's steps are in the [live-check guide](live-checks/woocommerce.md).

| Provider | Module | Purpose |
|---|---|---|
| `synthetic_woocommerce` | `app.connectors.synthetic_woocommerce` | The development stand-in. It keeps made-up stores, keys, orders and refunds in the synthetic state file with the suffix `-woocommerce`, answers in the `wc/v3` shapes (with fields Connect never keeps), and contacts nobody. Its approval page lives under `https://synthetic-woocommerce.invalid/<host/path>/wc-auth/v1/authorize`; it creates a read key and returns the body that the store posts to Connect's key route. |
| `woocommerce` | `app.connectors.woocommerce` | The live adapter: REST API `wc/v3` with HTTP Basic over HTTPS, registered only while `TRACKING_CONNECTOR_WOOCOMMERCE_ENABLED` is true and the provider rules `woocommerce.rest_api` and `woocommerce.webhooks` are current (read 2026-12-06 and 2026-12-08, reviewed by 2027-06-06). It has no app and no client credential. |

Both read through `app.commerce.woocommerce_api.read_page`, which also holds the address rules, the mapping of an order's state, the webhook signature and the mapping of the store's errors to the runtime's error kinds.

### Connecting a store

An Owner or Admin connects a store by its address: `POST /agencies/{a}/clients/{c}/connections` with `{"provider": "woocommerce", "account": "https://shop.example/store"}`. The address is normalized to `https://host[/path]` with a lower-case host, at most 128 characters, and refused with `422 invalid_account` when it uses `http`, a port other than 443, user information, a query, a fragment, percent-encoding, dot segments or an address literal. The connect dialog applies the same rules from the shared vectors `contracts/woocommerce-store-addresses.json`.

The browser goes to the store's `/wc-auth/v1/authorize`, where the store's administrator approves a key with the `read` scope. The store posts that key to `POST /connectors/woocommerce/keys`, where Connect holds it sealed until the browser returns with `success` and `user_id`; the connection then starts with the key as its credential, and its first read confirms the store. The [connector guide](connectors.md#woocommerce-stores-021-b12) describes the held key, its refusals and its expiry. The key does not expire and Connect cannot delete it; a 401 or 403 from the store makes the connection `reconnect_required`, with the 021-A1 recovery guidance.

Every request to a store follows WB-2: HTTPS on port 443, every resolved address public, the connection made to the checked address with the store's name for TLS, no redirect, at most 4 MiB per answer and 30 seconds per request. Connecting, the TLS handshake and every read of the answer wait only for what is left of those 30 seconds (merge review R053-01).

### Reading orders

A run reads the window the runtime gives it (the last 60 days when it gives no start; a backfill reaches at most 395 days back). Each request lists up to 100 orders modified in a shorter window of whole seconds that starts where the last window read whole ended (`modified_after` one second before its start, `modified_before` its end, `dates_are_gmt=true`, `orderby=modified`). WooCommerce pages by number, which would skip an order modified between two pages. A store on WordPress's post storage also sorts by its local time, which repeats an hour when its clocks go back. Connect therefore relies on neither the page number nor the order of a list (merge review R053-02):
- an answer of fewer than 100 orders is the whole window, and its orders are read in UTC then ID order;
- an answer of 100 orders keeps nothing, and a shorter window from the same start is read next: up to the latest second it held when it was in UTC order, otherwise half the window;
- a second that holds 100 orders or more is read alone, by `offset`.

Each answer is checked: an order outside its window ends the read with `unsupported_store` (a store that ignores the date filters), and nothing from that answer is stored.

The refunds of an order are read (`orders/<id>/refunds`) only when the order lists any, at most 20 refund reads and 90 seconds per page; the page ends at the last order whose refunds were all read, and the next page reads the rest of that order's second alone. After 15 order requests the run ends at the start of the window it would read next, and its trash is read over the same window (`status=trash`), at most 15 requests. Fifteen requests read about as many orders as ten full pages would, so an hourly run keeps up with a store whose orders change fewer than about 1,000 times a day; a busier store never moves its watermark past the one-day overlap (merge review O-2). The read position is opaque to the runtime: `w2|<since>|<until>|<anchor>|<skip>|<pages>|<phase>|<span>`. The `woocommerce_rest` bucket allows each connection 2,000 pages per UTC day (development values, Q-004).

Each order gives one fact of kind `sale` (`woocommerce:order:<id>`), and each refund one fact of kind `refund` (`woocommerce:refund:<id>`) whose parent is the order's sale. A fact keeps the order's status, currency, total, payment, creation and modified times, its gateway key (`payment_method`) and the IDs of its refunds; never the customer, addresses, line items, `payment_method_title`, `transaction_id`, a refund's reason or metadata. The evidence's `source_account_id` is `woocommerce:<host[/path]>`, and its intake is `woocommerce`.

### WooCommerce payments

The state of an order is mapped where it is read, and `app.commerce.mapping.decide` then decides it as for Shopify:

| Order | Fact status | Under store authority |
|---|---|---|
| `processing` or `completed` with `date_paid_gmt`, online gateway | `success` | Posts once as a confirmed capture (verified) |
| The same with `bacs` or `cheque` | `success`, manual | Posts as a manual declaration (declared, SH-5) |
| `cod`, `completed` with `date_paid_gmt` | `success` | Posts once as a confirmed capture (verified, D-141 (3)) |
| `cod` in `pending`, `on-hold` or `processing`, or `completed` without `date_paid_gmt` | `pending` | Nothing posts; read again |
| Another gateway in `pending` or `on-hold`, or in `processing` without `date_paid_gmt` | `pending` | Nothing posts; read again |
| `failed`, or `cancelled` without `date_paid_gmt` | `failure` | Nothing posts |
| Another gateway `completed` without `date_paid_gmt`, `refunded`, a custom status, or no valid gateway key | `other` | `unsupported`, counted under Not counted |
| A refund of a posted or declared sale | `success` | Adjusts that sale (confirmed or declared) |

**Cash on delivery (D-141 (3), amending WB-9).** A cash-on-delivery order posts nothing until the store records the collected amount as paid, which WooCommerce does by completing it with a payment time; it then posts once as verified. An order cancelled or refused at the door posts nothing, and no declared amount is ever replaced. Bank transfers and cheques stay declared. WooCommerce has no test flag, so every paid order of a connected store counts.

A posted sale is never posted again: a later status (`cancelled`, `refunded`) changes nothing by itself, and only refunds adjust it.

### Deleted at the source

A store may delete a refund or send an order to the trash after Connect read it. A trashed order found by the trash read marks every fact of its order `source_deleted_at`; a stored refund that its order no longer lists is marked the same way when the order is read again. The ledger is not changed (D-138 4.3): posted evidence stays, a marked fact that had not posted never posts, and a restored order is unmarked when it is read again. The store summary counts these facts in `deleted_at_source`, without amounts or identifiers.

### The optional webhook

Hourly reads are the baseline, and a store works without a webhook (WB-1 as amended). For faster updates, an Owner or Admin issues the connection's webhook secret from the store card and creates a webhook in WooCommerce (Settings, Advanced, Webhooks) for each order topic (`order.created`, `order.updated`, `order.deleted`, `order.restored`) with that secret and the delivery address `/connectors/webhooks/woocommerce/<connection ID>`. A verified delivery only brings the next read forward; its body is never read or stored. The summary's `webhook` field states whether a secret is set.

### Retention and settings

Facts and evidence follow the retention above (WB-10: at most 395 days after the last read, while the store is connected). `TRACKING_CONNECTOR_WOOCOMMERCE_ENABLED` (default `false`) registers the live adapter; while it is off, the connect flow, the key route and the webhook route are closed. The key route is built on the origin of `TRACKING_CONNECTOR_REDIRECT_URI`, which a live store's server must reach over public HTTPS.

### Interface

The connect dialog offers WooCommerce, and its stand-in in development builds, with a "Store address" field and its hint. The store card reuses the Shopify card and adds the webhook steps (Set up the webhook, Issue a new secret, Turn off the webhook) that show the secret once with the delivery address and the four topics, a line under cash on delivery that says when it counts, bank transfers and cheques named as declared, the count of facts deleted in the store, and a disconnect confirmation that also asks the person to revoke the key in WooCommerce.

## Salla stores (021-B2.1)

Salla is the third store connection (D-127 WB-3, WB-9 and WB-10; D-141 (4)). It reuses the commerce facts, the store summary, the deletion marks and the disconnect erasure, with one difference that changes everything else: **posting is gated** (SA-2). Salla documents no payment status, no refund key and no unit for its amounts, so every order is recorded and nothing reaches the ledger until the owner approves a mapping from a demo-store experiment, and the gate opens only through one reviewed pull request. While the gate holds, a Salla store has no payment methods, and GP-04's authority does not apply. The provider facts and their access dates are in the [fact sheet](../../specs/021-growth-backlog/fact-sheet-021-b2-1-salla.md); the checks are in the [evidence](../../specs/021-growth-backlog/evidence-021-b2-1-salla.md); the owner's steps are in the [live-check guide](live-checks/salla.md).

| Provider | Module | Purpose |
|---|---|---|
| `synthetic_salla` | `app.connectors.synthetic_salla` | The development stand-in. It keeps made-up stores (ID, name and type) and orders in the synthetic state file with the suffix `-salla`, answers in the shapes of the Merchant API (`/store/info`, `/orders`, `/orders/{id}?format=light`) and the token endpoint, signs its webhooks with its own secret, revokes a grant whose refresh token is used twice, and contacts nobody. Its consent page lives under `https://synthetic-salla.invalid/oauth2/auth`. |
| `salla` | `app.connectors.salla` | The live adapter: the Merchant API `https://api.salla.dev/admin/v2` and tokens from `https://accounts.salla.sa/oauth2/token`, Custom Mode only (SA-1), registered only while `TRACKING_CONNECTOR_SALLA_ENABLED` is true with the app's client ID, client secret and webhook secret and while the provider rules `salla.merchant_api` and `salla.webhooks` are current (read 2026-12-06 and 2026-12-08, reviewed by 2027-06-06). It connects the owner's own demo store only. |

Both read through `app.commerce.salla_api.read_page`, which also holds the parsing of every answer, the webhook signature and the mapping of Salla's errors to the runtime's error kinds.

### Connecting a store

An Owner or Admin connects a store without naming it: `POST /agencies/{a}/clients/{c}/connections` with `{"provider": "salla"}`. The browser goes to Salla's Custom Mode authorization with Connect's one-time `state`, where a store user approves the owner's app. The granted scopes must include `orders.read` and `offline_access`, or the connect answers `scopes_missing`; an app set up to write orders (`orders.read_write`) is refused the same way. A refusal answers `connection_cancelled`.

After the code exchange, `GET /store/info` names the store: its ID becomes the connection's account, and its name and type are kept. One store is held by at most one connection that is not disconnected (`account_already_connected`), and a reconnect that returns another store answers `account_mismatch`. The [connector guide](connectors.md#salla-stores-021-b21) describes the tokens, the single-use refresh and the request bounds.

### Reading orders

Salla's list of orders carries no update time and must be read page by page in sequence within 15 minutes. An hourly pass therefore lists the orders by `updated_at-desc` in pages of 30 and reads the details of each page's last order (`format=light`), the page's probe, to learn where the page ends; every order of the page records the probe's time as its update time. The pass stops at the list's last page or at the first page whose probe is older than its floor: the stream's watermark minus 30 minutes, or 60 days before the start of a connection's first pass. The first page of a pass also reads the store's information, so the store's type is read again at each pass.

The reader's bounds and failures:
- A pass reads at most 50 pages. A connection's first pass ends complete at its bound and covers the orders updated since its deepest probe; a backfill reaches further. A later pass that cannot reach its floor within its bound fails with `backlog_too_large` and moves nothing; disconnecting and connecting the store again starts a new first pass.
- A probe newer than the pass's start (the list may be Salla's cached copy) restarts the pass at page 1, and so do a run resumed more than 14 minutes after its pass started and a page that answers empty or with another page number before the list's end. A pass restarts at most twice; a third time fails the run with `pagination_expired`, and the next scheduled run starts afresh.
- A probe whose earliest instant is later than the previous page's probe's latest instant fails the run with `unsupported_order` (see the repeated local hours below).

A backfill reads a creation-date window: `from_date` and `to_date` one day wider on each side (their time zone is not stated), sorted by `created_at-desc`, keeping the orders that either instant of their creation time puts inside the window, each with its creation time as its update time. It has the same page bound and restarts, ends where it stopped when it reaches its bound, and fails with `backlog_too_large` when its bound is reached before any order of the window.

**Repeated local hours (D-142).** Salla's dates are local times with a named zone. In a zone whose clocks go back, an hour of local times happens twice (in `Africa/Cairo`, 23:00 to 24:00 on 2026-10-29), so such a time names two instants. The reader reads both: the order check refuses an order only when its earliest instant is later than the previous one's latest; the floor, the coverage and the read position use the latest instant, and the restart rule the earliest; a fact keeps the earliest. A pass therefore reads more and claims less around that hour, whether Salla sorts its list by local time or by the true instant. Any other time names one instant, and a time that the zone skips when its clocks go forward is read as before.

Each order gives one fact of kind `sale` (`salla:order:<id>`) with its status slug (`source_status`; a status outside the twelve documented slugs is stored as null), its payment method, its currency and its creation time. No amount is kept while the gate holds, because the unit of Salla's amounts is not documented. A fact never keeps the customer, addresses, items, notes, a transaction reference or the store owner's contact details. The `salla_admin` bucket allows each connection 10,000 requests per UTC day (development values, Q-004); a page costs at most three (the list, the probe and, on a pass's first page, the store's information).

### The gate (SA-2)

`app.commerce.mapping.gated` decides every fact of a gated store, and nothing posts:

| Order | Outcome |
|---|---|
| Of a store whose type is `demo` or `development` | `test_mode` |
| A status slug outside the twelve documented ones, an installment method (`tamara_installment`, `tabby_installment`) or no payment method | `unsupported` |
| A currency outside the allowlist | `unsupported_currency` |
| Any other order, of a `live` store or of a store whose type is not stated | `unconfirmed` |

No revenue evidence is written. The store summary says `gated: true`, names the store by `store.store_id` (its `domain` is null) and gives its type in `store.kind`. The approved mapping will replace the last row, decided by `app.commerce.mapping.decide` as for the other stores; cash on delivery will follow D-141 (3).

### Deleted at the source

Salla's list omits a deleted order, and `order.deleted` carries no payload. A backfill page lists every order created between its own newest and oldest orders, so a stored sale created strictly between those two that the page does not list is marked `source_deleted_at`; an order the page lists is never marked, and an order read again is unmarked. A page whose first or last kept order has a time in a repeated local hour marks nothing (D-142). The hourly pass does not detect deletions. The ledger is not changed (D-138 4.3).

### Webhooks

A store's webhooks reach Connect only at a public HTTPS address (020), so hourly reads are the baseline. A verified delivery of the Signature strategy, routed by its `merchant` to the connection bound to that store, only brings that store's next read forward; its body is never stored. The [connector guide](connectors.md#salla-stores-021-b21) gives the route and its refusals.

### Retention and settings

Facts follow the retention above (WB-10: at most 395 days after the last read, while the store is connected, provisional under Q-012); webhook receipts are deleted after 7 days. The settings are `TRACKING_CONNECTOR_SALLA_ENABLED` (default `false`), `TRACKING_SALLA_CLIENT_ID`, `TRACKING_SALLA_CLIENT_SECRET` and `TRACKING_SALLA_WEBHOOK_SECRET`. `TRACKING_CONNECTOR_CUSTOMER_ACCESS` may never name `salla`.

### Interface

The connect dialog offers Salla, and its stand-in in development builds, without an address field; the live provider is marked "Test accounts only", because only the owner's own store may connect. A Salla store's Payments panel says that its orders are not counted yet and why, shows the store's ID and type, says that a demo or development store's orders are test orders, and lists what was kept without counting, including "Orders recorded while counting is on hold". It has no payment methods to choose. The disconnect confirmation also says that Connect's app stays installed until it is removed in Salla.

## Zid stores (021-B2.2)

Zid is the fourth store connection (D-127 WB-4, WB-9 and WB-10; D-145). Like Salla, it is **gated** (ZD-2): Zid's pages do not state the zone of its dates, which amount and currency is the sale, or how a refund is read, so every order is recorded and nothing reaches the ledger until the owner approves a mapping from a check in the development store, and the gate opens only through one reviewed pull request. While the gate holds, a Zid store has no payment methods, and GP-04's authority does not apply. The provider facts are in the [fact sheet](../../specs/021-growth-backlog/fact-sheet-021-b2-2-zid.md); the checks are in the [evidence](../../specs/021-growth-backlog/evidence-021-b2-2-zid.md); the owner's steps are in the [live-check guide](live-checks/zid.md).

| Provider | Module | Purpose |
|---|---|---|
| `synthetic_zid` | `app.connectors.synthetic_zid` | The development stand-in. It keeps made-up stores (ID, title and time zone) and orders in the synthetic state file with the suffix `-zid`, answers in the shapes of the Merchant API and the token endpoint with Arabic error descriptions, ends the old refresh token at each refresh, and contacts nobody. What Zid's pages leave open can be turned either way: dates written in UTC or in the store's zone, and a filter that honours only the day. Its consent page lives under `https://synthetic-zid.invalid/oauth/authorize`. |
| `zid` | `app.connectors.zid` | The live adapter: the Merchant API `https://api.zid.sa/v1` and tokens from `https://oauth.zid.sa/oauth/token`, registered only while `TRACKING_CONNECTOR_ZID_ENABLED` is true with the app's client ID and client secret and while the provider rule `zid.merchant_api` is current (read 2026-12-09 and 2026-12-12, reviewed by 2027-06-09). It connects the owner's own development store only (ZD-1). |

Both read through `app.commerce.zid_api.read_page`, which also holds the parsing of every answer and the mapping of Zid's errors to the runtime's error kinds. An unusual answer fails only its own run (R054-01).

### Connecting a store

An Owner or Admin connects a store without naming it: `POST /agencies/{a}/clients/{c}/connections` with `{"provider": "zid"}`. The browser goes to Zid's authorization with Connect's one-time `state`. After the code exchange, Connect reads the store's ID, title and time zone and asks for one order, which proves the two scopes; a refused read answers `scopes_missing`. A store user who declines stays on Zid's dashboard, and the unused `state` expires. One store is held by at most one connection that is not disconnected, and a reconnect that returns another store answers `account_mismatch`. The [connector guide](connectors.md#zid-stores-021-b22) describes the tokens and the request bounds.

### Reading orders

Zid's list sorts by creation time only and filters by creation or update time, so Connect never trusts a page number of a list that can change. It reads time windows whose bounds are its own:
- An hourly pass covers the updates from 30 minutes below the stream's watermark (or the last 24 hours for a connection's first pass) up to its start. It asks for the first 100 orders of a window; a short page completes the window, and a full one is read again as its lower half. After a short page the next window grows.
- A one-second window that is still full is read page by page until two readings name the same orders; a fourth reading that still differs fails the run with `pagination_unstable`.
- Each request is one second wider on both sides than the window it serves, since whether the bounds are inclusive is not stated. Orders read twice are stored once.
- A pass stops after 50 reads and ends successfully with the windows it completed; the next one goes on from there. It never stops inside the overlap below its watermark, so it always moves on.
- A run that is cut short resumes at its first incomplete window.
- A backfill reads by creation time from the newest order down, so that what it covers always joins what was read before. It has the same bounds.

An order that no reading of its date puts inside its window means that the filter is not what the pages describe, and the run fails with `unsupported_filter`. An order whose store is not the connection's fails the run with `store_mismatch`.

**Dates.** Zid's dates carry no zone. Each is read both as UTC and as the store's own time, and a time of an hour that the store's clocks repeat names two instants (D-142). An order belongs to a window if any of its instants does, and a fact keeps the earliest. Coverage follows the bounds of the windows, never a date of an answer.

Each order gives one fact of kind `sale` (`zid:order:<id>`) with its payment status (`source_status`: `pending`, `paid`, `refunded` or `voided`; any other is stored as null), its payment method, its currency and its creation time. No amount is kept while the gate holds. A fact never keeps the customer, addresses, items, notes, a transaction reference, a visit's source or the store's contact details.

### The gate (ZD-2)

| Order | Outcome |
|---|---|
| A payment status outside the four documented ones, or a payment method outside the 44 documented ones | `unsupported` |
| A currency outside the allowlist, or none stated | `unsupported_currency` |
| Any other order | `unconfirmed` |

Zid states no store type, so a development store's orders cannot be told apart and the summary's `store.kind` is null. Zid documents no deletion of an order, so `deleted_at_source` stays 0. Cash on delivery will follow D-141 (3).

### Retention, settings and interface

Facts follow the retention above (WB-10). The settings are `TRACKING_CONNECTOR_ZID_ENABLED` (default `false`), `TRACKING_ZID_CLIENT_ID` and `TRACKING_ZID_CLIENT_SECRET`. `TRACKING_CONNECTOR_CUSTOMER_ACCESS` may never name `zid`. There is no webhook (ZD-3).

The connect dialog and the store card are Salla's, with the store type **Not stated**. The disconnect confirmation says that Connect's app stays installed until it is removed in Zid.

## Before any live use

- The owner's Shopify app in the Dev Dashboard, with the redirect URL and the webhook subscriptions of the fact sheet on an HTTPS origin (020), and Shopify's review of the protected customer data request (Level 1) and, for older history, of `read_all_orders`.
- The owner smoke check on a development store: the `gift_card` gateway value, whether a refund names the capture or the authorization as its parent, presentment and shop currencies, a partial capture and cash on delivery.
- Q-015 for cash on delivery, and Q-012 for the retention periods.
- The two scale follow-ups of [Scale](#scale): a per-run turn in the connector runtime and a bulk path for the ledger projection.
- For WooCommerce: a WordPress site with WooCommerce at a public HTTPS address and Connect's key and webhook routes reachable from it (a public tunnel and a relay follow-up, or 020), with synthetic orders only; the owner check confirms cash on delivery's payment time, the trash read and the date filters under High-Performance Order Storage ([live-check guide](live-checks/woocommerce.md)).
- For Salla: the owner's app in the Salla Partners portal in Custom Mode with read-only order scopes and a demo store; the owner check confirms the token answer's fields, the store's type and a reconnect ([live-check guide](live-checks/salla.md)). Nothing posts until the SA-2 experiment's mapping is approved and one reviewed pull request opens the gate. Easy Mode, which every customer store needs, is decided with Spec 020 (SA-1).
- For Zid: the owner's app in the Partner Dashboard with the two read scopes and its development store; the owner check confirms the redirect, the token answer and the date filter ([live-check guide](live-checks/zid.md)). Nothing posts until the ZD-2 experiment's mapping is approved and one reviewed pull request opens the gate. The activation that starts in Zid, which every published app needs, is decided with Spec 020 (ZD-1).
- The native `tracking_sys` migrations of `0035_shopify_commerce`, `0049_woocommerce_commerce`, `0050_salla_commerce` and `0052_zid_commerce` and deployment, which remain separate owner decisions.
