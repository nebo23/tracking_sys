# Spec 021-A6.1: Stripe fact sheet and contract

Read: 2026-12-01, Africa/Cairo. The first reading was for the Wave A request ([wave-a-preparation.md](wave-a-preparation.md), section 8); this is the second reading, made before any code, with the pages' own sentences checked.

Approved: GP-04 and WA-7 (D-122):
- one financial authority per payment rail, with the B1.1 overlap confirmation in both orders; disputes held, never counted as refunds; test or sandbox sources post nothing;
- the merchant creates the webhook endpoint in the Dashboard pinned to `2026-11-18.endive` and pastes its `whsec_` secret and a read-only restricted key, both sealed;
- test mode only for the owner's check.

Status: built on `codex/spec-021a61-stripe`, stacked on unit A4.2 (`codex/spec-021a42-gohighlevel`, PR 37) because migration `0044` follows `0043`. Nothing here called Stripe or used a Stripe account.

## 1. Facts

1. **Signature** ([webhooks](https://docs.stripe.com/webhooks), "Verify signatures manually").
   - `Stripe-Signature` carries `t` ("The timestamp when this event was signed by Stripe"), one or more `v1` and, for sandbox events, `v0`. "Ignore signature schemes other than `v1`, and use only the `t` and `v1` entries for verification." The debug entries `secret`, `destination` and `payload` "aren't covered by the HMAC".
   - The signed string is the timestamp, the character `.` and "the unmodified HTTP request body". "Compute an HMAC with the SHA-256 hash function. Use an active endpoint signing secret as the key". The examples are 64 hexadecimal characters.
   - "Use a constant-time string comparison to compare the expected signature to every `v1` signature", then reject a timestamp outside the tolerance. "Our libraries have a default tolerance of 5 minutes"; "Don't use a tolerance value of `0`."
   - Rolling a secret keeps the previous one active "for up to 7 days", and "Stripe generates one signature for each secret". A retry gets a new timestamp and signature. The secret begins with `whsec_`.
2. **Delivery** (same page).
   - Live mode: "up to three days with an exponential back off"; a sandbox: "three times over the course of a few hours".
   - "Stripe doesn't guarantee the delivery of events in the order that they're generated." "Don't use `created` to determine event order ... Track event IDs to identify duplicate deliveries instead." Rarely two events are sent for one change: "use the ID of the object in `data.object` along with the `event.type`".
3. **Events** ([types](https://docs.stripe.com/api/events/types)).
   - `charge.succeeded` ("Occurs whenever a charge is successful") and `charge.captured` ("a previously uncaptured charge is captured") carry a Charge.
   - `refund.created`, `refund.updated` and `refund.failed` carry a Refund. `charge.refunded` carries the Charge and says "Listen to `refund.created` for information about the refund."
   - `charge.dispute.created` and `charge.dispute.closed` ("the dispute status changes to `lost`, `warning_closed`, or `won`") carry a Dispute; so do `charge.dispute.funds_withdrawn` and `charge.dispute.funds_reinstated`.
   - The Event has `id`, `type`, `created`, `livemode`, `api_version` ("used to render `data` when the event was created") and `data.object`.
4. **Objects** ([charge](https://docs.stripe.com/api/charges/object), [refund](https://docs.stripe.com/api/refunds/object), [dispute](https://docs.stripe.com/api/disputes/object)).
   - Charge: `amount`, "A positive integer representing how much to charge in the smallest currency unit"; `amount_captured`; `amount_refunded`; `captured`; `paid`; `status` "either `succeeded`, `pending`, or `failed`"; `currency` "in lowercase"; `created` in Unix seconds; `livemode`.
   - Refund: `amount` in the smallest unit; `charge`; `status` "`pending`, `requires_action`, `succeeded`, `failed`, or `canceled`"; `created`.
   - Dispute: `amount`; `charge`; `status` among `warning_needs_response`, `warning_under_review`, `warning_closed`, `needs_response`, `under_review`, `appeal_needs_response`, `appeal_under_review`, `won`, `lost` and `prevented`.
   - The ID prefixes (`ch_`, `re_`, `du_`, `evt_`) appear only in examples.
5. **Units** ([currencies](https://docs.stripe.com/currencies)). "All API requests expect `amount` values in the currency's minor unit." Zero-decimal currencies (for example JPY) take whole units. For ISK and UGX "the decimal amount is always `00`" (5 ISK is `500`), unlike their ISO exponent. Three-decimal currencies are not mentioned on the page read.
6. **Versions** ([versioning](https://docs.stripe.com/api/versioning)). "The current version is 2026-11-18.endive." "Webhook events use the API version that's set during your webhook's endpoint creation."
7. **Keys** ([keys](https://docs.stripe.com/keys), [restricted keys](https://docs.stripe.com/keys/restricted-api-keys)). "A RAK starts with `rk_live_` or `rk_test_`." Each resource is **None**, **Read** or **Write**, by default None. "Each mode has its own set of API keys, and objects in one mode aren't accessible to the other."
8. **Reads and limits** ([list charges](https://docs.stripe.com/api/charges/list), [rate limits](https://docs.stripe.com/rate-limits)). `GET /v1/charges` with `limit` 1 to 100, `starting_after` and a `created` interval; refunds and disputes list the same way. Live mode allows 100 requests per second and a sandbox 25; single endpoints 25.
9. **Status.** No new dependency: HMAC-SHA256 uses the standard library. The owner's live check uses a sandbox (test-mode keys) only (D-120 (4)) and needs no spending.

## 2. Contract

| Part | Contract |
|---|---|
| Source | A `payment_sources` row with provider `stripe` and region `global`, without live integration IDs. Created by `POST .../payment-sources/stripe` with a name, the endpoint's `whsec_` signing secret, a restricted key (`rk_test_` or `rk_live_`) and, when a store has store authority, `confirm_no_overlap` (GP-04, the B1.1 A1 order). Both secrets are sealed in `payment_source_secrets`, told apart by a new `purpose` (`signing` or `read`), never returned. `PUT .../payment-sources/{id}/stripe-keys` replaces either: the previous signing secret stays valid 24 hours, the previous read key retires at once. Off unless `TRACKING_PAYMENTS_STRIPE_ENABLED` while the `payments.processor_records` and `stripe.payments` rules are current. |
| Callback | `POST /payments/stripe/callback/{public_key}`, up to 256 KiB. `Stripe-Signature` must carry a `t` within 300 seconds of Connect's clock and a `v1` that is the hex HMAC-SHA256 of `t.raw body` under one of the source's live signing secrets, compared in constant time; `v0` is ignored. Otherwise 401, and an unknown, disabled or malformed key gets the same 401. 503 while Stripe is off. Every verified event answers 200. |
| Mapping | • `livemode: false`: `test_mode`, nothing posts.<br>• `charge.succeeded` or `charge.captured` with `captured`, `paid` and `status` `succeeded`: one sale (confirmed capture) of `amount_captured`, operation ID the charge ID, effective at the charge's `created`. Not captured: `not_posted`/`authorization`; pending or failed: `not_posted`.<br>• `refund.created`, `refund.updated` or `refund.failed` with `status` `succeeded`: one refund (confirmed adjustment) of its own `charge`; pending, `requires_action`, failed or cancelled: `not_posted`.<br>• `charge.dispute.created` and every open dispute: held, `not_posted`/`dispute_held`. `charge.dispute.closed` with `lost`: one chargeback of the dispute's amount against its charge; `won`, `warning_closed` or `prevented`: `not_posted`/`dispute_closed`.<br>• Every other type: `unmapped`/`unsupported_event`.<br>• A currency outside the ISO two- and zero-decimal sets, ISK and UGX, or an unreadable object: `unmapped`. |
| Duplicates | Each posting's delivery ID is the object ID with a digest of its posted state, never the event ID, so a repeated event, the rare second event for one change and the same object read back all store nothing new. Every verified event leaves one diagnostic row (30 days). |
| Reconciliation | `POST .../payment-sources/{id}/reconcile` with `days` from 1 to 30, by an Owner or Admin of an active Stripe source, at most once per source every 10 minutes. With the sealed restricted key Connect reads `GET /v1/charges`, `/v1/refunds` and `/v1/disputes` created in that window, 100 a page and at most 10 pages each (`truncated` when more remain), and maps every object exactly as its event. The answer counts what was read, stored, a duplicate, not posted, test mode and unmapped. (Since the O-4 follow-up, its `reasons` also names why each object was not counted: [contract](contract-021-a6-readback-reasons.md).) A refused key answers 409 `read_key_rejected`; a throttle or outage 503. Audited as `payment_source.reconciled`. |
| Ledger | Intake `stripe` with the source as its reference; source account `stripe`. A refund or chargeback names its charge, which the ledger resolves (or holds as `parent_missing` until the charge arrives). The B1.1 overlap check covers Stripe sources in both orders, since they are payment sources. |
| Schema | Migration `0044_stripe_payments`: the provider, region and live-integration checks of `payment_sources` admit Stripe; `payment_source_secrets` gains `purpose` with its version unique per purpose; diagnostics gain `unsupported_event`, `dispute_held` and `dispute_closed`; `revenue_evidence` admits the intake `stripe`; the audit action `payment_source.reconciled`. The downgrade refuses stored Stripe state. |
| Interface | A Stripe card on the Payments tab: add a source (name, signing secret, restricted key, the overlap confirmation when needed), setup steps (the endpoint address, API version `2026-11-18.endive`, the seven events, the restricted key's Read permissions), replace keys, read the last 30 days, rename, turn off or on. English and Arabic. |
| Not read or kept | Customers, payment methods, billing details, metadata, descriptions, receipts, balance transactions, invoices and subscriptions (`invoice.paid` is a later proposal); no raw body is kept (WA-12). |

## 3. Points that do not change WA-7

- **Signed body.** Stripe signs the whole body, so a refund's `charge` and an event's `livemode` are trusted; no declared-ID rule like Paymob's D-070 is needed.
- **Disputes.** GP-04 holds a dispute until it closes; only a lost dispute posts, as a chargeback, so nothing needs reversing.
- **Account.** The endpoint's own secret binds a delivery to the merchant's account; Connect does not read the account object, so the restricted key needs Read on charges, refunds and disputes only.
