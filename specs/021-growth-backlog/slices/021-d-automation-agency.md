# 021-D: AI, automation and agency operations

Status: functional specification prepared under D-114; GP-06/09/10/12 and precise contracts remain pending. Covers G16-G20, the site-source portion of G10 and G22. Reuse existing scheduling, reports, branding, access and audit.

## D1: evidence-grounded assistant and MCP — G17

Begin with read-only tools for permitted connection health, content performance, attribution explanations, financial summaries and reporting definitions. Scope every call to the caller's agency/client access; the server authorizes, not the model. Define a small tool catalog with validated inputs, bounded date/page/result limits and explicit missing/partial states. Do not provide arbitrary SQL, shell, network fetch or an unbounded "all clients" tool.

Answers cite report/evidence identifiers and as-of times and disclose incompatible currency/model/window/coverage. A question such as "Which video made money?" returns the selected attribution model and net credit; it cannot assert causal impact. Prompt-injected text in content titles, messages or provider metadata is data, not tool authority. A model must not see restricted money or personal fields and then merely be instructed not to repeat them.

Before external AI use: select provider/model and exact dependency, data-minimization contract, retention, budget, concurrency, timeouts and policy fit. No token/identifier-bearing records in prompts or logs. Synthetic provider simulation can be developed only after its local scope/dependency approval. MCP is a delivery interface, not proof of superiority or authorization to disclose data to an arbitrary client.

Later write tools require per-action preview, permission check, explicit confirmation, expiration, idempotency and audit, with execution-time revalidation. Keep payment, financial-ledger mutation, audience upload, advertising budget changes and outreach outside the first catalog.

Acceptance: cross-tenant, revoked-role, prompt injection, stale evidence, cost-cap, empty/partial report and malicious tool-argument cases fail safely. Every numeric answer can be traced to permitted source rows; no fabricated figures when a tool fails.

## D2: bulk content/link maintenance — G16

Generate or select a distinct managed link per content item, propose description or supported comment changes, and show a per-item before/after diff. Preserve unrelated text and formatting. The current YouTube adapter is read-only: write scopes, provider policy and applicable comment operations require a new feasibility/approval packet. Do not promise pinned comments or arbitrary comment editing without API support.

A reviewed execution job records operation ID, content reference, observed source revision/hash, intended change, actor and per-item outcome. Recheck source content before mutation; concurrent external changes cause a conflict requiring a fresh preview. A partial batch remains partially successful, with bounded retry only for retryable items.

Undo is conditional: restore the previous text only if the provider still matches the text Connect wrote. Never overwrite a creator's later manual edit. Failed/expired scope or revoked account stops further items. Preview alone makes no provider call that changes content.

Acceptance: 10-item synthetic batch with successes, rate limits and a conflict has accurate item-level results; retry creates no duplicate action; undo handles unchanged and externally edited items correctly. No live write during fixture verification.

## D3: alerts, signed outbound webhooks and workflows — G18

Start with explicit triggers for connection failure/staleness, tracking gaps, qualified lead, booking and verified payment/refund. Trigger data includes client scope, version, occurrence time, stable delivery/event key and minimum fields. A payment alert is emitted from the verified ledger transition, not from a browser event. Qualification alerts depend on C2's approved rules.

Destinations are configured by an authorized manager, with validated URLs, secret rotation, signing, bounded retry/backoff, delivery history, disabled/dead-letter state and manual retry. Enforce SSRF protections, including redirect/rebinding checks; never send secrets through query strings. Design deduplication across retries and distinguish original event from delivery attempt. At execution, recheck agency/client status, destination authorization and data lifecycle.

Zapier/n8n initially consume a documented signed webhook or approved adapter contract. Marketplace publication, vendor accounts or contact with third parties are separate actions. No automatic email/DM/customer outreach is implied by internal notification capability; named recipient/channel and message templates require their own approval.

Acceptance: failed destination retries with the same event identity; a timeout after remote acceptance does not pretend exactly-once delivery; revoked destination cancels queued disclosures; secret rotation, replay and private-network targets are tested. One refund creates an adjustment notification with parent context, not a new sale alert.

## D4: lifecycle email sources — G19

Kit, Klaviyo and Mailchimp are separate read/source adapters. Begin with selected subscription, click, unsubscribe and campaign-reference events whose access/semantics are verified. Import only approved fields and consent/purpose references. Never import an entire mailing list by default or send campaigns from this slice.

Email opens may reflect privacy proxies and must not establish intent, identity or revenue. A click can be observed source evidence under the reviewed contract, not conclusive human intent. Provider unsubscribe and Connect attribution consent are distinct states; map each explicitly. Stable event and subscriber identifiers stay client-bound and follow erasure/tombstones.

Before implementation: current provider scopes/signature/plan limits, ownership, event catalog, lifecycle mapping, retention and exact schema. Acceptance covers duplicate events, subscription changes, missing source reference, bot/proxy opens, withdrawal and delayed replay after erasure.

## D5: agency reporting and safe sharing — G20

Extend 016-C schedules/exports and the completed 018 viewer branding. Add role-correct agency rollups, reusable report templates and useful digests. Rollups include only permitted clients and comparable measures; financial restrictions apply even to totals. Keep currencies and report definitions visible.

Sharing defaults to named authenticated access under GP-10. If separately approved, bearer links need hashed token storage, limited scope, proposed seven-day expiry, revocation, no indexing, no raw personal data by default and execution-time permission/lifecycle checks. Exports invalidate on relevant erasure/revocation. Scheduled jobs must not preserve an obsolete actor's access.

Printable/PDF reports are new deliverables; select a rendering approach and exact dependency only after comparing installed capabilities and isolation/security cost. A saved CSV and viewer logo do not constitute a complete PDF/sharing feature. Public links and email delivery require specific access/recipient authority, not just a built render function.

Acceptance: an agency user with partial client grants sees only those clients; revoked share/download and expired token fail; totals match permitted reports by currency; branding stays client-viewer scoped; PDF layouts, when approved, render English/Arabic, RTL, long labels and multipage tables correctly.

## D6: GA4, Search Console and Snapchat feasibility — G10

GA4 and Search Console begin as read-only site/search evidence. Verify property/site ownership, report dimensions, quota, latency, thresholding and sampling/aggregation constraints. They are additional measurements, not replacements for Connect's consent/ledger or proof that aggregate users are known people. Prevent double counting when both a tracker and GA4 observe a visit.

Snapchat starts with a documented product/access decision (organic creator versus ads) and a source-specific cost/metric packet. It is selected for feasibility, not promised working native integration. LinkedIn and X remain deferred.

Acceptance: role-scoped property selection, explicit unavailable dimensions, native metric definitions and no aggregate-to-person join. Any implementation uses 009's coverage and retry semantics; no scraping fallback that bypasses approved provider access.

## Wave exit

One read assistant query is reproducible from permitted evidence; one configured synthetic automation demonstrates retry/revocation; one agency report respects mixed grants. Bulk writes, email providers, PDF and additional sources each retain independent evidence and access decisions. Measure model/delivery/render cost before assigning plan entitlements.
