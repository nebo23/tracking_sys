# Hybrid connect engine

Prepared: 2026-11-29, Africa/Cairo, at the owner's request to prepare a "hybrid engine" and to state whether it is feasible or would change much of the existing system (proposal commit `f698eec` on `claude/modest-hypatia-ewl0rf`). Status: **approved** by the owner on 2026-11-29 under D-120: HE-01 to HE-06 and HE-08 as recommended, and HE-07 amended to build the Instagram public-profile lane now (unit IG-P, section 8). H1 is implemented on `codex/spec-021h1-provider-catalog` (see its [evidence](evidence-021-h1.md)); the implemented catalog contract is section 6.3. The approval does not cover a provider account or app, a live provider call beyond D-120's owner-operated read-only checks, a merge or deployment. Specs 012 and 013 stay deferred under D-063.

Evidence base: merged main `59b338c` and the reviewed 021-A1 head `81376cc`, inspected on 2026-11-29. TikTok facts come from TikTok's official developer documentation opened on the same date and must be reverified in the TikTok fact sheet before an adapter is written.

## 1. The owner's goal

A person opens Connections, chooses a platform such as Instagram, YouTube and later TikTok, presses Connect, approves access on the platform's own page and returns to a connected account whose first synchronization has started. No technical setup is asked of the person. The basic capability must exist first, so that further platforms can be added on the same foundation without rebuilding it.

In this proposal, "hybrid" means one engine that serves several provider families (social, advertising and, in Wave B, commerce) through several connection lanes behind the same Connect experience (section 6.1). It never means scraping, bypassing a provider's review or reading accounts that the provider does not let an application read.

## 2. Verdict

**Feasible without rewriting the runtime.** Specification 009 already is a provider-neutral connection engine, and Instagram, YouTube and the Meta advertising providers are adapters on it. The click, provider consent, callback and first synchronization flow already exists and is tested with synthetic twins. 021-A1 added per-stream synchronization, backfill and honest connection states.

Two kinds of work remain:

1. **Productizing the engine (code, modest).** Provider names are fixed in about ten places (section 4). A declarative provider manifest, one catalog read for the interface, availability shown before the click and a shared conformance suite turn the engine into a kit. This is one slice (H1) without a migration and without changes to identity, the ledger, attribution or report calculations.
2. **Provider access and hosting (not code, the critical path).** Whether a customer can really connect in one click depends on each provider's review of Connect's app, the account types it supports, a public HTTPS callback domain, production workers and published terms and privacy texts (section 5). Code cannot shorten these.

| Work per new provider | Today | After H1 |
|---|---|---|
| Adapter, synthetic twin and fixtures | Required | Required: the real work of each provider |
| Provider policy rules (`app.privacy.providers`) | Required | Required |
| Reporting family and metric classes (`app.reporting.catalog`) | Required | Required |
| Constraint-only migration for the provider name | Required | Required under HE-03 |
| API literal, OpenAPI contract and regenerated frontend types | Required | Not needed: the catalog lists the provider |
| Registry branch and `LIVE_RULES` entry | Required | One manifest entry |
| Frontend provider list and the Analyze social-provider set | Required | Not needed: derived from the catalog |
| English and Arabic strings and the provider mark | Required | Required; TikTok and Facebook marks already exist |

## 3. What already exists

| Need | Existing implementation | Source |
|---|---|---|
| Provider-neutral adapter contract | `ConnectorProvider`, `Capability`, `StreamSpec`, `MetricSpec`, `QuotaBucket` in `backend/app/connectors/contracts.py` | 009, extended by 010, 011, 014 |
| One-click authorization | `POST /agencies/{agency_id}/clients/{client_id}/connections` returns the provider's authorization URL; single-use state, PKCE where the provider offers it, an HttpOnly binding cookie and a server-side code exchange; the callback seals the grant and queues the first incremental run | [Connector guide, Flow](../../docs/engineering/connectors.md#flow) |
| Connection lifecycle | Refresh, reconnect with the same account, revocation, deauthorization and data deletion callbacks, disconnect teardown and purge | 009-D, 010-A, 011-A |
| Synchronization | Several streams per connection, windows and cursors, provider and per-connection quotas, coverage, freshness, provisional values and absent values that are never stored as zero | 009-B/C, 010-A, 011-A |
| Live adapters, off by default | Instagram Login, YouTube, Meta Ads and the Conversions API, each with a synthetic twin | 010-C, 011-C, 014-D |
| Policy gate | A live adapter is registered only while its provider rules are current | 003-C; `LIVE_RULES` in `backend/app/services/connectors.py` |
| Reporting | A closed metric catalog per source family; a metric without an entry is unsupported | `backend/app/reporting/catalog.py` (016-A) |
| Interface | Connect dialog, return page, connection cards, reconnect, disconnect and per-stream sync and backfill states, in English and Arabic | 018, [021-A1](first-slice-021-a1.md) |
| Provider marks | TikTok, Facebook and Google Ads glyphs among the twelve in `docs/design/ui/connect-icons.css` | 018 |

```mermaid
flowchart LR
  D[Connect dialog] --> K[Provider catalog]
  D -->|Connect| U[Authorization URL]
  U --> P[Provider consent page]
  P --> C[Callback: state, binding, exchange, sealed grant]
  C --> S[First synchronization queued]
  S --> R[Reports with coverage and provenance]
```

The catalog node is the proposed addition; every other step exists.

## 4. Where providers are fixed in code today

| Place | Today | Proposed |
|---|---|---|
| `backend/app/api/connectors.py`, `ConnectInput.provider` | A closed literal of nine provider names, published in `contracts/openapi.json` and `frontend/src/api/schema.d.ts` | Validated against the registered catalog; the contract publishes the catalog read |
| `backend/app/services/connectors.py`, `build_providers` and `LIVE_RULES` | One code branch per provider with its own settings | One declarative manifest entry per provider |
| `backend/app/config.py` | Enabled flag, client identifier and secret per provider, with validation and retention days | Kept: secrets stay per provider and are referenced by the manifest |
| `backend/app/models/connectors.py` and migrations 0014, 0016 and 0019 | `provider IN (...)` checks on connections, webhook deliveries and deletion requests | Kept: one constraint-only migration per new provider (HE-03) |
| `backend/app/connector_purge.py` | `PURGEABLE` names the YouTube providers | A manifest flag |
| `backend/app/reporting/catalog.py` | Instagram and YouTube families | One reviewed family per provider |
| `backend/app/privacy/providers.py` | Rules for Meta, Instagram and YouTube, and deferred LinkedIn rows; none for TikTok | Verified rules per provider before registration |
| `frontend/src/features/connections/providers.ts` | Instagram, YouTube and Meta Ads are always offered. When the server has not registered one, the person learns it only after pressing Connect (`provider_unavailable`) | The dialog renders the catalog with each provider's availability and requirements |
| `frontend/src/features/analyze/shared.tsx` | A fixed set of social providers | Derived from the catalog family |
| `frontend/src/i18n/en.json`, `ar.json` | Strings per provider | Unchanged practice |

## 5. What decides one-click access for customers

| Provider | What a customer can do today | Owner and business actions | Tracked in |
|---|---|---|---|
| Instagram | Only Business or Creator accounts, and only accounts with a role on Connect's Meta app (Standard Access); personal profiles are not supported by Instagram Login | Business Verification, App Review for Advanced Access, privacy policy and data deletion addresses | 010-D |
| YouTube | While Connect's Google project is in Testing, only listed test users can connect, and their authorizations expire after seven days | Brand and sensitive-scope verification, the YouTube API Services audit and quota extension; needs public hosting | 011-D |
| TikTok | Not available | A TikTok developer app, a sandbox demonstration and app review with demonstration videos for every requested scope; the API product choice (HE-06) | H2 / B4.2 |
| Facebook Pages, Meta Ads | Meta Ads: accounts of people with a role on the app (Limited Access); Pages: not built | App Review for the required permissions and Business Verification | 014, B4.1 |
| Google Ads | Not built | Developer token access level, OAuth verification and the account hierarchy | B3.2 |
| Shopify, WooCommerce | Not built | A Shopify app, its distribution model, review and protected customer data approval; WooCommerce store-side key authorization | B1.1, B1.2 |
| Every provider | — | A public HTTPS domain and registered callbacks, production workers and scheduling, published terms and privacy texts, and the support address | 020, legal texts, D-109 |

TikTok offers two relevant products. The [Display API](https://developers.tiktok.com/docs/en/display-api-overview) with Login Kit reads a user's profile and public videos (`user.info.basic`, `video.list`, optionally [`user.info.stats`](https://developers.tiktok.com/docs/en/tiktok-api-scopes)), and requires approval of both products with demonstration videos that show each requested scope, using the sandbox before a first approval ([get started](https://developers.tiktok.com/docs/en/display-api-get-started), [app review guidelines](https://developers.tiktok.com/docs/en/app-review-guidelines)). The [Organic API](https://business-api.tiktok.com/portal/docs/organic-api-overview/v1.3) of TikTok API for Business reads account insights (`user.insights`) and post insights (`video.insights`) through endpoints such as [post data of a TikTok account](https://business-api.tiktok.com/portal/docs/get-post-data-of-a-tiktok-account/v1.3); some fields, such as unique reach or profile views, depend on a Business account, Advanced Access or a verified business. The Research API is not available for commercial use and is no shortcut.

## 6. Proposed design

### 6.1 Connection lanes

| Lane | When it applies | Examples | Status |
|---|---|---|---|
| Authorized connection | The provider offers OAuth or an app installation | Instagram, YouTube, Meta Ads; proposed TikTok, Facebook Pages, Google Ads, Shopify | Exists for the first three |
| Guided connection | The provider needs a named account, store address or shared secret besides the authorization | Meta ad account and dataset numbers; WooCommerce store address; signed 015 sources | Partly exists |
| Public profile | Only where the provider's API and terms allow reading a public account without its owner's login | Candidates: YouTube public statistics (at most 30 days under `youtube.other_data`), Instagram Business Discovery (another login route) | Deferred (HE-07); never scraping |
| Import | Nothing else is possible or history is missing | CSV and manual revenue evidence (015) | Exists for revenue |

Every lane produces the same connection, coverage and provenance states, so a report always says where a value came from and how complete it is.

### 6.2 Provider manifest

Each provider declares, in code reviewed like any other: its identifier and synthetic twin, family, lane, adapter factory, required settings, policy rules, account requirements (account types, a named account field, the agent approval version), the purge and teardown flags and its reporting family. `build_providers` iterates the manifests; a provider whose settings, rules or enabled flag are missing is listed with the reason and not registered. An operator setting states whether a provider's access is limited to test accounts or open to customers, because the server cannot detect a provider's review state.

### 6.3 Catalog read

Implemented in H1 as `GET /agencies/{agency_id}/clients/{client_id}/connection-providers`, readable by members who may read the client's connections (it answers a caller without that access exactly as the connections list does). The answer is a list in manifest order, the live providers first, of `ConnectionProviderItem`:

| Field | Values |
|---|---|
| `provider` | The provider identifier |
| `family` | `social`, `advertising`, `conversions`, `commerce`, or `test` for the 009 runtime stand-in |
| `lane` | `authorized`, `guided` (the connect names an account), `public_profile`, `import` |
| `availability` | `available`; `test_accounts_only` while the operator has not stated that the provider's review lets any customer account connect (`TRACKING_CONNECTOR_CUSTOMER_ACCESS`); `not_enabled`; `plan_limit_reached` while the agency's plan has no connection left |
| `reason` | For `not_enabled`: `switched_off` or `rules_not_current`; otherwise null |
| `requirements` | `account` (`ad_account`, `dataset`, `shop` or null), `approval` (the agent approval version of 011 D13, or null) and `account_types` (`business`, `creator` for Instagram) |
| `synthetic` | True for a stand-in, which is listed only while its state file is configured |

It returns no secret, setting value or provider message. `ConnectInput.provider` is a provider name (`^[a-z][a-z0-9_]{0,31}$`) checked against the registered adapters, so a provider the catalog does not offer answers `404 provider_unavailable`; no migration is needed.

### 6.4 Connect journey

1. The dialog lists the catalog. An unavailable provider shows its reason instead of a button that fails.
2. Before the person leaves, the dialog states the account requirements, for example that Instagram needs a Business or Creator account.
3. The provider's consent page, then the existing callback checks.
4. The return page confirms the connection and shows the first synchronization with the 021-A1 per-stream states.
5. Failures keep the existing fixed error codes and recovery guidance.

The existing redirect is kept; a popup window is not needed for one-click behavior.

### 6.5 Provider kit

A shared conformance suite that every adapter and its synthetic twin must pass: authorization URL, state and PKCE; exchange refusals; refresh and expiry; revocation scope; paging and cursor resumption; window coverage; absent values with reasons; quota and rate-limit errors; webhook and signed-request verification where declared; parity between declared metrics and the reporting catalog; disconnect and teardown. The existing Instagram, YouTube and Meta adapters must pass it in H1. A checklist "Adding a provider" in `docs/engineering/connectors.md` lists the manifest entry, policy rows, reporting family, constraint migration, strings, mark and fact sheet.

### 6.6 Stores and advertising in the same experience

A Shopify installation is also an authorized connection. The B1.1 packet should decide whether Shopify connects through the 009 runtime (OAuth, sealed tokens, webhooks, teardown) with a commerce storage target that feeds the 015 evidence store, as 014 added an advertising storage target. Agencies would then connect social accounts, advertising accounts and stores the same way. This is a recommendation for that packet, not a decided design.

## 7. Proposed slices

| Slice | Content | Schema and API | Exit evidence |
|---|---|---|---|
| H1 Catalog and kit | Manifest registry, catalog read, `ConnectInput` validation against the catalog, dialog and Analyze from the catalog, conformance suite for the existing adapters, provider checklist | Contract addition and change; no migration | Existing providers pass the suite; an unregistered or limited provider is explained before the click and cannot be requested; tenant and role checks; English and Arabic |
| H2 TikTok (Wave B row B4.2) | TikTok fact sheet, synthetic twin, adapter against fixtures and off by default, reporting family, policy rows, constraint-only migration, strings | Constraint-only migration | Conformance and catalog parity; omitted metrics stay unavailable; revoked scope is actionable |
| H3 Facebook Pages and Google Ads (B4.1, B3.2) | The same kit for each provider, one reviewable unit at a time | Constraint-only migrations | Per-provider cases of the [Wave B specification](slices/021-b-commerce-advertising.md) |
| H4 Owner live checks | Owner-operated read-only checks once each provider app exists | None | Sanitized evidence; separate authority, as for D-055 and D-060 |
| H5 Public profile lane | Only if HE-07 is approved for a provider | To be proposed | To be proposed |

H2 and H3 are the existing Wave B rows built with the kit, not additional scope.

## 8. Proposed decisions

| ID | Recommendation | Alternative and tradeoff |
|---|---|---|
| HE-01 | Build the hybrid connect engine by extending the 009 runtime, the existing adapters and the 018 connection screens; no new runtime, queue, service or dependency. | Keep adding providers case by case: no refactor, but about ten fixed places change for every provider. |
| HE-02 | One provider catalog: a declarative manifest per provider and the catalog read of section 6.3; the dialog renders from it. No migration. | Keep the frontend list and only improve the failure text: smaller, but a person still meets a button that cannot work. |
| HE-03 | Keep the provider check constraints; add one constraint-only migration per new provider. | A provider reference table: one migration now and none later, but a weaker per-provider downgrade guard. |
| HE-04 | Adopt the conformance suite and provider checklist of section 6.5 as a requirement for every new adapter. | Provider-specific tests only: faster for one provider, less consistent across many. |
| HE-05 | Run H1 after B1.1 Shopify and before B1.2, so the later Wave B units add providers through the catalog; then TikTok, Facebook Pages and Google Ads as kit units. | H1 after all commerce units: the commerce units would extend the fixed lists first. |
| HE-06 | TikTok starts with the Organic API of TikTok API for Business for account and post insights, subject to the H2 fact sheet; the Display API only as a fallback. | Display API first: simpler review, but only public video counts. |
| HE-07 | Defer the public profile lane; evaluate it per provider after H2, under that provider's rules. **Amended under D-120:** build the Instagram public-profile lane now, through Meta's Business Discovery API (unit IG-P). | A YouTube public preview in H1: faster first value, with its own 30-day rule and quota cost. |
| HE-08 | Start the owner's access track now, in parallel with the code: the public domain with terms and privacy pages (020 and the legal texts), Meta Business Verification and App Review (010-D), Google verification and the YouTube audit (011-D), and a TikTok developer app in its sandbox. Connect submits nothing without the owner. | Wait for 020: no early effort, but customer connections wait for the slowest review. |

HE-01 to HE-05 are needed for H1; HE-06 for H2; HE-07 and HE-08 can be answered separately.

## 9. Limits and risks

- One click does not override a provider's rules: account types, scopes, review status and quotas decide what a connection can read. The interface states them before the click.
- Shared provider quotas grow with every customer, such as the YouTube project quota; quota extensions precede wider onboarding (011-D).
- Provider marks follow each provider's brand rules before release ([third-party notices](../../docs/design/ui/THIRD-PARTY-NOTICES.md)).
- No scraping, no personal-account workaround and no non-commercial research access.
- "Available" in the catalog means the server registered the adapter; it is not proof of customer access or production readiness. Synthetic twins remain mandatory for tests.
- LinkedIn and X remain deferred (D-063).

## 10. Next step

Answered by D-120 on 2026-11-29. H1 implements HE-02 to HE-04 (the manifest, the catalog read and the conformance kit); IG-P follows on H1, then the Wave A and Wave B provider units through the kit and the [provider checklist](../../docs/engineering/connectors.md#adding-a-provider). HE-08 is the owner's [access track](owner-access-track.md).
