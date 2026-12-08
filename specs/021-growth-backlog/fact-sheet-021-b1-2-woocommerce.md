# Spec 021-B1.2: WooCommerce fact sheet and contract

Research date: 2026-12-06, Africa/Cairo. Prepared under D-120 and D-136 on `codex/spec-021b12-woocommerce`, from `main` at `4b898e4`, for the unit approved by D-127 (GP-04, GP-05, WB-1 as amended, WB-2, WB-9 and WB-10; [Wave B preparation](wave-b-preparation.md), sections 1, 11 and 12). This is the eight-point fact sheet that the [provider readiness register](provider-readiness.md#required-provider-fact-sheet-before-coding-a-new-adapter) requires before an adapter is coded, with the contract proposed against the actual base.

**Status:** contract for implementation, updated on 2026-12-08 under D-141.
- **WC-1 answered.** D-141 (3) answers WC-1 (section 5).
- **Base moved.** The base moved from `4b898e4` (`0045_whop_payments`) to `main` at `27d5838` (head `0048_kept_funnel_reports`) with the Wave A closure of PR 52 merged in (the stack is stated in the pull request). The migration is `0049_woocommerce_commerce`.
- **Facts re-read.** On 2026-12-08 the eight facts the contract depends on were read again from the same sources, and three controller facts were added (section 2):
  - the authorize parameters;
  - the key callback and its 200 rule;
  - the return with `success` and `user_id`;
  - Basic authentication over HTTPS;
  - the webhook signature;
  - the cash-on-delivery paid date;
  - the date filters;
  - the five-failure rule.

  All eight are unchanged.
- **Departures.** Section 7 records where the built contract departs from the first proposal, each with its reason.
- **Merge review (2026-12-08, D-131).** Claude's review ([merge review](merge-review-021-b1-2-woocommerce.md)) corrected two findings:
  - R053-01: one deadline now bounds every step of a request (section 6).
  - R053-02: a store on WordPress's post storage sorts orders by its local time. The reads therefore no longer rely on the order of a list (sections 2 and 4). The sources added for it are [wp-query] and [hpos-query].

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
- [wp-query]: WordPress `src/wp-includes/class-wp-query.php` on [wordpress-develop](https://raw.githubusercontent.com/WordPress/wordpress-develop/trunk/src/wp-includes/class-wp-query.php), read 2026-12-08 in the merge review
- [hpos-query]: WooCommerce `src/Internal/DataStores/Orders/OrdersTableQuery.php` on the same repository, read 2026-12-08 in the merge review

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
| `modified_after` and `modified_before` become a WordPress date query with no `inclusive` flag, so both are strict (`>` and `<`), at whole seconds. `orderby=modified` is extended to `modified ID` "for consistency with pagination". `status=any` becomes WordPress's `any`, which leaves out statuses excluded from search (the trash); `status=trash` reads trashed orders. (Controller source read 2026-12-08.) | [crud], [orders] | Reads advance on a time anchor, not on page numbers (section 4). The trash is read separately (section 4). |
| Under High-Performance Order Storage, whether the modified filters use the order's own modified time, and whether `any` leaves out the trash in the same way, are not verified. An older WooCommerce that ignores `modified_after` is not detected by the API itself. | not verified | Each answer is checked: an order modified outside the window read ends the read with `unsupported_store`, and nothing is stored from that answer. The owner check confirms both. |
| The sort order differs by storage:<br>• WordPress's post storage sorts `modified ID` as `post_modified` (the site's local time), then `ID`, while the filters with `dates_are_gmt` use `post_modified_gmt`.<br>• High-Performance Order Storage sorts by `date_updated_gmt`, then `id`.<br>When a site's clocks go back, an hour of local times repeats. A list sorted by local time is then not in UTC order; Cairo's 23:00 to 24:00 repeats each October. One UTC second is one local second, so both storages sort the orders of one second by ID. (Merge review, 2026-12-08.) | [crud], [wp-query], [hpos-query] | Connect does not rely on the order of a list (section 4, R053-02). |
| An order has `id`, `parent_id`, `status`, `currency`, `total`, `date_created_gmt`, `date_modified_gmt`, `date_paid_gmt`, `date_completed_gmt`, `payment_method`, `transaction_id` and `refunds`. It also has the customer, billing, shipping, line items and metadata. The `_gmt` fields are derived from the site-time fields. Status is returned without the `wc-` prefix. | [orders] | The allowlist of section 5 keeps the first group only. |
| "Any decimal monetary amount, such as prices or totals, will be returned as strings with two decimal places." IDs are integers and dates are ISO 8601. | [rest] | Amounts are read exactly with the ledger's parser. Trailing zeros are accepted, so `1000.00` is 1,000 JPY. Extra non-zero digits are refused. |
| `refunds` inside an order lists `id`, `reason`, `total` (negative) and `total_tax`. `GET /wp-json/wc/v3/orders/<id>/refunds` gives each refund's `id`, `date_created_gmt`, `amount`, `reason`, `refunded_by` and `refunded_payment` ("If the payment was refunded via the API"). A refund can be deleted (`DELETE`, `force`). | [orders], [refunds] | The refund date comes from the refunds route, read only for orders whose `refunds` changed. A deleted refund is covered in section 4. |
| Paid statuses: `wc_get_is_paid_statuses()` returns `processing` and `completed` by default, through a filter a store can change. | [order-fns] | A sale needs `date_paid_gmt` and a status of `processing` or `completed`. A custom status is not posted and is reported as `unsupported`. |
| `payment_complete()` sets `date_paid` if it is empty and moves the order to `processing`, or to `completed` when the order needs no processing. `maybe_set_date_paid()` also sets `date_paid` when a status change reaches the "payment complete" status. | [order] | `date_paid_gmt` is WooCommerce's record that payment completed. |
| Cash on delivery: `process_payment()` moves the order to `processing` (or `on-hold` with a downloadable item) without `payment_complete()`. The gateway filters the "payment complete" status to `completed` for its own orders. | [cod], [order] | A COD order gets `date_paid` only when it is completed, so WooCommerce records no payment before completion. One link is not verified: whether the order's payment method is set before `process_payment()` runs, which decides whether the gateway's filter applies. The owner check confirms it. D-141 (3) answers WC-1 (section 5): a COD order posts only when it is `completed` with `date_paid_gmt`. |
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
| Paging is by page number, so an order modified between two pages moves to the end of the list. Every later order then shifts one place, and the next page skips one. | [crud] | Connect never pages by number and never relies on the order of a list (section 2). Each request reads the orders modified in a window of whole seconds, `modified_after` one second before its start and `modified_before` its end (merge review R053-02):<br>• An answer of fewer than 100 orders is the whole window, whatever its order. Its orders are read in UTC then ID order.<br>• A full answer may not be the whole window, so nothing of it is kept. A shorter window from the same start is read next: up to the latest second the answer held when it was in UTC order, otherwise half the window.<br>• A second holding 100 orders or more is read alone, by `offset`. A page cut short by its refund reads continues with the rest of its last order's second, read alone the same way.<br>• A run ends at the time it started, and the watermark advances only to the end of the last window read whole.<br>• The runtime's one-day overlap reads the last day again, and stored facts deduplicate. |
| A revoked key or a deleted user ends access; the exact error answer of a revoked key is not verified. | [auth] | Any 401 or 403 from the store moves the connection to `reconnect_required`, with the 021-A1 recovery guidance. |
| With scope `read`, Connect cannot delete its key. | [wc-auth] | At disconnect Connect destroys its sealed copy. The confirmation tells the person to revoke the key in WooCommerce (Settings, Advanced, REST API). |
| A refund can be deleted, and an order can be sent to trash, after Connect has posted it. | [refunds], [wc-webhook] | The fact's `source_deleted_at` is set, the store card counts it, and the ledger is not changed. This follows D-138 4.3 as approved for a refund that fails after it succeeded: the posted evidence stays, the card names the later change, and a correction route is a later addition.<br><br>A deleted refund is found when its order is read again: the order's embedded `refunds` list no longer names it. A trashed order is found by one read per run with `status=trash` over the same window. Whether trashing changes `date_modified_gmt` is not verified, and the owner check confirms it. A fact deleted before it posted never posts. An order restored from the trash clears the mark when it is read again. |

## 5. Field allowlist, money and trust, identity and unsupported events

**Kept, per fact.**
- **For an order:** the order ID, `status`, `currency`, `total`, `date_paid_gmt`, `date_created_gmt`, `date_modified_gmt`, `payment_method` as the gateway key (1 to 64 characters), and the IDs listed in `refunds` (to notice a refund deleted at the source). `date_completed_gmt` is not read: completion is the `completed` status.
- **For a refund:** the refund ID, its order, `amount` and `date_created_gmt`.

**Never kept:**
- `payment_method_title`, the customer, billing, shipping and line items;
- `transaction_id`, `reason`, `refunded_by` and metadata.

**Mapping into the B1.1 commerce facts.** Each order gives one fact of kind `sale` (reference `woocommerce:order:<id>`), and each refund gives one fact of kind `refund` (reference `woocommerce:refund:<id>`) whose parent is the order's sale. They are decided by `app.commerce.mapping.decide`, as for Shopify:

| WooCommerce state | Fact status | Outcome |
|---|---|---|
| `processing` or `completed` with `date_paid_gmt`, online gateway | `success` | `posted` (confirmed capture) under store authority. `held_authority` or `covered_elsewhere` as GP-04 assigns |
| The same with `bacs` or `cheque` | `success`, manual | `declared` (SH-5) |
| `cod`, `completed` with `date_paid_gmt` | `success` | `posted` (confirmed capture) under store authority, as an online gateway (D-141 (3)) |
| `cod`, `pending`, `on-hold` or `processing` (with or without `date_paid_gmt`), or `completed` without `date_paid_gmt` | `pending` | `pending`, read again; nothing posts (D-141 (3)). A `cod` order that is `failed`, `cancelled` or `refunded` follows the general rows below |
| `pending`, `on-hold`, or `processing` without `date_paid_gmt` | `pending` | `pending`, read again |
| `failed`, or `cancelled` without `date_paid_gmt` | `failure` | `failed` |
| `completed` without `date_paid_gmt`, any gateway but `cod` | `other` | `unsupported` (a paid status without a payment time) |
| `refunded`, and any other status | `other` | `unsupported`. An order first read after a full refund posts neither its sale nor its refunds, and the card counts it under Not counted. An order read earlier as paid keeps its posted sale, and its refunds post against it |
| No `payment_method`, or one that is not 1 to 64 letters, digits, `_`, `-` or `.` | `other`, gateway `none` | `unsupported`, whatever the gateway's authority |
| A refund of a posted or declared sale | `success` | `posted` (confirmed adjustment), or `declared` when the sale was declared |
| A refund of a sale not posted | `success` | `parent_unresolved`, or the parent's outcome where B1.1 follows it |

**Rules the table relies on:**
- **Cash on delivery** follows D-141 (3) (WC-1 below).
- **Where the rules live.** The WooCommerce state is mapped to a fact's kind, status and manual flag where the order is read (`app/commerce/woocommerce_api.py`). `app.commerce.mapping.decide` is unchanged, so held facts decided again from their stored rows follow the same rules, and Shopify keeps SH-5 until B1.F (D-141 (3)).
- **Sales are posted once.** A posted sale is never posted again: a later status (`cancelled`, `refunded`) changes nothing by itself, and only refunds adjust it.
- **Money.** The currency must be on the allowlist and the amount exact. A zero total moves no money.

**WC-1, cash on delivery: answered by D-141 (3) on 2026-12-08, with the recommendation below.** A COD order posts nothing until it is `completed` with `date_paid_gmt`. It then posts once as a confirmed capture, and an order cancelled or refused before that posts nothing. Bank transfers and cheques stay declared. The question as it was put follows.

D-127 approved, for WooCommerce, that cash on delivery posts as declared revenue and is replaced once by a verified capture when the order is `completed` with a payment time (WB-9; [preparation](wave-b-preparation.md) section 1, item 7). WooCommerce's code records no payment for a COD order before completion (section 2). That rests on source code, not on documentation, and one link is confirmed only by the owner check.
- **Recommendation.** A COD order posts nothing before completion, and posts once as a confirmed capture when it is `completed` with `date_paid_gmt`.
  - No declared amount exists to replace, so nothing can be counted twice.
  - A COD order refused at the door never appears.
  - COD revenue appears only after delivery.
- **Alternative, the approved wording.** A COD order in `processing` posts as declared revenue, and at completion that declared sale is replaced once by a confirmed capture.
  - The 007 ledger cannot replace one sale by another today: `app/ledger/calculation.py` has no supersession.
  - It needs its own approved accounting contract, for example an audited correction that removes the declared sale in the same step as the capture posts.
  - A COD order cancelled before delivery needs the same removal.
- **Before the answer**, every COD fact would have been held as `pending`. The answer made that unnecessary.

**Identity.** Orders carry no Connect identifier. Store sales are client revenue evidence, as in B1.1, and attribution uses the existing 007-C and 008 paths unchanged.

**Explicit unsupported cases (reported, never guessed):**
- custom paid statuses;
- partial payments, deposits and subscriptions plugins;
- multi-currency plugins that change `currency` after payment;
- stores without `wc/v3`.

## 6. Quota, cost and fairness

No rate limit is documented: the store's own server answers.

Connect's bounds:
- **Per page:**
  - one list of at most 100 orders. An answer of 100 orders keeps nothing and shortens the window (section 4);
  - the refunds of each order whose embedded `refunds` list is not empty, at most 20 refund reads. The adapter keeps no state, so it cannot know which lists changed;
  - 90 seconds. When the refund reads or the time run out, the page ends at the last order, in UTC then ID order, whose refunds were all read. The next page reads the rest of that order's second, then the rest of the window.
- **Per run:** at most 15 order requests, full answers included, then the trash read. The first design read 10 pages of 100; a full answer now keeps nothing and is read again shorter, so 15 requests read about as many orders (merge review R053-02). A run that stops at 15 ends at the start of the window it would read next. The next hourly run continues from there, after the runtime's one-day overlap.
- **Per request:**
  - a 30-second limit for the whole request, connection and reading together. Connecting, the TLS handshake and every read of the answer wait only for what is left of it, so a store that sends one byte at a time is refused at the deadline (merge review R053-01);
  - a 4 MiB answer limit, counted as the bytes arrive, whatever `Content-Length` says;
  - redirects refused.

  One page therefore stays under two minutes, inside the runtime's five-minute run lease.
- **From the runtime:** the 009 turn and the per-connection daily allocation.

**Estimate:**
- A run reads at most 15 windows of at most 99 orders each, plus at most 300 refund reads. With its full answers read again shorter, that is about 1,000 changed orders.
- Because the one-day overlap reads the last day again, an hourly run keeps up with a store whose orders change fewer than about 1,000 times a day.
  - The merge review measured this on synthetic stores, with changes spread at random: every run kept up at 900 a day, 31 of 40 at 1,000, and 11 of 40 at 1,100.
  - The unit test case is 900 a day, evenly spread.
  - A store above that never moves its watermark past the overlap, because each hourly run reads the same day again (observation O-2 of the merge review).
- A larger backlog continues in the next run from the watermark, and the store card's coverage shows how far reads have reached.

## 7. Contract for implementation

The smallest additive change against `main` at `27d5838` (head `0048_kept_funnel_reports`). It reuses the B1.1 commerce boundary:
- `commerce_transactions` and `commerce_gateways`;
- GP-04's authority and the overlap confirmation in both orders (D-118 A1);
- the store disconnect erasure (A4).

**API (all additive):**

| Change | Who |
|---|---|
| `ConnectInput.provider` adds `woocommerce` and `synthetic_woocommerce`. `account` is the store address. It is normalized to `https://host[/path]`, at most 128 characters, and refused when it has user information, a query, a fragment or a port other than 443. The catalog's `requirements.account` adds `store_url`. | Owner or Admin session (existing) |
| The connect answer's authorization address is the store's `/wc-auth/v1/authorize`, with `app_name=Connect`, `scope=read`, `user_id=<state>`, `return_url` (the callback route) and `callback_url` (the key route below). | Owner or Admin session (existing) |
| `POST /connectors/woocommerce/keys` (new, public, 4 KiB body). It accepts the key only for an unexpired, unused request of a key-delivery provider, under a row lock, and only once. `key_permissions` must be `read`, and the `ck_` and `cs_` values well formed. It seals the key to that request and answers 200 only after the commit. Anything else answers 400, so WooCommerce deletes the key, and the route answers 404 while the provider is not registered (the setting is off). | Public, state bound |
| `GET /connectors/oauth/callback` (existing) also accepts WooCommerce's return (`success`, `user_id`).<br>• A key-delivery request completes only through `success` and `user_id`, and every other provider's only through `code` and `state`.<br>• It checks the request's browser binding as for every OAuth callback, and only then is the connection created, with the held key as its access token.<br>• The first read, under the address rules below, confirms the store.<br>• A refusal (`success=0`), a failed binding or a missing key consumes the request and destroys the held key in a committed step before the callback answers. The worker's connector pass destroys the key of a request that expires unused. | Public, state and binding protected (existing) |
| `POST /connectors/webhooks/woocommerce/{connection_id}` (new, public, 512 KiB body). The connection ID is random and is no secret: the signature under the connection's own webhook secret authenticates. A verified order topic brings the orders stream's incremental run forward through the 009 webhook path (an open run absorbs it), and the route answers 200. A bad signature answers 401, and the unsigned ping 200. Reading only the named order is not built: the incremental run reads it with every other changed order. The alternative, one address routed by `X-WC-Webhook-Source`, fails whenever the store's home address differs from the address entered. The generic `/connectors/webhooks/{provider}` refuses WooCommerce deliveries. | Public, HMAC verified |
| `PUT .../connections/{id}/woocommerce/webhook-secret` issues a new secret, shown once, and replaces the old one at once; the hourly reads cover the switch. `DELETE` turns the webhook off. Both are audited, as `connector.webhook_secret_issued` and `connector.webhook_secret_removed` (the audit action column holds at most 32 characters). The secret does not survive a reconnect: a reconnect destroys every secret of the connection, as it does today, and the card asks for a new one. | Owner or Admin session |
| `GET .../connections/{id}/commerce` (existing) serves WooCommerce stores, adds `deleted_at_source` (the count of facts deleted in the store after Connect read them) and states whether the webhook secret is set. `PUT .../commerce/gateways` (existing) serves them unchanged. | As B1.1 |

**Store address rules (WB-2), applied before every request.** The destination comes from the store's own address, so each rule guards against a request sent somewhere it should not go:
- HTTPS on port 443;
- every A and AAAA answer public: no loopback, private, link-local, shared or reserved range, for IPv4, IPv6 and IPv4-mapped IPv6;
- the connection made to the checked address, with the store's name for SNI and for the certificate check;
- no redirects;
- the per-request bounds of section 6.

The loopback exception exists only in the test harness's synthetic transport. The unit tests also run the live client over TLS against a local server with a test certificate authority (the pinned address, SNI and certificate name, redirects, bounds and timeouts); a real store over the public internet is left to the owner check.

The normalization rules are shared as test vectors, `contracts/woocommerce-store-addresses.json`, read by the backend tests and by the connect dialog's unit tests.

**Migration `0049_woocommerce_commerce`** (disposable PostgreSQL only):
1. The provider checks of `connector_connections`, `connector_webhook_deliveries` and `connector_deletion_requests` accept `woocommerce` and `synthetic_woocommerce` (`connector_oauth_transactions` has none). The live-store partial unique index on `(provider, external_account_id)` includes them, so one store binds to at most one active connection.
2. `connector_token_secrets.valid_kind` adds `webhook_signing`, the key context's existing name for a webhook secret. At most one live version per kind remains the rule.
3. `connector_oauth_transactions` gains the key held for a WooCommerce request: the five sealed-material columns of `connector_token_secrets`, all null or all set. They are cleared when the request is consumed or expires. The runtime role gets `UPDATE` on those five columns only.
4. `commerce_transactions`:
   - `valid_references` also accepts `^woocommerce:(order|refund):[1-9][0-9]{0,19}$`, one family per row;
   - a nullable `source_deleted_at` is added.

   An outcome cannot carry the deletion, because `posted_evidence` ties a posted outcome to its evidence and the evidence stays.
5. `revenue_evidence.valid_intake` accepts `woocommerce`.
6. A downgrade guard refuses while WooCommerce rows exist. The data class registry and the table inventory test are updated.

No new table is needed:
- the request reuses `connector_oauth_transactions`, where `requested_account` holds the normalized address and the new columns hold the key until the browser returns;
- the secrets reuse `connector_token_secrets`.

**Commerce profiles.** The B1.1 store code becomes provider-neutral through one profile per store provider. A profile gives:
- the intake (`shopify` or `woocommerce`);
- the source account (`shopify:<shop ID>`, `woocommerce:<host[/path]>`);
- the reference family;
- the account attribute.

Disconnect erasure uses the connection's own intake. The Shopify compliance receiver and its `commerce_privacy_requests` stay Shopify-only. This refactor is its own commit, with the Shopify suites unchanged.

**Settings:**
- `TRACKING_CONNECTOR_WOOCOMMERCE_ENABLED` (default `false`): registers the live adapter while its provider rules are current. Off is the kill switch for the connect flow, the key callback and the webhook.
- Provider rules `woocommerce.rest_api` and `woocommerce.webhooks` record this fact sheet, with a review date of 2027-06-06.
- Retention follows WB-10 (395 days) through the existing `TRACKING_COMMERCE_FACT_RETENTION_DAYS`.
- `callback_url` is built from the origin of the existing `TRACKING_CONNECTOR_REDIRECT_URI`, and `return_url` is that address itself. A live store's server must reach both over public HTTPS, which the owner check provides with a tunnel (section 8).

**Interface (English and Arabic).**
- **Connect dialog.** It offers WooCommerce, with a store address field and its hint.
- **Store card.** It reuses the B1.1 card and its gateway authority, and adds:
  - an optional webhook step (Set up the webhook, Issue a new secret, Turn off the webhook) that shows the secret once with the delivery address and the four order topics;
  - a disconnect confirmation that also says to revoke the key in WooCommerce;
  - the count of facts deleted in the store after Connect read them, without amounts or identifiers;
  - a line under the `cod` method that says when it counts, and bank transfers and cheques named as declared.

**Tests (fixtures and disposable PostgreSQL only):**
- **Authorization:**
  - the authorize address;
  - the key callback: valid, expired, reused, wrong scope, malformed key, and another provider's state;
  - the browser's return: the binding of another session, a refusal, and a request whose browser never returns (the held key is destroyed at expiry);
  - the callback's shape against the capability, both ways: a WooCommerce request through `code`, and a code provider's request through `success` and `user_id`.
- **Address rules:** `http`, a private or loopback address literal, a name that resolves to a private address, a redirect, another port, user information, an oversized answer and a timeout.
- **Reads:**
  - the watermark, and windows of time:
    - a full answer that shortens the window;
    - a second holding more than one answer;
    - a store that sorts by its local time across the hour its clocks repeat (R053-02);
    - the run's request bound, and a run that keeps up with 900 changed orders a day;
  - an order modified between two pages, which page numbers would skip;
  - an order outside the window read (`unsupported_store`);
  - the refunds read and its bounds;
  - the trash read.
- **Every row of the mapping table**, with cash on delivery under D-141 (3), **plus:**
  - `1000.00` JPY;
  - an unsupported currency;
  - a refund deleted at the source and an order sent to the trash, with the ledger unchanged, and a held fact deleted before it posted, which never posts.
- **Webhook:** a valid and a tampered signature, a wrong secret, a SHA-1 store, a missing header, the ping, a replaced secret, a reconnect that destroys the secret, the body limit, and the generic route that refuses WooCommerce.
- **Store state and boundaries:**
  - 401 or 403 leads to `reconnect_required`;
  - disconnect erases the store's facts and recalculates attribution (A4), with a Shopify and a WooCommerce store on the same client, each erasing only its own evidence;
  - GP-04's overlap confirmation in both orders;
  - tenant isolation and operation permissions;
  - the provider lists of the connector tests.

Every regression fails before its fix.

**No new dependency.** The adapter uses the standard library (`http.client` connected to the checked address with the store's name for TLS, `ssl`, `hmac`, `base64`, `json`, `decimal`) and the Spec 005 address helpers in `app.links.verification` (`is_global_address` and the DNS resolver over `dnspython`, approved by D-033 and pinned at 2.9.1).

## 8. Status

| Status | State on 2026-12-08 |
|---|---|
| Public documentation and source | Read on 2026-12-06 and again on 2026-12-08, and recorded above, with gaps marked "not verified". |
| Decisions | GP-04, WB-1 (amended), WB-2 and WB-10 are approved (D-127), and these facts do not change them.<br><br>WC-1 is answered by D-141 (3), which amends WB-9: a cash-on-delivery order posts only when it is `completed` with `date_paid_gmt`.<br><br>A refund or order deleted at the source follows D-138 4.3 as approved: the posted evidence stays, and the card names the later change. |
| Local fixtures | Built with the implementation on `codex/spec-021b12-woocommerce` (see the [evidence](evidence-021-b1-2-woocommerce.md)). |
| Owner smoke check | Not performed. It needs:<br>• a WordPress site with WooCommerce at a public HTTPS address, through the owner's own tunnel, without a purchase;<br>• Connect's callback and webhook reachable from that site: a public tunnel, or a filter on the owner's test site (`http_request_host_is_external`). Never a change to a customer site;<br>• synthetic orders only, since WooCommerce has no test flag.<br><br>The steps are in the [live-check guide](../../docs/engineering/live-checks/woocommerce.md). |
| Customer access | Not approved. Needs public HTTPS hosting (020) and the legal texts. |
| Production | Not verified (020, 019). |
