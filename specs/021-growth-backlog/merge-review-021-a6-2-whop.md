# Spec 021-A6.2: merge review of pull request 41

Date: 2026-12-05, Africa/Cairo.

**Authority:**
- D-131: Claude reviews and merges every Spec 021 pull request as soon as the review confirms it. The two-hourly check found this pull request open.
- D-134: the owner approved merging PRs 39, 40 and 41, each after its review corrections and verification.

**Reviewed head:** `1b244cc`, [PR 41](https://github.com/nebo23/tracking_sys/pull/41): A6.2, Whop payment sources, signed events and bounded reads (D-122 GP-04, WA-8).

**Merge base for the checks:** while the pull request was open, `main` moved to `d70eedb`, with PR 39 (T.F, test-only changes) and PR 40 (Spec 011 records). This review merged that `main` into the branch at `3d50846` (tree `efaadaf`) and ran every check on that merged tree. That tree is what lands on `main`, apart from this record.

**Status:** no blocking defect. PR 41 merges with this record. Observation O-3 joins an open owner decision; O-4 is a follow-up (section 3).

## 1. Scope and method

A6.2 was read against GP-04 and WA-8 (D-122) and its [fact sheet](fact-sheet-021-a6-2-whop.md). The files read:
- migration `0045_whop_payments` and the payment models;
- `app/payments/whop.py`: the signature, the business binding, the mapping and the bounded reader;
- `app/services/payments.py`: adding a Whop source, replacing its keys, `receive_whop` and the provider-aware read-back;
- the callback, creation, key and read-back routes and their contract;
- the `whop.payments` provider rule, the data policy and the offboarding export of the two new columns;
- the Whop card of the Payments tab, in English and Arabic;
- the evidence and the [live-check guide](../../docs/engineering/live-checks/whop.md).

### Signature and binding

- The `webhook-id` and a numeric `webhook-timestamp` are required, and `webhook-signature` must hold at least one `v1,<base64>` entry.
- An entry is accepted when it equals the HMAC-SHA256 of `webhook-id.webhook-timestamp.raw body` under one of the source's live `ws_` secrets. The secret's text is the key, as Whop's page says. The comparison is in constant time.
- Entries other than `v1` are ignored. The timestamp is checked only after a signature matched, within 300 seconds.
- Anything else answers 401 and stores nothing. An unknown, disabled or non-Whop key gets the same 401.
- Every event of a sandbox source is `test_mode` and posts nothing, on intake and on read-back (WA-8). No Whop event says it comes from the sandbox, so the source's fixed environment decides.
- An event whose envelope account (`account_id`, or `company_id` for an older pin) is not the source's business is `account_mismatch`. A payment without `account_id`, or with another business's, is too.

### Mapping

- Only `payment.succeeded` with `status` `paid` is a sale.
  - The sale is of `total`, converted from its decimal string exactly. Its `decimals` must agree with the currency.
  - It takes effect at `paid_at`, or at `created_at` when there is no `paid_at`.
  - The other payment events and states post nothing.
- A succeeded refund adjusts only its own `payment_id`.
- A dispute is held until it closes. Only a `lost` dispute posts, as a chargeback of its own payment (GP-04). Its amount is a JSON number, read as an exact decimal and never rounded.
- `membership.*` and every other type never post money.
- Only ISO zero- and two-decimal currencies are taken. Three-decimal currencies such as BHD are refused.
- A posting's delivery ID comes from its posted state, never from the `webhook-id`. So a retry, a second event for one change and a payment read back all store nothing new. The diagnostic row is keyed by the `webhook-id`.

### Secrets, reads and schema

- The `ws_` secret and the API key are sealed apart by `purpose` and never returned. A replaced secret stays valid for 24 hours; a replaced key retires at once.
- The business and the environment are fixed at creation: the runtime role cannot update either column.
- The read-back is limited to an Owner or Admin of an active source, at most once per source every 10 minutes. It reads 1 to 30 days of `GET /payments` on the environment's own host (`sandbox-api.whop.com` for a sandbox source), at most 10 pages of 100, and maps each payment as `payment.succeeded`. Refunds and disputes come from the webhook only, as WA-8 states.
- GP-04's overlap confirmation is asked in both orders (`test_a62_11`).
- The schema check binds a business and an environment to Whop sources only. Its `IS NOT NULL` terms keep a null value from passing the check.
- The downgrade refuses stored Whop state.
- No buyer, email, membership, product, plan, shipping address, payment method, fee, metadata or raw body is read into Connect or kept (WA-12).
- Whop is off unless `TRACKING_PAYMENTS_WHOP_ENABLED` is set while its policy rows are current.

### Messages

Every value passed to a message in the changed screens was compared with the English and Arabic placeholders. Braces were matched so that values holding components are read. Result: 70 messages, no mismatch.

## 2. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test`, with synthetic secrets;
- the frontend packages from their lockfile under Node 24.22.3.

Nothing contacted Whop, and no native database was used.

| Check | Result on the merged tree `efaadaf` |
|---|---|
| Ruff check and format | Passed (445 files) |
| Backend unit suite | 1,355 passed |
| Backend integration suite | 1,000 passed, 11 skipped, 1 failed (O-1), in 34 minutes; T.F's `bl06`, `rv06` and `v01` passed |
| Frontend unit suite | 863 of 863 passed, A1-11 included (fixed by T.F) |
| Typecheck, lint, `api:check` | Passed |
| Build and bundle check | Passed; no secret in the build |

Not run here:
- The browser journeys. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran journey 19 with the Whop step in Chromium and Firefox ([evidence](evidence-021-a6-2-whop.md)).
- The mutation check: 22 of 22 caught, as recorded in the evidence.

## 3. Observations

- **O-1, environment-only failure.** `test_a_real_archive_of_the_migrated_database_is_verified` fails because this container's `pg_dump` is 16.15 and the server is 18.6. The T.F evidence shows it passes with a PostgreSQL 18 client.
- **O-2, the full suite.** The implementing model's workstation stopped the full integration suite after batch 4 for low memory, so about 750 of its 1,012 cases were not run there (evidence, section 3). This review ran the whole suite on the merged tree (section 2).
- **O-3, a refund that fails after it succeeded.** Whop's refund states include `failed` and `canceled`, as Stripe's do. A refund posted when it reports `succeeded` stays posted if it later fails. This is the open owner decision of O-2 of the [Stripe merge review](merge-review-021-a6-1-stripe.md), recorded in D-134, and that decision should cover Whop refunds as well. Whop is off by default and a sandbox source posts nothing, so nothing is affected now.
- **O-4, the read-back summary.** The card's summary after Read the last 30 days counts new, already recorded and sandbox payments only, as Stripe's card does. For example, with a mistyped business ID every payment read is `account_mismatch`: the card then shows the payments read but no new ones, without saying why. A follow-up could show the not-posted and unmapped counts with their reasons, on both cards.

## 4. After the merge

Migration `0045_whop_payments` is on `main`. The owner upgrades the native `tracking_sys` personally, after a verified backup, with the merged migrations up to `0045`. Whop stays off. Its live check uses Whop's sandbox only (D-120 (4)), needs no spending, and records the envelope's account field, the shapes of the objects and the signature key.
