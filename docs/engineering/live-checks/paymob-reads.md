# Live check: Paymob lookups (unit 021-A6.4)

The owner runs this check (D-120 (4)) with their own Paymob merchant account on this workstation, **in Paymob's test mode only**. No real payment, no customer data and no spending: test-mode transactions use Paymob's test cards and move no money.

Connect only reads. A lookup asks Paymob for a token with the merchant's API key, then reads one transaction by its ID, or asks for an order's last transaction and reads that one by its ID ([fact sheet](../../../specs/021-growth-backlog/fact-sheet-021-a6-4-paymob-reads.md)). Connect never refunds, voids or captures. No public callback address is needed for this check: a lookup is an outbound read from the workstation.

## What the owner prepares (in the Paymob dashboard, test mode)

1. **The API key.** Settings, Account info, API Key. Connect seals it and never shows it again.
2. **A test-mode transaction.** Take a small payment with one of Paymob's test cards through a test integration. Note its transaction ID and its order ID from the dashboard's transaction list.
3. **Optional, test mode only: a refund.** Refund part of that test transaction from the dashboard, then note the refund's transaction ID. This is the owner's own action in Paymob; Connect does not write to Paymob.

## `.env` (ignored file, main checkout)

```
TRACKING_PAYMENTS_PAYMOB_ENABLED=true
TRACKING_PAYMENTS_PAYMOB_READS_ENABLED=true
```

The API key is never put in `.env`: it is entered in Connect and sealed. This unit adds no migration.

## Steps

1. Start Connect (`python -m app.local_live`).
2. Open a client, then Collect, Integrations, Payments, Paymob payments. Add a Paymob source if the client has none. For this check, the HMAC secret can be the dashboard's, and the live integration IDs are the merchant's live integrations, never the test one.
3. On the source, choose Save read key and paste the API key. The card then shows the read key as saved.
4. Choose Look up a payment, by transaction ID, with the test transaction of "What the owner prepares", step 2.
5. Look it up again by its order ID.
6. If step 3 of the preparation was done, look up the refund by its transaction ID, then by the order ID.
7. Look up an ID that does not exist, such as `1`.
8. Replace the read key with a wrong value of the same shape (change one character), and look up the transaction again. Then save the right key again.

## Expected result

- **Steps 4 to 6:** Found, Not counted, "A test-mode payment; it is not counted." Test-mode transactions carry `is_live: false`, so nothing posts and the revenue figures do not change (amendment A1 of D-067).
- **Step 7:** Not found. Nothing is stored.
- **Step 8:** "Paymob refused the read key." Nothing is stored. With the right key, the lookup works again.
- **The card's deliveries** do not change: lookups are not callback deliveries.
- **Nothing personal is stored:** no card, billing, customer or item detail in Connect, and the key and the token appear in no log.

Record these facts in the evidence, without any key, token, card or customer value:

- whether the token request accepted the dashboard's API key, and its answer status (200 or 201);
- whether the answer by ID carried `is_live`, `is_refund`, `is_void`, `parent_transaction` and `order.id`, and the form of `created_at`;
- whether the order inquiry accepted the token in the body, as a Bearer header, or both (Connect sends both);
- the status of the unknown ID (404 expected) and of the wrong key (401 or 403 expected);
- if a refund was made, whether it carried its parent's order ID (the D-070 assumption).

A fact that differs from the fact sheet goes back to the owner before anything changes.

## Removing access

Choose Replace read key only to rotate it. To remove access, regenerate the API key in the Paymob dashboard, or turn the source off in Connect. A lookup needs an active source.

## Limits

- Test mode never posts revenue. A live transaction posts only when its integration ID is declared live on the source, as a callback would (D-070). Live payments stay gated with production (020).
- Lookups by the merchant's own order reference (`merchant_order_id`), scheduled reads and the other transactions of an order are not part of this unit.
- At most 10 lookups per source every 10 minutes.
