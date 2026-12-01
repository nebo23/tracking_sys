# A2 and hybrid attribution: design

Revision 1, 2026-11-29. A2.0 uses existing contracts and is ready for implementation under D-116. Later interfaces and stores below are explicit proposals for review, not approved migrations or endpoints.

## 1. Preserve the existing evidence chain

```mermaid
flowchart LR
  R[Declared content reference] --> L[Managed link]
  L --> T[Consented website evidence]
  T --> I[Qualified identity and journey]
  P[Verified payment and refund evidence] --> G[Existing ledger]
  I --> A[Existing First Last Linear engine]
  G --> A
  A --> V[Reports with provenance and unknowns]
  O[Optional authorized social analytics] --> V
  U[Optional public observations] --> V
```

OAuth enriches social reporting; it is not a prerequisite for eligible first-party attribution. A browser completion, public view, username, survey or coupon cannot post money. Existing financial authorization and currency/revision reconciliation apply to every result.

## 2. A2.0: exact existing-contract implementation

Extend the installation action of `frontend/src/features/tracking/SourcesCard.tsx`. Reuse `installCode`, `TRACKER_VERSION` and origin validation in `frontend/src/features/tracking/rules.ts`, the generated `SourceResponse` through `frontend/src/api/tracking.ts`, and the existing destination-origin read in `frontend/src/api/links.ts`. Do not create a second installer or query the target website from the backend.

For an existing browser source, show configured status from `status`, presence of `public_key`, `allowed_origins` and `notice_sha256`. A manager enters an installation origin; compare its normalized scheme/host/effective port with the exact registered origin list entirely in memory. Reject credentials, paths other than `/`, queries and fragments rather than silently accepting a different input. A sibling domain, changed scheme or port is a different origin. If a link destination is selected, compare only with the existing permitted destination-origin response. These results prove configuration compatibility, not that a script runs there.

Keep actual installation, visitor consent, storage, event receipt and cross-domain continuity `not_tested`. Supply read-only instructions for an operator-controlled, already initialized tracker instance: inspect only existing `tracker.state()` and `tracker.stats()`. Do not automatically initialize it, grant consent, call `track`/`flush`, inspect session storage, export a subject token, read visitor form values or run arbitrary pasted JavaScript. Optional observations are bounded choices entered by the operator and labelled `self_reported`; no JSON/script upload or arbitrary free-text diagnostic is needed.

Use ephemeral view state, cleared on source/client change and modal close. A support summary contains only a format version, generated time, enumerated steps/states/reasons and correction codes. Exclude identifiers, origins/URLs, public/source keys, notice text/digest, token-like strings, form contents and raw user input. Copying a summary is explicit and sends nothing. Source, form and link mutations remain separate existing actions with existing confirmations and privileges.

Provide installation instructions for Framer, Webflow and WordPress using the existing built tracker asset and consent integration. Do not claim a plugin, marketplace integration or successful installation from showing the snippet. Explain duplicate-script prevention, exact origins, CSP and blocked storage, then lead to current links/forms/report screens without inventing new metrics. Follow the existing design system; English/Arabic and mobile behavior are part of this slice.

The no-social-auth route uses the existing managed-link content reference (`LinkContentReference.external_code` and platform label where suitable). A handle is a declared label, not a verified account. Preserve the current validator; do not overload one reference with several unsupported fields or create a new account record. If richer profile storage is needed, stop that dependent change for H-05 while continuing A2.0.

## 3. Result semantics

| State | What it means |
|---|---|
| `configured` | Current permitted API data satisfies a configuration check |
| `self_reported` | The operator supplied a bounded local observation; Connect did not verify it remotely |
| `observed` | A future approved probe directly observed the stated transport step only |
| `not_tested` | No evidence exists for this check |
| `blocked` / `unsupported` | A named prerequisite fails or the boundary has no supported cooperation |
| `failed` | A specific attempted check returned a bounded failure |

Daily aggregate diagnostics do not establish a particular installation's success. Public intake HTTP202 is not proof of storage. Although the envelope has `internal`, public `internal=true` is rejected and trusted internal events are still stored; it is not a diagnostic-isolation flag.

## 4. A2.1 proposal: isolated transport proof

H-01 proposes three separate routes: manager-only `POST /agencies/{agency_id}/clients/{client_id}/installation-probes`, exact-origin `POST /collect/v1/installation-probes/{probe_id}`, and scoped manager `GET /agencies/{agency_id}/clients/{client_id}/installation-probes/{probe_id}`. The create request selects an active browser source and one registered origin; the one-time returned capability is never logged or put in a URL. The probe request carries the capability in its body and a fixed versioned bounded payload, with no event envelope or identity value. A helper may report its own SDK version/state, but that portion remains self-reported; only receipt and source/origin checks are server-observed.

Proposed `installation_probes` stores: UUID ID, agency/client/source foreign keys, exact allowed origin, unique capability digest, created/expiry/consumed times, protocol version and allowlisted result/reason. Proposed validity is five minutes; consumed/expired records are deleted within 24 hours. No raw capability, subject, IP, user agent, page URL, notice, event or form data is retained. Only manager scope creates/reads; the capability performs one atomic check without read access. Disabling/archiving the source/client/agency invalidates it; source deletion cascades. Existing rate/body limits apply, with a proposed maximum five open probes per source. Both limits remain H-01 decisions.

The probe code path must not call collection, consent, identity, integration, ledger, attribution or CAPI writers. Reject repeated, expired, wrong-origin and malformed probes explicitly; a scoped read can retrieve the first result after a lost response. Matching Origin and receipt do not establish website ownership or trusted browser execution: an HTTP client can forge an Origin header. Never promote helper-declared SDK state into a server-verified claim. No arbitrary-URL fetcher is introduced. A missing probe remains `not_tested`, not a fabricated failure or success. Production scheduling of physical expiry cleanup is part of the approved operations design before live use.

## 5. A2.2 proposal: verified outcome continuity

The existing SDK `identityHandoff(challenge)` is a ten-minute, one-use verified form/login identity assertion. It requires `identity_link` consent and a trusted backend. Preserve it unchanged. The SDK intentionally keeps its subject token private; registering two origins does not synchronize storage. Cal.com's `ts_subject` parsing does not create a safe public token-export mechanism.

H-02 recommends an **outcome association**, not a copied browser session: a cooperating destination backend creates a transaction challenge; an eligible source-side SDK operation asks Connect to issue a destination-bound reference; the destination backend redeems it once with independently authenticated outcome evidence. Proposed issue route: `POST /collect/v1/continuity-handoffs`; proposed redemption: `POST /agencies/{agency_id}/clients/{client_id}/continuity-redemptions`, using a specifically client-granted server credential. New SDK access stays internal; callers receive only the short-lived handoff reference, never the subject token. These new routes require H-02 approval and a final API/schema review.

Proposed `continuity_handoffs` fields: ID, unique reference digest, agency/client/source/subject foreign keys, destination-origin binding and version, purpose/consent-receipt reference, destination challenge digest, issued/expiry/consumed times. Five-minute validity is proposed, independent of the unchanged ten-minute identity protocol; erase the row on withdrawal/subject erasure and purge ended rows within 24 hours. Store no raw subject token or destination challenge. Existing qualified outcome evidence retains its own approved lifecycle, not the temporary handoff's TTL.

Issue and atomic redemption recheck tenant/source status, current attribution consent, destination binding, expiry and tombstones; `identity_link` is additionally required wherever the actual operation establishes identity linkage under the existing contract. Do not weaken either purpose or demand identity consent for an unrelated configuration check. Bind the reference to the same authenticated destination and immutable outcome/challenge identity across retries. Consume and associate in one transaction: rollback leaves no half-consumed association, and a duplicate cannot bind a different outcome. The destination must prove its authenticated event/challenge; a copied hidden field alone is insufficient. A handoff associates a qualified outcome but never proves a payment, merges people by itself or grants consent at the destination. Transport is an approved body/cooperating exact-origin message, never a query parameter or raw storage copy. Define the first destination adapter before code; arbitrary iframes, unsupported hosted checkouts and uncooperative providers stay unsupported. Do not add general cross-domain browser identity as a side effect.

## 6. Hybrid reporting and optional connection providers

Keep two independent axes: connection mode (`declared_reference`, future `public_monitoring`, `authorized_direct`, future `authorized_managed`) and evidence class (declared content label, eligible observed touch, verified outcome, authorized/public social aggregate). Ownership, authorization, coverage and freshness are separate fields. A handle rename cannot reassign historical money or establish canonical identity. Reconcile public and authorized observations only through verified provider account/content IDs and compatible metric definitions, period and provenance; otherwise retain separate observations without summing them.

Survey declarations, coupons, operator mappings, platform-reported credit and modeled estimates are proposed later evidence classes. H-03 selects their exact fields/rules before persistence or a new coherent report API. V1 preserves current deterministic credit; it adds no probabilistic identity match, view-through guarantee or new money authority. Modelled/platform totals must never be added to recorded revenue. A USD100 capture followed by a USD20 refund remains USD80 net, once, under each separately displayed model.

H-04 evaluates managed analytics with an adapter behind the existing runtime. Create vendor profile/connect sessions server-side, bind to agency/client, verify returned profile/account/platform on the server and seal credentials through existing keyrings. Request analytics-only scopes. Callback IDs from the browser are hints, not proof. Missing metrics, provider latency, reconnect, revocation and teardown use explicit states; no outage silently falls back to scraping or zero. Keep first-party tracking operational during provider failure. Do not expose vendor secrets or require customer developer apps. Final supplier selection must include the metric, history, tenancy, lifecycle, cost and migration contract.

## 7. As built in unit A2 (revision 2, D-120 and D-122)

D-122 approved GP-03 (H-02) and H-01 as recommended, so A2.0, A2.1 and A2.2 ship together in migration `0037_installation_continuity`. H-04 (Zernio) is not approved and H-05 is replaced by IG-P (D-120 (2)); sections 1 to 6 keep their original proposal text. The [fact sheet](fact-sheet-021-a2.md) records the Calendly embed and site-builder facts read on 2026-11-30.

**A2.0 (frontend only).** The install dialog of a browser source (`InstallChecks.tsx`) shows the source's configuration (`configured` or `blocked`), an exact in-memory comparison of a site address with the registered sites (scheme, host and effective port; a path, query, fragment or credentials are refused with a named reason), the active link destinations the source does not cover, the operator's own observations (`self_reported`), a support summary limited to enumerated steps, states and reason codes, and Framer, Webflow and WordPress guides. Nothing fetches the site, initializes a tracker or grants consent; everything typed lives in the dialog only.

**A2.1 (H-01).** Three routes, as proposed, with one change of shape: the probe intake is `POST /collect/v1/{public_key}/installation-probe` with the capability in the body, instead of a probe ID in the path, so that it reuses the public routes' exact-Origin check, CORS grant and per-source rate limit (`_browser_source`).

| Route | Who | Answer |
|---|---|---|
| `POST /agencies/{a}/clients/{c}/installation-probes` (`source_id`, `origin`) | Owner or Admin | 201 with the probe and its `ipc_` capability once (`Cache-Control: no-store`); 404 unknown browser source, 409 `source_unavailable` or `probe_limit` (five open per source), 422 `origin_not_registered` |
| `GET /agencies/{a}/clients/{c}/installation-probes/{probe_id}` | Owner or Admin | `pending`, `received`, `origin_mismatch` or `expired`, with the self-reported tracker version |
| `POST /collect/v1/{public_key}/installation-probe` (`capability`, optional `tracker_version`) | The page's tracker (`installationProbe`) | 200 `received` or `origin_mismatch` (another registered origin of the source); 404 `probe_unknown`, 409 `probe_used`, 410 `probe_expired`; an origin off the source's list is refused (403) before the probe is touched |

`installation_probes` keeps the capability's SHA-256 digest, the source, the chosen origin, the protocol version, the times, the bounded outcome and the reported version; no raw capability, IP address, user agent or page address. It writes nothing else. Rows are deleted by `tracking_lifecycle` one hour after they end (so a lost answer can be read again; within 24 hours when the job runs at least every 23 hours) and with their source.

**A2.2 (GP-03).** `POST /collect/v1/{public_key}/continuity-handoffs` (`subject_token`, `destination` = `calendly`, `reference`) issues a five-minute, one-use handoff for a browser-issued subject whose attribution consent is granted, under the client privacy lock; every refusal answers 200 `unavailable`. The reference is the Calendly invitee URI in either documented form, reduced to `calendly:v1:<event>:<invitee>` and stored as a SHA-256 digest with the attribution grant record in force. `redeem_continuity` (for unit A4.1's signed Calendly webhook) consumes an open handoff of the same client, destination and reference only while its source is live and the attribution grant still holds; a consumed, expired or refused reference never associates. Withdrawing or denying attribution and erasing the subject delete its handoffs in the same transaction; the lifecycle job deletes ended rows one hour after their end; deleting a source or subject cascades. The tracker 0.7.0 sends a handoff only with `continuity: { calendly: true }`, for a `calendly.event_scheduled` message from the exact origin `https://calendly.com` with a well-formed invitee URI, while attribution is effective. A handoff associates nothing until A4.1 redeems it.

## 8. Form references (unit A3.0, D-129)

D-129 extends the handoff of section 7 to tools whose hidden fields are filled from an address: Tally, Typeform and Cal.com. Instead of the page reporting the tool's own ID (Calendly), Connect issues the reference: `continuityReference(destination)` (tracker 0.8.0) asks `POST /collect/v1/{public_key}/continuity-references` for a `tsr_` value, the page places only that value in the hidden field `ts_ref`, and the tool's signed webhook redeems it once within 60 minutes while attribution still holds. The row is the same `continuity_handoffs` row (destinations `tally`, `typeform`, `cal_com`, migration `0039_form_references`); withdrawal, erasure, the lifecycle job and the purge treat it as in section 7. A token in these tools' fields is no longer read. The [fact sheet](fact-sheet-021-a3-0-form-references.md) holds the provider facts and the contract.
