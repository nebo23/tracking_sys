# Live check: HighLevel CRM (unit 021-A4.2)

**Deferred.** D-133 (3) defers this check: it needs a HighLevel account with a sub-account, which is spending, and no paid account is approved now. This guide is ready for when the owner decides to run it (D-120 (4)) with their own HighLevel account on this workstation. No customer data is used.

Connect only reads from HighLevel: the sub-account's name, and the opportunity or appointment that each signed webhook names. Installing the owner's own app in the owner's own sub-account is the only change in HighLevel.

## What the owner creates

1. In the HighLevel Marketplace developer portal (marketplace.gohighlevel.com, My Apps), create an app:
   - Distribution: **Private** ("For personal/internal use, not listed in the Marketplace").
   - Who can install: **Sub-account** only. Connect refuses an agency (Company) token with `location_required`.
   - Redirect URL: `https://localhost/connectors/oauth/callback`, the local relay of D-121.
   - Scopes: `locations.readonly`, `opportunities.readonly` and `calendars/events.readonly`. Scopes can be changed only while the app is a draft, so set them before publishing it for private use.
   - Note the client ID and the client secret.
2. In the app's Advanced Settings, Webhooks:
   - Webhook URL: `https://<the owner's tunnel host>/integrations/gohighlevel/webhook`. It is the same for every sub-account.
   - Turn on six events: `OpportunityCreate`, `OpportunityStageUpdate`, `OpportunityStatusUpdate`, `AppointmentCreate`, `AppointmentUpdate` and `AppointmentDelete`. Leave every other event off.
3. In the owner's sub-account: a pipeline with two or three stages, and a calendar with a short test appointment type.

## `.env` (ignored file, main checkout)

```
TRACKING_CONNECTOR_GOHIGHLEVEL_ENABLED=true
TRACKING_GOHIGHLEVEL_CLIENT_ID=<client ID>
TRACKING_GOHIGHLEVEL_CLIENT_SECRET=<client secret>
```

No webhook secret is set: HighLevel signs with its own published Ed25519 key, which Connect pins. The tunnel forwards to the local API, because HighLevel delivers from the internet over HTTPS. Production callbacks wait for 020.

## Steps

1. Start Connect (`python -m app.local_live`). Open a client, then Collect, Integrations, Bookings and CRM, HighLevel CRM, Connect HighLevel. Choose the sub-account on HighLevel's page.
2. Record in the evidence the query parameters of HighLevel's install link and of its redirect (the fact sheet could not read them, section 1, point 1), and the `scope` value of the token answer.
3. Back on the Bookings tab, choose Receive HighLevel events, then Add source. The setup dialog shows the address of step 2 of "What the owner creates".
4. Create an opportunity in the pipeline, move it to another stage, then mark it won. Add a stage rule in Connect with the opportunity's pipeline ID and the stage `won`.
5. Book a test appointment, change its time, mark it showed, then delete a second test appointment.
6. Record in the evidence, from the API log or `integration_deliveries`, which signature basis matched (`raw` or `canonical`, fact sheet section 1, point 4).
7. Uninstall the app from the sub-account (Settings, Integrations or the Marketplace's installed apps).

## Expected result

- **Step 1:** the connection is active, labelled with the sub-account's name.
- **Step 4:** one deal, whose stage follows the pipeline stage while open and becomes `won`; with the rule it counts as Won, payment not matched. No amount is shown: HighLevel's `monetaryValue` names no currency and is never stored.
- **Step 5:** one booking, scheduled at the new time, then completed; the deleted appointment's booking, if Connect had seen it, is cancelled.
- **Nothing personal is stored:** no contact, name, note, address, assigned user or amount in Connect.
- **Step 7:** the source turns off and the connection asks to be connected again. Later events of the sub-account are answered and not stored.

## Removing access

Uninstall the app from the sub-account, then disconnect HighLevel in Connect. HighLevel documents no revocation endpoint, so Connect destroys its own copy of the tokens.

## Limits

- One active HighLevel source per sub-account in the whole platform: the app has one webhook URL, and every event of a sub-account reaches one source.
- Each event is read through with the sub-account's token. HighLevel allows 100 requests per 10 seconds and 200,000 a day per app and sub-account; a throttled read answers 503 and HighLevel sends the event again, up to 12 times.
- A deal's stage time is the moment Connect read it, not the moment HighLevel changed it: HighLevel's events carry no change time.
- Contacts, conversations, workflow webhooks and every other event are not read.
