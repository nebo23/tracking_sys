# Spec 021-A6.1: merge review of pull request 38

Date: 2026-12-04, Africa/Cairo. Authority: D-131, under which Claude reviews and merges every Spec 021 pull request as soon as the review confirms it; the two-hourly check found the pull request open. Reviewed head: `ceaa0c8`, [PR 38](https://github.com/nebo23/tracking_sys/pull/38), A6.1, Stripe payment sources, signed events and bounded reads (D-122 GP-04, WA-7). PR 38 was stacked on A4.2 (PR 37), which merged at `ca5558c` while this review ran; `main` was merged into the branch at `f3f638f`. That merge changed only the PR 37 merge records (the tracker, the specification index and `merge-review-021-a4-2-gohighlevel.md`), so every check below holds for the merged tree.

Status: no blocking defect. PR 38 merges with this record. Observation O-2 needs an owner decision before Stripe receives live events (section 3).

## 1. Scope and method

A6.1 was read against GP-04 and WA-7 (D-122) and its [fact sheet](fact-sheet-021-a6-1-stripe.md). The files read:
- migration `0044_stripe_payments` and the payment models;
- `app/payments/stripe.py`: the signature, the event mapping and the bounded reader;
- `app/services/payments.py`: adding a Stripe source, replacing its keys, the overlap check, `receive_stripe` and the reconciliation run;
- the callback and reconciliation routes and their contract;
- the Stripe card of the Payments tab, in English and Arabic.

Checked that:
- `Stripe-Signature` must carry a numeric `t` and at least one `v1`. Every `v1` is compared, in constant time, with the hex HMAC-SHA256 of `t.raw body` under each live signing secret of the source. The timestamp is checked only after a signature matched and must be within 300 seconds of Connect's clock. `v0` and the debug entries are ignored. Any failure answers 401 and stores nothing; an unknown, disabled or malformed key gets the same 401;
- a test-mode event (`livemode` false) posts nothing. The event's `livemode` decides for every object, since a refund object carries none of its own. On a read-back the key's mode decides, since each mode has its own keys and objects;
- a charge becomes one sale of `amount_captured` only when `captured`, `paid` and `status` `succeeded` all hold. An uncaptured charge is `not_posted`/`authorization`, and a pending or failed charge is `not_posted`;
- a succeeded refund adjusts only its own `charge`, and the ledger holds it as `parent_missing` until that charge arrives;
- a dispute is held until it closes. Only a `lost` dispute posts, as a chargeback of its own charge; `won`, `warning_closed` and `prevented` post nothing. Disputes are never counted as refunds (GP-04);
- each posting's delivery ID is the object ID with a digest of its posted state, never the event ID. So a repeated event, Stripe's rare second event for one change, and the same object read back all store nothing new;
- amounts are integers in the minor unit. Only ISO zero- and two-decimal currencies are taken, ISK and UGX excepted, as Stripe's currency page states;
- the signing secret (`whsec_`) and the restricted key (`rk_test_` or `rk_live_`) are sealed apart by the new `purpose` column. Neither is ever returned. A replaced signing secret stays valid for 24 hours; a replaced read key retires at once;
- the reconciliation is limited to an Owner or Admin of an active Stripe source:
  - it reads 1 to 30 days, at most once per source every 10 minutes;
  - each resource is read at most 10 pages of 100, flagged `truncated` when more remain;
  - Stripe's network reads happen before the client's revenue lock is taken;
  - a refused key answers 409 `read_key_rejected`, and a throttle or outage 503;
- GP-04's overlap confirmation works in both orders: a Stripe source added while a store has store authority, and a store authority given while a Stripe source is active (`test_a61_11`);
- no customer, payment method, billing detail, metadata, description or raw body is read into Connect or kept (WA-12). Nothing logs a body, key or answer;
- Stripe is off unless `TRACKING_PAYMENTS_STRIPE_ENABLED` is set while its policy rows are current;
- the downgrade refuses stored Stripe state.

Every value passed to a message in the changed screens was compared with the English and Arabic placeholders. Braces were matched so that values holding components are read. Result: 64 messages, no mismatch.

## 2. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test`, with synthetic secrets;
- the frontend packages from their lockfile under Node 24.22.3.

Nothing contacted Stripe, and no native database was used.

| Check | Result at `ceaa0c8` |
|---|---|
| Ruff check and format | Passed (440 files) |
| Backend unit suite | 1,325 passed |
| Backend integration suite | 987 passed, 11 skipped, 1 failed (O-1), in 37 minutes |
| Frontend unit suite | 857 of 858 passed; A1-11 failed (O-1) |
| Typecheck, lint, `api:check` | Passed |
| Build and bundle check | Passed; no secret in the build |

Not run here:
- The browser journeys. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran the affected journeys ([evidence](evidence-021-a6-1-stripe.md)).
- The mutation check, which is recorded in the evidence.

## 3. Observations

- **O-1, environment-only failures.**
  - `test_a_real_archive_of_the_migrated_database_is_verified` fails because this container's `pg_dump` is 16.15 and the server is 18.6.
  - The frontend focus test A1-11 fails only in this container (D-123).
- **O-2, a refund that fails after it succeeded.** Stripe's testing page documents this sequence for the card `4000000000005126`: "If you initiate a refund, its status begins as `succeeded`. After a few minutes, its status transitions to `failed` and sends a `refund.failed` event." Its refunds page adds that, when a refund fails, "you need to arrange an alternative way to provide your customer with a refund".
  - **Current behavior.** A6.1 posts the refund when it reports `succeeded`. The later `refund.failed` is recorded as `not_posted`/`failed`, and the posted refund stays. The ledger's journal is append-only and has no automatic reversal of a refund. The implementing model recorded this limitation in the evidence and the live-check guide, so it is a known gap, not a hidden one.
  - **Effect.** The recorded revenue stays lower by the refund amount. That is correct when the merchant refunds the customer another way, as Stripe asks, and too low when the merchant does not.
  - **Why the merge goes ahead.** Stripe is off by default, and the owner's sandbox check posts nothing (GP-04).
  - **Decision needed before live Stripe events.** Either keep the refund and show the failure on the Stripe card, so that an Owner or Admin can record an audited correction, or post a reversal through a new ledger rule. The keep-and-show option needs no change to the 007 ledger.

## 4. After the merge

Migration `0044_stripe_payments` is on `main`. The owner upgrades the native `tracking_sys` personally, after a verified backup, with the merged migrations up to `0044`. Stripe stays off. Its live check uses a sandbox only (D-120 (4)) and needs no spending; the card `4000000000005126` shows the O-2 sequence there, with every event recorded as `test_mode`.

Sources read for O-2 on 2026-12-04: [Stripe testing](https://docs.stripe.com/testing) and [Stripe refunds](https://docs.stripe.com/refunds).
