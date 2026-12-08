# Spec 019-A: evidence of the two-agency acceptance journey

Recorded: 2026-12-05, Africa/Cairo. Decision: D-136 approves A-1 to A-3 of the [019-A approval request](approval-request-019a.md) as recommended. Branch `codex/spec-019a-acceptance-journey`, created from `main` at `28746d5`.

This slice verifies acceptance criterion 1 of [Spec 019](spec.md) and the duplicate-delivery part of criterion 2 on disposable environments with synthetic data. It does not complete Spec 019: crash replay beyond duplicate deliveries, load (criterion 3), restoration (criterion 4) and owner acceptance testing (criterion 5) keep their later slices and decisions.

## 1. What the slice adds

| File | What it is |
|---|---|
| [`backend/tests/integration/test_acceptance_journey.py`](../../backend/tests/integration/test_acceptance_journey.py) | One integration test on disposable PostgreSQL: agencies A and B run the whole chain side by side. |
| [`frontend/tests/browser/30-acceptance.spec.ts`](../../frontend/tests/browser/30-acceptance.spec.ts) | Journey 30: the chain for agency A, ending on its Revenue, Attribution and Content pages, in Chromium and Firefox. |

No application code, API, contract, schema, migration or dependency changed, and no shared test support (`conftest.py`, `tenants.ts`, `collect.ts`, `stack.ts`) changed. Commits: `08a691f` (the approval request, cherry-picked from `9b065cc`), `f1d7dd5` (D-136), `c2c1f38` and `104243c` (the backend module), `2c0eb98` (journey 30) and the commit that adds this record.

## 2. The chain and the assertions

Agency A (client A1) receives 125.00 USD and refunds 25.00 (net 100.00); agency B (client B1) receives 340.00 USD and refunds 40.00 (net 300.00). Line numbers refer to the backend module at `104243c`, unchanged at the head.

| # | Transition | Entry point used | Backend module | Journey 30 |
|---|---|---|---|---|
| 1 | Social content | `POST …/connections` with the stand-in Instagram provider, the provider's consent page, `GET /connectors/oauth/callback`, one connector worker pass (`process_connectors`), `GET …/connections/{id}/records` | 6 stream reads succeed (L554); the social report shows every figure the worker stored for the post, with its value (L739) | One worker pass; the Content page shows the post with the stored figures (at least three columns compared) |
| 2 | A managed link that names the post | `POST …/link-destination-origins`, `…/link-campaigns`, `…/link-content-references` (external code = the synced post ID), `…/managed-links` | Credit and the funnel by content point at this agency's connection only (L687, L704) | "Credit by content" names the post |
| 3 | A consented, identified visit through the link | `/collect/v1/{key}/consent`, `…/identity-handoff`, `POST …/identity-assertions` (ingest key), `GET /r/{slug}` (302 with `ts_link`), `/collect/v1/{key}/events` with `link_id` | Redirect and link ID (L339-L342); one visit and one link page view (L705, L712, L717) | Redirect and link ID; the funnel counts one page view |
| 4 | A signed Tally submission with the one-time reference becomes a trusted lead | `/collect/v1/{key}/continuity-references` (destination `tally`), the Tally callback with `Tally-Signature` and the hidden field `ts_ref` | The lead comes from the Tally source, with the webhook trust rank, for the visitor's subject (L568-L572); one credited lead (L592, L663) | "Leads" 1 for the campaign and the post |
| 5 | A signed Stripe charge is verified revenue | The Stripe callback with `Stripe-Signature`, a live-mode `charge.succeeded` | Before the refund, captured and net equal the charge (L586-L587) and the campaign is credited the charge (L591) | Revenue: Captured $125.00 |
| 6 | The sale is associated with the person | `POST …/revenue/identity-associations` with the ingest key (007-C) | 201 (L443); one sale conversion, associated (L720) | "Sales" 1 |
| 7 | A signed partial refund | The Stripe callback, `refund.created` naming the charge | Captured, refunded and net (L654-L656) | Refunded $25.00, Net $100.00; nothing pending, held or to reconcile |
| 8 | The attribution worker | `run_pass` (the pass of `python -m app.attribution_worker`); journey 30 runs the worker process | Caught up and reconciled with the ledger (L658, L665); each of the three models (First Click, Last Click and Linear, D-079) gives the net (L669-L681) | Credit $100.00 for the campaign, the post and the funnel; three models shown |

**Duplicates.** The charge and the refund are each delivered twice. The stored evidence (L611) and the attribution runs (L612) do not change, every report answer is the same (L613), and each client's callback diagnostics read stored, stored, duplicate, duplicate (L614-L619). The worker runs three times in the backend module and twice in journey 30.

**Isolation.** Both agencies connect the same stand-in Instagram account and receive a Stripe charge and a refund with the same object and event IDs, a Tally submission with the same ID, the same campaign code and the same buyer email, with different amounts. The other agency's owner receives 403 `access_denied` on the social, spend, revenue, attribution, ROAS and funnel reports (L638). Seven answers of each agency hold no amount or identifier of the other; the same search finds the agency's own amounts and identifiers, so it would find the other's (L784-L792).

## 3. Conditions of the chain

- **Identification precedes the visit.** Under the 006 rule, an event is assigned to a person only when its received and occurred times both fall after the identity link. The visitor is therefore identified (handoff and assertion) before following the link, and the association of step 6 links the sale to a person who is already identified. A visitor identified for the first time at the payment, after the visit and the lead, was not verified; changing that rule would be a policy decision.
- **Clocks.** The backend module dates every step on the database clock and waits for a whole second after the lead before the charge, and after the charge before the refund. Journey 30 dates the visit, the lead, the charge and the refund on the same Node clock, in that order with the same margins.
- **Provider.** Stripe only (A-2), with live-mode synthetic events. The Stripe read-back is not exercised.
- **Refund outcome.** The refund succeeds. A refund that fails after it succeeded (O-2 of the A6.1 merge review, O-3 of the A6.2 review) is not exercised, and its treatment remains the owner's decision (D-136 (4)).
- **Refusals.** The chain has no refusal leg. For example, a lapsed attribution consent at redemption is tested in `test_form_references.py` (`consent_missing`, no lead), not here.

## 4. Sensitivity check

Each mutant changed one place of the application source, ran the backend module on the disposable database, and the file was restored and checked by SHA-256. The working tree was clean after every run.

| Mutant | Place | Result | First failing assertion |
|---|---|---|---|
| M1 A repeated Stripe delivery posts again | `app/payments/stripe.py`, `delivery_id` | Caught | L611: the stored evidence changed |
| M2 A Stripe refund names another charge | `app/payments/stripe.py`, the refund's parent | Caught | L655: refunded is not 25.00 |
| M3 The worker's sale lookup crosses clients | `app/services/attribution_store.py`, `_sale_candidate` | Caught | L591: agency B credited 125.00 instead of 340.00 |
| M4 A refund leaves the credited revenue unchanged | `app/services/attribution_store.py`, `_sale_candidate` | Caught | L662: credit 125.00 instead of the net 100.00 |
| M5 The revenue ledger read loses its tenant filter | `app/services/revenue.py`, `load_rows` | Caught | L443: the association answered `ledger_projection_unavailable` |
| M6 The worker stores a new run on every pass | `app/services/attribution_store.py`, the unchanged-revision check | Caught | L583: two clients unavailable after the first pass |
| M7 A form reference never resolves its visitor | `app/services/continuity.py`, `redeem` | Caught | L568: no lead |
| M8 The content join of the attribution report crosses clients | `app/services/attribution_reports.py`, `read_meta` | Caught | L687: the other agency's connection is listed |
| M9 A page view loses the link it came through | `app/services/collection.py`, the stored `link_id` | Caught | L589: no campaign row |

M3 and M4 first targeted `app/services/attribution_inputs.sale_conversions`, which only `tests/integration/test_revenue_identity.py` calls; both survived as equivalent mutants and were moved to the worker's own sale read. A mutant of the consent check at redemption is out of reach of this module (section 3).

## 5. Commands and results

All runs used synthetic data and keys: the disposable PostgreSQL 18.6 of the Compose project `tracking-019a-test` on 127.0.0.1:55433, and the journey stack `tracking-e2e-h1` (database 56464, API 8040, application 5213). The owner's `tracking_sys`, `.env` and local run were not touched.

| Check | Result |
|---|---|
| `pytest -q -x tests/integration/test_acceptance_journey.py` | 1 passed in 11.65 s (at `104243c`) |
| The module between `test_stripe.py`, `test_tally.py` and `test_connector_instagram.py` | 29 passed in 123.05 s |
| The nine mutants of section 4 | 9 caught |
| `ruff check .` and `ruff format --check .` (backend) | Passed; 446 files formatted |
| Backend unit suite (`pytest -q --ignore=tests/integration tests`) | 1,368 passed in 38.15 s |
| `eslint .` and `tsc --noEmit` (frontend) | Passed |
| `vitest run` (frontend) | 864 passed |
| Journey 30, Chromium | Passed in 25.2 s (at `2c0eb98`) |
| Journey 30, Firefox | Passed in 20.7 s (at `2c0eb98`) |

**Not run:** the full integration suite and the other browser journeys (no application or shared support change), the OpenAPI and client type regeneration (no API change), and the production build and bundle check (no frontend source change).
