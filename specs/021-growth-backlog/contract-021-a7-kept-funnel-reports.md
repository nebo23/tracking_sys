# Spec 021-A7 follow-up (Wave A, W2): kept and scheduled content-funnel reports, contract

Prepared: 2026-12-07 on `codex/spec-021a7-kept-funnel-reports`, from `main` at `1031ac2` and the D-139 record (`e02e456`). Checked against the code of that base.

**Authority.**
- D-138 (2) approves item 4.5 of the [Wave A completion record](wave-a-completion.md) as recommended: an additive migration that adds `content_funnel` to `valid_family` of `report_exports` and `report_schedules`, with the export's and the schedule's finance rules (the `revenue` block only with `finance:read`).
- D-139 starts W2 under D-138.
- The W2 prompt of 2026-12-07 settles the manager-only checks (section 5). That rule replaces the W2 sentence of the Wave A [implementation prompt](implementation-prompt-021-wave-a-completion.md) about managers.
- This contract supersedes the sentences of the A7 [read contract](contract-021-a7-content-funnel.md) (revision 3, sections 1 and 8) that refuse exports and schedules of the family. That document is not edited.

**Status: decided.** The `sale_values_family` check of `report_schedules` refused sale values for this family (section 2.2). Changing it is a schema change beyond the two `valid_family` checks, which the W2 prompt names as a stop point, so the row was put to the owner before any application code. The owner chose the recommended option on 2026-12-07 (D-140). Everything else in this contract follows from D-138, D-139 and the W2 prompt.

## 1. What the base gives

| Finding on `1031ac2` | Consequence |
|---|---|
| `ck_report_exports_valid_family` and `ck_report_schedules_valid_family` (migration `0032_report_delivery`) list `social`, `spend`, `revenue`, `attribution`, `roas` and `funnel`. `FAMILIES` in `app/models/report_delivery.py` mirrors them | Migration `0048` swaps both checks, and `FAMILIES` gains the family |
| `ck_report_schedules_sale_values_family` is `NOT sale_values OR family IN ('attribution', 'funnel')`. `ScheduleService._validate` accepts sale values for every family of `FINANCE_SPLIT`, which holds `content_funnel` | A schedule of the family with sale values passes the service and fails at the database (409 `state_conflict`). Section 2.2 |
| `ck_report_exports_connection_family` requires a connection exactly for `social`, `spend` and `roas`; `valid_period` allows at most 31 days | Unchanged: the family reads every social connection of the client (`connection_id` stays NULL), and its period has at most 31 days (`MAX_DAYS`) |
| The export and schedule bodies are discriminated unions of six parameter models (`app/api/report_delivery.py`), and `ReportExportView.family` lists six families | One parameter model and one export input join the unions; the answer literals gain the family |
| `FAMILY_KEYS` (`app/services/report_exports.py`) names each family's stored keys besides `compare`; `stored_parameters` and `query_of` are inverses | `content_funnel` stores `group_by` and `model_version` |
| The direct route builds `ReportQuery("content_funnel", start, end, False, group_by="content", model_version=...)` and refuses `compare` and `group_by` (`ALLOWED`, `unknown_parameter`) | The stored parameters rebuild exactly that query (section 3) |
| The kept-export build (`report_exports._build`) calls `build_report` without `manage`, whose default is `False`; scheduled runs build through the same function | The manager-only checks never reach a kept or scheduled file (section 5) |
| `start_disconnect` (`app/services/connectors.py`) revokes only the exports whose `connection_id` is the stopped connection | A content-funnel export, without a connection ID, would survive the disconnection of a connection whose posts it names (section 6) |
| `REPORT_KINDS` (`app/services/mail.py`) names six families for the report-ready email | The family gains "Content to sale" |
| The frontend pins six families (`ReportFamily` in `src/api/reports.ts`, `families` and `saleValueFamilies` in `src/features/reports/rules.ts`), and `exportable` keeps the content funnel out of Keep export | Section 8 |
| Test `test_a7_05` (`tests/integration/test_content_funnel_reports.py`) asserts 422 for an export and a schedule of the family | Its expectation flips: the family is accepted |

## 2. Schema: migration `0048_kept_funnel_reports`

`main`'s head is `0047_crm_deal_keys`, and no open pull request holds `0048`. No merged migration is edited.

### 2.1 The two family checks

- **Upgrade.** Recreate `ck_report_exports_valid_family` and `ck_report_schedules_valid_family` with `content_funnel` added. The constraint names stay.
- **Sale values.** Recreate `ck_report_schedules_sale_values_family` with the family as well (section 2.2, D-140). Its name stays.
- **Every other check stays unchanged**, including `connection_family`: the family's `connection_id` stays NULL.
- **Downgrade**, as `0046_kashier_payments` refuses its stored state:
  - online only;
  - `LOCK TABLE report_exports` and `LOCK TABLE report_schedules`, each `IN ACCESS EXCLUSIVE MODE`;
  - refuse with "Refuse to remove stored content-funnel reports; use a forward fix." while any row of either table holds the family, whatever its status;
  - otherwise restore the three `0032` checks.
- **Nothing else:** no table, column, index, grant, setting or dependency. The runtime role's grants do not change.

### 2.2 Sale values in schedules of the family (decided by D-140)

| | Recommended | Alternative |
|---|---|---|
| Schema | `0048` also recreates `ck_report_schedules_sale_values_family` as `NOT sale_values OR family IN ('attribution', 'funnel', 'content_funnel')`, under the same downgrade guard (a row of the family blocks the downgrade, so no row with sale values can outlive it) | `sale_values_family` stays unchanged |
| Service | Unchanged: `_validate` already accepts sale values for `FINANCE_SPLIT` | `_validate` refuses sale values for `content_funnel` with 422 `invalid_schedule` before the insert |
| Schedules | The owner chooses sale values, as for attribution and the funnel. With them on, the file holds the `revenue` block and the sale values; the owner needs `finance:read` at run time, or the run pauses; recipients need `finance:read` | A schedule of the family never holds sale values: its file has no `revenue` amounts and no sale values, so its recipients need only `client:read` |
| Dialog | Offers the sale-values choice for the family | Offers none for the family |
| Cases | 3 (third part) and 4 (second part) of section 9 apply | Those two parts are replaced by: sale values for the family are refused with 422 `invalid_schedule` |
| Why | D-138 (4.5) applies "the schedule's finance rules", and D-095 makes sale values the schedule's finance rule | Keeps the migration to the two checks that D-138 names |

**Decision.** D-140 (2026-12-07) adopts the recommended column: `0048` recreates `sale_values_family` with the family, and the cases of section 9 apply as written. The alternative column is not built.

Kept exports are not affected: an export's sale values depend on its creator's `finance:read` alone, and no check of `report_exports` names sale values.

## 3. Stored parameters and the API

- **Stored keys.** `FAMILY_KEYS["content_funnel"] = ("group_by", "model_version")`. An export or schedule of the family stores `{"compare": false, "group_by": "content", "model_version": <UUID text> | null}`.
- **Rebuilt query.** `query_of` rebuilds `ReportQuery("content_funnel", start, end, False, group_by="content", model_version=...)`, exactly the direct route's query.
- **Parameter model.** `ContentFunnelParameters`:
  - `family: Literal["content_funnel"]`;
  - `group_by: Literal["content"] = "content"`;
  - `model_version: UUID | None = None`;
  - `compare: Compare = None`.

  `ContentFunnelExportInput` adds the dates. Both join their unions (`ReportParameters`, `ExportInput`), so a schedule's `report` and an export body accept exactly the stored keys.
- **Refusals at creation.**
  - A comparison is refused with 422 `comparison_unsupported`. `ReportQuery.periods()` refuses `compare` for this family, as it does for a content cohort. The direct route still refuses `compare` as `unknown_parameter` before that.
  - Another grouping fails validation (422 `validation_failed`).
  - An unknown or foreign `model_version` behaves exactly as it does for `funnel`.
- **Answers.**
  - The `family` literals of the export and schedule answers include the family.
  - A schedule answer echoes the stored parameters (`report = {"family": ..., **parameters}`), as for the other families.
- **Report-ready email.** `REPORT_KINDS["content_funnel"] = "Content to sale"`.
- **Contract.** `contracts/openapi.json` is regenerated (`contracts/README.md`). Before that, the generated schema names are checked for collisions. The diff holds only the two new models and the widened family enums. The client types are regenerated (`npm run api:types`).

## 4. Finance: the 016-C rules, unchanged

The family is in `FINANCE_SPLIT`.

- **Kept export.**
  - It holds the `revenue` block and the sale values exactly when its creator holds `finance:read`: `includes_financials` is true, and `create_report_export` passes `viewer.finance`.
  - Without `finance:read`, a sale the creator may not see shapes nothing, as test A7-01 requires of the direct report: no row, group, item, bound or count.
- **Visibility and download.** An export that holds financials is listed, read and downloaded only by a reader with `finance:read` (`ExportService.visible`, `download`).
- **Schedule.** See section 2.2 (D-140).
  - A run holds the sale values only when `sale_values` is on.
  - The owner must then hold `finance:read` at run time. Otherwise `_build` pauses the schedule (`owner_access_lost`), and nothing is built or sent.
  - A recipient without `finance:read` is skipped and not notified.
- **Release.** `release_check` re-reads `finance:read` before release when the report was built with it, as for the funnel.

## 5. The manager-only checks

- **The rule.** Kept exports and scheduled runs of the family are built with `manage=False`, whoever creates or owns them.
  - `report_exports._build` calls `build_report` without `manage`, and the schedule worker builds through it. Both stay that way, and tests pin it.
  - In those files, `sources_without_events` and `forms_with_failed_deliveries` are `permission_unavailable`, without a count.
  - The CSV holds no `source_without_events` or `form_delivery` line, and no source ID.
  - Stale streams (`stale_stream` lines) and link clicks (`links_without_visits`) appear as in the direct CSV.
- **Owners and Admins keep the checks** in the Content to sale tab and in its direct CSV (`_serve` passes `manage` for them).
- **Why.**
  - Every reader of the client sees its exports. A client viewer sees its own and those of the schedules it receives, and recipients may be Members or client viewers.
  - The two checks name sources that only Owners and Admins may list (A7 merge review, "Access and the finance rule").
  - A stored flag with a new visibility rule would be a separate owner decision. This contract adds none.
- **Consequence for comparisons.**
  - A kept export is never byte-equal to a manager's direct CSV. Its revision binds the principal and the `manage` flag, and the two checks differ.
  - A kept export by a reader who manages nothing holds the same lines as that reader's direct CSV of the same days, except `generated_at`.
  - Tests compare line classes accordingly.

## 6. Revocation (D-095 D7, extended)

- **The rule.** When a connection whose provider has a social family (`family_of` in `app/reporting/catalog.py`: Instagram, YouTube and their synthetic stand-ins) is disconnected or purged, `start_disconnect` also revokes the client's content-funnel exports:
  - with the same reason: `disconnection`, or `connection_purged` for an operator purge;
  - in the same transaction, after the connection's own exports;
  - through `revoke_exports`, which gains a keyword `family`. Pending reservations are discarded, as for the connection's own exports.
- **Connections that leave them.** Advertising, form, booking, CRM, payment and store connections, and Instagram public profiles (`instagram_public`, which the funnel never reads), leave content-funnel exports in place.
- **Why.** A content-funnel file names the connection's posts and videos (`content_item` lines with the connection ID) and its streams. A disconnection purges that data, so a kept file must not keep it.
- **A build after the disconnection.**
  - It does not name the connection: the funnel reads only connections that are `active` or `reconnect_required` (`_connections`, `REPORTABLE`).
  - The connection's status and generation are in the report's digest, which `release_check` reads again. A build that spans the disconnection therefore never keeps the connection. Either its release fails with `report_changed`, or its revoked reservation makes the store fail, and `create_export` reserves and builds once more without the connection (`report_changed` after a second failure).
- **Unchanged.**
  - Erasure, client archival and agency offboarding already revoke every export of the client.
  - Manual revocation is unchanged.
  - A disconnection pauses no schedule of the family: the next run reads the remaining connections.

## 7. Limits

Unchanged (D-095):
- at most 50 unexpired exports per client;
- at most 10 active schedules per client, with the family counting with the others;
- 7 days of retention.

## 8. Interface, in English and Arabic

- **`src/api/reports.ts`.**
  - `ReportFamily` gains `content_funnel`.
  - `CsvFamily` and `exportable` go, so every page that offers a CSV also offers Keep export.
- **`src/api/reportDelivery.ts`.** `ExportInput` gains `ContentFunnelExportInput`.
- **`src/features/reports/rules.ts`.** The family joins `families` and `saleValueFamilies` (D-140).
- **Report names and pages.**
  - `reportNameId` names the family ("Content to sale").
  - The export list and the export page describe it.
  - The export page links back to the Content to sale tab of Attribution, on the export's days and model version, without a comparison.
- **Schedule dialog.**
  - It offers the family with the model-version choice and the sale-values choice (D-140).
  - It offers no grouping and no comparison.
  - `reportOf` sends `{family: "content_funnel", group_by: "content", model_version, compare: null}`. The client type generated by openapi-typescript treats a property with a default as present, so the body names the grouping; `content` is the API's own default for the family.
- **Keep export.**
  - `comparesWith` is false for the family, even when the page's address still asks for a comparison (`compare=true` carried from another tab).
  - The Content to sale tab offers Keep export as the funnel tab does.
  - The `AttributionPage.tsx` comment that says the API keeps no export is removed.
- **Messages.** `reports.family.content_funnel`, `reports.name.content_funnel` and `reports.export.openPage.content_funnel` are added, in English and Arabic. A frontend rule test fails for a family without any of them.

## 9. Verification

Each case fails at `1031ac2` and passes at the head; the failing run is recorded. Backend integration runs on disposable PostgreSQL only (`TRACKING_RUN_DB_TESTS=1`, `tracking_foundation_test` at 127.0.0.1:55433).

| Case | What it shows |
|---|---|
| 1 | An Owner's kept export holds the funnel and content lines of the Owner's direct CSV. The world has a quiet source and an unlinked form delivery, so the direct CSV holds `source_without_events` and `form_delivery` lines. The kept file has no such line, no source ID, and both checks `permission_unavailable`. A kept export by an Analyst holds the lines of the Analyst's direct CSV, except `generated_at` |
| 2 | A scheduled run owned by an Owner, with an Analyst and a client viewer as recipients, holds no manager-only line and no source ID |
| 3 | An export by a creator without `finance:read` has no `revenue` amounts or sale values, and a finance-only sale shapes nothing (as A7-01). A member without `finance:read` cannot download a financial export. A recipient who lost `finance:read` is not notified of a run with sale values |
| 4 | A schedule whose owner was demoted pauses with `owner_access_lost`, and nothing is built or sent. With sale values on, an owner who loses `finance:read` between the claim and the build pauses it as well |
| 5 | A comparison (422 `comparison_unsupported`) or another grouping (422) is refused, for an export and for a schedule. An unknown `model_version` gets the same answer as for `funnel` |
| 6 | The 51st unexpired export and the 11th active schedule are refused for this family |
| 7 | Another agency or client can neither list nor download an export, nor schedule the family |
| 8 | An Instagram or a YouTube disconnection revokes content-funnel exports with `disconnection`, and an operator purge with `connection_purged`. A spend connection's disconnection leaves them. Erasure and client archival revoke them |
| 9 | The migration upgrades from `0047`. Its downgrade is refused while an export or a schedule of the family exists, and succeeds after their deletion |
| 10 | The contract snapshot matches the generated document |

**Frontend.**
- Vitest covers the rules (messages for every family), the schedule dialog, the export list and page, and the tab's Keep export.
- Journeys 23 (reports) and 31 (content to sale) run in Chromium and Firefox with `--trace off`, and journey 10 if the layout changes.

**Mutations.** Each mutation is caught by its declared detectors. The rows were declared before the runs; the [evidence](evidence-021-a7-kept-funnel-reports.md) records each result.

| Mutation | Declared detectors |
|---|---|
| The family is missing from the exports check | Cases 1 and 9 |
| The family is missing from the schedules check | Cases 2 and 9 |
| `sale_values_family` left without the family | Cases 3 and 4 (a schedule with sale values), case 9 |
| The downgrade guard removed, or blind to one of the two tables | Case 9 |
| `FAMILY_KEYS` without `group_by` | Case 1 (the stored parameters, the Analyst's revision), case 2 |
| `FAMILY_KEYS` without `model_version` | Cases 1, 2 and 5 |
| `manage` true for a kept export only, then for a scheduled run only | Case 1, then case 2 |
| `finance` always true | Case 3 |
| The disconnection revokes only by connection ID | Case 8 |
| Any connection's stop revokes the family (the provider guard removed) | Case 8 |
| The family revocation revokes every export of the client (the family filter removed) | Case 8 |
| A purge revokes the family with `disconnection` | Case 8 |
| A comparison of the family is accepted (the `periods()` clause removed) | Case 5 |
| Another grouping is accepted by the input model | Case 5 |
| The report email names another report | Case 2 |
| Frontend: the rules leave the family out; sale values are not offered for it | The rules test and the schedule dialog test |
| Frontend: Keep export compares the family | The rules test and the tab's Keep export test |
| Frontend: the schedule form offers a comparison, sends the form's grouping, or offers no model | The schedule dialog test (and the rules test for the grouping) |
| Frontend: the export page opens another tab, or carries its grouping | The export page test |
| Frontend: the tab offers no kept export | The tab's Keep export test |
| Frontend: the family has no report name, or a message is missing in Arabic | The rules test (and the list and export page tests for the name) |

**Commands.**
- `ruff check` and `ruff format --check`;
- the backend unit suite and the full integration suite, in batches if memory is low, each recorded;
- the frontend `typecheck`, `lint`, `api:check` after `api:types`, `test`, `build` and `build:check`;
- the journeys above.

## 10. What this contract does not change

- The A7 read contract, the direct route and its CSV.
- The 016-C visibility rules, limits, retention and revocation reasons (`revoked_reason` gains no value).
- The schedule worker, its pause reasons and its run errors.
- The live providers, the native `tracking_sys` migration and deployment remain separately gated. The owner upgrades `tracking_sys` to `0048` personally, after the merge and a verified backup.
