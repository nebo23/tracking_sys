# Spec 021 Wave A completion, W1: merge review of pull request 48 (the payment delivery counts and the late refund)

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- D-131: Claude reviews and merges every Spec 021 pull request as soon as the review confirms it. The two-hourly check found this pull request open.
- D-138: the remaining Wave A work follows the [implementation prompt](implementation-prompt-021-wave-a-completion.md), one unit per pull request, reviewed and merged under D-131. Items 4.3 and 4.4 of the [completion request](wave-a-completion.md) are approved as recommended. The implementing model built W1 under it and does not merge it.

**Reviewed head:** `dd818d3`, [PR 48](https://github.com/nebo23/tracking_sys/pull/48): the delivery counts of a payment source (4.4) and the sentence of a refund that fails after it succeeded (4.3). It follows its [contract](contract-021-a6-delivery-counts.md) and [evidence](evidence-021-a6-delivery-counts.md).

**Base:** `main` at `82890a5`, the merge of PR 47, from which the branch started. It was still the head of `main` during the review, so the checks ran on the tree that lands on `main`, apart from this record.

**Status:** no blocking defect. PR 48 merges with this record. No new decision is needed (section 3).

## 1. Scope and method

The change was read against W1 of the implementation prompt, items 4.3 and 4.4, and the contract. The files read:
- the service (`PaymentSourceAdmin.delivery_counts` and `DIAGNOSTIC_DAYS` in `app/services/payments.py`) and the route and its schemas (`app/api/payments.py`);
- the closed sets `OUTCOMES` and `REASONS` (`app/models/payments.py`), the two writers of diagnostic rows (`receive_callback` for Paymob, `_receive` for Stripe, Whop and Kashier) and the mappers of the four providers, to establish which outcome and code a delivery can carry;
- the card block `DeliveryCounts`, `NotCounted` and `paymentReasons` (`frontend/src/features/integrations/shared.tsx`), the query (`frontend/src/api/integrations.ts`), the four payment cards and the Integrations page's tabs;
- the messages in English and Arabic;
- the integration cases W1-01 to W1-06, the card and rule tests, the new step of journey 19, and the documents the branch changes.

### The route

- **Access.** `_manager(agency_id)` on its read path, then `get_client`, then the source is selected by agency, client and ID. Anything else raises `AccessDenied`. So a Member, a client viewer, another agency's Owner or Admin, a source of another client or agency and an unknown source all get the same `403 access_denied` (W1-04). A malformed ID gets `422`. On a billing hold the counts stay readable, and a suspended agency is refused.
- **The window.** One `clock_timestamp()` read minus 30 days, bound into the query. Rows at 30 days minus a minute count and rows at 30 days plus a minute do not (W1-03). The lifecycle runner deletes these rows 30 days after receipt, so the window is what the table keeps.
- **The answer.** `days`, one count per outcome, and one entry per outcome and code. The schema has no field for an amount, an ID, a digest, a time or a payload. W1-05 searches the answer for the digests, the source, charge, event, agency and client IDs and the amount, and finds none.
- **The bound.** Tracing every `Mapped(...)` of the four mappers and the Paymob path, each of the 16 codes is written with exactly one outcome:
  - `not_posted`: `authorization`, `pending`, `failed`, `dispute_held`, `dispute_closed` and Kashier's `amount_unit_unconfirmed`;
  - `test_mode`: `undeclared_integration`;
  - `unmapped`: the other nine.

  A posting is recorded as `Mapped(outcome, None, posting)`, so a `stored` or `duplicate` row never has a reason. The answer therefore holds at most 21 counts, as the contract states, and `PaymentDeliveryReason.outcome` can be limited to the three outcomes that carry a reason (O-3).
- **Nothing else changes.** The route takes no lock, writes no audit row, calls no provider and has no rate limit, as the contract states. There is no migration, table, index, dependency or setting. The read-back writes no diagnostic row, so its objects never appear in these counts.

### The cards

- Each Paymob, Stripe, Whop and Kashier card shows Deliveries in the last 30 days: Counted, Repeats of a delivery already counted, Test mode, never counted, then Not counted, by reason, in the `NotCounted` pattern of PR 45.
- An all-zero answer draws nothing. A failed read shows a quiet line, so it is never taken for an empty window. When the counts of `not_posted` or `unmapped` exceed their named reasons, the difference shows as Not counted, no reason recorded. No mapper leaves such a row today; the line is a guard.
- Only Owners and Admins see the Payments tab (`IntegrationsPage` removes it for everyone else), so no one else's browser asks for the counts. The existing non-manager case now also asserts that no `delivery-counts` request is sent.
- `paymentReasons` lists the 16 codes in the order of `REASONS`. `satisfies` and the typed record `everyCode` make the type check fail when the API's closed set and the list differ. The rule test reads `REASONS` from `app/models/payments.py`, so a code without a sentence in English or Arabic fails the frontend suite.
- Messages:
  - five new reason sentences, seven keys of the block, and the changed sentence of `failed`, none with a placeholder;
  - English and Arabic hold the same keys;
  - every value passed to a message in the changed screens was compared with the English and Arabic placeholders, without a mismatch.

### The late refund (4.3)

- The sentence of `failed` names a payment that failed, declined or canceled, and a refund that failed after it was issued, which stays recorded: the merchant must refund the customer another way. That is the wording item 4.3 asks for.
- The mappers and the ledger do not change. `test_a61_14` and `test_a62_21` are not touched and pass in the full suite.
- W1-02 signs a Stripe and a Whop sale of 125.00, a refund of 25.00 and that refund's later failure. Each source counts two stored deliveries and one under `not_posted`/`failed`, and the revenue report keeps a net of 100.00 in both currencies.
- The distinct code `refund_failed` is not built, as W1 requires. It would change `valid_reason`, a migration that D-138 does not approve. Section 8 of the evidence describes it for the owner, should the two cases ever need separate counts.

## 2. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements, which this pull request does not change;
- the pinned PostgreSQL 18.6 image, pulled through Google's Docker Hub mirror (`mirror.gcr.io`) at the same pinned digest, as the disposable `tracking_foundation_test`, with synthetic secrets and the repository's role script;
- the frontend packages from their lockfile under Node 24.

Nothing contacted a provider, and no native database was used.

| Check | Result at `dd818d3` |
|---|---|
| Ruff check and format | Passed (455 files) |
| Backend unit suite | 1,462 passed, the contract snapshot test included |
| Backend integration suite | 1,034 passed, 12 skipped, 1 failed (O-1), in 38 minutes. The 12 are the 9 opt-in measurement cases and the 3 tracker browser journeys |
| The measurement W1-06 (`TRACKING_REPORT_MEASURE=1`) | 1,000,000 rows over 2 agencies and 100 sources: median 0.087 s and slowest 0.091 s over five reads (seeding 31.0 s), within the contract's 0.5 s and 1.0 s. The implementing model measured a median of 0.049 s. No index is needed |
| The branch's five new backend cases, run against `main` at `82890a5` | All five fail with `404 Not Found`, and the measurement case is skipped. At `dd818d3` the module passes, 6 of 6 with the measurement on |
| Frontend unit suite | 882 of 882 passed (45 files), A1-11 included |
| Typecheck, lint, `api:check` | Passed; the contract types match `contracts/openapi.json` |
| Build and bundle check | Passed, with the existing chunk-size warning only; no secret in the build |
| Messages | 143 messages checked against their placeholders in both languages, no mismatch |
| With PR 49 merged in locally (the tree that lands when both merge) | Typecheck, lint, `api:check`, build and bundle check passed; frontend unit suite 890 of 890 |

Not run here:
- Journey 19. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran it: Chromium 1 of 1 and Firefox 1 of 1 with the new step; three later Firefox runs on a low-memory workstation gave 1 pass and 2 timeouts in steps before W1's (evidence, sections 5 and 7).
- The mutation check: 10 of 10 mutants caught, as recorded in the evidence.
- The new frontend cases at the base. The evidence records 4 failures at `82890a5`, where the block does not exist.

## 3. Observations

- **O-1, environment-only failure.** `test_a_real_archive_of_the_migrated_database_is_verified` fails here because this container's `pg_dump` is 16.15 and the server is 18.6. It passes with a PostgreSQL 18 client, as in the implementing model's run (1,035 passed, 0 failed).
- **O-2, journey 19 in Firefox.** The implementing model's later Firefox timeouts fall in the Calendly and signed-webhook steps, before W1's step, and occur on W3's tree too. They join the intermittent-test follow-ups of T.F.
- **O-3, the outcome of a reason.** The database check `valid_reason` would accept a reason on a `stored` or `duplicate` row, while the route's schema accepts a reason only with `not_posted`, `unmapped` or `test_mode`. No writer records such a row today, as traced in section 1. A later change that gives a posted delivery a reason must widen `PaymentDeliveryReason.outcome` in the same change, or the route answers 500 for that source.
- **O-4, what the owner's checks show.** The owner's payment checks use sandboxes and test mode only (D-120 (4)), and test mode is decided before every other rule. So the deliveries of the Stripe and Whop checks show under Test mode, never counted, as their live-check guides now state. A Kashier source in live mode counts a successful payment under the amount gate until its unit is confirmed. The reasons of live payments appear only once live sources are allowed, which stays gated.

## 4. After the merge

- There is no migration. The owner's native `tracking_sys` needs no upgrade for W1, and no provider or live check is involved.
- After updating the local checkout to `main`, each payment card shows Deliveries in the last 30 days. A sandbox source counts its deliveries under Test mode, never counted.
- A refund that fails after it succeeded stays posted, and its delivery shows under the `failed` sentence. The ledger is unchanged.
