# Spec 021-A7: content funnel and tracking health, read contract

Prepared: 2026-12-05, Africa/Cairo, on `codex/spec-021a7-content-funnel` from `f1d7dd5`. The branch carries the two 019-A record commits of that base: the approval request and the record of D-136.

Approved by D-122:
- **GP-05:** extend 016 with a coherent content funnel and tracking-health report. It keeps native days, currency, model and window, revisions and explicit coverage, with no second revenue or attribution engine.
- **WA-11:** A7 adds no new tables, and manual content-to-ad mappings come later.

The [Wave A preparation](wave-a-preparation.md) (section 12) and [slice A](slices/021-a-content-to-sale.md) (A7) define the scope. This contract is the "exact report response, pagination and revision consistency" those documents require before code. D-136 (3) allows building it without another request, as long as nothing here changes an approved decision.

Revision 2 (same day, before any code) corrects the first version after a check of the base. It now covers:
- the role restriction of the source-level checks;
- the kinds of ingestion source and the unbounded last-event read;
- one item per content instead of one per stream;
- the CSV lines, so that credit is never repeated;
- the captured and refunded amounts.

Revision 3 (same day, during implementation) makes two refinements, without changing an approved decision:
- `sources_without_events` lists only sources created before the period ends, so that a historical period does not report a source that did not exist yet;
- the connections are selected with the same reportable statuses and providers as the funnel's content pointers, so that every pointer names a connection of the report.

## 1. What the base allows

| Finding on the base | Consequence for this slice |
|---|---|
| Retained exports and schedules pin their report families in the CHECK `valid_family` (migration `0032`, `app/models/report_delivery.py`). Their request bodies accept only the six 016 families | JSON and direct bounded CSV only. An export or schedule of this family is refused (422). Adding it needs a migration, which is a follow-up proposal: amend `valid_family` in an additive migration (recommended), or keep the family out of exports and schedules (alternative) |
| A managed link's redirect stores nothing (005, `app/reporting/funnel.py`) | No click count exists, so the check "links with clicks but no consented visits" is reported `unsupported` with the reason `redirect_clicks_not_stored`. Counting redirects is a privacy and schema decision that is not made here |
| The 008 engine credits leads and sales, not bookings | Bookings per content are `unsupported` (`bookings_not_credited`). The client's bookings received in the period are reported as a client total, without assigning them to content |
| Lead qualification (C2) does not exist yet | `qualified_leads` is `unavailable` with the reason `qualification_not_available` |
| A form delivery that becomes a lead records `applied` with the reason `linked`. A failed one records `invalid`, or `applied` with another reason (a missing, unknown, used or expired reference, a missing consent or an unknown subject). `ignored` marks an event that is not a submission | A form delivery "did not link" when its outcome is `invalid`, or `applied` with a reason other than `linked`. The stored outcomes and reasons are reported as they are, with no new classification |
| Lists of ingestion and integration sources are for Owners and Admins only (`_manager`). Reports admit every `client:read` reader, including client-granted members and read keys. Bookings, connections and the daily event diagnostics are `client:read` | The two source-level checks (`sources_without_events`, `forms_with_failed_deliveries`) are given only to an Owner or Admin user of the agency, under the `can_manage` rule of the connections list. Every other reader receives `permission_unavailable` for both |
| Ingestion sources are of the kinds `browser` and `webhook`. A server event carries an ingest key, not a source | `sources_without_events` covers ingestion sources only. Ingest keys are not covered |
| No index of `collected_events` leads with `source_id` | No "last event" time is read, because it would scan every event of the client for exactly the sources that have none |
| `read_meta` gives one content pointer per stored stream, and a YouTube video has two of them: `videos` and `video_totals` | One item per connection and content ID (section 3) |

## 2. Endpoint

`GET /agencies/{agency_id}/clients/{client_id}/reports/content-funnel`

| Parameter | Rule |
|---|---|
| `start`, `end` | UTC calendar dates, with `end` exclusive and at most 31 days, as in every 016 report |
| `model_version` | Optional. Without it, the client's default version is used, as in the funnel report |
| `page`, `page_size`, `expected_revision` | The 016 rules: a page after the first needs the revision, and a changed revision answers 409 `report_changed` |
| `format` | `json` or `csv` (direct and bounded) |

`compare` is not accepted in this slice; an unknown parameter answers 422, as in 016.

**Access.**
- The family needs `client:read`.
- Two more grants are resolved by the route, bound into the revision and checked again before release:
  - `finance:read` for sale values (D-089 D9);
  - the manager rule for the source-level checks.
- Without `finance:read`, the report reads lead credit only. So a sale shapes no row, item, connection, count, order, page bound, total or CSV line (R016B-02). Every amount, the `revenue` block and the ledger's freshness are then `permission_unavailable`.
- Another agency's owner, an unknown client and an archived client get the 016 refusals.

## 3. Response

The 016 base fields:
- `contract_version`, `family` = `content_funnel`, `client_id`, `period`, `comparison_period` (always null);
- `day_zone` = `UTC`, `basis` = `conversion_date`, `generated_at`, `revision`, `page` and `dependencies`;
- `model_version`, `attribution`, `finance` and `values`, as in the funnel report.

`bases`:

| Measure | Basis |
|---|---|
| visits | `received_date` |
| leads, sales, revenue | `conversion_date` |
| social | `latest_lifetime` |
| bookings | `first_received_date` |

**Rows.** One row per content group of the funnel report grouped by content, with the same keys, order and bound (`MAX_GROUPS`):
- a campaign touch with a content reference;
- campaign touches without one;
- direct;
- unknown.

Each row has `recipient`, `group_ref`, `registered`, `visits`, `leads` and `sales`, exactly as the funnel by content gives them.

Its `content_items` field holds one item per connection and content ID that the funnel's pointers name. Each item has:
- `connection_id`, `provider`, `content_id`;
- `stream`: the content stream whose values the item shows. For Instagram that is `media` or `stories`; for YouTube it is `video_totals`.
- `product_type`;
- `published_at` and `published_date`, with `day_zone`, the provider's day:
  - Instagram: UTC, and publication is the content record's observed time;
  - YouTube: `America/Los_Angeles`, and publication is the `published_at` attribute of the `videos` record.
- `measures`: the latest stored lifetime values, one cell per metric of the content stream in the 016 content catalog. Each cell has `metric`, `unit`, `metric_class`, `value`, `availability`, `reason`, `provisional`, `definition_since`, `observed_at` and `fetched_at`, computed by the same functions as the social report's content cohort rows.

A YouTube video listed without a totals record has its cells `missing` (`no_record`). Native measures are never added across items or providers, and never added to UTC conversion counts.

**Totals** (`totals`) are the funnel's current-period totals: page views, link page views, leads and sales with the ledger net.

**`revenue`.** It needs `finance:read` and an available ledger. It covers the period's sales, read in the same query and on the same basis as the funnel's ledger net: the sale's date, the published ledger generation and each sale's later adjustments. Each currency has these values:

| Value | What it is |
|---|---|
| `captured`, `refunded`, `charged_back`, `reversed`, `corrected` | The ledger's sums of those sales |
| `ledger_net` | The sum of each sale's net, with a negative net counted as zero, as the worker credits it. Chargebacks, reversals, corrections and that floor enter it too, so `captured` − `refunded` is not presented as the net |
| `content_credit` | The credited revenue of the rows that name a content reference |
| `unassigned_credit` | The credited revenue of the other rows: campaign touches without content, direct and unknown |
| `unreconciled` | `ledger_net` − `content_credit` − `unassigned_credit`. When it is not zero, `state` is `difference` and its `reason` is the 016-B reconciliation's: the attribution is behind, or the difference is unexplained |

So the three credit parts add up to the ledger net exactly, in minor units, and a reconciliation difference is never counted as unassigned. When the attribution is not ready or the ledger is unavailable, the block says so (`not_ready`, or `unavailable` with `ledger_unavailable`). It is never zero.

**`stages`.**
- `bookings`. The state is `available` with the count of the client's bookings first received in the period, except merged ones. A client without any source of a booking kind (Cal.com, Calendly, HighLevel or the signed webhook) gets `no_source`. `by_content` is always `unsupported` (`bookings_not_credited`).
- `qualified_leads`: `unavailable`, with the reason `qualification_not_available`.

**`freshness`.**
- `ledger`: with `finance:read`, the ledger state, the time the published ledger was last updated and the time its last evidence was received. Without it, `permission_unavailable`.
- `connections`: each connection that an item names, with its provider, status, day zone and last successful synchronization. For each of its content streams (and YouTube's `videos`), it gives the stream's 016 freshness (`fresh`, `stale` or `never_synced`, against the family's freshness hours), its last successful run and its `complete_through`.

**`health`.** Each check has a `state`, at most 100 `items` and the `total`:

| Check | Readers | Rule |
|---|---|---|
| `sources_without_events` | Owners and Admins | The client's active ingestion sources (`browser` and `webhook`) created before the period ends, with no collected event first received in the period. Each item gives the source's ID and kind |
| `forms_with_failed_deliveries` | Owners and Admins | The client's form sources (Tally, Typeform, ClickFunnels) with at least one delivery received in the period that did not link. Each item gives the source's ID and kind and a count per stored outcome and reason. A linked delivery (`applied`, `linked`) is never counted; `reference_missing` includes ordinary submissions of visitors who were not tracked, so the interface says "did not link", not "failed" |
| `stale_connections` | `client:read` | The client's reportable Instagram and YouTube connections with a content stream (or YouTube's `videos`) whose 016 freshness is not `fresh`. Each item gives the connection, its provider and those streams with their state |
| `links_without_visits` | `client:read` | `unsupported`, with the reason `redirect_clicks_not_stored` |

The checks use the requested period as their window, or the 016 freshness hours for connections: no new threshold is introduced. Items carry no names, because names are on the Owner and Admin lists only.

## 4. Consistency and bounds

- Every input is read once in one REPEATABLE READ, read-only snapshot. That covers the funnel by content, the items' records and publication times, the ledger values, the bookings, the health inputs and the connections' stream states.
- Every new read starts from the funnel's already-filtered pointers or from the client's own sources and connections, never from another credit query.
- The revision binds those inputs, the finance and manager grants, the model version, the provisional items and the freshness states. The release check reads them again in a fresh snapshot and refuses any change (409 `report_changed`), as in 016.
- Records are read only for the items the rows name. The rows are bounded as the funnel's, and the pointers by `MAX_SOURCE_ROWS`. A report over a bound answers 422 `report_too_large`.

## 5. CSV

The CSV follows the funnel's long-form schema of the 016-B families (D-089 D10), unchanged:
- `metadata` lines;
- `total` lines for the totals, the `revenue` block and the stages;
- `status` lines for the health checks, with their counts and, for Owners and Admins, the IDs of their items.

Per row, it has:
- one `tracked_visits` line;
- the row's credit lines once, as the funnel writes them;
- one `content_item` line per item, which carries the item's identity only: connection, content ID, provider, stream and publication time.

The social measures stay in the social report's CSV, so that native lifetime values and UTC conversions never share a line, and no amount is repeated per item.

## 6. Interface

The Attribution page gains a "Content to sale" tab, built from the existing components, in English and Arabic and responsive. It shows:
- each content group with its items, publication date and up to three available measures;
- visits, leads and, with `finance:read`, credited revenue;
- the `revenue` block;
- the stages that are unsupported or unavailable, with their reasons;
- the four health checks, two of which are for Owners and Admins only.

Amounts and measures follow the existing formatting, with Western digits in Arabic (D-083).

## 7. Verification

The matrix: G07, with T01, T07, T08 and T10 (see the [verification matrix](verification-matrix.md)). The acceptance of slice A7:
- two content items share an eligible sale under a model. The sale is USD 100, received through the signed Stripe callback and delivered twice, and is followed by a refund of USD 20. The content credit and the `revenue` block then reconcile to the USD 80 ledger net, never USD 100 or a duplicate;
- missing social history, an absent booking source, unavailable qualification and unassigned revenue are distinct states;
- without `finance:read`, no monetary value reaches the answer, the page bounds or the CSV. Two worlds that differ only by a sale credited to another content give identical answers;
- another agency is refused and leaks nothing.

The shared row fields equal those of the funnel by content. An export or schedule of this family is refused. Each regression must fail before its fix, and a mutation check covers the family's joins and filters.
