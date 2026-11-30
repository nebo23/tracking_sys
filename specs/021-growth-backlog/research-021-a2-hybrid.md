# Connect combines simple onboarding with trustworthy attribution

Research checked **29 November 2026, Africa/Cairo**. Connect can offer useful attribution before Instagram authorization: register a declared content reference, use tracked links and consented website evidence, then reconcile verified outcomes through the existing ledger. Optional social analytics supplies context around that evidence. **Customers should never create developer applications.** Connect can operate one shared application, or use a managed provider if the owner also wants to avoid operating a Meta app. Neither approach makes a username permission to read private insights or identify viewers. The recommended delivery is A2.0 installation/setup guidance first, then reviewed continuity and optional managed analytics. This report and its accompanying prompt are preparation; they do not establish that A2 or a new hybrid engine has shipped.

## VidWorth demonstrates convenience, not username authorization

VidWorth's current homepage explicitly advertises Instagram registration by handle without an app installation, while YouTube uses sign-in. Its public technical guide describes tracked links, UTM/click references, website collection and business conversion callbacks. The inspected guide does not explain the Instagram data supplier, permission path, private metric coverage, account-ownership verification or a technical mechanism identifying anonymous native-platform viewers. The useful pattern to adopt is easy content registration plus first-party conversion evidence; the undocumented mechanism must remain unknown. Its coverage guarantee concerns recorded workspace revenue under installation conditions, not guaranteed identification of all viewers or causal revenue lift. ([VidWorth homepage](https://www.vidworth.co/), [technical guide](https://www.vidworth.co/docs), [terms](https://www.vidworth.co/terms))

Official Instagram Business Discovery can query supported professional accounts by username and return limited public metrics, including documented public view counts. It still uses an authorized application/account context, and its view count combines paid and organic results. It does not authorize private account insights or prove that the person entering a username owns it. YouTube's public handle lookup likewise identifies a channel resource; private Analytics and Reporting requests require OAuth. ([Meta Business Discovery](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/business-discovery), [YouTube channel lookup](https://developers.google.com/youtube/data/reference/rest/v3/channels/list), [YouTube authorization](https://developers.google.com/youtube/reporting/guides/authorization))

## A shared or managed app removes customer developer work

The normal customer experience is **Connect Instagram → provider-hosted login and consent → return to Connect → initial synchronization**. Connect already implements the platform-owned-app architecture. App creation, callbacks and review are operator setup; they are not tasks for each customer. Existing Instagram Login supports Business/Creator accounts without a linked Facebook Page. Personal accounts do not acquire private professional insights merely by entering a handle. Public customer access still needs the relevant application permissions and review. ([Instagram login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login), [platform overview](https://developers.facebook.com/documentation/instagram-platform/overview))

Meta now recommends Unified Login for new integrations, but that flow requires a customer business portfolio and uses different account/token contracts. It therefore should be assessed separately, not silently substituted for Connect's existing Instagram Login adapter. The newer guide and older reference pages are not fully consistent about supported combinations. No current dashboard or live account was inspected in this research. ([Unified Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login), [eligibility](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/eligibility-and-troubleshooting))

Google likewise places the Cloud project/OAuth client with the service operator. Offline authorization supports server-side refresh while the grant remains valid, but external applications in Testing normally receive seven-day refresh tokens for scopes beyond basic sign-in. This is a potential development reconnect cause, not a diagnosis of the owner's current account. Production verification and actual scope/grant state require separate evidence. ([Google web-server OAuth](https://developers.google.com/identity/protocols/oauth2/web-server), [token expiration](https://developers.google.com/identity/protocols/oauth2), [production verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification))

## Managed analytics can avoid Connect operating a Meta app

**Zernio, formerly Late, is the first evaluation candidate**, not an approved supplier. Its documentation supports direct Instagram Login without a Page, professional accounts, tenant profiles and analytics-only connection scopes. Its product page states that its Instagram permissions are approved; that is a vendor claim requiring confirmation for Connect's contracted use. Embedded customer analytics is explicitly documented. Exact redistribution rights, data region, deletion obligations, metric coverage and live account acceptance remain unverified. ([Rebrand](https://zernio.com/rebrand), [Instagram API](https://docs.zernio.com/platforms/instagram), [scoped connections](https://docs.zernio.com/guides/connecting-accounts), [approval claim](https://zernio.com/instagram-mcp), [multi-tenant analytics](https://docs.zernio.com/multi-tenant/analytics))

| Route | Documented cost/useful distinction | Remaining limitation |
|---|---|---|
| Connect direct adapters | Existing code; no managed-provider subscription selected | Connect operates its application/reviews; infrastructure and operational costs remain |
| Zernio managed analytics | Monthly graduated account meter: first two free workspace-wide; accounts 3–10 USD6, 11–100 USD3, 101+ USD1 | Confirm exact metrics, retention, rights and all applicable meters before purchase |
| Ayrshare | Launch USD299/month for ten profiles; Business USD599 with thirty; embedded widget ordinarily needs USD300 Max Pack | Profile is a customer/brand unit across networks, not a single connected account; packaging requires confirmation |
| Phyllo/InsightIQ | Custom quote; provider states it handles app approvals and partnerships | Current direct Instagram/Page requirements need confirmation |
| EnsembleData public monitoring | Starts USD100/month for 1,500 daily units | Public observations only; endpoint units and permitted SaaS redistribution need review |

Zernio's current social meter includes publishing and analytics, with no separate analytics add-on or fixed social base displayed. **Twenty connected accounts calculate to USD78/month**, or USD7.80 per creator in the illustrative case of ten creators with two accounts each. The free allowance is shared across the vendor workspace. This excludes tax, Connect hosting/support and other products, and is not a quote or proof of profitability for an agency with many clients. Ayrshare's widget cost can make low-volume onboarding materially more expensive. ([Zernio social pricing](https://docs.zernio.com/pricing/social), [all pricing meters](https://docs.zernio.com/pricing), [Ayrshare pricing](https://www.ayrshare.com/pricing/), [widget requirements](https://app.ayrshare.com/docs/multiple-users/connect-widget), [Phyllo pricing](https://www.getphyllo.com/pricing), [EnsembleData pricing](https://ensembledata.com/pricing))

Managed APIs still require integration, consent, account eligibility and server-verified tenant/account binding. They do not promise that every history/metric exists. Zernio documents cached analytics and provider-specific delays; query windows are not a guarantee of historical daily completeness. A provider outage must show missing/stale data while first-party attribution continues. Public monitoring cannot silently replace private authorization. ([Rate limits/freshness](https://docs.zernio.com/guides/rate-limits), [analytics integration](https://docs.zernio.com/multi-tenant/analytics), [EnsembleData terms](https://ensembledata.com/terms-and-conditions))

## Hybrid means evidence composition around one money ledger

The proposed design keeps the existing ledger and First/Last/Linear engine. Eligible tracked touches and verified business outcomes support deterministic credit. Declared usernames, authorized social aggregates and optional public observations enrich interpretation with their provenance. Future self-reported acquisition, coupons, platform-reported credit and modeled estimates need their own reviewed contracts and remain separate from recorded-money totals. A view does not prove a visit; a coupon does not identify a viewer; a survey does not prove payment. These are engineering recommendations drawn from the repository's existing trust boundaries, not claims that VidWorth publishes these exact rules.

```mermaid
flowchart LR
  C[Declared content and tracked links] --> W[Eligible website journey]
  W --> A[Existing attribution engine]
  P[Verified payment and refund ledger] --> A
  A --> R[Evidence-labelled reporting]
  S[Optional authorized social analytics] --> R
  O[Optional public observations] --> R
```

The inspected code deliberately keeps the tracker subject token private. Its existing ten-minute identity handoff supports verified backend form/login assertions; it is not a cross-domain session transfer. HTTP202 and daily diagnostics do not prove an isolated test event was stored, and public `internal=true` is rejected. A2.0 therefore starts with honest configuration checks and read-only operator observations. Real isolated probes and destination-bound outcome association require the concrete API/schema/lifecycle decisions in the A2 packet. The inspected code base is main `59b338c` plus reviewed A1 evidence at `81376cc`; no new application test results are claimed here.

The implementation agent can start the bounded existing-contract increment without waiting for a supplier or choosing new attribution mathematics. Use this instruction with the prepared branch:

```text
Read AGENTS.md and specs/021-growth-backlog/implementation-prompt-021-a2-hybrid.md.
Start Phase 0, then implement and verify A2.0 under D-116.
Keep later probe, continuity, supplier and evidence-rule decisions explicit.
```

The distinguishing service should make source loss and uncertainty visible while preserving useful verified revenue measurement. Delivering that first reduces dependence on a social provider and avoids charging customers for an apparently connected account whose data cannot support the promised result.
