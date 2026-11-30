# Spec 021: execution tracker

Updated: 2026-11-30 (D-122). This is the delivery map for the selected G01-G22 program. A1 (PR 25) and B1.1 Shopify (PR 26) are merged under D-119. The other units are not started unless their row says otherwise. Frontend PR 24 is merged. No checkmark here is an implementation result unless accompanied by exact-head evidence.

Delivery order (D-120, replacing the order of D-117): L0 (the local live runner), H1 (the hybrid catalog, manifest and conformance kit), IG-P (Instagram public profiles), then Wave A (A2, A3.1, A3.2, A3.3, A4.1, A4.2, A5, A6.1, A6.2, A6.3, A6.4, A7), Wave B (B1.2, B2.1, B2.2, B2.3, B3.1, B3.2, B4.1, B4.2, B5 and the B1.1 follow-ups) and Waves C, D and E in the order of this table. One unit per pull request against `main`, none merged by the implementing model, and never more than two unit pull requests unmerged at once; a unit may stack on the head of a previous unit whose pull request waits for review, as its pull request states. Each wave sends the owner one decision request with every GP row and provider choice it needs, after the fact sheets and contracts of all its units; a new dependency, an AI provider or model (D1), a replay recorder (E1), prices or entitlements (GP-12) and any spending are asked separately. HE-01 to HE-06 and HE-08 are approved, and HE-07 is amended to build IG-P now (D-120). Spec 021 is complete only when every unit below is merged or explicitly deferred by the owner; LinkedIn and X stay deferred (D-063).

## Preparation evidence

| Item | Status | Evidence |
|---|---|---|
| Selected capability inventory and audience boundaries | Recorded | D-112, preparation `992e12c` |
| Frontend-first prerequisite | Satisfied | D-113, PR 24 merge `59b338c`, [review](../018-react-workspace/merge-review-remaining.md) |
| Planning branch reconciled with completed frontend | Complete | Merge `1b5297f`; application tree equals merged main at `59b338c` |
| Functional specs, decisions, test matrix and agent prompt | Prepared for owner review | D-114; this packet's publication commit supplies the document revision |
| Provider live/access checks for new integrations | Not performed | [Provider register](provider-readiness.md) |
| New application tests | Not run for documentation-only preparation | Run relevant cases when an approved implementation begins |

## Slice order and gates

| Slice | Deliverable / G IDs | Dependencies | Required decisions before application changes | Completion evidence |
|---|---|---|---|---|
| A1 | Connection recovery / G01,G22 | Completed 018; existing 009 API | GP-01: approved (D-115); independently reviewed and corrected on `codex/spec-021a1-connection-recovery`; publication authorized by the owner's review request | Original `0b89237` and its verified correction commit identified in the [review](review-021-a1-2026-11-29.md): 750 unit tests, all static/build checks, 12 targeted Chromium/Firefox cases after the first correction and 6 after the second; A1-01..12 and wider predecessor journeys in the [evidence](evidence-021-a1.md). [PR 25](https://github.com/nebo23/tracking_sys/pull/25), opened at `81376cc` under D-117, merged at `0335642` under D-119 |
| L0 | Local live runner on `main` / G22 | `codex/local-live-accounts` (`9c3187e`, D-110 there) | D-120 (4); its decision renumbered D-121 | Implemented and verified on `codex/spec-021l0-local-live` ([evidence](evidence-021-l0.md)): the runner, `app.native_backup`, `--check` and the owner guide; native upgrade rehearsed on a disposable database; 1,137 unit and 891 integration cases passed. [PR 27](https://github.com/nebo23/tracking_sys/pull/27) merged at `2520589` under D-123 after Claude's [merge review](merge-review-021-l0-h1.md) |
| H1 | Hybrid catalog, manifest and conformance kit / G01,G22 | 009 runtime, 018 connection screens | HE-01 to HE-05 (approved, D-120); contract of section 6.3 of the [proposal](hybrid-connect-engine.md) | Implemented and verified on `codex/spec-021h1-provider-catalog`, stacked on L0 ([evidence](evidence-021-h1.md)): the manifest, the catalog read, the conformance kit for all 11 adapters and the catalog-driven connect dialog; 1,170 unit, 895 integration (one unrelated billing timing flake, passing on rerun), 774 frontend unit cases and journeys 10, 13, 14, 19, 20 and 28 in Chromium and Firefox. [PR 28](https://github.com/nebo23/tracking_sys/pull/28) merged under D-123 after Claude's [merge review](merge-review-021-l0-h1.md) |
| IG-P | Instagram public profiles by username / G10,G22 | H1; the owner's connected Instagram professional account | HE-07 as amended (D-120); fact sheet of the login route, provider rules, rate limits and retention before any code | Implemented on `codex/spec-021igp-instagram-public-profiles` under D-122 ([evidence](evidence-021-igp.md)): the reader `instagram_public`, migration `0036_public_profiles`, the five routes, the daily read, the Connections section and the Content panel, journey 29, and the [owner live-check guide](../../docs/engineering/live-checks/instagram-public.md). Unit, frontend and journey checks passed in both browsers. Brought up to date with `main` at `39ce897` and open for review as [PR 29](https://github.com/nebo23/tracking_sys/pull/29), not merged. The full integration suite runs during Claude's review, and the mutation check runs when the owner says that memory is free (D-125); the three corrected modules passed. Follow-up: Unified Login |
| A2 | Installation and continuity / G06,G22 | 003-006; approved destination contract | GP-03 and API/schema if needed | Approved (D-122), pending: Wave A request ([preparation](wave-a-preparation.md) section 1; D-116 packet pushed at `3979092`) |
| A3.1 | Tally / G02 | A2 or reviewed existing source-reference contract | GP-02 + Tally fact/field/schema packet | Approved (D-122), pending: Wave A request ([preparation](wave-a-preparation.md) section 2) |
| A3.2 | Typeform / G02 | A3 shared boundary | GP-02 + Typeform-specific packet | Approved (D-122), pending: Wave A request ([preparation](wave-a-preparation.md) section 3) |
| A3.3 | ClickFunnels / G02 | Verified access/version and A2 | GP-02 + provider packet | Approved (D-122), pending: Wave A request ([preparation](wave-a-preparation.md) section 4) |
| A4.1 | Cal.com reconciliation, Calendly / G03 | Existing booking contract | GP-02 + Calendly mapping/access packet | Approved (D-122), pending: Wave A request ([preparation](wave-a-preparation.md) section 5) |
| A4.2 | GoHighLevel / G03 | Existing CRM contract and reviewed ownership | GP-02 + location/signature/stage packet | Approved (D-122), pending: Wave A request ([preparation](wave-a-preparation.md) section 6) |
| A5 | ManyChat/referral continuity / G05 | A2 and authenticated workflow | GP-02 + sender/data purpose | Deferred to the end of Wave A (D-122): the owner pastes the documentation or decides again ([preparation](wave-a-preparation.md) section 7) |
| A6.1 | Stripe / G04 | Existing evidence/ledger | GP-04 + Stripe event/schema packet | Approved (D-122), pending: Wave A request ([preparation](wave-a-preparation.md) section 8) |
| A6.2 | Whop / G04 | Shared payment boundary | GP-04 + Whop packet | Approved (D-122), pending: Wave A request ([preparation](wave-a-preparation.md) section 9) |
| A6.3 | Kashier / G04 | Shared payment boundary | GP-04 + Kashier packet | Approved (D-122), pending: Wave A request ([preparation](wave-a-preparation.md) section 10) |
| A6.4 | Paymob read/reconciliation / G04 | Existing approved callback trust | Read access/cost/backfill packet | Deferred to the end of Wave A (D-122): the owner pastes the documentation or decides again ([preparation](wave-a-preparation.md) section 11) |
| A7 | Content funnel/health / G07,G22 | Existing reports plus available A evidence | GP-05 + precise read contract | Approved (D-122), pending: Wave A request ([preparation](wave-a-preparation.md) section 12) |
| B1.1 | Shopify / G08 | Ledger and reviewed cross-source correlation | GP-04 + Shopify/API/schema packet: approved (D-118, with amendments A1-A4; Q-015 open for cash on delivery), implemented ([fact sheet](fact-sheet-021-b1-1-shopify.md), [entry review](entry-review-021-b1-1-shopify.md) with GP-04 and SH-1 to SH-9, [evidence](evidence-021-b1-1-shopify.md)) on `codex/spec-021b1-shopify`, based on `81376cc`; [PR 26](https://github.com/nebo23/tracking_sys/pull/26) reviewed in the [merge review](merge-review-021-b1-1-shopify.md), R021B11-01 to R021B11-03 corrected at `e132774`, and merged under D-119 | Store and processor overlap covered by GP-04 authority and the A1 confirmation in both orders (T07); scale follow-ups, Q-015 and Q-012 open |
| B1.2 | WooCommerce / G08 | B1 commerce boundary | GP-04 + WooCommerce/SSRF packet | Pending store and network cases |
| B2.1 | Salla / G08 | B1 shared concepts; provider feasibility | GP-04 + Salla packet | Pending |
| B2.2 | Zid / G08 | B1 shared concepts; provider feasibility | GP-04 + Zid packet | Pending |
| B2.3 | Custom store contract / G08 | Reviewed trust classification | GP-04 + signed intake/schema | Pending |
| B3.1 | Existing Meta operational completion / G09 | 014/016 and existing decisions | Live check separately authorized; synthetic improvements bounded | Pending explicit operation evidence |
| B3.2 | Google Ads read measurement / G09 | 009 runtime | GP-06 + access/report/schema packet | Pending spend reconciliation |
| B4.1 | Facebook Pages / G10 | 009 runtime | GP-06 + provider metric packet | Pending |
| B4.2 | TikTok / G10 | 009 runtime; correct API product | GP-06 + provider metric packet | Pending |
| B5 | Organic/paid outcomes / G11,G22 | Compatible spend, ledger and mappings; C2 for qualification | GP-05 + report contract | Pending deduplicated totals |
| B1.F | B1.1 follow-ups / G08,G22 | Merged B1.1 (`8e77e40`) | Wave B request: R021B11-04 (re-authorizing a limited store), the overlap-check race, Q-015 (cash on delivery), the per-run turn of the 009 runtime and the bulk 007-B projection; D-124: the owner live-check guide of B1.1 and the store address forms (a full address and `admin.shopify.com/store/<name>`, converted to `<name>.myshopify.com`) | The D-124 guide and address forms are delivered with IG-P, the next unit that changes the connect dialog; the other follow-ups are pending |
| T.F | Intermittent integration tests / G22 | Merged L0 and H1 (`39ce897`) | None, test-only changes (D-125); O-2 of the [L0 and H1 merge review](merge-review-021-l0-h1.md) | Pending, `bl06` first: `test_bl06_webhook_signature_bound_and_rate` refuses a timestamp 301 seconds ahead, one second beyond the 300-second window, so a slow run crosses it (widen the margin); `test_rv06_erasure_waits_for_reservation` waits with a fixed time limit (make the wait load-independent); `test_v01_foreign_scopes_reveal_nothing` asserts that the text `777` is absent from an answer with random identifiers (compare parsed values) |
| C1 | Aggregate audience / G12 | Approved 010/011 audience capabilities | GP-07 + dimensions/schema/privacy | Pending aggregate/suppression cases |
| C2 | Intent and declared fit / G13 | 006, qualified source events, offer config | GP-08 + rules/fields/retention/schema | Pending no-proxy and lifecycle cases |
| C3 | Observed value/cohorts / G14 | 007/008 and eligible associations | GP-08 + report/cohort definitions | Pending ledger/maturity cases |
| C4 | Tags/content analysis / G15 | Compatible content/report data | Tag schema and comparison/calibration rules | Pending equal-age cases |
| D1 | Read assistant/MCP / G17 | Stable permitted report APIs | GP-09/12 + provider/dependency/data contract | Pending tool/adversarial cases |
| D2 | Bulk link/content maintenance / G16 | Managed links and provider write feasibility | GP-10 + write scopes/job/undo design | Pending conditional-undo cases |
| D3 | Alerts/workflow delivery / G18 | Stable events and existing jobs | GP-10 + destination/signature/retry schema | Pending delivery/revocation cases |
| D4 | Kit/Klaviyo/Mailchimp / G19 | Existing source/identity boundary | GP-02/10 + separate provider packets | Pending per-provider cases |
| D5 | Agency rollups/shares/PDF / G20 | 016-C/018 branding | GP-10 + exact sharing/rendering changes | Pending scope/artifact cases |
| D6 | GA4/Search Console; Snapchat feasibility / G10 | Runtime and verified property/API product | GP-06 + each provider packet | Pending |
| E1 | Optional replay / G21,G22 | Consent/lifecycle and measured costs | GP-11/12 + recorder/security/data/schema | Pending E1-01..08 |

## Rules for updating the tracker

Use `preparing`, `awaiting named decision`, `approved`, `implementing`, `verified`, `under review`, `merged` and separate live/production status. Record a concrete head and evidence link when moving to verified. A partially delivered multi-provider row stays partial and names the completed providers; a generic adapter is not completion of all names.

One independently reviewable slice at a time. New implementation branches start from current merged main under D-023, for example `codex/spec-021a1-connection-recovery`. Carry the relevant reviewed preparation without overwriting newer decisions or unrelated app work. Keep this planning branch for program documentation and reconcile changes back through the authorized workflow. No PR/merge permission is inferred from D-051 publishing authority.

## Commercial validation before pricing

Prepare a measured worksheet for candidate USD29/59/99 tiers, not a billing migration. For each: agencies/clients/connections, monthly events, sync/backfill calls, history/storage, export jobs, AI tokens, replay bytes, support time, infrastructure and provider/license costs. Distinguish gross subscription revenue, collection/tax/merchant fees, direct service cost and support assumptions. Test both typical and high-usage cases; pricing is not sustainable merely because average API cost is small.

Proposed guardrail under GP-12: direct service costs at or below 25% of net subscription revenue in the measured case, with transparent hard usage limits or opt-in metered extras for AI/replay. The owner decides exact prices, entitlements, overage policy and spend. Existing 017-C Paddle prices remain operator-configured and unchanged by this plan.
