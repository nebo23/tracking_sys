# Live check: Whop payments (unit 021-A6.2)

The owner runs this check (D-120 (4)) with their own Whop account on this workstation, **in Whop's sandbox only** (`sandbox.whop.com`, API `https://sandbox-api.whop.com/api/v1`). No real payment, no customer data and no spending: the sandbox's businesses, keys and payments are separate from production and move no money.

Connect only receives and reads. The owner creates the webhook and the API keys in Whop; Connect never writes to Whop.

## What the owner creates (in Whop's sandbox)

1. **A business.** Note its ID (`biz_...`), shown in the business's settings.
2. **Connect's API key** for that business, with the permission `payment:basic:read` and nothing else. It is entered in Connect.
3. **A temporary API key** with the permission `developer:manage_webhook`. It is used only in PowerShell, to create the webhook in step 3 and to remove it at the end. Whop's pages set a webhook's version when the webhook is created with the API ([webhooks guide](https://docs.whop.com/developer/guides/webhooks), [create webhook](https://docs.whop.com/api-reference/webhooks/create-webhook), read on 2026-12-05).

## `.env` (ignored file, main checkout)

```
TRACKING_PAYMENTS_WHOP_ENABLED=true
```

No key or secret goes in `.env`. Connect's key and the webhook secret are entered in Connect and sealed; the temporary key is typed at a prompt and never saved. Production callbacks wait for 020.

## Steps

1. Start Connect (`python -m app.local_live`) and the tunnel.
2. Open a client, then go to Collect, Integrations, Payments, Whop payments, Add Whop source. Enter:
   - a name;
   - the business ID;
   - the environment **Sandbox: tests only**, the default;
   - Connect's API key. Leave the webhook secret empty.

   Connect creates the source **off** and shows its callback address and the setup steps.
3. Create the webhook, pinned to the API version Connect reads, in PowerShell:

   ```powershell
   $token = Read-Host "Temporary key with developer:manage_webhook"
   $body = @{
     url = "<the callback address shown by Connect>"
     api_version_date = "2026-12-04-1"
     resource_id = "<the biz_ ID>"
     events = @("payment.succeeded", "refund.created", "refund.updated", "dispute.created", "dispute.updated")
   } | ConvertTo-Json
   $hook = Invoke-RestMethod -Method Post -Uri "https://sandbox-api.whop.com/api/v1/webhooks" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body $body
   $hook.api_version_date
   $hook.webhook_secret
   ```

   `api_version_date` must read `2026-12-04-1`. Whop returns `webhook_secret` (`ws_...`) only in this answer. Note `$hook.id` for the removal.
4. In Connect, choose **Turn on** first: the card asks to save the webhook secret first. Then choose **Replace keys**, paste the `ws_` secret and choose **Turn on**: the card shows **Receiving**. Run `Remove-Variable body, hook` in PowerShell.
5. In the sandbox, buy a product of the business with a test card, refund part of it, and open a dispute if the sandbox allows it.
6. In Connect, choose Read the last 30 days on the source.
7. Optional: create a second webhook in the same way, save its secret with Replace keys, delete the first webhook, and make another test payment.

## Expected result

- **Before the secret.** Turn on answers `webhook_secret_required`, and a delivery answers 401: the source is off.
- **Steps 5 and 6.** Every delivery answers 200 and is recorded as a test: nothing posts, because every event of a sandbox source is a test (WA-8), and Connect sends no request to Whop's production API for it. The read-back calls `sandbox-api.whop.com` with `Api-Version-Date: 2026-12-04-1` and counts the sandbox's payments as tests. The card lists nothing under Not counted: every payment of a sandbox source is a test before any other rule, so none carries a reason ([contract](../../../specs/021-growth-backlog/contract-021-a6-readback-reasons.md)).
- **The card's deliveries.** After a reload, the source shows Deliveries in the last 30 days: every signed delivery of step 5, and later of step 7, Whop's retries included, under Test mode, never counted. The read-back of step 6 adds nothing to these counts: they hold webhook deliveries only. A delivery refused for its signature is not counted ([contract](../../../specs/021-growth-backlog/contract-021-a6-delivery-counts.md)).
- **A wrong secret.** With one character of the secret changed in Connect, deliveries answer 401 in the API log.
- **Step 7.** The payment after the change is accepted with the new secret.
- **Nothing personal is stored.** No buyer, email, membership, product, plan, payment method or metadata is kept in Connect.
- **Record in the evidence:**
  - the delivered envelopes' `api_version_date` and account field (`account_id` expected);
  - the shape of `data` for each type, including a refund's `payment_id` and a dispute's `amount` and `payment`;
  - whether the signature verified with the `ws_` secret's text as the key;
  - the read-back counts.

## Removing access

Delete the webhook (`$hook.id`) and both API keys in Whop, then turn the source off in Connect.

## Limits

- A sandbox source never posts revenue and never calls Whop's production API. A live source of a real business stays gated with production (020). There, a payment posts only after `GET https://api.whop.com/api/v1/payments/{id}`, with the source's key and the same version, returns the same payment of the same business. A 404 or another business's payment posts nothing (`account_mismatch`). An outage or a refused key answers 503, so that Whop delivers the event again.
- Whop keeps a webhook without a pin on its initial payload shape. Its events, and those of any version other than `2026-12-04-1`, post nothing (`unsupported_event`).
- Memberships, products, plans and payouts are not read; membership events post nothing.
- The read-back reads payments only; refunds and disputes arrive by the webhook.
- A refund that fails after it succeeded is not reversed. This is the same open decision as O-2 of the Stripe merge review.
