# Spec 018: evidence of the remaining screens

Round approved by D-111 on 2026-11-28: decisions D1 to D12 of the [entry review of the remaining screens](entry-review-remaining.md), built in phases P1 to P6 on `codex/spec-018-remaining-screens`, which starts from `codex/spec-018-sandbox-google` (D-109). Each phase ran its checks in this worktree on a disposable stack of its own (Compose project `tracking-e2e-r2` on 127.0.0.1:56444, API on 8020, application on 5193), changed only for the run and never committed, so that the owner's sandbox on 56434, 8010 and 5183 kept running. Backend integration tests used a disposable PostgreSQL on 127.0.0.1:56433 (Compose project `tracking-test-018r`).

## P1. The offboarding export and the review follow-ups
**Built.**
- **The copy of a closing agency's data (D3, 017-B).** On the closing page (B15), an Owner sees the state of the copy: not asked for, being prepared, ready until a day, failed with its reason, or gone. The Owner asks for it with the password until a day before the closing time (an account without a password signs in with Google again, as the API answers), sees it being prepared while the page asks again every five seconds, and downloads the ZIP file while it is kept. The closing page, the Close tab and the closure dialog say that the completion disconnects every connection and deletes the agency's data (O6).
- **O1 (D9).** `GET /agencies` names the caller's own membership in each agency (`membership_id`, read-only and additive, the round's one API change), with an integration test for every role and the contract updated. Revoke is offered to owners and admins, and to others only on the exports they saved.
- **O2.** The count of kept exports reads "N kept; a client keeps at most 50", without claiming room that the reader cannot see.
- **O3.** `export_too_large`, `source_unavailable`, `unsupported_currency` and `unsupported_declaration` have sentences, and a refusal that another try cannot change offers no retry.
- **O8.** Sign-in, registration and Google sign-in send the agreement versions read when the form opened. Terms that change while it is open are refused (A03) instead of being sent as accepted; after the refusal the form reads the new versions.

**Regressions.** Seven new or changed unit tests fail at `e49f72f`, the commit before P1, and pass after it: the sentences and the retry rule of O3, the versions sent by sign-in (O8), the count of O2, Revoke for an analyst (O1), and the three cases of the copy on the closing page. The run at `e49f72f` used a scratch worktree with the new test files copied in, removed afterwards. The backend test of `membership_id` fails without the field, as its key is missing.

| Check | Result |
|---|---|
| `npm run typecheck`, `npm run lint`, `npm run api:check` | No error, no finding; the contract types match. |
| `npm test` | 36 files, 628 tests passed. |
| `npm run build`, then `npm run build:check` | Built; no secret found. The first page loads seven script files, 783.80 kB. |
| Backend `ruff check .`, `ruff format --check .` | No finding; 362 files formatted. |
| Backend unit tests | 1,030 passed. |
| Backend integration tests | The contract test and the modules that read the agency list, on the disposable PostgreSQL: 58 passed (`test_contract`, `test_member_details`, `test_auth`, `test_agency_closure`) and 62 passed (`test_agency_closure_stops`, `test_agency_offboarding`, `test_google`, `test_saas_plans`). |
| Journeys, Chromium | 01 to 09, 22 and 23: 24 passed (2.0 minutes). Journey 10: 22 passed (10.7 minutes), its 22 axe tests with 0 findings of any severity, the closing page with the copy included. Journey 22 with its new step, which asks for the copy on the real API, runs the offboarding worker and downloads the ZIP file: passed (38 seconds). |
| Journeys, Firefox | 01 to 09, 22 and 23: 24 passed (3.1 minutes). |
