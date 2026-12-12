# Spec 021 Wave A: closing summary (W8, D-141)

Prepared: 2026-12-08 under D-141 (1) on `codex/spec-021a-wave-a-closure`, from `main` at `27d5838` (migration head `0048_kept_funnel_reports`). Documents only: no code, migration, setting or test changes, and no suite was run for this record.

Wave A closes when this pull request merges. It merged as PR 52 under D-131 after its [merge review](merge-review-021-wave-a-closure.md), so Wave A is closed. "Merged" means merged on `main` through its pull request. It says nothing of a provider account check, the native `tracking_sys` migration or production.

**Addendum (D-143, 2026-12-11).** After this closure, the owner resumed A5 ManyChat and A6.4 Paymob reads. They are built in the draft [PR 55](https://github.com/nebo23/tracking_sys/pull/55) on `codex/spec-021a-wave-a-resumed`, which the owner reviews once and which is not merged under D-131. The Kashier gate W7 stays deferred because the owner's test-mode values have not arrived. The table below is the record of 2026-12-08; the current state of each row is in the [execution tracker](execution-tracker.md) and the review table of PR 55. On 2026-12-12 the owner merged PR 55 at `550ec1d` (D-145), so only the Kashier gate W7 stays deferred.

## 1. Every Wave A row

| Row | State | Pull request | What resumes or completes it |
|---|---|---|---|
| A2 installation and continuity | Merged | PR 30 (D-128) | Nothing in Wave A |
| A3.1 Tally | Merged | PR 31 (D-128) | Nothing in Wave A |
| A3.0 one-time form references | Merged | PR 32 (D-131) | Nothing in Wave A |
| A3.2 Typeform | Merged | PR 33 (D-131) | Nothing in Wave A |
| A3.3 ClickFunnels opt-ins | Merged | PR 34 (D-131) | Orders stay out of Connect: sales count through the payment source that processed them (D-138 4.6) |
| A4.1 Calendly and the Cal.com reconciliation | Merged | PR 36 (D-131) | Nothing in Wave A |
| A4.2 HighLevel CRM | Merged | PR 37 (D-131) | Nothing in Wave A |
| A5 ManyChat | **Deferred by the owner** beyond Wave A (D-139) | None | The owner's instruction, with the ManyChat pages named in section 7 of the [Wave A preparation](wave-a-preparation.md). The contract and migration of W5 stay approved in advance (D-138 (3)) |
| A6.1 Stripe | Merged | PR 38 (D-131) | Nothing in Wave A |
| A6.2 Whop | Merged | PR 41 and PR 42 (D-131, D-134, D-135) | Nothing in Wave A |
| A6.3 Kashier | Merged with every amount gated | PR 46 (D-138) | Nothing posts for Kashier |
| W7, the Kashier gate | **Deferred by the owner** beyond Wave A (D-141 (1)) | None | The owner's test-mode values ([guide](../../docs/engineering/live-checks/kashier.md)). W7 is then built as its own unit, in a free pull-request slot, by the decision rule of section 3 of the [fact sheet](fact-sheet-021-a6-3-kashier.md), approved in advance (D-138). A value outside that rule goes back to the owner |
| A6.4 Paymob reads | **Deferred by the owner** beyond Wave A (D-139) | None | The owner's instruction, with the Paymob pages named in section 11 of the [Wave A preparation](wave-a-preparation.md). The bounded read and its migration of W6 stay approved in advance (D-138 (3), D-070) |
| A7 content funnel and tracking health | Merged | PR 44 (D-131) | Nothing in Wave A |
| A6 read-back reasons | Merged | PR 45 (D-131) | Nothing in Wave A |
| Wave A completion record | Merged | PR 47 (D-138) | This summary completes its status |
| W1 payment delivery counts and the late refund (4.3, 4.4) | Merged | PR 48 (D-131) | Nothing in Wave A |
| W2 kept and scheduled content-funnel reports (4.5, D-140) | Merged | PR 51 (D-131) | Nothing in Wave A |
| W3 form, booking and CRM accounts section (4.6, 4.8) | Merged | PR 49 (D-131) | Nothing in Wave A |
| W4 refused CRM deliveries and keyed deal IDs (4.9) | Merged | PR 50 (D-131) | Nothing in Wave A |
| 4.7 the quiet-sources read at scale | Decided: no index now (D-138) | None | An index would need its own migration and decision (section 3) |

The units before Wave A (L0, H1, IG-P, T.F) and B1.1 are merged; their open follow-ups are in section 3 where Wave A work touched them. The [execution tracker](execution-tracker.md) keeps the full history of each row.

## 2. Open live checks

Every check is owner-operated and read-only on this workstation (D-120 (4)): the owner's own accounts, no customer data, no real payment and no spending unless the owner decides it separately. Run a check only after its unit is merged and the native `tracking_sys` is upgraded to its migration, after a verified backup ([local live guide](../../docs/engineering/local-live.md), section 4). `main`'s head is `0048_kept_funnel_reports`.

| Check | Guide | Needs | State |
|---|---|---|---|
| Kashier test mode | [kashier.md](../../docs/engineering/live-checks/kashier.md) | The owner's Kashier account in test mode; test cards only | Waiting for the owner. Its values open W7 |
| Stripe sandbox | [stripe.md](../../docs/engineering/live-checks/stripe.md) | A Stripe sandbox with test keys | Not run. Test mode is decided first, so the deliveries show under Test mode and never count |
| Whop sandbox | [whop.md](../../docs/engineering/live-checks/whop.md) | Whop's sandbox | Not run. As Stripe |
| Calendly | [calendly.md](../../docs/engineering/live-checks/calendly.md) | The owner's free Calendly account and an OAuth app (D-133 (2)) | Not run. It confirms which key signs deliveries and whether the raw body is signed (O-4 of the [A4.1 merge review](merge-review-021-a4-1-calendly.md)) |
| Tally and its form reference | [tally.md](../../docs/engineering/live-checks/tally.md) | A free Tally account and the owner's own public HTTPS tunnel | Not run |
| Cal.com and its form reference | [cal-com.md](../../docs/engineering/live-checks/cal-com.md) | A Cal.com account and the owner's own public HTTPS tunnel | Not run |
| Typeform | [typeform.md](../../docs/engineering/live-checks/typeform.md) | A paid Typeform plan (webhooks and hidden fields) | Spending, asked separately (D-120 (3)); not asked yet |
| ClickFunnels | [clickfunnels.md](../../docs/engineering/live-checks/clickfunnels.md) | A ClickFunnels account (no free plan) | Deferred without spending (D-133 (3)). It records the real delivery shape (O-3 of the [A3.3 merge review](merge-review-021-a3-3-clickfunnels.md)) |
| HighLevel | [gohighlevel.md](../../docs/engineering/live-checks/gohighlevel.md) | A HighLevel account with a sub-account | Deferred without spending (D-133 (3)). It confirms the signed body and the event shapes (O-2 of the [A4.2 merge review](merge-review-021-a4-2-gohighlevel.md)) |
| Instagram public profiles (IG-P) | [instagram-public.md](../../docs/engineering/live-checks/instagram-public.md) | The Instagram professional account linked to a Facebook Page and Facebook Login for Business on the owner's Meta app | Not recorded. It also confirms O-2 of the [IG-P merge review](merge-review-021-igp.md) |

## 3. Open follow-ups of the merged rows

None of these blocks the closure. Each needs its own unit, decision or check.

| Follow-up | Source | Next step |
|---|---|---|
| The 18 IG-P mutations | D-125; O-5 of the [IG-P merge review](merge-review-021-igp.md) (Claude's own sample of 16 caught 15, and the survivor is covered) | Run when the owner says that the workstation's memory is free |
| Meta's Unified Login for the IG-P reader | D-122 | Evaluate later; no unit yet |
| IG-P O-1 (a client's own broken reader can be hidden while another client's reader serves it) | [IG-P merge review](merge-review-021-igp.md) | Interface follow-up |
| IG-P O-3 (a billing hold does not limit public profiles) | [IG-P merge review](merge-review-021-igp.md) | A later plan revision |
| The quiet-sources read at scale | O-4 of the [A7 merge review](merge-review-021-a7-content-funnel.md); measured at 0.02 s for 100,000 events and 0.13 s for 1,000,000, whose first run took 2.35 s against the 3-second statement timeout ([evidence](evidence-021-wave-a-completion.md), section 3) | No index now (D-138 4.7). An index that leads with the source is a migration with its own decision |
| One `failed` reason for a failed payment and for a refund that failed after it succeeded | O-1 of the [A6.3 and completion merge review](merge-review-021-a6-3-wave-a-completion.md) | A distinct code changes `valid_reason`, a migration that is not approved |
| A posted delivery with a reason | O-3 of the [W1 merge review](merge-review-021-a6-delivery-counts.md) | A later change that gives one a reason widens `PaymentDeliveryReason.outcome` in the same change |
| A Calendly subscription created before its source commits | O-2 of the [A4.1 merge review](merge-review-021-a4-1-calendly.md) | No change: nothing is received from such a subscription, and Calendly disables it after 24 hours |
| Kept or scheduled content-funnel files with the manager-only checks | O-2 of the [W2 merge review](merge-review-021-a7-kept-funnel-reports.md) | A stored flag and a visibility rule would be a separate owner decision; nothing is open now |
| Intermittent cases | Journey 10 in Firefox and Arabic (the invite dialog's Escape, O-3 of the W2 review); journey 19 in Firefox (steps before the unit's step, O-2 of the W1 review and O-1 of the W3 review); one 503 of journey 20 in Chromium (O-3 of the A7 review); `test_a42_05` (O-2 of the [W4 merge review](merge-review-021-a4-crm-refusals.md)) | Each unit reruns them and records the result. A fix joins the T.F follow-ups ([T.F evidence](evidence-021-tf.md)) |
| Environment-only failures in Claude's review container | `test_a_real_archive_of_the_migrated_database_is_verified` needs a PostgreSQL 18 client (the container has 16); the focus test A1-11 fails only in that container | No product change; both pass on the owner's workstation |

## 4. What follows

D-141 (2) starts Wave B with this closure, in the order B1.2 WooCommerce, B2.1 Salla, B2.2 Zid, B2.3 the custom store contract, B3.1 Meta completion, B3.2 Google Ads, B4.1 Facebook Pages, B5 organic and paid reporting and B1.F, then B4.2 TikTok under D-141 (5). Wave C follows Wave B (D-130). Spec 021 is complete only when every unit of the tracker is merged or explicitly deferred by the owner (D-120).
