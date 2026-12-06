# Spec 021 Wave A completion, W3: form, booking and CRM accounts on the Connections page

Date: 2026-12-06, Africa/Cairo.

**Authority:** D-138, items 4.8 and 4.6 of the [completion request](wave-a-completion.md), approved as recommended, and W3 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md). O-1 of the [A3.3 merge review](merge-review-021-a3-3-clickfunnels.md) is checked here.

**Base:** `main` at `82890a5`. Frontend only: no API, contract, schema, migration, dependency or setting changes.

## 1. What changes

| Item | Today | After W3 |
|---|---|---|
| 4.8 | Typeform, Calendly and HighLevel connections, and their stand-ins, are cards in the account grid of the Connections page, between the social, advertising and store accounts. The Forms and Bookings and CRM tabs connect them but offer no Disconnect | They leave the grid for a section of their own, Form, booking and CRM accounts, like the public-profile reader's section. Each keeps Reconnect and Disconnect, with the existing dialogs, and names the tab that uses it |
| 4.6 | The ClickFunnels card says that a submission is a lead, never revenue | It also says that ClickFunnels sales are counted through the payment source that processed them, for example a Stripe source. No ClickFunnels order source is built |
| A3.3 O-1 | The setup step names Replace secret since PR 37 (`4157c62`) | Unchanged. A unit case asserts it |

## 2. The section

- **Which connections.** A connection whose provider's family is `forms`, `bookings` or `crm` in the frontend's provider presentation (`typeform`, `calendly`, `gohighlevel` and their `synthetic_` stand-ins). A disconnected one stays in the table of disconnected accounts, as today. Every other connection keeps its place.
- **Where.** After the account grid and before Public profiles. It is drawn only when the client has at least one such connection that is not disconnected.
- **Each row:**
  - the provider's mark and name, the account's label when the API gives one, and the day it was connected;
  - its state, with the grid's words: Connected, Reconnect needed, or Disconnecting;
  - the tab that uses it: Forms for a forms account, Bookings and CRM for a booking or CRM account. It is a link to that tab of the Integrations page when the person can open it. The Forms tab is for Owners and Admins only, so Analysts and client viewers see its name without a link;
  - for Owners and Admins, Reconnect when the API's `actions.reconnect` allows it and Disconnect when `actions.disconnect` allows it. Disconnect opens the existing confirmation dialog. An account being removed has neither. Analysts and client viewers see the rows without actions.
- **What it does not do.** No coverage, sync or backfill, because these accounts have no streams of their own: they deliver events through their sources. The row does not read coverage. A reconnect returns to the Connections page, as the grid's card does today.
- **The empty state** of the account grid is unchanged. It speaks of the accounts whose data Connect reads.
- **Words.** English and Arabic, and both themes.

## 3. Verification

- **Unit (`connections.test.tsx`):**
  - the three providers leave the grid and appear in the section, with their tabs, while another account keeps its card;
  - no coverage is read for them;
  - Disconnect opens the existing dialog and sends the request; Reconnect sends its request and leaves for the provider;
  - an account being removed shows Disconnecting without actions, while the others keep theirs;
  - an Analyst and a client viewer see the rows without actions, the Forms tab without a link and the Bookings and CRM tab as a link;
  - no section without such a connection, and a disconnected one stays in the disconnected table;
  - Arabic words.
- **Unit (`integrations.test.tsx`):** the ClickFunnels sentence, and the setup step that names Replace secret.
- **Journeys** in Chromium and Firefox, with `--trace off`:
  - 14 (connections), unchanged;
  - 19 (integrations), with a step that opens the Connections page after the Calendly, Typeform and HighLevel steps, finds the three rows in the section and none in the grid, and follows the Bookings and CRM link;
  - 10 (accessibility), because the layout of the Connections page changes.
- **Frontend checks:** `typecheck`, `lint`, `api:check`, the unit suite, `build`, `build:check`.
- **Mutation check:** the section's filter, the grid's exclusion, the Forms link rule, the manager rule of the actions, the API's action flags, the tab of each family and the ClickFunnels sentence, each with its detector declared before the run.
