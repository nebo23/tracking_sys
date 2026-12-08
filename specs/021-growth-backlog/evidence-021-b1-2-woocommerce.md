# 021-B1.2 WooCommerce: execution evidence

Date: 2026-12-08, Africa/Cairo.

**Authority:**
- D-127: GP-04, WB-1 as amended (keys from `/wc-auth/v1/authorize` with the `read` scope, hourly reads as the baseline, an optional order webhook with a Connect-issued secret, and a connect flow that completes without it), WB-2 (the store address rules) and WB-10 (retention).
- D-141 (2) starts Wave B with B1.2. D-141 (3) answers WC-1 of the [fact sheet](fact-sheet-021-b1-2-woocommerce.md): a cash-on-delivery order posts nothing until it is `completed` with `date_paid_gmt`, then posts once as verified.
- D-120 and D-131 for the workflow: one unit per pull request, opened against `main` and never merged by the implementing model.

Every run used the synthetic WooCommerce store, synthetic transports, loopback TLS servers with a test certificate authority, and disposable PostgreSQL. Nothing contacted a WooCommerce store, and the owner's native `tracking_sys`, `.env`, `local-data` and local run were not used. Only results actually observed are listed.

## 1. Base and commits

**Branch:** `codex/spec-021b12-woocommerce`. It started from `main` at `27d5838` with the Wave A closure (PR 52) merged in, and took `main` at `4da7f05` (PR 52 merged) in `c841c5d`; that merge brought documents only. Migration `0049_woocommerce_commerce`. Its pull request is [PR 53](https://github.com/nebo23/tracking_sys/pull/53).

| Commit | Content |
|---|---|
| `25de540`, `8c20683` | The fact sheet and contract, before any code (no code) |
| `2928263` | D-141 (3) recorded as the answer to WC-1, the base moved to `27d5838`, `0049` allocated, the provider facts read again on 2026-12-08 |
| `516a805` | The commerce boundary made provider-neutral (`app.commerce.profiles`). The Shopify unit (44) and integration (20) cases passed unchanged |
| `cc9d1aa` | Migration `0049`, the key route and held key, the webhook route and secret, the shared reader, the live adapter with its `StoreClient`, the synthetic twin, deletion marks, provider rules and settings |
| `69d186e` | The unit cases of the fact sheet's section 7, the disposable PostgreSQL cases and the shared address vectors, with three corrections that the new tests found (section 6) |
| `c7b7f5f` | The interface: the connect dialog, the store card's webhook steps, cash on delivery and deletion lines, the disconnect text, the audit names, regenerated client types |
| `31c04f8` | Journey 28's WooCommerce case, the connector and commerce guides, the contracts README, `.env.example`, the [live-check guide](../../docs/engineering/live-checks/woocommerce.md) and fact sheet corrections |
| `6c5e368` | WooCommerce added to the provider lists of two integration modules (found by the full suite, section 6) |
| `86434b2` | Reserved `example.com` addresses in the address hint (found by the bundle check, section 6) |
| `9ef00e0` | The deletion test gains a refund the store keeps (found by the mutation check, section 5) |
| `f4efdf2`, `20ba255` | This evidence and the tracker row, then PR 53 named in both |
| `0bf8e05` | The affected journeys and the tracker's browser journeys recorded, the fact sheet's state name corrected (`reconnect_required`) |
| The commit that adds this row | The served build of the two failing Firefox runs recorded (section 4) |

## 2. Environment

- **Python.** The repository virtual environment `C:\Code\Tracking-system\.venv`.
- **Integration database.** The Compose project `tracking-021-test`, with `tracking_foundation_test` on `127.0.0.1:55433` and synthetic secrets in a scratch file outside the repository. The runner drops inherited `TRACKING_` variables. The project was recreated (`down -v`, `up -d --wait database`) after the first suite attempt (section 3).
- **Frontend.** `frontend/node_modules` first linked to the `connect-main` worktree's installed packages. During this run the link's target and the Playwright browsers were found missing, and the owner's checkout had no `frontend/node_modules`; the cause was not investigated. The packages were then installed in this worktree with `npm ci` from the committed lockfile (441 packages; the lockfile and manifest unchanged). Chromium and Firefox were installed inside that `node_modules` for the pinned `@playwright/test` 1.64.1, with `PLAYWRIGHT_BROWSERS_PATH=0`. No package or version changed.
- **Browser journeys.** The default stack: Compose project `tracking-e2e-frontend`, ports 56434, 8010 and 5183.
- **Workstation.** C: had 1.2 GB free at the start. With the owner's approval, `docker builder prune` freed 4.58 GB inside Docker's disk; later, about 26 GB was free. Free memory was about 1.2 GB during the integration suite, so it ran in foreground batches of at most 60 cases.

## 3. Backend checks

| Check | Result |
|---|---|
| `ruff check` and `ruff format --check`, at the head | Passed (468 files) |
| Unit suite (`-m "not integration"`), at `31c04f8` | 1,559 passed. No backend application file changed after `69d186e`; later commits change integration tests, the frontend and documents |
| OpenAPI snapshot test (in the unit suite) | Passed. The regenerated types equal the committed `schema.d.ts` and match `contracts/openapi.json` (`npm run api:check`) |
| Full integration suite: 1,083 cases in 20 foreground batches of at most 60, on one fresh database | **1,070 passed, 0 failed, 13 skipped.** The 13 are the 10 opt-in measurement cases (BV19 (3), AV16 (3), T18, R0607-11, W1-06, W4-12) and the tracker's 3 browser journeys, which need the browser flag. Batch 8 first gave 2 failures and 3 errors: the provider lists that `6c5e368` corrected. It passed in full (59 cases) after the correction |
| `tests/integration/test_commerce_woocommerce.py` and `tests/test_woocommerce_contract.py` at `9ef00e0` | 106 passed (13 and 93) |
| Migration `0049` | Applied by every integration case on the fresh database; the downgrade guard refuses stored WooCommerce rows (`test_migration_downgrade_refuses_stored_woocommerce_rows`) |

**The first suite attempt.** Batches of 110 cases were planned. Batch 1 reached its 590-second limit after 101 of its 109 cases had passed. The cause was the workstation's free memory (about 1.2 GB), not a hang: the same cases passed in 59- and 55-case batches in 389 and 316 seconds. The stopped run left rows behind, so the next batch was refused ("Refuse a prepopulated database"). The database was recreated, and the whole suite ran again in 20 batches.

## 4. Frontend and browser checks

| Check | Result |
|---|---|
| `typecheck` and `lint`, at the head | Passed |
| Unit suite, at the head | 45 files, 947 tests passed, including the shared address vectors (`tests/unit/lib/tenantRules.test.ts`) and the WooCommerce store card (`tests/unit/features/stores.test.tsx`) |
| `api:types`, then `api:check` | The regenerated types equal the committed `schema.d.ts` |
| `build` and `build:check`, at `86434b2` | Passed: 164 files, 3,552 KiB. Only the existing chunk-size warning. The bundle check found no secret, key, token or backend setting |
| Journey 28 (stores), Chromium and Firefox, at `31c04f8` and again at `86434b2` | 2 of 2 in each browser, each time: the Shopify case and the new WooCommerce case |
| Journey 10 (accessibility), `--trace off`, at `86434b2` | Chromium 22 of 22. Firefox 22 of 22, including the 10 Arabic cases |
| The affected journeys 13, 14, 19, 22, 29, 30 and 31 at `20ba255`: the connect and disconnect flows and the provider lists that B1.2 extends | Chromium 10 of 10. Firefox 10 of 10 in the last two of four runs. The first two served an application that this branch does not build; see below |

**Journey 28's WooCommerce case.** An owner:
- connects a store by its address, after an `http` address is refused, by typing `HTTPS://HOST:443/shop/`, which is normalized;
- approves the read key at the stand-in store;
- gives authority to `stripe`, `cod` and `bacs`. Counted is 1,300.00 (the paid card order and the completed cash-on-delivery order), declared is 150.00 (the bank transfer), and the cash-on-delivery order still in `processing` is not counted;
- issues the webhook secret and reads it once with the delivery address. A signed delivery after the processing order is completed and paid answers 200, and counted becomes 1,550.00;
- checks accessibility with axe in English light and Arabic dark;
- turns the webhook off, after which the old secret answers 401;
- disconnects, with the text that asks to revoke the key in WooCommerce. The teardown counts one disconnected connection.

**The affected journeys in Firefox.** The same seven files ran four times at `20ba255`, with no committed file changed between the runs:
- The first two runs failed all 10 cases, each at its first page. After `/auth/me` and `/agencies` answered 200, the page showed the router's error page ("Something went wrong!"). The error was logged as an object and was not captured.
- Between those runs, journey 13 alone passed 3 of 3.
- The third run, with a console listener added to journey 13 for that run only, passed 10 of 10.
- The fourth run, on the clean tree, passed 10 of 10.

The application served in the first two runs was not built from this branch:
- The retained trace of the first case lists `index-D1SV-waJ.js`, `providers-Cg1F1R-n.js` and `ClientsPage-Co_JDKE6.js`.
- This branch's build is deterministic. Two builds of the same tree with the stack's settings (`VITE_API_ORIGIN`, `VITE_BILLING=true`, `VITE_GOOGLE_SIGN_IN=false`, `VITE_SYNTHETIC_PROVIDERS=true`) gave the same 163 files. They include `index-VxfwSkJh.js`, `providers-Kwh0axph.js` and `ClientsPage-B-Wjkc-s.js`. Of the 27 files in the trace, 22 are not among them. The 5 shared are the stylesheet, a font, the bundler runtime and two small modules (`initials`, `sort`).
- A later run of journey 13 with its trace kept served exactly those names and passed.

The API answers in the trace (`/auth/me`, `/agencies`) were normal. The stack starts `vite preview` with `--strictPort`, but its readiness wait accepts any server that answers on port 5183, even if its own preview has not yet stopped with an error. The likely cause is therefore another application served on port 5183 during those runs; which one was not found. Nothing listened on the journey ports afterwards. A readiness check that confirms the stack's own build is a follow-up for the test support, outside B1.2.

**Intermittent cases (D-141 prompt).** Journey 10 in Firefox, Arabic included, passed 22 of 22 in one run. `test_a42_05` (`test_gohighlevel.py`) passed in integration batch 11. Neither failed in this unit.

## 5. Mutation checks

`mutations_b12.py` (scratch, outside the repository) replaced one exact text per mutation, ran the tests named for it, and restored the file byte for byte, checked by SHA-256. Each failure was read in its log to confirm that the expected assertion failed.

| # | Mutation | Tests | Result |
|---|---|---|---|
| M01 | A delivered key with any permission is accepted | Unit: key delivery | Caught |
| M02 | The key route accepts a consumed request | Integration: key route, keyless return | Caught |
| M03 | The key route accepts an expired request | Same | Caught |
| M04 | A second key replaces a held key | Same | Caught |
| M05 | `expire_held_keys` destroys nothing | Same | Caught |
| M06 | The webhook signature compares lengths only | Unit and integration webhook cases | Caught |
| M07 | A key-shaped return completes a code request (`_consume`) | Integration: return shape | Caught |
| M08 | Held facts deleted at the source are released | Integration: deletions | Caught |
| M09 | A refund the store deleted is not marked | Integration: deletions | **Survived**, then caught after `9ef00e0` |
| M10 | Cash on delivery counts while `processing` | Unit mapping rows, integration posting | Caught |
| M11 | The client connects to a private address | Unit: client address refusal | Caught |
| M12 | A redirect is not named as refused | Unit: status mapping and answer bounds | Caught |
| M13 | The connect dialog accepts a port other than 443 | Frontend: shared address vectors | Caught |
| M14 | Every refund of the order is marked, the kept one included | Integration: deletions (after `9ef00e0`) | Caught |

**M09.** The deletion test deleted the only refund of an order. An order that lists no refunds marks every stored refund through another branch, so the branch for an order that still lists other refunds was untested. `9ef00e0` gives the order a second refund that the store keeps. The test now fails when the deleted refund is not marked (M09) and when the kept refund is marked too (M14).

## 6. Defects found by the checks

| Found by | Defect | Correction | Shown by |
|---|---|---|---|
| The new unit cases, before `69d186e` | The `StoreClient` set a timeout on a socket that an HTTP/1.0 answer had already closed, so every answer that closed its connection failed as a network error | `69d186e` | M15: with the correction reverted, `test_the_client_reads_from_the_checked_address_with_the_store_name[ok]` fails |
| The new integration cases, before `69d186e` | A connect request's address check used the address pattern, which admits address literals and dot segments that the normalization refuses | `69d186e` | M16: reverted, `test_store_reads_and_choices_respect_roles_and_tenants` fails |
| The new integration cases, before `69d186e` | The audit action `connector.webhook_secret_replaced` (33 characters) did not fit the 32-character column | `69d186e`, renamed `connector.webhook_secret_issued` in the unmerged `0049` | M17: reverted, `test_every_audit_action_fits_its_column` fails |
| The full integration suite | Two integration modules listed the providers without WooCommerce | `6c5e368`, with a catalog assertion for `store_url` and the commerce family | Batch 8: 2 failures and 3 errors before, 59 passed after |
| The bundle check's address list | The hint named `your-store.com` and `your-site.com`, which anyone can register | `86434b2`: `shop.example.com` and `www.example.com/shop` | The bundle check and the unit suite at the head |
| The mutation check | The deletion test's gap (M09) | `9ef00e0` | M09 and M14 |

## 7. Not run here, and why

- **The owner live check** ([guide](../../docs/engineering/live-checks/woocommerce.md)). A store's server posts the key to Connect's key route, and the local relay of D-121 answers only `/connectors/oauth/callback`. The check therefore needs either public HTTPS hosting (020, option A, recommended) or a public tunnel (a new tool) with a relay follow-up for the key and webhook routes (option B). Both are owner decisions.
- **The native `tracking_sys` upgrade to `0049_woocommerce_commerce`.** The owner runs it after the merge and a verified backup ([local live guide](../../docs/engineering/local-live.md), step 4).
- **The ten opt-in measurements.** They are skipped by design. B1.2 does not change the measured paths.
- **The tracker's own package checks** (`packages/tracker-js`). B1.2 does not change the tracker. Its three browser journeys in the backend suite, which skip without the browser flag (section 3), ran on their own at `20ba255` because B1.2 adds two body limits to `app/api/middleware.py`: 3 passed. The frontend's Playwright 1.64.1 was linked into `packages/tracker-js` for that run and unlinked afterwards.

## 8. Notes

- **Facts the owner check confirms.** These are not verified from documentation (fact sheet sections 2 and 4):
  - whether a cash-on-delivery order's payment method is set before `process_payment()` runs;
  - whether the date filters use the order's own modified time under High-Performance Order Storage;
  - whether trashing an order changes its modified time.

  Connect refuses a store whose list ignores its filters (`unsupported_store`). The trash is read over the run's modified-time window, so a trashed order is found only if trashing moves its modified time into a later window.
- **Shopify keeps SH-5** for cash on delivery until B1.F applies D-141 (3) (fact sheet section 5).
- **The missing packages.** The `node_modules` folders and Playwright browsers were found missing during this run (section 2), and the cause was not investigated. Only this worktree was reinstalled. Other worktrees need `npm ci` in `frontend` before their next frontend run. So does the owner's checkout: `python -m app.local_live` starts the frontend from `frontend/node_modules/vite`, which is no longer there.
