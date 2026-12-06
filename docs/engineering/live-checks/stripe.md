# Live check: Stripe payments (unit 021-A6.1)

The owner runs this check (D-120 (4)) with their own Stripe account on this workstation, **in a sandbox with test keys only**. No real payment, no customer data and no spending: Stripe sandboxes are free, and test cards move no money.

Connect only receives and reads. The owner creates the webhook endpoint and the restricted key in Stripe; Connect never writes to Stripe.

## What the owner creates (in a Stripe sandbox)

1. **Webhook endpoint.** Developers, Webhooks, Add endpoint:
   - URL: the source's callback address from Connect (step 2 below), served through the owner's HTTPS tunnel: `https://<tunnel host>/payments/stripe/callback/ppk_...`.
   - API version: `2026-11-18.endive`.
   - Events: `charge.succeeded`, `charge.captured`, `refund.created`, `refund.updated`, `refund.failed`, `charge.dispute.created` and `charge.dispute.closed`.
   - Note the endpoint's signing secret (`whsec_...`).
2. **Restricted key.** Developers, API keys, Create restricted key: **Read** on Charges, Refunds and Disputes, **None** on everything else. Note the key (`rk_test_...`); Stripe shows it once.

## `.env` (ignored file, main checkout)

```
TRACKING_PAYMENTS_STRIPE_ENABLED=true
```

The keys are never put in `.env`: they are entered in Connect and sealed. Production callbacks wait for 020.

## Steps

1. Start Connect (`python -m app.local_live`) and the tunnel.
2. Open a client, then Collect, Integrations, Payments, Stripe payments, Add Stripe source. Enter a name, the signing secret and the restricted key. Copy the callback address from the setup dialog into the endpoint of "What the owner creates", step 1.
3. In the sandbox, take a test payment of a small amount with one of the test cards on Stripe's testing page, refund part of it, and make a second payment with the test card that page lists for disputes. (Connect's fact sheet did not read the testing page; the owner takes the numbers from it.)
4. In Connect, choose Read the last 30 days on the source.
5. Replace the signing secret in Stripe (Roll secret) and in Connect (Replace keys), then take another test payment.

## Expected result

- **Steps 3 and 4:** every delivery answers 200 and is recorded as test mode: nothing posts, because sandbox events are `livemode: false` (GP-04). The read-back counts the sandbox's charges, refunds and disputes, all in test mode. The card lists nothing under Not counted: test mode is decided before any other rule, so a test key's objects carry no reason ([contract](../../../specs/021-growth-backlog/contract-021-a6-readback-reasons.md)).
- **The card's deliveries.** After a reload, the source shows Deliveries in the last 30 days: every signed delivery of step 3, and later of step 5, under Test mode, never counted, and none under Counted. The read-back of step 4 adds nothing to these counts: they hold webhook deliveries only. A delivery refused for its signature is never counted, since nothing is recorded before the signature is verified ([contract](../../../specs/021-growth-backlog/contract-021-a6-delivery-counts.md)).
- **A wrong secret** (change one character in Connect) answers 401 in the API log.
- **Step 5:** the payment after the roll is accepted with the new secret.
- **Nothing personal is stored:** no customer, card, billing detail, description or metadata in Connect.
- Record in the evidence: the delivered events' shape (`data.object` of each type), whether the refund event carried `livemode`, and the read-back counts.

## Removing access

Delete the endpoint and the restricted key in Stripe, then turn the source off in Connect.

## Limits

- A sandbox never posts revenue; posting live payments needs live keys, which stay gated with production (020).
- `invoice.paid`, subscriptions, payouts and balance transactions are not read.
- A refund that fails after it succeeded is not reversed: Stripe's refund events are read as they arrive.
