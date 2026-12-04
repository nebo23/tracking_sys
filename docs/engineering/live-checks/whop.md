# Live check: Whop payments (unit 021-A6.2)

The owner runs this check (D-120 (4)) with their own Whop account on this workstation, **in Whop's sandbox only** (`sandbox.whop.com`). No real payment, no customer data and no spending: the sandbox's businesses, keys and payments are separate from production and move no money.

Connect only receives and reads. The owner creates the webhook and the API key in Whop; Connect never writes to Whop.

## What the owner creates (in Whop's sandbox)

1. **A business.** Note its ID (`biz_...`), shown in the business's settings.
2. **An API key** for that business with the permission `payment:basic:read`. Save it for the source setup.

## `.env` (ignored file, main checkout)

```
TRACKING_PAYMENTS_WHOP_ENABLED=true
```

The secret and the key are never put in `.env`: they are entered in Connect and sealed. Production callbacks wait for 020.

## Steps

1. Start Connect (`python -m app.local_live`) and the tunnel.
2. Open a client, then go to Collect, Integrations, Payments, Whop payments, Add Whop source. Enter:
   - a name;
   - the business ID;
   - the environment **Sandbox: tests only**;
   - the API key. Leave the webhook secret empty.

   Connect creates a disabled source and shows its callback address. Create a v1 webhook on the sandbox business using that HTTPS address. Pin the payload date to `2026-08-14` and select `payment.succeeded`, `refund.created`, `refund.updated`, `dispute.created` and `dispute.updated`. Use **Replace keys** to save its `ws_` secret, then **Turn on** the source.
3. In the sandbox, buy a product of the business with a test card, refund part of it, and open a dispute if the sandbox allows it.
4. In Connect, choose Read the last 30 days on the source.
5. Replace the webhook secret in Whop and in Connect (Replace keys), then make another test payment.

## Expected result

- **Steps 3 and 4.** Every delivery answers 200 and is recorded as a test: nothing posts, because every event of a sandbox source is a test (WA-8). The read-back calls `sandbox-api.whop.com` and counts the sandbox's payments as tests.
- **A wrong secret.** With one character of the secret changed in Connect, deliveries answer 401 in the API log.
- **Step 5.** The payment after the change is accepted with the new secret.
- **Nothing personal is stored.** No buyer, email, membership, product, plan, payment method or metadata is kept in Connect.
- **Record in the evidence:**
  - the delivered events' envelope: whether it carries `account_id` or `company_id`;
  - the shape of `data` for each type, including a refund's `payment_id` and a dispute's `amount` and `payment`;
  - whether the signature verified with the `ws_` secret's text as the key;
  - the read-back counts.

## Removing access

Delete the webhook and the API key in Whop, then turn the source off in Connect.

## Limits

- A sandbox source never posts revenue. Posting live payments needs a live source of a real business, which stays gated with production (020).
- Memberships, products, plans and payouts are not read; membership events post nothing.
- The read-back reads payments only; refunds and disputes arrive by the webhook.
- A refund that fails after it succeeded is not reversed. This is the same open decision as O-2 of the Stripe merge review.
