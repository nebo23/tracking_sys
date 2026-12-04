# Spec 021-A6.2: evidence for Whop payments

Date: 2026-12-04, Africa/Cairo.

**Authority:**
- D-122: GP-04 and WA-8 approved as recommended.
- D-134: the owner's instruction of 2026-12-04 to implement A6.2, verify it and open its pull request for review without merging it.

**Branch:** `codex/spec-021a62-whop`. The fact sheet and contract were prepared at `ac98ba2` while PR 37 and PR 38 were open. `main` at `e60f5fa`, after both merged, was then merged in at `2a47cef`.

**Related documents:**
- the [fact sheet](fact-sheet-021-a6-2-whop.md): Whop's documentation, read again on 2026-12-04; the contract; section 4, as built;
- the [live-check guide](../../docs/engineering/live-checks/whop.md): sandbox only.

## 1. What changed

| Change | Files |
|---|---|
| The pure Whop module:<br>• the Standard Webhooks verification;<br>• the business binding;<br>• the mapping of payments, refunds and disputes;<br>• the bounded reader of `GET /payments` on the environment's host | `backend/app/payments/whop.py` |
| Whop sources:<br>• creation, bound to a business and an environment, with both secrets sealed by purpose;<br>• key replacement;<br>• intake of verified events;<br>• the 30-day read-back, through the provider-aware `PaymentReconciler` (Stripe's read-back unchanged) | `backend/app/services/payments.py`, `backend/app/api/payments.py`, `backend/app/api/middleware.py`, `backend/app/privacy/token_secrets.py` |
| Migration `0045_whop_payments`, the models, the `whop.payments` rule, the switch, the data policy and the offboarding export of the two new columns, the intake `whop`, `.env.example` | `backend/migrations/versions/0045_whop_payments.py`, `backend/app/models/payments.py`, `revenue.py`, `backend/app/services/revenue.py`, `backend/app/privacy/providers.py`, `backend/app/config.py`, `backend/app/data_policy.py`, `backend/app/services/agency_exports.py`, `.env.example` |
| The Whop card of the Payments tab, in English and Arabic:<br>• add a source: name, business ID, environment, secret, key, and the overlap confirmation when asked;<br>• the environment badge;<br>• setup steps;<br>• replace keys;<br>• read the last 30 days;<br>• rename, turn off or on.<br>The audit sentence of `payment_source.reconciled` now names any payment source | `frontend/src/features/integrations/WhopCard.tsx`, `PaymentsTab.tsx`, `frontend/src/api/integrations.ts`, `frontend/src/i18n/en.json`, `ar.json` |
| Contract and client types: three routes added, the reconcile route's descriptions, `PaymentSourceResponse` (`account_ref`, `environment`), `ReconcileResult` (`payments`), `WhopSourceInput`, `WhopKeysInput` | `contracts/openapi.json`, `frontend/src/api/schema.d.ts` |
| Tests:<br>• `test_whop_contract.py` (30);<br>• `test_whop.py` (A62-01 to A62-13), with the B1.1 overlap check in both orders and the schema binding;<br>• the rule count and head `0045`;<br>• the frontend card (5 cases) and the i18n sample values;<br>• journey 19's Whop step | `backend/tests/...`, `frontend/tests/...` |

No new dependency: Base64 and HMAC-SHA256 come from the standard library. Nothing calls Whop: the reader's tests answer from a fake transport (`backend/tests/whop_api.py`). The synthetic keys are shaped so that secret scanners do not take them for real ones.

## 2. What the owner asked to be shown

| Requirement | Where it is proved |
|---|---|
| A sandbox source never creates verified revenue | `test_a62_05`: a paid payment, a refund and a lost dispute delivered to a sandbox source, and a sandbox read-back on `sandbox-api.whop.com`, are all `test_mode`. No evidence is stored, and the ledger read and `/reports/revenue` show no verified total. Contract case `test_a_sandbox_source_posts_nothing`. Mutants "a sandbox source's events post" and "a sandbox read-back posts" |
| A replay never counts money twice | `test_a62_03`: the same delivery twice, a second event for the same payment, and the same payment read back give one sale. The ledger read and `/reports/revenue` show 125.00 once. `test_a62_06`: a refund delivered twice and again in a later event gives one refund, net 100.00 in both. `test_a62_07`: a lost dispute delivered twice gives one chargeback |
| One agency cannot read or change another agency's source | `test_a62_02`: agency B's owner, through agency A's path and through its own path with A's source ID, can neither rename, turn off, replace keys of nor read back A's source (403 or 404). B's listing does not show it, and the stored source and its secrets are unchanged |
| A payment of another business never posts | `test_a62_05`: an envelope or a payment of another business is `account_mismatch`; contract case `test_the_business_binds_the_event_and_the_payment` |

## 3. Checks run on this workstation

The integration modules ran against the disposable PostgreSQL `tracking-021-test` (image `postgres:18.6-bookworm`) on 127.0.0.1:55433, with the committed guard. Node is 24.17.0.

| Check | Result |
|---|---|
| Backend `ruff check`, `ruff format --check` | Passed |
| Backend unit suite | 1,355 passed, after the contract snapshot was regenerated |
| `test_whop.py` A62-01 to A62-12, before A62-13 was added | 12 passed |
| After the binding fix (`48115cd`): `test_whop_contract`, `test_whop` (A62-01 to A62-13), `test_tenancy`, `test_integration_migrations`, `test_postgres`, `test_data_policy_schema` | 92 passed |
| `test_whop`, `test_stripe`, `test_paymob`, `test_commerce_shopify`, `test_integration_migrations`, `test_tenancy` (model and migration comparison), `test_postgres`, `test_data_policy_schema` | 115 passed |
| Revenue, ledger and head pins: `test_revenue_evidence`, `test_revenue_imports`, `test_revenue_migrations`, `test_revenue_identity`, `test_ledger_persistence`, `test_agency_export`, `test_identity_ledger_migrations`, `test_attribution_models`, `test_billing_migration`, `test_report_delivery_migration`, `test_saas_plans`, `test_agency_offboarding_migration` | 100 passed |
| Full backend integration suite: 1,012 cases in 17 batches of at most 70, with the tracker's browser journeys | **Not completed.**<br>• Batches 1 to 3 (14 modules): 197 passed, plus 6 opt-in measurement cases skipped by design.<br>• Batch 4: 59 passed and 1 environmental failure. `test_bl18_command_runs_as_its_own_process_and_requires_confirm` could not start its subprocess (Windows status `0xC0000142` under memory pressure), and it passed when rerun alone.<br>• During batch 5 Claude Code stopped the run, because the workstation was critically low on memory.<br>Batches 5 to 17 (749 cases) were not run here; a rerun waits for the owner. The modules this unit touches ran in full in the two rows above and in the row after the binding fix. |
| Mutation check (`mutations_a62.py`), run against the corrected baseline. 22 mutants:<br>• the timestamp window and `v1a`;<br>• the sandbox, on intake and on read-back;<br>• the envelope's and the payment's business;<br>• a payment event other than `succeeded`;<br>• rounding, disagreeing decimals and three-decimal currencies;<br>• a refund in an unknown state, an open dispute;<br>• the environment's host and the environment on intake;<br>• the provider binding of the route;<br>• the API key's retirement and purpose, the read-back's rate, the overlap confirmation, the truncation flag;<br>• the schema binding and the downgrade guard | 22 of 22 caught. Two test defects were found on the way, and both are corrected in `48115cd`:<br>• A62-13 first failed without any mutant. The binding check accepted null values: a CHECK whose expression is unknown passes. The check now has `IS NOT NULL` terms.<br>• The three-decimal mutant survived while the cases used KWD, which the allow-list does not hold. They now use BHD. |
| Frontend `api:check`, `typecheck` | Passed |
| Frontend `lint` (whole project), `build`, `build:check` | Passed. The build gives only the existing chunk-size warning; the bundle check found no secret, key, token or backend setting |
| Frontend unit suite | 862 of 863 passed, the 5 new Whop cases among them. A1-11 failed once: it is the intermittent focus test that T.F fixes ([PR 39](https://github.com/nebo23/tracking_sys/pull/39)), and this branch does not carry that fix |
| Journey 19 (integrations), with the Whop step: add a live source, check the setup dialog and the card, post a signed payment and its retry (200), and a wrong signature (401) | Passed in Chromium (27.4 s) and Firefox (31.7 s), on the stack `tracking-e2e-h1` (56464, 8040, 5213) |

## 4. Not covered here

- **Whop's API.** Nothing contacted Whop. The owner's sandbox check ([guide](../../docs/engineering/live-checks/whop.md)) confirms:
  - the envelope's account field;
  - the shapes of the payment, refund and dispute;
  - that the signature verifies with the secret's text as its key.
- **Refunds and disputes in the read-back.** It reads payments only, as WA-8 states; refunds and disputes arrive by the webhook.
- **A refund that fails after it succeeded.** It is not reversed. This is the same open owner decision as O-2 of the Stripe merge review, and live use waits for it.
- **The native `tracking_sys`.** It stays at `0044_stripe_payments` until the owner upgrades it, after this pull request merges and after a verified backup.
