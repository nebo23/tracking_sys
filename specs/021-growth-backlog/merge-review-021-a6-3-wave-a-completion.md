# Spec 021-A6.3 and the Wave A completion record: merge review of pull requests 46 and 47

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- D-137 (3) held both pull requests open for the owner's review and suspended D-131 for them.
- D-138 records the owner's instruction of 2026-12-06 to merge the completed pull requests, together with the owner's answers to items 4.1 to 4.9 of the [completion record](wave-a-completion.md) (its section 7). The implementing model merged neither.

**Reviewed heads:**
- [PR 46](https://github.com/nebo23/tracking_sys/pull/46) at `a886580`: Kashier payment sources with the amount gate, in 10 commits and 43 files. It follows its [fact sheet](fact-sheet-021-a6-3-kashier.md) and [evidence](evidence-021-a6-3-kashier.md).
- [PR 47](https://github.com/nebo23/tracking_sys/pull/47) at `7a7bfa1`, stacked on PR 46: the completion record, its [evidence](evidence-021-wave-a-completion.md) and the pinned tests, in eight files of tests and documents.
- [PR 43](https://github.com/nebo23/tracking_sys/pull/43) (019-A) ran on the same tree. It has its own record, the [019-A merge review](../019-quality-security/merge-review-019a.md).

**Base and tree:**
- The base is `main` at `71430a5`, the merge of PR 45.
- Claude merged the three heads locally in the order PR 43, PR 46, PR 47, without conflict, into one review tree (`0770ef8`, not pushed). Every check of section 2 ran on that tree.
- That tree equals what lands on `main`, apart from the D-138 records.

**Status:** no blocking defect.
- PR 46 merged at `1ad57f3`. PR 47 was retargeted to `main` and merges with this record.
- Kashier's counting stays gated (`amount_unit_unconfirmed`) until the owner's test-mode values settle the decision rule (D-138 (4)).

## 1. Scope and method

### PR 46: A6.3 Kashier

The change was read against WA-9, D-136 (4), D-137 (1) and the fact sheet.

**The mapper and the signature check (`app/payments/kashier.py`).**
- The signed string is built from the keys of `data.signatureKeys`, without repetition and in sorted order, as `key=value` pairs with RFC 3986 encoding.
- The hex HMAC-SHA256 is compared with `x-kashier-signature` in constant time against each key of the source, and every key is tried.
- The verified event keeps only the signed fields.
- `map_event` checks, in this order:
  - a test source gives `test_mode`;
  - a relied-on field outside `signatureKeys` gives `unsigned_field`;
  - pending and failed states post nothing;
  - other states give `unsupported_state`;
  - the currency and amount checks follow;
  - every live event that passes all of these ends at the gate.
- No path posts an amount. The operation (the top-level `event`) is not signed, so it is not relied on, as section 1, item 4 of the fact sheet states.

**The routes (`app/api/payments.py`).**
- The callback `POST /payments/kashier/callback/{public_key}`:
  - answers 503 while its setting is off, which is the default;
  - is rate-limited per peer and per key;
  - verifies against the source's current keys, including a replaced key during its 24-hour overlap;
  - answers 401 `invalid_signature` on a bad signature, and 200 otherwise.
- Creating a source requires the GP-04 overlap confirmation and the merchant ID pattern. A key can be replaced.

**The service (`app/services/payments.py`).**
- The Payment API Key is sealed under the token keyring.
- `account_ref` comes from the merchant ID, and `environment` from the declared mode.
- A replaced key overlaps for 24 hours. Replacing the key of a source that is not a Kashier source answers 409 `provider_mismatch`.

**Migration `0046_kashier_payments`.**
- It swaps the checks of the provider, the region, the live integrations and the account binding: a Kashier source needs an `account_ref` of 1 to 64 visible characters and the environment `live` or `test`.
- It adds the diagnostic reasons `amount_unit_unconfirmed` and `unsigned_field`.
- Its downgrade locks the tables and refuses while Kashier state is stored.

**The card.** The card was checked through its frontend tests and the build, not read line by line.

**Answer.**
- No live Kashier event can post revenue.
- Test events are recorded as `test_mode`.
- Every verified delivery leaves one diagnostic row with its reason, so section 4.4's counts will show the gate.

### PR 47: the completion record

- **The late refund.** `test_a61_14` (Stripe) and `test_a62_21` (Whop) pin the current behavior. A posted refund stays posted. Its later failure is `not_posted` with `failed`. The ledger and the revenue report keep the net.
- **The offboarding purge.** The offboarding fixture holds a Typeform source bound to its connection.
  - `test_ov09` proves that the purge removes the source before its connection, because `fk_integration_sources_connection` has no delete action.
  - `test_ov07` asserts that the source is disabled at offboarding.
- **The documents.**
  - The tracker rows agree with the states of pull requests 25 to 46 on GitHub and with `main`.
  - Each of items 4.1 to 4.9 gives a recommendation and an alternative.
  - The record approves nothing by itself.

## 2. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned PostgreSQL 18.6 image (`postgres:18.6-bookworm` at its pinned digest) as the disposable `tracking_foundation_test`, with synthetic secrets and the repository's role script;
- the frontend packages from their lockfile under Node 24.23.0.

Nothing contacted a provider, and no native database was used.

| Check | Result on the review tree `0770ef8` |
|---|---|
| Ruff check and format | Passed |
| Backend unit suite | 1,462 passed, the contract snapshot test included |
| Backend integration suite | 1,030 passed and 11 skipped, in 36 minutes. The 11 are the 8 opt-in measurement cases and the 3 tracker browser journeys, which need the browser flag. The one other case failed only because of this container's `pg_dump` (O-2), and passed when run again alone with a matching client |
| `test_kashier.py` before the full run | 11 passed |
| Frontend unit suite (Vitest) | 878 passed |
| `typecheck`, `lint`, `api:check`, `build`, `build:check` | Passed; the client types match `contracts/openapi.json` |
| Browser journeys | Journeys 19 (integrations, with the Kashier card), 30 (019-A), 10 (accessibility, 22 cases) and 28 (stores): 25 of 25 passed in Chromium. Playwright 1.64.1's own Chromium (build 1255) cannot be downloaded here, so they ran in the container's preinstalled Chromium (Chrome for Testing 158.0.8127.88, build 1243), through a temporary configuration that was not committed |

Not run here:
- Firefox, which is not installed here. The implementing model ran journeys 10, 19 and 28 in Chromium and Firefox at `5bb62de` ([A6.3 evidence](evidence-021-a6-3-kashier.md), section 3), and journey 30 in both at `2c0eb98` ([019-A evidence](../019-quality-security/evidence-019a.md)).
- The mutation checks. The [A6.3 evidence](evidence-021-a6-3-kashier.md) records all 19 Kashier mutants caught.

## 3. Observations

- **O-1, one reason for two different failures.** The diagnostics give `failed` both to a failed payment and to a refund that failed after it succeeded. Under 4.3 and 4.4 (D-138), the card's sentence for `failed` therefore names both cases. A distinct code would change `valid_reason`, which is a migration, and it is not approved. Unit W1 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md) states this.
- **O-2, environment only.** `test_a_real_archive_of_the_migrated_database_is_verified` failed in the full run because this container's `pg_dump` is 16.15 and the server is 18.6, as in the A6 read-back review. It passed (1 passed) when run again alone, on a fresh empty database, with the PostgreSQL 18.6 client of the pinned image.
- **O-3, environment only.** Under Python 3.13, the contract snapshot test differs only in the HTTP status phrases. The project's interpreter is 3.12, under which it passes.

## 4. After the merge

- **The native `tracking_sys`.** Migration `0046_kashier_payments` is on `main`. The owner may upgrade the native `tracking_sys` to it personally, after a verified backup.
- **Kashier sources.** A Kashier source can be added, but nothing posts. The owner's test-mode experiment ([guide](../../docs/engineering/live-checks/kashier.md)) settles the decision rule, and unit W7 opens the gate.
- **The remaining Wave A work.** It follows the [implementation prompt](implementation-prompt-021-wave-a-completion.md), units W1 to W8, under D-131.
