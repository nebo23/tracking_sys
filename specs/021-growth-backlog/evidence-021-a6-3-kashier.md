# Spec 021-A6.3 Kashier: evidence

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- GP-04 and WA-9 (D-122): Kashier sources, with the amount's unit confirmed before anything posts.
- D-136 (1) and (4): Kashier events are verified over `signatureKeys` with the Payment API Key of the source's mode; no Kashier amount posts until its unit is confirmed by reliable documentary evidence or by a test-mode check the owner agrees to; merchant, mode and original-order bindings hold, and nothing is counted twice.
- D-136 (3): within these scopes the implementing model verifies, commits, pushes, and opens or updates pull requests after successful checks. It does not merge.

**Branch:** `codex/spec-021a63-kashier`. It started from `f1d7dd5`, the D-136 record on top of `main` at `28746d5` and the 019-A preparation (`08a691f`); both reached `main` with PR 44 at `4b898e4`. It then took the head of the read-back reasons ([PR 45](https://github.com/nebo23/tracking_sys/pull/45), `ef4b90a`), which holds `main` at `4b898e4`. Both change the payment cards, the message files, the integrations unit tests and journey 19. PR 45 subsequently merged at `71430a5`. This review incorporates that commit and reconciles the execution tracker.

| Commit | Content |
|---|---|
| `2353d93` | The fact sheet, revision 1 (no code) |
| `69dc1b2` | The merge of the PR 45 head. Only the execution tracker conflicted: its A6.1 and A6.2 rows come from PR 45, its A6.3 row from this branch |
| `93b1614` | The fact sheet, revision 2: the signature samples, the signed-field rule, the printed example, the experiment and the contract as built |
| `49705ff` | Backend: the Kashier module, the sources, the callback, the mapping and the gate, migration `0046_kashier_payments`, the contract and integration cases, the OpenAPI snapshot |
| `3a7fa22` | Frontend: the Kashier card, the messages, the client types, the unit cases and the step of journey 19 |
| `d9fdf3b` | Tests: the diagnostic rows checked by their columns, and the 64 KiB bound (review of the implementation before the pull request) |
| The commit that adds this file | The payments guide, the live-check guide, this evidence and the tracker rows |
| The commit after it | The 2026-12-06 re-check of the ManyChat and Paymob documentation that D-136 asked for (Wave A preparation, sections 7 and 11, and the tracker's waiting row). Documents only, and separable |

## 1. What changed

| Change | Files |
|---|---|
| The Kashier module: the signed string over `signatureKeys` (sorted, once each, RFC 3986 values, numbers as the body writes them), the hex HMAC-SHA256 under each live Payment API Key, and the mapping from signed fields only | `backend/app/payments/kashier.py` |
| Kashier sources: the declared merchant ID and mode, the sealed Payment API Key and its replacement with a 24-hour overlap, GP-04's overlap confirmation, and the callback that answers 200 without a body | `backend/app/services/payments.py`, `backend/app/api/payments.py`, `backend/app/models/payments.py`, `backend/app/api/middleware.py`, `backend/app/config.py`, `backend/app/privacy/providers.py`, `backend/app/privacy/token_secrets.py`, `.env.example` |
| Migration `0046_kashier_payments`: the provider, the region `egypt`, the binding of the merchant and the mode, and the reasons `amount_unit_unconfirmed` and `unsigned_field`. The downgrade refuses stored Kashier state | `backend/migrations/versions/0046_kashier_payments.py` and the head pins of eight migration tests |
| The contract: two source routes, the callback, `KashierSourceInput`, `KashierKeyInput`, and `test` among the environments of `PaymentSourceResponse` | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| The Kashier card of the Payments tab. The Whop card narrows the shared environment field to its own two values | `frontend/src/features/integrations/KashierCard.tsx`, `PaymentsTab.tsx`, `WhopCard.tsx`, `frontend/src/api/integrations.ts`, `frontend/src/i18n/en.json`, `ar.json` |
| Tests | `backend/tests/kashier_api.py` (an independent signer), `backend/tests/test_kashier_contract.py`, `backend/tests/integration/test_kashier.py`, `frontend/tests/unit/features/integrations.test.tsx`, `frontend/tests/unit/i18n.test.ts`, `frontend/tests/browser/19-integrations.spec.ts`, `frontend/tests/browser/support/collect.ts`, `stack.ts` |
| Documents | `docs/engineering/payments.md`, `docs/engineering/live-checks/kashier.md`, the [fact sheet](fact-sheet-021-a6-3-kashier.md), this evidence and the [tracker](execution-tracker.md) |

No dependency is added. Nothing calls Kashier, and no Kashier account was used.

## 2. Cases and mutants

**The owner's four Kashier conditions (D-136 (4)) and the cases that prove them.** The contract cases are in `backend/tests/test_kashier_contract.py` (19 functions, 93 cases with their parameters) and the integration cases in `backend/tests/integration/test_kashier.py` (a63_01 to a63_11).

| Condition | Proved by |
|---|---|
| **`signatureKeys` are kept.** The signature covers exactly the fields that `data.signatureKeys` names, under the Payment API Key of the source's mode. | **Contract cases:**<br>• the documentation's printed example as a known answer;<br>• RFC 3986 encoding byte by byte;<br>• numbers signed exactly as written;<br>• the value types;<br>• bounded plain keys;<br>• a repeated key signed once and an absent one left out;<br>• a hex header;<br>• one live key needed.<br><br>**Unsigned fields:**<br>• the unsigned operation changes nothing;<br>• a relied-upon field must be signed (`unsigned_field`).<br><br>**Integration:**<br>• a63_05: a tampered body, the unsigned operation swapped, a wrong key, the routes, and the switch off;<br>• a63_06: a replaced key overlaps for a day. |
| **The merchant and the mode are bound.** | **Contract:** the merchant ID's documented shape.<br><br>**Integration:**<br>• a63_01: the merchant and the mode are fixed once declared, and a mismatched key route is refused;<br>• a63_04: a test-mode source posts nothing;<br>• a63_08: under migration `0046` the database refuses a Kashier source with another mode, no mode, no merchant, a malformed merchant, another region or Paymob's integration IDs, and a merchant on a Paymob source. |
| **A refund keeps its original order.** | `kashierOrderId` is a relied-upon signed field: a63_04's unsigned `kashierOrderId` posts nothing (`unsigned_field`).<br><br>Linking a refund to the sale of its original order arrives with the change that opens the gate. Nothing posts before then, so no refund can adjust a wrong sale. |
| **Nothing is counted twice.** | **Contract:** no mapping posts an amount, and the delivery digest follows the received signature.<br><br>**Integration:**<br>• a63_03: a sale of 125 and a refund of 25, each sent twice, leave four empty 200 answers, four held diagnostics, no evidence and an empty ledger;<br>• a63_07: GP-04's overlap confirmation in both orders, so the same payments cannot also reach a store;<br>• a63_09 and a63_11: the downgrade refuses stored Kashier state. |

Also covered:
- **a63_02:** roles, tenants, the switch, and the read-back's 409 `provider_mismatch`;
- **a63_10:** the route's 64 KiB bound, between the 16 KiB default and the 413 above it.

**Mutants.** K1 through K12 were caught by the contract suite during the review. K13 through K19 still require the disposable database. Each of its 19 mutants breaks one rule of the contract and must make a contract or integration case fail. Among them: the signed keys left unsorted, a slash left unencoded, numbers reformatted, the test mode taken from the wrong value, the overlap check removed, a key accepted for another provider's source, a body in the callback's answer, `sandbox` allowed by the migration, and the 64 KiB route bound removed.

## 3. Checks run on this workstation

**Status of the checks: incomplete.** On 2026-12-06 at 00:57 (Africa/Cairo), the system stopped the full integration run in the background because the workstation was critically low on memory. The owner subsequently requested completion of the checks and a conditional merge. The review results below supersede the initial interruption report.

**Setup.**
- The integration modules ran against the disposable PostgreSQL `tracking-kashier-test` (image `postgres:18.6-bookworm`) on 127.0.0.1:55433.
- Journey 19 ran on its own disposable stack `tracking-e2e-h1` (56464, 8040, 5213) with Playwright 1.64.1. Node is 24.17.0.
- **The tree.** The backend checks ran on the tree of `d9fdf3b`:
  - `d9fdf3b` changes only `test_kashier.py` and a comment of the middleware;
  - its corrections were saved at 00:29, before any batch with a Kashier module started (batch 06, which holds `test_kashier.py`, ran from 00:45).

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` (whole backend, at `d9fdf3b`) | Passed (453 files) |
| `test_kashier_contract.py` | 93 passed |
| Backend unit suite (`-m "not integration"`) | 1,461 passed |
| Full backend integration suite: 1,038 cases in 10 foreground batches of at most 120, on one disposable database | **Batches 01 to 08: 887 passed, 0 failed, 8 skipped.** The 8 skips are opt-in measurement cases, skipped by design (BV19, AV16, the 006/007 review measurement and the commerce scale measurement). They include all 11 Kashier cases (batch 06).<br><br>**Batch 09** (109 cases, `test_saas_plans.py` to `test_verification_code.py`): stopped by the system after 35 passed, none failed.<br><br>**Batch 10** (34 cases, `test_whatsapp.py` and `test_whop.py`): not run. |
| The 3 tracker browser journeys | Not re-run: `packages/` is unchanged against `main` |
| Frontend: the integrations and i18n unit files, at `3a7fa22` | 63 passed |
| Journey 19 (integrations), at `3a7fa22` | Chromium and Firefox passed. The axe scan of the whole page, with the Kashier card, passed in the light and dark themes |
| Outstanding at the initial interruption | • batches 09 and 10;<br>• the mutation check (K1 to K19);<br>• the full frontend unit suite;<br>• `typecheck`, `lint`, `build`, `build:check` and `api:check`;<br>• journeys 10 (accessibility) and 28 (stores) in both browsers, because the Payments tab now always shows the gate notice |

### Subsequent review on 2026-12-06

The reviewer reconciled the branch with main at `71430a5` and corrected a signature-verification error. A signed text value that cannot be encoded as UTF-8 now follows the existing invalid-body handling. The route translates that result to HTTP 401. A regression covers this case.

| Check | Review result |
|---|---|
| Kashier contract suite on the corrected code | 94 passed |
| Backend lint and format | Both passed across the backend |
| Frontend unit suite | 878 passed across 45 files with one worker |
| Frontend static and build checks | TypeScript, ESLint, the production build, bundle checks and generated API types passed |
| Mutation checks | K1 through K12 each produced an assertion failure in the contract suite on a separate test copy |
| Integration batches 09 and 10, K13 through K19 | Pending on disposable PostgreSQL. Docker access and outbound loopback connections were denied in the review environment |
| Browser journeys 10 and 28, Chromium and Firefox | The tests were discovered. Stack setup stopped before browser assertions because Docker access was denied |
| Backend unit suite | The initial run passed 1,461 cases before the new regression. The review environment also prevents checks using local network services from passing. A full clean rerun remains outstanding |

The earlier integration summaries and journey 19 apply to the commits identified above.

## 4. Not covered here

- **Connect's callback was not reached by Kashier.** Kashier sends webhooks only to a public HTTPS address, and Connect's callback is not public before Spec 020. The signature is proven against the documentation's printed example and an independent signer; a real delivery is verified once the callback is reachable.
- **The amount's unit, the unsigned operation and the mode.** They are settled only by the owner's test-mode experiment ([fact sheet](fact-sheet-021-a6-3-kashier.md), section 3; [guide](../../docs/engineering/live-checks/kashier.md)). Until the owner's recorded decision and a reviewed code change, every Kashier success is held by the gate.

## 5. Still outside this unit

- **Payments received while the gate is closed may never be counted.** Diagnostic rows hold no amount and are deleted after 30 days, and Kashier's resend window is not documented. The card, the payments guide and the live-check guide say so.
- **The bounded read and the Secret Key.** The order read of the experiment's decision rule needs the Secret Key and is added only with the change that opens the gate.
- **Deliveries that post nothing are not shown** (N-2 of the [read-back evidence](evidence-021-a6-readback-reasons.md)), as for the other payment providers.
- **A refund that fails after it succeeded** (O-2 of the A6.1 review) does not arise while nothing posts; it applies to Kashier once the gate opens.
