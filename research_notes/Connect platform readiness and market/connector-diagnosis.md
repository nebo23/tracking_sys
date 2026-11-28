# Instagram and YouTube connection diagnosis

Research date: 2026-11-29 (Africa/Cairo). Examined checkout: `codex/local-live-accounts`, `9c3187e`. This is a read-only diagnosis, not a native rollout or a successful live connection. No provider request, token refresh/revocation, migration, account change, worker start, or application-source edit was performed. Secret values and account identifiers were not printed.

## Why can the owner's real accounts not connect locally?

### Takeaway

There are two confirmed local blockers: the application currently reachable on ports 5183/8010 is the synthetic sandbox, which explicitly disables both live connectors; the separate real-account runner cannot start because native `tracking_sys` remains at `0004_identity` instead of `0034_saas_billing`, and its prerequisite `tracking_lifecycle` role does not exist. The ignored root environment already enables and configures both live adapters; simply setting the enable flags again will not solve this.

### Cited Findings

- **The sandbox intentionally disables live accounts.** `npm run sandbox` and `npm run sandbox:google` both use the same stack. The latter enables Google application sign-in only. The backend environment overrides the root environment with `TRACKING_CONNECTOR_INSTAGRAM_ENABLED=false`, `TRACKING_CONNECTOR_YOUTUBE_ENABLED=false`, and a synthetic state store. The UI still offers the live provider choices, so choosing one reaches a backend that cannot register it. The backend maps an absent adapter to `provider_unavailable`. — [Sandbox environment](C:/Code/Tracking-system/frontend/tests/browser/support/stack.ts:73), [Google sandbox behavior](C:/Code/Tracking-system/frontend/tests/browser/support/sandbox.ts:7), [UI provider catalog](C:/Code/Tracking-system/frontend/src/features/connections/providers.ts:40), [Unavailable-provider guard](C:/Code/Tracking-system/backend/app/services/connectors.py:252).
- **The sandbox is actually running.** Outside the restricted execution sandbox, `http://127.0.0.1:5183/` and `http://127.0.0.1:8010/health/ready` both returned HTTP 200. Those ports match the declared sandbox addresses. The live runner's ports 5173, 8000 and 443 were not reachable during the probe. This is a point-in-time observation, not an assertion about a previous browser attempt. — [Declared sandbox ports](C:/Code/Tracking-system/frontend/tests/browser/support/stack.ts:31), [Live runner ports](C:/Code/Tracking-system/backend/app/local_live.py:58), [Probe record](#read-only-probe-record).
- **The native schema is too old for the checked-out application.** A read-only query returned `0004_identity`. `expected_revision()` returned `0034_saas_billing`. `check_schema(Settings())` returned: `tracking_sys records 0004_identity, and this checkout needs 0034_saas_billing: upgrade it first (docs/engineering/local-live.md).` The runner performs this check before starting services. — [Schema guard](C:/Code/Tracking-system/backend/app/local_live.py:173), [Preflight](C:/Code/Tracking-system/backend/app/local_live.py:264), [Probe record](#read-only-probe-record).
- **A required role is missing.** `SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='tracking_lifecycle')` returned false. The documented sequence requires its creation by the owner before migration `0005`. — [Role setup](C:/Code/Tracking-system/infra/postgres/lifecycle-role.sql:1), [Native setup instructions](C:/Code/Tracking-system/docs/engineering/local-live.md:31), [Probe record](#read-only-probe-record).
- **Root configuration is present and internally valid.** `Settings()` passed validation. Both enable flags were true; both client IDs and secrets were nonempty; both token and tombstone keyrings parsed; synthetic state was absent; the callback matched `https://localhost/connectors/oauth/callback`; `check_settings` returned relay port 443 and no notes. `check_providers` returned `instagram` and `youtube` and no notes. Values were inspected only as booleans or known local-address equality tests. This does not validate the credentials with either provider. — [Settings validation](C:/Code/Tracking-system/backend/app/config.py:348), [Provider registration](C:/Code/Tracking-system/backend/app/services/connectors.py:187), [Local checks](C:/Code/Tracking-system/backend/app/local_live.py:128), [Probe record](#read-only-probe-record).
- **The documented backup exists and is nonempty.** `local-data/backups/tracking_sys-0004_identity-2026-11-29.dump` was present. Its restore integrity was not tested. — [Backup instructions](C:/Code/Tracking-system/docs/engineering/local-live.md:38), [Probe record](#read-only-probe-record).

#### Read-only probe record

The first restricted-process socket probes could not see even the working native database, so they were discarded as a basis for workstation-state conclusions. The decisive checks ran through a narrowly scoped, approved outside-sandbox command using the existing project virtual environment. It imported `Settings`, `check_schema`, `check_settings`, `check_providers`, and `create_database_engine`; selected only `alembic_version` and role existence; performed local TCP probes; fetched only the sandbox root and readiness endpoint; and checked the documented backup's existence and length. It printed only the results listed above. PostgreSQL port 5432 was reachable. The HTTP probes did not initiate authentication or contact a provider.

### Inferences

- If the owner is trying the currently reachable interface on port 5183, `provider_unavailable` for Instagram/YouTube is expected from the sandbox configuration; it is not evidence that the live adapters are missing.
- Starting the real-account command without completing its native prerequisites will deterministically fail before the OAuth flow. Both conditions must be resolved before investigating provider-side errors from a real attempt.
- A useful UX follow-up is to label the sandbox as a demo and explain that live account choices are unavailable there, or expose the configured provider availability. This is a proposal, not an implemented change or a newly approved API contract.

### Gaps

- The exact error and URL from the owner's earlier attempt were not observed. The confirmed state explains the currently running setup but cannot prove which error the owner saw previously.
- No Meta App Dashboard or Google Cloud configuration was inspected. App roles, accepted invitations, API enablement, registered redirects, current secret validity and exact account eligibility remain unverified.
- Native backup restore integrity, native-role password setup and native upgrade have not been performed by this diagnosis. No claim of a successful end-to-end real connection is made.

## What is the concrete recovery path, and what do the providers require?

### Takeaway

Use the existing D-110 real-account path once its owner-operated role and database prerequisites are completed. The personal-account question differs by provider: Instagram requires a Business or Creator account; YouTube requires authorization from the account managing the channel. Public customer onboarding remains a separate provider-review and deployment milestone.

### Cited Findings

- **Instagram account type and login route.** Meta documents Instagram Login for professional Business and Creator accounts. This route does not require a linked Facebook Page. A personal consumer Instagram profile is therefore not the same supported account type. — [Instagram API with Instagram Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login).
- **Own accounts versus customer accounts.** Meta's login guide distinguishes Standard Access for professional accounts the developer owns/manages and adds in the dashboard, from Advanced Access for other people's accounts. It requires the Instagram App ID/Secret, and the redirect URI must exactly match a configured OAuth URI, including a possible trailing slash. — [Business Login requirements](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login).
- **Meta dashboard readiness.** The setup guide calls for a public test account, account assignment in App Roles or Instagram setup, redirect/deauthorization/deletion URLs, and external testability for App Review. It says Business Verification is required before publishing. These are release prerequisites; their presence was not inferred from existing code. — [Create a Meta app for Instagram](https://developers.facebook.com/documentation/instagram-platform/create-an-instagram-app).
- **Google sign-in is separate from channel access.** The implementation requests `youtube.readonly` and `yt-analytics.readonly` through a dedicated YouTube Web client, whereas application sign-in uses a different flow and client. The configuration rejects reuse of the sign-in or Gmail client ID for YouTube. The adapter resolves the authorized channel using `channels.list(mine=true)` and requires exactly one result. — [YouTube scopes](C:/Code/Tracking-system/backend/app/connectors/synthetic_youtube.py:52), [Dedicated-client validation](C:/Code/Tracking-system/backend/app/config.py:360), [Live adapter contract](C:/Code/Tracking-system/backend/app/connectors/youtube.py:3), [Google authorization guide](https://developers.google.com/youtube/data/guides/authentication).
- **Google Testing restrictions.** External projects in Testing allow listed test users, up to 100. Their non-sign-in-only authorizations and offline refresh tokens expire after seven days. A Brand Account can authorize when a listed test user manages it. Google-only login scopes have an exception, so successful sign-in does not establish that YouTube authorization is available. Publishing and OAuth verification are related but distinct steps. — [Google app audience](https://support.google.com/cloud/answer/15549945?hl=en).
- **Google redirects.** The callback must exactly match the URI registered for that OAuth client; scheme, case and trailing slash matter. Localhost is supported for testing, but the current project deliberately routes both connectors through the local HTTPS relay. — [Google Web-server OAuth](https://developers.google.com/identity/protocols/oauth2/web-server), [Local relay instructions](C:/Code/Tracking-system/docs/engineering/local-live.md:114).
- **Token lifetimes are operational concerns.** Meta documents a roughly 60-day long-lived token with refresh support. The project handles it with the connector worker. The local runner must remain running for scheduled synchronization and refresh; it is explicitly not the production supervisor. — [Meta login and refresh](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login), [Local worker schedule](C:/Code/Tracking-system/backend/app/local_live.py:83).

#### Ordered recovery checklist

These are the existing documented steps, not commands executed in this audit:

1. Have the owner run [lifecycle-role.sql](C:/Code/Tracking-system/infra/postgres/lifecycle-role.sql) as the administrator in pgAdmin on `tracking_sys`, set its password, and put the password in ignored `.env`. The script is explicitly database-scoped and does not silently modify an existing role.
2. Verify that a suitable backup is available and recoverable, then perform the additive upgrade under D-110. From the repository root, the documented command is `.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head`. Do not apply disposable integration tests to this database.
3. In the owner's Meta dashboard, confirm the real account is professional/public, added to the development app and authorized for testing; confirm the two intended read permissions and the exact callback `https://localhost/connectors/oauth/callback`.
4. In Google Cloud `connectapp`, confirm the channel-owning/controlling Google account is a test user, the YouTube Data and Analytics APIs are enabled, the **connector's** Web client is used, and the same callback is registered. Do not change project publishing status merely to fix this local test.
5. From `backend`, run `..\.venv\Scripts\python.exe -m app.local_live`. It starts API 8000, frontend 5173, relay 443 and workers after preflight. First visit `https://localhost/` and accept this local relay's certificate, then use `http://127.0.0.1:5173`, create/select the client, and connect each provider there. Do not substitute the sandbox UI on 5183.
6. Complete consent in the owner's browser; check the stored connection state and first synchronization. If it fails after these local prerequisites, diagnose the precise code: `redirect_uri_mismatch` means redirect registration; Google `access_denied` may mean audience/testing restrictions; application `scopes_missing` means required scopes were not granted; `account_unavailable` can reflect no eligible channel/account; `provider_unavailable` means the running backend did not register the provider. Generic errors still require the actual sanitized result, not a guessed provider cause.

Source for the command sequence and authority: [D-110 local live guide](C:/Code/Tracking-system/docs/engineering/local-live.md:1). Production webhooks cannot reach `localhost`; Meta deletion/deauthorization callbacks, public tracking and payment webhooks require the separately planned public HTTPS environment.

### Inferences

- No new connector implementation is necessary just to attempt the owner's two authorized accounts: the missing local deployment prerequisites come first.
- Before selling self-service connections, finish Meta/Google review requirements, public HTTPS callbacks, production scheduling, reconnect notifications and a tested onboarding path. Fixture success or one owner's consent does not prove access for every customer.
- Google's current documentation also describes a new Personal audience mode for newly configured projects. It cannot be selected for an existing External project and cannot serve a multi-customer SaaS. It is not a drop-in workaround for this shared `connectapp` project or the commercial product.

### Gaps

- No live smoke test was run. Any provider-specific failure remaining after the checklist requires one owner-operated attempt and its sanitized result.
- Read-only dashboard verification may be enough to clear many conditions; do not request secrets in chat.
- The concurrent repository audit owns current test-suite results. Historical evidence reports adapter tests and owner test-account checks, but those are not new successful live checks in this diagnosis.

## What can these connectors measure, and what should the product promise?

### Takeaway

The implemented social connectors collect authorized account/content statistics. They do not identify every person who viewed a post or automatically prove that every sale came from an organic view. Connect's defensible combined promise is social performance plus evidence-based attribution from consented first-party links, events and verified transactions, with missing evidence shown explicitly.

### Cited Findings

- Instagram's current adapter catalogs daily account views/reach/interactions, feed/reel lifetime metrics, live stories and selected watch-time/skip metrics. It distinguishes unsupported and not-returned data and threshold limits. Its initial synchronization is seven days, with bounded backfill available through the API. — [Instagram catalog](C:/Code/Tracking-system/backend/app/connectors/instagram.py:94), [Local data/backfill guide](C:/Code/Tracking-system/docs/engineering/local-live.md:106).
- YouTube's current adapter reads the channel, daily analytics, video inventory and lifetime video statistics; it requests read-only scopes without monetary analytics. It marks daily reports provisional until the documented 72-hour completeness bound and uses missing states for omitted data. — [YouTube adapter](C:/Code/Tracking-system/backend/app/connectors/youtube.py:3), [Scope/catalog definitions](C:/Code/Tracking-system/backend/app/connectors/synthetic_youtube.py:52).
- Google's Analytics API models reports as dimensions and metrics, such as date/country and views/likes. Some report rows are limited by thresholds or deletion. This supports metric reporting, not a claim to possess an identifiable list of all viewers. — [YouTube Analytics data model](https://developers.google.com/youtube/analytics/data_model).
- The frontend backfill control is not yet offered in the local live guide, although the API exposes an Owner/Admin backfill request. A large channel or long history can span several days because of allocated quota. — [Backfill and quota limits](C:/Code/Tracking-system/docs/engineering/local-live.md:106).

### Inferences

- Clarify three different capabilities in product copy: performance of accounts the client authorizes; public competitor benchmarking where platform access permits it; and website-to-sale attribution from observed evidence. They require different data rights and implementations.
- High-value next connector work should be selected by the target customer journey, not by raw connector count. Before adding channels, reliable consent, synchronization, history visibility, freshness, reconnect guidance and explicit metric definitions improve the two existing connectors immediately.
- YouTube advertising earnings, exact cross-platform deduplicated reach and unobserved view-through sales should not be advertised as current product capabilities.

### Gaps

- No commercial public-competitor discovery or arbitrary-creator ingestion path was found in the inspected connector routes. The broader repository audit determines other product capabilities.
- Audience demographics, retention-curve reports and publishing workflows may be possible in provider APIs but are not implied by the currently selected metric streams; each requires scope, policy and product review.
