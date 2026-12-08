# Spec 021 Wave A completion, W2: merge review of pull request 51 (kept and scheduled content-funnel reports)

Date: 2026-12-07, Africa/Cairo.

**Authority:**
- D-131: Claude reviews and merges every Spec 021 pull request as soon as the review confirms it. The two-hourly check found this pull request open.
- D-138 (2): item 4.5 of the [completion request](wave-a-completion.md) is approved as recommended, including its migration. The implementing model built W2 under it and does not merge it.
- D-139: the owner deferred A5 (ManyChat) and A6.4 (Paymob reads) beyond Wave A and started W2.
- D-140: the owner's answer to the contract's stop point (section 2.2). Schedules of the family may hold sale values.

**Reviewed head:** `8acac19`, [PR 51](https://github.com/nebo23/tracking_sys/pull/51). It lets a client's readers keep the Content to sale report (A7) as an export and its Owners and Admins schedule it, with migration `0048_kept_funnel_reports`. It follows its [contract](contract-021-a7-kept-funnel-reports.md) and [evidence](evidence-021-a7-kept-funnel-reports.md).

**Base:** `main` at `1031ac2`, the merge of PR 50. The branch starts from it, and it was still the head of `main` during the review. So the checks ran on the tree that lands on `main`, apart from this record.

**Status:** no blocking defect. PR 51 merges with this record. The review changes no code, and no new decision is needed. Section 3 records how this review reads item 4.5's sentence on the manager-only checks.

## 1. Scope and method

The change was read against W2 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md), item 4.5, D-139, D-140 and the contract. The files read:
- the migration `0048_kept_funnel_reports`, and the lists and constraint names of `0032_report_delivery` that it reuses;
- `FAMILIES` and the `sale_values_family` check of the models (`app/models/report_delivery.py`);
- the parameter models, their unions, `report_query` and the export answer (`app/api/report_delivery.py`);
- `FAMILY_KEYS`, `stored_parameters`, `query_of`, `includes_financials`, `revoke_exports` and the kept-export build `_build` (`app/services/report_exports.py`);
- `PERMISSIONS`, `FINANCE_SPLIT`, `ReportQuery.periods`, `build_report` and `release_check` (`app/services/reporting.py`), and `_serve` (`app/api/reports.py`);
- the schedule service: `_validate`, the run's `_build` and `_record` (`app/services/report_schedules.py`);
- `start_disconnect` and its seven call sites, `family_of` and the catalog's `FAMILIES` (`app/reporting/catalog.py`), and the provider list and connection read of the content funnel (`app/services/content_funnel_reports.py`);
- `REPORT_KINDS` (`app/services/mail.py`);
- the frontend: `reports.ts`, `reportDelivery.ts`, `rules.ts`, `describe.tsx`, `SaveExport.tsx`, `ScheduleDialog.tsx`, `ExportPage.tsx`, `analyze/shared.tsx` and `AttributionPage.tsx`;
- the messages in English and Arabic;
- the integration cases W2-01 to W2-09, the changed `test_a7_05`, the unit cases, the changed journey 31, and the documents the branch changes.

### The migration

- **Three checks, under their names.** `ck_report_exports_valid_family`, `ck_report_schedules_valid_family` and `ck_report_schedules_sale_values_family` are dropped and created again. The names come from `op.f`, exactly as `0032` names them. The old lists are read from the merged `0032` file, which is not edited.
- **Nothing else.** No table, column, index, grant or setting. `connection_family` stays: a content-funnel export reads every social connection of the client, so its `connection_id` stays null, as for the funnel.
- **The downgrade.** It refuses offline mode. It locks both tables `IN ACCESS EXCLUSIVE MODE` before it reads them. It then refuses while either table holds a row of the family, whatever its status: a revoked or discarded export, or a paused schedule, blocks it too. Only then does it restore the three `0032` checks. With no row of the family left, no schedule with sale values can violate the narrower `sale_values_family`. W2-09 runs it both ways.

### Stored parameters and the API

- **What is stored.** `FAMILY_KEYS["content_funnel"]` is `("group_by", "model_version")`, so an export or a schedule stores `{"compare": false, "group_by": "content", "model_version": ...}`. `query_of` rebuilds `ReportQuery("content_funnel", start, end, False, group_by="content", model_version=...)`, the direct route's query.
- **What is refused.**
  - `ContentFunnelParameters` accepts only `content` as `group_by` and no other key, so another grouping, a view or a connection ID gets `422 validation_failed`.
  - The model accepts `compare`, but `report_query` calls `periods()`, which refuses a comparison of the family with `422 comparison_unsupported`, at export and at schedule creation.
  - The direct route still refuses `compare` as `unknown_parameter` before any query is built.
- **The contract snapshot.** Compared with `main`'s, it adds `ContentFunnelParameters` and `ContentFunnelExportInput`, and changes only `ReportExportView`, `ScheduleInput`, `ScheduleChangeInput` and the body of `POST .../report-exports`.

### Finance

- **Kept exports.** The build passes the creator's `finance:read`. The file holds the `revenue` block and the sale values only with it, and the export is then marked as holding financials, so only finance readers list, read or download it. `release_check` reads `finance:read` again before the file is stored.
- **Schedules.** `_validate` accepts sale values for the families of `FINANCE_SPLIT`, and `0048` now lets the database store them for this family (D-140). A run with sale values resolves the owner's `finance:read` at run time, or pauses with `owner_access_lost`. A recipient without it is skipped. W2-03 and W2-04 cover these rules.

### The manager-only checks

- **The build.** The direct route passes `manage` only for Owners and Admins (`can_manage`), and `release_check` reads it again. The kept-export build calls `build_report` without `manage`, whose default is `False`. A scheduled run builds through `create_export` and the same `_build`.
- **The result.** Neither file ever holds `sources_without_events` or `forms_with_failed_deliveries` with a count, a `source_without_events` or `form_delivery` line, or a source ID, whoever creates or owns it. The tab and its direct CSV keep both checks for Owners and Admins. W2-01 and W2-02 check both sides.
- **The reasons.** Every agency member who reads the client may list its exports, and a client viewer those it made or receives (D-095). Schedule recipients may be Members or client viewers. The two checks name sources that only Owners and Admins may list. Section 3 explains how this rule relates to the approved sentence.

### Revocation

- **One entry point.** Every stop of a connection goes through `start_disconnect`:
  - the Owner or Admin disconnect;
  - a lost authorization;
  - a provider's deauthorization or deletion request;
  - an operator purge;
  - agency closure.
- **The rule.** It first revokes the connection's own exports, as before. Then, when the provider has a social family, it revokes the client's content-funnel exports, with the same reason and in the same transaction.
- **The social providers.** `family_of` covers `instagram`, `synthetic_instagram`, `youtube` and `synthetic_youtube`. That is the content funnel's `SOCIAL_PROVIDERS`, since both derive from the catalog's `FAMILIES`. So the following stops leave the family's exports in place:
  - advertising, form, booking, CRM, payment and store connections;
  - Instagram public profiles, which the funnel never reads.
- **Locks and reservations.**
  - The second `revoke_exports` takes the same transaction-scoped advisory lock again, which PostgreSQL grants to the same transaction.
  - It discards pending reservations of the family. A build in flight therefore fails at release, because the connection's status and generation are in the funnel's release digest, or at store. It then builds again without the connection.
- **Unchanged.** Erasure, client archival and agency offboarding already revoke every export of the client.

### The interface

- **Keep export.** `ReportFamily` gains the family, and `CsvFamily` and `exportable` go, so the Content to sale tab offers Keep export. `comparesWith` is false for the family, even when the address still asks for a comparison.
- **The schedule dialog.** It offers the family with the model version and sale values, and without grouping or comparison. `reportOf` sends `group_by: "content"`, the API's default, because the generated type requires the field. `mayReceive` asks a recipient for financial access only when sale values are on.
- **The export page.** It opens the `content` tab on the export's days and model, without a comparison or grouping.
- **Messages:**
  - three new keys, none with a placeholder, in English and Arabic; both files hold the same 2,710 keys;
  - the placeholder script checked 75 messages in the changed screens. It flagged two existing ones, `reports.export.madeBySchedule` and `reports.detail.periodDays`. Both are false positives: the code passes `schedule` and `days` as shorthand properties (`{ schedule, when }`, `{ period, days }`), which the script does not read.

## 2. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements, which this pull request does not change;
- the pinned PostgreSQL 18.6 image, pulled through Google's Docker Hub mirror (`mirror.gcr.io`) at the same pinned digest, as the disposable `tracking_foundation_test`, with synthetic secrets and the repository's role script;
- the frontend packages from their lockfile under Node 24.

Nothing contacted a provider, and no native database was used.

| Check | Result at `8acac19` |
|---|---|
| Ruff check and format | Passed (460 files) |
| Backend unit suite | 1,462 passed, the contract snapshot test included |
| Backend integration suite | 1,056 passed, 13 skipped, 1 failed (O-1). The 13 are the 10 opt-in measurement cases and the 3 tracker browser journeys. The run took two batches, each on a fresh database: the first 858 cases ran in 30 minutes, while the frontend checks shared the machine, until this session's background time limit stopped the run; the other 212 ran in 5 minutes. W2-01 to W2-09 and the changed `test_a7_05` passed |
| The branch's new module, run against `main` at `1031ac2` on a fresh database | 9 of 9 failed: W2-01 to W2-04, W2-07 and W2-08 get `422 validation_failed` at their first creation of the family; W2-05 gets `validation_failed` instead of `comparison_unsupported`; W2-06 gets `422` instead of `409 export_limit_reached`; W2-09 finds the database at `0047_crm_deal_keys`. At `8acac19` the module passes 9 of 9 in the full run |
| Frontend unit suite | 900 of 900 passed (45 files) |
| Typecheck, lint, `api:check` | Passed; the contract types match `contracts/openapi.json` |
| Build and bundle check | Passed, with the existing chunk-size warning only: 164 files, 3,540 KiB, no secret in the build |
| Contract snapshot | Compared with `main`'s as in section 1: two new schemas and four changed definitions, nothing else |
| Messages | 75 messages checked against their placeholders in both languages. No mismatch apart from the two false positives of section 1 |

Not run here:
- Journeys 23, 31 and 10. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran journeys 23 and 31 in Chromium and Firefox, 2 of 2 each, and journey 10, with one intermittent Firefox case in Arabic (evidence, section 7).
- The mutation check: 29 of 29 mutants caught, as recorded in the evidence.
- The new frontend cases at the base. The evidence records 8 failures of 39 at the base.

## 3. Observations

- **O-1, environment-only failure.** `test_a_real_archive_of_the_migrated_database_is_verified` fails here because this container's `pg_dump` is 16.15 and the server is 18.6. It passes with a PostgreSQL 18 client, as in the implementing model's run.
- **O-2, item 4.5's sentence on the manager-only checks.**
  - **The approved text.** "The manager-only tracking checks appear only when the schedule's owner is an Owner or Admin." The table row reads "tracking checks only for managers".
  - **What was built.** Kept and scheduled files never hold the checks, whoever creates or owns them. The contract (section 5) cites the W2 prompt of 2026-12-07 for this rule. That prompt is not in the repository; the contract states the rule and its reasons in full.
  - **Why this review accepts it.** The sentence makes a manager owner a condition for the checks, not a promise of them, and the build meets that condition. The opposite reading would break the data boundary. A file with the checks would show source IDs that only Owners and Admins may list to the client's other readers and to the schedule's Member and client-viewer recipients. So no defect and no decision is open.
  - **For the owner.** A file with the checks that only managers could see would need a stored flag and a new visibility rule. That would be a separate owner decision, as the contract says.
- **O-3, an intermittent journey.** The evidence records one intermittent Firefox case of journey 10 in Arabic. The case presses Escape twice in the invite dialog's role list, and W2 changes neither the journey nor the team pages. Recommended for the intermittent-test follow-ups (T.F) beside the cases already listed there.

## 4. After the merge

- **The migration.** `0048_kept_funnel_reports` lands on `main`. The owner upgrades the native `tracking_sys` personally, after a verified backup, and only after this merge. No row is rewritten: three checks are replaced.
- **What the owner sees.** After updating the local checkout to `main`:
  - the Content to sale tab of Attribution offers Keep export;
  - Reports can schedule Content to sale, daily, weekly or monthly, with or without sale values;
  - kept and scheduled files hold the funnel, the content items, the revenue split for finance readers, the stale streams and the link clicks, but never the two source-level checks, even for an Owner. The tab and its direct CSV keep them for Owners and Admins.
- **Disconnections.** Disconnecting an Instagram or YouTube connection, or its operator purge, revokes the client's kept Content to sale files. Their schedules stay active and read the remaining connections.
- **Wave A.**
  - A5 and A6.4 are deferred by the owner (D-139).
  - W7 waits for the owner's Kashier test-mode values.
  - W8 closes Wave A once every Wave A row is merged or deferred by the owner.
- No provider, live check or decision is involved.
