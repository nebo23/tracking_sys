# Spec 021 Wave A completion, W8: merge review of pull request 52 (the Wave A closure and D-141)

Date: 2026-12-08, Africa/Cairo.

**Authority:**
- D-131: Claude reviews and merges every Spec 021 pull request as soon as the review confirms it. The two-hourly check found this pull request open.
- D-141 (1): the owner deferred the Kashier gate (W7) beyond Wave A and asked that W8 close Wave A now. The implementing model built W8 under it, recorded D-141 and does not merge.
- D-131 also says that merging a document never approves a pending decision request. This merge records D-141 as written. It approves nothing that D-141 leaves open (section 2).

**Reviewed head:** `c6e0af4`, [PR 52](https://github.com/nebo23/tracking_sys/pull/52). Its two commits:
- `ef4d66a` records D-141;
- `c6e0af4` closes Wave A with its [closing summary](closure-021-wave-a.md), W8 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md).

**Base:** `main` at `27d5838`, the merge of PR 51. The branch starts from it, and it was still the head of `main` during the review. So the checks ran on the tree that lands on `main`, apart from this record.

**Status:** no defect. PR 52 merges with this record. The review changes no code, and no new decision is needed. The record marks Wave A as closed wherever the branch said that it closes when this pull request merges (section 6).

## 1. Scope and method

**What changed.** Nine Markdown files and nothing else:
- `AGENTS.md` and `docs/planning/decisions.md`: the D-141 record. `decisions.md` also amends the answer to Q-015 (cash on delivery) and its date line.
- `specs/021-growth-backlog/closure-021-wave-a.md`, new: the closing summary.
- `execution-tracker.md`, `wave-a-completion.md`, `implementation-prompt-021-wave-a-completion.md` and `specs/README.md`: the state of each Wave A row, the deferral of W7 and the Wave B order.
- `wave-b-preparation.md`: section 13, the owner's later answers.
- `docs/engineering/local-live.md`: one line that points to the closing summary's list of live checks.

**Checks of the change itself:**
- **Documents only.** Outside `*.md` the branch is identical to `main`. The `backend`, `frontend`, `contracts`, `infra` and `packages` trees are the same objects as on `main`. No migration is added, and `main`'s head stays `0048_kept_funnel_reports`.
- **Nothing reads the changed files.** A search of the code and tests for document paths finds two reads, and neither is of a changed file: a frontend unit test reads `docs/engineering/reporting.md`, and the build reads `docs/design`.
- **Text.** `git diff --check` is clean. The nine files hold no control character, carriage return, byte-order mark, or invisible or bidirectional formatting character.
- **Links.** The nine files hold 481 relative links, and all of them resolve:

  | File | Links |
  |---|---|
  | `decisions.md` | 164 |
  | the tracker | 130 |
  | `specs/README.md` | 109 |
  | the closing summary | 31 |
  | the completion record | 21 |
  | the implementation prompt | 18 |
  | `local-live.md` | 7 |
  | the Wave B preparation | 1 |

## 2. D-141

**The record.** `AGENTS.md` gets one bullet and `decisions.md` one row. Both state the same six points:
1. W7 is deferred beyond Wave A, A6.3 stays gated, and W8 closes Wave A;
2. the Wave B order;
3. cash on delivery;
4. Salla;
5. TikTok;
6. the gates, unchanged.

**Its source.** The row names the owner's message of 2026-12-08 to Claude, in Egyptian Arabic, which approved these answers by sending this instruction to the implementing model. That conversation is neither in the repository nor in this review's session, so this review cannot read it. Instead, it checks that the record answers exactly the questions put to the owner, with the recommended options:
- **(3) Cash on delivery** is the recommendation of WC-1 in the B1.2 WooCommerce fact sheet (`8c20683` on `codex/spec-021b12-woocommerce`).
  - A COD order posts nothing before completion. It then posts once as a confirmed capture when it is `completed` with `date_paid_gmt`.
  - It amends WB-9 of D-127. WB-9 replaced a declared sale with a verified capture, and the fact sheet notes that the 007 ledger cannot replace one sale by another (`app/ledger/calculation.py` has no supersession).
  - WB-9 covers every store, so the amendment does too. The Salla fact sheet already makes its cash on delivery follow WC-1's answer.
  - No merged code changes meaning: Shopify keeps SH-5 until B1.F.
- **(4) Salla** is the recommendation of SA-1 and SA-2 in the B2.1 Salla fact sheet (`8cc9dfd` on `codex/spec-021b21-salla`):
  - Custom Mode for the owner's demo store only, and Easy Mode decided with Spec 020;
  - posting gated until a demo-store experiment, as for Kashier.
- **(1) The Kashier gate** follows D-139's pattern for A5 and A6.4. The code on `main` keeps every Kashier amount gated. A successful payment posts nothing: once its currency and amount pass their checks, it is `not_posted` with `amount_unit_unconfirmed`, and no code path posts a Kashier amount (`app/payments/kashier.py`, [A6.3 merge review](merge-review-021-a6-3-wave-a-completion.md)).
- **(2) The Wave B order** covers exactly the Wave B units that D-127 approved, with B4.2 last.
- **(5) TikTok** is WB-8, with a deferral if the TikTok pages have not arrived when the other Wave B units are merged.
- **(6) The gates** are the existing ones, repeated without change.

**What this merge does not approve.** Everything that D-141 leaves open:
- the Kashier test-mode values, and W7;
- the Salla demo-store experiment and the mapping that the owner approves from it;
- the TikTok Organic API pages;
- Easy Mode for Salla (Spec 020);
- a store that cannot tell cash on delivery apart from other manual methods;
- every gate of point (6).

## 3. The closing summary

- **Section 1, the rows.** It gives every Wave A row one state.
  - Every pull request it names (30 to 34, 36 to 38, 41, 42 and 44 to 51) is merged on `main`, checked with the GitHub API.
  - The three deferrals have their decisions: A5 and A6.4 in D-139, and W7 in D-141 (1).
  - Item 4.7 is decided: no index now (D-138).
  - The tracker's program status says the same.
- **W8's own list** (implementation prompt):
  - the tracker, the specification index and the completion record's status are updated;
  - the summary carries the open live checks of section 6 of the completion record (Kashier, Stripe, Whop and Calendly);
  - it also carries the other Wave A guides: Tally, Cal.com, Typeform, ClickFunnels, HighLevel and IG-P.
- **Section 3, the follow-ups.** Each follow-up cites a merge review's observation by its number, and each matches that review.
- **The status texts.** None says more than the decisions say. "Wave A closes when this pull request merges" becomes true with this merge, and this record puts it in the past tense (section 6).

## 4. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements, which this pull request does not change;
- the pinned PostgreSQL 18.6 image, pulled through Google's Docker Hub mirror (`mirror.gcr.io`) at the same pinned digest, as the disposable `tracking_foundation_test`, with synthetic secrets and the repository's role script;
- the frontend packages from their lockfile under Node 24.

Nothing contacted a provider, and no native database was used. The procedure of D-131's check was run in full, although the code is the same as at `8acac19`, which the [W2 merge review](merge-review-021-a7-kept-funnel-reports.md) verified.

| Check | Result at `c6e0af4` |
|---|---|
| Ruff check and format | Passed (460 files) |
| Backend unit suite | 1,462 passed, the contract snapshot test included |
| Backend integration suite | 1,056 passed, 13 skipped, 1 failed (O-1), in one run of 37 minutes on a fresh database. The 13 are the 10 opt-in measurement cases and the 3 tracker browser journeys |
| Frontend unit suite | 900 of 900 passed (45 files) |
| Typecheck, lint, `api:check` | Passed; the contract types match `contracts/openapi.json` |
| Build and bundle check | Passed, with the existing chunk-size warning only: 164 files, 3,540 KiB, no secret in the build |
| Messages | No message changes. The placeholder script found nothing to check against `27d5838` |
| Tracker unit tests | Not run: the tracker does not change |

Not run here: the browser journeys. No journey or screen changes, this container's Chromium build does not match the project's Playwright, and Firefox is not installed.

## 5. Observations

- **O-1, environment-only failure.** `test_a_real_archive_of_the_migrated_database_is_verified` fails here because this container's `pg_dump` is 16.15 and the server is 18.6. It passes with a PostgreSQL 18 client.
- **O-2, the source of D-141.** The implementing model recorded D-141 from the owner's message to Claude, which this review could not read (section 2). The record matches the recommended options of the questions it answers. The report of this review repeats the answers to the owner in Arabic, so that the owner can correct any of them with a new decision.

## 6. After the merge

- **Records.** This review updates:
  - the tracker's date line and program status: W8 joins the merged rows, and Wave A is closed;
  - the specification index;
  - the closing summary, the completion record and the implementation prompt, whose texts said that Wave A closes when this pull request merges.
- **No migration.** The native `tracking_sys` needs no upgrade for this merge. `main`'s head stays `0048_kept_funnel_reports`. The owner upgrades to it personally, after a verified backup, if that is not done yet.
- **Wave A is closed.** Wave B starts with B1.2 WooCommerce, in the order of D-141 (2). The implementing model opens each unit's pull request, and Claude reviews it under D-131.
- **Waiting for the owner:**
  - the Kashier test-mode values, which open W7;
  - the Salla demo-store experiment, which opens B2.1's gate;
  - the TikTok Organic API pages (B4.2);
  - the ManyChat and Paymob pages, if A5 or A6.4 resume;
  - the live checks of section 2 of the closing summary.
