# Spec 021-B2.1: Salla fact sheet and contract

Research date: 2026-12-06, Africa/Cairo; every page read again on 2026-12-08. Prepared under D-120 and D-136 on `codex/spec-021b21-salla`, from `main` at `4b898e4`, for the unit approved by D-127 (GP-04, WB-3, WB-9 and WB-10; [Wave B preparation](wave-b-preparation.md), sections 2, 11 and 12). This is the eight-point fact sheet that the [provider readiness register](provider-readiness.md#required-provider-fact-sheet-before-coding-a-new-adapter) requires before any code.

**Status:** answered and in implementation. D-141 (4) answers both facts that changed approved decisions (section 8):
- **SA-1**, how a store is bound to a client (WB-3): Custom Mode now, for the owner's demo store only, with Connect's one-time state. Easy Mode is decided with Spec 020.
- **SA-2**, money that Salla does not document: posting is gated. Every live order is recorded as unconfirmed and posts nothing until the owner approves a mapping from the demo-store experiment, and the gate opens only through one reviewed pull request.

Cash on delivery follows D-141 (3), the answer to WooCommerce's WC-1: an order posts nothing until the store records the collected amount as paid. Salla's paid signal is part of SA-2's experiment.

**Base.** The branch is stacked on B1.2 ([PR 53](https://github.com/nebo23/tracking_sys/pull/53), head `5d1ea2e`, migration `0049_woocommerce_commerce`), whose provider-neutral commerce profiles it extends. Its migration is `0050_salla_commerce`.

**Corrections of 2026-12-08** (section 9 lists them): the list of orders carries no update time; the status's `customized` object is not a flag; the app's scopes are set in the Partners portal; and the reader, the backfill and the deletion rule follow from those facts.

**Method:**
- Every fact comes from Salla's developer documentation at docs.salla.dev, read on 2026-12-06.
- Where two Salla pages disagree, both are cited and the stricter reading is used.
- The reading tool summarized parts of two API reference pages ([orders] and [order]). Those facts were marked "(summary)". On 2026-12-08 every page was read again word for word from its Markdown source (`https://docs.salla.dev/<page>.md`), and section 9 records what that changed.
- No Salla Partners account, app, store, token, webhook or live call was used. "Not verified" means the pages read do not state the fact.

**Sources** (all read 2026-12-06 and again 2026-12-08):
- [auth]: [Authorization](https://docs.salla.dev/authorization.md)
- [hooks]: [Webhooks](https://docs.salla.dev/webhooks.md)
- [order-events]: [Order events](https://docs.salla.dev/webhook-events/orders.md)
- [order-fn]: [Order events of App Functions](https://docs.salla.dev/app-fuctions/events-order.md)
- [app-events]: [App events](https://docs.salla.dev/doc-421413.md), also at [partner-apis/app-events](https://docs.salla.dev/partner-apis/app-events.md)
- [rate]: [Rate limiting](https://docs.salla.dev/rate-limiting.md)
- [orders]: [List Orders](https://docs.salla.dev/api-5394146.md) (partly summary)
- [order]: [Order Details](https://docs.salla.dev/api-5394147.md) (partly summary)
- [statuses]: [List Order Statuses](https://docs.salla.dev/api-5394150.md)
- [histories]: [List Order Histories](https://docs.salla.dev/api-5394162.md)
- [methods]: [Available Payment Methods](https://docs.salla.dev/api-5394164.md)
- [transactions]: [List Transactions](https://docs.salla.dev/api-8382471.md)
- [store]: [Store Information](https://docs.salla.dev/merchants/store-info.md)

**Selected product:** the Salla Merchant API at `https://api.salla.dev/admin/v2`, with OAuth 2.0 tokens from `https://accounts.salla.sa/oauth2/token`, and the order webhooks with the Signature strategy.

## 1. Eligibility, ownership, consent and credentials

- **App and test store.** A Salla Partners account creates the app. [auth] advises: "Generate a demo store, so no sensitive data is compromised." The steps to create a demo store are on salla.dev, outside the documentation site, and were not read. App events carry `store_type`, which is `development`, `demo` or `live` [app-events].
- **Easy Mode** [auth], [app-events]:
  - Salla delivers the tokens to the app's webhook address in the event `app.store.authorize`. Its payload is `merchant`, `created_at` and `data`, with `access_token`, `expires`, `refresh_token`, `scope` and `token_type`.
  - [auth]: "Easy Mode is the only way allowed for published apps on the Salla App Store".
  - The merchant installs from `https://s.salla.sa/apps/install/{app-id}`. [hooks]: "You will be redirected to the store dashboard page where you can authorize App accessibility."
  - **Not stated on any page read:** a parameter that carries the app's own state or reference through the installation. The token event carries none.
- **Custom Mode** [auth]. The usual redirect: the authorization request carries `state`, and the callback receives `code`, `scope` and `state`. [auth] presents it for testing; a published app must use Easy Mode.
- **Scopes:**
  - orders: "`orders.read` - Orders Read Only" [orders];
  - transactions: `transactions.read` [transactions];
  - refresh tokens need `offline_access`: "If you want to generate the refresh token, set the scope value as `offline_access`" [auth];
  - `GET /store/info`: its page shows only `offline_access` [store];
  - the app's scopes are chosen in the Partners portal ("App Scopes Setup"), and the callback returns them as `scope={app-scopes}+offline_access` [auth]. The authorization request therefore asks for `offline_access`, and Connect checks the granted scopes.
- **Tokens** [auth]:
  - "Access tokens expire after 2 weeks (14 days)." A refresh token "lasts for 1 month".
  - "Refresh tokens are single-use only, meaning they become invalid after the first use." Reusing one invalidates it and revokes every access token obtained with it, and the merchant must reinstall the app. The page recommends a mutex.
  - The code exchange and the refresh are POSTs to `/oauth2/token`. Their bodies are not shown, because the page's schema did not render. The usual OAuth 2.0 form parameters are expected and are confirmed in the owner's check before the live adapter is enabled.
  - The expiry is ambiguous. For Easy Mode, `expires` is "returned as a unix timestamp value"; the Custom Mode notes say "returned as `seconds` timestamp value", its example (`1209599`) is a number of seconds, and the refresh answer names the field `expires_in`. The adapter therefore takes neither value: an access token is treated as valid for 7 days from its grant, half the documented lifetime.
- **Uninstall and revocation.**
  - `app.uninstalled` carries `data.uninstallation_date` and `refunded` [app-events].
  - [auth] describes revoking access "by disconnecting the App from the dashboard on Salla Partners."
  - The answer to a revoked token is not stated; the only 401 example concerns a missing scope.
- **Ownership proof.**
  - Under Custom Mode, a store user approves the authorization in Salla. Connect's one-time `state` ties that approval to the Connect client and browser that started it, as in Shopify's B1.1 flow.
  - Under Easy Mode no such tie exists (SA-1).

## 2. API, records, time, currency and history

- **List orders** [orders]: `GET /orders`.
  - Parameters:
    - `page`;
    - `from_date` and `to_date` (`yyyy-mm-dd`, on the creation date);
    - `status` (an array of status IDs, not slugs);
    - `sort_by` (`id`, `total`, `updated_at` or `created_at`, with `-asc` or `-desc`);
    - `payment_method`, `keyword`, `source` and others.
  - **No filter on the update time.** `updated_at` is only a sort key.
  - **No update time in the list.** A listed order carries `id`, `reference_id`, `total`, `date`, `status`, `payment_method`, `payment_methods`, `is_pending_payment`, `payment_actions`, `items` and `customer`, among others. The `updated_at` of the example belongs to its customer. Only the order's details give the order's own `updated_at`.
  - "Retrieve pages sequentially" and "Do not skip pages. Requesting a page out of sequence (for example, jumping directly to `page=10`) will return an empty response."
  - `per_page` is not among the listed parameters, but the guidelines say "Use the maximum page size by setting `per_page=30`". This replaces the 60 of the Wave B preparation.
  - Pages are read in order, and "Complete pagination within 15 minutes." The page also describes a 15-minute cache of answers (summary).
- **Order details** [order]:
  - `GET /orders/{order_id}` with `format=light`, which the page marks required.
  - "Starting 1st of September, 2026 the legacy expanded response will no longer be supported".
- **Statuses** [statuses]:
  - `GET /orders/statuses`. The slugs are `payment_pending`, `waiting_for_payment_confirmation`, `payment_failed`, `in_progress`, `under_review`, `completed`, `delivering`, `delivered`, `shipped`, `canceled`, `restored` and `restoring`.
  - Only `completed` speaks of payment: "Order has been successfully paid for and delivered to the customer". **No status names a refund.**
  - A status's `type` is `original` ("Original order statuses by Salla") or `custom` ("Custom order statuses, created by the Merchant"), and a custom status has a `parent`. On an order, `status.customized` is an object with `id` and `name`, present on original statuses too: it is not a flag. Connect treats an order whose slug is not one of the twelve above as unsupported.
- **Order fields** [order] (partly summary):
  - `id`, `reference_id`, `status` (`id`, `name`, `slug`, `customized`), `currency`, `draft`, `is_pending_payment` and `payment_actions`;
  - `payment_method`, and `payment_methods[]` (`amount`, `payment_method`, `transaction_reference`);
  - `amounts`: `sub_total`, `shipping_cost`, `cash_on_delivery`, `tax`, `discounts` and `total`, each `{amount, currency}`;
  - `date` (`date`, `timezone_type`, `timezone`) and `updated_at`.
  - **The order carries no field named as a payment status.** The list also shows `payment_actions.refund_action` with `refunded_transactions`, `paid_amount` and `refund_amount`, and `payment_actions.remaining_action`, none of them defined. Their meaning is part of SA-2's experiment.
- **Order histories** [histories]: `GET /orders/{order_id}/histories`, with `id`, `status`, `note`, `created_at`, `created_by` and `type` (`comment` or `activity`). They have no money fields.
- **Transactions** [transactions]:
  - `GET /transactions`, with `id`, `references.order_id`, `total`, `payment_method.slug` and `status.slug`.
  - Statuses: `initiated`, `pending`, `paid`, `canceled`, `refunded` and `partial_refunded`.
  - A transaction's currency and time are not among the fields read. `paid` is the only documented payment status in Salla's API.
- **Payment methods** [methods]:
  - `credit_card`, `paypal`, `mada`, `free`, `bank`, `cod`, `apple_pay`, `stc_pay`, `tamara_installment` and `tabby_installment`.
  - [transactions] describes `cod` as "Cash on delivery." and `bank` as "Payment via bank."
- **Money.** Amounts are `{amount, currency}` objects; the examples carry fractions (`16.39` SAR). A `payment_methods` amount is a string in the details and a number in the list.
  - **The unit is not stated.** A fractional value cannot be a count of minor units, so the examples point to major units.
  - Under D-136's rule for Kashier, nothing posts on that inference alone (SA-2).
- **Time.** Dates are local wall times with a named zone, for example `2026-08-02 18:08:47.000000` with `timezone` `Asia/Riyadh` [order]. The adapter converts with the named zone and treats a date without one as `unsupported`.
- **Store information** [store]: `GET /store/info` answers:
  - `id` ("Store ID"), `name`, `domain`, `currency`, `plan`, `status` and `verified`;
  - `type`: `demo`, `development` or `live`, in the schema. The example leaves it out, so a store whose answer names no type is recorded with its type not stated, and its orders stay unconfirmed;
  - in the example, the owner's name, email and mobile.
- **History.** The list filters only by creation date, so a backfill reads by creation date. How far back a store's orders reach is not stated.

## 3. Signatures and stable keys

- **Signature strategy** [hooks], the default for Partner apps:
  - The headers are `X-Salla-Security-Strategy: Signature` and `X-Salla-Signature`, the hex HMAC-SHA256 under the app's webhook secret.
  - The two code examples disagree on the signed bytes. The PHP example signs the raw body, while the Node example signs `JSON.stringify(req.body)`, a re-serialization. The prose says "SHA256 hash".
  - Connect verifies the HMAC over the **raw received bytes**, in constant time, and accepts nothing else.
- **Token strategy.** The page's prose (a token in `Authorization`) and its code (`x-salla-signature`, "32 character SHA256 hash") disagree. Connect refuses this strategy.
- **No signed time and no delivery ID.** The body carries `created_at` [hooks], but no header does. A replayed delivery therefore looks exactly like a retry, so Connect treats a verified delivery only as a hint:
  - it reads the named order through the authenticated API and records what the API says, as WB-4 approved for Zid;
  - a replay costs one read and changes nothing.
  - This also covers the events whose payloads are not documented.
- **Stable keys.**
  - A sale is `salla:order:<id>`, from the order's numeric `id` (not `reference_id`).
  - A refund key cannot be defined from the documentation (SA-2).
- **Fixtures.** The documented examples have no secret, so no published known answer exists. The fixtures use an independent signer over the raw bytes, as for Kashier.

## 4. Ordering, duplicates, retries, pagination, backfill, deletion and revoked access

- **Retries** [hooks]: "it would trigger the webhook event three times during the event. The interval between each trial will be around five minutes." An answer after about 30 seconds counts as a failure, and a success stops the retries.
- **Order of events.**
  - Order events are "Processed in the background after the order operation completes." [order-fn]. Their order of arrival is not stated, so Connect never applies an event's state; it reads the order (section 3).
  - The order events include `order.created`, `order.updated`, `order.status.updated`, `order.cancelled`, `order.refunded`, `order.deleted`, `order.payment.updated` and `order.total.price.updated` [order-events].
  - The payloads of `order.refunded` ("Triggered when an order is refunded") and `order.payment.updated` ("Triggered when order payment details are updated") are not shown [order-fn].
- **Reconciliation.** The hourly read is the baseline, because webhooks reach only a public HTTPS address and Connect has none before Spec 020 (as WB-1 made it for WooCommerce).
  - A pass lists the orders by `updated_at-desc` in pages of 30, in sequence. Because the list carries no update time, it reads the details of each page's last order (`format=light`) to find where the page ends.
  - It stops after the first page whose last order was updated before the floor: the stream's watermark minus 30 minutes, which covers the 15-minute cache. The runtime's own overlap is zero days for this stream, so the 30 minutes are the only overlap.
  - A complete pass makes its start time the new watermark. An order updated during the pass either was on a page already read or is newer than the pass's start, so the next pass reads it; one read twice is absorbed by the stable key.
  - A pass that reaches its page limit before the floor is cut short. It keeps what it read, but the watermark does not move, because orders older than its last page are not read. A store that changes more than 300 orders between two passes is therefore read only at its newest 300, until a backfill by creation date covers the rest (section 6).
- **Backfill.** A1's backfill gives a window by creation time. Connect lists it with `from_date` and `to_date` one day wider on each side, since their time zone is not stated, sorted by `created_at-asc`, and keeps the orders created inside the window.
- **Deletion.**
  - `order.deleted` is listed without a payload, and a deleted order is not in the list.
  - A backfill page lists, without gaps, every order created between its first and last orders, and the cursor carries the creation time of the previous page's last order. A stored order created strictly between two listed orders of the same pass that the list does not return was therefore deleted at the source. It is marked `source_deleted_at`, as for WooCommerce, and the ledger is not changed (D-138 4.3). An order read again is unmarked.
  - The hourly pass does not detect deletions. A deletion is found by a backfill over the order's creation time.
- **Revoked access.**
  - Uninstall events reach only the public address. Connect therefore learns of an uninstall from the next read's 401, which requires reconnection (`credential_expired`), as the 009 runtime already does.
  - **Single-use refresh tokens.** Each refresh runs under the connection's claim in the 009 runtime, which fences concurrent runs, as for HighLevel's single-use refresh tokens (A4.2).
  - One gap remains. A stop between Salla's answer to a refresh and Connect's commit loses the new refresh token, so the next refresh reuses the old one. Salla then revokes the installation, and the connection asks for reconnection.
  - A connection not read for a month loses its refresh token in the same way.

## 5. Field allowlist, money and trust, identity and unsupported events

**Kept, per fact:**
- the order's ID, status slug and payment method slug;
- its total and currency. While posting is gated, only the currency is stored: the unit of the amount is not confirmed (SA-2), so no amount is kept;
- its creation time, in UTC, and the time Connect last read it.

**Kept, per store:** its ID, name, domain and type.

**Never kept:**
- customer names, emails, phones and addresses;
- items and notes;
- `transaction_reference` and bank details;
- the owner's contact details that `/store/info` returns.

**Mapping into the B1.1 commerce facts**, if the owner approves SA-2's recommendation:

| Salla state | Outcome |
|---|---|
| A store whose `type` is `demo` or `development` | `test_mode`: nothing posts |
| An explicit unsupported case (below) | `unsupported` or `unsupported_currency`: recorded, nothing posts |
| Any other order, of a `live` store or of a store with no stated type, until the mapping is approved from the experiment's evidence | `unconfirmed`: recorded, nothing posts |
| A stored order that a backfill no longer lists between two listed orders | marked `source_deleted_at` (section 4); its outcome is unchanged |

The approved mapping then replaces the second row, decided by `app.commerce.mapping.decide` as for Shopify. It covers:
- the paid signal for online methods;
- cash on delivery, under WC-1's answer;
- `bank` as declared (GP-04's manual gateways);
- refunds, with their key, amount and date;
- an order `canceled` after its payment. As for WooCommerce, a later status changes nothing by itself, and only a refund adjusts a posted sale.

**Identity.** Orders carry no Connect identifier. Store sales are client revenue evidence, as in B1.1, and attribution uses the existing 007-C and 008 paths unchanged.

**Explicit unsupported cases (reported, never guessed):**
- a status slug outside the twelve documented ones, such as a merchant's custom status;
- installment methods (`tamara_installment`, `tabby_installment`) until their settlement is documented;
- a date without a named zone;
- a currency outside the allowlist.

## 6. Quota, cost and fairness

[rate]:
- 120 requests a minute on the Plus plan, 360 on Pro and 720 on Special;
- a leak of 1 request a second;
- the headers `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `Retry-After` and `X-RateLimit-Reset` (UTC epoch seconds).

Connect's bounds per run:
- 30 orders per page, at most 10 list pages, each with one details read of its last order, at least one second apart;
- `Retry-After` honoured, and the run deferred when `X-RateLimit-Remaining` reaches zero;
- a 30-second timeout and a 4 MiB answer limit per request;
- redirects refused;
- the 009 runtime's turn and per-connection daily allocation.

**Synthetic estimate (measured in the fixture load test):**
- A run reads at most 300 orders in 20 requests (10 list pages and 10 details reads), plus one read of the store's information, in at least 20 seconds.
- An hourly run therefore covers up to 7,200 changed orders a day per store.
- A larger backlog cuts the pass short (section 4). A backfill by creation date reads the older orders.

## 7. Contract proposed for implementation

For SA-1's and SA-2's recommendations. The alternatives change only the parts named in section 8.

**API (all additive):**
- **Connect.** Provider `salla` in the store connect dialog. Custom Mode runs through the existing start route and `GET /connectors/oauth/callback`, with a one-time `state` bound to the client and the browser.
  - The request asks for `offline_access`; the app's scopes come from the Partners portal. The granted scopes must hold `orders.read` (or `orders.read_write`) and `offline_access`. `transactions.read` is not used while posting is gated.
  - After the code exchange, `GET /store/info` fixes the store's ID on the connection. One store binds to at most one active connection, by the live-store index. The store's type is read again at each pass.
- **Webhooks.** `POST /connectors/webhooks/salla`, the existing provider route, one address for the app, with a 512 KiB body limit.
  - A delivery is routed by `merchant` to the connection bound to that store, as HighLevel routes by `locationId` (D-133). Its identity is the digest of the raw body, so a retried or replayed body is a duplicate.
  - It is verified over the raw bytes under the app's webhook secret, and it is only a hint (section 3): it brings the orders stream's incremental run forward.
  - An unknown or unbound merchant gets 200 with nothing kept.
  - The route is reachable only once Connect has a public address (020).
- **Recovery.** A1's per-stream actions (incremental and backfill) apply unchanged.

**Migration `0050_salla_commerce`** (disposable PostgreSQL only), after B1.2's `0049`. It adds:
1. `salla` and `synthetic_salla` to the provider checks of the connector tables;
2. the reference pattern `^salla:order:[1-9][0-9]{0,19}$`, one family per row;
3. the outcome `unconfirmed`. B1.2 already added `source_deleted_at`;
4. the column `source_status`, the Salla status slug of a fact;
5. the store-ID binding: the two providers join the live-store index, so a store is held by at most one connection that is not disconnected;
6. `salla` in `revenue_evidence.valid_intake` and in the erasure function, so the gate can open later without another migration;
7. the downgrade guard, as B1.2 did.

**Settings:** `TRACKING_CONNECTOR_SALLA_ENABLED` (off by default), `TRACKING_SALLA_CLIENT_ID`, `TRACKING_SALLA_CLIENT_SECRET` and `TRACKING_SALLA_WEBHOOK_SECRET`. The provider rules are `salla.merchant_api` and `salla.webhooks`, with a review date of 2027-06-06.

**Interface (English and Arabic).** The store card states the store's type, that a demo store posts nothing, and the gate notice of SA-2.

**Tests (fixtures and disposable PostgreSQL only):**
- the signature over the raw bytes, a re-serialized body refused, the token strategy refused, and an unknown merchant;
- a hint triggers a read, and a replayed hint changes nothing;
- a demo store gives `test_mode`, and the gate holds every live order;
- one refresh per claim, a reused refresh token answered by reconnection, and a 401 that requires reconnection;
- the bounds: page size, page count, pacing, `Retry-After` and the overlap;
- deletion, erasure and tenant isolation.

**No new dependency.** The adapter uses the standard library: `urllib.request`, as HighLevel's adapter does, `hmac`, `json` and `decimal`. The named zones use `zoneinfo`, with the `tzdata` package already pinned for Windows.

## 8. Status and the owner's decisions

**SA-1, binding a store to a client (changes WB-3).** D-127 approved a published app in Easy Mode, with a one-time install state that binds the store to the client. Two facts stand in the way:
- Easy Mode's token event carries no state, and the install link takes no documented one (section 1), so that binding cannot be built from the documentation.
- Easy Mode delivers the tokens only to the app's public webhook address, which Connect does not have before Spec 020.

The options:
- **Recommendation.** Custom Mode now, for the owner's demo store only, with Connect's one-time `state` (section 7). Easy Mode, which every customer store needs, is decided with Spec 020 together with its binding, once Connect has a public address.
  - This is WB-3's alternative, which D-127 did not choose. It is recommended now because the two facts above remove the approved path until 020.
  - SA-2's experiment needs a token, and before 020 only Custom Mode gives one. Choosing Easy Mode alone leaves the experiment impossible on this workstation.
- **Alternative.** Build Easy Mode now as well.
  - The store is bound by a one-time code that an Owner or Admin creates in Connect and the merchant types into a field of the app's settings. Connect redeems it once from the signed `app.settings.updated` event, which carries the merchant ID.
  - The event and its `settings` object are documented [app-events]. How an app defines such a field is not (no page found).
  - This path therefore rests on an unverified mechanism and cannot be checked before 020.

**SA-2, money (changes the money proposal of the Wave B preparation, section 2, item 7).** Salla's pages leave three things unstated (section 2):
- the unit of amounts;
- a payment status on the order;
- any payload, amount, date or key for `order.refunded`, `order.payment.updated` or the items of `refunded_transactions`.

The options:
- **Recommendation.** As for Kashier (WA-9, D-136 (4)): build the unit with posting gated, and agree a short demo-store experiment with the owner.
  - The owner places test orders in a demo store with the methods it offers, including cash on delivery moved to `completed`, and a partial refund.
  - The owner reads them back with read-only API calls, following a guide like Kashier's.
  - The answers settle the unit, the paid signal, the refund's key, amount and date, and the COD capture.
  - Until the owner approves a mapping from that evidence, every live order is `unconfirmed` and nothing posts.
- **Alternative.** Defer B2.1 until Salla documents these fields or the experiment is done, and continue with B2.2.

**Cash on delivery (WB-9)** counts on "Salla's payment update", whose payload is not documented. It follows WC-1's answer and is part of SA-2's experiment.

**Answer (D-141 (4), 2026-12-08).** SA-1: the recommendation, Custom Mode now for the owner's demo store only, with Easy Mode and its binding decided with Spec 020. SA-2: the recommendation, posting gated until the owner approves a mapping from the demo-store experiment, opened only through one reviewed pull request, never through a setting.

| Status | State on 2026-12-06 |
|---|---|
| Public documentation | Read and recorded above, with gaps marked "not stated" or "not verified". |
| Decisions | GP-04 and WB-10 are approved (D-127), and these facts do not change them.<br><br>WB-3 and the money proposal meet facts that change them: SA-1 and SA-2 go to the owner. |
| Local fixtures | Not built. They come with the implementation. |
| Owner smoke check | Not performed. It needs:<br>• a Salla Partners account, a demo store and an unpublished app. The pages read state no cost; any cost is a separate decision;<br>• Custom Mode with the redirect through the local relay (D-121). Whether Salla accepts `https://localhost` as a redirect is not verified;<br>• the experiment of SA-2.<br><br>No webhook can reach Connect before 020. |
| Customer access | Not approved. It needs Easy Mode and its binding (SA-1), public HTTPS hosting (020) and the legal texts. |
| Production | Not verified (020, 019). |

## 9. Corrections of 2026-12-08

Every page was read again word for word on 2026-12-08. These facts changed the contract's details, not an approved decision:

| Fact | Before | Now |
|---|---|---|
| A listed order has no `updated_at` of its own; the example's belongs to the customer [orders]. The details give it [order]. | The pass stopped at the first order updated before the floor. | The pass reads the details of each page's last order to find where the page ends (section 4). |
| Pages must be read in sequence; a skipped page answers empty [orders]. | A larger backlog continued in the next run from the watermark. | A pass that reaches its page limit is cut short and keeps the watermark; a backfill reads the rest. |
| `status.customized` is an object on every order; custom statuses have `type: custom` [statuses]. | Customized statuses were unsupported, read as a flag. | An order whose slug is outside the twelve documented slugs is unsupported. |
| The app's scopes are set in the Partners portal; the request's `scope` asks for `offline_access` [auth]. | The request asked for `orders.read`, `transactions.read` and `offline_access`. | The request asks for `offline_access`; Connect checks `orders.read` (or `orders.read_write`) and `offline_access` among the granted scopes. |
| `paid_amount` and `refund_amount` appear under `payment_actions`, undefined [orders]. | The order had no payment status. | Still no documented payment status; these fields join SA-2's experiment. |
| `type` is in the store schema but not in its example [store]. | The store's type was always known. | A store with no stated type keeps its orders unconfirmed and shows the type as not stated. |
| A deleted order is not in the list, and `order.deleted` has no payload. | A sale the API no longer returns was marked. | A backfill marks a stored order missing between two listed orders of the same pass; the hourly pass does not detect deletions. |
