# Spec 021-A7: content funnel and tracking health, read contract

Prepared: 2026-12-05, Africa/Cairo, on `codex/spec-021a7-content-funnel` from `f1d7dd5`. The branch carries the two 019-A record commits of that base: the approval request and the record of D-136.

Approved by D-122:
- **GP-05:** extend 016 with a coherent content funnel and tracking-health report. It keeps native days, currency, model and window, revisions and explicit coverage, with no second revenue or attribution engine.
- **WA-11:** A7 adds no new tables, and manual content-to-ad mappings come later.

The [Wave A preparation](wave-a-preparation.md) (section 12) and [slice A](slices/021-a-content-to-sale.md) (A7) define the scope. This contract is the "exact report response, pagination and revision consistency" those documents require before code. D-136 (3) allows building it without another request, as long as nothing here changes an approved decision.

## 1. What the base allows

| Finding on the base | Consequence for this slice |
|---|---|
| Retained exports and schedules pin their report families in the CHECK `valid_family` (migration `0032`, `app/models/report_delivery.py`) | JSON and direct bounded CSV only. A retained export or schedule of this family needs a migration. That is a follow-up proposal: amend `valid_family` in an additive migration (recommended), or keep the family out of exports and schedules (alternative) |
| A managed link's redirect stores nothing (005, `app/reporting/funnel.py`) | No click count exists, so the check "links with clicks but no consented visits" is reported `unsupported` with the reason `redirect_clicks_not_stored`. Counting redirects is a privacy and schema decision that is not made here |
| The 008 engine credits leads and sales, not bookings | Bookings per content are `unsupported` (`bookings_not_credited`). The client's bookings received in the period are reported as a client total, without assigning them to content |
| Lead qualification (C2) does not exist yet | `qualified_leads` is `unavailable` with the reason `qualification_not_available` |
| A form delivery that becomes a lead records `applied` with the reason `linked` | A form delivery "did not link" when its outcome is `invalid`, or `applied` with any other reason. The stored reasons are reported as they are, with no new classification |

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
- The family needs `client:read`. Sale values need `finance:read`, which is resolved by the route, bound into the revision and checked again before release, as in the funnel report (D-089 D9).
- Without `finance:read`, the report reads lead credit only. So a sale shapes no row, count, order, page bound, total or CSV line (R016B-02). The `unassigned` block and every amount are then `permission_unavailable`.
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

Each row has:
- `recipient`, `group_ref` and `registered`, as in the funnel;
- `visits`, `leads` and `sales`, exactly as the funnel computes them;
- `content_items`: each synchronized item that the group's content reference names, as in the funnel, extended with:
  - `product_type`;
  - `published_at`, `published_date` and `day_zone`: the item's native day, UTC for Instagram and `America/Los_Angeles` for YouTube;
  - `measures`: the item's latest stored lifetime values, one cell per metric of the provider's content catalog. Each cell has `stream`, `metric`, `unit`, `metric_class`, `value`, `availability`, `reason`, `provisional`, `definition_since`, `observed_at` and `fetched_at`, computed by the 016 social rules.

  An item without a stored record has its cells `missing`. Native measures are never added across items or providers, and never added to UTC conversion counts.

**Totals** (`totals`) are the funnel's current-period totals: page views, link page views, leads and sales with the ledger net.

**`unassigned`.** It needs `finance:read` and an available ledger. Each currency has:
- `ledger_net`: the verified net of the period's sales, on the funnel's and the reconciliation's basis: the sale's date, net of its later refunds, with a negative net counted as zero.
- `content_credit`: the credited revenue of the rows that name a content reference.
- `unassigned_credit`: the credited revenue of the other rows, meaning campaign touches without content, direct and unknown.
- `unreconciled` = `ledger_net` − `content_credit` − `unassigned_credit`. When it is not zero, its `reason` comes from the 016-B reconciliation: the attribution is behind, or the difference is unexplained.

So the three parts add up to the ledger net exactly, in minor units, and a reconciliation difference is never counted as unassigned. When the attribution is not ready, or the ledger is unavailable, the block says so (`not_ready`, or the ledger state). It is never zero.

**`stages`.**
- `bookings`: `available` with the count of the client's bookings first received in the period (any booking source), or `no_source` when the client has no booking source. `by_content` is always `unsupported` (`bookings_not_credited`).
- `qualified_leads`: `unavailable`, with the reason `qualification_not_available`.

**`freshness`.**
- `ledger`: the ledger state of the funnel.
- `connections`: each reportable social connection that a row names, with its provider, status, day zone, last successful synchronization, and each content stream's freshness and `complete_through` (016 rules).

**`health`.** Each check has a `state`, its `items` (at most 100) and `total`:

| Check | Rule |
|---|---|
| `sources_without_events` | The client's active website or server ingestion sources with no collected event received in the period, each with its last received event time over all time (or null) |
| `forms_with_failed_deliveries` | The client's form sources (Tally, Typeform, ClickFunnels) with at least one delivery in the period that did not link, each with its count per stored outcome and reason |
| `stale_connections` | The client's reportable social connections with a content stream whose 016 freshness is `stale` or not yet synchronized |
| `links_without_visits` | `unsupported`, with the reason `redirect_clicks_not_stored` |

The checks use the requested period as their window: no new threshold is introduced.

## 4. Consistency and bounds

- Every input is read once in one REPEATABLE READ, read-only snapshot. That covers the stored credit, visits and ledger of the funnel by content, the content items' records and publication times, the bookings count, the health inputs and the connections' stream states.
- The revision binds those inputs, the finance flag and the model version. The release check reads them again in a fresh snapshot and refuses any change (409 `report_changed`), as in 016.
- Records are read only for items the rows name. The rows are bounded as the funnel's, and the records by `MAX_SOURCE_ROWS`. A report over a bound answers 422 `report_too_large`.

## 5. CSV

One line per row, item and currency, with:
- the row's `recipient`, `group_ref` and `registered`;
- the item's connection, provider, stream, content ID, product type, publication date and day zone;
- visits, credited leads and lead conversions;
- with `finance:read`, the currency's credited revenue, credited sales and sale conversions.

The social measures stay in the social report's CSV, so that native lifetime values and UTC conversions never share a column. A row without items or sales still has one line.

## 6. Interface

The Attribution page gains a "Content to sale" tab, built from the existing components, in English and Arabic and responsive. It shows:
- each content group with its items, publication date and up to three available measures;
- visits, leads and, with `finance:read`, credited revenue;
- the `unassigned` amount;
- the stages that are unsupported or unavailable, with their reasons;
- the four health checks.

Amounts and measures follow the existing formatting, with Western digits in Arabic (D-083).

## 7. Verification

The matrix: G07, with T01, T07, T08 and T10 (see the [verification matrix](verification-matrix.md)). The acceptance of slice A7:
- two content items share an eligible sale under a model, and after a USD 20 refund the content credit and `unassigned` reconcile to the USD 80 ledger net, never USD 100 or a duplicate;
- missing social history, an absent booking source, unavailable qualification and unassigned revenue are distinct states;
- without `finance:read`, no monetary value reaches the answer, the page bounds or the CSV;
- another agency is refused and leaks nothing.

Each regression must fail before its fix. A mutation check covers the family's joins and filters.
