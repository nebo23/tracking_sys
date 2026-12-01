# Live check: Cal.com booking links (units 015-D and 021-A3.0)

Owner-operated and read-only (D-120 (4)): the owner's own Cal.com account and a test event type on this workstation, no customer data. Cal.com sends to Connect; Connect never calls Cal.com. A booking is never revenue.

## What the owner creates

1. A test event type in the owner's Cal.com account.
2. Under Advanced, Booking questions, a question whose identifier is exactly `ts_ref` (identifiers take letters, numbers, dashes and underscores). Mark it hidden if Cal.com offers it; record in the evidence whether it can be hidden while it is prefilled.

## `.env` (ignored file, main checkout)

```
TRACKING_INTEGRATIONS_CALCOM_ENABLED=true
```

## Public address

Cal.com calls Connect from the internet, so the local API needs a public HTTPS address that forwards to it (the owner's own tunnel), as for Tally. Production callbacks wait for 020.

## Steps

1. Start Connect (`python -m app.local_live`), open a client, then Collect, Integrations, Bookings, and add a Cal.com source with a secret.
2. In Cal.com, add a webhook with the address from the setup dialog, the triggers it lists and the same secret.
3. Book once through the plain booking link (no reference).
4. On the client's tracked test page (tracker 0.8.0 or later), agree to attribution as a test visitor, then in the browser console:

   ```js
   const issued = await tracker.continuityReference("cal_com");
   ```

   Open `https://cal.com/<you>/<event>?ts_ref=<reference>` and book within 60 minutes.
5. Reschedule that booking once.

## Expected result

- The booking of step 3 is recorded without a link. The booking of step 4 is linked to the test visitor (the Bookings card counts it as linked). The reschedule keeps the same booking and link and does not use the reference again.
- No attendee name, email, answer, note, meeting link, token or reference is stored in Connect.
- To confirm (record in the evidence): the shape of `responses.ts_ref` in the delivered `BOOKING_CREATED` (a value or an object with `value`; Connect accepts both), and whether an embed passes `ts_ref` (not stated in Cal.com's pages; the booking link is documented).

## Limits

Never put a visitor's tracking token in a booking question or a booking link. Connect no longer reads a token from Cal.com booking fields (D-129); only the signed webhook contract of 015-D carries a token, in its server-to-server body.
