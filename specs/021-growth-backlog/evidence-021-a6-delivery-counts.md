# Spec 021 Wave A completion, W1: evidence for the payment delivery counts and the late refund

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- D-138, items 4.3 and 4.4 of the [completion request](wave-a-completion.md), approved as recommended.
- W1 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md).
- The [contract](contract-021-a6-delivery-counts.md), written and pushed before any code.

**Branch:** `codex/spec-021a6-delivery-counts`, from `main` at `82890a5`. No migration. Its pull request is [PR 48](https://github.com/nebo23/tracking_sys/pull/48).

| Commit | Content |
|---|---|
| `198136a` | The contract: the route, the closed codes, the sentences, the card, the measurement and its stop threshold |
| `6e28b33` | Backend: the route and service, the OpenAPI snapshot, the integration cases and the contract's corrected sentence on a closing agency |
| `926e725` | Frontend: the card block, the sentences in English and Arabic, the client types, the unit and rule tests, and the step of journey 19 |
| `35378e1` | The documents, the tracker row, the contract's standing case and this evidence |
| `9b75c6b` | The delivery steps the Stripe and Whop guides count, the tested tree and the notes |
| The commit that adds this row | Pull request 48 named here and in the tracker |

## 1. What changed

| Change | Files |
|---|---|
| `GET /agencies/{agency_id}/clients/{client_id}/payment-sources/{source_id}/delivery-counts`:<br>• for signed-in Owners and Admins of the agency, with access to the client (`_manager` read path, then `get_client`);<br>• every other caller, a source of another client or agency and an unknown source get the same `403 access_denied`;<br>• it counts the source's `payment_callback_diagnostics` rows of the last 30 days, the table's retention, by outcome and closed reason;<br>• the cutoff is read once from `clock_timestamp()` and bound;<br>• no amount, identifier, digest, delivery time or payload | `backend/app/services/payments.py`, `backend/app/api/payments.py` |
| `PaymentDeliveryCounts` and `PaymentDeliveryReason` in the contract (`reason` is the closed set `REASONS`), and the client types generated again | `contracts/openapi.json`, `frontend/src/api/schema.d.ts`, `frontend/src/api/integrations.ts` |
| Each payment card (Paymob, Stripe, Whop, Kashier) shows Deliveries in the last 30 days:<br>• Counted, Repeats of a delivery already counted, Test mode, never counted;<br>• Not counted, by reason, with a sentence for each of the 16 codes in English and Arabic;<br>• Not counted, no reason recorded, when the counts of `not_posted` and `unmapped` exceed their reasons;<br>• nothing for an empty window, and a quiet line when the read fails | `frontend/src/features/integrations/shared.tsx`, `PaymentsTab.tsx`, `StripeCard.tsx`, `WhopCard.tsx`, `KashierCard.tsx`, `frontend/src/i18n/en.json`, `ar.json` |
| The late refund (4.3): the sentence of `failed` names a payment that failed and a refund that failed after it was issued, for which the merchant must refund the customer another way. The ledger, the mappers and `test_a61_14` and `test_a62_21` are unchanged | `en.json`, `ar.json` |
| Tests | `backend/tests/integration/test_payment_delivery_counts.py`, `frontend/tests/unit/features/integrations.test.tsx`, `frontend/tests/browser/19-integrations.spec.ts` |
| Documents: the delivery counts in the payments guide, and what the card shows in the Stripe, Whop and Kashier live-check guides | `docs/engineering/payments.md`, `docs/engineering/live-checks/stripe.md`, `whop.md`, `kashier.md` |

No table, column, index, dependency, setting, keyring or provider call is added. The native `tracking_sys` needs no upgrade for this branch.

## 2. The measurement (contract section 5)

The threshold was written in the contract before the run: the route ships without an index if the median of five reads is at most 0.5 s and no read exceeds 1.0 s.

| Rows in the window | Spread | Seeding | Median of five reads | Slowest |
|---|---|---|---|---|
| 1,000,000 | 2 agencies, 100 sources | 15.8 s | 0.049 s | 0.05 s |

The opt-in case `test_w1_06` of `test_payment_delivery_counts.py`, with `TRACKING_REPORT_MEASURE=1`, on the disposable database. The read is within the threshold, so no index is proposed and there is no stop point.

## 3. Regressions at the base

The new cases were copied onto a checkout of `82890a5` and run there:
- **Backend:** `test_w1_01` to `test_w1_05` fail with `404 {"detail":"Not Found"}`; the measurement case is skipped by design. 5 failed, 1 skipped.
- **Frontend:** the three card cases and the rule test of `integrations.test.tsx` fail; the other 54 cases pass. 4 failed, 54 passed.

At the head, all of them pass.

## 4. Cases and mutants

| Contract rule | Cases |
|---|---|
| Each provider's codes appear with their counts, and the sums hold | W1-01: signed Paymob, Stripe, Whop and Kashier deliveries through their callbacks |
| The late refund stays posted and shows under `failed` | W1-02: a Stripe and a Whop refund that succeeded, then failed. The ledger keeps the net |
| The window is the last 30 days | W1-03: rows at 30 days minus a minute count, rows at 30 days plus a minute do not |
| Isolation and roles | W1-04: Owners and Admins read their own source. A Member, a client viewer, another agency's Owner, an Admin of another agency through its own path, a source of another client, a source of another agency and an unknown source all get the same `403`. A malformed ID gets `422` |
| Standing | W1-04: on hold (017-C) the counts stay readable; a suspended agency gets `403` |
| Empty window, no identifiers, a disabled source | W1-05 |
| The card's block, the reason-not-recorded line, nothing for an empty answer, the quiet line for a failed read, the Kashier and Paymob sentences, no request for a non-manager | The W1 cases of `integrations.test.tsx` and the existing non-manager case |
| Every code of `REASONS` has a sentence in English and Arabic | The rule test, which reads `REASONS` from `backend/app/models/payments.py` |
| The counts of real signed deliveries, in the browser | Journey 19: the Stripe charge under Counted, the forged one nowhere; Whop's sandbox delivery and its retry under Test mode; Kashier's sale and repeat under the amount gate; nothing for the quiet Paymob source |

The mutants (`mutants_w1.py`), each with its detectors declared before the run, after a clean baseline of 6 backend and 58 frontend cases. A mutant counts only when a declared detector fails. 10 of 10 caught:

| Mutant | Declared detector |
|---|---|
| W1-1, the window is 31 days | W1-03 |
| W1-2, a source of another client is read through this client's path | W1-04 |
| W1-3, the counts are not limited to the source | W1-01, W1-02 |
| W1-4, any member reads the counts | W1-04 |
| W1-5, the counts of one outcome's reasons are not added | W1-01 |
| W1-6, `test_mode` reasons are omitted | W1-01 |
| W1-7, an all-zero answer is drawn | The card case "shows what each source received" |
| W1-8, the reason-not-recorded line needs two deliveries | The same case |
| W1-9, a failed read draws nothing | The card case "says when the counts could not be loaded" |
| W1-10, the new codes get no sentence | Both card cases with the new codes |

## 5. Checks run on this workstation

The integration modules ran against the disposable PostgreSQL `tracking-w1-test` (image `postgres:18.6-bookworm`) on 127.0.0.1:55433, created empty for the full suite. The browser journeys ran on their own disposable stack `tracking-e2e-h1` (56464, 8040, 5213) with Playwright 1.64.1. Python is 3.12.4 and Node is 24.17.0.

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed (455 files) |
| Backend unit suite (`-m "not integration"`) | 1,462 passed |
| Full backend integration suite: 1,047 cases in 17 foreground batches of at most 70, on one disposable database | **1,035 passed, 0 failed, 12 skipped:**<br>• 9 opt-in measurement cases, skipped by design (BV19, AV16, T18, the 006/007 review measurement and W1's own);<br>• the 3 browser journeys of the tracker, which need the browser flag |
| `test_payment_delivery_counts.py` again at `6e28b33`, after the standing case was added | 5 passed, 1 skipped (the measurement) |
| OpenAPI snapshot, generated again | The semantic diff adds the path and the two schemas, and changes nothing else |
| Frontend `typecheck`, `lint`, `api:check` | Passed. The contract types match `contracts/openapi.json` |
| Frontend unit suite | 45 files, 882 tests passed |
| Frontend `build`, `build:check` | Passed: 164 files, 3,531 KiB. The build gives only the existing chunk-size warning, and the bundle check found no secret, key, token or backend setting |
| Journey 19 (integrations), `--trace off` | Chromium 1 of 1 passed, Firefox 1 of 1 passed. Three later Firefox runs on this tree, while W3 was verified with 1.6 GB of free memory: 1 passed, 2 failed. Both failures reached the 90-second test timeout in steps before W1's step (the Calendly connection, and the signed webhook source), with the page still waiting on an earlier dialog. W3's tree fails the same way (section 7) |
| Mutation check | 10 of 10 caught (section 4) |

**The tested tree.** The 17 integration batches, the backend mutants and journey 19 ran on a tree whose application code equals `926e725`. After them, only the standing case of W1-04 (rerun: 5 passed, 1 skipped), the name of one frontend case and the typed loop of the rule test changed; the frontend unit suite, `typecheck` and `lint` ran again after those changes. `35378e1` and later commits change documents only.

Batch 15 has the existing pydantic `UnsupportedFieldAttributeWarning` (an `alias` of `Origin` without effect), which predates this branch.

## 6. Not run here, and why

- **The tracker's three browser journeys** were skipped in the integration suite. W1 does not change the tracker package, collection or its routes.
- **Journey 19's new step at the base** was not run. It looks for a block that does not exist at `82890a5`; the unit cases prove the failure at the base.
- **No live check.** The delivery counts read only Connect's own diagnostics, and no provider is called. In the owner's sandbox checks, every Stripe and Whop delivery is a test and shows under Test mode; the live-check guides say so.

## 7. Notes

- **Journey 19 in Firefox is intermittent on this workstation.** With little free memory, the whole journey can exceed its 90-second test timeout in a step that W1 does not touch. The failures do not depend on W1: they occur before its step and on W3's tree too. They join the intermittent-test follow-ups of T.F; the reviewer's run is the check.
- **A reason belongs to an outcome that was not counted.** The check `valid_reason` of `payment_callback_diagnostics` would accept a reason on a `stored` or `duplicate` row, but no code writes one: every posting is recorded as `Mapped(outcome, None, posting)`, so the reason of a stored or repeated delivery is always empty. `PaymentDeliveryReason.outcome` is therefore `not_posted`, `unmapped` or `test_mode`.
- **The read-back writes no diagnostic row.** Read the last 30 days posts through the same mapping but records no delivery, so its objects never appear in these counts.

## 8. The distinct code that 4.3 does not build

The diagnostics give a failed payment and a refund that failed after it succeeded the same `failed` reason, and the shared sentence names both cases. That is enough for the card: the count tells the owner that something failed, and the provider's dashboard tells which. A distinct code would change `valid_reason`, a migration that D-138 does not approve, so it is not built. If the owner wants the two cases counted apart, the proposal is an additive migration that adds `refund_failed` to `valid_reason`, with the Stripe and Whop mappers giving it to a refund that failed after it succeeded.
