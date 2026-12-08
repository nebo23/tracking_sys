# Spec 021 Wave A: completion status, follow-ups and the decision request

Prepared: 2026-12-06 under D-137 on `codex/spec-021a-wave-a-completion`. The branch starts at the head of `codex/spec-021a63-kashier` (`a886580`, PR 46), because D-137 and the A6.3 tracker rows exist only on that branch. Its pull request targets that branch. After PR 46 merged, this pull request (PR 47) was retargeted to `main` and merged under D-138 (section 7).

**Status on 2026-12-08 (D-141).** Every Wave A row is merged or deferred by the owner, and the [closing summary](closure-021-wave-a.md) (W8) lists them. Wave A closed when the closure's pull request, PR 52, merged under D-131 after its [merge review](merge-review-021-wave-a-closure.md).
- A6.3 (Kashier) merged in PR 46 under D-138. Its counting stays gated. The gate (W7 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md)) is deferred by the owner beyond Wave A (D-141 (1), section 8) and is built as its own unit when the owner sends the test-mode values.
- A5 (ManyChat) and A6.4 (Paymob reads) are deferred by the owner beyond Wave A (D-139, section 8). They are not built. The pages that settle their contracts could not be read on 2026-12-06; their contracts and migrations stay approved in advance (D-138), and each unit resumes only on the owner's instruction, with the pages supplied then.
- Section 4 asked for the decisions that the remaining follow-ups need. Merging this document approved none of them; section 7 records the owner's answers (D-138).

## 1. The tracker against the code and GitHub

Pull requests 25 to 46 were read from the GitHub REST API on 2026-12-06, in any state, and compared with the tracker and with `main` at `71430a5`.

| Unit | Pull request | State on GitHub | Merge commit | Status |
|---|---|---|---|---|
| A1 Connection recovery | 25 | Merged | `0335642` | Complete |
| A2 Installation and continuity | 30 | Merged | `59b47a2` | Complete |
| A3.0 One-time form references | 32 | Merged | `7481efa` | Complete |
| A3.1 Tally | 31 | Merged | `2e8643e` | Complete; the live check is the owner's |
| A3.2 Typeform | 33 | Merged | `fb50e13` | Complete; the live check needs a paid plan |
| A3.3 ClickFunnels | 34 | Merged | `c216008` | Leads complete. Orders wait for 4.6; the live check needs a paid account |
| A4.1 Calendly and Cal.com | 36 | Merged | `a59626a` | Complete; the live check on the owner's free account is allowed (D-133 (2)) |
| A4.2 HighLevel | 37 | Merged | `ca5558c` | Complete; the live check is deferred (D-133 (3)) |
| A5 ManyChat | None | None | None | Not built (4.1) |
| A6.1 Stripe | 38 | Merged | `e60f5fa` | Complete. The late refund waits for 4.3 |
| A6.2 Whop | 41 and 42 | Merged | `62d71f6`, `28746d5` | Complete, with the D-135 corrections of PR 42. The late refund waits for 4.3 |
| A6 read-back reasons | 45 | Merged | `71430a5` | Complete |
| A6.3 Kashier | 46 | Open, draft | None | Waits for the owner's review (D-137). Amounts stay gated |
| A6.4 Paymob reads | None | None | None | Not built (4.2) |
| A7 Content funnel and tracking health | 44 | Merged | `4b898e4` | Complete. Kept exports and schedules wait for 4.5, and the quiet-sources index for 4.7 |

T.F (PR 39, `0858325`) made the intermittent tests of the earlier reviews independent of load and random identifiers.

This branch updates these tracker rows:
- **A6.2** said that the D-135 corrections would reach `main` in a follow-up pull request. They merged in PR 42 at `28746d5`.
- **A3.2:** O-2 of its merge review, a purge test without a Typeform source, is closed (section 2).
- **A5 and A6.4:** the documentation reading of 2026-12-06.
- **A6.1 and A6.2:** the late-refund behavior is now pinned by tests.
- **A3.3 and A7:** pointers to items 4.5 to 4.7, and the quiet-sources measurement.
- **The program status:** this branch's draft pull request and the second reading.

## 2. What this branch changes

Tests and documents only. There is no change to application code, the API, the contract, the schema, a migration, the interface or a dependency.

- **The late refund, pinned.**
  - `test_a61_14_a_refund_that_fails_after_it_succeeded_stays_posted` covers Stripe, and `test_a62_21_a_refund_that_fails_after_it_succeeded_stays_posted` covers Whop.
  - A refund posted when it succeeded stays posted. Its later failure is recorded as `not_posted` with `failed`: Stripe's `refund.failed`, and Whop's `failed` and `canceled`.
  - The ledger and the revenue report keep the net after the refund.
  - These tests describe the behavior that decision 4.3 is about. A decision then changes them explicitly.
- **A Typeform source in the purge test.**
  - The offboarding fixture (`offboarding_support.populate_direct`) holds a Typeform source bound to the connection it is given.
  - `fk_integration_sources_connection` has no delete action. So `test_ov09_purge_leaves_no_row_of_the_agency` now proves that the purge removes the source before its connection.
  - `test_ov07` asserts that the source is disabled at offboarding. The connection's disconnect disables it first, so the generic source step still counts three sources.

## 3. The owner's follow-ups, classified

| Follow-up | Class | Where it stands |
|---|---|---|
| ClickFunnels orders | Addition that needs a decision | WA-3 approved leads now and orders later under GP-04. ClickFunnels documents the order's `payment_processor` as `stripe`, `payments_ai` or `external`. An order paid through Stripe can also reach a Stripe source, and an order source needs a migration. See 4.6 |
| A refund that succeeds, then fails (Stripe, Whop) | The owner's open decision (D-134, D-136 (4)) | The current behavior is pinned by the two tests of section 2. See 4.3 |
| Showing why payments are not counted | Part done, part decision | The read-back names its reasons (PR 45). Webhook deliveries that post nothing are not shown (N-2), and showing them is a new route. See 4.4 |
| Kept and scheduled content-funnel reports | Addition that needs a decision | `valid_family` of `report_exports` and `report_schedules` (migration `0032`) refuses the family, so including it is a migration. See 4.5 |
| The quiet-sources read at large scale | Measured; no change needed at the current plan; an index only by decision | The check makes one pass over the client's events of at most 31 days (`MAX_DAYS`), twice per answer. No index holds `source_id`, so no query-only rewrite is faster. Measured in 4.7 |

Other open Wave A items in the merge reviews:
- **Connections page (decision 4.8).** Form, booking and CRM connections appear in the account grid of the Connections page (O-1 of the [A3.0 and A3.2 review](merge-review-021-a3-0-a3-2.md); since then also Calendly and HighLevel). The Forms and Bookings tabs have no Disconnect action, so moving these connections needs a design choice.
- **Long numeric deal IDs (decision 4.9).** A signed deal whose ID holds a Luhn-valid run of 13 to 19 digits is refused without a visible trace (N-3 of the [read-back evidence](evidence-021-a6-readback-reasons.md)).
- **ClickFunnels setup card.** It should name Replace the webhook secret (O-1 of the [A3.3 review](merge-review-021-a3-3-clickfunnels.md)). This is within the approved contract and is left, as the review says, for the next unit that changes the Forms tab.
- **Accepted.** A Calendly subscription created before a failed commit receives nothing, and Calendly disables it after 24 hours (O-2 of the [A4.1 review](merge-review-021-a4-1-calendly.md)).
- **Facts that only a live check can confirm:**
  - Calendly's signing (O-4 of the A4.1 review);
  - HighLevel's signing and event shape (O-2 of the A4.2 review, deferred);
  - the ClickFunnels delivery shape (a paid account);
  - Typeform (a paid plan);
  - the Kashier experiment.

## 4. The decision request

Each item gives a recommendation and an alternative. A migration number is allocated only when an item is approved and built.

### 4.1 WA-6: reading the ManyChat documentation (A5)

**Facts.** On 2026-12-06 the API definition was read in part; [preparation](wave-a-preparation.md) section 7 has the details. The help center refused automated reading, and its articles carry the A5 contract.

- **Recommended:** the owner saves the three pages of section 7 from a normal browser (Save as, complete page) or pastes their text. The fact sheet is then completed, and the configured-sender contract and its migration come back for approval.
- **Alternative:** the owner allows these three pages to be read once through Claude in Chrome in the owner's browser, read only.
- **Second alternative:** defer A5 beyond Wave A.

### 4.2 WA-10: reading the Paymob documentation (A6.4)

**Facts.** `developers.paymob.com` answered `403` to a headless browser. The official pages are listed in [preparation](wave-a-preparation.md) section 11, with the case that a reader must pass: a callback and a read of the same transaction never count twice.

- **Recommended:** as in 4.1, the owner saves or pastes those pages. Then come the bounded reconciliation read and its contract, under the D-070 trust rules.
- **Alternative:** the same reading through Claude in Chrome.
- **Second alternative:** defer A6.4 beyond Wave A.

### 4.3 A refund that fails after it succeeded (Stripe and Whop; O-2 of the A6.1 review)

**Facts.**
- Stripe documents this sequence and asks the merchant to "arrange an alternative way to provide your customer with a refund".
- The posted refund stays, and the ledger is append-only.
- The ledger has an `audited_correction` evidence class, but no route records one.

**Options.**
- **Recommended:** keep the refund, as now, and show the later failure on the payment card through the delivery counts of 4.4, so that the Owner or Admin knows to check the merchant's alternative refund. This needs no ledger change. If the merchant never refunded, recorded revenue stays lower until a correction route exists, which would be a later addition.
- **Alternative:** when the provider signs the failure, post a reversal of that refund. This is a new 007 ledger rule, linked to the refund, and probably a migration.

### 4.4 Showing deliveries that post nothing (N-2)

**Facts.** Each verified Stripe, Whop, Paymob or Kashier delivery leaves one diagnostic row (30 days) with its outcome and reason. No route reads that table.

- **Recommended:** a bounded read for Owners and Admins of the last 30 days' counts per payment source, by outcome and reason, without amounts, identifiers or payloads. Each card shows it in the existing Not counted pattern, in English and Arabic. One route, no table, no migration.
- **Alternative:** keep the diagnostics for support only, and rely on Read the last 30 days.

### 4.5 Kept and scheduled content-funnel reports (O-2 of the A7 review)

- **Recommended:** an additive migration that adds `content_funnel` to `valid_family` of `report_exports` and `report_schedules`. The export's and the schedule's finance rules apply: the `revenue` block only with `finance:read`. The manager-only tracking checks appear only when the schedule's owner is an Owner or Admin.
- **Alternative:** keep the family out, with JSON and direct CSV only, as now.

### 4.6 ClickFunnels orders (WA-3: "orders later under GP-04")

- **Recommended:** keep ClickFunnels to leads, and count its sales through the payment source that processed them, for example a Stripe source for `payment_processor` `stripe`. Prepare an orders fact sheet only when an agency sells through `payments_ai` or `external`. No schema change, and no second path for the same charge.
- **Alternative:** build ClickFunnels orders as a payment source under GP-04. That means an orders fact sheet first, a migration, GP-04's overlap confirmation in both orders with Stripe and Whop sources, and a live check that needs a paid account (asked separately).

### 4.7 The quiet-sources read at scale (O-4 of the A7 review)

**Measurement.** One client's events were spread over a 31-day period on the disposable database, with 20 sources, 5 of them quiet. The application's own check (`_quiet_sources`) ran as the runtime role, whose sessions have a 3-second statement timeout. It is one run on a workstation with about 0.5 GB of free memory, so the times are indicative ([evidence](evidence-021-wave-a-completion.md), section 3).

| Events of the client in the period | Median of 5 runs | Slowest run |
|---|---|---|
| 100,000 (the default plan's monthly allowance for a whole agency) | 0.022 s | 0.029 s |
| 1,000,000 | 0.126 s | 2.348 s, the first run |
| 1,000,000, with the candidate index and a per-source probe | 0.002 s | Not recorded |

**The candidate index.** The index is `(client_id, source_id, first_received_at)`. Here the current query did not use it: 0.108 s with it, against 0.126 s without. Only a per-source `EXISTS` probe used it. The index took 1.1 s to build over 1,000,000 rows. The table held only this client's events, so with many clients the planner may choose differently; the evidence lists this and the other limits.

- **Recommended:** no change now. Decide the index, together with the per-source probe, before a plan or a client reaches about 1,000,000 events in 31 days. At that volume the first run took 2.35 s of the runtime role's 3-second limit, and the report makes the check twice.
- **Alternative:** add the index and the probe now, in one migration on `collected_events`, the largest table. That adds a write to every stored event, and the native `tracking_sys` builds the index when it is upgraded.

### 4.8 Form, booking and CRM connections on the Connections page

- **Recommended:** a separate section of the Connections page for these connections, like the section for the public-profile reader. It keeps Disconnect and points to the tab that uses each connection. This is a frontend change, in English and Arabic, with no API change.
- **Alternative:** keep them in the account grid, with a label that names the tab that uses them.

### 4.9 Signed deal IDs of 13 to 19 digits (N-3)

- **Recommended:** before a CRM that numbers its deals that way sends real deals:
  - show refused deliveries on the Bookings and CRM tab, as 4.4 does for payments;
  - keep the deal ID, which the interface never displays, as a keyed digest, so that the card-number rule no longer applies to it.

  That is a contract change, and possibly a migration.
- **Alternative:** keep the rule, and state in the signed-webhook guide that such deal IDs may be refused.

## 5. Effect of the proposals

| Item | API | Interface (English and Arabic) | Reports | Agency and client isolation | Privacy |
|---|---|---|---|---|---|
| 4.1, 4.2 | None until a contract is approved | None until then | None | None | The pages are public documentation; nothing about customers is sent |
| 4.3 recommended | None; uses 4.4 | The card names the later failure | Unchanged | Unchanged | No amount or identifier is shown |
| 4.3 alternative | None | The card states the reversal | Net revenue rises by the reversed refund | Unchanged | Unchanged |
| 4.4 | One read route per payment source | Not counted list under each card | None | The source's agency and client; Owners and Admins only | Counts by outcome and reason only |
| 4.5 | `family` accepts `content_funnel` on kept exports and schedules | The family is offered in Reports | Kept CSV and scheduled runs of the family | The export's and the schedule's existing scoping | Revenue only with `finance:read`; tracking checks only for managers |
| 4.6 recommended | None | The ClickFunnels card says sales come from the processor's source | None | None | None |
| 4.6 alternative | A ClickFunnels order source and route | A new card | Verified revenue from orders | GP-04 overlap confirmation in both orders | Order fields kept as for other payment sources |
| 4.7 | None | None | Same answers; only time changes | Unchanged | Unchanged |
| 4.8 | None | A section on the Connections page | None | Unchanged | Unchanged |
| 4.9 recommended | The deal's stored identifier becomes a digest | Refused deliveries listed | CRM figures count those deals | Unchanged | Less stored text |

## 6. For the owner, without a decision

- **Review.** Done: the owner had both pull requests merged under D-138 (section 7).
- **Kashier.** The Kashier test-mode experiment ([guide](../../docs/engineering/live-checks/kashier.md)), with no real payment.
- **Sandbox checks.** Stripe and Whop in their sandboxes only ([Stripe](../../docs/engineering/live-checks/stripe.md), [Whop](../../docs/engineering/live-checks/whop.md)). A sandbox read lists nothing under Not counted, because test mode is decided first.
- **Calendly.** The live check on the owner's free account (D-133 (2), [guide](../../docs/engineering/live-checks/calendly.md)).
- **The native `tracking_sys`.** It moves only to migrations merged on `main`, after a verified backup, by the owner. `0046` is on `main` since PR 46 merged (D-138), and `main`'s head is `0048_kept_funnel_reports` since PR 51.
- **All open live checks** are listed in section 2 of the [closing summary](closure-021-wave-a.md).

## 7. The owner's answers (D-138, 2026-12-06)

The owner reviewed this request with Claude on 2026-12-06 and answered:
- **Merges.** After Claude's [merge review](merge-review-021-a6-3-wave-a-completion.md), PR 46 merged at `1ad57f3`, and this pull request (PR 47) merges with D-138. PR 43 (019-A) merged at `bb3af87`.
- **4.1 and 4.2.** The owner supplies the ManyChat and Paymob pages, saved from a browser or pasted. The A5 and A6.4 contracts of the [preparation](wave-a-preparation.md) (sections 7 and 11) and their migrations are approved in advance. A documented fact that changes an approved decision comes back to the owner.
- **4.3 to 4.9.** Approved as recommended.
- **Kashier.** The decision rule of section 3 of the [fact sheet](fact-sheet-021-a6-3-kashier.md) is approved in advance. The gate opens in one reviewed pull request once the owner's values arrive. A value outside the rule's table comes back to the owner, and nothing posts meanwhile.
- **Next.** The [implementation prompt](implementation-prompt-021-wave-a-completion.md) orders the remaining work as units W1 to W8. Wave A stays incomplete until every row is merged or explicitly deferred by the owner.

## 8. Later answers

- **D-139 (2026-12-07).** The owner deferred A5 (ManyChat) and A6.4 (Paymob reads) beyond Wave A and asked for W2 to start.
  - Under D-120 and D-136 both units count as explicitly deferred by the owner. W5 and W6 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md) are not built, and WA-6 and WA-10 are not asked again in Wave A.
  - Their contracts and migrations stay approved in advance (D-138 (3)) but unbuilt. Each unit resumes only on the owner's instruction, with the documentation pages supplied then; a documented fact that changes an approved decision still goes back to the owner.
  - W2 (item 4.5) starts under D-138 (2). The Kashier gate (W7) still waits for the owner's test-mode values, and Wave A closes with W8 only when every Wave A row is merged or deferred by the owner.
- **D-141 (2026-12-08).** The owner deferred the Kashier gate (W7) beyond Wave A, as A5 and A6.4 were, and started Wave B.
  - A6.3 stays merged with every Kashier amount gated, and nothing posts for Kashier. The decision rule of section 3 of the [Kashier fact sheet](fact-sheet-021-a6-3-kashier.md) stays approved in advance (D-138), and W7 is built as its own unit, in a free pull-request slot, when the owner sends the test-mode values.
  - W8 closes Wave A now: the [closing summary](closure-021-wave-a.md) lists every row, the open live checks and the open follow-ups.
