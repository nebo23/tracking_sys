# Spec 021 Wave A completion: evidence (D-137)

This branch is `codex/spec-021a-wave-a-completion`, started from `a886580`, the head of `codex/spec-021a63-kashier` (PR 46). The [completion request](wave-a-completion.md) states its scope and the decisions it asks for.

Everything ran on this workstation on 2026-12-06. Integration cases ran on the disposable PostgreSQL 18.6 of the Compose project `tracking-kashier-test` (127.0.0.1:55433), one batch at a time, because the workstation has 16 GB of memory. The measurement of section 3 ran as a background batch while no other batch ran.

## 1. Changes

- **Tests.** Commit `772b5c5`:
  - `test_a61_14` in `test_stripe.py`;
  - `test_a62_21` in `test_whop.py`;
  - the Typeform source of `offboarding_support.populate_direct`;
  - the corrected expectation of `test_ov07`.
- **Documents.**
  - the [completion request](wave-a-completion.md);
  - this evidence;
  - sections 7 and 11 of the [Wave A preparation](wave-a-preparation.md);
  - the [tracker](execution-tracker.md).
- **No application change.** `git diff --stat a886580 HEAD -- backend/app backend/migrations frontend contracts packages` is empty.

## 2. Checks

| Check | Result |
|---|---|
| `ruff check` and `ruff format --check` of the backend | Passed (453 files) |
| The two new refund cases alone | 2 passed |
| `tests/integration/test_stripe.py` and `tests/integration/test_whop.py` | 35 passed |
| `tests/integration/test_agency_offboarding.py` and `tests/integration/test_agency_offboarding_journey.py`, first run | 1 failed, 15 passed |
| The same two modules after the correction | 16 passed |
| `tests/integration/test_agency_export.py`, `tests/integration/test_billing_owner.py` and `tests/integration/test_public_profiles.py`, the other modules that import `offboarding_support` | 37 passed |

**The first offboarding run.** `test_ov07` failed with `{'sources_disabled': 3} != {'sources_disabled': 4}`. The first version of the change expected the Typeform source to be counted by the offboarding's generic source step. The connection's disconnect (`start_disconnect`) runs first and disables it, so that step counts three sources, as before. The expectation went back to 3, and the test now asserts the Typeform source's status (`disabled`) directly.

**Not run, and why.**
- Every module that imports the changed fixture ran: the two offboarding modules and the three listed above.
- The full backend unit and integration suites, the frontend checks and the browser journeys were not run on this branch. No application code, contract or interface changed.
- PR 46's results at `5bb62de` stand for the code this branch carries:
  - the unit suite;
  - the full integration suite (1,030 passed, 0 failed, 8 opt-in skips);
  - the frontend checks;
  - journeys 10, 19 and 28 in Chromium and Firefox.
- No mutation check ran. The branch adds two characterization tests and a fixture row, and fixes nothing.

## 3. The quiet-sources measurement (O-4 of the A7 review)

**How it was measured.**
- A scratch test outside the repository was copied into `backend/tests/integration` only while it ran, then removed (D-010).
- It used the integration world on the disposable database:
  - one client of agency A;
  - 20 webhook ingestion sources created before the period, of which 15 receive events;
  - 1,000 collection subjects;
  - `lead_signal` events spread over the 31 days from 2026-11-01 UTC.
- The rows were seeded with every constraint and trigger in force. The seeding transactions lifted only the statement timeout; the migration role is not a superuser, so triggers were not skipped.
- It timed the application's own `_quiet_sources` (five runs, through the runtime engine, as in a report) at 100,000 events, and again after adding 900,000.
- It then created the candidate index in that database only, timed both reads, and dropped the index.
- It deleted the seeded rows before the fixture's teardown.

| Measure | 100,000 events | 1,000,000 events |
|---|---|---|
| Statement timeout of the runtime role's sessions | 3 s | 3 s |
| Seconds to seed | 8.2 | 62.9 (the further 900,000) |
| `_quiet_sources`, median of 5 runs | 0.022 s | 0.126 s |
| `_quiet_sources`, slowest run | 0.029 s | 2.348 s (the first run) |
| Quiet sources found (5 expected) | 5 | 5 |
| `EXPLAIN ANALYZE` of the same events query, every plan node read | 17.3 ms; no index used | 125.3 ms; no index used |

With the candidate index `(client_id, source_id, first_received_at)` at 1,000,000 events:

| Measure | Result |
|---|---|
| Index build | 1.1 s |
| The current query, median and slowest of 5 runs | 0.108 s and 0.112 s; `EXPLAIN ANALYZE` 140.3 ms, index not used |
| A per-source `EXISTS` probe of the 20 sources, median of 5 runs | 0.002 s |
| Sources with events, and quiet sources found | 15 and 5 |

**Limits of the measurement.**
- The table held only this client's events, so the planner read the table instead of the client's index. With many clients, the read goes through `ix_collected_events_client_received`, and its cost still grows with the client's events in the period.
- It is one run on a workstation, in a Docker virtual machine. The workstation had about 0.5 GB of free memory during the run, and the database container used about 0.9 GB.
- The slow first run at 1,000,000 events is not explained. A cold cache is the likely cause, but that was not verified.

## 4. Sources read on 2026-12-06

- **ManyChat.**
  - `https://api.manychat.com/swagger` rendered in headless Chromium with a new, empty profile.
  - `https://api.manychat.com/swagger/compileJson?type=Page_API` was read once (OpenAPI 3.0.0, version `beta`).
  - `https://help.manychat.com/hc/en-us/articles/14281285374364-Dev-Tools-External-request` answered with a Cloudflare verification page and was not pursued.
- **Paymob.** `https://developers.paymob.com/` answered `403 Forbidden` to headless Chromium and was not retried.
- **A web search** (one per provider, standard mode) named the official pages listed in [preparation](wave-a-preparation.md) sections 7 and 11. Their text was not read, and no fact is taken from the search's summaries.

## 5. Not done

- **A5 and A6.4.** Neither is built. The documentation does not settle either contract, and WA-6 and WA-10 stay deferred (D-122). A6.4's case for a callback and a read of the same transaction is written into its contract (section 11) but not as a test, because no reader exists.
- **The ClickFunnels setup card** (O-1 of the A3.3 review). It is left for the next unit that changes the Forms tab, as that review says.
- **Every item of section 4 of the completion request** waits for the owner.
