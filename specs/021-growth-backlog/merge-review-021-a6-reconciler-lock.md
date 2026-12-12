# Spec 021-A6 correction: merge review of pull request 56 (the read-back locks)

Date: 2026-12-12, Africa/Cairo.

**Authority:**
- D-131: Claude reviews and merges every Spec 021 pull request as soon as the review confirms it. The two-hourly check of 10:41 UTC on 2026-12-12 found this pull request open.
- D-145 (3) and (4): the lock that `PaymentReconciler.run` held while Stripe or Whop answered is corrected in its own pull request, and D-131 applies again to its review and merging.

**Reviewed head:** `3ba227c`, [PR 56](https://github.com/nebo23/tracking_sys/pull/56), with two commits: `d109fb2` (the correction, its regressions, the 409 code on the cards and the payments guide) and `3ba227c` (the D-145 record, the states after PR 55 and the [evidence](evidence-021-a6-reconciler-lock.md)).

**Base:** `main` at `550ec1d`, the owner's merge of PR 55. It was still the head of `main` during the review, so the checks ran on the tree that lands on `main`, apart from this record. The branch did not move during the review.

**Status:** no defect in the code. Two passages of the evidence were inaccurate, and this record's commit corrects them (section 2). PR 56 merges with this record.

## 1. Scope and method

The change was read against D-145 (3), D-135 (the confirmation of a live Whop event), D-144 (the Paymob lookup, whose two-transaction pattern it reuses) and the data boundaries of `AGENTS.md`. The files read:
- `app/services/payments.py`: `PaymentReconciler` (`_authorize`, `_stripe`, `_whop`, `_record`), `receive_whop` and `_verify_whop`, the helpers `_read_key`, `_current_source` and `_same_manager`, and `PaymobLookup`, which now uses the last two;
- `app/api/payments.py` (the read-back route and the Whop callback) and `browser_token` in `app/api/dependencies.py`;
- what the two transactions call: `TenancyService._membership`, `_manager` and `get_client`, `AuthService.authenticate`, `live_source`, `live_secrets`, `_receive` and `lock_revenue`;
- the source changes that a read-back must not overtake: `update`, `replace_stripe_keys`, `replace_whop_keys` and `_replace_keys`;
- the 17 cases of `test_payment_read_locks.py`, the Stripe and Whop cards, the two new messages in English and Arabic, the contract and the documents the branch changes.

Checked that:
- **Nothing is held while the provider answers.**
  - The first transaction does four things, then commits before the reader is built:
    - it authenticates the session, which locks the user and session rows and updates `last_seen_at`;
    - it requires the Owner or Admin role without the agency lock;
    - it requires the active client, the source, its provider and status, and the operator setting;
    - it opens the current read key and counts the rate limit.
  - The second transaction begins only after the read and the mapping.
  - Before, `_manager(agency_id, write=True)` held the agency row `FOR UPDATE`, and the request's transaction held the user and session rows, for the whole read: up to three resources, page by page, each page with a 20-second timeout.
- **The rechecks cannot be overtaken.** The second transaction authenticates the session again and takes the agency row `FOR UPDATE` through `_manager(write=True)`. Every change of a membership, a client, a source or a key takes that same lock (`update`, `replace_stripe_keys`, `replace_whop_keys`, `_replace_keys`). Under it, the transaction requires:
  - the same user and membership, still an Owner or Admin;
  - the active client and the active source, and the operator setting;
  - the same read-key row, and the same provider, business and environment.

  A change made during the read is therefore committed before these checks or waits until the recording ends. A lost permission or an archived client answers 403, a disabled source 409 `source_inactive` and a replaced key 409 `source_changed`; nothing is recorded or audited. A source's business and environment are set only when it is created, so the binding check is a safeguard.
- **Lock order.** The second transaction takes the agency row, then the client's revenue lock: the order the old code took, so no new pair of locks can deadlock.
- **The Whop confirmation (D-135).**
  - The first transaction verifies the event with the source's signing secrets. An event that needs no confirmation is recorded there, as before.
  - For a live event that would post, the first transaction only opens the read key and ends before Whop is asked (4 seconds at most).
  - The second transaction finds the source again by its public key; a source, client or agency that is no longer active answers 401, as the next delivery will. It then requires the same read-key row, and otherwise answers 503 `source_changed`, so that Whop delivers the event again.
  - `_read_key` keeps the newest key row that has not retired at the arrival time. A replacement made after the arrival adds a newer row, so it is seen although the old row's retirement falls after that time.
  - As before the correction, the callback takes no agency lock. A key replaced after the second check and before the commit does not change the outcome: the event's signature was verified, and Whop confirmed it with the key that was current at the check.
- **The browser checks.** `browser_token` keeps the cookie, the refusal of an Authorization header, the Origin and the CSRF checks of `browser_identity`. The service then authenticates in each transaction: expiry, idle time, revocation, verification and active status. `prl_03` covers the route.
- **Unchanged behaviour.** These stay as they were:
  - the mapping of every object, `_post`, deduplication and the order of refunds;
  - the reasons of the read-back (O-4, D-136);
  - one audit event `payment_source.reconciled`, now written in the second transaction and attributed to the same actor;
  - the rate limit: once per source every 10 minutes, keyed `{provider}-reconcile`, counted when the read starts.

  `PaymobLookup` runs the same statements in the same order through the shared `_same_manager` and `_current_source`.
- **Messages and contract.**
  - Each card maps `source_changed` to a new sentence. Both keys exist in English and Arabic and take no values, and the two catalogs hold the same keys.
  - Every value passed to a message in the changed screens was compared with the English and Arabic placeholders, braces matched: 72 messages, no mismatch.
  - The contract changes two descriptions only, and the generated types match it.
- **Scope.** There is no migration, table, setting, dependency or route. No case contacts Stripe or Whop: the providers in the cases are synthetic transports that hold their answer until the test releases it.

## 2. Corrections

| Document | Inaccuracy at `3ba227c` | Correction |
|---|---|---|
| [Evidence](evidence-021-a6-reconciler-lock.md), section 1 | It named `_source(write=True)` as the call that locked the agency row. `PaymentReconciler.run` called `self._manager(agency_id, write=True)`, and the reconciler had no `_source`. | Names `_manager(agency_id, write=True)` |
| The same evidence, section 2 | It said that any change made during the read discards the answer with 409 `source_changed`. The code, the payments guide and `prl_02` answer 403 for a lost permission or an archived client, 409 `source_inactive` for a disabled source and 409 `source_changed` for a replaced key. | States the three answers |
| [PR 55 evidence](evidence-021-wave-a-resumed.md), section 7 | Journeys 01 to 31 of the merged tree were "running", and "the next commit of this branch records the result". PR 56 merges before such a commit. | The two rows say that the result had not arrived when PR 56 merged and is recorded with the next change on `main` (D-145 (1)) |

These are documents only, so no regression applies. The code was not changed.

## 3. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements, which this pull request does not change;
- the pinned PostgreSQL 18.6 image as the disposable `tracking_foundation_test`, with synthetic secrets and the repository's role script;
- the frontend packages from their lockfile under Node 24.22.3.

Nothing contacted a provider, and no native database was used.

| Check | Result at `3ba227c` |
|---|---|
| Ruff check and format | Passed (484 files) |
| Backend unit suite | 1,752 passed, the contract snapshot test included |
| Backend integration suite | 1,132 passed, 13 skipped, 1 failed (O-1), in 44 minutes. The 13 are the 10 opt-in measurement cases and the 3 tracker browser cases; the 17 new cases passed |
| `test_payment_read_locks.py` against the `550ec1d` application | 14 failed and 3 passed, as the evidence states:<br>- `prl_01` and `prl_02` (12 cases): the other change answered 503 `temporarily_unavailable` while the provider was awaited;<br>- `prl_05` (2 cases): the callback accepted the confirmation read under the old state with 200.<br>`prl_03`, `prl_04` and `prl_06` hold for the old code as well. The test file was removed from the base worktree afterwards |
| Frontend unit suite | 969 of 969 passed (45 files), A1-11 included |
| Typecheck, lint, `api:check` | Passed; the contract types match `contracts/openapi.json` |
| Build and bundle check | Passed, with the existing chunk-size warning only; no secret in the build |

Not run here:
- Journey 19. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran it in both browsers ([evidence](evidence-021-a6-reconciler-lock.md), section 4).
- The tracker's package checks: the pull request does not change `packages/tracker-js`.

## 4. Observations

- **O-1, an environment-only failure.** `test_a_real_archive_of_the_migrated_database_is_verified` fails because this container's `pg_dump` is 16.15 and the server is 18.6. It passes with a PostgreSQL 18 client, as in the implementing model's run (1,133 passed, 0 failed).
- **O-2, the HighLevel callback (section 5 of the evidence).** It reads the current opportunity or appointment from HighLevel inside its request transaction (D-133 (1)). This review confirms that it holds no lock while it waits: the routing and the clock reads take none, and `lock_client` comes after the read. It keeps a database connection for the read's timeout at most. Moving that read out of the transaction is a follow-up outside D-145 (3).
- **O-3, the comment of the first transaction.** It says that the first transaction "writes nothing". `authenticate` updates the browser session's `last_seen_at`, as in the Paymob lookup, and commits it before the provider is read. No business row is written. The comment can say so when the code is next changed.
- **O-4, a discarded or failed read counts against the limit.** The limit is counted when the read starts, so after `source_changed` the person waits 10 minutes, as the new sentence on both cards says. A session signed out during the read is refused by `authenticate` in the second transaction with 401; no case covers that path, which the Paymob lookup shares.

## 5. After the merge

- There is no migration. This correction needs no native upgrade of its own; the owner's native `tracking_sys` follows the merged migrations up to `0051_manychat_referrals` (PR 55), after a verified backup.
- After the local checkout is updated to `main`, a read-back of a Stripe or Whop source no longer blocks other changes in the agency while the provider answers.
- The result of journeys 01 to 31 on PR 55's merged tree had not arrived when this pull request merged; the implementing model records it with its next change on `main` (D-145 (1)).
- Wave B continues with B2.2 Zid and its migration `0052_zid_commerce` (D-145 (2)).

These stay gated: live providers beyond D-120 (4), real payments, customer accounts, spending, new dependencies, the native `tracking_sys` migration and deployment.
