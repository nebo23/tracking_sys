# Spec 021 Wave A completion, W3: merge review of pull request 49 (form, booking and CRM accounts on the Connections page)

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- D-131: Claude reviews and merges every Spec 021 pull request as soon as the review confirms it. The two-hourly check found this pull request open.
- D-138: the remaining Wave A work follows the [implementation prompt](implementation-prompt-021-wave-a-completion.md), one unit per pull request, reviewed and merged under D-131. Items 4.8 and 4.6 of the [completion request](wave-a-completion.md) are approved as recommended. The implementing model built W3 under it and does not merge it.

**Reviewed head:** `432dab8`, [PR 49](https://github.com/nebo23/tracking_sys/pull/49): form, booking and CRM accounts leave the account grid for a section of their own (4.8), and the ClickFunnels card says where its sales count (4.6). It follows its [contract](contract-021-a3-connections-section.md) and [evidence](evidence-021-a3-connections-section.md).

**Base:** the branch started from `main` at `82890a5`. PR 48 (W1) merged before this pull request, at `3903cb3`. This review merged that `main` into the branch at `f39b879`, without conflict, and the checks ran on that tree, the tree that lands on `main` apart from this record.

**Status:** no blocking defect. PR 49 merges with this record. No new decision is needed.

## 1. Scope and method

The change was read against W3 of the implementation prompt, items 4.8 and 4.6, and the contract. The files read:
- the new `IntegrationAccountsSection.tsx`, the page's filters (`ConnectionsPage.tsx`), `isIntegrationAccount` and `integrationTabOf` (`providers.ts`) and the exported `StatusBadge`;
- for comparison, the grid card's reconnect (`ConnectionCard.tsx`), `leaveForProvider`, the return page (`ConnectionCompletePage.tsx`), the Integrations route and page, the navigation, and the agent approval of the connector catalog (`app/services/connectors.py`, `app/connectors/`);
- the messages in English and Arabic;
- the unit cases of `connections.test.tsx` and `integrations.test.tsx`, the new step of journey 19, the contract, the evidence and the tracker.

### The section (4.8)

- **Which connections.** The page now splits the connections that are not disconnected and are not the public-profile reader: those of the families `forms`, `bookings` and `crm` (Typeform, Calendly, HighLevel and their stand-ins) go to the section, and every other one stays in the grid. Disconnected ones of every family stay in Past connections, as before. The section draws nothing when the list is empty.
- **The rows.** Each shows the provider's mark and name, the account's label (or its external ID, as the grid card does), the day it was connected, the grid's own status badge, and the tab that uses it.
- **The tab link.** The Forms tab is for Owners and Admins only (`IntegrationsPage` removes Payments and Forms for everyone else), so for an Analyst or a client viewer Forms is shown as text. Bookings and CRM is a link for every role, and that tab opens for them. The Integrations page itself has no role guard in the router or the navigation, so the link leads nowhere that the person cannot already reach.
- **The actions.** For Owners and Admins only, and each only when the API's `actions` flag allows it. Disconnect opens the existing `DisconnectDialog` with its confirmation. Reconnect sends one request and leaves for the provider through `leaveForProvider`, which refuses any address that is not https.
  - The grid card asks the catalog for an agent approval before a reconnect. The section does not, and does not need to: only the YouTube adapters declare an `agent_disclosure`, and Typeform, Calendly and HighLevel declare none.
  - The pending return carries only the agency and client, as the grid card's did. So the return page brings the person back to the Connections page, as the contract states.
- **No coverage.** These accounts have no streams. The section reads no coverage, and the first unit case asserts that no coverage request is sent for them.
- **Messages.** Eight new keys of the section; `actionsFor` carries `{name}` in both languages. The empty state of the grid is unchanged, as the contract states.

### The ClickFunnels sentence (4.6) and A3.3 O-1

- The card's footer keeps "A submission is a lead, never revenue" and adds that ClickFunnels sales are counted through the payment source that processed them, for example a Stripe source, in English and Arabic. No ClickFunnels order source is built.
- The setup step has named Replace the webhook secret since PR 37, and its existing unit assertion still holds. Nothing changes there.

## 2. Independent verification

The checks ran in a cloud container with the frontend packages from their lockfile under Node 24. W3 changes no backend file. The backend of the merged tree is the backend of PR 48, whose full suites passed in its [merge review](merge-review-021-a6-delivery-counts.md).

| Check | Result on the merged tree |
|---|---|
| Typecheck, lint, `api:check` | Passed; the contract types match `contracts/openapi.json` |
| Frontend unit suite | 890 of 890 passed (45 files): the 878 of the base, W1's 4 and W3's 8 |
| Build and bundle check | Passed, with the existing chunk-size warning only; no secret in the build |
| Messages | 192 messages checked against their placeholders in both languages, no mismatch |

The frontend checks ran on a local merge of the two heads (`432dab8` and `dd818d3`). Its `frontend`, `backend` and `contracts` trees equal those of `f39b879`, since PR 48's record changes only documents.

Not run here:
- Journeys 10, 14 and 19. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran them: journey 14 in both browsers, 2 of 2 each; journey 19 in Chromium with the new step, 1 of 1, and in Firefox 1 of 3, the two failures timing out in the Calendly step before W3's; journey 10, 22 of 22 in Chromium and in Firefox over two runs (evidence, section 4).
- The mutation check: 9 of 9 mutants caught, as recorded in the evidence.
- The new cases at the base. The evidence records 8 failures at `82890a5`. The guard that a client without such accounts draws no section passes there by design, and mutant W3-2 shows it detects a section that lists disconnected accounts.

## 3. Observations

- **O-1, journey 19 in Firefox.** As in the W1 review, the Firefox timeouts on the implementing model's low-memory workstation fall in steps before this unit's step. They join the intermittent-test follow-ups of T.F.
- **O-2, a client with only form, booking or CRM accounts.** The grid then shows its empty state, which invites the first account whose data Connect reads, above the section that lists those accounts. The contract keeps that on purpose, and this review agrees: the empty state speaks of a different kind of account.

## 4. After the merge

- There is no migration and no backend change. The owner's native `tracking_sys` needs no upgrade for W3, and no provider or live check is involved.
- After updating the local checkout to `main`, the Connections page lists Typeform, Calendly and HighLevel accounts in Form, booking and CRM accounts, each with its tab, Reconnect and Disconnect. The ClickFunnels card says that its sales count through the payment source that processed them.
