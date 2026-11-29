# 021-A: reliable content-to-sale workflow

Status: functional specification prepared under D-114; implement only the specifically approved slice. Covers G01-G07 and G22. Apply the [shared design](../design.md), [decision packet](../decision-packet.md) and [verification matrix](../verification-matrix.md).

## User outcome

An agency connects a creator's supported accounts, creates a tracked content link, observes a consented submission or booking and sees verified payments/refunds attributed with an explicit model. When a step is missing, the interface says where the evidence stops. Nobody has to assume that OAuth success means data exists or that a lead represents money.

## Delivery units

### A1: connection status and recovery — G01/G22

Use the [complete first-slice contract](../first-slice-021-a1.md). GP-01 is the only new implementation-scope approval. No new schema, package or live call. Reuse existing sync, reconnect and coverage rather than redesigning the runtime.

### A2: source continuity and installation verification — G06/G22

**Story:** a manager tests an installed tracker and a configured content-to-form/checkout route and can see whether eligible source evidence survives each boundary.

Required behavior:

- Inventory tracker installation, registered domains, consent state, content link, destination and supported embed/form/checkout boundaries. A synthetic test event is labelled and excluded from customer metrics and financial postings.
- Start with first-party pages and the existing subject token; add cross-domain handoff only where the reviewed protocol requires it. Bind any handoff to the same client and approved destination, enforce expiry/replay rules, and scrub it from visible URLs/history where technically possible.
- Validate exact `postMessage` origins and allowlisted data. Preserve evidence through an iframe only with supported cooperation. Report blocked storage, rejected consent, unsupported embed, stripped reference or unverified destination as explicit failure states.
- Provide installation guides for Framer, Webflow and WordPress using the existing tracker first. A WordPress plugin, marketplace publication or vendor-side installation change is a separate reviewed deliverable, not implied by a copyable snippet.
- Diagnostics contain no raw identifier, signed URL or secret. A user can copy a redacted diagnostic summary for support.

Contract work before implementation: document existing token suitability; if insufficient, review GP-03's handoff API, token class, uniqueness, expiry and deletion. Define a bounded installation-check result with step, evidence source, observed time, state and corrective action. Do not create a server-side arbitrary-URL fetcher without SSRF restrictions and scope review.

Acceptance: the same synthetic person reaches a consented form across an approved boundary; an unapproved domain, expired/replayed token, altered hidden field, revoked consent and erased subject do not establish association. A failed check never posts a real conversion. Missing installation or an uncooperative iframe remains visible and repairable.

### A3: forms and funnels — G02

**Order:** Tally, Typeform, then ClickFunnels; one native adapter per reviewable slice. ClickFunnels begins with current-version access/signature feasibility, not an assumed common protocol.

Each source has a verified form/funnel ownership binding, external form identifier, credential/signing configuration, mapped allowlisted fields and last accepted/rejected event summary. Implement submission received as a lead event with deduplication on the provider's stable submission reference. Only map fields needed for identity/purpose and expressly selected offer questions; do not store arbitrary answers, uploads or sensitive free text.

Hidden attribution fields are untrusted hints. The adapter qualifies them through A2 and existing identity/consent rules. Provider authentication proves origin but does not prove the visitor consented. Field renames, deleted forms, unknown field IDs, retries, duplicate submissions and later deletion must have explicit behavior. A failed mapping is held or reported, not partially converted into a misleading qualified lead.

Before code: GP-02 plus one provider's signature bytes/encoding, event catalog, ownership, receipt key, field map, data policy and migration/API addendum. Tally's documented example serializes JSON; Typeform's verification uses the received payload. Preserve and test each provider's exact signing contract; do not blindly substitute a generic serializer.

Acceptance: signed eligible submission creates one lead on repeated delivery; forged/foreign-account events create none; absent consent leaves no attributed person; unknown field never becomes a budget or identity field accidentally. A provider form completion never posts revenue.

### A4: bookings and CRM — G03

**Order:** verify existing Cal.com behavior, then Calendly, then GoHighLevel. Reuse the existing booking and CRM contracts. Other named CRMs require demand/evidence, not scope expansion by implication.

- Booked, rescheduled and cancelled refer to the same business booking identity where the provider establishes that relationship. Preserve original creation and current schedule/status; handle cancellation-before-create and repeated reschedules deterministically.
- A booking is an intent/outcome signal, not a paid sale. Associate to a known lead only through eligible evidence. Unknown attendee identity remains unassociated rather than matched by a guessed name.
- CRM stages are configured per client/pipeline and versioned. A won stage reports a won deal; a paid value requires a matching verified ledger sale. Handle stage rollback, duplicate deal notifications and multiple payments separately.
- GoHighLevel account/location binding is mandatory. Verify the current signature protocol and key rotation; do not assume a configurable workflow POST has the same authenticity as a Marketplace event.

Before code: GP-02, event/status mapping, relationship keys, tenant ownership and policy review. Store only necessary scheduling/status fields, not meeting content, notes or full contact records.

Acceptance: reschedule keeps one booking; cancellation updates it; CRM won without payment adds no revenue; wrong location is rejected; retries and backfill agree; erasure prevents replay restoring association.

### A5: DM and comment origin — G05

ManyChat first supplies explicitly configured campaign/content referral evidence from a supported workflow. The product records source provider, flow/campaign/content reference, event identity, occurred time and permitted subject reference. A direct message without qualified origin remains unknown. Existing WhatsApp functionality stays ad-referral capture, not an inbox product.

Prove that the proposed workflow can authenticate to Connect and supply a stable business event ID. If native signatures are unavailable, a customer-configured secret header can authenticate a configured sender but must be labelled accordingly; it is not independent proof of a Meta-originated event. Never accept an unauthenticated URL secret as sufficient evidence for payment or identity ownership.

No message body, contact-list import, inbox scraping, sending messages or automatic replies belongs to this slice. A plan requirement for ManyChat's external requests must be disclosed in setup. GP-02 and exact purpose/field/ownership rules precede storage.

Acceptance: configured content reference reaches the eligible lead journey once; tampering, wrong source, missing reference and revoked credentials are handled explicitly. Unknown DM origin does not get guessed from the most recent post.

### A6: creator payments — G04

**Order:** Stripe, then Whop/Kashier according to verified access; Paymob read/reconciliation completion is a separate sub-slice. Reuse the evidence store and ledger. No payment initiation, refunds issued by Connect, card collection or billing-provider replacement.

For each adapter specify: successful capture events, partial capture, refund/partial refund, void, pending/failed, dispute opened/won/lost, subscription renewal, currency, integer amount, immutable parent/payment references and test/live separation. A subscription renewal is a new verified payment, not an update that duplicates its first invoice. A dispute does not automatically equal a final refund; map the provider's proven semantics and ledger capabilities explicitly.

Server authentication and a client-owned source are mandatory. Check signature rotation, event age where signed, replay, account scope and event API version. Backfill reads need explicit credentials/access and a bounded job; no network call during fixture implementation. Integrate GP-04 before a store and its processor can both contribute money.

Acceptance: one capture of USD100 followed by a USD20 partial refund yields USD80 net, independent of event order/retries; an unsupported dispute stays visibly held rather than invented. Wrong parent/order/account cannot adjust another sale. Browser success URL and test-mode callback post no live revenue. A delayed backfill and webhook produce one financial result.

### A7: content revenue and tracking health — G07/G22

Extend the existing Content/Attribution views: content identity, platform, publication time, selected period, native social measures, eligible visits, leads, qualified leads when C2 exists, bookings, verified sales, refunds and attributed net credit. Link to permitted supporting evidence and report revisions. Do not synthesize unsupported stages before their sources exist.

Content and ad references can have explicit reviewed mappings. Manual mappings need author, version and effective interval; they do not establish identity or financial proof. The content report distinguishes publication cohorts, occurrence periods and attribution windows. Provide source-loss diagnostics, unattributed revenue and last successful stream/ledger updates.

Before code: GP-05, exact report response/pagination and revision consistency; no unapproved frontend join pretending to be an atomic funnel. Existing role restrictions apply to every column and drilldown. Use existing table/filter/export components, English/Arabic and responsive layout.

Acceptance: synthetic content A and B share an eligible sale under the chosen model; total credits reconcile to USD80 after the A6 refund, never USD100 plus the store's duplicate. Missing social history, absent booking source, unavailable qualification and unassigned revenue are distinct. No financial access means no monetary value in UI/API/export.

## Wave exit

Demonstrate one complete supported synthetic content-to-lead/booking-to-payment/refund path and one deliberately broken path with useful diagnostics. Show duplicate, missing-consent, revoked-source, cross-tenant and erased-subject cases. Mark each native adapter's fixture, live smoke, customer-access and production status separately. A native connector is not complete because its name appears in a picker.
