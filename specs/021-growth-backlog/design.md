# Spec 021: shared implementation design

Status: recommended design for D-114 preparation. Existing contracts remain authoritative until a specific additive change is reviewed. This document defines common invariants and proposed interfaces, not executable migrations or an approved replacement API.

## 1. Architecture and evidence flow

Use the existing FastAPI service, PostgreSQL, connector runtime, evidence store, ledger, attribution engine and React workspace. No new queue, warehouse, database, AI provider, recorder or SDK is selected by this packet.

```mermaid
flowchart LR
  P[Authorized provider or signed sender] --> V[Verify source and tenant binding]
  V --> N[Normalize allowlisted evidence]
  N --> I[Consented identity and journey]
  N --> L[Existing revenue evidence and ledger]
  I --> A[Existing attribution revisions]
  L --> A
  S[Aggregate social and ad facts] --> R[Reports with coverage and provenance]
  A --> R
  R --> U[Connect workspace and permitted exports]
```

Aggregate social audience facts enter reporting separately; they do not resolve named people. A website/browser claim can supply eligible journey evidence, never authorize a financial posting.

## 2. Repository integration points

| Concern | Existing files or modules to inspect before editing |
|---|---|
| Connection administration and synchronization | `backend/app/api/connectors.py`, `backend/app/services/connectors.py`, `backend/app/services/connector_coverage.py`, `backend/app/connectors/` |
| Business sources and payments | `backend/app/api/integrations.py`, `backend/app/api/payments.py`, `backend/app/services/integrations.py`, `backend/app/services/payments.py`, `backend/app/models/integrations.py`, `backend/app/models/payments.py` |
| Revenue and identity | `backend/app/services/ledger_store.py`, `backend/app/services/ledger_review.py`, `backend/app/services/revenue_identity.py`, `backend/app/services/identity.py`, `backend/app/services/identity_lifecycle.py` |
| Attribution and reports | `backend/app/services/attribution_store.py`, `backend/app/services/attribution_reports.py`, `backend/app/services/reporting.py`, `backend/app/services/report_exports.py`, `backend/app/services/report_schedules.py` |
| Interface and typed API | `frontend/src/api/connections.ts`, `frontend/src/features/connections/`, `frontend/src/api/schema.d.ts`, existing report/people/integration features |
| Specifications and contracts | Specs 003-011 and 014-018; `docs/engineering/connectors.md`, `docs/engineering/integrations.md`, `docs/engineering/payments.md`; generated API workflow in `frontend/README.md` |

Prefer extending the owning service with a small adapter over parallel infrastructure. New persistence must have an explicit tenancy key, uniqueness rule, lifecycle owner and migration review. Allocate migration numbers only against the actual implementation base. Never amend already merged migrations.

## 3. Proposed normalized intake boundary

An adapter produces an internal evidence envelope after authenticating the delivery. This is a design vocabulary; reuse existing equivalent types and fields rather than introducing a duplicate table.

| Field/group | Meaning and rule |
|---|---|
| `agency_id`, `client_id`, `source_id` | Resolved from a verified registered source; never trusted from the external body |
| `provider`, `account_ref`, `object_ref`, `event_ref` | Provider-scoped identifiers and ownership binding; namespace keys by source/account, not just vendor event ID |
| `event_kind`, `schema_version` | Reviewed allowlist and adapter mapping version; unknown types are acknowledged/ignored or held according to documented provider behavior |
| `occurred_at`, `received_at`, `source_revision` | Preserve source occurrence and receipt separately; reject invalid future/skew cases under the reviewed adapter rule |
| `verification_state`, `evidence_ref` | Provenance sufficient for audit without exposing secrets or retaining unnecessary raw personal payloads |
| `subject_token`, `source_reference` | Optional references qualified by existing consent and identity contracts; absent/invalid references remain unassociated |
| Money | Only trusted server-side evidence; integer currency minor units, native currency, transaction and parent references, explicit capture/refund/void/dispute semantics |
| Lifecycle | Purpose, consent basis where required, expiry/deletion propagation, and tombstone replay behavior from 003/006 |

Persist the minimum normalized record. Do not retain arbitrary form responses, inbox bodies, shipping addresses, payment-card data or raw tokens for convenience. Discard raw bodies after verification/normalization unless a reviewed, encrypted and time-bounded class requires them. Authenticate before any consequential write. Signatures protect integrity, not freshness: persist provider event/object deduplication and enforce signed timestamps where the provider supports them; do not invent a timestamp header where it does not.

Source configuration must bind an external account/store/form/location to an authorized client. A valid signature from account A cannot post into client B. Credential rotation must not reset business deduplication. Backfill, webhook delivery and retry must converge on the same facts. Use the existing receipt/evidence mechanisms wherever compatible.

## 4. Identity, source continuity and attribution

- Reuse consent-qualified pseudonymous subject tokens and the current merge/ambiguity policies. Email or phone collection is not automatic permission to attribute a journey.
- Cross-domain continuity is limited to client-approved destinations and purposes. Propose a short-lived opaque handoff; never put raw identifiers, access tokens or long-lived identity references in a URL. A hidden form field is untrusted until qualified server-side.
- Embeds and `postMessage` require exact allowed origins and a validated schema; no wildcard trust. Copy only allowlisted attribution fields, not arbitrary query strings. Preserve erasure/tombstone behavior on late delivery.
- Record whether a source is an observed link, a provider referral, a declared field or unknown. Avoid replacing a verified earlier source with a later untrusted field. Do not join across unrelated clients.
- Keep attribution model, window, conversion kind, revision and source evidence in every credited result. Refunds and association changes must follow the existing revision path.
- Do not label observational attribution as incremental lift or causal proof. Unknown and direct remain distinct under the existing rules.

## 5. Financial reconciliation

The existing ledger is the financial authority. An order, a checkout completion, an invoice or a CRM won stage is not proof of received money. Every provider mapping identifies capture/settlement evidence and the corresponding refund/void/dispute state.

For stores connected alongside payment processors, GP-04 proposes one designated financial posting source per payment rail/store binding and enrichment from the other source. A verified immutable payment reference can correlate the two. Do not deduplicate by amount, email, approximate time or order number alone. If correlation is unavailable, show a reconciliation exception and prevent a second automatic posting. Any schema needed for source priority or correlation requires review.

Partial captures/refunds, multiple payments per order, subscriptions, currency changes and fees need explicit adapter mappings. Preserve gross collected, refunds and net collected separately. Do not call net revenue profit without complete reviewed cost inputs. Group by currency; no conversion without an approved FX source and date rule. A cash-on-delivery order is unpaid until a reviewed source establishes collection.

## 6. Reporting contract

New reports should follow 016's authorization, revision-bound pagination, source-native days, comparison validity and missing-state conventions. Proposed additional report groups are content funnel, tracking health, aggregate audience, lead qualification, customer cohorts and agency rollups. Final paths and response schemas belong in the applicable slice's reviewed API addendum, not in speculative UI fetches.

Every metric needs `definition`, `unit`, `period`, `source`, `coverage`, `freshness` and, where relevant, currency/model/window/revision. An existing zero is different from missing, unsupported, not returned, suppressed, stale or partial. Do not sum viewers across platforms as unique people. Lifetime social totals and period revenue may appear together only with distinct labels, never as a fabricated conversion denominator.

Proposed calculations:

- Net attributed credit: existing ledger-backed attribution credits after eligible adjustments, by currency and revision.
- Cost per qualified lead: eligible spend divided by distinct consent-qualified leads meeting the versioned qualification rule for the same compatible scope/period; unavailable for zero denominator or incompatible coverage.
- Revenue per thousand views: optional diagnostic only where view and revenue periods/content populations are compatible; report the model and limitations, not an individual viewer conversion rate.
- Blended ROAS: deduplicated eligible recorded revenue divided by compatible spend under a specified scope; show channel-reported claims separately.
- Observed customer value: recorded net purchases to the as-of date and observation window; never label it predicted lifetime value.

An endpoint joining multiple report families must use a coherent revision/snapshot contract or explicitly mark non-atomic as-of times. A frontend join of unrelated pages must not silently promise a consistent funnel.

## 7. Authorization and lifecycle

Reuse existing operation-level permissions; the following are requirements, not new role names.

| Operation | Required boundary |
|---|---|
| Manage connections, source ownership and credentials | Existing authorized manager operation; never a read-only member or client viewer |
| Read social/aggregate facts | Authorized client scope; provider use restrictions and small-population suppression |
| Read known people, intent or declared fit | Existing people access plus reviewed purpose; no broadening through a report or AI tool |
| Read money or customer value | Existing financial access, including aggregate totals where restricted |
| Agency rollup | Only clients and financial fields the caller may read; exports/jobs recheck scope |
| External share, automation, bulk provider write | Reviewed action privilege, destination/recipient scope and explicit action authorization |
| Erasure, retention and agency closure | Existing lifecycle privileges and tombstones; derived features, caches, exports and queued deliveries are included |

Keys and caches include agency/client and permission-relevant scope. Workers revalidate source status, grants and plan/lifecycle state when they execute. Cancellation, withdrawal or revocation before dispatch must prevent disclosure. No secrets, raw identifiers or signed links in logs, UI diagnostics, assistant prompts or fixtures.

## 8. Failure and recovery behavior

Distinguish credentials/review unavailable, unsupported scope, first sync pending, source delay, rate limit, budget stop, malformed event, duplicate, held conflict and permanent failure. Prefer existing error codes. Unknown errors use a safe fallback and a non-secret diagnostic reference; never render provider raw errors.

Enforce bounded retries, per-source backfill windows and costs, resumable cursors, run deduplication and fair tenant scheduling through 009. A failed page must not advance coverage beyond evidence. Disconnect prevents new work and follows provider teardown policy. Do not erase financial/audit history as a shortcut to retrying a connector.

## 9. Cost and rollout

Measure requests, run time, storage, export size, AI tokens and replay bytes with existing usage facilities where suitable. Cost ceilings, schedules, extra metering fields and plan changes are proposed under GP-12, not silently added entitlements. Synthetic load measurements precede public limits.

Each slice has a feature gate where appropriate, additive rollout plan and rollback that disables new intake/work without losing immutable evidence. Fixture-complete, owner smoke-tested, customer-access-approved and production-ready are separate statuses. A fixture test never satisfies App Review, billing activation, production delivery or live financial correctness.
