# Spec 021 Wave B: fact sheets, contracts and the decision request

Prepared: 2026-11-30, Africa/Cairo, under D-120 (3): before Wave B's application code, the fact sheets and contracts of all its units and one decision request with every GP row and provider choice the wave needs. Wave B is B1.2 WooCommerce, B2.1 Salla, B2.2 Zid, B2.3 the custom store contract, B3.1 Meta completion, B3.2 Google Ads, B4.1 Facebook Pages, B4.2 TikTok and B5 organic and paid reporting, with the B1.1 follow-ups (B1.F). Nothing here is implemented, no provider account was opened and no provider was called. Facts were read on 2026-11-30 from each provider's official documentation (and, for WooCommerce's webhook headers, its own source code); a fact the pages do not state is marked **unverified** and is checked again at implementation.

Every connection provider goes through the H1 manifest, catalog and conformance kit (HE-02 to HE-04); store providers reuse B1.1's commerce contract (`commerce_transactions`, `commerce_gateways`, the GP-04 authority and the overlap confirmation in both orders); advertising and social providers reuse the 009 runtime, the 014 spend facts and the 016 reports. No new dependency is needed. Migration numbers are allocated when each unit's base is fixed (after Wave A's `0038`).

## 1. B1.2 WooCommerce

1. **Account and access.** A merchant authorizes an app through `/wc-auth/v1/authorize` with `app_name`, `scope` (`read`, `write` or `read_write`), `user_id` (the app's own user reference), `return_url` and `callback_url` ("this URL should be over HTTPS"); "The auth endpoint will send the API Keys in JSON format to the callback_url" (`key_id`, `user_id`, `consumer_key`, `consumer_secret`, `key_permissions`). Over HTTPS the REST API takes the key and secret as HTTP Basic credentials; over plain HTTP only OAuth 1.0a one-legged signing ([authentication](https://developer.woocommerce.com/docs/apis/rest-api/authentication/)). A store is self-hosted: its base address is an SSRF boundary.
2. **Events and fields.** Order topics `order.created`, `order.updated` (also fired by `woocommerce_order_refunded`), `order.deleted` and `order.restored`; the payload is the REST order object, `{"id": ...}` for a deletion ([class-wc-webhook.php](https://raw.githubusercontent.com/woocommerce/woocommerce/trunk/plugins/woocommerce/includes/class-wc-webhook.php)). Order statuses `pending`, `processing`, `on-hold`, `completed`, `cancelled`, `refunded`, `failed`; `set_paid` "will set the status to processing"; `currency`, `payment_method`, `transaction_id`; money "returned as strings with two decimal places" ([REST reference](https://woocommerce.github.io/woocommerce-rest-api-docs/)). `date_paid_gmt` and the refund object's fields are **unverified** (the reference pages were not reachable to their end).
3. **Signature.** `X-WC-Webhook-Signature` = `base64_encode(hash_hmac('sha256', <the exact body sent>, <secret>, true))`; the other headers are `X-WC-Webhook-Source`, `-Topic`, `-Resource`, `-Event`, `-ID` and `-Delivery-ID`. If no secret is entered, it "defaults to the current API user's consumer secret" ([webhooks](https://developer.woocommerce.com/docs/best-practices/urls-and-routing/webhooks/)). The first ping carries no signature.
4. **Delivery.** One attempt per event (no backoff in the delivery code); a webhook is disabled after more than 5 consecutive non-2xx answers, and any 2xx to 302 resets the count. So reads must reconcile missed events.
5. **Fields kept.** The B1.1 commerce facts only: order and refund identifiers, revision time, currency, paid amount, refund amount, the payment method as a gateway key, the test flag where present; no customer, address or line item.
6. **Quota.** Pages default to 10 items (`per_page`, `page`, `X-WP-Total`, `X-WP-TotalPages`); filters `after` and `before`; no documented rate limit (the store's own server).
7. **Proposal.**
   - Provider `woocommerce` in the commerce family, guided lane: the person enters the store address, Connect validates it (HTTPS only, public address after DNS resolution, no redirects, bounded answers, the B1.1 address rules), then sends them to `/wc-auth/v1/authorize` with scope `read`; the keys arrive at Connect's HTTPS callback and are sealed (WB-1).
   - The merchant adds the order webhook in WooCommerce (Settings, Advanced, Webhooks) with a secret Connect issues once; Connect verifies the exact body and never trusts a ping. Hourly bounded reads of orders and refunds reconcile missed events.
   - Money (GP-04): a sale when the order is paid (`processing` or `completed` with a payment time) through an online gateway, keyed by order ID; refunds adjust their own order; `cod`, `bacs` and `cheque` are manual gateways and post as declared revenue (SH-5, Q-015).
   - Migration: the provider constraint and one webhook secret row per connection.
8. **Status.** Documentation and source read. The owner check needs a WordPress site with WooCommerce on a public HTTPS address (a local site behind the owner's own tunnel works; no purchase).

## 2. B2.1 Salla

1. **Account and access.** OAuth 2.0 at `https://accounts.salla.sa/oauth2/auth` and `/oauth2/token`; "Access tokens expire after 2 weeks (14 days)"; "A refresh token lasts for 1 month" and "Refresh tokens are single-use only" (reuse revokes every token and forces a reinstall); `offline_access` gives a refresh token. "Easy Mode" delivers the token in the `app.store.authorize` webhook and is "the only way allowed for published apps"; "Custom Mode" (redirect and code) is for testing. A verified Salla Partners account can install the app on a demo store ([authorization](https://docs.salla.dev/authorization.md)).
2. **Events and fields.** `order.created`, `order.updated`, `order.status.updated`, `order.cancelled`, `order.refunded`, `order.deleted`, `order.payment.updated`, `order.total.price.updated` and others; envelope `event`, `merchant`, `created_at`, `data`. An order has `status` (`id`, `name`, `slug`), `payment_method` (for example `bank`, `cod`), `payment_methods[]` (`amount`, `payment_method`, `transaction_reference`) and `amounts` (`total`, `cash_on_delivery`, ...), each `{amount, currency}` ([order events](https://docs.salla.dev/webhook-events/orders.md)). The refund object and the unit of `amount` are **unverified**.
3. **Signature.** Strategy "Signature" (default for partner apps): `X-Salla-Signature` = hex HMAC-SHA256 of the raw body with the app's webhook secret; `X-Salla-Security-Strategy` names the strategy ([webhooks](https://docs.salla.dev/webhooks.md)).
4. **Delivery.** Three more attempts about five minutes apart; about 30 seconds of connection time.
5. **Fields kept.** As B1.2, plus the merchant ID that binds a store.
6. **Quota.** 120 (Plus), 360 (Pro) or 720 (Special) requests a minute, one a second leaking; `page` and `per_page` (at most 60) ([rate limiting](https://docs.salla.dev/rate-limiting.md)).
7. **Proposal.** Provider `salla`; Easy Mode on a published app, with the authorize webhook received at a Connect HTTPS address and bound to the connecting client by a one-time install state (WB-3); refresh before the monthly expiry under the 009 runtime's lock so a single-use token is never reused. Money as B1.2: `order.payment.updated` with a paid status and an online `payment_method` is a sale; `cod` is declared; `order.refunded` adjusts its order. Migration: the provider constraint.
8. **Status.** Documentation read. The owner check needs a Salla Partners account and a demo store (free).

The [B2.1 fact sheet](fact-sheet-021-b2-1-salla.md) (2026-12-06) supersedes this section. It corrects the page size (30, not 60) and the refund and payment facts, and it puts SA-1 (the store binding of WB-3) and SA-2 (money) to the owner.

## 3. B2.2 Zid

1. **Account and access.** Public, private and shipping apps; publication follows "Submit for Review". OAuth at `https://oauth.zid.sa/oauth/authorize` and `/oauth/token`; the code is "valid for 10 minutes" and single use; every call sends `Authorization: Bearer` and `X-Manager-Token`; token lifetimes are stated as up to three years with a one-year refresh token, but the page carries unresolved editorial notes, so lifetimes are **unverified** ([authorization](https://docs.zid.sa/authorization.md)).
2. **Events and fields.** `order.create`, `order.status.update`, `order.payment_status.update` ("paid" or "unpaid", which includes pending, refunded and voided) and `app.market.application.uninstall`; webhooks are created through the API ([webhooks](https://docs.zid.sa/webhooks.md)). Order statuses `new`, `preparing`, `ready`, `indelivery`, `delivered`, `canceled` and the reverse statuses; cash on delivery is `zid_cod` with `cod_confirmed`; refunds are reverse orders; totals are strings with `currency_code` ([orders](https://docs.zid.sa/list-of-orders.md)).
3. **Signature.** **Not documented**: the webhooks page states no signature or secret.
4. **Delivery.** Retries are **not documented**.
5. **Fields kept.** As B1.2, plus the store ID.
6. **Quota.** "60 requests / Minute per application per store"; `page` and `per_page` (at most 100) ([rate limiting](https://docs.zid.sa/rate-limiting-644369m0.md)).
7. **Proposal.** Provider `zid`. Because a delivery cannot be authenticated, a webhook is only a hint: Connect reads the named order through the authenticated API and records what the API says; a forged hint costs one read and changes nothing (WB-4). Money: `payment_status` paid through an online method is a sale; `zid_cod` stays declared even with `cod_confirmed` until Q-015 is settled; refunds come from reverse orders. Migration: the provider constraint.
8. **Status.** Documentation read. The owner check needs a Zid partner account; whether a development store exists is **unverified**.

The [B2.2 fact sheet](fact-sheet-021-b2-2-zid.md) (2026-12-09) supersedes this section. It records the webhook's Basic credentials and retries, the token lifetimes and the development store, reads orders by time windows, and puts ZD-1 (the store binding), ZD-2 (money) and ZD-3 (webhooks before Spec 020) to the owner.

## 4. B2.3 Custom store contract

**Contract.** A versioned, signed server-to-server intake for stores without a native adapter: the 015 signed contract (`t=<seconds>,v1=<hex HMAC-SHA256 of "t.body">`, five-minute window, issued secret) at a per-source address, with an idempotency key per order and per refund, a `test` flag, ISO 4217 currency, integer minor units, and a refund that names its parent order. It is customer-attested: it posts as **declared** revenue, never verified, unless a verified payment source (Stripe, Paymob, Whop, Kashier) corroborates the same sale through GP-04 (WB-5). A browser assertion can never be promoted. Schema: the existing `integration_sources` kind list gains `store_contract`; the facts go into the commerce tables with gateway `declared`. Documentation: a public contract page with fixtures.

## 5. B3.1 Meta completion

**Facts.** The Graph API's "latest Graph API version is: v27.0" (introduced 2026-11-04, no end date yet), which the 014 adapters already pin; v23.0 to v26.0 remain available ([changelog](https://developers.facebook.com/docs/graph-api/changelog)). **Contract.** No new provider and no live call: operational documentation of the 014 spend and Conversions API paths (account selection, dataset approval, delivery states, the D-065 key), synthetic regression cases for the review notes N1 to N3 of 014, and the version review date in the provider rules. Live Meta checks keep their separate authority.

## 6. B3.2 Google Ads (read only)

1. **Account and access.** "Developer tokens were sunset on September 9, 2026": access is per Google Cloud project. Enabling the API gives Test access (test accounts only, 15,000 operations a day); Explorer access (2,880 operations a day on production accounts) is "automated review and approval in most cases"; Basic needs brand verification; Standard a manual audit ([access levels](https://developers.google.com/google-ads/api/docs/api-policy/access-levels)). OAuth scope `https://www.googleapis.com/auth/adwords` ([auth](https://developers.google.com/google-ads/api/rest/auth)); `login-customer-id` is required when access goes through a manager account; `ListAccessibleCustomers` lists the accounts ([call structure](https://developers.google.com/google-ads/api/docs/concepts/call-structure)). "There is no charge for using the Google Ads API" ([Cloud project](https://developers.google.com/google-ads/api/docs/oauth/cloud-project)). Known issue ("Projects with newly approved Basic or Explorer access levels receive an AUTHORIZATION_ERROR"): "some users who upgraded their Google Cloud project's access level to approved Basic or Explorer access levels after September 9, 2026 receive an AUTHORIZATION_ERROR when making Google Ads API calls to production accounts", while test accounts work; it applies to projects that had used a Test developer token before 2026-09-09. Root cause: "Google Ads API is not honoring API access level upgrades that were completed from the Google Cloud Console for some projects." Status: "We have a fix for this issue and are working on rolling it out" (no date). Workaround: "You can use a new Google Cloud project to apply for Explorer access" ([developer token, Known issues](https://developers.google.com/google-ads/api/docs/api-policy/developer-token)).
2. **Versions.** "If you are new to the Google Ads API, start with v26" (released 2026-10-14, sunset November 2027); at most five versions live ([sunset dates](https://developers.google.com/google-ads/api/docs/sunset-dates)).
3. **Reports.** GAQL through `SearchStream` (one operation however many batches) or `Search` (pages of up to 10,000 rows; follow-up pages do not count); `segments.date` needs a finite range and gives daily rows, up to 37 months back; each extra segment multiplies rows ([segmentation](https://developers.google.com/google-ads/api/docs/reporting/segmentation), [quotas](https://developers.google.com/google-ads/api/docs/best-practices/quotas)). `customer.currency_code` and `customer.time_zone` are immutable. The definition of `cost_micros` (one millionth of the account currency by convention) and the time zone of `segments.date` are **unverified** on the pages read.
4. **Proposal.** Provider `google_ads` in the advertising family: OAuth with the `adwords` scope on the owner's existing Cloud project (D-057's `connectapp`, Test then Explorer access), account choice from `ListAccessibleCustomers`, daily spend, impressions and clicks per campaign, ad group and ad in the account's currency and time zone, written to the 014 spend facts; Google-reported conversions are kept apart and labelled as provider-reported (WB-6). No mutate, conversion upload, Customer Match or recommendations. Migration: the provider constraint.

## 7. B4.1 Facebook Pages (read only)

1. **Access.** Page Insights need "A Page access token requested by a person who can perform the ANALYZE task on the Page" with `read_insights` and `pages_read_engagement` ([insights](https://developers.facebook.com/docs/graph-api/reference/insights)); Advanced Access needs Business Verification ([permissions](https://developers.facebook.com/docs/permissions)).
2. **Metrics.** "Page Insights data is only available on Pages with 100 or more likes"; "Only the last two years of insights data is available"; at most 90 days per request; most metrics update every 24 hours. Current page metrics include `page_media_view`, `page_total_media_view_unique`, `page_post_engagements`, `page_follows`, `page_daily_follows_unique`, `page_daily_unfollows_unique` and `page_video_views`; post metrics `post_media_view`, `post_total_media_view_unique`, `post_clicks` and reactions (lifetime). `page_fans` and the `page_impressions` family are deprecated, replaced by `page_follows` and `page_media_view` ([deprecated metrics](https://developers.facebook.com/docs/platforminsights/page/deprecated-metrics)); the pages disagree on the dates.
3. **Rate limits.** Calls with a Page token use Business Use Case limits ("Calls within 24 hours = 4800 * Number of Engaged Users") ([rate limiting](https://developers.facebook.com/docs/graph-api/overview/rate-limiting)).
4. **Proposal.** Provider `facebook_pages` in the social family, on Facebook Login for Business (the IG-P reader's login), adding `read_insights`; one connection per Page the person can analyze; daily page metrics and lifetime post metrics through the 009 runtime with source-native days; a Page under 100 likes shows its insights as unsupported, never zero (WB-7). Migration: the provider constraint.

## 8. B4.2 TikTok

1. **Organic API.** The [Organic API overview](https://business-api.tiktok.com/portal/docs/organic-api-overview/v1.3) renders only with JavaScript; its scopes, approval and metrics could **not** be read on 2026-11-30 (HE-06 summarized them on 2026-11-29 from the same site).
2. **Display API.** Three endpoints, `/v2/user/info/`, `/v2/video/list/` and `/v2/video/query/`; scopes `user.info.basic` and `video.list` (and `user.info.stats` for follower, following, likes and video counts); access tokens last 24 hours and refresh tokens one year; videos carry lifetime `view_count`, `like_count`, `comment_count` and `share_count`; approval of Login Kit and the API product, with a test account ([overview](https://developers.tiktok.com/docs/en/display-api-overview), [get started](https://developers.tiktok.com/docs/en/display-api-get-started), [video object](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-object)). No rate limit is stated.
3. **Proposal.** Provider `tiktok` in the social family. WB-8 decides the product: the Organic API (HE-06) once its pages are read through the owner's Chrome, or the Display API now, whose lifetime counts Connect would turn into daily differences, labelled as such.

## 9. B5 organic and paid reporting

**Contract (GP-05).** `GET /agencies/{a}/clients/{c}/reports/organic-paid` under the 016 rules (authorization, source-native days, revision-bound pages, explicit states, bounded CSV): organic social measures per content, ad spend per campaign and ad, eligible leads, paid and organic conversion credit by model and window, one deduplicated recorded-revenue total, refunds and unassigned revenue, and provider-reported conversions in their own group. A sale counts once in blended totals; no ROAS without spend; mixed currencies never sum; `finance:read` gates money. **Schema.** None: content joins ads only through the 016-B keys (the ad ID in `utm_content`) and managed-link content references; the manual content-to-ad mapping stays a later proposal (WA-11).

## 10. B1.F follow-ups of B1.1

| Item | Proposal |
|---|---|
| R021B11-04 | A Reconnect action on an active store limited to 60 days: the same store re-authorizes with `read_all_orders` once the operator setting says Shopify approved it; its data stays, and the backfill limit lifts. A different store is refused. |
| Overlap-check race | The A1 overlap confirmation and the authority change take the client's advisory lock, so two concurrent changes cannot both pass the check. |
| Q-015 cash on delivery | WB-9. |
| Per-run turn | The 009 runtime gives each connection's streams one page per pass in turn, so one large store cannot hold a pass. |
| Bulk ledger projection | The 007-B projection of a large import or backfill is written in bounded batches, measured at 10,000 rows. |

## 11. The decision request

GP rows of the [decision packet](decision-packet.md) and provider choices, each with a recommendation and an alternative:

| ID | Recommendation | Alternative |
|---|---|---|
| GP-04 (Wave B) | One financial authority per store binding, extended to WooCommerce, Salla, Zid and the custom contract, with the B1.1 overlap confirmation in both orders. Manual gateways (cash on delivery, bank transfer) post as declared revenue. | Separate, uncombined totals per store |
| GP-05 (B5) | The organic and paid report of section 9, without a schema | Link the existing separate reports |
| GP-06 | Google Ads read-only; Facebook Pages and TikTok through their own read adapters; no mutate, upload or audience | Delay any provider without usable access |
| WB-1 | WooCommerce: `/wc-auth/v1/authorize` with scope `read`, keys at Connect's HTTPS callback; the merchant adds the order webhook with a Connect-issued secret; hourly reconciliation reads | Scope `read_write`, so Connect registers the webhook itself |
| WB-2 | WooCommerce store addresses: HTTPS only, public addresses after DNS resolution, no redirects, bounded answers; a localhost exception only in the test harness | Accept HTTP stores (OAuth 1.0a signing) |
| WB-3 | Salla: a published app in Easy Mode with a one-time install state binding the store to the client; single-use refresh under the runtime lock | Custom Mode for the owner's test only, Easy Mode later |
| WB-4 | Zid: webhooks only as hints; every fact comes from an authenticated read of the named order | Wait until Zid documents a webhook signature |
| WB-5 | Custom store contract: declared revenue unless a verified payment source corroborates the sale | Verified for stores an Owner attests, audited |
| WB-6 | Google Ads: the owner's `connectapp` project, Test then Explorer access, daily spend in account currency and time zone; Google-reported conversions labelled apart | A separate Cloud project for advertising |
| WB-7 | Facebook Pages: Facebook Login for Business with `read_insights` added to the IG-P login; Pages under 100 likes shown as unsupported | Page connections through a separate login |
| WB-8 | TikTok: read the Organic API pages in the owner's Chrome (Claude in Chrome) and build on the Organic API (HE-06); the Display API only if the Organic API is refused | The Display API now, with daily differences labelled |
| WB-9 (Q-015) | Cash on delivery stays declared until the store records a successful capture of the collected amount (Shopify's COD transaction, WooCommerce `completed` with a payment time, Salla's payment update, Zid `paid`), then it posts as verified once | An audited per-store attestation (SH-5 alternative) |
| WB-10 | Retention of the new store and advertising facts: 13 months (395 days), like B1.1 and 014 | 90 days |

Asked separately, not in this request (D-120 (3)): any paid account (a Salla or Zid paid plan, a hosted WordPress plan), Google brand verification for Basic access, and Meta Advanced Access or Business Verification for customer agencies. No new dependency is needed for Wave B.

## 12. The owner's answer (D-127, 2026-11-30)

- Approved as recommended: GP-04, GP-05, GP-06, WB-2, WB-3, WB-4, WB-5, WB-6, WB-8, WB-9 and WB-10.
- **WB-1 amended:** scope `read` as recommended, but the order webhook is optional. Hourly reconciliation reads are the baseline; a merchant may add the webhook with the Connect-issued secret for faster updates. The connect flow must complete without it.
- **WB-7 amended:** Facebook Pages use Facebook Login for Business on the same Meta app, but with their own configuration (`pages_show_list`, `pages_read_engagement`, `read_insights`) and their own config-ID setting. The IG-P reader's configuration keeps its four permissions.
- **WB-6:** the developer-token sunset is confirmed on Google's pages; the known `AUTHORIZATION_ERROR` issue for projects upgraded after 2026-09-09 is recorded in section 6 above. If the owner's `connectapp` project meets it after Explorer is approved, the workaround is a new Cloud project, asked before it is created.
- **WB-8:** the owner provides the TikTok Organic API pages from a real browser (Claude in Chrome or a saved copy). Nothing is built on TikTok until then.
- **WB-9** settles Q-015 for every store provider: cash on delivery stays declared until the store records a successful capture of the collected amount, then it posts as verified once.
- Still asked separately: paid accounts, Google brand verification (Basic access), Meta Advanced Access and Business Verification for customer agencies.

## 13. The owner's later answers (D-141, 2026-12-08)

The B1.2 WooCommerce fact sheet (`8c20683`, WC-1) and the B2.1 Salla fact sheet (`8cc9dfd`, SA-1 and SA-2) put three facts to the owner that changed approved choices. D-141 answers them and starts Wave B:
- **Order.** B1.2, B2.1, B2.2, B2.3, B3.1, B3.2, B4.1, B5 and B1.F, then B4.2. Wave C follows Wave B (D-130).
- **WB-9 amended (cash on delivery).** No store posts a declared cash-on-delivery sale that a later capture would have to replace, because the 007 ledger cannot replace one posted sale by another.
  - A cash-on-delivery order posts nothing until the store records the collected amount as paid. It then posts once as verified revenue, a confirmed capture. For WooCommerce, that is `completed` with `date_paid_gmt`.
  - An order cancelled or refused before that posts nothing.
  - Salla and Zid apply the same rule once their fact sheets establish the store's paid signal, and B1.F applies it to Shopify.
  - If a store cannot tell cash on delivery apart from other manual methods, that fact goes back to the owner. Meanwhile Shopify keeps SH-5, and a new store holds those orders as pending.
  - Bank transfers and other manual methods stay declared (SH-5, GP-04).
- **WB-3 for now (Salla binding).** Custom Mode, for the owner's demo store only, bound to the client by Connect's one-time state: WB-3's alternative. Easy Mode, which customer stores need, is decided with Spec 020 together with its binding.
- **Salla money.** B2.1 is built with posting gated, as Kashier was: every live Salla order is recorded as unconfirmed and posts nothing. The owner's demo-store experiment settles the amount unit, the paid signal, the refund's key, amount and date, and the cash-on-delivery capture. The owner approves the mapping from that evidence, and the gate opens only through one reviewed pull request, never through a setting.
- **WB-8 (TikTok).** B4.2 comes last. If the Organic API pages have not arrived when the other Wave B units are merged, B4.2 is deferred by the owner beyond Wave B, and Wave B closes without it.
