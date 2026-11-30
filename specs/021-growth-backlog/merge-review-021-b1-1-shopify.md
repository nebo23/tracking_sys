# Spec 021-B1.1: merge review of pull request 26

Date: 2026-11-29, Africa/Cairo. Reviewed head: `01eee45` on `codex/spec-021b1-shopify` ([PR 26](https://github.com/nebo23/tracking_sys/pull/26)), whose B1.1 commits start at the A1 head `81376cc`. Authority: D-119, the owner's instruction to merge PR 25 first, then review PR 26 independently, correct confirmed findings with regressions and merge PR 26 only if no blocking defect remains. PR 25 (A1) merged at `0335642` before this review, so the pull request's diff is B1.1 alone.

Status: three findings corrected at `e132774` with regressions that fail at `01eee45`, and a missing assertion added (R021B11-05); R021B11-04 and the overlap-check race are follow-ups. No blocking defect remains, so PR 26 merges under D-119. Verification results are in section 4.

## 1. Scope and method

Read the B1.1 application code against the [entry review](entry-review-021-b1-1-shopify.md), the [fact sheet](fact-sheet-021-b1-1-shopify.md), D-118 and the [evidence](evidence-021-b1-1-shopify.md): the money mapping and the store intake (`app/commerce/mapping.py`, `app/commerce/store.py`), gateway authority and the overlap confirmations (`app/services/commerce.py`, `app/services/payments.py`), the callback and webhook signatures (`app/commerce/shopify_api.py`), the store binding under its advisory lock and the connect and reconnect paths (`app/services/connectors.py`), the compliance topics (`app/commerce/privacy.py`), the erasure and its guarded function (`app/commerce/erasure.py`, migration `0035_shopify_commerce`), and the interface changes. Each candidate defect was traced through its callers before it was recorded.

Checks were run independently in a cloud container, not on the owner's workstation: Python 3.12 with the hashed `backend/requirements.txt` and `requirements-dev.txt`, the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test` on `127.0.0.1:55433` with synthetic secrets, and the frontend packages from `package-lock.json`. Nothing contacted Shopify or Paymob, and no native `tracking_sys` database was used.

## 2. Findings

| ID | Priority | Finding at `01eee45` | Outcome |
|---|---|---|---|
| R021B11-01 | P1 | A refund whose parent is an authorization, or a failed or unsupported transaction, stays `parent_unresolved` for good, yet the held-fact release selected every `parent_unresolved` fact of a decided gateway, oldest first, at most 500 per page. Once 500 such refunds were older than a held sale, every page re-decided the same refunds and the sale never posted unless its order was read again. Whether Shopify names the authorization or the capture as a refund's parent is still open for the owner smoke check, so the trigger is plausible. | Corrected: a waiting refund is selected again only while its parent is not stored or can still post. Regression `test_refunds_that_can_never_resolve_do_not_block_held_payments` (batch of 5, six permanent refunds) fails at `01eee45` and passes after. |
| R021B11-02 | P1 | A gateway first left to another source (`other_source`) can still be given to the store, because only a store posting locks the choice, but its `covered_elsewhere` facts were never decided again and the queued read is incremental. The payments it had covered stayed uncounted. | Corrected: facts another source covered are released for a gateway the store now records, sales before their refunds, and the first posting locks the choice. Regression `test_a_covered_gateway_given_to_the_store_posts_its_earlier_payments` fails at `01eee45` and passes after. |
| R021B11-03 | P1 | The reverse-order confirmation of D-118 A1 covered adding and reactivating a payment source, but not declaring another live integration on an active source, which is how the store's Paymob checkout would start posting through Paymob as well. | Corrected: an update that adds a live integration to an active source needs the confirmation and is audited; renaming and repeating the same integrations do not. Regression `test_new_live_integrations_need_the_overlap_confirmation` fails at `01eee45` and passes after. |
| R021B11-04 | P3 | A store connected before Shopify approves `read_all_orders` stays limited to 60 days: a reconnect is offered only in `reconnect_required`, so the only remedy is a disconnect, which erases the store (SH-7). | Follow-up: re-authorizing an active limited store with the same store, keeping its data, needs its own contract decision before the approval flag is set in production. |
| R021B11-05 | P3 | The store erasure revokes the client's retained exports, but no test asserted it. | Corrected: the disconnect erasure test now creates a ready revenue export of the client without a connection and asserts its revocation (`disconnection`). |

Observation, not corrected: the forward and reverse overlap checks run in separate transactions without a common lock, so two administrators acting at the same moment (one adding a payment source, the other giving a gateway to the store) could both pass without a confirmation. The window is small; serializing both checks on the client revenue lock is a follow-up.

No other defect was confirmed in the reviewed scope: the callback and webhook HMAC checks compare in constant time over the documented inputs, the store binding is checked under a per-store advisory lock before any code exchange, reconnects keep the connection's own store, compliance topics stay inside the store's own connections and the guarded erasure function refuses anything but a disconnecting commerce connection. This is not a system-wide security audit or proof of live Shopify behavior.

## 3. Corrections

| File | Change |
|---|---|
| `backend/app/commerce/store.py` | The release before each page selects the facts that a choice can still change: held facts of a decided gateway, facts another source covered for a gateway the store now records (R021B11-02), and refunds that wait for a parent that is not stored yet or can still post (`RESOLVING`: posted, declared, the outcomes a refund follows, or pending), never a refund whose parent can no longer post (R021B11-01). The module docstring states the rule. |
| `backend/app/services/payments.py` | An update that adds a live integration to an active source asks for the A1 confirmation and audits it (R021B11-03); renaming, repeating the same integrations and disabling do not. |
| `backend/app/services/commerce.py` | The docstring names the new reverse-order case. |
| `backend/tests/integration/test_commerce_shopify.py` | `test_refunds_that_can_never_resolve_do_not_block_held_payments`, `test_a_covered_gateway_given_to_the_store_posts_its_earlier_payments`, `test_new_live_integrations_need_the_overlap_confirmation`, and the retained-export assertion in `test_disconnect_erases_the_store_and_rebuilds_the_ledger` (R021B11-05). |

No migration, contract, dependency or interface change.

## 4. Independent verification

| Check | Result |
|---|---|
| Backend lint and format at `e132774` | `ruff check` passed; `ruff format --check`: 378 files formatted |
| Backend unit suite at `01eee45` and at `e132774` | 1,074 passed each |
| Backend integration suite at `01eee45` | 884 passed, 11 skipped, 0 failed in 22 min 36 s. The skipped cases are the 8 opt-in measurements and the 3 tracker browser journeys, which need `TRACKING_RUN_BROWSER_TESTS` and were not enabled here; the agent's evidence records them passing. |
| The new regressions against the `01eee45` application | 3 failed (R021B11-01 to R021B11-03); the extended disconnect test passed, as expected for a coverage addition |
| Mutation of the export revocation | Replacing the `revoke_exports` call in `app/commerce/erasure.py` fails the disconnect erasure test; the file was restored and its hash checked |
| Shopify and Paymob integration files at `e132774` | 42 passed (20 and 22) |
| Backend integration suite at `e132774` | 887 passed, 11 skipped, 0 failed in 22 min 13 s: the 884 of `01eee45` and the three new regressions; the same 11 cases skipped |
| Frontend at `01eee45` (the corrections change no frontend file) | `npm ci` from the lockfile. Unit tests under the project's Node requirement (`>=24.15.0`; 24.22.3 here): 765 of 766 passed. The failing case, A1-11 (focus returns to the Sync button after Escape), fails in the same way on merged `main` `0335642` in this container, with and without a parallel load, so it is not a B1.1 change; it passed on the agent's workstation and is recorded as an A1 follow-up. Typecheck, lint, `api:check`, build and the bundle check passed. Under the container's default Node 22 four 018 brand tests also fail (`object.stream is not a function`) on both heads; they pass under Node 24. The Playwright journeys were not re-run independently. |

## 5. Remaining before real stores

Also open: A1-11 above (an A1 test that fails in this container on `main` as well). Unchanged by this review: Q-015 (cash on delivery), Q-012 (retention of store-derived data), the scale follow-ups of the evidence (a per-run turn in the connector runtime and a bulk 007-B projection), the owner smoke check on a development store, HE-01 to HE-08 before B1.2, B3 and B4, R021B11-04 and the overlap-check race above, and every gate of the [evidence](evidence-021-b1-1-shopify.md#10-gates-that-stay-closed).
