# Spec 021-A6.1 and A6.2 correction: evidence for the read-back locks

Date: 2026-12-12, Africa/Cairo.

**Authority:** D-145 (3), the owner's instruction to correct the lock that `PaymentReconciler.run` held for Stripe and Whop in its own pull request. The [evidence of PR 55](evidence-021-wave-a-resumed.md) reported the pattern without changing it.

**Branch:** `codex/spec-021a6-reconciler-lock` from `main` at `550ec1d`. [PR 56](https://github.com/nebo23/tracking_sys/pull/56).

| Commit | Content |
|---|---|
| `d109fb2` | The correction, its regressions, the 409 code in the contract and on the cards, and the payments guide |
| The commits after it | The D-145 record, the corrected states of the tracker and the closing summary, and this evidence |

## 1. The defect

`PaymentReconciler.run` locked the agency row (`self._manager(agency_id, write=True)` takes it `FOR UPDATE`) and then read the provider page by page in the same transaction. Its comment said that the reads happened before any lock. A read of 30 days can take many pages, each with a 20-second timeout. Until it ended, every other change in the agency waited for the lock and, after the lock timeout, failed with 503 `temporarily_unavailable`.

The same pattern existed in the confirmation that Connect asks of Whop's production API before a live event posts (D-135): the callback held its transaction while Whop answered.

| Path | What it read | Held while it waited |
|---|---|---|
| `POST .../payment-sources/{source_id}/reconcile` for Stripe | Charges, then refunds and disputes, page by page | The agency row and the request's transaction |
| The same route for Whop | Payments, page by page | The agency row and the request's transaction |
| `POST /payments/whop/callback/{public_key}`, live events | One payment | The request's transaction |
| `POST /payments/stripe/callback/{public_key}` | Nothing: the signed event carries its facts | Not affected |
| Kashier and Paymob callbacks | Nothing | Not affected |
| The Paymob lookup | One transaction | Corrected before, in PR 55 (D-144) |

## 2. The correction

Both paths use two transactions with no transaction between them:
1. **Before the read.** Check the session, the role, the client, the source, its status and the operator's setting; open the current read key; record what was checked (the source, its key version and its environment); end the transaction.
2. **The read.** No connection, transaction or lock is held.
3. **After the read.** Take the locks in their usual order and check everything again: the session, the role, the client, the source, its status, its key version, its account binding and the setting. When nothing changed, the answer is stored exactly as before. When something changed, it is discarded and nothing is written: no evidence, no revenue, no delivery count and no audit. A lost permission or an archived client answers 403, a disabled source 409 `source_inactive` and a replaced read key 409 `source_changed`.

A discarded confirmation of a Whop event answers 503 `source_changed`, so Whop delivers the event again and it is judged under the source's new state. When the source was turned off meanwhile, the answer is the 401 that every event of a disabled source gets.

Deduplication, the order of refunds, the reasons of the read-back and the audit event `payment_source.reconciled` are unchanged. There is no migration, table, setting, dependency or route; the contract gains one code in the description of the 409 answer.

## 3. Regressions

`backend/tests/integration/test_payment_read_locks.py` holds the provider's answer open in a second thread while another session of the same agency makes a real change over HTTP.

| Case | What it proves |
|---|---|
| `prl_01` (Stripe and Whop; another person and a second session of the same person) | An unrelated change in the agency finishes while the provider is awaited, and the read-back then stores its answer |
| `prl_02` (Stripe and Whop; every change of the source, its key, the role and the client) | An answer read under the old state is discarded: no evidence, no count, no audit. A later read-back stores it once |
| `prl_03` | The route keeps the browser checks (cookie, CSRF, Origin) and calls no provider when they fail |
| `prl_04` | A signed callback that arrives during the read counts the payment once |
| `prl_05` (key replaced, source turned off) | A Whop confirmation read under the old state posts nothing and answers 503, or 401 for a source that was turned off; the event delivered again posts once |
| `prl_06` | An unrelated change finishes while Whop confirms an event |

**Against the old code.** The module ran on an extracted copy of `550ec1d` with only the new test file copied in: 14 failed and 3 passed. `prl_01` and `prl_02` failed because the other change answered 503 `temporarily_unavailable` while the provider was awaited, and `prl_05` because the confirmation read under the old state was accepted.

## 4. Checks

Disposable PostgreSQL 18 (Compose project `tracking-b-test`, 127.0.0.1:55433), 2026-12-12, on the tree of `d109fb2`:

| Check | Result |
|---|---|
| `test_payment_read_locks.py` | 17 passed |
| Full integration suite, 18 batches | 1,133 passed, 13 skipped, 0 failed |
| Backend unit suite, including the OpenAPI snapshot | 1,752 passed |
| `ruff check`, `ruff format --check` | Passed |
| Frontend unit, `typecheck`, `lint`, `api:check`, `build`, `build:check` | 969 passed; passed; passed; match; passed; no secret found |
| Journey 19 (Integrations) | Passed in Chromium and in Firefox |

**Skipped:** 13 cases of the full run.
- 10 record measurements and run only when their flag is set: `test_attribution_report_bounds.py` (3), `test_attribution_store.py` (3), `test_commerce_scale.py`, `test_crm_refusals.py`, `test_payment_delivery_counts.py` and `test_review_006_007.py` (1 each).
- 3 are the tracker's browser cases of `test_tracker_journey.py`. This worktree had no browsers for the tracker package during the run. They then ran on the same tree with browsers: 3 passed.

**Not run:** the other browser journeys on this branch, because it changes one sentence on two cards that only journey 19 opens; section 7 of the [PR 55 evidence](evidence-021-wave-a-resumed.md) records the complete journeys of the base tree. The repository has no CI workflow, so no check ran on GitHub. No provider was called: the Stripe and Whop answers are synthetic.

## 5. Observation, not changed

The HighLevel callback reads the current opportunity or appointment from HighLevel (D-133 (1)) while its request transaction is open. It holds no agency lock, so it delays no other change, but it keeps a database connection for as long as HighLevel takes, at most its request timeout. It is outside D-145 (3) and is reported here.
