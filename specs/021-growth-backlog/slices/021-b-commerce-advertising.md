# 021-B: ecommerce and paid measurement

Status: functional specification prepared under D-114; GP-04/05/06 and provider-specific contracts remain pending. Covers G08-G11 and G22. Apply the [shared design](../design.md).

## User outcome

An agency sees which content and paid campaigns contributed to verified store revenue, with returns, multiple payment sources, currency and missing attribution accounted for. Connect measures advertising; campaign launches, budget edits and audience uploads are outside this program's approval.

## B1: Shopify and WooCommerce — G08

Deliver Shopify first and WooCommerce as a separately tested adapter using one reviewed commerce contract. Store ownership must be verified and tied to the client before accepting data. For WooCommerce, a supplied base URL is an SSRF boundary: approved HTTPS, validated redirects/DNS, blocked private/link-local/metadata targets, bounded responses and credential-safe logs. Decide any localhost-only synthetic exception explicitly in the test harness, never production configuration.

Required normalized facts:

- Order identity, source revision, native currency, timestamps, payment state, supported aggregate discounts/tax/shipping amounts and verified transaction/refund references.
- Minimal product/variant references and quantities if reviewed for product reports; no entire customer/shipping record by default.
- Distinct order placed, paid/captured, partially paid, cancelled, fulfilled, refunded and partially refunded meanings. Fulfillment or order status alone does not prove payment. Cash on delivery is not paid on order creation.
- Payment correlation and financial authority from GP-04; one sale cannot post through Shopify/WooCommerce and Stripe/Paymob again.
- Initial bounded history read, live event intake when separately authorized, reconciliation of missing events, resumption and uninstall/disconnect lifecycle.

Proposed UI: source setup/status, supported event checklist, last verified event/read, coverage and reconciliation exceptions. Extend existing Integrations/Connections surfaces according to the approved API; never expose merchant credentials after entry. Explain when a provider plan or app approval limits history/fields.

Before implementation: exact API version/scopes, installation/authenticity, HMAC bytes/encoding, stable event and order/transaction keys, pagination, webhooks/uninstall/deletion requirements, payment status map, field/schema/retention and provider review needs. Order APIs and webhooks existing does not establish all required protected customer-data access.

Acceptance: signed order and payment facts plus a refund reconcile; order creation alone adds no sale; duplicate delivery, out-of-order refund, partial captures and multiple currencies remain correct; uninstall prevents new work; failed read never advances coverage; a forged tenant/store reference is rejected; SSRF attempts fail for WooCommerce.

## B2: Salla, Zid and custom stores — G08

Reuse B1's reviewed concepts with provider-specific mappings; never reuse Shopify's signing or status rules by assumption. Salla and Zid each require an access/authorization, order/payment/refund, cash-on-delivery, rate-limit and webhook-verification fact sheet. Their docs catalogs establish candidate surfaces, not completed feasibility.

For a custom store, publish a versioned, signed server-to-server intake contract with source ownership, replay protection, idempotency, test/live marker, currency/amount validation and payment parent references. It is customer-attested evidence unless an independently verified payment source supports it; preserve the existing ledger trust/review policy. A generic POST is not a native ecommerce integration.

Acceptance: the same shared commerce test suite passes for each provider plus its own signatures/status fixtures. A custom sender cannot promote a browser assertion into verified payment or bypass the approved trust policy. Report unsupported events rather than silently dropping refunds.

## B3: Meta and Google Ads measurement — G09

First complete operational documentation and synthetic regression coverage of the existing Meta spend/CAPI foundations. Actual Meta smoke checks, account changes and conversion delivery need their existing explicit live authority. Do not recreate the already reviewed sale/dataset deduplication key.

Google Ads begins with read measurement: client-owned account selection, account currency/time zone, campaigns/ad groups/ads or supported creative entities, daily spend and compatible engagement/conversion metrics. Preserve upstream conversion claims as provider-reported and keep Connect's ledger-backed attribution distinct. Inspect dimension/metric compatibility before issuing queries; avoid duplicate cost caused by segmented rows or repeated creative assets.

Specify developer-token and OAuth/access requirements, manager/child account ownership, API version, report pagination, quota and money-unit conversion. Start with fixture transport and off-by-default registration. No Google conversion upload, campaign mutation, recommendations auto-apply or customer match in this slice.

Acceptance: spend totals reconcile to unsegmented provider fixtures; micro-unit conversion is exact; zero/missing/partial days differ; account currencies/time zones stay separate; repeated pages/retries do not duplicate spend; lost account access stops jobs and prevents foreign-account reads.

## B4: Facebook Pages and TikTok — G10

Read-only social expansion through the existing runtime. For each provider review supported professional/business account classes, owned pages/channels, OAuth scopes, content types, metrics/dimensions, history, latency, deletion and commercial access. TikTok organic analytics and TikTok advertising are different access products; one approval cannot stand for the other.

Each adapter provides account/content identity, metric definitions with units/additivity, source-native periods, coverage/freshness, rate-limit costs, resumable sync and disconnect behavior. Add a provider picker only with honest availability and status; no stub that claims a live connection. Unavailable insights remain unsupported, not estimates or scraped substitutes.

Acceptance: provider metric fixtures obey the runtime contract, account ownership is enforced, omitted dates stay missing, failed pagination preserves cursors, revoked scope is actionable, and unsupported content metrics cannot enter a comparison denominator.

## B5: unified organic and paid reporting — G11/G22

Propose a read model over reviewed mappings between content, campaign and ad creative. Show: organic social performance, ad spend, eligible qualified leads, paid conversion credit, organic conversion credit, deduplicated total recorded revenue, refunds and unattributed revenue. Keep provider-reported conversions in a separate clearly labelled group.

Apply model/window/currency/date filters consistently; show when comparisons are invalid. Count one sale once in blended totals even if multiple content/ad paths receive fractional credit. Qualified lead cost is unavailable until C2's rule exists and compatible input coverage is present. A spend-only campaign has a valid spend result and unknown/zero conversions according to evidence, not a fabricated ROAS.

Acceptance: one sale credited across organic and paid reconciles to the ledger once; conflicting provider claims do not inflate it; refunds revise old credit; mixed currencies do not sum; zero-spend ROAS and incompatible periods return explicit unavailable states. Client viewers and financial-restricted roles cannot retrieve forbidden aggregate fields via exports or drilldowns.

## Wave exit and rollout

One Shopify/WooCommerce fixture store and one paid measurement source run through the same ledger-backed report with deterministic refunds and duplicates. Salla/Zid and extra social providers retain their own completion rows. Require lifecycle integration, regression evidence and cost observations before increasing refresh schedules. New additive migrations run only on disposable PostgreSQL until native rollout is separately approved.
