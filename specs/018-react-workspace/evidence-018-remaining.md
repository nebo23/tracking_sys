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

## P2. Billing with Paddle.js
**Built.**
- **The Billing page (D4, 017-C).** Billing is in the agency menu of Owners and Admins when the build has it on (`VITE_BILLING=true`, beside the API's own switch, which answers `billing_unavailable` while it is off). The page names the agency's standing and its reason: complimentary, a trial with its last day and the days left, subscribed with the next payment or the end of a cancelled period, overdue, or on hold. Owners choose a plan, which asks the API for a transaction and opens Paddle's own window; switch plans after the page shows what Paddle charges now and later; cancel at the end of the period after confirming it, and withdraw that cancellation; and update the payment method of an overdue subscription. Payments are listed with their status and a link to each invoice. Admins read everything and change nothing.
- **Paddle.js (D5).** The script is loaded from `https://cdn.paddle.com/paddle/v2/paddle.js` only on the Billing page and only after `GET /billing/prices` has answered, with the environment and the client token that the API returns. No package is added. The content security policy of Spec 020 must allow the script.
- **The hold (O7).** An agency on hold says so on every agency page of its Owners and Admins, with a link to Billing, and a refusal for a limit of none says that the agency is on hold instead of naming a limit of 0.
- **The journeys run with billing on**, with synthetic keys in Paddle's formats made for each run and two made-up prices of the development plan written into the disposable database. Paddle.js is a stand-in served by the billing journey, which also answers in the browser the one route that would ask Paddle for a transaction. No call reaches Paddle.

**Regressions.** Nine new or changed unit tests fail at `3c73ba8`, the commit before P2, and pass after it: eight of the Billing page (its menu entry, the trial, the checkout, the preview of a change, the cancellation and its withdrawal, the admin's reading, the payments, the hold on every page and the update of the payment method) and the sentence of a limit of none. At `3c73ba8` the billing tests ran with a stand-in for the Paddle module, which does not exist there, so that they failed on the missing page rather than on the missing file. Two tests guard what must not appear and pass at both commits: no Billing for an analyst, and none in a build with billing off. The run used a scratch worktree, removed afterwards.

| Check | Result |
|---|---|
| `npm run typecheck`, `npm run lint`, `npm run api:check` | No error, no finding; the contract types match. |
| `npm test` | 37 files, 639 tests passed. |
| `npm run build`, then `npm run build:check` | Built; no secret found. The first page loads seven script files, 796.55 kB. |
| Journeys, Chromium | Every journey but 10: 41 passed. Journey 19 failed once on its count of CRM events, a known intermittent case, and passed when run again. Journey 21 fails at its last step (the lead not matched to the ad account reads 0) when it runs between 22:00 and 24:00 UTC; it fails in the same way at `e49f72f` and with billing off, so it does not come from this phase, and it runs again after midnight UTC in P6. Journey 24, billing, passed. |
| Journeys, Firefox | Every journey but 10: 41 passed, journey 24 included. Journey 14 failed once, when the dialog of a disconnection did not open within the test's time, and passed when run again (2 passed, 2.1 minutes). Journey 21 failed as in Chromium. |
| Journey 10, Chromium | 21 passed. The dark analyze pages took longer than the test's 90 seconds while the unit tests ran on the same machine, after their axe check had found nothing; run alone, they passed in 47 seconds. Every axe check found 0 findings of any severity. |
