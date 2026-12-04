# Spec 021-T.F: evidence for the intermittent tests

Date: 2026-12-04, Africa/Cairo.

**Authority:**
- D-125: fix the intermittent tests of the L0 and H1 merge review (O-2), `bl06` first, then `rv06` and `v01`. Test-only changes; no decision request.
- D-123 records the frontend focus test A1-11 as a follow-up of the same kind.
- The owner's instruction of 2026-12-04: close the known test issues, keep what each test proves, prove synchronization before relying on a longer wait, and tell an application defect from a test defect and from a missing prerequisite.

**Branch:** `codex/spec-021tf-intermittent-tests`, from `main` at `e60f5fa` (PR 38 merged).

**Scope:** four test files. No application code, contract, schema, migration or dependency changes.

## 1. What changed and why

| Test | Cause of the intermittent failure | Change | What the test still proves |
|---|---|---|---|
| `test_bl06_webhook_signature_bound_and_rate` (`test_billing_webhook.py`) | The test read the clock once and later sent a delivery signed `now + 301`, one second outside the 300-second window. The route read the clock again when the delivery arrived, so in a slow run more than a second had passed and the delivery was accepted (200 instead of 401). The rate part also assumed every delivery fell in the same one-minute bucket. | The route's clock (`app.api.billing.now_utc`) and the rate bucket's clock (`app.services.auth.now_utc`) are frozen at one instant, and every signed delivery names its timestamp. | The same edges as before: `now - 301` and `now + 301` are refused, `now - 299` is accepted. The exact window is also covered by the unit case `test_bl06_signature_rules` (300 accepted, 301 refused). The rate limit still applies before the signature check. |
| `test_rv06_erasure_waits_for_reservation` and `test_rv06_erasure_waits_for_store_and_revokes` (`test_report_revocation.py`) | Both waited at most 1.5 seconds for any lock wait of a given type in `pg_locks`. A slow erasure request reached the lock later, so the wait timed out. The predicate also matched any waiter, not only the erasure behind this holder. If the store case failed, it did not join its erasure thread, which then ran into the fixture's cleanup and hung the run. | `blocked_by` checks that a waiter is queued behind the holder's own backend: `pg_blocking_pids(pid)` contains the holder's `pg_backend_pid()`. `waits_behind` polls until that is true or the erasure thread ends. Its 120-second bound only stops a broken run from hanging. The store case joins its thread in `finally`. | The erasure waits for the reservation's export lock (advisory) and for the store's open transaction (`transactionid`). While it waits, the export is still ready. After the release, it revokes the export. The original `thread.is_alive()` assertions are kept. |
| `test_v01_foreign_scopes_reveal_nothing` (`test_reports.py`) | It asserted that the text `777` and `555` never appeared in the answer. The answer also holds random UUIDs and digests, which sometimes contain those digits. | The answer is parsed. The views rows must be exactly `[10, 12]`, then missing days. The current views total must be 22. No number anywhere in the answer may equal a foreign value (777, 888, 555, 666) or a foreign sum (1665, 1221). | No foreign client's or agency's value reaches the answer. The check is stricter than before: it also checks the client's own rows and total, and the other foreign values. |
| A1-11 in `frontend/tests/unit/features/connections.test.tsx` | React Aria 3.53.1 (`FocusScope`, `useRestoreFocus`) gives focus back in a `requestAnimationFrame` callback after the dialog unmounts. The test checked focus at the moment the dialog left the DOM, racing that frame. | The focus check waits for the frame: `await waitFor(() => expect(button).toHaveFocus())`. | Focus still has to return to the Sync button. A probe that stops the animation frame fails at this exact line (section 2). |

Test defects, not application defects: in each case the application behaved as specified, and the test's timing or text matching was wrong.

**The owner's uncommitted edits.** The root checkout held edits to the same three backend files. They were inspected and left untouched there.
- `v01` (parsed values instead of text): reused and extended, as above.
- `bl06` (`now + 600` and a fresh `time.time() - 240`): this would have moved the refused edge from 301 to 600 seconds. Freezing the clocks keeps the original 301 and 299 edges deterministic instead.
- `rv06` (the default wait raised from 1.5 to 30 seconds): replaced. As asked, the test now confirms the actual lock wait behind the holder before it relies on any longer bound.

## 2. Proof that the old tests fail and the new ones pass under the same condition

Each probe module was a copy of the test module, the `main` version or this branch's version, plus one injected condition. Each probe ran in its own pytest process on the disposable PostgreSQL `tracking-021-test` (127.0.0.1:55433, image `postgres:18.6-bookworm`). The probes were removed afterwards and are not committed.

| Probe | Condition injected | `main` version | This branch |
|---|---|---|---|
| `bl06` | A 1.5-second pause after the test reads the clock (a slow run) | Failed: `assert 200 == 401`, the `now + 301` delivery was accepted | Passed |
| `rv06` reservation | A 2-second pause before the erasure takes the export lock (a slow request) | Failed: `wait_for(...)` returned False | Passed |
| `rv06` store | The same pause | Failed: `wait_for(...)` returned False | Passed |
| `v01` | The client's own connection gets the identifier `00000000-0000-4000-8000-000000000777`, as a random UUID sometimes does | Failed: `assert ('777' not in '{"contract_...')` | Passed |
| A1-11 | None (run alone, as in the review container) | Failed 4 of 5 runs | Passed 10 of 10 runs |
| A1-11, inverse | `requestAnimationFrame` stubbed so that focus never returns | Not applicable | Failed at `await waitFor(() => expect(button).toHaveFocus())`, as it must |

## 3. Repeated runs and module runs

| Check | Result |
|---|---|
| `test_billing_webhook.py`, `test_report_revocation.py` and `test_reports.py` in full | 48 passed in 113 s |
| The four changed backend tests, 10 consecutive runs, each in its own process | 10 of 10 runs: 4 passed |
| Backend `ruff check` and `ruff format --check` on the three files | Passed |
| A1-11 alone after the change | 10 of 10 passed |
| `connections.test.tsx` in full | 102 passed |
| Frontend `typecheck`, `lint` of the changed file and the full unit suite (Node 24.17.0) | Passed; 858 of 858 unit cases |

The full backend integration suite was not rerun. No application code changed, and the three changed modules ran in full.

## 4. The `pg_dump` case: a missing prerequisite

`test_a_real_archive_of_the_migrated_database_is_verified` (L0) fails in the review container because that container's `pg_dump` is 16.15 and the server is 18.6. `pg_dump` refuses to dump a server of a newer major version.

On this workstation it passed: `pg_dump` 18.4 (`C:\Program Files\PostgreSQL\18\bin`) against the disposable server 18.6.

This is a missing prerequisite in that environment, not an application defect. When `pg_dump` fails, `app.native_backup` stops with `pg_dump failed:` and the tool's last error line, so an owner with an older `pg_dump` sees the reason. The test was left unchanged: an environment without a PostgreSQL 18 client should install one rather than skip the check. The test still skips when no `pg_dump` is installed at all.

## 5. Observations, not changed

The same fixed-bound lock waits exist in three other modules. None of them has been reported as intermittent:
- `_wait_for_lock_wait` (2.5 s) in `test_agency_offboarding_journey.py`;
- `wait_for_blocked_lock` (5 s) in `test_collection.py`;
- `wait_for_lock_wait` (10 s) in `test_links.py`.

If one of them flakes, apply the same holder-bound predicate.
