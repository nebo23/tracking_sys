# Spec 021-A7: merge review of pull request 44

Date: 2026-12-05, Africa/Cairo.

**Authority:**
- D-131: Claude reviews and merges every Spec 021 pull request as soon as the review confirms it. The two-hourly check found this pull request open.
- D-136: the owner's instruction to complete every selected Spec 021 unit. The implementing model built A7 under it and does not merge it.

**Reviewed head:** `1ac01a7`, [PR 44](https://github.com/nebo23/tracking_sys/pull/44): A7, the content funnel and tracking health (D-122 GP-05, WA-11).

**Base:** the branch starts from `main` at `28746d5`, which was still the head of `main` during the review, so the checks ran on the tree that lands on `main`, apart from this record. The branch also carries the two 019-A record commits of that base: the 019-A approval request and the record of D-136. [PR 43](https://github.com/nebo23/tracking_sys/pull/43) carries the same two commits. This merge brings them to `main`; it approves nothing beyond what D-136 records, and PR 43 stays open for the owner's review (D-136 (2)).

**Status:** no blocking defect. PR 44 merges with this record. O-2 is a decision for the owner later; O-3 and O-4 are follow-ups (section 3).

## 1. Scope and method

A7 was read against GP-05 and WA-11 (D-122), section 12 of the [Wave A preparation](wave-a-preparation.md) and the [read contract](contract-021-a7-content-funnel.md), revision 3. The files read:
- the route, its parameters and its schemas (`app/api/reports.py`), and the family's place in `app/services/reporting.py`;
- the service `app/services/content_funnel_reports.py` and the assembly `app/reporting/content_funnel.py`;
- the direct CSV (`app/reporting/credit_csv.py`) and the social cell rules shared with the content cohort (`app/reporting/social.py`);
- the Content to sale tab, its query and CSV choice, the reason maps and the messages in English and Arabic;
- the integration module `test_content_funnel_reports.py` (A7-01 to A7-07), the frontend tests and the [evidence](evidence-021-a7-content-funnel.md).

### Access and the finance rule

- The family needs `client:read`. Sale values need `finance:read` as well, resolved by the route, bound into the revision and checked again before release, as in the 016-B funnel.
- The two source-level checks use the connections list's `can_manage` rule: a signed-in Owner or Admin of the agency. A read key or another member gets `permission_unavailable` for both. A report built with them is released only while the rule still holds (`release_check`), and test A7-04 demotes an Admin before the release, who then gets 403.
- Without `finance:read`, every new read starts from the funnel's finance-filtered pointers or from the client's own sources and connections (R016B-02). The connection list, the bookings and the health inputs do not depend on sales. So a sale the reader may not see shapes no item, connection, count or bound. Test A7-01 compares two worlds that differ only by such a sale, in JSON and CSV.
- No source name reaches the answer. Source IDs reach Owners and Admins only.

### Revenue

- The ledger sums of the `revenue` block use the filters of the funnel's `read_ledger`: the agency, the client, the published ledger generation, and the sale's effective time within the period. Since the family has no comparison, both reads cover the same instants.
- Content credit is the credited revenue of campaign rows that name a content reference; the other rows are other credit. The difference is the ledger net minus both, so the three parts add up to the net exactly, in minor units. A difference keeps the 016-B reason (`attribution_*` or `unexplained_difference`) and is never counted as other credit.
- Each currency is reconciled on its own. A currency with two exponents answers 409, as in 016-B.
- Without an attribution version, or while the store is not ready, the block is `not_ready`. With an unavailable ledger it is `unavailable`. A client without any revenue evidence gets an empty list, which the tab shows as no verified sale. The block never shows 0 in place of a state.

### Items, stages and health

- One item per connection and content ID that the pointers name, with that connection's current generation only.
  - A YouTube video's publication comes from its `videos` record on the America/Los_Angeles day, and a video without its totals record has cells `missing` (`no_record`).
  - An Instagram item's publication is the record's observed time on the UTC day, as in the social report.
  - Cells come from the functions the content cohort rows now share. Values are never added across items or providers.
- Every pointer names a connection of the report: both reads use the same reportable statuses, providers and generation.
- Bookings are a client total of bookings first received in the period, excluding merged ones. A client without any booking source gets `no_source`. Bookings by content are `unsupported`, and qualified leads are `unavailable`.
- The quiet-sources check covers active ingestion sources created before the period ends, without an event first received in the period. A historical period lists no later source (A7-04).
- The form check counts a form delivery of the period that was `invalid`, or `applied` without `linked`. Each reason that the Tally, Typeform and ClickFunnels intake and the reference redemption record has its sentence in both languages:
  - `reference_missing`, `reference_unknown`, `reference_used`, `reference_expired`;
  - `consent_missing`, `subject_unknown`;
  - `form_mismatch`, `invalid_submission`.
- Stale connections use the 016 freshness hours. Link clicks are `unsupported` (`redirect_clicks_not_stored`), because a redirect stores nothing (005).

### Bounds, revision and delivery

- The bounds:
  - at most 200 reportable social connections;
  - the content pointers within `MAX_SOURCE_ROWS`;
  - the rows within the funnel's bound;
  - the CSV within the builder's row bound.

  Past a bound, the report answers 422.
- One REPEATABLE READ snapshot serves the funnel and every new input. The revision binds the grants, the inputs, the provisional items and the stream freshness, and the release reads them again (409 `report_changed`).
- JSON and direct CSV only. Kept exports and schedules refuse the family with 422, because migration `0032` pins their six families. No migration, table or dependency is added.

### Interface and messages

- The Content to sale tab never sends a comparison, and its CSV is direct only: Save as export is not offered for this family.
- Sale values without financial access are named as needing it, and the two source-level checks as being for Owners and Admins.
- Every value passed to a message in the changed screens was compared with the English and Arabic placeholders. Result: 68 messages, no mismatch. Every message ID built at run time exists in both languages: the source and form kinds, the reasons, and the shared revenue field names.

## 2. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements, which this pull request does not change;
- the pinned PostgreSQL 18.6 image as the disposable `tracking_foundation_test`, with synthetic secrets and the repository's role script. Docker Hub's anonymous pull limit was reached, so the image was pulled through Google's Docker Hub mirror (`mirror.gcr.io`) at the same pinned digest;
- the frontend packages from their lockfile under Node 24.

Nothing contacted a provider, and no native database was used.

| Check | Result at `1ac01a7` |
|---|---|
| Ruff check and format | Passed (448 files) |
| Backend unit suite | 1,368 passed |
| Backend integration suite | 1,013 passed, 11 skipped, 1 failed (O-1), in 34 minutes |
| Frontend unit suite | 870 of 870 passed, A1-11 included |
| Typecheck, lint, `api:check` | Passed |
| Build and bundle check | Passed, with the existing chunk-size warning only; no secret in the build |

Not run here:
- The browser journeys: 31 (content to sale, with axe-core), 10, 20, 21 and 23. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran them in Chromium and Firefox ([evidence](evidence-021-a7-content-funnel.md), section 3).
- The mutation checks: 16 of 16 backend and 6 of 6 frontend mutants caught, as recorded in the evidence.

## 3. Observations

- **O-1, environment-only failure.** `test_a_real_archive_of_the_migrated_database_is_verified` fails here because this container's `pg_dump` is 16.15 and the server is 18.6. It passes with a PostgreSQL 18 client.
- **O-2, kept exports and schedules of this family.** They need an owner decision, as the evidence proposes:
  - recommended: an additive migration that amends `valid_family`, with the export's and the schedule's finance rules applied to this family;
  - alternative: keep the family out of kept exports and schedules.

  Nothing in this unit depends on the choice.
- **O-3, the intermittent 503 of journey 20.** The evidence records one 503 on the Overview's net revenue figure in five Chromium runs. This review agrees that A7 does not change that path: the manager check in `_serve` runs only for this family, and the release recheck only when a report was built with it. If it recurs, it joins the intermittent-test follow-ups of T.F.
- **O-4, the quiet-sources read at scale.** The check reads the source of every event of the client first received in the period, through the index on `client_id` and `first_received_at`. It does so twice per answer: when the report is built and again at release. At the default plan's 100,000 events a month this is bounded, but it was not measured. If a measurement shows it slow, an index that leads with the source needs a migration and its own decision.

## 4. After the merge

- There is no migration. The owner's native `tracking_sys` needs no upgrade for this unit, and no provider or live check is involved.
- The tab reads the existing reports' data. After updating the local checkout to `main`, the owner can see it on the Attribution page.
- Bookings per content, qualified leads (C2) and link clicks stay outside this unit, as the contract states.
