# Live check: Kashier payments (unit 021-A6.3)

The owner runs this check (D-120 (4), D-136 (4)) with their own Kashier account, **in Kashier's test mode only**: test keys, a test card and test payments. No real payment, no customer data and no spending.

This check gives Connect nothing and does not use it. Kashier sends webhooks only to a public HTTPS address, and Connect's callback is not public before Spec 020. The check answers the three questions that keep every Kashier amount from counting ([fact sheet](../../../specs/021-growth-backlog/fact-sheet-021-a6-3-kashier.md), section 3):
- the unit of `data.amount` in a webhook, for a payment and for a refund;
- how Connect can trust the operation, which Kashier does not sign;
- whether a source's mode can be told from its keys.

## What the owner needs (in Kashier's dashboard, test mode)

1. **Test mode** switched on in the dashboard.
2. **A test webhook** for the events `pay` and `refund`. It can point to any HTTPS address you choose: nothing needs to receive it, because Kashier records the body of every attempt.
3. **The test Secret Key** (`ksk_test_...`) with only the read permissions **Transactions** and **Webhooks log**. It is typed at a PowerShell prompt and never saved.

## `.env`

No change: this check does not run Connect.

## Steps

1. Create a test payment of exactly **123.45 EGP**: an amount with non-zero piasters that differs from the documentation's examples. Use a payment link in the test dashboard, or a payment session with `"amount": "123.45"` and `"currency": "EGP"`. Pay it with a test card from Kashier's testing page. If you create a payment session, you may also set its `serverWebhook` to the same address: a per-session webhook is not filtered by event, so it also receives the partial refund.
2. From the dashboard's page for that transaction, still in test mode, refund **23.45 EGP** of it as a partial refund.
3. Note three values from the dashboard: the payment's `transactionId`, the refund's `transactionId` and the order's `merchantOrderId`.
4. Read Kashier's records in PowerShell. The key goes raw in `Authorization`, without `Bearer`:

   ```powershell
   $secure = Read-Host "Test Secret Key (ksk_test_...)" -AsSecureString
   $headers = @{ Authorization = [System.Net.NetworkCredential]::new('', $secure).Password }
   $api = "https://test-api.kashier.io"
   Invoke-RestMethod -Uri "$api/v2/webhooks/records/transaction/<payment transactionId>" -Headers $headers | ConvertTo-Json -Depth 12
   Invoke-RestMethod -Uri "$api/v2/webhooks/records/transaction/<refund transactionId>" -Headers $headers | ConvertTo-Json -Depth 12
   Invoke-RestMethod -Uri "$api/v3/payment/orders?search=<merchantOrderId>" -Headers $headers | ConvertTo-Json -Depth 12
   Remove-Variable secure, headers
   ```

   The answers contain test card and customer fields. Do not paste them anywhere: copy only the values of the next section.
5. In the dashboard, compare the test Payment API Key with the live one, without copying either.

## What to send back

Only these values, never a key, a card number, a customer's details or a whole payload:

- **The payment's record**, from its `payload`: `event`; `data.status`; `data.amount` exactly as written, with or without quotes and decimals; `data.currency`; `data.signatureKeys`. From the record itself: `mode`.
- **The refund's record:** whether it exists at all. A partial refund does not match a `refund` subscription, so an empty answer is itself a result. If it exists, the same values as the payment's, and whether it carries the same `kashierOrderId` and `merchantOrderId` as the payment with a `transactionId` of its own (yes or no).
- **The order read:** `amount`, `totalCapturedAmount` and `totalRefundedAmount`; and for each entry of `transactions[]`, its `operation`, `status` and `amount`, and whether its `transactionId` is the payment's or the refund's.
- **The keys:** does the test Payment API Key differ from the live one (yes or no)?

## What happens next

The fact sheet's decision rule (section 3) turns the answer into a proposal: minor or major units, how the operation is confirmed, whether partial refunds need the order read, and how the mode is checked. The owner's decision on that proposal is recorded, and the gate opens only through a reviewed code change, never through a setting. Until then every Kashier delivery is recorded without its amount, and **payments received before the gate opens may never be counted**.

Meanwhile the source's card shows Deliveries in the last 30 days. A test-mode source counts its deliveries under Test mode, never counted. A live source counts a successful payment under "Held until a test confirms the unit of Kashier's amounts" ([contract](../../../specs/021-growth-backlog/contract-021-a6-delivery-counts.md)).

## Removing access

Delete the test webhook, and revoke the test Secret Key if it was created for this check.

## Limits

- This check does not test Connect's callback. Once Connect's callback is reachable from Kashier (Spec 020), a second check verifies a real delivery: its signature, including how a decimal amount is written in the signed string, and the empty 200 answer.
- Live mode, real cards, real payments and payouts (signed with the Transfer API Key) are out of scope.
- The native `tracking_sys` migration of `0046_kashier_payments` and deployment remain separate owner decisions.
