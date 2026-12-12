# Spec 021-B2.2: Zid fact sheet and contract

Research date: 2026-12-09, Africa/Cairo. Prepared under D-120, D-136 and D-141 (2) on `codex/spec-021b22-zid`, from `main` at `323a904`, for the unit approved by D-127 (GP-04, WB-4, WB-9 and WB-10; [Wave B preparation](wave-b-preparation.md), sections 3, 11 to 13). This is the eight-point fact sheet that the [provider readiness register](provider-readiness.md#required-provider-fact-sheet-before-coding-a-new-adapter) requires before any code.

**Status (2026-12-12):** implemented for the parts that approved decisions settle (D-145; section 8), with migration `0052_zid_commerce`. The checks are in the [evidence](evidence-021-b2-2-zid.md). D-146 (3) answers the last question: the connection starts in Connect only, and the fallback route of ZD-1 is not built unless the owner's store check proves it is needed.

**Base.** The branch took `main` at `550ec1d` by a merge, after B2.1 ([PR 54](https://github.com/nebo23/tracking_sys/pull/54), merged at `644d9c3` with the R054-01 correction) and PR 55, whose migration `0051_manychat_referrals` took the number this sheet first planned. Sections 1 to 6 state the facts and the design as read on 2026-12-09; section 9 lists what the implementation changed.

**R054-01, applied from the start.** The review of PR 54 found that an unusual Salla answer ended the connector worker's whole pass. It now fails only its own run. The Zid adapter follows that rule from its first line:
- Every value Connect reads from a Zid answer is parsed by a function that either returns a checked value or raises the run's own provider error. This covers headers (`Retry-After`), dates, numbers, identifiers, currency codes, zone names and the body's shape.
- No other exception leaves the adapter, so one unusual answer fails one run, and the worker continues with the next connection.
- The rule is tested for each kind of value (section 7). The implementation mirrors the mechanism that the merged review uses for Salla.

**Method:**
- Every fact comes from Zid's developer documentation at docs.zid.sa, read word for word on 2026-12-09 from each page's Markdown source (`https://docs.zid.sa/<page>.md`).
- Several Markdown sources carry editorial comments that compare their text with "the live page", for example "CHANGED: the live page labels `expires_in` ...". The published HTML of [auth], [oauth-req] and [oauth-err] was fetched on 2026-12-09, and the phrases this sheet relies on were found in it, with the same comments. The facts below are therefore those of the published text; the comments describe an earlier version.
- Where two Zid pages disagree, both are cited and the stricter reading is used.
- No Zid partner account, app, store, token, webhook or live call was used. "Not stated" means the pages read do not state the fact.
- [auth], [oauth-err], [orders] and [store] were read again on 2026-12-12, before the code. Nothing this sheet relies on had changed; section 9 lists what the second reading added.

**Sources** (all read 2026-12-09):
- [auth]: [Authorization](https://docs.zid.sa/authorization.md)
- [oauth-req]: [OAuth requirements](https://docs.zid.sa/oauth-requirements.md)
- [oauth-err]: [OAuth errors and troubleshooting](https://docs.zid.sa/oauth-troubleshooting.md)
- [responses]: [Responses](https://docs.zid.sa/responses.md)
- [hooks]: [Webhooks](https://docs.zid.sa/webhooks.md)
- [hook-create]: [Create Webhook](https://docs.zid.sa/create-a-webhook.md), with [List Webhooks](https://docs.zid.sa/list-of-webhooks.md) and [Delete Webhook](https://docs.zid.sa/delete-a-webhook-by-original-id.md)
- [hook-health]: [Webhook health tracking](https://docs.zid.sa/webhook-health-tracking-2197281m0.md)
- [order-event]: [Order webhook payload](https://docs.zid.sa/webhook-events-order.md)
- [app-events]: [App subscription events](https://docs.zid.sa/events-878234m0.md)
- [orders]: [List Orders](https://docs.zid.sa/list-of-orders.md)
- [order]: [View Order](https://docs.zid.sa/view-order-12479054e0.md)
- [orders-index]: [Orders](https://docs.zid.sa/orders-1934403f0.md)
- [reverse]: [Reverse orders](https://docs.zid.sa/reverse-orders-1810994f0.md)
- [credit-notes]: [List Order Credit Notes](https://docs.zid.sa/get-order-credit-notes.md)
- [methods]: [List Payment Methods](https://docs.zid.sa/list-of-payment-method.md)
- [store]: [Store](https://docs.zid.sa/store-33664558e0.md)
- [rate]: [Rate limiting](https://docs.zid.sa/rate-limiting-644369m0.md)
- [test-app]: [Test your app](https://docs.zid.sa/test-your-app.md) and [Create your first app](https://docs.zid.sa/create-first-app.md)
- [scopes]: [Justifying your scopes](https://docs.zid.sa/justifying-your-scopes-2490953m0.md)

**Selected product:** the Zid Merchant API at `https://api.zid.sa/v1`, with OAuth 2.0 tokens from `https://oauth.zid.sa/oauth/token`. No webhook in this unit (ZD-3).

## 1. Eligibility, ownership, consent and credentials

- **App and test store.**
  - A partner account at partner.zid.sa creates the app; its General settings show the OAuth endpoint, the client ID and the client secret, and the app lists its allowed redirection URLs [auth].
  - Each app has a development store: "open your app, select the App details tab, and find **Development store**. Install your app there". An installation there is required before review [test-app].
  - Whether the development store costs anything is not stated.
- **Scopes** are chosen on the app's page in the Partner Dashboard; the authorize request carries no scope [auth].
  - Connect needs two: `orders.read` ("Orders Read") [orders] and `third_store_details_read` ("Read the store's core details") [store]. No write scope and no webhook scope (ZD-3).
  - Every scope must be justified, and the Orders group is sensitive under Saudi Arabia's Personal Data Protection Law: "Customer details plus purchase history" [scopes]. The live-check guide gives the justification text.
  - The token answer names no scopes [auth], so Connect checks them by a probe at connect time (section 7).
- **Authorization** [auth], [oauth-req]:
  - The authorization code grant for confidential clients. "PKCE is not used." The request carries `client_id`, `redirect_uri`, `response_type=code` and `state`. "Zid returns it unchanged on both approval and denial" [auth].
  - [oauth-req] states the stricter fact: "Zid handles denial without redirecting to your callback". The merchant lands on the Zid dashboard with `error_code` (EC1 to EC5) [oauth-err]. Connect handles both: a callback that carries an error is refused and its state spent, and a state that never returns simply expires.
  - The `redirect_uri` must match an allowed redirection URL exactly, "scheme, host, port, path, and trailing slash" [auth]. Whether Zid accepts `https://localhost` is not stated.
  - "The authorization code is valid for 10 minutes and can be used once." It is exchanged inside the callback request, never queued, and a reloaded callback is refused by the spent state before the code is sent again [auth], [oauth-err].
  - The code exchange and the refresh are form POSTs to `/oauth/token` with `grant_type`, `client_id`, `client_secret`, `redirect_uri` and `code` or `refresh_token` [auth].
- **Tokens** [auth]:
  - The answer is `token_type`, `expires_in`, `authorization`, `access_token` and `refresh_token`.
  - `authorization` is a JWT sent as `Authorization: Bearer`. `access_token` is the store's manager token, sent as `X-Manager-Token`. Almost every call needs both.
  - "`expires_in` is a number of seconds, not a date." Newly issued tokens last 3 years (`94608000`); "tokens issued before mid-2025 carry a shorter 1-year expiry". The refresh token lasts 1 year and "expires two years before the access token".
  - "A refresh returns a new `refresh_token`, and revokes the old one", and a new `access_token`. The whole set is saved at once.
  - [oauth-err] advises a scheduled refresh "~every 10 months".
- **Activation paths** [oauth-req]:
  - **Standard:** "The merchant selects **Activate** in Zid", and "Your app immediately starts Zid's OAuth Authorization Code flow". The app identifies the store after the token exchange, and "Zid records the installation during token exchange". A signup gate before OAuth is a rejected flow for standard apps.
  - **"Connect Zid" from an existing partner account** (flow C): "An existing customer may sign in to your platform, select **Connect Zid** and complete Zid OAuth. Confirm the actual authorized store before binding it". For standard public apps it is "a secondary entry point".
  - "Private or custom integrations may use a partner-initiated connection when agreed with the merchant."
  - "Do not require the merchant to type a Zid Store ID or store URL to establish the connection." Connect never asks for either.
  - EC3 covers two causes: the merchant declined, or "your app is not published and this store has no private grant for it" [oauth-err].
- **Uninstall and revocation** [oauth-err], [app-events]:
  - An uninstall sends `app.market.application.uninstall`, deletes the manager tokens and revokes the authorization and refresh tokens; "refresh cannot recover it". Token state "is cached for up to **5 minutes**".
  - App events are subscribed in the Partner Dashboard and reach only a public address. Their payload carries `store_id`, `store_url`, `merchant_email` and `merchant_phone_no` among others.
  - Zid documents no revocation by the app.
- **Ownership proof.** A store user approves the authorization in Zid. Connect's one-time `state` ties that approval to the Connect client and browser that started it, as for Shopify and Salla (ZD-1).

## 2. API, records, time, currency and history

- **Headers.** `Accept: application/json` and `Accept-Language: en` on every call. [auth] and [oauth-err] state that without the header "Zid replies in Arabic"; the API reference pages say it "Defaults to `en`". Connect sends `en` and never reads a description: it branches on `message.code` and the HTTP status only [oauth-err].
- **List orders** [orders]: `GET /v1/managers/store/orders`.
  - `page` and `per_page` are required, "with max 100 records".
  - `date_from` and `date_to` take an instant with an offset ("example: '2020-01-01T00:00:00.000+0000'"). `date_attribute` is `created_at` or `updated_at`.
  - `order_by` accepts only `created_at`, with `sort_by` `asc` or `desc`. **No sort by update time.**
  - `payload_type` defaults to `simple`, "Lightweight response without products"; `default` adds products.
  - The answer carries `orders`, `grand_total` ("Total number of orders across all pages") and `total_order_count` ("Total number of orders in the current result"); both examples are `517`.
  - **Not stated:** whether the date bounds are inclusive; whether the filter honours the time of day or only the date; whether `per_page=100` is honoured as asked; whether `grand_total` and `total_order_count` count the filtered orders or the whole store; and whether a payment-status change moves `updated_at`.
- **Order fields** [orders] (list) and [order] (details):
  - `id` (integer), `code`, `store_id`, `currency_code`, `order_total` ("Raw order total value", string or number), `transaction_amount` ("The total transaction amount paid by the customer", a number such as `124.1499994817`), `has_different_transaction_currency`;
  - `payment_status`: `pending`, `paid`, `refunded` or `voided`;
  - `payment.method.code`, from a list of 44 codes including the gateways (`zidpay`, `tap`, `moyasar`, `hyperpay` and others), the instalment methods (`tamara`, `tabby`, `madfu`, `emkan`, `mispay`), `zid_cod` ("Cash on Delivery"), `cod`, `zid_cop` ("Cash on Pickup"), `zid_bank_transfer`, `bank_transfer`, eleven POS codes (`pos` and ten `pos-*`), `free_checkout` and the `prepaid_*` codes;
  - `order_status` (`code` and `name`), `cod_confirmed` ("Indicates whether the Cash on Delivery (COD) order has been confirmed"), `is_marketplace_order` (customer fields masked), `is_potential_fraud` and `is_reseller_transaction`;
  - `created_at` and `updated_at`, for example `'2025-11-12 08:57:35'`, with no zone;
  - the details add `currency.order_currency` and `currency.order_store_currency`, each with `code` and `exchange_rate`; `payments[]` (`code`, `status`, `amount`, `created_at`); `payment_summary` (`paid_amount`, `remaining_amount`); `histories[]`; `delivered_at`; `marketing_source` with the visit's UTM values; and the customer, addresses and products.
- **Order statuses.** The list filter names `new`, `preparing`, `ready`, `indelivery`, `delivered` and `canceled` [orders]. The webhook conditions spell them `inDelivery` and `cancelled` [hooks]. Merchants can add custom sub-statuses [orders-index]. Connect does not key anything on the order status.
- **Currencies** [order-event]: "When the store currency, order currency, and the currency of the shipping address (for cash on delivery) are different, partners must convert the order total to the appropriate currency." The example order is in `EGP` in a store whose currency is `SAR` [order]. Which amount, in which currency, is the sale is not stated (ZD-2).
- **Refunds.**
  - `refunded` is a payment status, with no amount or date of its own.
  - The reverse-order pages document creating reverse orders, calculating and creating their refunds, and uploading a bank-transfer receipt, but no read of a refund [reverse].
  - Credit notes "are issued for orders that have been cancelled or modified" [credit-notes]. Their amounts are not defined, and their `issue_date` is localized text (`31-01-2026 | 01:32 ص`).
  - How a partial refund is read is not stated (ZD-2).
- **Store** [store]: `GET /v1/managers/account/store` answers `id` (integer), `uuid`, `title`, `phone`, `email`, `url` and `timezone` (for example `Asia/Riyadh`). It states no store type and no currency, so a development store cannot be told apart from a live one by this answer.
- **Time.** Order dates carry no zone, and no page says which zone they are in. The two readings that matter are UTC and the store's named `timezone`. Section 5 says how the reader holds both until the owner's check settles it (ZD-2).
- **History.** A backfill reads by creation time (`date_attribute=created_at`). How far back a store's orders reach is not stated.
- **Deletion.** Zid documents no order deletion: no deletion event and no deletion endpoint [hooks], [orders-index].

## 3. Signatures and stable keys

- **Webhook authentication** [hook-create]. A webhook created with `username` and `password` is delivered with `Authorization: Basic <base64(username:password)>`. "This allows partners to verify that the webhook request is coming from Zid." The credentials sign neither the body nor a time, so a captured delivery can be replayed. Under WB-4 a delivery would only ever be a hint. This unit builds no webhook (ZD-3).
- **Stable keys.** A sale is `zid:order:<id>`, from the order's integer `id` (not `code`). A refund key cannot be defined from the documentation (ZD-2).
- **Fixtures.** Zid publishes no signed example. The synthetic twin builds its answers from the documented shapes, including both error envelopes and Arabic descriptions.

## 4. Ordering, duplicates, retries, pagination, backfill, deletion and revoked access

- **The windowed reader.** Zid lists orders by page number, sorted only by creation time, and a page can shift while it is read. Connect therefore never trusts page numbers across a list that may change. It reads time windows in Zid's filter instead:
  - A window is `[from, to)` in exact UTC instants, sent as `date_from` and `date_to` with `+0000`, with `date_attribute=updated_at` (hourly) or `created_at` (backfill), `page=1` and `per_page=100`.
  - The window's two bounds are each widened by one second, because their inclusiveness is not stated. An order read twice is absorbed by its stable key.
  - A window is complete when its first page is short: fewer than 100 orders. A window answered with 100 orders is split into two halves, and the earlier half is read first.
  - The two counts decide nothing, because their scope is not stated (section 2). A count smaller than the number of orders on the page contradicts the page, and the run fails (`invalid_answer`). The live-check guide records both counts' scope and that `per_page=100` is honoured; until then a page shortened by a lower limit than asked would look complete, which the guide checks before the adapter is turned on.
  - Windows are read oldest first in an hourly pass, and newest first in a backfill (section 9). The cursor holds the pass's end and the instant up to which every window is complete, so a run cut short (a `Retry-After`, the run's bound or a failure) resumes at the first window not yet complete. A pass never has to start again, and no backlog makes it fail for good.
  - **The smallest window** is one second. If one second still holds 100 orders or more (a merchant's bulk update can do this), Connect reads that window page by page until a short page, then reads it once more. It is complete when both readings list the same orders. An order updated again leaves the past window and shifts the pages, so the two readings then differ. The window is read again, at most twice, then the run fails (`pagination_unstable`) and the next run resumes at that window. Such a window is rare, so the second reading costs little.
  - **The answer's own check.** Every order listed must lie inside its window by one of its two readings (section 5), within the one-second margin. An order that lies outside by both readings fails the run (`unsupported_filter`). This is how a filter that honours only the date, or a zone other than UTC and the store's, is caught on the first read instead of being trusted. The live-check guide verifies the filter before the adapter is turned on.
- **Hourly pass.** The window runs from the watermark minus 30 minutes (the overlap) to the pass's start. The pass's first window is the whole span, split as needed.
  - A complete pass makes its start time the new watermark. An order updated during the pass moves to a later update time, inside the next pass.
  - The first pass of a connection starts 24 hours before the connection (`covered_from`); a backfill reaches further.
  - A run reads at most 50 windows or pages. A pass that needs more continues in the next run, from the last window it completed (section 9).
- **Payment changes.** Whether a change of `payment_status` moves `updated_at` is not stated. If it does not, the hourly pass would miss the moment an order becomes paid, on which D-141 (3) depends for cash on delivery. The owner's check tests it (ZD-2). If it does not move `updated_at`, the fallback is a second hourly read of the open orders: those listed with `payment_status=pending` and created within the store's retention, by the same windows over `created_at`. It is proposed to the owner with the experiment's evidence, not built now.
- **Backfill.** A1's backfill gives a window by creation time, which Connect reads with `date_attribute=created_at` by the same windows, newest first. It keeps every order that one of its readings puts inside the requested window, and records the listed `updated_at` as the order's update time. Its bounds and resumption are those of the hourly pass. Coverage advances only over complete windows.
- **Deletion.** Zid documents none (section 2), so the reader infers none: no backfill marks an order `source_deleted_at`. If the owner's check finds that a dashboard can delete an order, that comes back as a follow-up.
- **Duplicates.** The stable key absorbs every order read twice, by the overlap, the widened bounds, a split or a resumed run.
- **Revoked access** [oauth-err]:
  - Uninstall events reach only a public address, so before Spec 020 Connect learns of an uninstall from the next read. An uninstalled app and an expired session give the same `401 ERROR_SESSION_INVALID`, and only a refresh tells them apart.
  - **A 401 is refreshed at most once per token.** If the call answers 401 again with the new tokens, either the scope is missing (a null `message.code`: "A missing scope returns 401, not 403") or the app was uninstalled, and the connection asks for reconnection (`provider_revoked`). If the refresh itself is refused, it asks for reconnection with `credential_expired`. Both are existing reasons of the runtime; only the connect probe answers `scopes_missing`.
  - A refresh is refused in two shapes: the Zid envelope with `code: null` and the reason only in the description, and an RFC 6749 body with a top-level `error`. Connect treats every refusal with a 4xx status at the token endpoint as needing reconnection, and a 5xx as retryable. It never reads the description.
  - `403 APP_PERMISSIONS_PENDING_APPROVAL` or `APP_PERMISSION_REMOVED`: the merchant must deactivate and reactivate the app. "Never auto-retry a consent 403 on a timer", so the connection asks for reconnection instead of retrying (after the runtime's one refresh, which the same rule allows).
  - Other 403 codes are the merchant's account state ("Subscription is not active", "Store readiness isn't completed" and others). The run fails as retryable with the runtime's backoff.
  - `404 ERROR_SESSION_INVALID` ("Store not found") fails the run (`store_not_found`) and asks for reconnection.
  - **Refresh schedule.** Connect refreshes when the refresh token is 300 days old, or when the authorization's expiry (`now + expires_in`) is within 30 days, whichever comes first. A refresh runs under the connection's claim in the 009 runtime, as for Salla's single-use refresh tokens. As for Salla, a stop between Zid's answer and Connect's commit loses the new tokens, and the connection asks for reconnection. A connection not read for a year loses its refresh token the same way.

## 5. Field allowlist, money and trust, identity and unsupported events

**Kept, per fact:**
- the order's ID, its payment status (as `source_status`) and its payment method code (as the gateway);
- its currency (`currency_code`). While posting is gated, no amount is kept: which amount and currency is the sale is not settled (ZD-2);
- its creation and update times, each the earliest of its readings (below), and the time Connect last read it.

**Kept, per store:** its ID and title. The zone (`timezone`) is read again at each pass and is not stored. The URL is not kept: the ID identifies the store.

**Never kept:** customer names, emails, phones and addresses; products; notes; `transaction_reference`; `marketing_source` and the visit's IP and location; the store's phone and email; the merchant's email and phone of app events.

**Mapping into the B1.1 commerce facts**, under ZD-2's recommendation:

| Zid state | Outcome |
|---|---|
| A payment status outside the four documented ones (kept with `source_status` null), a payment method code outside the documented 44, or a currency outside the allowlist | `unsupported` or `unsupported_currency`: recorded, nothing posts |
| Any other order, until the owner approves a mapping from the experiment's evidence | `unconfirmed`: recorded, nothing posts |

The approved mapping then replaces the second row, decided by `app.commerce.mapping.decide` as for Shopify. It covers:
- the paid signal for online methods (`payment_status` `paid`);
- the amount and currency for single- and multi-currency orders;
- cash on delivery under D-141 (3): `zid_cod` and `cod` post nothing until the store records the collected amount as paid, then once as verified. `cod_confirmed` means the order was confirmed, not that it was paid. How `zid_cop` and the `pos-*` cash methods are treated is part of that answer;
- `zid_bank_transfer` and `bank_transfer` as declared (GP-04's manual methods);
- refunds, with their key, amount and date, full and partial;
- how a development store's orders are told apart, so that they post nothing.

**Identity.** Orders carry no Connect identifier. Store sales are client revenue evidence, as in B1.1, and attribution uses the existing 007-C and 008 paths unchanged. `marketing_source` (the visit's UTM values) is not read in this unit.

**Explicit unsupported cases (reported, never guessed):**
- a payment status outside `pending`, `paid`, `refunded` and `voided`. Its `source_status` is null, so the migration's check never refuses the row;
- a payment method code outside the documented list. It is stored as the gateway only when it is 1 to 64 characters of letters, digits, `_`, `.` and `-`, the gateway column's limit;
- a currency outside the allowlist.

A payment status, method code or currency that is missing, not a string, or outside those shapes cannot be stored. It fails the run (`invalid_answer`) before anything is written, as R054-01 requires.

**Time.** Zid's dates are wall times with no zone. Until the owner's check settles the zone, the reader holds every date as the set of instants it can name: the time read as UTC, and the time read in the store's named zone. In a zone whose clocks go back, the second reading is itself two instants (D-142). The reader then follows D-142's rule:
- the earliest instant of the set is the one a fact keeps. It is at most the zone's offset from the true instant (three hours for `Asia/Riyadh`), and nothing posts while the gate holds;
- the answer's own check (section 4) refuses an order only when every reading lies outside its window;
- coverage and the cursor move by Connect's own window bounds, never by a date read from an answer.

A date that does not parse, or a store zone that is not a known IANA name, fails the run (`invalid_answer`), as R054-01 requires.

## 6. Quota, cost and fairness

[rate], [oauth-err]:
- "60 requests / Minute per application per store", by a leaky bucket. "Per-app and per-store limits can be configured by Zid, so treat 60/60s as a floor, not a contract."
- A rate-limited call answers `429` with `message.code` `MSG_HIDDEN` and a `Retry-After` header "giving the seconds until the window resets". No remaining-count header is documented.
- [oauth-err]: "The most common cause of a 429 is not traffic volume. It is the 401 refresh loop", which the once-per-token rule prevents.

Connect's bounds per run:
- at least 1.2 seconds between requests to one store (at most 50 a minute);
- at most 50 list reads per run, plus one read of the store;
- `Retry-After` honoured. A value that is not a whole number of seconds from 0 to 3,600 is replaced by 60 seconds, the documented window, so an unusual header never fails the worker (R054-01);
- one 30-second deadline per request, which bounds connecting, the TLS handshake and every read of the answer; a 4 MiB answer limit; redirects refused;
- the 009 runtime's turn and per-connection daily allocation.

**Synthetic estimate (measured in the fixture load test):**
- An hourly run makes at most 50 list reads, in at least 60 seconds. A full page is read again in halves, so the orders a run completes depend on how they are spread; section 9 gives the measured figure.
- A larger backlog continues in the next run from the last window completed. Nothing is skipped or lost, so a backlog only delays the pass.

**Cost.** The pages read state no price for the API, the partner account or the development store. Any cost is a separate decision.

## 7. Contract proposed for implementation

For ZD-1 to ZD-3's recommendations. The alternatives change only the parts named in section 8. Paths are as on `main` after PR 54 merges.

**API (all additive):**
- **Connect.** Provider `zid` in the store connect dialog. Connect's existing start route and `GET /connectors/oauth/callback` run flow C, with a one-time `state` bound to the client and the browser.
  - The code is exchanged inside the callback.
  - Then `GET /v1/managers/account/store` fixes the store's ID and title on the connection, and one list read of the orders (one order, `per_page=1`) proves the orders scope. A 401 or a consent 403 in either read answers `scopes_missing`.
  - One store binds to at most one active connection, by the live-store index. A reconnect that returns another store answers `account_mismatch`.
  - While posting is gated, a Zid store gets no payment gateway rows, so no authority is asked for when nothing can post (GP-04 applies once the gate opens).
  - ZD-1's fallback, used only if Zid starts the development store's installation itself: one entry route, `GET /connectors/zid/start`, registered as the app's URL. For a signed-in Owner or Admin it asks for the client, then starts the same OAuth with the same one-time state. Without a signed-in session it shows a sign-in page and starts nothing.
- **Webhooks.** None in this unit (ZD-3).
- **Recovery.** A1's per-stream actions (incremental and backfill) apply unchanged.

**Migration `0052_zid_commerce`** (disposable PostgreSQL only), after `0051_manychat_referrals`. The number is final only when the pull request merges. It adds:
1. `zid` and `synthetic_zid` to the provider checks of the connector tables;
2. the reference pattern `^zid:order:[1-9][0-9]{0,19}$`, one family per row;
3. Zid's payment statuses (`pending`, `paid`, `refunded`, `voided`) to the check of `source_status`. `0050` added the column and the outcome `unconfirmed`;
4. the store-ID binding: the two providers join the live-store index;
5. `zid` in `revenue_evidence.valid_intake` and in the erasure function, so the gate can open later without another migration;
6. the downgrade guard, as `0050` has.

**Settings:** `TRACKING_CONNECTOR_ZID_ENABLED` (off by default), `TRACKING_ZID_CLIENT_ID` and `TRACKING_ZID_CLIENT_SECRET`. No webhook secret.
- The provider rule is `zid.merchant_api`, with a review date of 2027-06-09.
- Zid connects the owner's own development store only (ZD-1), so `TRACKING_CONNECTOR_CUSTOMER_ACCESS` may never name it. The settings refuse it, and the catalog lists the live provider as `test_accounts_only`.

**Adapter** (`app/commerce/zid_api.py`, `app/connectors/zid.py` and the twin `app/connectors/synthetic_zid.py`, mirroring B2.1's):
- the windowed reader of section 4, with its cursor;
- the time readings of section 5;
- the token rules of section 4;
- the error mapping:
  - `429` is rate-limited, with `Retry-After`;
  - `500` and `503` are retryable;
  - `422` is permanent (`invalid_request`);
  - the codes of section 4 map as stated there.

**Interface (English and Arabic).**
- The store card states the gate notice of ZD-2, and the store's ID.
- The store summary's `store.kind` is null for Zid, shown as "not stated", since Zid states no store type.
- The disconnect confirmation says that Connect's app stays installed until it is removed in Zid, since Zid documents no revocation by the app.
- No API field is added beyond B2.1's.

**Tests (fixtures and disposable PostgreSQL only):**
- **R054-01:** for each kind of value (a header, a date, a number, an ID, a zone name, a payment status, a method code, a currency, the body's shape), an unusual answer fails only its own run with its own error or is recorded as unsupported, never refused by the database, and another connection in the same worker pass completes.
- **The reader:**
  - a full window splits;
  - the one-second window is read page by page and once more, and fails after two unstable readings;
  - a count smaller than the page fails the run;
  - a run cut short resumes at its first incomplete window;
  - an order outside its window by both readings fails the run (`unsupported_filter`);
  - the overlap and the widened bounds read some orders twice, and each is absorbed.
- **Time:**
  - a store in `Asia/Riyadh` and one in `Africa/Cairo` across its repeated hour;
  - a date that does not parse;
  - an unknown zone name.
- **Tokens:**
  - the code exchanged once;
  - a refresh that saves all three tokens together;
  - at most one refresh per 401;
  - a scope 401 gives `scopes_missing`;
  - a consent 403 gives reconnection, without a retry on a timer;
  - both refusal shapes of the token endpoint;
  - Arabic descriptions change no outcome.
- **The gate:** every order is `unconfirmed`, only its currency is kept, and its payment status is kept as `source_status`.
- **The bounds:** 100 orders per page, 50 reads per run, 1.2-second pacing and `Retry-After`.
- **Erasure, export and tenant isolation.**
- **The frontend:** unit tests, and the stores journey (28) in Chromium and Firefox with a Zid step.

**No new dependency.** The adapter uses the standard library, with the `tzdata` package already pinned for Windows, and sends its requests through B2.1's `SallaClient` (`http.client` with the deadline of R053-01), limited to Zid's two hosts.

## 8. Status and the owner's decisions

**How the approved decisions settle ZD-1 to ZD-3 (D-145, 2026-12-12).** The owner asked for the three rows to be matched with the approved decisions and for the settled parts to be built:

| Row | Settled by | Built | Left with the owner |
|---|---|---|---|
| ZD-1 | D-120 (4): live checks with the owner's own accounts only. D-141 (4), the same binding for Salla | Flow C: the connect starts in Connect, which binds the store to its client by a one-time state, for the owner's development store only | The fallback route `GET /connectors/zid/start`, which no approved decision covers. It is not built, and it is needed only if Zid refuses to start from Connect. The activation that starts in Zid is decided with Spec 020 |
| ZD-2 | D-145: the proof rule of Kashier (D-138) and Salla (D-141 (4)) applies to Zid | Posting gated: every order is `unconfirmed` and posts nothing | The mapping, after the development store's experiment |
| ZD-3 | D-120 (4): no write to a provider without the owner's approval of that check. WB-4: a webhook is only a hint | No webhook, no webhook scope and no route; hourly reads | The hint webhooks, with Spec 020 |

The rows below are kept as they were written on 2026-12-09.

**ZD-1, binding a store to a client.** The Wave B preparation names the provider only. The pages read add three facts (section 1):
- A published standard app must start OAuth from Zid's Activate button, with no gate before it.
- Connect has no public address before Spec 020.
- An unpublished app is refused on a store without a private grant (EC3).

The options:
- **Recommendation.** Flow C now, for the owner's development store only: the owner starts "Connect Zid" in Connect, and Connect's one-time `state` binds the store to the client, as for Salla (D-141 (4)).
  - If Zid only lets the development store's installation start from Zid, the fallback of section 7 starts the same OAuth from the app's URL for a signed-in Owner or Admin. It is approved with this row, so that fact does not stop the unit a second time.
  - The Zid-started activation that every published app needs is decided with Spec 020 and the app's publication: Activate, OAuth, then the signed-in agency links the store to a client.
- **Alternative.** Build the Zid-started activation now.
  - An installation that arrives without Connect's state is held, unbound and sealed, until an Owner or Admin links it to a client within a time limit.
  - This needs a new table or state and a linking route, which is a schema change, and it cannot be checked before 020.

**ZD-2, money (changes the money proposal of the Wave B preparation, section 3, item 7).** The pages read leave seven things unstated (section 2):
1. the zone of every date;
2. which amount is the sale (`order_total` or `transaction_amount`), and in which of up to three currencies;
3. whether `updated_at` moves when the payment status changes;
4. any amount, date or key for a refund, full or partial;
5. how the collected cash of `zid_cod` is recorded;
6. how `zid_cop` and the `pos-*` methods should count;
7. how a development store is told apart from a live one.

The options:
- **Recommendation.** As for Salla (D-141 (4)): build the unit with posting gated, and agree a short experiment in the owner's development store.
  - The owner places test orders with an online method, cash on delivery moved to paid, a second currency if the store offers one, and a full and a partial refund.
  - The owner reads them back with read-only calls, following the live-check guide.
  - The answers settle the seven points above.
  - Until the owner approves a mapping from that evidence, every order is `unconfirmed` and nothing posts. The gate opens only through one reviewed pull request, never through a setting.
- **Alternative.** Post now the narrow case that the pages support best.
  - `payment_status` `paid` through an online gateway, in an order whose currency is the store's, for `order_total` as a decimal in major units, at the store's zone.
  - Full refunds from `refunded` for the same amount. Partial refunds, other currencies, cash, POS and instalment methods are unsupported.
  - Risk: the 007 ledger cannot replace a posted sale, so a wrong amount, currency or day would stay.

**ZD-3, webhooks (narrows WB-4 for this unit).** D-127 approved Zid webhooks as hints, created through the API. Three facts weigh against building them now:
- Registering a webhook writes to the merchant's store and needs `third_webhook_write`. D-120 (4) allows no write to a provider without the owner's approval of that check.
- Before Spec 020 the target cannot be reached. After 30 failures in an hour a webhook becomes `broken`: "Pending undelivered events for the webhook are also discarded", Zid emails the partner every hour, and recovery needs a new URL [hook-health].
- The Basic credentials authenticate the sender but sign neither the body nor a time (section 3), so a delivery stays a hint.

The options:
- **Recommendation.** No webhook in B2.2: no registration, no webhook scope and no route. The hourly read is the baseline, as for WooCommerce and Salla before 020. With 020, a follow-up registers the three order events with Basic credentials that Connect issues per store, as hints that bring the next read forward (WB-4).
- **Alternative.** Build the hint route and the registration now, off by default, and never turn them on before 020.

| Status | State on 2026-12-12 |
|---|---|
| Public documentation | Read and recorded above, with gaps marked "not stated". |
| Decisions | GP-04, WB-9 (as D-141 (3) amends it) and WB-10 are approved (D-127), and these facts do not change them.<br><br>ZD-1 to ZD-3 are settled as the table above says; ZD-1's fallback route stays open. |
| Base | `main` at `550ec1d`, merged into this branch. |
| Local fixtures | Built: the synthetic twin, the contract and integration cases and journey 28 ([evidence](evidence-021-b2-2-zid.md)). |
| Owner smoke check | Not performed. It needs:<br>• a Zid partner account, an app with the two read scopes, and its development store;<br>• flow C with the redirect through the local relay (D-121). Whether Zid accepts `https://localhost` as a redirection URL is not stated;<br>• the experiment of ZD-2. |
| Customer access | Not approved. It needs the Zid-started activation and its binding (ZD-1), public HTTPS hosting (020), the app's review and the legal texts. |
| Production | Not verified (020, 019). |

## 9. Corrections

Facts of the Wave B preparation (section 3, read 2026-11-30) that the pages read on 2026-12-09 change:

| Fact | Before | Now |
|---|---|---|
| Webhook authentication [hook-create] | "Not documented" | Optional Basic credentials set when the webhook is created. They sign neither the body nor a time, so a delivery stays a hint (WB-4 holds); ZD-3. |
| Webhook retries [hook-health] | "Not documented" | Three retries, after 1, 5 and 15 minutes. `degraded` after 10 failures in an hour, `broken` after 30. A broken webhook discards its pending events, and recovery needs a new URL. |
| Token lifetimes [auth] | Unverified, because of the page's editorial notes | The published page states the lifetimes: 3 years for new authorization tokens, 1 year for the refresh token, and a refresh that rotates both. The published HTML carries the same text and notes. |
| Development store [test-app] | Unverified | Each app has a development store in its App details tab, and an installation there comes before review. |
| Refunds "from reverse orders" [reverse], [credit-notes] | Assumed readable | Only creation is documented; credit notes have undefined amounts and localized dates (ZD-2). |
| Cash on delivery | `zid_cod` declared even with `cod_confirmed` | D-141 (3) replaced the rule: nothing posts until paid, then once as verified. `cod_confirmed` is a confirmation, not a payment (ZD-2). |
| List order and pages [orders] | `page` and `per_page` (at most 100) | Also a sort by creation time only, filters by creation or update time, and no stated zone on dates. The reader reads time windows (section 4). |
| Order statuses | `new` to `canceled` and the reverse statuses | Spelled differently on two pages (`indelivery` and `inDelivery`, `canceled` and `cancelled`), with custom sub-statuses. Connect keys nothing on the order status. |

**Changed by the implementation (2026-12-12).** None of these changes an approved decision:

| Point | As prepared | As built, and why |
|---|---|---|
| Where a bounded run resumes (section 4) | From its cursor | The 009 runtime resumes a cursor only inside the same run. A run that reaches its bound therefore ends successfully and covers the windows it completed, and the next run starts from that watermark |
| The bound and the overlap (section 4) | Not considered | A run never stops inside the overlap below its watermark, even at its bound. Otherwise a very busy half hour would be read again for ever |
| Backfill order (section 4) | Oldest first | Newest first. The runtime holds one span of coverage, so what a bounded backfill covers must join what was read before it |
| Window sizes (section 4) | The whole span, halved when full | The same, and a window that held fewer than 50 orders doubles the next one, so one busy minute does not keep the rest of the pass in small windows |
| A failed one-second window (section 4) | "The next run resumes at that window" | A failed run's cursor is dropped, so the next run starts at the watermark again |
| Reasons for a reconnect (section 4) | `scopes_missing` for a scope lost after the connect | The existing reason `provider_revoked`. The runtime's closed list of reasons is unchanged |
| A missing currency (section 5) | Fails the run | [orders] types `currency_code` as nullable (second reading), so an order without one is recorded as `unsupported_currency` |
| `payment.method` (section 5) | An object with `code` | The page types it so, but its examples show a bare code. Both are read; any other shape fails the run |
| The order's store (section 5) | Not checked | An order whose `store_id` is not the connection's store fails the run (`store_mismatch`) |
| HTTP client (section 7) | `urllib.request` | B2.1's bounded client, for the one deadline of R053-01 |
| Migration (section 7) | `0051` | `0052`, because `0051` merged with PR 55 |

**Measured with the synthetic store.** Evenly spread orders, 100 a page: a first pass over 450 orders takes 11 list reads; 730 orders in six hours take 12; a backlog of 9,000 orders in one day takes four runs and 170 reads, with none missing. A bulk change of 250 orders in one second is read whole. `tests/test_zid_contract.py` asserts the completeness and the bounds of these cases.
