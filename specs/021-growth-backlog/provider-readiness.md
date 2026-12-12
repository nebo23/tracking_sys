# Spec 021: provider feasibility and readiness register

Research date: 2026-11-29. This register distinguishes public documentation, existing code, fixture verification, account access and production approval. No new provider account, webhook registration, secret, payment or live API call was used to prepare it. Reverify changeable facts immediately before the applicable adapter is implemented.

## Status vocabulary

- **Existing foundation:** repository implementation exists; its own evidence and outstanding access gates remain authoritative.
- **Documented surface:** the cited primary source describes a useful API/webhook capability. This does not prove the complete event/payment/identity mapping or our access.
- **Feasibility required:** the target is selected, but its exact API product, authentication, plan and policy fit have not been established by this packet.
- **Fixture verified / owner smoke verified / customer access approved / production verified:** distinct later statuses; none is automatically implied by the preceding one.

## Selected integrations

| Provider/surface | Evidence and current state | Required entry work and constraint | Slice |
|---|---|---|---|
| Instagram / YouTube | Existing 010/011 adapters and 018 UI; see their specs/evidence. | Complete current policy and account/readiness checks; expose recovery honestly. Instagram personal profiles and public customer review are not solved by a frontend button. No new live calls in A1. | A1, C1 |
| Tally | Documented submissions and signing configuration: [official webhooks](https://tally.so/help/webhooks). | Confirm exact payload serialization/signature bytes with a fixture, form ownership and mapped fields. Require signing even where the vendor offers it optionally. | A3 |
| Typeform | Documented signed webhook payload verification: [secure webhooks](https://www.typeform.com/developers/webhooks/secure-your-webhooks/). | Exact response ID, hidden-field qualification, account/form binding, retries/deletion and allowed fields. | A3 |
| ClickFunnels | Feasibility required for the current product/version. | Locate official API/webhook docs; verify plan, ownership, signatures, field/event IDs and source continuity before a native-adapter claim. | A3 |
| Framer / Webflow / WordPress | Existing first-party tracker is the proposed starting point; no native plugin tested here. | Installation/consent/CSP/iframe guides and synthetic browser tests per host; marketplace plugins and vendor changes separately scoped. | A2 |
| Cal.com | Existing 015 booking foundation. | Verify reused booking identity/reschedule/cancellation and consent tests against current main; do not duplicate the adapter. | A4 |
| Calendly | Candidate subscription API: [create webhook subscription](https://developer.calendly.com/api-docs/calendly-api/webhooks/create-webhook-subscription). | Verify plan and event scopes, delivery authenticity, invitee/reschedule links, account ownership and deletion. Subscription documentation alone is not verified signature implementation. | A4 |
| GoHighLevel | Documented Marketplace verification and OAuth: [webhook guide](https://marketplace.gohighlevel.com/docs/webhook/WebhookIntegrationGuide/index.html), [OAuth](https://marketplace.gohighlevel.com/docs/Authorization/OAuth2.0/index.html). | Current Ed25519/RSA header/key transition must be pinned to fixtures; tenant location binding and event catalog required. Workflow POST and Marketplace signatures are distinct. | A4 |
| ManyChat | HTTPS external requests exist and depend on eligible paid plans: [official external requests](https://help.manychat.com/en/articles/17742126-dev-tools-external-request). | Define a configured-sender authentication method, stable event key and allowed referral fields. This source does not establish native Meta event authenticity or automatic DM-origin access. | A5 |
| WhatsApp | Existing 015 referral-only intake with operator-verified number ownership. | Preserve the binding policy and data minimization; no inbox or outbound messaging expansion by implication. | A5 |
| Stripe | Signed server events, duplicates and unordered delivery are documented: [webhooks](https://docs.stripe.com/webhooks). | Decide account model/scopes/API version and exact payment, refund, dispute and renewal mappings; configure no live endpoint during preparation. | A6 |
| Whop | Documented signed notifications for payments and other events: [webhooks](https://docs.whop.com/developer/guides/webhooks). | Pin current API/signing format, event IDs, business ownership, amounts and full refund/dispute semantics; verify membership events cannot become payments. | A6 |
| Kashier | Documented mode-specific payment webhook verification: [webhooks](https://developers.kashier.io/docs/webhooks), [management](https://developers.kashier.io/docs/webhooks/manage). | Payment API key/signing input differs from payout credentials; verify exact transaction signing, status, refund parent and read/reconciliation capabilities. | A6 |
| Paymob | Existing 015 signed source with approved live-integration-ID and refund/order policies. | Review official read API/access and bounded backfill against those policies. No second interpretation of the existing callback trust rule. | A6 |
| Shopify | Eight-point [fact sheet](fact-sheet-021-b1-1-shopify.md) read 2026-11-29 (GraphQL Admin API `2026-10`, authorization code grant with expiring offline tokens, store-wide installation, HMAC over the raw body, protected customer data Level 1, IP allowlist). Documented surface only: no app, store or live call. | Proposal and decisions GP-04, SH-1 to SH-9 in the [B1.1 entry review](entry-review-021-b1-1-shopify.md), awaiting the owner. Not documented: per-topic webhook scopes and Paymob's reference on Shopify transactions, so no automatic Paymob match. | B1.1 |
| WooCommerce | Orders and other resources support webhooks: [official guide](https://developer.woocommerce.com/docs/best-practices/urls-and-routing/webhooks/). | Exact signature and REST-read fixtures, verified store URL/ownership, SSRF controls, gateway payment evidence and status customization. | B1 |
| Salla | Official catalog exposes authorization, webhooks and orders: [platform docs](https://docs.salla.dev/). | Read the exact endpoint/security pages before selecting protocol; confirm payment/refund/COD semantics, access and rate limits. No protocol claim from catalog presence. | B2 |
| Zid | Official catalog exposes authorization, orders and app review: [developer docs](https://docs.zid.sa/). | Same provider-specific feasibility as Salla; custom order statuses and returns do not automatically prove collected/refunded money. Settled for B2.2 by its [fact sheet](fact-sheet-021-b2-2-zid.md): read-only orders, posting gated (D-145). | B2 |
| Custom ecommerce | Existing generic intake/evidence contracts are the starting point. | Signed, tenant-bound server contract and explicit trust classification; not a claim of native support for every store. | B2 |
| Meta Ads/CAPI | Existing 014 spend/delivery and 016 ROAS foundations. | Preserve reviewed deduplication; live validation, provider review/access and budgets remain separate. | B3 |
| Google Ads | Documented reporting surface: [reporting overview](https://developers.google.com/google-ads/api/docs/reporting/overview). | Developer token/OAuth/account hierarchy, version, metric compatibility, quotas, currency units and daily semantics; read-only first. | B3 |
| Facebook Pages / TikTok | Feasibility required for each organic product and account type. | Official API ownership/scopes/review, content/metric catalog and latency; do not substitute advertising access for organic analytics. | B4 |
| YouTube audience | Supported channel report combinations: [channel reports](https://developers.google.com/youtube/analytics/channel_reports), [dimensions](https://developers.google.com/youtube/analytics/dimensions). | Pin account/content granularity, supported combinations and privacy thresholds. No named viewer or income field is established. | C1 |
| Instagram audience | Candidate aggregate insights: [IGUser Insights](https://developers.facebook.com/docs/graph-api/reference/shadow-ig-user/insights/). | This reference uses the Facebook Graph route. Verify compatibility with our Instagram Login route, exact scopes and current suppression before implementation. | C1 |
| Kit / Klaviyo / Mailchimp | Feasibility required per source. | Official event/signature/consent and plan/access matrix; opens are not verified human intent; no send capability in the first slice. | D4 |
| Zapier / n8n | Proposed consumers of Connect's signed workflow contract, not configured integrations. | Deliver/test a documented receiver contract and adapter guide first; marketplace publication and external destinations separately authorized. | D3 |
| GA4 / Search Console | Feasibility required for exact reports and property scopes. | Official query/dimension, quota, suppression, ownership and policy review; aggregate site/search measurements cannot identify people. | D6 |
| Snapchat | Feasibility selected; API product not yet selected. | Establish organic creator versus advertising need/access/cost before promising metrics or adapter work. | D6 |
| LinkedIn / X | Deferred by D-063. | Do not implement, refresh credentials or reopen scope until the owner resumes them. | Deferred |

## Required provider fact sheet before coding a new adapter

Produce one bounded addendum in the slice directory, not a vague research note. For each fact include the official page, access date, exact selected version/product and effect on the proposed contract:

1. Account eligibility, ownership proof, consent flow, OAuth scopes/credential type, review/audit/business verification and plan restrictions.
2. API base/version, supported events/metrics, native time zone/day/currency units, history, latency and dimension compatibility.
3. Exact signature bytes/serialization, algorithm/key/header, signed timestamp if supplied, rotation and verification fixtures; stable business key distinct from a delivery attempt ID.
4. Ordering, duplicates, retries, acknowledgment deadline, pagination/cursor, backfill, deletion/uninstall and revoked-access behavior.
5. Field allowlist, money/trust mapping, identity/consent qualification and minimum retained evidence. Explicit unsupported events.
6. Quota, per-call/batch cost, maximum work per run, fairness and a synthetic load/cost estimate.
7. Required schema/API/dependency changes, exact test cases and operation-level permissions.
8. Status of local fixtures, owner smoke check, customer access and production approval, each with evidence or an explicit pending state.

If a fact changes a reviewed decision, report the specific change and continue independent authorized work. Do not invent a value, silently weaken verification, scrape around denied access or call real providers merely to make the packet look complete.

## Competitive baseline

[VidWorth's public site](https://www.vidworth.co/) and [documentation](https://www.vidworth.co/docs) informed the selected content/revenue, integration, AI and replay workflows. These are vendor-described capabilities, not benchmarked performance. The specification's success criteria concern working evidence continuity, correct financial reconciliation, useful decisions and cost; a larger connector count or MCP tool count alone does not demonstrate superiority.
