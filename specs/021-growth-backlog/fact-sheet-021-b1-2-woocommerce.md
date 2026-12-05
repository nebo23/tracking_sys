# Spec 021-B1.2: WooCommerce fact sheet and contract

Research date: 2026-12-06, Africa/Cairo. Prepared under D-120 and D-136 on `codex/spec-021b12-woocommerce`, from `main` at `4b898e4`, for the unit approved by D-127 (GP-04, GP-05, WB-1 as amended, WB-2, WB-9 and WB-10; [Wave B preparation](wave-b-preparation.md), sections 1, 11 and 12). This is the eight-point fact sheet that the [provider readiness register](provider-readiness.md#required-provider-fact-sheet-before-coding-a-new-adapter) requires before an adapter is coded, with the contract proposed against the actual base.

**Status:** preparation only. No code, migration or setting is changed. Implementation starts when a unit pull-request slot is free. On 2026-12-06 PR 45 holds one slot, and the A6.3 Kashier unit takes the second when its pull request opens (D-120's limit). WC-1 (section 5) goes to the owner first.

**Method:**
- Every fact comes from WooCommerce's official documentation or from the source code of WooCommerce and WordPress on their official repositories (the `trunk` branches), read on 2026-12-06. Source code is cited where the documentation is silent; it describes current behavior, not a documented promise, and is read again before the live adapter is enabled.
- The long REST reference page was read only up to its pagination section; its orders, refunds and webhooks sections were not read word for word, so those facts come from the controllers' source.
- No WordPress site, store, key, webhook or live call was used. "Not verified" means the sources read do not state the fact.

**Sources** (all read 2026-12-06):
- [auth]: [REST API authentication](https://developer.woocommerce.com/docs/apis/rest-api/authentication/)
- [rest]: [REST API reference](https://woocommerce.github.io/woocommerce-rest-api-docs/) (introduction, authentication and pagination)
- [hooks]: [Webhooks](https://developer.woocommerce.com/docs/best-practices/urls-and-routing/webhooks/)
- WooCommerce source, under `https://raw.githubusercontent.com/woocommerce/woocommerce/trunk/plugins/woocommerce/includes/`:
  - [wc-auth]: `class-wc-auth.php`
  - [wc-webhook]: `class-wc-webhook.php`
  - [webhook-fns]: `wc-webhook-functions.php`
  - [order]: `class-wc-order.php`
  - [order-fns]: `wc-order-functions.php`
  - [cod]: `gateways/cod/class-wc-gateway-cod.php`
  - [crud]: `rest-api/Controllers/Version3/class-wc-rest-crud-controller.php`
  - [orders]: `rest-api/Controllers/Version2/class-wc-rest-orders-v2-controller.php` and `Version3/class-wc-rest-orders-controller.php`
  - [refunds]: `rest-api/Controllers/Version2/class-wc-rest-order-refunds-v2-controller.php` and `Version3/class-wc-rest-order-refunds-controller.php`
- [wp-http]: WordPress `src/wp-includes/http.php` on [wordpress-develop](https://raw.githubusercontent.com/WordPress/wordpress-develop/trunk/src/wp-includes/http.php)

**Selected product:** the WooCommerce REST API, namespace `wc/v3`, over HTTPS with HTTP Basic authentication. The Store API (`/wp-json/wc/store/`) is not used: REST keys "do not authenticate requests to the Store API" [auth].

## 1. Eligibility, ownership, consent and credentials

| Fact | Source | Effect |
|---|---|---|
| WooCommerce is a self-hosted WordPress plugin. There is no partner account, app review, business verification or plan restriction for the REST API; the app is named only by `app_name`. | [auth], [wc-auth] | No provider review gate. The owner check needs only a WordPress site with WooCommerce. |
| `/wc-auth/v1/authorize` takes five required parameters: `app_name`, `scope` (`read`, `write` or `read_write`, otherwise "Invalid scope"), `user_id` (the app's own reference, "NOT THE USER ID IN WOOCOMMERCE"), `return_url` and `callback_url`. The callback must be HTTPS ("The callback_url needs to be over SSL"). | [auth], [wc-auth] | WB-1: scope `read`; `user_id` carries Connect's one-time state; `callback_url` is a public HTTPS address of Connect. |
| Only a logged-in user with `manage_woocommerce` can approve, and the key is created for that WordPress user. Requests "conform to that user's WordPress roles and capabilities", and "If the WordPress user associated with an API key is deleted, the API key will cease to function." | [auth], [wc-auth] | Ownership is shown by the store administrator's approval. A deleted user or a revoked key ends access (section 4). |
| After approval WooCommerce posts the key as JSON (`application/json`, 60-second timeout) to `callback_url`: `key_id`, `user_id`, `consumer_key`, `consumer_secret`, `key_permissions`. Keys start with `ck_` and `cs_`. "Your callback_url must respond with an HTTP 200 status. If the request fails or returns any other status, WooCommerce deletes the new key and shows the user an error instead of redirecting to return_url." | [auth], [wc-auth] | A refused callback leaves no key behind. Connect answers 200 only after it has sealed the key under a valid state. |
| The browser then returns to `return_url` with `success=1` and `user_id`; a refusal returns `success=0`. | [auth], [wc-auth] | The return carries the browser binding. The connection is created only when the browser that started the request comes back with the same state (section 7), so a store administrator who approves someone else's request gives that person nothing. |
| The `read` scope covers "View coupons, View customers, View orders and sales reports, View products"; there is no narrower scope. | [wc-auth] | The key can read more than Connect needs. The adapter calls only the orders and refunds routes (section 5). |
| The key is sent as HTTP Basic credentials over HTTPS. If the server strips the `Authorization` header, WooCommerce also accepts the key in the query string, which "isn't recommended because URLs end up in logs". Over HTTP, OAuth 1.0a signing is required. | [auth], [rest] | WB-2: HTTPS only and Basic only. A store that strips the header is reported as unsupported; the key never goes into a URL. |
| WordPress sends the key callback and webhook deliveries with its "safe" requests. They refuse loopback and private destinations (127/8, 10/8, 172.16/12, 192.168/16, 169.254/16, 100.64/10, multicast and reserved ranges, after DNS resolution), allow only ports 80, 443 and 8080, and skip the address check for the site's own host. The filters `http_request_host_is_external` and `http_allowed_safe_ports` change this. | [wp-http] | The callback and webhook addresses must be public HTTPS on port 443. Before 020 there is none. The owner check needs a tunnel, or a filter on the owner's own test site only (section 8). |

## 2. API, records, time, currency and history

| Fact | Source | Effect |
|---|---|---|
| `GET /wp-json/wc/v3/orders`:<br>• `per_page`: default 10, minimum 1, maximum 100<br>• `page` (from 1) and `offset`<br>• `after` and `before`: the published date<br>• `modified_after` and `modified_before`: the modified date<br>• `dates_are_gmt`: default false; true selects the UTC columns<br>• `orderby`: `date`, `id`, `include`, `title`, `slug`, `modified`<br>• `order`: `asc` or `desc`<br>• `status`: `any`, `trash` or an order status<br><br>The answer has `X-WP-Total` and `X-WP-TotalPages`, and `Link` with `next` and `prev`. | [crud], [orders], [rest] | Incremental reads use `modified_after` (UTC), `orderby=modified`, `order=asc` and `per_page=100`. |
| Under High-Performance Order Storage, whether the modified filters use the order's own modified time is not verified. An older WooCommerce that ignores `modified_after` is not detected by the API itself. | not verified | Each page is checked: an order older than the watermark marks the run `unsupported_store`, and nothing is posted from that page. The owner check confirms both. |
| An order has `id`, `parent_id`, `status`, `currency`, `total`, `date_created_gmt`, `date_modified_gmt`, `date_paid_gmt`, `date_completed_gmt`, `payment_method`, `transaction_id` and `refunds`. It also has the customer, billing, shipping, line items and metadata. The `_gmt` fields are derived from the site-time fields. Status is returned without the `wc-` prefix. | [orders] | The allowlist of section 5 keeps the first group only. |
| "Any decimal monetary amount, such as prices or totals, will be returned as strings with two decimal places." IDs are integers and dates are ISO 8601. | [rest] | Amounts are read exactly with the ledger's parser. Trailing zeros are accepted, so `1000.00` is 1,000 JPY. Extra non-zero digits are refused. |
| `refunds` inside an order lists `id`, `reason`, `total` (negative) and `total_tax`. `GET /wp-json/wc/v3/orders/<id>/refunds` gives each refund's `id`, `date_created_gmt`, `amount`, `reason`, `refunded_by` and `refunded_payment` ("If the payment was refunded via the API"). A refund can be deleted (`DELETE`, `force`). | [orders], [refunds] | The refund date comes from the refunds route, read only for orders whose `refunds` changed. A deleted refund is covered in section 4. |
| Paid statuses: `wc_get_is_paid_statuses()` returns `processing` and `completed` by default, through a filter a store can change. | [order-fns] | A sale needs `date_paid_gmt` and a status of `processing` or `completed`. A custom status is not posted and is reported as `unsupported`. |
| `payment_complete()` sets `date_paid` if it is empty and moves the order to `processing`, or to `completed` when the order needs no processing. `maybe_set_date_paid()` also sets `date_paid` when a status change reaches the "payment complete" status. | [order] | `date_paid_gmt` is WooCommerce's record that payment completed. |
| Cash on delivery: `process_payment()` moves the order to `processing` (or `on-hold` with a downloadable item) without `payment_complete()`. The gateway filters the "payment complete" status to `completed` for its own orders. | [cod], [order] | A COD order gets `date_paid` only when it is completed, so WooCommerce records no payment before completion. One link is not verified: whether the order's payment method is set before `process_payment()` runs, which decides whether the gateway's filter applies. The owner check confirms it. This changes WB-9 for WooCommerce: WC-1 (section 5). |
| No test flag exists in core: an order cannot be told apart as a test. | [orders] | Every paid order of a connected store counts. Section 8 covers the owner check. |
| History: the REST API reads every order the key's user can see. Nothing like Shopify's 60-day `read_orders` limit is documented. | [auth], [orders] | Backfill is bounded by Connect: the 009 runtime's backfill and section 6. |

## 3. Signatures and stable keys

| Fact | Source | Effect |
|---|---|---|
| `X-WC-Webhook-Signature` is `base64_encode(hash_hmac($algo, $payload, wp_specialchars_decode($secret, ENT_QUOTES), true))`. `$algo` is `sha256` unless a store filters `woocommerce_webhook_hash_algorithm`. `$payload` is the JSON body sent. | [wc-webhook] | Connect verifies the exact bytes received, with SHA-256 only. A store that changes the algorithm gets 401. |
| Connect issues the secret from letters and digits only, so the entity decoding cannot change it. | — | The secret is the same on both sides. |
| Other headers:<br>• `X-WC-Webhook-Source` (the site's home address)<br>• `-Topic`, `-Resource` and `-Event`<br>• `-ID` (the webhook)<br>• `-Delivery-ID` (random per delivery)<br><br>No timestamp is signed. | [wc-webhook] | The business key is the order ID and the refund ID, never the delivery ID. A replayed delivery can only ask for a fresh read (section 4). |
| If no secret is entered, the documentation says it "defaults to the current API user's consumer secret". The code that applies this was not found. | [hooks] | Connect never relies on it. The setup step asks for Connect's own secret. |
| The ping sent when a webhook is first saved as active is a form body `webhook_id=<id>` without a signature. | [hooks], [wc-webhook] | An unsigned body of exactly that form is answered 200 and recorded nothing. Anything else unsigned is refused. |

## 4. Ordering, duplicates, retries, pagination, backfill, deletion and revoked access

| Fact | Source | Effect |
|---|---|---|
| Topics: `order.created` (new order), `order.updated` (also a refund created or deleted), `order.deleted` (sent to trash) and `order.restored`. The payload is the order as the REST API gives it when the delivery is built; a deletion sends only `{"id": ...}`. | [wc-webhook] | Deliveries are hints. Connect reads the named order again and never maps the payload. |
| Deliveries are queued at the end of the request and sent asynchronously through Action Scheduler ("only schedule one webhook every 10 minutes"). One attempt per delivery was found in the code; retries of a failed scheduled action are not verified. 200 to 302 count as success. The webhook is disabled after more than 5 consecutive failures, a filterable number. | [webhook-fns], [wc-webhook], [hooks] | No order or delivery guarantee. The hourly read is the baseline (WB-1 as amended). The webhook only brings a read forward and may be absent. |
| Paging is by page number, so an order that changes between pages can move. | [crud] | The watermark advances only to the last fully read `date_modified_gmt`. The next run starts 10 minutes earlier and stored facts deduplicate. |
| A revoked key or a deleted user ends access; the exact error answer of a revoked key is not verified. | [auth] | Any 401 or 403 from the store moves the connection to `needs_reauth`, with the 021-A1 recovery guidance. |
| With scope `read`, Connect cannot delete its key. | [wc-auth] | At disconnect Connect destroys its sealed copy. The confirmation tells the person to revoke the key in WooCommerce (Settings, Advanced, REST API). |
| A refund can be deleted, and an order can be sent to trash, after Connect has posted it. | [refunds], [wc-webhook] | The fact is marked `deleted_at_source` and shown, and the ledger is not changed. This is the case of the open late-refund decision (D-136): the owner chooses between a documented manual correction and an automatic reversing entry under an approved accounting contract. |

## 5. Field allowlist, money and trust, identity and unsupported events

**Kept, per fact.**
- **For an order:** the order ID, `status`, `currency`, `total`, `date_paid_gmt`, `date_completed_gmt`, `date_modified_gmt`, and `payment_method` as the gateway key (1 to 64 characters).
- **For a refund:** the refund ID, its order, `amount` and `date_created_gmt`.

**Never kept:**
- `payment_method_title`, the customer, billing, shipping and line items;
- `transaction_id`, `reason`, `refunded_by` and metadata.

**Mapping into the B1.1 commerce facts.** Each order gives one fact of kind `sale` (reference `woocommerce:order:<id>`), and each refund gives one fact of kind `refund` (reference `woocommerce:refund:<id>`) whose parent is the order's sale. They are decided by `app.commerce.mapping.decide`, as for Shopify:

| WooCommerce state | Fact status | Outcome |
|---|---|---|
| `processing` or `completed` with `date_paid_gmt`, online gateway | `success` | `posted` (confirmed capture) under store authority. `held_authority` or `covered_elsewhere` as GP-04 assigns |
| The same with `bacs` or `cheque` | `success`, manual | `declared` (SH-5) |
| `cod`, in any state | `pending` | Held until the owner's answer to WC-1 below, then the option chosen |
| `pending`, `on-hold`, or `processing` without `date_paid_gmt` | `pending` | `pending`, read again |
| `failed`, or `cancelled` without `date_paid_gmt` | `failure` | `failed` |
| Any other status | `other` | `unsupported` |
| A refund of a posted or declared sale | `success` | `posted` (confirmed adjustment), or `declared` when the sale was declared |
| A refund of a sale not posted | `success` | `parent_unresolved`, or the parent's outcome where B1.1 follows it |

**Rules the table relies on:**
- **Cash on delivery** follows WC-1.
- **Sales are posted once.** A posted sale is never posted again: a later status (`cancelled`, `refunded`) changes nothing by itself, and only refunds adjust it.
- **Money.** The currency must be on the allowlist and the amount exact. A zero total moves no money.

**WC-1, cash on delivery (for the owner).** D-127 approved, for WooCommerce, that cash on delivery posts as declared revenue and is replaced once by a verified capture when the order is `completed` with a payment time (WB-9; [preparation](wave-b-preparation.md) section 1, item 7). WooCommerce's code records no payment for a COD order before completion (section 2). That rests on source code, not on documentation, and one link is confirmed only by the owner check.
- **Recommendation.** A COD order posts nothing before completion, and posts once as a confirmed capture when it is `completed` with `date_paid_gmt`.
  - No declared amount exists to replace, so nothing can be counted twice.
  - A COD order refused at the door never appears.
  - COD revenue appears only after delivery.
- **Alternative, the approved wording.** A COD order in `processing` posts as declared revenue, and at completion that declared sale is replaced once by a confirmed capture.
  - The 007 ledger cannot replace one sale by another today: `app/ledger/calculation.py` has no supersession.
  - It needs its own approved accounting contract, for example an audited correction that removes the declared sale in the same step as the capture posts.
  - A COD order cancelled before delivery needs the same removal.
- **Until the answer**, every COD fact is held as `pending` and nothing posts for it. The rest of the unit does not depend on WC-1.

**Identity.** Orders carry no Connect identifier. Store sales are client revenue evidence, as in B1.1, and attribution uses the existing 007-C and 008 paths unchanged.

**Explicit unsupported cases (reported, never guessed):**
- custom paid statuses;
- partial payments, deposits and subscriptions plugins;
- multi-currency plugins that change `currency` after payment;
- stores without `wc/v3`.

## 6. Quota, cost and fairness

No rate limit is documented: the store's own server answers.

Connect's bounds per run:
- 100 orders per page and at most 10 pages;
- refunds read only for orders whose `refunds` list changed, at most 100 refund reads;
- a 30-second timeout and a 4 MiB answer limit per request;
- redirects refused;
- the 009 runtime's turn and per-connection daily allocation.

**Synthetic estimate (measured in the fixture load test):**
- A run reads at most 1,000 orders in 10 requests, plus at most 100 refund reads.
- An hourly run therefore covers up to 24,000 changed orders a day per store.
- A larger backlog continues in the next run from the watermark.

## 7. Contract proposed for implementation

The smallest additive change against `main` at `4b898e4` (head `0045_whop_payments`). It reuses the B1.1 commerce boundary: `commerce_transactions`, `commerce_gateways`, GP-04's authority and the overlap confirmation in both orders (D-118 A1), and the store disconnect erasure (A4).

**API (all additive):**

| Change | Who |
|---|---|
| `ConnectInput.provider` adds `woocommerce` and `synthetic_woocommerce`. `account` is the store address. It is normalized to `https://host[/path]`, at most 128 characters, with no user information, query, fragment or port other than 443. | Owner or Admin session (existing) |
| The connect answer's authorization address is the store's `/wc-auth/v1/authorize`, with `app_name=Connect`, `scope=read`, `user_id=<state>`, `return_url` (Connect's page) and `callback_url` (the route below). | Owner or Admin session (existing) |
| `POST /connectors/woocommerce/keys` (new, public, 4 KiB body). It accepts the key only for an unexpired, unused state of provider `woocommerce`, with `key_permissions` = `read` and well-formed `ck_` and `cs_` values. It holds the sealed key on the request and answers 200. Anything else answers 400, so WooCommerce deletes the key. | Public, state bound |
| `GET /connectors/oauth/callback` (existing) also accepts WooCommerce's return (`success`, `user_id`). It checks the request's browser binding as for every OAuth callback. Only then is the connection created, with the held key as its access token, and the first read, under the address rules below, confirms the store. A refusal (`success=0`), a failed binding or an expired request destroys the held key. | Public, state and binding protected (existing) |
| `POST /connectors/webhooks/woocommerce/{connection_id}` (new, public, 512 KiB body). The connection ID is random and is no secret: the signature under the connection's own webhook secret authenticates. It checks the topic, queues a read of the named order, and answers 200, or 401 for a bad signature. The unsigned ping is answered 200. The alternative, one address routed by `X-WC-Webhook-Source`, fails whenever the store's home address differs from the address entered. | Public, HMAC verified |
| `PUT .../connections/{id}/woocommerce/webhook-secret` issues a new secret, shown once, and replaces the old one at once. The hourly reads cover the switch. `DELETE` turns the webhook off. Both are audited. | Owner or Admin session |
| `GET .../connections/{id}/commerce` and `PUT .../commerce/gateways` (existing) serve WooCommerce stores unchanged. | As B1.1 |

**Store address rules (WB-2), applied before every request.** The destination comes from the store's own address, so each rule guards against a request sent somewhere it should not go:
- HTTPS on port 443;
- every resolved address public (no loopback, private, link-local, shared or reserved range, for IPv4 and IPv6), and the connection made to the checked address;
- no redirects;
- bounded answer size and time.

The loopback exception exists only in the test harness's synthetic transport.

**Migration `00NN_woocommerce_commerce`** (disposable PostgreSQL only). The number is allocated when the branch's base is fixed: `0047` if A6.3's `0046` has merged by then.
1. The provider checks of `connector_connections`, `connector_webhook_deliveries` and `connector_deletion_requests` (`connector_oauth_transactions` has none) accept `woocommerce` and `synthetic_woocommerce`. The commerce partial unique index on `(provider, external_account_id)` includes them, so one store binds to at most one active connection.
2. `connector_token_secrets.valid_kind` adds `webhook_secret`. At most one live version per kind remains the rule.
3. `connector_oauth_transactions` gains the key held for a WooCommerce request: the five sealed-material columns of `connector_token_secrets`, all null or all set. They are cleared when the request is consumed or expires.
4. `commerce_transactions.valid_references` also accepts `^woocommerce:(order|refund):[1-9][0-9]{0,19}$`. Its outcomes add `deleted_at_source`, which holds no evidence.
5. `revenue_evidence.valid_intake` accepts `woocommerce`.
6. The data class registry, the table inventory test and a downgrade guard that refuses while WooCommerce rows exist.

No new table is needed:
- the request reuses `connector_oauth_transactions`, where `requested_account` holds the normalized address and the new columns hold the key until the browser returns;
- the secrets reuse `connector_token_secrets`.

**Settings:**
- `TRACKING_CONNECTOR_WOOCOMMERCE_ENABLED` (default `false`): registers the live adapter while its provider rules are current. Off is the kill switch for the connect flow, the key callback and the webhook.
- Provider rules `woocommerce.rest_api` and `woocommerce.webhooks` record this fact sheet, with a review date of 2027-06-06.
- Retention follows WB-10 (395 days) through the existing `TRACKING_COMMERCE_FACT_RETENTION_DAYS`.

**Interface (English and Arabic).**
- **Connect dialog.** It offers WooCommerce, with a store address field and its hint.
- **Store card.** It reuses the B1.1 card and its gateway authority, and adds:
  - an optional webhook step with the delivery address and Issue secret, naming the four order topics;
  - a disconnect confirmation that also says to revoke the key in WooCommerce.

**Tests (fixtures and disposable PostgreSQL only):**
- **Authorization:**
  - the authorize address;
  - the key callback: valid, expired, reused, wrong scope, malformed key, and another provider's state;
  - the browser's return: the binding of another session, a refusal, and a request whose browser never returns (the held key is destroyed at expiry).
- **Address rules:** `http`, a private or loopback address literal, a name that resolves to a private address, a redirect, another port, user information, an oversized answer and a timeout.
- **Reads:** the watermark, paging with overlap, an order older than the watermark (`unsupported_store`), and the refunds read.
- **Every row of the mapping table**, with cash on delivery held until WC-1 is answered, **plus:**
  - `1000.00` JPY;
  - an unsupported currency;
  - a refund deleted at the source, with the ledger unchanged.
- **Webhook:** a valid and a tampered signature, a wrong secret, a SHA-1 store, a missing header, the ping, a replaced secret and the body limit.
- **Store state and boundaries:**
  - 401 leads to `needs_reauth`;
  - disconnect erases the store's facts and recalculates attribution (A4);
  - GP-04's overlap confirmation in both orders;
  - tenant isolation and operation permissions;
  - the provider lists of the connector tests.

Every regression fails before its fix.

**No new dependency.** The adapter uses the standard library (`http.client` connected to the checked address with the store's name for TLS, `ssl`, `hmac`, `base64`, `json`, `decimal`) and the Spec 005 address helpers in `app.links.verification` (`is_global_address` and the DNS resolver over `dnspython`, approved by D-033 and pinned at 2.9.1).

## 8. Status

| Status | State on 2026-12-06 |
|---|---|
| Public documentation and source | Read and recorded above, with gaps marked "not verified". |
| Decisions | GP-04, WB-1 (amended), WB-2 and WB-10 are approved (D-127), and these facts do not change them.<br><br>WB-9 meets a fact that changes it for WooCommerce. WC-1 (section 5) goes to the owner with a recommendation and an alternative.<br><br>A refund or order deleted at the source waits for the owner's late-refund decision (D-136). Until then the ledger is not changed. |
| Local fixtures | Not built. They come with the implementation, when a pull-request slot is free. |
| Owner smoke check | Not performed. It needs:<br>• a WordPress site with WooCommerce at a public HTTPS address, through the owner's own tunnel, without a purchase;<br>• Connect's callback and webhook reachable from that site: a public tunnel, or a filter on the owner's test site (`http_request_host_is_external`). Never a change to a customer site;<br>• synthetic orders only, since WooCommerce has no test flag.<br><br>A live-check guide is written with the implementation. |
| Customer access | Not approved. Needs public HTTPS hosting (020) and the legal texts. |
| Production | Not verified (020, 019). |
