# Spec 021-A6.3 Kashier: evidence

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- GP-04 and WA-9 (D-122): Kashier sources, with the amount's unit confirmed before anything posts.
- D-136 (1) and (4): Kashier events are verified over `signatureKeys` with the Payment API Key of the source's mode; no Kashier amount posts until its unit is confirmed by reliable documentary evidence or by a test-mode check the owner agrees to; merchant, mode and original-order bindings hold, and nothing is counted twice.
- D-136 (3): within these scopes the implementing model verifies, commits, pushes, and opens or updates pull requests after successful checks. It does not merge.
- D-137 (2026-12-06): the pull request stays open for the owner's review. It is not merged, set to auto-merge or put in a merge queue, and D-131 does not apply to it. Kashier amounts stay gated until the owner's test-mode check; no result is assumed and no real payment is used.

**Branch:** `codex/spec-021a63-kashier`. It started from `f1d7dd5`, the D-136 record on top of `main` at `28746d5` and the 019-A preparation (`08a691f`); both reached `main` with PR 44 at `4b898e4`. It then took the head of the read-back reasons ([PR 45](https://github.com/nebo23/tracking_sys/pull/45), `ef4b90a`), which holds `main` at `4b898e4`. Both change the payment cards, the message files, the integrations unit tests and journey 19. PR 45 subsequently merged at `71430a5`. This review incorporates that commit and reconciles the execution tracker.

| Commit | Content |
|---|---|
| `2353d93` | The fact sheet, revision 1 (no code) |
| `69dc1b2` | The merge of the PR 45 head. Only the execution tracker conflicted: its A6.1 and A6.2 rows come from PR 45, its A6.3 row from this branch |
| `93b1614` | The fact sheet, revision 2: the signature samples, the signed-field rule, the printed example, the experiment and the contract as built |
| `49705ff` | Backend: the Kashier module, the sources, the callback, the mapping and the gate, migration `0046_kashier_payments`, the contract and integration cases, the OpenAPI snapshot |
| `3a7fa22` | Frontend: the Kashier card, the messages, the client types, the unit cases and the step of journey 19 |
| `d9fdf3b` | Tests: the diagnostic rows checked by their columns, and the 64 KiB bound (review of the implementation before the pull request) |
| `9d819bf` | The payments guide, the live-check guide, this evidence and the tracker rows |
| `f325a4d` | The 2026-12-06 re-check of the ManyChat and Paymob documentation that D-136 asked for (Wave A preparation, sections 7 and 11, and the tracker's waiting row). Documents only, and separable |
| `5bb62de` | The review of 2026-12-06: `main` at `71430a5` merged in (PR 45 merged), and signed text that cannot be encoded as UTF-8 refused as an invalid body (401), with its contract case |
| The commit that adds this row | The complete verification of `5bb62de` (sections 2 and 3), the owner's hold on the pull request (D-137) and the tracker rows. Documents only |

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

**The owner's four Kashier conditions (D-136 (4)) and the cases that prove them.** The contract cases are in `backend/tests/test_kashier_contract.py` (19 functions, 94 cases with their parameters) and the integration cases in `backend/tests/integration/test_kashier.py` (a63_01 to a63_11).

| Condition | Proved by |
|---|---|
| **`signatureKeys` are kept.** The signature covers exactly the fields that `data.signatureKeys` names, under the Payment API Key of the source's mode. | **Contract cases:**<br>• the documentation's printed example as a known answer;<br>• RFC 3986 encoding byte by byte;<br>• numbers signed exactly as written;<br>• the value types;<br>• bounded plain keys;<br>• a repeated key signed once and an absent one left out;<br>• a hex header;<br>• one live key needed.<br><br>**Unsigned fields:**<br>• the unsigned operation changes nothing;<br>• a relied-upon field must be signed (`unsigned_field`).<br><br>**Integration:**<br>• a63_05: a tampered body, the unsigned operation swapped, a wrong key, the routes, and the switch off;<br>• a63_06: a replaced key overlaps for a day. |
| **The merchant and the mode are bound.** | **Contract:** the merchant ID's documented shape.<br><br>**Integration:**<br>• a63_01: the merchant and the mode are fixed once declared, and a mismatched key route is refused;<br>• a63_04: a test-mode source posts nothing;<br>• a63_08: under migration `0046` the database refuses a Kashier source with another mode, no mode, no merchant, a malformed merchant, another region or Paymob's integration IDs, and a merchant on a Paymob source. |
| **A refund keeps its original order.** | `kashierOrderId` is a relied-upon signed field: a63_04's unsigned `kashierOrderId` posts nothing (`unsigned_field`).<br><br>Linking a refund to the sale of its original order arrives with the change that opens the gate. Nothing posts before then, so no refund can adjust a wrong sale. |
| **Nothing is counted twice.** | **Contract:** no mapping posts an amount, and the delivery digest follows the received signature.<br><br>**Integration:**<br>• a63_03: a sale of 125 and a refund of 25, each sent twice, leave four empty 200 answers, four held diagnostics, no evidence and an empty ledger;<br>• a63_07: GP-04's overlap confirmation in both orders, so the same payments cannot also reach a store;<br>• a63_09 and a63_11: the downgrade refuses stored Kashier state. |

Also covered:
- **a63_02:** roles, tenants, the switch, and the read-back's 409 `provider_mismatch`;
- **a63_10:** the route's 64 KiB bound, between the 16 KiB default and the 413 above it.

**Mutants.** Each of the 19 mutants breaks one rule of the contract. Before each run, the test functions that must detect it were declared; a mutant counts as caught only when one of them is reported failed. A run with an `ERROR` line, a refused or unreachable database, a wrong number of collected cases or an unexpected exit code would have been invalid, never a detection. K1 to K12 change the verification module and ran on the contract module; K13 to K19 ran on the integration module against the disposable database. K17 changes the upgrade of `0046`, which an up-to-date database never runs again: the database was created afresh and upgraded to `0045_whop_payments` first, so the run's own upgrade applied the mutated constraint (checked afterwards: the Kashier binding allowed `sandbox`), and the database was recreated after it. All 19 were caught at `5bb62de`.

| Mutant | Declared detector that failed | Failure |
|---|---|---|
| K1: the signed keys are not sorted | `test_values_are_encoded_under_rfc_3986_byte_by_byte` | AssertionError: the string follows the body's key order |
| K2: a slash is left unencoded | `test_values_are_encoded_under_rfc_3986_byte_by_byte` | AssertionError: `/` instead of `%2F` |
| K3: numbers are reformatted | `test_a_number_is_signed_exactly_as_the_body_writes_it` (`123.450`, `1E2`, `1.0`, `0.5e-3`) | `verify` refuses the correctly signed body (`Unverifiable: invalid_body`) inside the case's assertion; 37 other cases fail too |
| K4: the signature is compared with its case | `test_the_documented_example_is_a_known_answer`, `test_the_signature_needs_one_live_key`, `test_the_delivery_digest_follows_the_received_signature` | `verify` refuses the upper-case digest (`invalid_signature`) |
| K5: only the first live key is tried | `test_the_signature_needs_one_live_key` | `verify` refuses the key that is still in its overlap (`invalid_signature`) |
| K6: a test-mode source goes through the gate | `test_a_test_mode_source_posts_nothing_and_says_no_more` | AssertionError: the gate instead of `test_mode` |
| K7: an unsigned order ID is trusted | `test_a_relied_upon_field_must_be_signed[kashierOrderId]` | AssertionError: the gate instead of `unsigned_field` |
| K8: `PENDING` is not recognised | `test_only_a_success_reaches_the_gate[PENDING-not_posted-pending]` | AssertionError: `unsupported_state` instead of `pending` |
| K9: any status reaches the gate | `test_only_a_success_reaches_the_gate` (three cases) | AssertionError: the gate instead of `unsupported_state` |
| K10: the currency is not checked | `test_the_currency_and_the_amount_are_checked_before_the_gate` (four cases) | AssertionError: the gate instead of `unsupported_currency` |
| K11: the amount is not checked | the same function (eight cases) | AssertionError: the gate instead of `invalid_amount` |
| K12: any text is a signed key | `test_signature_keys_are_a_bounded_list_of_plain_keys` (two cases) | AssertionError: `invalid_body` is not raised |
| K13: the service maps every source as live | `test_a63_04_test_mode_pending_failed_and_unsigned_events_post_nothing` | AssertionError: the test-mode source's rows are held by the gate instead of `test_mode` |
| K14: a Kashier source skips the overlap confirmation | `test_a63_07_a_kashier_source_needs_the_overlap_confirmation_in_both_orders` | AssertionError: 201 instead of 409 `overlap_confirmation_required` |
| K15: any source takes a Kashier key | `test_a63_06_a_replaced_key_overlaps_for_a_day` | AssertionError: a Stripe source accepts a Kashier key (200 instead of 409 `provider_mismatch`) |
| K16: the callback answers with a body | `test_a63_03_a_verified_success_is_held_and_a_repeat_is_never_a_duplicate`, `test_a63_10_an_oversized_body_is_refused_before_anything_is_read` | AssertionError: `{}` instead of an empty body |
| K17: the schema lets a Kashier source take the sandbox | `test_a63_08_the_schema_binds_a_merchant_and_a_mode_to_kashier_sources_only` | `Failed: DID NOT RAISE IntegrityError` |
| K18: the downgrade forgets the new reasons | `test_a63_11_the_downgrade_refuses_a_diagnostic_with_a_new_reason` | The test expects the guard's `RuntimeError`. Without the guard, PostgreSQL refuses the downgrade itself: the `0045` reason constraint cannot be added again over a row with a new reason (`IntegrityError`, `CheckViolation`). Alembic's transaction rolled back, and the database stayed at `0046` with its constraints |
| K19: the callback has the default body limit | `test_a63_10_an_oversized_body_is_refused_before_anything_is_read` | AssertionError: 413 for a 40 KB delivery instead of 200 |

## 3. Checks run on this workstation

**Status: complete at `5bb62de`** (2026-12-06, Africa/Cairo). Every check below ran on the tree of `5bb62de` unless its row names another commit. After `d9fdf3b` the code changed only in `backend/app/payments/kashier.py` and its contract case (`git diff --stat d9fdf3b 5bb62de -- backend contracts frontend packages infra`), so integration batches 01 to 08 of `d9fdf3b` stand and only their Kashier module ran again. The frontend, the contract and `packages/` are unchanged since `3a7fa22`.

**Setup.**
- A detached checkout of `5bb62de` without `.env`; Python 3.12.4 from the project's virtual environment; Node 24.17.0 and Playwright 1.64.1.
- The integration modules ran against the disposable PostgreSQL `tracking-kashier-test` (image `postgres:18.6-bookworm`) on 127.0.0.1:55433, in foreground batches of at most 120 cases, one at a time, each result recorded as it finished. The database was recreated around the migration mutants.
- The journeys ran on their own disposable stack `tracking-e2e-h1` (56464, 8040, 5213). The owner's local sandbox was left running and untouched.

| Check | Result |
|---|---|
| `ruff check`, `ruff format --check` (whole backend) | Passed (453 files) |
| Backend unit suite (`-m "not integration"`) | 1,462 passed |
| `test_kashier_contract.py` | 94 passed |
| Integration batches 01 to 08 (at `d9fdf3b`, from 00:45) | 887 passed, 0 failed, 8 skipped. The skips are opt-in measurement cases, skipped by design (BV19, AV16, the 006/007 review measurement and the commerce scale measurement) |
| `test_kashier.py` (the Kashier module of batch 06), again at `5bb62de` | 11 passed |
| Batch 09 from its start (109 cases, `test_saas_plans.py` to `test_verification_code.py`) | 106 passed, 3 skipped: the tracker browser journeys, which need the browser flag |
| `test_tracker_journey.py` with the browser flag | 3 passed |
| Batch 10 (34 cases, `test_whatsapp.py` and `test_whop.py`) | 34 passed |
| **The full integration suite (1,038 cases)** | **1,030 passed, 0 failed, 8 opt-in skips** |
| Mutation check K1 to K19 (section 2) | All 19 caught by their declared tests. The two Kashier modules passed before and after the mutants (105 cases), and every mutated file was restored and checked by SHA-256 |
| Frontend unit suite (Vitest) | 878 passed in 45 files |
| `typecheck`, `lint`, `build`, `build:check`, `api:check` | All passed. The client types match `contracts/openapi.json`, and the backend's snapshot case (`test_contract.py`) is part of the unit suite |
| Journey 10 (accessibility) | Chromium: 22 passed. Firefox: 22 passed, in three runs (English, Arabic, phone), because one run of the whole file comes close to the runner's time limit |
| Journey 19 (integrations, with the Kashier card) | Chromium and Firefox: passed |
| Journey 28 (stores) | Chromium and Firefox: passed |

**Before these checks.** On 2026-12-06 at 00:57 the system stopped the background integration run in batch 09, after 35 passed and none failed, because memory was critically low. A review then merged `main` at `71430a5` and corrected the verification of signed text that cannot be encoded as UTF-8: it now follows the existing invalid-body handling, which the route answers with 401, and a contract case covers it. That review's environment could not use Docker or loopback services, so it left batches 09 and 10, K13 to K19, the journeys and a clean backend unit run pending. All of them ran here, as the table shows.

**Security review for this pull request.** The routes, the service and the migration were read again: agency and client scoping and the Owner or Admin requirement on every source route, including the key replacement; the signature over `signatureKeys` under the source's live keys; the 24-hour overlap of a replaced key; the declared mode, fixed at creation, with test-mode events never reaching the gate; and the absence of any posting or evidence path, so no amount can be counted twice. No defect was found beyond the correction above.

## 4. Not covered here

- **Connect's callback was not reached by Kashier.** Kashier sends webhooks only to a public HTTPS address, and Connect's callback is not public before Spec 020. The signature is proven against the documentation's printed example and an independent signer; a real delivery is verified once the callback is reachable.
- **The amount's unit, the unsigned operation and the mode.** They are settled only by the owner's test-mode experiment ([fact sheet](fact-sheet-021-a6-3-kashier.md), section 3; [guide](../../docs/engineering/live-checks/kashier.md)). Until the owner's recorded decision and a reviewed code change, every Kashier success is held by the gate.

## 5. Still outside this unit

- **Payments received while the gate is closed may never be counted.** Diagnostic rows hold no amount and are deleted after 30 days, and Kashier's resend window is not documented. The card, the payments guide and the live-check guide say so.
- **The bounded read and the Secret Key.** The order read of the experiment's decision rule needs the Secret Key and is added only with the change that opens the gate.
- **Deliveries that post nothing are not shown** (N-2 of the [read-back evidence](evidence-021-a6-readback-reasons.md)), as for the other payment providers.
- **A refund that fails after it succeeded** (O-2 of the A6.1 review) does not arise while nothing posts; it applies to Kashier once the gate opens.
