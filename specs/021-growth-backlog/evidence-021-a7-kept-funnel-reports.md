# Spec 021 Wave A completion, W2: evidence for the kept and scheduled content-funnel reports

Date: 2026-12-07, Africa/Cairo.

**Authority:**
- D-138 (2), item 4.5 of the [completion request](wave-a-completion.md), approved as recommended.
- D-139 (2026-12-07): the owner deferred A5 and A6.4 beyond Wave A, and W2 started. It is the branch's first commit, documents only.
- D-140 (2026-12-07): the owner's answer to the stop point of the contract, section 2.2. `0048` also widens `ck_report_schedules_sale_values_family`.
- W2 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md) and the W2 prompt of 2026-12-07.
- The [contract](contract-021-a7-kept-funnel-reports.md), written and pushed before any code.

**Branch:** `codex/spec-021a7-kept-funnel-reports`, from `main` at `1031ac2` (PR 50 merged). Migration `0048_kept_funnel_reports`. Its pull request is [PR 51](https://github.com/nebo23/tracking_sys/pull/51).

| Commit | Content |
|---|---|
| `e02e456` | The D-139 record: the deferral of A5 and A6.4 and the start of W2, in the decisions, `AGENTS.md`, the tracker, the completion record and the Wave A prompt (documents only) |
| `52824d8` | The contract. It covers the migration and its downgrade guard, the stored parameters, the finance and manager-check rules, revocation, limits, the interface and the verification |
| `ba78e97` | D-140: the owner's answer on sale values in schedules of the family, in the decisions, `AGENTS.md` and the contract |
| `9e24d81` | Backend. It adds migration `0048`, the family in `FAMILIES` and `FAMILY_KEYS`, the parameter models, the comparison refusal, the family revocation and the email wording. It also regenerates the OpenAPI snapshot, moves the migration pins and adds the integration cases |
| `e621d85` | Frontend. It adds Keep export and schedules of Content to sale, the names in English and Arabic, the client types, the unit cases and journey 31. The contract gains the schedule body's grouping and the full mutation table |
| `8a3e2c3` | W2-05 also sends the schedule dialog's exact body to the API |
| `245940f` | This evidence, the tracker's A7 row and status, and W2 marked done in the Wave A prompt |
| `d81352a` | Two comments that still called the family direct-CSV only, in `app/api/reports.py` and `app/services/reporting.py`, and these records refined. Pull request 51 opened at this head |
| The commit that adds this row | Pull request 51 named here, in the tracker and in the Wave A prompt |

## 1. What changed

| Change | Files |
|---|---|
| Migration `0048_kept_funnel_reports`:<br>• `ck_report_exports_valid_family` and `ck_report_schedules_valid_family` accept `content_funnel`;<br>• `ck_report_schedules_sale_values_family` becomes `NOT sale_values OR family IN ('attribution', 'funnel', 'content_funnel')` (D-140);<br>• the constraint names stay.<br>The downgrade runs online only and locks both tables `IN ACCESS EXCLUSIVE MODE`. While any row of either table holds the family, whatever its status, it refuses with "Refuse to remove stored content-funnel reports; use a forward fix.". Otherwise it restores the three `0032` checks | `backend/migrations/versions/0048_kept_funnel_reports.py`, `backend/app/models/report_delivery.py` |
| Stored parameters: `FAMILY_KEYS["content_funnel"] = ("group_by", "model_version")`. A kept export or schedule stores `{"compare": false, "group_by": "content", "model_version": ...}` and rebuilds exactly the direct route's query | `backend/app/services/report_exports.py` |
| `ContentFunnelParameters` and `ContentFunnelExportInput` join the schedule and export unions:<br>• `group_by` accepts only `content`, its default;<br>• the model accepts `compare`, but `ReportQuery.periods()` refuses it with `422 comparison_unsupported`, as for a content cohort | `backend/app/api/report_delivery.py`, `backend/app/services/reporting.py` |
| Revocation: a connection whose provider has a social family may stop by disconnection or by operator purge. `start_disconnect` then also revokes the client's content-funnel exports, with the same reason and in the same transaction. `revoke_exports` gains the keyword `family` | `backend/app/services/connectors.py`, `backend/app/services/report_exports.py` |
| The report-ready email names the family "Content to sale" | `backend/app/services/mail.py` |
| The contract snapshot. It adds `ContentFunnelParameters` and `ContentFunnelExportInput`, and changes:<br>• the export input union of `POST .../report-exports`;<br>• the `family` enum of `ReportExportView`;<br>• the report unions of `ScheduleInput` and `ScheduleChangeInput`.<br>Nothing else changes | `contracts/openapi.json` |
| Interface:<br>• Keep export on the Content to sale tab of Attribution, as on the funnel tab;<br>• the family in Reports' schedule dialog, with the model version and sale values and without grouping or comparison;<br>• its name on the export list and the export page;<br>• the link that opens the tab again on the export's days and model.<br>`CsvFamily` and `exportable` are removed, so every page that offers a CSV also offers Keep export | `frontend/src/api/reports.ts`, `reportDelivery.ts`, `schema.d.ts`, `frontend/src/features/analyze/shared.tsx`, `frontend/src/features/attribution/AttributionPage.tsx`, `frontend/src/features/reports/rules.ts`, `describe.tsx`, `ExportPage.tsx`, `SaveExport.tsx`, `ScheduleDialog.tsx`, `frontend/src/i18n/en.json`, `ar.json` |
| Tests:<br>• `test_kept_funnel_reports.py` (new);<br>• `test_a7_05` of `test_content_funnel_reports.py`, which pinned the refusal and now pins the acceptance;<br>• the head pins of ten migration, export and provider modules, moved to `0048`;<br>• the frontend unit modules and journey 31 | `backend/tests/integration/`, `frontend/tests/unit/lib/reportRules.test.ts`, `frontend/tests/unit/features/reports.test.tsx`, `attribution.test.tsx`, `frontend/tests/browser/31-content-sale.spec.ts` |
| Documents | `docs/planning/decisions.md`, `AGENTS.md`, the tracker, the completion record, the Wave A prompt, the contract and this evidence |

No table, column, index, grant, setting, dependency or provider call is added. The 016-C visibility rules, limits, retention and revocation reasons are unchanged. The native `tracking_sys` needs the owner's upgrade to `0048` after the merge and a verified backup.

## 2. The rules and their reasons

**The manager-only checks (contract section 5).** Kept exports and scheduled runs of the family are built with `manage=False`, whoever creates or owns them:
- `sources_without_events` and `forms_with_failed_deliveries` are `permission_unavailable`, without a count;
- the file holds no `source_without_events` or `form_delivery` line and no source ID.

Owners and Admins keep both checks in the tab and its direct CSV.

The reasons:
- every reader of the client sees its exports;
- schedule recipients may be Members or client viewers;
- the two checks name sources that only Owners and Admins may list ([A7 merge review](merge-review-021-a7-content-funnel.md)).

A stored flag with a new visibility rule would be a separate owner decision, which W2 does not add. As a result, a kept export is never byte-equal to a manager's direct CSV. A kept export by a reader who manages nothing equals that reader's direct CSV under the same revision (W2-01).

**Revocation (contract section 6).** The disconnection or purge of a social connection revokes the client's content-funnel exports, with `disconnection` or `connection_purged`. The following connections leave them:
- advertising, form, booking, CRM, payment and store connections;
- Instagram public profiles.

The reasons:
- a content-funnel file names the connection's posts and videos (`content_item` lines with the connection ID) and its streams;
- a disconnection purges that data, so a kept file must not keep it;
- 016-C revokes by `connection_id`, which this family never stores, because it spans every social connection of the client.

The social providers are those with a family in `family_of` (`app/reporting/catalog.py`). That is the set of the A7 report's `SOCIAL_PROVIDERS`, since both derive from the catalog's `FAMILIES`, not from the export families of `app/models/report_delivery.py`.

**Finance (contract section 4, D-140).** The 016-C rules apply unchanged.
- A kept export holds the `revenue` block and the sale values exactly when its creator holds `finance:read`. Only finance readers list, read or download it.
- A schedule holds sale values only when its owner chose them. The owner must then hold `finance:read` at run time, or the schedule pauses with `owner_access_lost`. A recipient without `finance:read` is skipped.

## 3. Regressions at the base

**Backend.** The base checkout was `git archive 1031ac2`, with the head's `test_kept_funnel_reports.py` and `contracts/openapi.json` copied in. It ran on the disposable database, downgraded to `0047_crm_deal_keys`, the base's head. Every case failed, 10 in all, in 23.42 s:
- W2-01 to W2-04, W2-07 and W2-08 fail at their first creation of the family. They get `422 validation_failed` instead of `201`, since the base's input models have no `content_funnel` variant. The base run therefore proves the refusal, and the mutants (section 4) cover the later assertions;
- W2-05 gets `validation_failed` instead of `comparison_unsupported` for the comparison;
- W2-06 gets `422` instead of `409 export_limit_reached`;
- W2-09 finds the database at `0047_crm_deal_keys` instead of `0048_kept_funnel_reports`;
- the contract snapshot test fails, since the base's routes do not produce the head's snapshot.

**Frontend.** The base checkout was `git archive 1031ac2` of `frontend`, `backend/app`, `contracts` and `docs/design`, with the head's three unit modules copied in. It used the same installed packages, since the lockfile is unchanged. 8 of the 39 cases failed and 31 passed:
- `reportRules.test.ts`, 4 of 9 cases:
  - the family has no name (`reports.name.content_funnel` is undefined);
  - sale values are offered only for `attribution` and `funnel`;
  - Keep export compares the family;
  - the schedule body of the family is undefined;
- `reports.test.tsx`, the 3 new cases of 18:
  - no export row named Content to sale;
  - no export page heading;
  - no Content to sale option in the schedule dialog;
- `attribution.test.tsx`, the changed case of 12: the tab draws no "Save as export" button.

At the head, all of them pass. Two parts were not run at the base:
- the assertion that `8a3e2c3` adds to W2-05, which comes after that case's first failure at the base;
- the head's `test_a7_05` of `test_content_funnel_reports.py`. It asserts the creations that the base refuses with 422, the refusal that the base's own `test_a7_05` pins.

## 4. Cases and mutants

| Contract rule | Cases |
|---|---|
| A kept export of the family:<br>• holds the direct CSV's lines without the two manager checks or any source ID, even for its Owner;<br>• stores exactly the stored keys as its parameters;<br>• downloads under the direct CSV's file name (`report-content-funnel.csv`).<br>An Analyst's kept file equals the Analyst's own direct CSV under the export's revision | W2-01 (case 1) |
| A scheduled run owned by an Owner, with an Analyst and a client viewer among its recipients, holds no manager check or source ID for any of them. The email names "Content to sale" | W2-02 (case 2) |
| Finance:<br>• without `finance:read`, the file holds no revenue block and no sale value;<br>• a sale that only finance readers see shapes nothing, as A7-01 requires;<br>• a financial export is hidden from a reader without `finance:read`, and its download is refused;<br>• a recipient who lost `finance:read` is skipped by a run with sale values | W2-03 (case 3) |
| A demoted schedule owner pauses the schedule with `owner_access_lost`, and nothing is built or sent. With sale values on, an owner who loses `finance:read` between the claim and the build pauses it as well. A schedule without sale values is built | W2-04 (case 4) |
| Refusals at export and at schedule:<br>• a comparison gets `422 comparison_unsupported`;<br>• another grouping, a view or a connection ID gets `422 validation_failed`.<br>An unknown model version gets exactly the funnel's answers: `403` at export, and the same run outcome for a schedule. A schedule of the family may choose sale values (D-140). The schedule dialog's exact body is stored as the defaults | W2-05 (case 5) |
| When they are of this family, the 51st unexpired export gets `409 export_limit_reached` and the 11th active schedule gets `409 schedule_limit_reached` | W2-06 (case 6) |
| Another agency's Owner can neither list, read, download, create nor schedule them. Another client of the same agency can neither list nor open them. Agency B's own exports stay its own | W2-07 (case 7) |
| Revocation:<br>• an advertising disconnection leaves them;<br>• an Instagram disconnection revokes them (`disconnection`) and leaves a funnel export;<br>• a YouTube operator purge revokes them (`connection_purged`);<br>• an erasure and the client's archival revoke them (`erasure`, `client_archived`).<br>A schedule of the family stays active after a disconnection | W2-08 (case 8) |
| The migration:<br>• at the head, the three checks hold the family;<br>• the downgrade refuses with the guard's message while an export, then a schedule, of the family exists;<br>• once they are deleted, it restores the three checks, which refuse the family;<br>• the upgrade from `0047` accepts the family again | W2-09 (case 9) |
| The contract snapshot | `tests/test_contract.py` (case 10) |
| The direct route still refuses `compare` as `unknown_parameter` | The existing case at line 595 of `test_content_funnel_reports.py` |
| A7-05: the family is kept and scheduled | `test_a7_05` of `test_content_funnel_reports.py` |
| The frontend rules:<br>• every family in the API's `FAMILIES` is offered and named in English and Arabic, with "Content to sale" equal to the tab's name;<br>• sale values follow the API's check (D-140);<br>• Keep export never compares the family, even when the address asks for a comparison;<br>• the family has a schedule body | `reportRules.test.ts` |
| Reports:<br>• the export list names the family;<br>• the export page opens the tab again on the export's days and model, without a comparison or a grouping;<br>• the schedule dialog offers it with a model version and sale values, and sends `{family: "content_funnel", group_by: "content", model_version, compare: null}` | The three new cases of `reports.test.tsx` |
| The tab is read and kept without a comparison, even while the address asks for one | The changed case of `attribution.test.tsx` |
| In the browser:<br>• the Owner's direct CSV holds both checks;<br>• the kept file holds the post and its `content_item` line, no check line, and `permission_unavailable`;<br>• the export page opens the tab again on the export's days, without a comparison | Journey 31 |

The mutants are in `mutants_w2.py`, and each had its detectors declared before the run. Both baselines were clean:
- 9 backend cases (`test_kept_funnel_reports.py`);
- 39 frontend cases (`reportRules.test.ts`, `reports.test.tsx`, `attribution.test.tsx`).

A mutant counts only when a declared detector fails. Every mutated source was written back and checked by SHA-256. The migration mutants downgraded the disposable database to `0047` with the original file before and after their run, so that the fixture applied the mutated `0048`. After `8a3e2c3` changed W2-05, the backend baseline and the three mutants that W2-05 detects (W2-8, W2-16 and W2-17) ran again and were caught again.

29 of 29 were caught:

| Mutant | Declared detectors that failed |
|---|---|
| W2-1, the exports check lacks the family | W2-01, W2-09 |
| W2-2, the schedules check lacks the family | W2-02, W2-09 |
| W2-3, `sale_values_family` left without the family | W2-03, W2-04, W2-09 |
| W2-4, the downgrade guard removed | W2-09 |
| W2-5, the guard ignores stored exports | W2-09 |
| W2-6, the guard ignores stored schedules | W2-09 |
| W2-7, `FAMILY_KEYS` without `group_by` | W2-01, W2-02 |
| W2-8, `FAMILY_KEYS` without `model_version` | W2-01, W2-02, W2-05 |
| W2-9, a kept export is built with the manager checks | W2-01 |
| W2-10, a scheduled run is built with the manager checks | W2-02 |
| W2-11, `finance` always true | W2-03 |
| W2-12, the disconnection revokes only by connection ID | W2-08 |
| W2-13, any connection's stop revokes the family | W2-08 |
| W2-14, the family revocation revokes every export of the client | W2-08 |
| W2-15, a purge revokes the family as a disconnection | W2-08 |
| W2-16, a comparison of the family is accepted | W2-05 |
| W2-17, another grouping is accepted | W2-05 |
| W2-18, the email names another report | W2-02 |
| W2-F1, the rules leave the family out | The rules case "offer every family the API keeps and schedules", and the dialog case |
| W2-F2, sale values are not offered for the family | The rules case "need financial access as the API does", and the dialog case |
| W2-F3, Keep export compares the family | The rules case "is the page's report, compared only where the API allows it", and the tab case |
| W2-F4, the schedule form offers a comparison of the family | The dialog case |
| W2-F5, the schedule sends the form's grouping | The rules case "carries the choices of the schedule form, without days", and the dialog case |
| W2-F6, the schedule form offers no model for the family | The dialog case |
| W2-F7, the export page opens another tab | The export page case |
| W2-F8, the export page carries its grouping to the tab | The export page case |
| W2-F9, the tab offers no kept export | The tab case |
| W2-F10, the family has no report name | The export list case, the rules case and the export page case |
| W2-F11, the open-page message is missing in Arabic | The rules case |

**How the guard mutants were caught.** Without the guard (W2-4), or with a guard blind to one table (W2-5, W2-6), the downgrade still fails. PostgreSQL refuses to restore the narrower check while a row of the family exists, and the transaction rolls back. The violation is on `ck_report_exports_valid_family`, or on `ck_report_schedules_sale_values_family` for the schedule row, which has sale values. W2-09 catches these mutants because it expects the guard's own `RuntimeError` and message, not because data would be lost. The guard refuses under both locks before any constraint is dropped, with a message that names the forward fix.

## 5. Checks run on this workstation

The integration modules ran against the disposable PostgreSQL `tracking-w2-test` (image `postgres:18.6-bookworm`) on 127.0.0.1:55433. The database was created empty for the full suite. The browser journeys ran on their own disposable stack `tracking-e2e-h1` (56464, 8040, 5213) with Playwright 1.64.1. Python is 3.12.4 and Node is 24.17.0.

| Check | Result |
|---|---|
| Backend `ruff check` and `ruff format --check`, at `e621d85` and again at the head | Passed (460 files) |
| Backend unit suite (`-m "not integration"`), at `e621d85` and again at the head | 1,462 passed |
| Full backend integration suite at `e621d85`: 1,070 cases in 11 foreground batches of at most 110, on one disposable database | **1,057 passed, 0 failed, 13 skipped:**<br>• 10 opt-in measurement cases, skipped by design: BV19 (3), AV16 (3), T18, the 006/007 review measurement R0607-11, W1-06 and W4-12;<br>• the 3 browser journeys of the tracker, which need the browser flag and the tracker package's Playwright |
| The tracker's 3 browser journeys, with the browser flag and the tracker package's Playwright 1.64.1 | 3 passed |
| `test_kept_funnel_reports.py` and the contract snapshot test at `8a3e2c3` | 10 passed |
| The contract snapshot test at the head, after the two comment changes | 1 passed |
| OpenAPI snapshot, generated again | The semantic diff adds `ContentFunnelParameters` and `ContentFunnelExportInput`. It changes the export input union of `POST .../report-exports`, `ReportExportView`, `ScheduleInput` and `ScheduleChangeInput`, and nothing else |
| Frontend `typecheck`, `lint`, then `api:types` and `api:check`, at `e621d85` | Passed. The regenerated types equal the committed `schema.d.ts` and match `contracts/openapi.json` |
| Frontend unit suite, at `e621d85` | 45 files, 900 tests passed |
| Frontend `build` and `build:check`, at `e621d85` | Passed: 164 files, 3,540 KiB. The build gives only the existing chunk-size warning. The bundle check found no secret, key, token or backend setting |
| Journeys 23 (reports) and 31 (content to sale), `--trace off` | Chromium 2 of 2, Firefox 2 of 2 |
| Journey 10 (accessibility), `--trace off`, because the Content to sale tab gained Keep export | Chromium 22 of 22. Firefox in three runs: English 10 of 10, phone 2 of 2 and Arabic 9 of 10. The failed Arabic case passed when it ran again alone (section 7) |
| Mutation check | 29 of 29 caught (section 4) |

**The tested tree.** The full integration suite, the unit suite, `ruff` and the frontend checks ran at `e621d85`. The journeys and the mutation runs ran on the working tree that `e621d85` then committed. After journey 31's last edit, only the mutation runner touched those files, and it wrote each one back and checked it by SHA-256. `e621d85` changes no backend file or contract after `9e24d81`. After the full suite, `8a3e2c3` changed `test_kept_funnel_reports.py`, which ran again. The next code change touches only two comments in `app/api/reports.py` and `app/services/reporting.py`; `ruff`, the unit suite and the contract snapshot test ran again at the head. The other later commits change documents only.

## 6. Not run here, and why

- **Journey 31's new step at the base** was not run. It looks for a Keep export button that the base does not draw on the Content to sale tab, and the unit cases prove that failure at the base.
- **The 10 opt-in measurements** were not run. W2 adds no index and no report read: a kept or scheduled build calls the A7 report builder that the direct route calls, and A7's quiet-sources read was measured on 2026-12-06 ([evidence](evidence-021-wave-a-completion.md), section 3). The only new statement is the revocation's update of the client's pending and ready content-funnel exports, in the transaction that already revokes the connection's own exports.
- **No live check and no native migration.** W2 calls no provider. The owner upgrades `tracking_sys` to `0048` personally, after the merge and a verified backup. Nothing here ran against it.

## 7. Notes

- **Journey 10 in Firefox, Arabic: one intermittent failure.** In "ar, light, the workspace has no serious accessibility finding", the step at lines 271 to 273 of `10-accessibility.spec.ts` presses Escape twice after opening the role list of the invite dialog. The dialog then stayed visible for the 10-second wait. The case passed when it ran again alone. W2 changes neither that journey nor the team pages (`git diff 1031ac2 HEAD` of both is empty). The second Escape probably arrives before the list has closed. This is recorded as a follow-up for the intermittent-test list, and nothing was changed here.
- **The schedule body names the grouping.** openapi-typescript 7.13.0 types a property with a default as present, so the generated `ContentFunnelParameters` requires `group_by`. The dialog therefore sends `group_by: "content"`, the API's own default. The API accepts the body with or without it: W2-02 sends only the family, and W2-05 sends the dialog's body.
- **The kept file differs from the manager's view on purpose.** An Owner who downloads a kept export finds the two checks as `permission_unavailable`, while the tab shows the Owner the counts (contract section 5). W2-01 and journey 31 check both sides.
- **The direct route keeps its own refusal.** `compare` on `GET .../reports/content-funnel` is still refused as `unknown_parameter` before any query is built. Only kept exports and schedules reach `periods()`, which answers `comparison_unsupported`.
