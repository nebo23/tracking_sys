# Connect content, advertising and audience program

Date: 2026-11-29, Africa/Cairo. Authority: D-112. Status: capabilities selected; implementation follows completion of the current frontend. Proposed waves below are delivery recommendations, not approved schemas, dependencies, scoring weights, retention periods, commercial limits or live provider access.

## 1. Owner decision and outcome

The owner selected one Connect product that serves both content-led growth and paid advertising, combining the creator-to-revenue capabilities discussed in the VidWorth comparison with Connect's existing agency, ledger, attribution and advertising foundations. The owner asked to include the discussed features, connect Shopify, WooCommerce and other ecommerce systems, and understand the audience's buying suitability. The explicit order is to finish the frontend first, then add the new capabilities.

The product outcome is a continuous, inspectable path from content or advertising, through observed visits, consented leads and bookings, to verified payments, refunds and net revenue. Audience reporting explains the available aggregate audience and the evidence about known leads/customers. It does not identify every viewer or infer a person's income from watching a video.

This document records the complete selected feature program. It changes no application code, live provider, native database or existing frontend work. The combined social analytics and attribution launch scope is preserved. LinkedIn and X remain deferred under D-063. Final commercial prices remain open; the owner's prior sub-USD100 target is a design constraint to cost, not a published unlimited plan.

## 2. Finish the active frontend first

Observed snapshot, not a new test run: main at b368874 includes PR 23. The active codex/spec-018-remaining-screens branch contains P1 at 3c73ba8, Billing P2 at 150e243 and People P3 at eebc1ad. Privacy changes are in progress. Its [entry review](https://github.com/nebo23/tracking_sys/blob/eebc1ad/specs/018-react-workspace/entry-review-remaining.md) and [phase evidence](https://github.com/nebo23/tracking_sys/blob/eebc1ad/specs/018-react-workspace/evidence-018-remaining.md) govern that work.

Before the new feature implementation begins:

1. Finish P4 Privacy and data, P5 agency branding for client viewers, and P6 design records and whole-round verification, preserving the approved scope.
2. Verify English/Arabic, light/dark, responsive layouts, authorization and accessibility on the integrated frontend.
3. Resolve or disposition the documented browser failures with evidence. A rerun at a favorable time is not proof that the time-dependent journey 21 behavior is correct; distinguish product behavior from fixture/time assumptions. Record the intermittent journey 19 investigation as well.
4. Present the completed frontend for the existing review/PR workflow. Merge retains its separate owner decision; do not merge merely to unblock this program.
5. Reconcile the frontend and local-account decision-number collision when their records are integrated. D-112 does not silently rename their D-110 entries.

Do not take over, reformat or merge the actively edited frontend worktree from the planning branch. This program's preparatory documents can be maintained now; new application features wait for that frontend completion record.

## 3. Selected capability inventory

All rows below belong to the selected product program. A provider name is a target for a reviewed adapter, not a statement that the provider already granted access or that a fixture constitutes a live connection. Existing foundations must be reused rather than implemented again.

| ID | Capability | Existing foundation | Required addition or completion | Proposed wave |
|---|---|---|---|---|
| G01 | Reliable source onboarding | 009 runtime and 010/011 adapters | First successful sync, reconnect/backfill controls, clear demo versus live state and actionable connection diagnostics | A |
| G02 | Native forms and funnel integrations | 004/005 events and 015 signed intake | Tally, Typeform and ClickFunnels adapters; documented Framer/Webflow/WordPress installation and a verified submission-to-lead path | A |
| G03 | Bookings and named CRM integrations | Cal.com and provider-neutral CRM/booking intake | Calendly and GoHighLevel; complete booking changes/cancellation and verified-payment association; extend to other named CRMs from customer demand | A |
| G04 | Creator payment integrations | Paymob, evidence store and 007 ledger | Stripe, Whop and Kashier; missed-event reconciliation and Paymob reads/backfill; actual capture/refund/chargeback semantics | A/B |
| G05 | DM-to-content attribution | 015 WhatsApp ad-referral capture | ManyChat and supported comment/DM referral evidence; never invent the source of an untagged conversation | A |
| G06 | Source continuity through the funnel | Managed links, UTM provenance and consented tracker | Preserve eligible source references through approved cross-domain paths, embeds, forms and checkout; identify the step where evidence is lost | A |
| G07 | Content revenue workspace | 016 social and attribution reports | One content view combining separately defined social performance, observed visits, qualified leads, bookings, verified payments, refunds and model-labelled net credit | A |
| G08 | Ecommerce integrations | Ledger, signed evidence and identity contracts | Shopify and WooCommerce first; Salla and Zid next; an extension contract for custom stores and additional platforms, with orders, refunds and reconciliation | B |
| G09 | Paid advertising measurement | 014 Meta spend/CAPI and 016 ROAS | Complete authorized operational validation; extend read measurement to Google Ads; creative/campaign costs and outcomes with currency, source-day and attribution definitions intact | B |
| G10 | Additional social and site sources | 009 runtime | Facebook Pages and TikTok, then GA4/Search Console and demand-led Snapchat feasibility; 012/013 remain deferred | B/D |
| G11 | Unified organic and paid reporting | Separate social, spend, revenue and ROAS reports | Campaign/content mapping, qualified lead cost, conversion cohorts and blended views; one sale cannot be counted twice because multiple channels claim it | B |
| G12 | Aggregate audience intelligence | Existing social facts | Provider-supported audience distributions by relevant source/content level, with coverage, thresholds, freshness and unsupported states | C |
| G13 | Known-lead fit and intent | 006 identity and journey | Separate explainable intent and offer-fit indicators; optional declared budget/use case/timing; unknown when evidence is missing | C |
| G14 | Observed customer value and cohorts | 007 ledger and 008 attribution | Actual order value, repeat purchases, refunds, recorded value to date, retention/conversion cohorts and comparable content-age windows | C |
| G15 | Content analysis and recommendations | 016 reports | Campaign/topic/format tags, comparisons at equal publication age, explicit engagement denominators and coverage-aware alerts | C |
| G16 | Bulk content and link maintenance | Managed links; YouTube read adapter | Per-video link generation, proposed description/comment changes, preview, per-item result and undo; later AI-assisted catalogue maintenance with write permissions reviewed | D |
| G17 | AI assistant and MCP | Role-aware API, audit and evidence | Source-cited answers; tenant-scoped read tools first; bounded reversible actions with preview, confirmation and audit; provider-specific data permissions | D |
| G18 | Business automation and notifications | Jobs and scheduled-report contracts | Lead/booking/payment alerts, approved triggers/actions, Zapier/n8n integrations and signed outbound webhooks with retry, deduplication and delivery history | D |
| G19 | Lifecycle email integration | Source and identity contracts | Kit, Klaviyo and Mailchimp as reviewed sources where useful; preserve provider event semantics and do not treat an email open as proof of intent or revenue | D |
| G20 | Agency reporting and sharing | 016-C exports/schedules/branding; active viewer-branding UI | Agency-wide rollups, safe external report sharing, templates, printable/PDF delivery and useful digests; do not duplicate the branding work already in 018 | D |
| G21 | Session replay | Historical 021 backlog only | Optional consented website replay attached to the eligible known journey; mask before transmission, bound storage, enforce deletion and access; design before recorder selection | E |
| G22 | Tracking quality and trustworthy comparisons | Explicit missing/stale states, diagnostics and ledger reconciliation | Installation checks, evidence-loss diagnostics, attributable/unattributed revenue, duplicate/refund reconciliation, synchronization alerts and meaningful performance budgets | A through E |

G08 is an extensible commerce objective. It does not promise that every ecommerce vendor will be available at once or that a generic webhook is equivalent to a maintained native connector. G09 concerns measurement and reviewed conversion delivery; it does not authorize changing live advertising budgets, launching campaigns or uploading customer audiences.

The historical backlog still contains unselected options, including enterprise SSO, mobile SDKs, partner payouts, global creator discovery/listening databases and causal experiments. Do not interpret this selection as approval of all 109 original source features or every historical idea. Additional attribution models can be evaluated separately; the existing First Click, Last Click and Linear models already support reviewed windows from 1 to 90 days, with a 30-day default.

## 4. Audience intelligence: what the product can honestly establish

The owner's question has several different evidence levels. Keep them separate in the API, explanation and future interface. The following design boundaries are recommendations for the detailed audience packet, not final field/schema or retention approval.

| Evidence level | Examples and origin | Useful answer | Boundary |
|---|---|---|---|
| Aggregate platform audience | Available country, age-band, gender, device or traffic-source distributions from authorized platform reports | Which reported segments consume the content, and how the available groups change | Aggregate statistics are not named viewers. Supported dimensions and combinations differ by provider; account-level insights must not be labelled per-Reel. |
| Consented known-person behavior | Eligible visits, repeat visits, price-page views, a booking start or a voluntarily submitted form | Which known lead shows stronger observable purchase intent and why | A page visit is neither income nor verified ability to pay. Do not assume the site visitor is every person who watched a video. |
| Voluntarily declared commercial fit | A budget band, product need, business use case and intended purchase timing supplied for that purpose | Whether the stated need and budget fit a particular offer | Label as self-reported, time-bounded and potentially stale; no undisclosed income estimate. |
| Observed transaction history | Confirmed payments, refunds and repeat purchases in the client's ledger | What that customer has actually bought and the recorded net value to date | Past spending does not establish current affordability. Observed value is not automatically predicted lifetime value. |
| Business cohort | Properly linked, sufficiently supported content/campaign conversion cohorts | Which observed sources bring more qualified leads, purchasers or net value | Do not join a platform demographic aggregate to identifiable customers or claim that all viewers have the cohort's attributes. |

Official YouTube documentation lists aggregate demographics and other supported dimensions, with report-specific combinations. Meta's IGUser Insights reference lists reached, engaged and follower demographic metrics and can return insufficient-population errors. These establish candidate reporting surfaces, not availability for every account or every individual Reel. The Meta reference opened here uses the Facebook Graph route; compatibility with Connect's Instagram Login route, required scopes and exact thresholds must be reverified in the detailed packet. Neither referenced catalog provides an individual viewer income or affordability field. [YouTube channel reports](https://developers.google.com/youtube/analytics/channel_reports), [YouTube dimensions](https://developers.google.com/youtube/analytics/dimensions), [Meta IGUser Insights](https://developers.facebook.com/docs/graph-api/reference/shadow-ig-user/insights/).

Recommended audience contract requirements:

1. Keep audience profile, intent, declared budget fit and observed value as separate outputs. Never substitute one for another or collapse them into an unexplained wealth score.
2. For a score or label, expose the evidence, time range, rule version and missing inputs. Numeric weights and thresholds require calibration against permitted outcomes before being presented as predictive.
3. Do not infer individual income, wealth or ability to pay from age, gender, ethnicity, religion, location, device price, appearance, accent or viewing behavior. Do not use those proxies to decide budget fit. Aggregate audience reports remain a separate descriptive product.
4. Do not deanonymize platform viewers, acquire private financial data, infer sensitive characteristics or bypass a provider's privacy thresholds. Missing, suppressed, unsupported and stale are explicit states, never zero or low-value.
5. Capture budget only when voluntarily supplied for a clear purpose and reviewed data contract. Unknown budget stays unknown. Withdrawal, erasure and retention apply to features and derived scores as well as raw evidence.
6. Use the existing agency/client, identity and financial permissions. Never compare a known customer across unrelated clients or tenants. Do not export person-level scores to an ad platform by implication.
7. Keep a source's definition and denominator; an aggregate YouTube viewer percentage, Instagram reach and website conversion rate cannot be merged as one undifferentiated audience count.
8. Calibration must test incomplete histories, delayed events, refunds, shared devices, changed identifiers and rejected consent. A model must not claim causal lift from observational attribution.

Synthetic acceptance example: one known lead revisits a pricing page and begins a booking but supplies no budget; the product can report stronger observed intent and unknown budget fit. A second declares a budget band matching the offer; the product reports declared fit without claiming verified affordability. A third has confirmed purchases and refunds; the ledger supplies observed net value, separately from any current intent indicator. None of these examples reveals the identity or income of anonymous social viewers.

## 5. Proposed development waves after the frontend

These waves organize the selected scope. They are not delivery dates or a requirement to implement the entire program before a useful release.

| Wave | Concrete reviewable outcome | Exit evidence |
|---|---|---|
| A: Reliable content-to-sale path | G01-G07 and G22, implemented in small provider-specific slices | A permitted content link produces a consented lead/booking, verified sale and refund; source evidence survives or its loss is explained; isolated tenant and replay tests pass |
| B: Commerce and paid measurement | G08-G11, with the highest-value providers first | Store evidence reconciles to the ledger; repeated callbacks/backfills do not duplicate sales; paid and organic reports reconcile without cross-currency sums or double credit |
| C: Audience and decision support | G12-G15 | Aggregate versus known-person data boundaries tested; declared-fit/intent/value explained independently; unsupported dimensions and small samples remain explicit |
| D: Operational automation and agencies | G16-G20 plus demand-led source extensions | Reversible writes previewed and audited; AI answers cite permitted evidence; signed workflow deliveries reconcile; shared reports respect permissions, expiry and revocation |
| E: Behavioral replay | G21 | Masking verified before transmission, consent and lifecycle tests pass, and storage/support costs fit reviewed limits |

Independent design work can proceed within the selected program, but no new feature implementation starts before the frontend exit above. At that point, publish one entry packet at a time: exact behavior, provider facts, contracts, new data classes, proposed schema/dependencies, acceptance tests, failure states, costs and remaining owner decisions. Do not ask the owner to reapprove the already selected high-level feature list.

Specs 019 and 020 continue to gate production release. Existing D-110 authority for the owner's own social accounts is not authority for new providers, public customers, live payments, advertising writes or customer-data upload. Synthetic fixtures and disposable databases remain the default for newly specified work.

## 6. Evidence and competitive interpretation

The [repository and market audit](https://github.com/nebo23/tracking_sys/blob/59b91eb/reports/Connect%20platform%20readiness%20and%20market.md) documents the current foundations and operating limits. The later [VidWorth product page](https://www.vidworth.co/) advertises replay, intent scoring, payment integrations, AI/MCP and content-revenue workflows. Its [documentation](https://www.vidworth.co/docs) describes link propagation, booking/form integrations, batch description changes and the assistant. These are vendor-described capabilities, not independently verified product benchmarks. Their [product explanation](https://www.vidworth.co/news/introducing-vidworth-revenue-attribution-built-for-youtube-agencies) also distinguishes attribution evidence from causal proof.

Competing on content and advertising means delivering a more useful, trustworthy workflow for a defined customer at an affordable cost. No feature count establishes that Connect is better at everything. Measure onboarding completion, attribution coverage, reconciliation accuracy, reporting effort, source freshness and cost per active client; do not promise unlimited AI, replay, provider calls or support below the price target without evidence.
