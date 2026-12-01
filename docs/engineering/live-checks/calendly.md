# Live check: Calendly bookings (unit 021-A4.1)

The owner runs this check (D-120 (4)) with their own Calendly account on this workstation. No customer data is used.

Connect calls Calendly here. It reads the owner's user and creates one webhook subscription of that user's bookings, which is a configuration change in the owner's own Calendly account. Run this check only after the owner approves that specific write (D-120 (4)).

Calendly's free plan delivers the invitee events, so no spending is needed.

## What the owner creates

1. In Calendly's developer portal (developer.calendly.com, Accounts, My Apps), create an OAuth app (sandbox or production environment):
   - Kind: web.
   - Redirect URI: `https://localhost/connectors/oauth/callback`, the local relay of D-121.
   - Note the client ID, the client secret and the webhook signing key. Calendly shows them once.
2. An event type in the owner's Calendly, for example a 15-minute test call.

## `.env` (ignored file, main checkout)

```
TRACKING_CONNECTOR_CALENDLY_ENABLED=true
TRACKING_CALENDLY_CLIENT_ID=<client ID>
TRACKING_CALENDLY_CLIENT_SECRET=<client secret>
TRACKING_CALENDLY_WEBHOOK_SIGNING_KEY=<the app's webhook signing key>
TRACKING_INTEGRATIONS_PUBLIC_ORIGIN=https://<the owner's tunnel host>
```

The tunnel forwards to the local API, because Calendly delivers from the internet over HTTPS. Production callbacks wait for 020.

## Steps

1. Start Connect (`python -m app.local_live`). Open a client, then Collect, Integrations, Bookings and CRM, Calendly bookings, Connect Calendly. Approve in Calendly.
2. Back on the Bookings tab, choose Receive Calendly bookings, then Add source. Record in the evidence that the API answered 201.
3. Find out which key Calendly signs with: Connect's own key or the app's key (fact sheet section 1.5).
   1. Remove `TRACKING_CALENDLY_WEBHOOK_SIGNING_KEY` from `.env` and restart Connect.
   2. Book the event type once from Calendly's own page, not through the embed.
   3. If that delivery answers 401 (in the API log), Calendly signs with the app's key: put the key back, restart, and book again.
   4. Record which key worked.
4. On the client's tracked test page (tracker 0.7.0 or later):
   1. Initialize the tracker with `continuity: { calendly: true }`.
   2. Agree to attribution as a test visitor.
   3. Book through Calendly's JavaScript embed of the same event type, within 60 minutes.
5. Reschedule that booking from the confirmation email, then cancel it.
6. Turn the source off in Connect. Check in Calendly that the subscription is gone: `GET https://api.calendly.com/webhook_subscriptions?organization=...&user=...&scope=user` with the owner's token, or Calendly's integrations page.

## Expected result

- **Step 3:** the booking is recorded without a visitor (`reference_unknown`).
- **Step 4:** the booking is linked to the test visitor once.
- **Step 5:** the same booking moves (one reschedule) and is then cancelled. The cancellation that Calendly sends with the reschedule is ignored.
- **Nothing personal is stored:** no name, email, answer, meeting link, tracking value or token in Connect.
- **After step 6:** Calendly lists no subscription to the tunnel address. A delivery that was already queued answers 410.

## Removing access

Disconnect Calendly in Connect. Its sources are turned off and Connect revokes its tokens at Calendly (`POST /oauth/revoke`).

## Limits

- One active source per Calendly user. A second Owner or Admin who connects the same user receives the bookings in that connection's source only.
- A booking that reaches Connect more than 60 minutes after the embed's handoff records `reference_expired`, and no visitor is linked.
- Routing forms, no-shows and meeting recaps are not read.
