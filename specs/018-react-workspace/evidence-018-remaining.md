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
| Journeys, Chromium | Every journey but 10: 41 passed. Journey 19 failed once on its count of CRM events, a known intermittent case, and passed when run again. Journey 21 fails at its last step (the lead not matched to the ad account reads 0) when it runs late in the UTC day, as it did from 22:20 to 23:10 UTC; it fails in the same way at `e49f72f` and with billing off, so it does not come from this phase, and it runs again after midnight UTC in P6. Journey 24, billing, passed. |
| Journeys, Firefox | Every journey but 10: 41 passed, journey 24 included. Journey 14 failed once, when the dialog of a disconnection did not open within the test's time, and passed when run again (2 passed, 2.1 minutes). Journey 21 failed as in Chromium. |
| Journey 10, Chromium | 21 passed. The dark analyze pages took longer than the test's 90 seconds while the unit tests ran on the same machine, after their axe check had found nothing; run alone, they passed in 47 seconds. Every axe check found 0 findings of any severity. |

## P3. A person's journey
**Built.**
- **People (D6, C11).** A fourth tab of Attribution lists the client's identified people, fifty at a time with more on request, each by a label made from the first eight characters of the pseudonymous ID the API gives them ("Person A3F2-C91D"), with their stage (not linked, known, lead or customer), the API's notes (a lead or a purchase that only a browser reported, a ledger that cannot be read) and their last change. A choice of stage filters the list and stays in the address. The tab reads no days and no model, so the page offers neither, nor a CSV. A member whose access does not include people is told so.
- **A person's page.** The summary (stage, first and last seen, touches, devices, first and last touch), how the person was identified (each identifier's kind and the way it was checked, never its value, which the API does not return), the journey in the order it happened (a visit, a link, a form, a lead or a reported purchase, each with its time, its campaign, content and page, its device within the journey and whether the browser or the client's server sent it, and a late arrival), and, with financial access, the verified sales associated with the person in their own currency. Without that access the page says so and does not ask. A merged person and identity links waiting for review are named. As for an export, a person's address is not permission: a person the reader may not see is "Page not found".
- **Two differences from the wording of D6.** The list has no first and last seen, because the list route returns only the last change and reading every person's profile would cost one request per row; the person's page has both. The timeline shows the events the API returns; consent changes and erasures are not part of that route, so they are not drawn there.
- `ledger_projection_unavailable` (503), which a stage filter meets while the client's sales are being brought up to date, has its own sentence.
- The rows of every table of the application draw their header cell with a line that the reference styles keep on the last row; the People table shows it as the other tables do. It is an observation for the design system, not changed here.

**Regressions.** Twelve of the thirteen new unit tests fail at `150e243`, the commit before P3, and pass after it; the thirteenth checks that a person the reader may not see is "Page not found", which an address without a page also gives. The run used a scratch worktree, removed afterwards.

| Check | Result |
|---|---|
| `npm run typecheck`, `npm run lint` | No error, no finding. |
| `npm test` | 38 files, 652 tests passed. |
| Journey 25, a person's journey on the real API | Passed in Chromium and Firefox: the lead listed with its stage, the stage filter in the address, the person's page with the campaign of the visit, the email identifier by kind and method only and never by value, no sale, and an analyst without access to people refused on the tab and given "Page not found" on the person's address. Its axe checks of the tab and of the page, in light, dark, Arabic and at 390 pixels, found 0 findings of any severity. |
| Journeys 20 and 21 | Journey 20 passed in both browsers. Journey 21 passed its credit, model and funnel steps with the new tab and failed at its last step for the time of day, as in P2. |

## P4. Privacy and data
**Built.**
- **The page (D7, B12).** Privacy and data is in the Manage group of each client for the agency's Owners and Admins; anyone else at its address gets "Page not found". It erases an identified person found by an email address, a phone number or a customer reference, with the person's objection when they object to any further use. The dialog says what goes and that it cannot be undone, sends the value once in the body of the request, and says when no person matches, when a value is not valid and when a phone number lacks its country code. The outcome names what was erased.
- **Waiting for a decision.** An erasure that holds back events another person's journey may count asks to erase them too or keep them. An erasure whose details match more than one person lists, for each contested identifier, the people who share it, each with a link to their page, and erases the one chosen, through the resolution route. A request that waits because the person was merged with another says that the merge must be undone first; this round has no screen for undoing a merge.
- **From a person's page.** An Owner or Admin erases the person there, with the same dialog; nothing of the person is read again afterwards, and an erasure that waits leads to Privacy and data.
- **What Connect keeps.** A table of the provisional development periods that the approved decisions set: website events and link visits 13 months, visitors and consent records 13 months after their last activity, daily counters 30 days (D-027); payment evidence while the client exists, CSV import records 13 months, raw payloads and files never (D-067); bookings, deals and WhatsApp referrals 13 months after their last change (D-068); saved exports 7 days (D-095); erasure requests and the records that refuse an erased person's data while the client exists (D-025, D-027).
- **A correction to the premise of D7.** D7 assumed that the API keeps no list of earlier erasures. It keeps the newest 100 of each client (`GET /deletion-requests`), which Website tracking already lists. The page links there instead of listing them a second time, and that list now names the targets of a person's erasure (identity records, links to sales, attribution, saved exports) instead of their codes.

**Regressions.** Ten new or changed unit tests fail at `eebc1ad`, the commit before P4, and pass after it: eight of the page and of the erasure from a person's page, and the two menus that now end with Privacy and data. Two tests guard what must not appear and pass at both commits: no page and no menu entry for an analyst, and no erasure on a person's page for an analyst. The run used a scratch worktree, removed afterwards.

| Check | Result |
|---|---|
| `npm run typecheck`, `npm run lint` | No error, no finding. |
| `npm test` | 39 files, 662 tests passed. |
| Journey 26, privacy on the real API | Passed in Chromium and Firefox: the menu entry, the retention table, an unknown email that erases nothing, the person erased by their synthetic email with their objection, then gone from People, and Website tracking listing the erasure with the objection and "identity records". Its axe checks of the page, in light, dark, Arabic and at 390 pixels, and of the open dialog, found 0 findings of any severity. |
| Journeys 06, 13, 18 and 25 | Passed in Chromium and Firefox with the new menu entry and the erasure words. |

## P5. The agency's brand for client viewers
**Built.**
- **Name and logo (D8).** A client viewer sees, in the sidebar, the agency's logo beside the display name of its branding profile, which names the link, and on a phone the logo alone in the top bar, named by the agency, or the name's initials when the profile has no logo. Connect's colours stay, so contrast and states keep their approved values. The logo is read with the session, as the settings page reads it, and drawn from a local address that is revoked with the file. Without a branding profile the viewer sees Connect's logo, and the agency's own members always do; their pages do not read the profile.
- The PNG builder of the settings journey moved to the journeys' support folder, where the brand journey uses it too.

**Regressions.** Two of the four new unit tests fail at `abb44b7`, the commit before P5, and pass after it: the agency's name and logo for a client viewer, and the initials when the profile has no logo. The other two keep Connect's logo for a viewer without a profile and for the agency's own members, and pass at both commits. The run used a scratch worktree, removed afterwards.

| Check | Result |
|---|---|
| `npm run typecheck`, `npm run lint` | No error, no finding. |
| `npm test` | 40 files, 666 tests passed. |
| Journey 27, the brand on the real API | Passed in Chromium and Firefox: the owner saves the profile and a 48 by 32 PNG logo; the client viewer's sidebar names the agency with that logo, at its own proportions, and no Connect logo; on a phone the logo alone names the link; the owner keeps Connect's logo. Its axe checks, in light, dark, Arabic and at 390 pixels, found 0 findings of any severity. |
| Journey 22 | Passed in Chromium and Firefox with the moved PNG builder. |

## P6. The verification of the whole, the canvas and the pull request
Every check ran at `d46244c`, the head of P5, with the round's documents changed on top.

| Check | Result |
|---|---|
| `npm run typecheck`, `npm run lint`, `npm run api:check` | No error, no finding; the contract types match. |
| `npm test` | 40 files, 666 tests passed. |
| `npm run build`, then `npm run build:check` | Built; no secret found. The first page loads seven script files, 823.08 kB; the new pages load on their own, and the first page grows by the messages of both languages, the brand in the shell and the routes. |
| Backend `ruff check .`, `ruff format --check .` | No finding; 362 files formatted. |
| Backend unit tests | 1,030 passed. |
| Backend integration tests | `test_member_details`, `test_auth` and `test_agency_closure` on the disposable PostgreSQL: 57 passed. |
| Journeys, Chromium | Every journey but 10: 45 of 46 passed (6.7 minutes). Journey 21 failed at its last step at 23:50 UTC and passed at 00:06 UTC, which confirms the time of day: the lead it creates late in the UTC day is not matched to the ad account's day. |
| Journeys, Firefox | Every journey but 10: 45 of 46 passed (6.7 minutes). Journey 21 failed at 23:56 UTC and passed at 00:06 UTC, as in Chromium. |
| Journey 10, Chromium | 22 passed (7.8 minutes); every axe check found 0 findings of any severity. |

**The design canvas.** The "A to Z" page of the canvas Connect App Screens is at version 23. The boards are DOM captures of the running application at `d46244c`, taken on a disposable stack of their own in a throwaway worktree, with Google sign-in and billing switched on. Google's client values were made up and Paddle.js was a stand-in, so nothing reached Google or Paddle.
- A01 to A04 show the sign-in of D-109.
- B12 (Privacy and data) and C11 (Attribution: people) replace their concepts.
- B15 shows the closing page with a ready copy of the agency's data.
- B16 (Billing), C12 (a person's journey) and G07 (a client viewer with the agency's brand, under a made-up logo) are new.
- The boards link newly uploaded copies of `connect-ui.css` (changed by D-109) and `app.css`. Made-up passwords are left out of the boards, and the list in [screens-a-to-z.md](screens-a-to-z.md) follows.

**The pull request.** [PR 24](https://github.com/nebo23/tracking_sys/pull/24) against `main` carries D-109 and this round; the merge is the owner's decision.

**Decision numbers.** `codex/local-live-accounts` also records a D-110 (2026-11-29, the owner's own accounts). Neither branch is on `main`. The decision register and `AGENTS.md` say that the branch that merges second renumbers its decisions.

## Review of PR 24
The [merge review](merge-review-remaining.md) of 2026-11-29 found one important finding and five minor ones (R024-01 to R024-06). The important one: a paused erasure offered people of every contested identifier of the client. All six are corrected. The five behavior regressions fail at `8b5605b` and pass after the corrections, which leave 41 files and 671 unit tests passing. Journeys 21, 22, 24, 25 and 26 passed in Chromium and Firefox.
