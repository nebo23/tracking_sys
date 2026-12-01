# Spec 021-L0: evidence for the local live runner on main

Date: 2026-11-29, Africa/Cairo. Authority: D-120 (4) and the order of work, with the local-account decision renumbered D-121. Branch: `codex/spec-021l0-local-live`, from `main` at `8e77e40` (PR 26 merged). This file records what L0 changed, the commands that verified it and their results. Nothing here ran against the owner's native `tracking_sys`, and no provider was called.

## 1. What changed

| Change | Files |
|---|---|
| D-120 (the owner's instruction to complete Spec 021) recorded, with the new delivery order and the L0, H1, IG-P and B1.1 follow-up rows of the tracker | `AGENTS.md`, `docs/planning/decisions.md`, [tracker](execution-tracker.md), [implementation prompt](implementation-prompt.md) |
| `9c3187e` from `codex/local-live-accounts` cherry-picked; its D-110 renumbered D-121 in every file it brings and in the records, with numbering notes | `backend/app/callback_relay.py`, `backend/app/local_live.py`, their tests, [local live guide](../../docs/engineering/local-live.md), the connector, lifecycle, backend and repository guides, `.env.example`, [post-frontend program](post-frontend-program.md) |
| `python -m app.native_backup`: a custom-format `pg_dump` of the database of `.env` as the migrator, then a verification that `pg_restore` reads the whole archive and that its table of contents holds the definition and the data of every table, `alembic_version` included; prints no setting value, passes the password only through `PGPASSWORD`, never overwrites a backup and never changes the database | `backend/app/native_backup.py`, `backend/tests/test_native_backup.py`, `backend/tests/integration/test_native_backup_dump.py` |
| `python -m app.local_live --check`: the same checks, a description of what would start, and nothing started | `backend/app/local_live.py`, `backend/tests/test_local_live.py` |
| The run command adapted to current `main`: Shopify is noted when it is switched on without current rules, and the 017-C billing worker joins only when `TRACKING_BILLING_ENABLED` is set | same |
| Owner guide: the lifecycle role, the backup and its verification, the upgrade, the confirmation with `--check`, every later upgrade, returning to a backup, and the first run; the A1 Sync dialog replaces the API-only backfill note | [local live guide](../../docs/engineering/local-live.md), `backend/README.md` |

No API, contract, schema, migration or dependency change. No frontend file changed.

## 2. Native upgrade rehearsal

The owner's upgrade was rehearsed on the disposable database (Compose project `tracking-021-test`, PostgreSQL 18.6 on 127.0.0.1:55433, synthetic secrets) with the owner's exact steps, run as the migrator through a scratch runner:

| Step | Result |
|---|---|
| `alembic upgrade 0004_identity`, then a native-like state: two users with sessions and one delivered verification mail | 20 tables at `0004_identity` |
| `python -m app.native_backup` | Written and verified: 56,756 bytes, revision `0004_identity`, 20 tables with their definition and data |
| `alembic upgrade head` | `0035_shopify_commerce` in 2.2 s; 110 tables; both users kept; the seeded `development` plan present |
| `python -m app.native_backup` at head | Written and verified: 700,073 bytes, 110 tables |
| The run command's schema check (`check_schema`) | Passed |
| The `0004` backup restored with `pg_restore` as the superuser into a new scratch database | `0004_identity`, 2 users, 2 sessions, 1 mail; the scratch database was dropped |

The rehearsal files were deleted, and the Compose project was recreated empty before the integration suite.

## 3. Checks

| Check | Command and environment | Result |
|---|---|---|
| Backend lint and format | `ruff check .`, `ruff format --check .` in `backend` with the project venv | All checks passed; every file formatted |
| Backend unit suite | `python -m pytest -m "not integration" -q` (scratch runner without inherited `TRACKING_` variables) | 1,137 passed, 898 deselected, 43.0 s |
| Backend integration suite | `python -m pytest -m integration -q -rs` in 15 batches of at most 70 cases on the disposable database, with `TRACKING_RUN_BROWSER_TESTS=1` and the tracker's Playwright browsers linked from the `spec-005-links-tracker` worktree | 890 passed, 8 skipped, 0 failed. The skipped cases are the opt-in measurements (`TRACKING_REPORT_MEASURE` 3, `TRACKING_ATTRIBUTION_MEASURE` 3, `TRACKING_COMMERCE_MEASURE` 1, `TRACKING_REVIEW_MEASURE` 1); the tracker browser journeys ran and passed |
| New integration case `test_native_backup_dump.py` | Same runner | 1 passed: a real archive of the migrated test database is verified, and a table it does not hold is reported |
| Mutation check | Six mutations of `native_backup.py` and `local_live.py`, each restored byte for byte with its SHA-256 checked | 6 of 6 caught: no missing table reported, the password on the command line, an existing backup overwritten, the billing worker always joining, `--check` starting everything, a switched-on store not noted |
| Frontend unit suite | `npx vitest run` in `frontend` (packages linked from the `connect-main` worktree, same lockfile), Node 24.17.0 | 43 files, 766 tests passed |
| Frontend static checks and build | `npm run typecheck`, `lint`, `api:check`, `build`, `build:check` | All passed; the first page loads 847.49 kB; no secret, key, token or backend setting in the build |
| Browser journeys | None: L0 changes no frontend file and no API | Not run |

## 4. Frontend test A1-11

Claude's merge review of PR 26 saw A1-11 (focus returns to the Sync button after Escape) fail in its Linux container under Node 24.22.3 on `main`. On this workstation (Windows, Node 24.17.0) it passed in all 7 runs: alone (`-t "A1-11"`), inside the full suite, and in five consecutive runs of `tests/unit/features/connections.test.tsx`. As instructed (D-120), it is not changed, because it does not fail here. The likely cause in the container is timing: the test asserts the focus synchronously once the dialog has left the document, while React Aria may restore the focus a frame later. If it fails again in a review, the smallest fix is `await waitFor(() => expect(button).toHaveFocus())`, which still fails when the focus never returns.

## 5. The owner's state during verification

The owner's `python -m app.local_live` was running from the main checkout (on `codex/local-live-accounts`, `9c3187e`) on ports 8000, 5173 and 443 throughout. Its preflight passed when it started, so `tracking_sys` recorded that branch's head, `0034_saas_billing`, at that time; this is inferred from the running command, not read from the database. Nothing in L0 touched those processes or the database. Upgrading to `0035_shopify_commerce` follows steps 1 to 5 of section 4 of the [guide](../../docs/engineering/local-live.md) and is the owner's action.

## 6. Publication

Pushed under D-051 and opened against `main` as [PR 27](https://github.com/nebo23/tracking_sys/pull/27) at `e383031`, not merged (D-120 (e)).

## 7. Gates that stay closed

The merge of the L0 pull request (after Claude's review), the native upgrade itself (the owner runs it), customer accounts, the publishing status of `connectapp`, App Review and verification (010-D, 011-D), live Meta advertising calls, public webhooks and callbacks, and deployment (020).
