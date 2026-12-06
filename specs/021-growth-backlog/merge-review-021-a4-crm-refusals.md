# Spec 021 Wave A completion, W4: merge review of pull request 50 (the refused CRM and booking deliveries and the keyed deal IDs)

Date: 2026-12-06, Africa/Cairo.

**Authority:**
- D-131: Claude reviews and merges every Spec 021 pull request as soon as the review confirms it. The two-hourly check found this pull request open.
- D-138: the remaining Wave A work follows the [implementation prompt](implementation-prompt-021-wave-a-completion.md), one unit per pull request, reviewed and merged under D-131. Item 4.9 of the [completion request](wave-a-completion.md) is approved as recommended, including the migration it may need. The implementing model built W4 under it and does not merge it.

**Reviewed head:** `d1bd572`, [PR 50](https://github.com/nebo23/tracking_sys/pull/50). It adds the delivery counts of a booking, CRM or form source and keeps the deal ID as a keyed digest (4.9), with migration `0047_crm_deal_keys`. It follows its [contract](contract-021-a4-crm-refusals.md) and [evidence](evidence-021-a4-crm-refusals.md).

**Base:** `main` at `9a58402`, the merge of PR 49. The branch already contains it (merge `bd5a380`), and it was still the head of `main` during the review. So the checks ran on the tree that lands on `main`, apart from this record.

**Status:** no blocking defect. PR 50 merges with this record. The record corrects two file paths in the evidence (section 3). No new decision is needed.

## 1. Scope and method

The change was read against W4 of the implementation prompt, item 4.9 and the contract. The files read:
- the migration `0047_crm_deal_keys`;
- the service: `IntegrationAdmin.delivery_counts`, `DELIVERY_DAYS`, `deal_key`, `locked_deal`, `receive_deal` and `deals_view` (`app/services/integrations.py`), and `_apply_deal`, `_read` and `receive_gohighlevel` (`app/services/gohighlevel_crm.py`);
- the route, its three schemas, the signed callback and `DealView` (`app/api/integrations.py`);
- the closed sets `DELIVERY_REASONS`, `COUNTED_OUTCOMES`, `REFUSAL_OUTCOMES` and `REFUSAL_REASONS` (`app/models/integrations.py`), and the model `CrmDeal` (`app/models/crm.py`);
- the deal contract's parser (`app/integrations/deals.py`), the data-policy row (`app/data_policy.py`) and the export's excluded columns (`app/services/agency_exports.py`);
- `matching_key` (`app/services/identity.py`) and the keyring rewrap, to establish that a deal's key is stable;
- every writer of an `integration_deliveries` row, to establish which outcome and reason a delivery can carry;
- the shared `CountsBlock`, `IntegrationDeliveryCounts` and `refusalReasons` (`frontend/src/features/integrations/shared.tsx`), the query (`frontend/src/api/integrations.ts`) and the three cards;
- the messages in English and Arabic;
- the integration cases W4-01 to W4-13, the HighLevel and Tally counts cases, the changed cases of the other modules, the card and rule tests, the new step of journey 19, and the documents the branch changes.

### The deal key

- **The key.** `keyed_identifier(matching key, "crm_deal:v1", client, "deal", ID)`, stored as 64 lowercase hexadecimal characters. The domain keeps deal keys apart from the identity keys of the same client. The matching key never leaves the server, and the answer of the deals report no longer carries the ID.
- **Under the client lock.** `matching_key(..., create=True)` must run under the client's lock. `receive_deal` takes `lock_client` before it computes the key, and `receive_gohighlevel` takes it just before `_apply_deal`. Two first deliveries of the same client therefore cannot create two keys.
- **Stable for the deal's life.** `matching_key` reads the client's latest secret and only ever creates version 1. A rewrap seals the same bytes again, and only the agency purge deletes the secret. So a deal keeps its key across a keyring rotation (W4-03), and the unique `(source_id, deal_key)` keeps one row per deal of a source.
- **A missing keyring.** `require_token_keys` raises `collection_not_configured` before anything is written, and the application's handler answers `503`, so the sender retries (W4-11). On the HighLevel path, `connection_token` already calls `require_token_keys` to open the connection's token. So a missing keyring answers the same `503` there before W4's own check is reached.
- **No plain ID is written any more.** In the application, the column `deal_ref` is now used only by the legacy lookup and conversion in `locked_deal`, the export's column list and the data-policy row. The parsed change still names the received ID `deal_ref`, in memory only. Both deal paths insert rows with `deal_key` only.
- **The card-number rule.** The deal ID is parsed with `card_rule=False`. The pipeline, the stage, the previous stage and the payment reference keep the rule, and every field keeps the email and phone checks (W4-01).

### The migration

- **Additive.** `deal_key` is nullable and checked against `^[0-9a-f]{64}$`. `deal_ref` becomes nullable, `valid_text` allows a null `deal_ref`, and `one_deal_ref` requires exactly one of the two. `uq_crm_deals_deal_key` is unique on `(source_id, deal_key)`. `uq_crm_deals_deal` stays for the legacy rows. Nulls never conflict in either constraint.
- **The identity stays fixed.** The trigger `crm_deals_ref_guard` fires `BEFORE UPDATE OF deal_key, deal_ref` for every role. It refuses any change of a key once set, and any change of `deal_ref` other than clearing it. With `one_deal_ref`, the only update it lets through is the conversion. The runtime role gains `UPDATE (deal_key, deal_ref)` only. W4-05 tries the refused changes as the runtime role and the migration role, and makes the conversion as the runtime role. An update of any other column does not fire the trigger, so stage changes, the lifecycle's deletes and the purge are unaffected.
- **The conversion.** `locked_deal` looks a deal up by its key with `FOR UPDATE`. If there is none, it looks for a row of the same source with the plain ID, also with `FOR UPDATE`, and sets the key and clears the ID in the same transaction, under the client lock. So a deal stored before `0047` stays one deal (W4-04). A legacy row that receives nothing more keeps its plain ID until `tracking_lifecycle` deletes it, 395 days after its last update. No retention rule changes.
- **The downgrade.** It refuses offline mode and takes an `ACCESS EXCLUSIVE` lock. It refuses while any row holds a key, because the plain IDs cannot be restored. Otherwise it restores `0046`: required `deal_ref`, the old `valid_text`, no trigger and no grant (W4-13 runs it both ways).

### The counts

- **Access.** `_manager(agency_id)` on its read path, then `get_client`, then the source is selected by agency, client and ID, as the source list does. A Member, a client viewer, another agency's Owner, an Admin of another agency through its own path, a source of another client or agency and an unknown source all get the same `403 access_denied`. A malformed ID gets `422`. On a billing hold the counts stay readable, and a suspended agency is refused (W4-09).
- **The window.** One `clock_timestamp()` read minus 30 days, bound into the query. A row at 30 days minus a minute counts and a row at 30 days plus a minute does not (W4-08). The lifecycle runner deletes these rows 30 days after receipt, so the window is what the table keeps.
- **The bound.** Every writer of a delivery row was traced:
  - The refusals of the signed webhook, Cal.com, Calendly, HighLevel, Tally, Typeform and ClickFunnels carry `unsupported_event`, `invalid_booking`, `invalid_deal`, `invalid_submission`, `form_mismatch`, `read_failed`, `object_missing` and `location_mismatch`. That is `REFUSAL_REASONS` exactly. HighLevel's variable `unreadable` is `invalid_deal` or `invalid_booking`.
  - Every other code (`linked`, `subject_unknown`, `consent_missing`, `merged`, the `reference_*` codes and `uninstalled`) is written only with `applied`.

  The service lists a reason only when its outcome is `ignored` or `invalid` and the code is in that set. So every entry fits the route's closed `Literal` types, and the route cannot answer `500` for an unexpected pair (compare O-3 of the [W1 merge review](merge-review-021-a6-delivery-counts.md)). A refusal outside the set would still count in `outcomes`, and the card shows the difference on its no-reason line.
- **The answer.** `days`, the three counts and at most 8 reasons. It has no field for an ID, digest, time or payload. W4-10 searches the answer for the digests, the stored keys, the source, deal and event IDs, the long numeric ID, the amount and the agency and client IDs, and finds none.
- **Nothing else changes.** No lock, audit row, provider call or rate limit, as the contract states. No new table, index, dependency or setting.

### The cards

- Each source row of the booking and CRM sources card, the Calendly card and the HighLevel card shows Deliveries in the last 30 days: Counted, then Not counted, by reason. W1's block became one shared `CountsBlock`, which the payment cards and these cards fill with their own outcomes and sentences; the payment cases of W1 still pass.
- An all-zero answer draws nothing, and a failed read draws the quiet line, so it is never taken for an empty window.
- These cards are rendered only for Owners and Admins. The Analyst and client-viewer cases assert that no `delivery-counts` request is sent. The deals card, which every member sees, does not change.
- `refusalReasons` lists the 8 codes in the order of `REFUSAL_REASONS`. `satisfies` and the typed record `everyRefusal` make the type check fail when the API's closed set and the list differ. The rule test reads `REFUSAL_REASONS` from `app/models/integrations.py`, so a code without a sentence in English or Arabic fails the frontend suite.
- Messages:
  - nine new keys, none with a placeholder, present in English and in Arabic;
  - every value passed to a message in the changed screens was compared with the English and Arabic placeholders. The script flagged two existing messages, `tracking.webhook.signature` and `integrations.calendly.setup.embed`. Both are false positives: the colon inside the monospaced example text (`X-Tracking-Signature:`, `continuity:`) reads as an object key. Each passes exactly its one placeholder, `header` and `option`.

## 2. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements, which this pull request does not change;
- the pinned PostgreSQL 18.6 image, pulled through Google's Docker Hub mirror (`mirror.gcr.io`) at the same pinned digest, as the disposable `tracking_foundation_test`, with synthetic secrets and the repository's role script;
- the frontend packages from their lockfile under Node 24.

Nothing contacted a provider, and no native database was used.

| Check | Result at `d1bd572` |
|---|---|
| Ruff check and format | Passed (458 files) |
| Backend unit suite | 1,462 passed, the contract snapshot test included |
| Backend integration suite | 1,046 passed, 13 skipped, 2 failed (O-1, O-2), in 38 minutes. The 13 are the 10 opt-in measurement cases and the 3 tracker browser journeys. `test_gohighlevel.py` passed 18 of 18 when it ran again |
| The measurement W4-12 (`TRACKING_REPORT_MEASURE=1`) | 1,000,000 rows over 2 agencies and 100 sources: median 0.070 s and slowest 0.088 s over five reads (seeding 31.6 s), within the contract's 0.5 s and 1.0 s. The implementing model measured a median of 0.027 s. No index is needed |
| The branch's new module, run against `main` at `9a58402` on a fresh database | 11 failed, 1 passed (W4-11, as the evidence expects), and the measurement skipped: W4-01 stores no deal for the 16-digit ID; W4-02 and W4-04 find the plain ID in the row; W4-03, W4-05 and W4-06 find no matching key; W4-07 to W4-10 get `404 Not Found`; W4-13 finds the database at `0046` without `deal_key`. At `d1bd572` the module passes, 13 of 13 with the measurement on |
| Frontend unit suite | 896 of 896 passed (45 files) |
| Typecheck, lint, `api:check` | Passed; the contract types match `contracts/openapi.json` |
| Build and bundle check | Passed, with the existing chunk-size warning only; no secret in the build |
| Messages | 103 messages checked against their placeholders in both languages. No mismatch apart from the two false positives of section 1 |

Not run here:
- Journey 19. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran it at the merged head: Chromium 1 of 1 and Firefox 1 of 1, with W4's step before W3's.
- The mutation check: 18 of 18 mutants caught, as recorded in the evidence.
- The new frontend cases at the base. The evidence records 4 failures at W4's base, where the block does not exist.

## 3. Correction to the evidence

Section 1 of the evidence named two files at paths that do not exist: `backend/app/integrations/gohighlevel_crm.py` and `backend/app/privacy/data_policy.py`. The changed files are `backend/app/services/gohighlevel_crm.py` and `backend/app/data_policy.py`. This record corrects both paths in the evidence. No code changes.

## 4. Observations

- **O-1, environment-only failure.** `test_a_real_archive_of_the_migrated_database_is_verified` fails here because this container's `pg_dump` is 16.15 and the server is 18.6. It passes with a PostgreSQL 18 client, as in the implementing model's run (1,048 passed, 0 failed).
- **O-2, an intermittent HighLevel case.** `test_a42_05` failed once in the full suite and passed when its module ran again (18 of 18).
  - **What it checks.** It dumps every column of `crm_deals` as text and asserts that `900`, the synthetic `monetaryValue` of the event, appears nowhere.
  - **Why it failed.** In this run the three digits were the microseconds of a stored time (`19:05:33.190034`).
  - **Since when.** The assertion has been able to fail this way since A4.2 (PR 37), through the row's UUIDs and times. W4's `deal_key` adds 64 hexadecimal characters to the dump, so it fails slightly more often now.
  - **The product is not at fault.** The case's other assertions check the stored amount, currency and payment reference themselves, and they passed.
  - **Recommended for the intermittent-test follow-ups (T.F):** leave identifiers, keys and times out of that dump, or give the event a synthetic value that cannot occur in them. Nothing is changed here, so the case keeps its meaning until that follow-up.

## 5. After the merge

- **The migration.** `0047_crm_deal_keys` lands on `main`. The owner upgrades the native `tracking_sys` personally, after a verified backup, and only after this merge. No row is rewritten: existing deals keep their plain ID and convert on their next delivery.
- **What the owner sees.** After updating the local checkout to `main`, each booking, CRM and form source row shows Deliveries in the last 30 days. A source that received nothing in the window shows no block.
- **A CRM that numbers its deals with 13 to 19 digits** can now use the signed webhook: its deals are stored and counted. An ID that looks like a card number in the pipeline, the stage, the previous stage or the payment reference is still refused, and that refusal now shows on its source.
- No provider, live check or decision is involved.
