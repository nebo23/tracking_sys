# Spec 021-A6.2: Whop fact sheet and contract

Read: 2026-12-01, Africa/Cairo. The first reading was for the Wave A request ([wave-a-preparation.md](wave-a-preparation.md), section 9); this is the second reading, made before any code, with the pages' own sentences checked. A third reading on 2026-12-04, before the implementation, found nothing that changes sections 1 and 2 (section 4).

Approved: GP-04 and WA-8 (D-122):
- one financial authority per payment rail, with the B1.1 overlap confirmation in both orders; disputes held, never counted as refunds; test or sandbox sources post nothing;
- an Account API key and a Standard Webhooks secret per source; a sandbox source is flagged test and posts nothing.

Status: prepared on `codex/spec-021a62-whop` while PR 37 and PR 38 were open (the D-120 limit). Implemented on the same branch after both merged, with `main` at `e60f5fa` merged in (section 4 and the [evidence](evidence-021-a6-2-whop.md)). Nothing called Whop or used a Whop account.

## 1. Facts

1. **Signature** ([webhooks](https://docs.whop.com/developer/guides/webhooks)).
   - Whop uses Standard Webhooks. The headers `webhook-id`, `webhook-timestamp` and `webhook-signature` "are contractually frozen".
   - "Whop signs the string `{webhook-id}.{webhook-timestamp}.{raw body}` with HMAC-SHA256"; the header holds "the result in base64: `v1,<signature>`".
   - The key is the secret "exactly as Whop gave it to you — a `ws_` string. Don't strip the prefix, and don't base64-encode it."
   - "Reject a request if its `webhook-timestamp` is more than 5 minutes from the current time." Several signatures in one header are not described.
2. **Delivery** (same page).
   - "Whop retries 12 times with increased delays", about 71 hours in all. "The sequence of deliveries isn't guaranteed."
   - "Respond with a 2xx status in less than 5 seconds." Whop does not follow redirects.
   - After 72 hours of failures with 10 or more failed deliveries, "Whop disables the webhook"; events sent meanwhile are not redelivered.
   - "Each retry of a delivery has the same `webhook-id`. Store the `webhook-id` and ignore duplicates."
3. **Events** (same page).
   - Payments: `payment.created`, `payment.authorized`, `payment.pending`, `payment.requires_action`, `payment.succeeded`, `payment.failed`, `payment.canceled`. Refunds: `refund.created`, `refund.updated`. Disputes: `dispute.created`, `dispute.updated`. Memberships: `membership.activated`, `membership.updated`, `membership.trial_ending_soon`.
   - The envelope has `id`, `type`, `api_version`, `api_version_date`, `timestamp`, `account_id` and `data`. "Webhooks pinned before `2026-08-14` — and webhooks without a pin — receive the account field as `company_id` instead of `account_id`." The refund events link to the legacy API pages.
   - No envelope field tells a sandbox event apart.
4. **Objects** ([payment](https://docs.whop.com/api-reference/payments/payment.md), [refund](https://docs.whop.com/api-reference/refunds/refund.md), [dispute](https://docs.whop.com/api-reference/disputes/dispute.md)).
   - Payment: "Payment ID, prefixed `pay_`". `status` is one of `draft`, `open`, `authorized`, `paid`, `pending`, `uncollectible`, `unresolved` and `void`, with a `substatus` (for example `succeeded`, `failed`, `refunded`). Money fields such as `total` ("the price after discounts, plus any tax added on top") are objects whose `amount` is "The amount in major units, as an exact decimal string", with `currency` and `decimals`. `currency` is lowercase ISO 4217. `created_at` and `paid_at` ("When the money was collected") are ISO 8601. `account_id` is "The account that received the payment, prefixed `biz_`." No sandbox flag.
   - Refund: "prefixed `rf_`"; `amount` is a money object; `status` is `pending`, `requires_action`, `succeeded`, `failed` or `canceled`; `payment_id` is "The payment this refund reverses".
   - Dispute: "prefixed `dspt_`"; `amount` is a number, "The disputed amount, in whole units of `currency`"; `status` is one of `needs_response`, `warning_needs_response`, `under_review`, `warning_under_review`, `generating_response`, `won`, `lost`, `prevented` and `warning_closed`; the payment is `payment.id`.
5. **Keys** ([auth](https://docs.whop.com/developer/guides/auth-scoping.md)). "An Account API key authenticates your server as one account", sent as `Authorization: Bearer <API_KEY>` from the server only. Keys carry their own permission set; listing payments needs `payment:basic:read`. A read-only preset is not named; the page advises a custom permission set "rather than leaving them on Admin".
6. **Sandbox** ([sandbox](https://docs.whop.com/developer/guides/sandbox.md)). The API is `https://sandbox-api.whop.com/api/v1`. Sandbox and production "share no accounts, keys, products, or webhooks, and their keys look identical".
7. **Reads** ([list payments](https://docs.whop.com/api-reference/payments/list-payments.md)). `GET /payments` lists "newest first", with `created_after` and `created_before` (ISO 8601), the cursor `after` from `page_info.end_cursor`, and `first` up to 100 (default 20).
8. **Limits.** No rate-limit page could be read (the address answered with a sign-in page). No new dependency is needed.

## 2. Contract proposed for implementation

| Part | Contract |
|---|---|
| Source | A `payment_sources` row with provider `whop`, region `global`, no live integration IDs, and two new columns: `account_ref`, the receiving business (`biz_...`), and `environment` (`live` or `sandbox`), both required for Whop and empty for the others. Created by `POST .../payment-sources/whop` with a name, the business ID, the environment, the webhook's `ws_` secret, an Account API key with `payment:basic:read` and, when a store has store authority, `confirm_no_overlap` (GP-04). Both secrets are sealed (`purpose` `signing` and `read`, from A6.1) and never returned; `PUT .../whop-keys` replaces either as for Stripe. Off unless `TRACKING_PAYMENTS_WHOP_ENABLED` while `payments.processor_records` and `whop.payments` are current. |
| Callback | `POST /payments/whop/callback/{public_key}`, up to 256 KiB. `webhook-signature` must hold a `v1,<base64>` entry that is the HMAC-SHA256 of `webhook-id.webhook-timestamp.raw body` under a live `ws_` secret (the secret's text as the key), compared in constant time, with the timestamp within 300 seconds; several space-separated entries are accepted. Otherwise 401, as for an unknown, disabled or non-Whop key. Every verified delivery answers 200 within the 5 seconds Whop allows. |
| Binding | The envelope's `account_id`, or `company_id` for an older pin, must equal the source's business, and a payment's own `account_id` too; otherwise `unmapped`/`account_mismatch` and nothing posts. |
| Mapping | • A sandbox source: every event `test_mode`, nothing posts (WA-8).<br>• `payment.succeeded` with `status` `paid`: one sale of `total`, converted exactly from its decimal string to minor units by the currency's exponent (`decimals` must agree), operation ID the payment ID, effective at `paid_at` (or `created_at`). Other payment events and statuses: `not_posted` (`pending`, `authorization` or `failed`).<br>• `refund.created` or `refund.updated` with `status` `succeeded`: one refund of its `payment_id`; other statuses `not_posted`.<br>• `dispute.created` and `dispute.updated`: held (`dispute_held`); `lost`: one chargeback of the disputed amount, converted exactly (a number with more decimals than the currency allows is `invalid_amount`), against `payment.id`; `won`, `warning_closed` and `prevented`: `dispute_closed`.<br>• `membership.*` never posts money (free and trial memberships exist): `unsupported_event`, like every other type.<br>• Currencies outside the ISO zero- and two-decimal sets are refused. |
| Duplicates | The diagnostic row is keyed by `webhook-id`; postings take their delivery ID from the object's posted state, so a retry, a second event for one change and a read-back store nothing new. |
| Read-back | `POST .../payment-sources/{id}/reconcile` (the A6.1 route) for a Whop source reads `GET /payments` created in the last 1 to 30 days with the sealed key on the source's environment's host, `first=100`, at most 10 pages, once per source every 10 minutes, and maps each payment as `payment.succeeded`. Refunds and disputes come from the webhook only in this unit. |
| Schema | Migration `0045_whop_payments`: the provider `whop` and its region and integration checks; `account_ref` (`^biz_[A-Za-z0-9]{1,60}$`) and `environment` with their checks; the reason `account_mismatch`; the intake `whop`. The downgrade refuses stored Whop state. |
| Interface | A Whop card on the Payments tab beside Stripe: add a source (name, business ID, environment, secret, key, overlap confirmation when asked), setup steps (the webhook address, its events and the key's permission), replace keys, read the last 30 days, rename, turn off or on. English and Arabic. |
| Not read or kept | Buyers, emails, memberships, products, plans, shipping addresses, payment methods, fees and metadata; no raw body (WA-12). |

## 3. Points that do not change WA-8

- **Sandbox flag.** No event says it is a sandbox event, so the flag is the source's `environment`, chosen when the source is added; sandbox and production share no webhooks, so a sandbox webhook only reaches a sandbox source.
- **Signature key.** Whop's text says to use the `ws_` secret as given; the owner's sandbox check confirms that the key is the secret's text, before any live source.
- **Dispute amounts.** A number "in whole units" is converted exactly; only a lost dispute posts, as for Stripe, and the live check records a dispute's shape.
- **Rate limits.** Not stated; the read-back stays at 10 pages and once per 10 minutes.

## 4. As built (2026-12-04)

**The third reading.** Whop's webhooks, payment, refund, dispute, list-payments and sandbox pages were read again on 2026-12-04. Sections 1 and 2 hold. Four details were added:
- the webhook page also lists `shipping_address.changed` and `dispute_alert.created`. Connect does not read them: they are `unsupported_event`;
- a dispute's `payment` is a nested object with `id`;
- the list's `page_info` has `has_next_page` and `end_cursor`;
- the list takes an optional `account_id` filter. Connect does not send it: the key belongs to one account, and each payment's `account_id` is checked.

**The contract, as implemented** (`backend/app/payments/whop.py`, `backend/app/services/payments.py`, `backend/app/api/payments.py`, migration `0045_whop_payments`):

| Point | As built |
|---|---|
| Inputs | `business_id` is `biz_` and 1 to 60 letters or digits. `environment` is `live` or `sandbox`. The webhook secret is `ws_` and 8 to 250 printable characters. Whop does not document the shape of an API key, so the key is accepted as 16 to 512 printable characters without spaces. The business and the environment cannot be changed after creation. |
| Answers | `PaymentSourceResponse` gains `account_ref` and `environment`, both null for Paymob and Stripe sources. `ReconcileResult` gains `payments`, null for a Stripe source. For a Whop source, `charges`, `refunds` and `disputes` are 0. |
| Signature | The timestamp is checked after a signature has matched, as for Stripe. Entries other than `v1` (for example `v1a`) are ignored. The ID and the timestamp are both part of the signed text, so changing either breaks the signature. |
| Binding | The envelope's account is `account_id`, or `company_id` when `account_id` is absent. A payment without `account_id` is `account_mismatch`: no money posts unless its business is proven. |
| Payment states | `authorized` is `authorization`. `draft`, `open` and `pending` are `pending`. `void`, `uncollectible` and `unresolved` are `failed`. Any other state but `paid` is `unsupported_state`. The other payment events post nothing, whatever the state: `created`, `pending` and `requires_action` are `pending`, `authorized` is `authorization`, and `failed` and `canceled` are `failed`. |
| Amounts | A total of 0 is `invalid_amount`, as for Stripe. A JSON number is parsed as an exact decimal, so a dispute of `49.99` is 4,999 minor units. A value with more decimals than its currency allows is refused. |
| Times | A sale takes effect at `paid_at`, or at `created_at` when `paid_at` is absent. A `paid_at` that is present but unreadable is `invalid_time`. A refund and a dispute take effect at their `created_at`. |
| Read-back | The rate scope is per provider (`whop-reconcile`), once per source every 10 minutes. The read sends `first=100` and `created_after`, and follows `after=end_cursor` while `has_next_page` is true, for at most 10 pages. |
| Schema | `payment_sources.account_ref` (varchar 64) and `environment` (varchar 16), with the check `valid_account_binding`: both are set, never null, for `whop`, and empty for every other provider. The `IS NOT NULL` terms matter, because PostgreSQL accepts a check whose expression is unknown. The reason `account_mismatch` and the intake `whop` are added. No grant changes, because the two columns are never updated. |
