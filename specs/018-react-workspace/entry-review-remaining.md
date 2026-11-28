# Spec 018: the remaining screens, entry review

Status: proposed on 2026-11-28 under D-110 for the owner's decision. Nothing here is approved until the owner approves its decisions D1 to D12 (D-111). Branch: `codex/spec-018-remaining-screens`, which starts from `codex/spec-018-sandbox-google` (D-109) so that one pull request carries the sign-in rework, the sandbox switch and this round.

## 1. Purpose
On 2026-11-28 the owner asked to finish the whole frontend. The interface of Spec 018 is on `main` through pull request 23 (D-108), and D-109 reworked the sign-in screen. This review lists what is left, the API that each piece can use on `main`, what it still needs, and a recommendation, so that the round can be approved in one decision.

The rules that apply: customer-facing screens follow the owner's brief and the approved design (D-039, D-082, D-083); product, scope, dependency and schema choices need a recorded decision; the API decides every permission, and the interface shows a person what their role may do.

## 2. What remains
| # | Item | API on `main` | Still needed | Proposal |
|---|---|---|---|---|
| R1 | The offboarding export on the closing page (017-B), and the closing wording of review observation O6 | `POST`, `GET /agencies/{a}/closure/export`, `GET .../download` | A screen | D3 |
| R2 | Billing (017-C): the billing page, the hold, the change of plan, cancellation, payments and invoices; the address of the billing emails (O5) and the hold wording (O7) | Seven routes under `/agencies/{a}/billing` and `GET /billing/prices` | Paddle.js in the browser, which D-104 keeps a separate decision; the Paddle account and the prices before live use | D4, D5 |
| R3 | A person's journey (concept C11) | `GET /identity/subjects`, `/{s}`, `/{s}/timeline`, `/{s}/revenue` | A screen; the concept is not approved (D10 of the completion entry review) | D6 |
| R4 | Privacy and data (concept B12) | `POST /identity/erasures` and its resolution route | A screen; the API keeps no list of earlier requests | D7 |
| R5 | The agency's brand on the screens of client viewers (D8 of the completion entry review) | `GET /agencies/{a}/branding` and its logo | The owner's brief | D8 |
| R6 | Small follow-ups of the merge review: O1, O2, O3 and O8 | O1 needs the reader's own membership; the rest needs nothing | One read field for O1 | D9, D10 |
| R7 | Search (concept F05) | None | A search API, which is a backend decision | D11 |
| R8 | PDF files and printable pages | None | D-095 keeps PDF files separate | D11 |
| R9 | The texts of the terms and the privacy policy | `GET /auth/agreements` (`draft-1`) | The owner's texts | D11 |
| R10 | The design canvas | Not applicable | Pictures of the new screens and of the reworked sign-in | D12 |
| R11 | The address of "Contact us" on the sign-in page (D-109) | Not applicable | The owner's address | When supplied |

## 3. Proposed decisions
**D1. Scope and order.** Build R1 to R6 in six phases: P1 the small follow-ups (R6) and the closing page (R1); P2 billing (R2); P3 a person's journey (R3); P4 privacy and data (R4); P5 the agency's brand for client viewers (R5); P6 the verification of the whole, the canvas and one pull request. R7 to R9 stay out (D11). Recommended.

**D2. Build from the design system, without drawing each screen first.** The new screens use the components and patterns of `docs/design/` that D-082 and D-083 approved. Each phase ends with pictures on the design canvas and the screens running in the sandbox; the owner's corrections follow. This sets aside, for this round only, the drawing gate of D9 of the completion entry review. Alternative: draw every screen on the canvas and wait for approval before building it. Recommended: build first, because the owner asked to finish the frontend.

**D3. The offboarding export (R1).** On the closing page (B15) an Owner sees the state of the export: not asked for, being prepared, ready until a date, expired or failed. The Owner asks for it with the password, as the API requires, until 24 hours before the closing time, and downloads the ZIP file. The closure dialog and the closing page say what the completion of a closure does: every connection is disconnected and the agency's data is purged, so the export is the only copy (O6). No API change.

**D4. Billing (R2).**
- A Billing page at `/agencies/{a}/billing`, the address the billing emails already use (O5). It appears in the agency group of the navigation while billing is enabled. Owners act; Admins read, as the API allows.
- It shows the standing (trial with the days left, active, payment due, on hold, cancelled), the plan and its price in USD, the next payment and the last one. It offers the change of plan with the API's proration preview, cancellation at the end of the paid period and its undoing, the update of the payment method, and the list of payments with their invoices.
- While an agency is on hold, every agency page shows a notice that names the hold and leads to Billing, and the limit messages name the hold (O7).
- With billing switched off, as it is by default, nothing of this is shown.

**D5. Paddle.js (R2).** The checkout and the update of the payment method open Paddle's own window with Paddle.js. The script is loaded from `https://cdn.paddle.com/paddle/v2/paddle.js` only on the Billing page and only after `GET /billing/prices` has answered, with the client token and the environment that the API returns. No npm package is added. The content security policy of Spec 020 must allow the script. The journeys stand in for Paddle.js with a stub that completes the window; no call reaches Paddle. The Paddle account, its sandbox check and the prices stay the owner's inputs (D-103). Alternative: the npm package `@paddle/paddle-js`, a loader for the same script, which adds a dependency. Recommended: the script from Paddle.

**D6. A person's journey (R3, C11).** A People tab in Attribution lists the client's identified people by their pseudonymous labels, with their stage and when they were first and last seen, filtered by stage. A person opens their timeline: visits, touches, leads, sales, consent changes and erasure. With financial access the page also shows their verified sales. The tab only reads, never shows a raw identifier, and follows the API's permissions (identity read, and financial access for sales).

**D7. Privacy and data (R4, B12).** A per-client Privacy and data page in the Manage group, for Owners and Admins. It erases a person's data by an email address, a phone number or a customer reference, or from the People tab, with the objection flag. When the API answers that a request matches more than one person, the page asks which one, through the resolution route. The page also lists what Connect keeps and for how long, from the approved retention decisions. There is no list of earlier requests, because the API keeps none; the audit log keeps them.

**D8. The agency's brand for client viewers (R5).** Client viewers see the agency's display name and logo from its branding profile in the sidebar and the top bar, in place of Connect's. Connect's colours stay, so contrast and states keep their approved values. Alternative: the agency's accent colour on primary buttons as well, when it passes the contrast check. Recommended: name and logo only.

**D9. Revoke only where it works (O1).** Revoke is offered to Owners and Admins, and to others only on the exports they saved. This needs the reader's own membership: `GET /agencies` adds `membership_id` to each agency, a read-only, additive field with an integration test and the contract updated. It is the only API change of the round. Alternative: keep offering Revoke and keep the sentence of the refusal.

**D10. The other follow-ups (O2, O3, O8).**
- O2: the count of kept exports reads "N exports kept; a client keeps at most 50", without claiming room that the reader cannot see.
- O3: sentences for `export_too_large`, `source_unavailable`, `unsupported_currency` and `unsupported_declaration`, where retrying cannot help.
- O8: the agreement versions are read when a form opens and again when it is sent; when they differ, the form shows A03 instead of sending.

**D11. Out of this round.** Search (F05) waits for a decision on its API; PDF files and printable pages stay with D-095; the legal texts wait for the owner; live providers, the native `tracking_sys` migration, hosting and deployment keep their gates (Spec 020).

**D12. Verification and delivery.** Each phase adds unit tests for its rules with regressions, runs the journeys in Chromium and Firefox and the accessibility check of the new screens in light, dark, Arabic and at 390 pixels, and puts pictures of the new screens on the design canvas. Verified commits are pushed under D-051. At the end, one pull request against `main` carries D-109 and this round, without merging; the merge stays the owner's decision.

## 4. What the owner supplies, when ready
- The support address of "Contact us" (D-109).
- For live billing: the Paddle account, its sandbox check and the prices (D-103).
- The texts of the terms and the privacy policy.
