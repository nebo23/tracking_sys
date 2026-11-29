# A2 and hybrid attribution: verification matrix

Prepared: 2026-11-29. This is a test plan, not a test result. No A2 implementation or application tests were run while preparing this packet. Record implemented unit, exact commit, command, result and environment in the subsequent evidence file.

| ID | Scope | Required observable result |
|---|---|---|
| A20-01 | Source configuration | Active/disabled source, missing key/digest and source-load failure produce accurate distinct states; unknown cannot appear as installed. |
| A20-02 | Exact origins | Scheme, effective port, subdomain, userinfo, path, query, fragment and malformed input cases; only exact permitted origins satisfy compatibility. No target-network fetch occurs. |
| A20-03 | Diagnostic side effects | Opening/checking/copying makes only existing scoped reads; no consent, event, flush, source mutation, secret rotation, local/session-storage write or arbitrary script execution. |
| A20-04 | Evidence honesty | Configuration stays `configured`; operator observations stay `self_reported`; actual installation/receipt/continuity remain `not_tested`. Aggregate counters and 202 cannot satisfy them. |
| A20-05 | Redaction and lifetime | A copied summary contains only its allowlist; injected URL/token/key/notice/form text cannot escape. Close/source/client change clears ephemeral input and observations; late responses cannot cross client scope. |
| A20-06 | Permissions and access | Existing manager-only source setup remains restricted; revoked grants and source/client archival prevent stale actions. No credential or money leaks through a diagnostic. |
| A20-07 | UX and documentation | English/Arabic, RTL, both themes, keyboard focus, mobile width and axe checks; guides reuse current asset/version and do not force consent or duplicate initialization. |
| A20-08 | No-social-auth setup | A declared content reference uses current validation and labels; no OAuth connection, account ownership or private metric is fabricated. Existing eligible tracked-link-to-verified-sale demonstration remains possible with social providers disabled. |
| A21-01 | Probe isolation | Approved valid/invalid/replayed/expired/wrong-origin probes leave normal subjects, consent, events, leads, ledger, attribution, reports and CAPI counts unchanged. |
| A21-02 | Probe authority | Same-client wrong source, foreign client, disabled source, concurrent consumption, expired capability and revoked manager access fail closed. Lost-response read exposes only the authorized first result. |
| A21-03 | Probe privacy | Bounded payload/output, hashed capability, no request secret in logs/URLs, cleanup by deadline and cancellation on source/agency lifecycle; helper-declared version remains self-reported. |
| A22-01 | Existing identity | Existing ten-minute verified-transaction `identityHandoff` behavior remains unchanged; no raw subject export or server-key exposure. |
| A22-02 | Continuity validity | Wrong tenant/destination/challenge/purpose, unregistered origin, duplicate/concurrent redemption and expiry boundary never establish association. |
| A22-03 | Lifecycle | Withdrawal, expired consent, subject erasure/tombstone, source disable and client/agency closure before redemption prevent linking; delayed replay cannot restore it. |
| A22-04 | Transport | No raw subject/reference in URL/history/referrer or debug output; exact postMessage origin and strict schema when explicitly supported; uncooperative iframe remains unsupported. |
| HYB-01 | Financial conservation | One USD100 capture and USD20 refund reported by multiple sources yields one USD80 net ledger result; each attribution model reconciles separately; no cross-currency sum. |
| HYB-02 | Evidence boundaries | Username/public views/survey/coupon/platform estimates cannot post a sale or silently change deterministic credit; absent consent/source remains unknown. |
| HYB-03 | Managed connection | Forged callback/profile/account IDs, cross-client mapping, insufficient analytics scopes, disconnect and rotated credentials are handled through server verification and tenant isolation. |
| HYB-04 | Provider degradation | Outage, stale/partial history and absent metric do not become zeros; first-party tracking remains independent; no scraping fallback or automatic extra permission request. |
| HYB-05 | Reconciliation | Public-to-authorized upgrade uses proven canonical account/content IDs and compatible metric periods, never a handle alone; duplicate observations do not double totals. |
| HYB-06 | Permissions/lifecycle | Financially restricted users cannot infer money through values, totals, rows or exports; erasure/revocation affects derived reports/jobs/caches under their reviewed contracts. |

For A2.0 run affected frontend unit/component tests, the full frontend unit suite, typecheck, lint, API type consistency, build/bundle checks and affected disposable Chromium/Firefox journeys. Existing integration points include `frontend/tests/browser/18-tracking.spec.ts` and `17-links.spec.ts`; recheck their scope before selecting cases. Add meaningful regressions for failures introduced or corrected. No backend suite is required merely for documentation or frontend-only changes; backend/SDK/schema slices must run their relevant existing integration, contract, lifecycle and concurrency tests after implementation.

Use current project-local dependencies and existing browser binaries. Disposable databases and synthetic fixtures only. Keep owner data and other sessions' ports/stacks untouched. Record whether checks ran against a built application or mocks. Provider documentation, synthetic fixtures, live-owner smoke, public customer approval and production evidence remain distinct columns; none substitutes for another.
