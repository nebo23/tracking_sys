# Spec 019-A: merge review of pull request 43 (the two-agency acceptance journey)

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- D-136 approved slice 019-A and kept its pull request open for review: D-131 does not merge it.
- D-138 records the owner's instruction of 2026-12-06 to merge the completed pull requests, this one included.

**Reviewed head:** `f496147`, [PR 43](https://github.com/nebo23/tracking_sys/pull/43).

**Base and tree:**
- The base is `main` at `71430a5`.
- Claude merged this head locally with PR 46 and PR 47, in that order and without conflict, into one review tree (`0770ef8`, not pushed). Every check below ran on that tree. The [merge review of PR 46 and PR 47](../021-growth-backlog/merge-review-021-a6-3-wave-a-completion.md) records the shared checks.

**Status:** no blocking defect. PR 43 merged at `bb3af87` under D-138.

## 1. Scope

The pull request changes tests and documents only. Its nine files are:
- the backend integration module `backend/tests/integration/test_acceptance_journey.py`, with one case;
- journey 30, `frontend/tests/browser/30-acceptance.spec.ts`;
- the [approval request](approval-request-019a.md) and the [evidence](evidence-019a.md);
- the status lines of the [specification](spec.md) and the [tasks](tasks.md);
- the D-136 record in `AGENTS.md` and `docs/planning/decisions.md`. `main` already held that record through PR 44, and the identical line merged without conflict;
- the tracker rows.

It changes no application code, API, contract, schema, migration, interface or dependency.

**The module.** It runs the chain for two agencies with different amounts, delivering each payment and refund twice.
- It uses the synthetic Stripe-shaped events of the existing test helper (`stripe_api`) and the synthetic Instagram provider.
- It touches only the disposable database.
- Its only addresses are `example.test` hosts. Journey 30 uses an `example` host.

This review checked the module and the journey for scope and isolation. It did not repeat the evidence's sensitivity check (section 2).

## 2. Verification

| Check | Result |
|---|---|
| `test_acceptance_journey.py`, within the full backend integration suite on the review tree | Passed (1 case). The full suite gave 1,030 passed and 11 skipped. Its one other case failed only because of this container's `pg_dump`, and passed when run again with a matching client (O-2 of the shared review) |
| Journey 30 | Chromium: passed, in the container's preinstalled Chromium, through a temporary configuration that was not committed. Firefox is not installed here; the [evidence](evidence-019a.md) records Firefox passed at `2c0eb98` |
| The nine mutants of the evidence | Not rerun. The [evidence](evidence-019a.md) records all nine caught |

The other checks of the review tree (Ruff, the unit suites, the frontend checks and the build) are listed in the [merge review of PR 46 and PR 47](../021-growth-backlog/merge-review-021-a6-3-wave-a-completion.md), section 2.

## 3. After the merge

- There is no migration, so the owner's native `tracking_sys` needs nothing for this slice.
- The rest of Spec 019 remains a draft without an approved scope (D-136). Spec 020 and deployment keep their gates.
