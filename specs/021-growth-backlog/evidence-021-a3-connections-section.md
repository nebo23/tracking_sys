# Spec 021 Wave A completion, W3: evidence for the form, booking and CRM accounts section

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- D-138, items 4.8 and 4.6 of the [completion request](wave-a-completion.md), approved as recommended.
- W3 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md).
- The [contract](contract-021-a3-connections-section.md), written and pushed before any code.

**Branch:** `codex/spec-021a3-connections-section`, from `main` at `82890a5`. Frontend only: no API, contract, schema, migration, dependency, setting or provider call. Its pull request is [PR 49](https://github.com/nebo23/tracking_sys/pull/49).

| Commit | Content |
|---|---|
| `53aee44` | The contract: the section, its rows, the roles, what it does not do, and the verification |
| `b921738` | The section, the grid's exclusion, the ClickFunnels sentence in English and Arabic, the unit cases and the step of journey 19 |
| `9056b9c` | The case of an account being removed, which shows Disconnecting without actions |
| `68f8b2e` | The contract's words aligned with the build (Disconnecting, Analysts), the tracker rows and this evidence |
| The commit that adds this row | Pull request 49 named here and in the tracker |

## 1. What changed

| Change | Files |
|---|---|
| **4.8.** Connections of the families `forms`, `bookings` and `crm` (`typeform`, `calendly`, `gohighlevel` and their stand-ins) leave the account grid for the section Form, booking and CRM accounts, after the grid and before Public profiles. Each row shows:<br>• the provider's mark and name, the account's label and the day it was connected;<br>• the tab that uses it: Forms or Bookings and CRM, a link to that tab of the Integrations page. Forms is a link for Owners and Admins only, because only they can open that tab;<br>• its state, with the grid's badge: Connected, Reconnect needed or Disconnecting;<br>• for Owners and Admins, Reconnect and Disconnect as the API's `actions` allow, with the existing request and dialog.<br>No coverage is read for these accounts. A disconnected one stays in the table of past connections | `frontend/src/features/connections/IntegrationAccountsSection.tsx` (new), `ConnectionsPage.tsx`, `providers.ts` (`isIntegrationAccount`, `integrationTabOf`), `ConnectionCard.tsx` (`StatusBadge` exported) |
| **4.6.** The ClickFunnels card's footer says that a submission is a lead, never revenue, and that ClickFunnels sales are counted through the payment source that processed them, for example a Stripe source. No ClickFunnels order source is built | `frontend/src/i18n/en.json`, `ar.json` |
| **A3.3 O-1.** The setup step has named Replace secret since PR 37. The existing unit assertion holds; nothing changes | None |
| Words of the section in English and Arabic | `en.json`, `ar.json` (`connections.integrationAccounts.*`) |
| Tests | `frontend/tests/unit/features/connections.test.tsx`, `integrations.test.tsx`, `frontend/tests/browser/19-integrations.spec.ts` |

The empty state of the grid is unchanged: it still invites the first account whose data Connect reads, also when the client has only form, booking or CRM accounts.

## 2. Regressions at the base

The two unit files of the head were copied onto a checkout of `82890a5` (the frontend, `docs/design` and `backend/app`, which the rule tests read) and run there: **8 failed, 156 passed** of 164.
- The seven section cases that need the section fail: the grid, Disconnect, Reconnect, the being-removed case, the Analyst and client-viewer cases, and Arabic.
- The ClickFunnels case fails on the new sentence.
- The guard "are not drawn when the client has none, and a disconnected one stays with the past connections" passes at the base, as it should: there is no section there. Mutant W3-2 shows that it detects a section that lists disconnected accounts.

At the head, all 164 pass.

## 3. Cases and mutants

| Contract rule | Cases |
|---|---|
| The three providers leave the grid and appear in the section with their tabs; another account keeps its card; no coverage is read for them | "leave the account grid for a section of their own, with the tab that uses each" |
| Disconnect opens the existing dialog, needs its confirmation and sends one request | "disconnects one with the existing confirmation" |
| Reconnect sends one request, records the pending return and leaves for the provider; it is offered only where the API allows it | "reconnects one with one request, and goes where the API says" |
| An account being removed shows Disconnecting without actions | "shows an account that is being removed without actions" |
| Analysts and client viewers see the rows without actions; Forms without a link, Bookings and CRM as a link | "lets a analyst …" and "lets a client_viewer …" |
| No section without such an account; a disconnected one stays in the past table | "are not drawn when the client has none, …" |
| Arabic words | "speaks Arabic" |
| The ClickFunnels sentence | "is listed with its funnel in its own card, never among bookings" |
| The section in the browser, with real stand-in connections | Journey 19: after the Calendly, Typeform and HighLevel steps, the Connections page lists the three rows in the section (each with its tab and Disconnect, none as a grid card), passes the axe check, and the Bookings and CRM link opens that tab |

The mutants (`mutants_w3.py`), each with its detectors declared before the run, after a clean baseline of 164 cases. A mutant counts only when a declared detector fails. **9 of 9 caught:**

| Mutant | Declared detectors | Result |
|---|---|---|
| W3-1, the grid keeps these accounts | The grid case | Caught |
| W3-2, the section lists disconnected accounts too | The guard case | Caught |
| W3-3, Forms is a link for every role | The Analyst and client-viewer cases | Caught by both |
| W3-4, the actions column is drawn for every role | The Analyst and client-viewer cases | Caught by both |
| W3-5, Reconnect is offered whatever the API allows | The Reconnect case | Caught |
| W3-6, a forms account is sent to the Bookings tab | The grid and Arabic cases | Caught by both |
| W3-7, a CRM account is left out of the section | The grid, Disconnect, Analyst and client-viewer cases | Caught by the grid and Disconnect cases |
| W3-8, the ClickFunnels card does not say where its sales count | The ClickFunnels case | Caught |
| W3-9, Disconnect is offered whatever the API allows | The being-removed case | Caught |

## 4. Checks run on this workstation

The browser journeys ran on their own disposable stack `tracking-e2e-h1` (56464, 8040, 5213) with Playwright 1.64.1, `--trace off`. Node is 24.17.0. The workstation had about 1.6 GB of free memory.

| Check | Result |
|---|---|
| Frontend `typecheck`, `lint`, `api:check` | Passed. The contract types match `contracts/openapi.json` |
| Frontend unit suite | 45 files, 886 tests passed |
| Frontend `build`, `build:check` | Passed: 164 files, 3,533 KiB. The build gives only the existing chunk-size warning, and the bundle check found no secret, key, token or backend setting |
| Journey 14 (connections) | Chromium 2 of 2 passed, Firefox 2 of 2 passed |
| Journey 19 (integrations) | Chromium 1 of 1 passed, including the new step. Firefox: three runs, 1 passed, including the new step, and 2 failed (section 6) |
| Journey 10 (accessibility) | Chromium 22 of 22 passed. Firefox: all 22 cases passed over two runs. The first passed 18 before the run helper's 570-second limit stopped it; its stack was stopped by hand. The second ran the Arabic dark and phone groups: 7 of 7 passed |
| Mutation check | 9 of 9 caught (section 3) |

**The tested tree.** Journeys 14, 19 and Chromium's journey 10 ran on code equal to `b921738`. `9056b9c` adds one unit case; the unit suite, `typecheck`, `lint`, `api:check`, `build`, `build:check`, the base run and the mutants ran at `9056b9c`, as did Firefox's journey 10.

## 5. Not run here, and why

- **The backend suites.** W3 changes no backend file.
- **Journey 19's new step at the base.** It looks for a section that does not exist at `82890a5`; the unit cases prove the failure at the base.
- **No live check.** Nothing is read from or sent to a provider, and no live-check guide changes.

## 6. Notes

- **Journey 19 in Firefox is intermittent on this workstation.** Both failures reached the 90-second test timeout in the Calendly connection step (021-A4.1), before W3's step, with the connect dialog still open. The same journey on the W1 tree (`82890a5` plus W1, without W3) gave the same pattern in three runs: 1 passed, 2 failed, in the Calendly step and in the signed-webhook step. With little free memory the whole journey can exceed its timeout in steps that W3 does not touch. This joins the intermittent-test follow-ups of T.F; the reviewer's run is the check.
- **The grid's empty state** keeps its words when a client has only form, booking or CRM accounts, as the contract states: those accounts are listed below it in their own section.
- **Reconnect needs no approval step here.** None of these providers asks for the account holder's approval (021-H1), so Reconnect sends its request at once, as the grid's card does for them today.
