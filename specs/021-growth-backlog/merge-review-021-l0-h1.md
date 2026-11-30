# Spec 021-L0 and 021-H1: merge review of pull requests 27 and 28

Date: 2026-11-30, Africa/Cairo. Authority: D-123, the owner's instruction to review PR 27 and PR 28 and merge them if the review confirmed them. Reviewed heads: `b48f2bb` ([PR 27](https://github.com/nebo23/tracking_sys/pull/27), L0, on `main` at `8e77e40`) and `b6a2757` ([PR 28](https://github.com/nebo23/tracking_sys/pull/28), H1, stacked on L0).

Status: no defect found in either unit. PR 27 merged at `2520589`; PR 28 merges with this record. Four documentation and test observations are recorded in section 3.

## 1. Scope and method

**L0.** Read `app/callback_relay.py`, `app/local_live.py`, `app/native_backup.py`, their tests and the [owner guide](../../docs/engineering/local-live.md) against D-120 (4) and D-121. Checked that the relay binds only the loopback addresses, answers one path with a 307 and the unchanged query, logs nothing and sends `Cache-Control: no-store` and `Referrer-Policy: no-referrer`; that the backup passes the password only through `PGPASSWORD`, never overwrites a file, writes under the ignored `local-data/` and refuses to report success unless the archive's table of contents holds the definition and the data of every table; and that the runner checks the settings, the migration head, the providers and the ports before it starts anything, runs the API without access logs and keeps the stand-in providers out of the interface.

**H1.** Read `app/connectors/manifest.py`, the catalog read and the connect validation in `app/services/connectors.py` and `app/api/connectors.py`, the catalog-driven connect dialog and `providers.ts`, and the conformance kit, against the approved [hybrid connect engine](hybrid-connect-engine.md) (HE-01 to HE-05, D-120). Checked that the catalog route resolves the caller's client scope first and returns no secret or setting value; that `require_capacity` only reads and raises nothing but the plan limit; that a provider absent from the registry stays refused (`provider_unavailable`) although the connect input is no longer a closed literal; and that the dialog lists connectable providers first, explains every unavailable one and shows stand-ins only in builds that allow them.

The owner's own run on 2026-11-30 is independent evidence for L0: `app.native_backup` verified a backup of `tracking_sys` at `0034_saas_billing` (107 tables), `alembic upgrade head` reached `0035_shopify_commerce` and `app.local_live --check` passed.

## 2. Independent verification

Run in a cloud container with Python 3.12 and the hashed requirements, the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test` with synthetic secrets, and the frontend packages from the lockfile under Node 24.22.3. Nothing contacted a provider, and no native database was used.

| Check | L0 at `b48f2bb` | H1 at `b6a2757` |
|---|---|---|
| Ruff check and format | Passed (385 files) | Passed (390 files) |
| Backend unit suite | 1,137 passed | 1,170 passed |
| Backend integration suite | 884 passed, 11 skipped, 4 failed (section 3) | 891 passed, 11 skipped, 2 failed: O-1 and `bl06` (O-2) |
| Frontend unit suite | Not changed by L0 | 773 of 774 passed; A1-11 fails here as on `main` (section 3) |
| Typecheck, lint, `api:check`, build, bundle check | Not changed by L0 | Passed |

## 3. Observations

| ID | Observation | Disposition |
|---|---|---|
| O-1 | `test_a_real_archive_of_the_migrated_database_is_verified` (L0) failed here because the container's `pg_dump` is version 16 and the server 18.6. The owner's backup of `tracking_sys` with PostgreSQL 18 verified, and the L0 evidence records the test passing on the workstation. | Environment; no change. |
| O-2 | Three existing integration tests failed once while the container also ran the frontend suite, and each passed three times alone: `test_bl06_webhook_signature_bound_and_rate` refuses a timestamp 301 seconds ahead with a one-second margin over the 300-second window; `test_rv06_erasure_waits_for_reservation` waits for a condition with a fixed time limit; `test_v01_foreign_scopes_reveal_nothing` asserts that the text `777` is absent from a response that also carries random identifiers. None is touched by L0 or H1. `bl06` also failed in the H1 run without a parallel load, yet passed in its file alone and after the 307 cases that precede it, so it is intermittent rather than order-dependent; the H1 evidence records the same intermittent failure on the workstation. | Follow-up, `bl06` first: widen the margin, make the wait load-independent, and compare parsed values instead of substrings. |
| O-3 | Frontend test A1-11 (focus returns to the Sync button after Escape) fails in this container on `main` and on both heads, idle or loaded; it passes on the owner's workstation (seven runs, L0 evidence). | Follow-up recorded under D-120; no product change. |
| O-4 | The hybrid proposal's header recorded the D-120 approval, but its HE-07 row still recommended deferring the public-profile lane. | Corrected with this record: the row states the amendment. |

The catalog does not reflect a billing hold (017-C): a provider can read as available while the connect itself is refused with the hold's message. This is consistent with the approved section 6.3 and recorded for a later catalog revision.

## 4. Remaining

IG-P and Wave A continue under D-120 and D-122. Native upgrades stay limited to migrations merged on `main`. Customer accounts, App Review and verification, public callbacks and webhooks (020) and deployment remain gated.
