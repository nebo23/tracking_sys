# Spec 021-A6.1: evidence for Stripe payments

Date: 2026-12-01, Africa/Cairo.

**Authority:**
- D-122: GP-04 and WA-7 approved as recommended.
- D-131 for the review.

**Branch:** `codex/spec-021a61-stripe`, stacked on unit A4.2 (`codex/spec-021a42-gohighlevel`, PR 37, head `34821c8`) because PR 37 is not merged yet and this unit's migration `0044` follows its `0043`. That makes two unit pull requests unmerged, the D-120 limit.

**Related documents:** the [fact sheet](fact-sheet-021-a6-1-stripe.md) (Stripe's documentation read again on 2026-12-01, and the contract) and the [live-check guide](../../docs/engineering/live-checks/stripe.md) (sandbox only).

## 1. What changed

| Change | Files |
|---|---|
| The pure Stripe module: `Stripe-Signature` verification, the mapping of charges, refunds and disputes, the bounded reader of `/v1/charges`, `/v1/refunds` and `/v1/disputes` | `backend/app/payments/stripe.py` |
| Stripe sources: creation with both secrets sealed by purpose, key replacement, the provider-aware callback lookup and secrets, intake of verified events, the 30-day read-back | `backend/app/services/payments.py`, `backend/app/api/payments.py`, `backend/app/api/middleware.py`, `backend/app/privacy/token_secrets.py` |
| Migration `0044_stripe_payments`, the models, the `stripe.payments` rule, the switch, the data policy of `purpose`, the intake `stripe`, the audit action, `.env.example` | `backend/migrations/versions/0044_stripe_payments.py`, `backend/app/models/payments.py`, `revenue.py`, `tenancy.py`, `backend/app/services/revenue.py`, `backend/app/privacy/providers.py`, `backend/app/config.py`, `backend/app/data_policy.py`, `.env.example` |
| The Stripe card of the Payments tab: add a source (with the overlap confirmation when asked), setup steps, replace keys, read the last 30 days, rename, turn off or on. The Paymob card lists Paymob sources only. English and Arabic | `frontend/src/features/integrations/StripeCard.tsx`, `PaymentsTab.tsx`, `frontend/src/api/integrations.ts`, `frontend/src/i18n/en.json`, `ar.json` |
| Contract and client types | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| Tests:<br>• `test_stripe_contract.py` (21);<br>• `test_stripe.py` (A61-01 to A61-12), with the B1.1 overlap check in both orders;<br>• the rule count and head `0044`;<br>• the frontend card (5 cases) and the i18n sample values;<br>• journey 19's Stripe step | `backend/tests/...`, `frontend/tests/...` |

No new dependency: HMAC-SHA256 uses the standard library. Nothing calls Stripe; the reader's tests answer from a fake transport (`backend/tests/stripe_api.py`). The synthetic keys are shaped so that secret scanners do not take them for real ones.

## 2. Checks run on this workstation

The integration modules ran against the disposable PostgreSQL `tracking-021-test` on 127.0.0.1:55433 (committed guard). The journeys ran on the stack `tracking-e2e-h1` (56464, 8040, 5213).

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed |
| Backend unit suite | 1,325 passed |
| `test_stripe.py` (A61-01 to A61-12) | 12 passed |
| `test_stripe`, `test_paymob`, `test_commerce_shopify`, `test_integration_migrations`, `test_tenancy` (model and migration comparison), `test_postgres`, `test_data_policy_schema`, `test_gohighlevel`, `test_calendly` | 129 passed |
| Revenue, ledger and head pins: `test_revenue_evidence`, `test_revenue_imports`, `test_revenue_migrations`, `test_revenue_identity`, `test_ledger_persistence`, `test_agency_export`, `test_identity_ledger_migrations`, `test_attribution_models`, `test_billing_migration`, `test_report_delivery_migration`, `test_saas_plans`, `test_agency_offboarding_migration` | 100 passed |
| `test_agency_offboarding`, `test_agency_offboarding_journey`, `test_lifecycle`, `test_identity_lifecycle`, `test_report_exports`, `test_connection_providers` | 63 passed |
| Mutation check (`mutations_a61.py`). 18 mutants over:<br>• the timestamp window and `v0`;<br>• test mode, uncaptured charges, the captured amount, pending refunds, open and won disputes, ISK and UGX;<br>• the provider binding of the route, the read key's retirement and purpose, the read-back's rate, the test key's mode;<br>• the overlap confirmation, the read key's purpose, the truncation flag;<br>• the downgrade guard | 18 of 18 caught |
| Frontend `api:check`, `typecheck`, `lint`, `build`, `build:check` | Passed (no secret in the build) |
| Frontend unit suite | 858 passed (5 new Stripe cases). One full run failed the focus case A1-11 of the connections page once; it passed on the reruns of the same tree and on the A4.2 branch: the intermittent case of D-123, not this unit |
| Journey 19, with the Stripe step | Passed in Chromium and Firefox |
| Journey 10, the collect pages (the Payments tab) | Passed in Chromium and Firefox |

## 3. Failures found and fixed during the unit

| Failure | Found by | Fix |
|---|---|---|
| A signed body that was a JSON list raised instead of answering 401 | The signature unit test | The body is checked to be an object first |
| The Stripe card repeated the Paymob card's failure of the shared source list | The Paymob unit case that expects the message once | The Stripe card shows only the loading state of the shared list |
| The route test refused a Paymob key on the Stripe route only because the signature did not match | Review of the mutants before the run | A61-04 also signs with the Paymob source's own secret; the provider binding is what refuses it |
| The synthetic keys had the shape real Stripe keys have, which secret scanners report | Review before the commit | Shorter, hyphenated synthetic keys |
| The audit log had no sentence for `payment_source.reconciled` | The audit-action unit test of the frontend | A sentence in English and Arabic |

## 4. Not run here

- **The full integration suite.** Memory on this workstation stopped it during unit A3.0 (D-125). Every module this unit touches ran above, and Claude runs the full suite during the review (D-131).
- **The owner's live check.** It needs the owner's Stripe sandbox and an HTTPS tunnel; the guide is ready.

## 5. Limits

- **Refund objects.** Stripe's refund object documents no `livemode`; an event's own `livemode` decides, and a read-back takes the mode of the restricted key.
- **Late failures.** A refund that fails after it succeeded is not reversed; the live check records whether Stripe sends that sequence.
- **Currencies.** Three-decimal currencies, ISK and UGX are refused until their minor units are verified on Stripe's pages.
- **Not read:** `invoice.paid`, subscriptions, payouts, balance transactions, customers, payment methods, metadata and descriptions.
