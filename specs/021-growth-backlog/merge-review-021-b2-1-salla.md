# Spec 021-B2.1: merge review of pull request 54

Date: 2026-12-09, Africa/Cairo. Authority: D-131, under which Claude reviews and merges every Spec 021 pull request as soon as the review confirms it; the two-hourly check of 22:41 UTC on 2026-12-08 found the pull request open. Reviewed head: `0ff1fd1`, [PR 54](https://github.com/nebo23/tracking_sys/pull/54), B2.1, Salla stores (D-127 GP-04, WB-3, WB-9 and WB-10; D-141 (4), which answers SA-1 and SA-2; D-142), which already holds `main` at `323a904`. The branch did not move during the review.

Status: one defect found, R054-01, corrected at `efa0754` with regressions that fail at `0ff1fd1`. No blocking defect remains, and PR 54 merges with this record. The observations are in section 5.

## 1. Scope and method

B2.1 was read against GP-04, WB-3, WB-9 and WB-10 (D-127), D-141 (4), D-142, its [fact sheet](fact-sheet-021-b2-1-salla.md) and [evidence](evidence-021-b2-1-salla.md), and the data boundaries of `AGENTS.md`. The files read:
- migration `0050_salla_commerce` and the model changes;
- the shared contract `app/commerce/salla_api.py`, the live adapter `app/connectors/salla.py` and its synthetic twin;
- `app/connectors/deadline_https.py`, which holds B1.2's deadline code (R053-01) for both store clients;
- the store intake, mapping and profiles under `app/commerce/`, and the changes to `app/services/commerce.py`, `app/api/commerce.py`, `app/config.py`, the provider manifest, the privacy provider list and the webhook body limit;
- the store card (`StorePayments.tsx`), the disconnect confirmation (`DisconnectDialog.tsx`) and the connect dialog's entry (`providers.ts`), in English and Arabic;
- the [live-check guide](../../docs/engineering/live-checks/salla.md).

Checked that:
- **Custom Mode and the binding (SA-1).** The connect sends the owner to Salla's Custom Mode authorization with Connect's one-time state. After the token exchange the adapter reads `store/info`, and the connection is bound to the store's ID:
  - a store already connected live is refused with `account_already_connected`;
  - a page that names another store is refused (the profile's `bound_account`);
  - Salla is owner-only: `TRACKING_CONNECTOR_CUSTOMER_ACCESS` may not name it.
- **Scopes and tokens.** A grant needs both `offline_access` and `orders.read`, so an app set up with `orders.read_write` instead is refused. A refresh must return a new refresh token, because Salla's are single-use, and it runs once under the run's claim. Connect cannot revoke the app (`revocation_scope` `unsupported`), and the disconnect text says that the app stays installed until it is removed in Salla.
- **Hourly passes (fact sheet section 4).** A pass lists by `updated_at-desc` and probes the last order of each page:
  - a probe newer than the pass's start, or a probed order that is gone, restarts the pass, at most twice;
  - a probe newer than the previous page's probe fails the run with `unsupported_order`;
  - a probe below the floor ends the pass;
  - a first pass ends complete at its bound, and a later pass that cannot reach its floor fails with `backlog_too_large`.
- **Backfills.** A backfill lists by `created_at-desc`, keeps the orders of its window and refuses a list out of creation order. A page marks a stored order deleted at the source only between its own newest and oldest orders, and only when the page does not list it.
- **Repeated local hours (D-142).** A local time of an hour that its zone repeats is read as both instants:
  - the restart rule and the order checks use the earliest instant;
  - the floor, the coverage and the cursor use the latest;
  - a fact keeps the earliest.

  A page claims a span only when its newest and oldest orders each name one instant. That keeps the deletion marks sound: both instants of a repeated-hour time lie in the two UTC hours that the repeated hour covers, and a time that names one instant cannot lie there. So a stored order lies inside or outside such a span by both of its readings.
- **The gate (SA-2, D-141 (4)).**
  - Every Salla fact is gated: test, unsupported, unsupported currency or unconfirmed.
  - Records keep no amount.
  - A gated store has no payment methods and asks for no authority.
  - The ledger writer refuses a gated profile, and no revenue evidence or ledger entry is written.
- **Kept fields.**
  - From an order: its ID, its status slug only when it is one of the twelve documented slugs (a merchant's custom status keeps no text), its payment method code, its currency, and its creation and update times. No customer, address, item, note or amount.
  - From the store: its ID, name and type. No owner contact or domain.
- **Webhooks.** A delivery is verified in constant time: the hex HMAC-SHA256 of the raw body under the app's webhook secret. The Token strategy and unsigned deliveries are refused, and the body is limited to 512 KiB. A verified delivery only brings the store's next read forward.
- **Erasure and downgrade.** The disconnect erasure covers Salla stores through the guarded function, and the downgrade refuses stored Salla rows.
- **Off by default.** The live adapter registers only while its setting is on, its client and both secrets are set, and its provider rules are current.
- **The moved deadline code.** It differs from B1.2's reviewed code only by the class names, the docstrings and an `address` argument that defaults to the host. Its behavior is unchanged.

Every value passed to a message in the changed screens was compared with the English and Arabic placeholders, braces matched so that values holding components are read: 45 messages, no mismatch. The parser's one report, `connections.disconnect.title` in both languages, was the shorthand `values={{ name }}`, which B1.2's review also met. The new Salla messages take no values.

## 2. Findings and corrections

| ID | Finding at `0ff1fd1` | Correction and regression |
|---|---|---|
| R054-01 | **An unusual Salla answer ended the connector worker's pass instead of failing its run.** The runtime catches only `ProviderError` from a provider's read, and nothing from the store step. Any other exception leaves `run_syncs`. That ends the worker's pass before the other connections' runs, and it leaves the run leased until its lease ends, when the next pass meets the same answer again (the class of R029-02). Four kinds of answer raised one:<br>- a status slug or a store type that is not text, such as a list: `TypeError` in `parse_order` and `parse_store`;<br>- a date with no instant in UTC, such as `0001-01-01 00:00:00` in `Asia/Riyadh` or `9999-12-31 23:00:00` at `-03:00`: `OverflowError` in `parse_when`, for a named zone and for an offset;<br>- a header that `str.isdigit` accepts and `int()` refuses (`²`, or more than 4,300 digits): `ValueError` for such a `Retry-After` of a 429 in `http_error` and such a `Content-Length` in `SallaClient`, and for a `Retry-After` or `X-RateLimit-Reset` of more than 4,300 digits in the rate-limit note;<br>- a page that lists one order twice: the gated store step added two rows for one reference, and the page's flush raised an `IntegrityError` on `uq_commerce_transactions_ref`. The ungated branch already updates one row in that case.<br>None of these is a documented Salla answer. Each would stop every connection's reads in that pass, not only the store's. | Each path now fails closed:<br>- a slug or store type is read only when it is text; otherwise it is unknown;<br>- a date with no instant in UTC is `invalid_answer`, as the fact sheet states for an undatable answer (section 5);<br>- the three headers are read only as ASCII digits: at most nine for a wait, twelve for a reset time. Otherwise the default wait applies, and a `Content-Length` of more than nine digits is more than the limit;<br>- the gated branch keeps the row it wrote for a reference, as the ungated branch does.<br>Regressions:<br>- eleven unit cases: two rate-limit notes, a status slug and a store type that are not text, four dates, two `Retry-After` values and a `Content-Length` through `SallaClient`;<br>- `test_b21_14`, on disposable PostgreSQL. A page that lists one order twice stores one row. A store whose order is dated at the calendar's edge fails its run with `invalid_answer`, and another store's run in the same worker pass succeeds.<br>At `0ff1fd1` the unit cases raise `TypeError`, `OverflowError` and `ValueError`, and `test_b21_14` raises `IntegrityError`. |

No other defect was confirmed in the reviewed scope. This is not a system-wide security audit or proof of live Salla behavior.

## 3. Corrections

| File | Change |
|---|---|
| `backend/app/commerce/salla_api.py` | `header_number`; `http_error` reads `Retry-After` through it; `parse_store` and `parse_order` read a store type and a status slug only when they are text; `parse_when` refuses a date with no instant in UTC as `invalid_answer` |
| `backend/app/connectors/salla.py` | The rate-limit note reads `Retry-After` and `X-RateLimit-Reset` through `header_number`; `SallaClient` reads `Content-Length` only as ASCII digits, and more than nine is more than the limit |
| `backend/app/commerce/store.py` | The gated branch keeps the row it wrote for a reference |
| `backend/tests/test_salla_contract.py` | The eleven regressions, two new server answers for the client case, and a case of `header_number` |
| `backend/tests/integration/test_commerce_salla.py` | `test_b21_14` |
| `docs/engineering/live-checks/salla.md` | The guide no longer says that B2.1 is stacked on B1.2 |

No migration, contract, dependency or interface change.

## 4. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test`, with synthetic secrets;
- the frontend packages from their lockfile under Node 24.22.3.

Nothing contacted Salla, and no native database was used.

| Check | `0ff1fd1` | `efa0754` |
|---|---|---|
| Ruff check and format | Passed (475 files) | Passed (475 files) |
| Backend unit suite | 1,664 passed | 1,676 passed: the eleven regressions and the case of `header_number` |
| Backend integration suite | 1,082 passed, 13 skipped, 1 failed (O-1), in 38 minutes | 1,082 passed, 13 skipped, 2 failed, in 31 minutes: O-1 and the intermittent `test_a42_05` (O-5); `test_b21_14` passed |
| The final Salla test files against the `0ff1fd1` application | 12 of 105 unit cases failed: the eleven regressions, with `TypeError`, `OverflowError` and `ValueError`, and the case of `header_number`, which is new. `test_b21_14` failed with `IntegrityError`. Its date half, run alone, ended the worker's pass with `OverflowError`: the Salla run stayed `running` and the other store's run stayed `queued`. | All passed |
| Frontend unit suite | 952 passed | Not changed |
| Typecheck, lint, `api:check` | Passed | Not changed |
| Build and bundle check | Passed; no secret in the build | Not changed |

Not run here:
- The browser journeys. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran the affected journeys in both browsers ([evidence](evidence-021-b2-1-salla.md), section 4).
- The tracker's package checks: the unit does not change `packages/tracker-js`.
- The mutation checks, which are recorded in the evidence (section 5).

## 5. Observations

- **O-1, an environment-only failure.** `test_a_real_archive_of_the_migrated_database_is_verified` fails because this container's `pg_dump` is 16.15 and the server is 18.6. The frontend focus test A1-11 passed in this run.
- **O-2, the same patterns in the merged store readers.** The merged Shopify and WooCommerce code has the patterns that R054-01 corrects for Salla:
  - `int(retry_after)` after `str.isdigit` in `http_error` (`app/commerce/shopify_api.py`, `app/commerce/woocommerce_api.py`);
  - the `Content-Length` check of the WooCommerce client (`app/connectors/woocommerce.py`);
  - `astimezone(UTC)` without `OverflowError` handling in `instant` of both contracts, which raises for a date such as `0001-01-01T00:00:00+05:00`.

  The first two need a header byte that Python's HTTP client decodes as a digit that `int()` refuses (such as `²`) or more than 4,300 digits, and the third a date at the calendar's edge. A shared follow-up can move `header_number` to one place and use it in all three readers, beside the B1.1 follow-ups (B1.F).
- **O-3, journey 28's WooCommerce accessibility step.** It runs axe before the store's coverage has loaded and failed once in Firefox, as the [evidence](evidence-021-b2-1-salla.md) (section 4) and the tracker's B1.2 row record. The step should wait for the coverage, as the Salla step does. This is a follow-up for the test support.
- **O-4, the owner's live check.** It needs a Salla Partners account, a demo store and the owner's unpublished app in Custom Mode, with the redirect through the local relay (D-121). Whether Salla accepts `https://localhost` as a redirect is not verified. No webhook can reach Connect before Spec 020, and the hourly reads do not need one. The SA-2 experiment needs reads that Connect does not make while the gate holds; the gate opens only through one reviewed pull request.
- **O-5, the intermittent HighLevel case.** `test_a42_05` (`test_gohighlevel.py`) failed in the run at `efa0754` and passed when its module ran again on a fresh database (18 of 18). It is the case of O-2 of the [W4 merge review](merge-review-021-a4-crm-refusals.md), which the [Wave A closure](closure-021-wave-a.md) lists among the intermittent cases. This run shows its cause: the test checks that the payload's amount `900` appears nowhere in a text dump of `crm_deals`, and that dump holds random UUIDs and timestamps, one of which contained `9000`. The check should read the amount column, or look for a value that a random identifier cannot contain. The fix joins the T.F follow-ups; the Salla correction does not touch the HighLevel code.

## 6. After the merge

Migration `0050_salla_commerce` is on `main`. The owner upgrades the native `tracking_sys` personally, after a verified backup, with the merged migrations up to `0050`. Salla stays off and its posting stays gated. Its live check follows the [guide](../../docs/engineering/live-checks/salla.md) with the owner's demo store only.

Wave B continues with B2.2 Zid (D-141 (2)).

These stay gated:
- real stores and customer accounts;
- the SA-2 experiment and opening the gate (one reviewed pull request);
- live provider calls beyond the owner's check (D-120 (4));
- public callbacks and webhooks (020);
- deployment.
