# Spec 021 Wave A: live-test checklist

The owner tests the whole of Wave A in one session after its pull requests merge (D-120 (4)): owner-operated, read-only checks with the owner's own accounts on this workstation. No customer data, no real payments (payment providers in test or sandbox mode only), no spending and no write to a provider unless the owner approves that specific check. Before the session, the owner backs up and upgrades the native `tracking_sys` to the merged migration head with the steps of the [local live guide](../../docs/engineering/local-live.md) (`app.native_backup`, then `alembic upgrade head`), then runs `python -m app.local_live --check`.

Each unit adds its entry when its pull request opens. An entry lists what to create, the `.env` keys, the steps, the expected result and how to remove access.

## A2: installation checks and source continuity

- **Needs:** a website the owner controls, already registered as a browser source of a client with the tracker files at `/assets/tracker-0.7.0/` (tracker 0.7.0). No account, app or `.env` key.
- **Steps:**
  1. Under Collect, Website tracking, open the source's Install code.
  2. Compare the site's address with the registered sites; try once with a page path to see the refusal.
  3. Start a check, copy the command and run it in the browser console of a page on the chosen site.
  4. Copy the support summary.
- **Expected:** the check reads "Received by Connect" within a few seconds, the console answers `received`, and the summary holds only steps, states and reason codes (no address, key or capability). Running the command again answers `used`.
- **Remove:** nothing to remove; ended probes are deleted by the lifecycle job.
- **Later:** the Calendly booking association (`continuity: { calendly: true }`) is tested in the A4.1 entry.

## A3.1: Tally forms

- **Needs:** a free Tally account with a test form that has a hidden field `ts_ref` (D-129); a public HTTPS address (the owner's own tunnel) that forwards to the local API, because Tally calls Connect from the internet. `.env`: `TRACKING_INTEGRATIONS_TALLY_ENABLED=true`.
- **Steps:** follow [the Tally live-check guide](../../docs/engineering/live-checks/tally.md): add the form under Integrations, Forms; add the webhook in Tally with the same signing secret; submit once without a reference and once with a one-time reference from `tracker.continuityReference("tally")` on the tracked test page, then once more with the same reference.
- **Expected:** Tally's webhook log shows 200 three times; only the second submission becomes a lead (the third records `reference_used`); a wrong secret answers 401; no answer is stored.
- **Remove:** delete the webhook in Tally and turn the source off.

## A3.0: one-time form references (Tally and Cal.com)

- **Needs:** the tracked test page with tracker 0.8.0 (a registered site of a browser source); for Cal.com, the owner's Cal.com account with a test event type whose booking question has the identifier `ts_ref`, the same tunnel as Tally, and `.env`: `TRACKING_INTEGRATIONS_CALCOM_ENABLED=true`.
- **Steps:** follow [the Cal.com live-check guide](../../docs/engineering/live-checks/cal-com.md): book once through the plain link, once through the link with `?ts_ref=` and a reference from `tracker.continuityReference("cal_com")`, then reschedule that booking. The Tally steps are in the A3.1 entry.
- **Expected:** only the booking with the reference is linked, and the reschedule keeps the link without using the reference again; no attendee detail, token or reference is stored. Record whether Cal.com hides a prefilled question and the shape of `responses.ts_ref`.
- **Remove:** delete the webhook in Cal.com and turn the source off.

## A3.2: Typeform forms

- **Needs:** a Typeform OAuth app with the redirect `https://localhost/connectors/oauth/callback` and a test form with a hidden field `ts_ref`; a **paid Typeform plan** (webhooks and hidden fields need one: spending, asked separately); the owner's HTTPS tunnel. `.env`: `TRACKING_CONNECTOR_TYPEFORM_ENABLED=true`, `TRACKING_TYPEFORM_CLIENT_ID`, `TRACKING_TYPEFORM_CLIENT_SECRET`, `TRACKING_INTEGRATIONS_PUBLIC_ORIGIN`. Registering the webhook is a write to the owner's own Typeform account and needs the owner's approval of this check (D-120 (4)).
- **Steps:** follow [the Typeform live-check guide](../../docs/engineering/live-checks/typeform.md): connect, add the form, submit once without and once with a reference from `tracker.continuityReference("typeform")`, then turn the source off.
- **Expected:** only the response with the reference becomes a lead; Typeform lists the Connect webhook until the source is turned off; no answer is stored. Record the `GET /me` shape and the webhook tag.
- **Remove:** disconnect Typeform in Connect and remove the app in Typeform's settings.

## A3.3: ClickFunnels opt-ins

- **Needs:** a ClickFunnels account (**no free plan**: spending, asked separately) with a test funnel whose opt-in form has a hidden input `ts_ref`; the owner's HTTPS tunnel. `.env`: `TRACKING_INTEGRATIONS_CLICKFUNNELS_ENABLED=true`.
- **Steps:** follow [the ClickFunnels live-check guide](../../docs/engineering/live-checks/clickfunnels.md): the webhook endpoint with `form_submission.created`, the source with the workspace ID and the secret shown once, one opt-in without and one with a reference from `tracker.continuityReference("clickfunnels")`.
- **Expected:** only the opt-in with the reference becomes a lead; a wrong secret or a stale timestamp answers 401; no contact is stored. Record the delivered envelope's fields.
- **Remove:** delete the endpoint in ClickFunnels and turn the source off.

## A4.1: Calendly bookings

- **Needs:**
  - a free Calendly account with a test event type;
  - an OAuth app in Calendly's developer portal with the redirect `https://localhost/connectors/oauth/callback` (its client ID, secret and webhook signing key are shown once);
  - the owner's HTTPS tunnel;
  - the tracked test page with tracker 0.7.0 or later.
- **`.env`:** `TRACKING_CONNECTOR_CALENDLY_ENABLED=true`, `TRACKING_CALENDLY_CLIENT_ID`, `TRACKING_CALENDLY_CLIENT_SECRET`, `TRACKING_CALENDLY_WEBHOOK_SIGNING_KEY` and `TRACKING_INTEGRATIONS_PUBLIC_ORIGIN`.
- **Approval:** creating the subscription is a write to the owner's own Calendly account, so this check needs the owner's approval (D-120 (4)).
- **Steps:** follow [the Calendly live-check guide](../../docs/engineering/live-checks/calendly.md):
  1. Connect Calendly and receive its bookings.
  2. Book once on Calendly's page, first without the app key, to learn which key Calendly signs with.
  3. Book once through the embed with `continuity: { calendly: true }`.
  4. Reschedule that booking, cancel it, then turn the source off.
- **Expected:**
  - Only the embedded booking is linked.
  - The reschedule moves the same booking, and the cancellation that Calendly pairs with the reschedule is ignored.
  - No invitee detail is stored.
  - Calendly lists no subscription after the source is turned off.
  - Record which key signed the deliveries.
- **Remove:** disconnect Calendly in Connect; Connect revokes its tokens.

## A4.2: HighLevel CRM

- **Status:** deferred without spending (D-133 (3)): a HighLevel account with a sub-account is paid.
- **Needs:** a HighLevel account with a sub-account holding a test pipeline and calendar; a Private Marketplace app installable by sub-accounts, with the redirect `https://localhost/connectors/oauth/callback`, the scopes `locations.readonly`, `opportunities.readonly` and `calendars/events.readonly`, and the app-level webhook URL `https://<tunnel>/integrations/gohighlevel/webhook` with six events; the owner's HTTPS tunnel.
- **`.env`:** `TRACKING_CONNECTOR_GOHIGHLEVEL_ENABLED=true`, `TRACKING_GOHIGHLEVEL_CLIENT_ID` and `TRACKING_GOHIGHLEVEL_CLIENT_SECRET`; no webhook secret (HighLevel's own published key).
- **Steps:** follow [the HighLevel live-check guide](../../docs/engineering/live-checks/gohighlevel.md): connect the sub-account, add its source, move an opportunity through stages to won with a stage rule, book, move, show and delete appointments, then uninstall the app.
- **Expected:** one deal whose stage becomes `won` and counts as Won, payment not matched; one booking that follows the appointment; no contact, note or amount stored; after the uninstall the source is off and the connection asks to be connected again. Record the install link's parameters, the granted scopes and which signature basis matched.
- **Remove:** uninstall the app from the sub-account and disconnect HighLevel in Connect.

## A5: ManyChat referrals

- **Needs:**
  - first, a reviewed change that marks the `manychat.external_request` rule current after the owner reads ManyChat's External request article in a real browser (the rule is stale on main, so the source cannot be created);
  - a ManyChat plan that includes External Request (reported to be paid: spending, asked separately) and a test flow;
  - the owner's HTTPS tunnel;
  - in `.env`: `TRACKING_INTEGRATIONS_MANYCHAT_ENABLED=true` (the key is issued by Connect and sealed).
- **Steps:** follow [the ManyChat live-check guide](../../docs/engineering/live-checks/manychat.md): add the source, set the External Request with the header `X-Connect-Key` and the body, trigger the flow, then send the same `event_key` again.
- **Expected:** 200 for each request, one referral in the summary, the repeat a `duplicate`, 401 with a wrong key or a disabled source, and no subscriber data stored. Record whether the header was accepted and which variables built `event_key` and the labels.
- **Remove:** remove the action from the flow and turn the source off.

## A6.1: Stripe payments

- **Needs:** the owner's Stripe account in a **sandbox** (test keys only, no spending); a webhook endpoint pinned to `2026-11-18.endive` with seven events; a restricted key with Read on Charges, Refunds and Disputes; the owner's HTTPS tunnel. `.env`: `TRACKING_PAYMENTS_STRIPE_ENABLED=true` (the keys are entered in Connect and sealed).
- **Steps:** follow [the Stripe live-check guide](../../docs/engineering/live-checks/stripe.md): add the source, take a test payment, refund part of it, make a disputed test payment, read back 30 days, then roll the signing secret.
- **Expected:** every delivery answers 200 and is recorded as test mode (nothing posts in a sandbox, GP-04); a wrong secret answers 401; the read-back counts the sandbox objects as test mode; no customer, card or billing detail is stored. Record the delivered shapes and whether refund events carry `livemode`.
- **Remove:** delete the endpoint and the restricted key in Stripe and turn the source off.

## A6.2: Whop payments

- **Needs:**
  - the owner's Whop account in the **sandbox** (`sandbox.whop.com`; no spending), with a business (`biz_...`);
  - a webhook with five events;
  - an API key with `payment:basic:read`;
  - the owner's HTTPS tunnel;
  - in `.env`: `TRACKING_PAYMENTS_WHOP_ENABLED=true` (the secret and the key are entered in Connect and sealed).
- **Steps:** follow [the Whop live-check guide](../../docs/engineering/live-checks/whop.md). Add a sandbox source, make a test payment and refund part of it, open a dispute if the sandbox allows it, read back 30 days, then replace the webhook secret.
- **Expected:**
  - every delivery answers 200 and is recorded as a test (a sandbox source posts nothing, WA-8);
  - a wrong secret answers 401;
  - the read-back calls `sandbox-api.whop.com` and counts the payments as tests;
  - no buyer, email, membership or product is stored.
  - Record the envelope's account field (`account_id` or `company_id`) and the shapes of the payment, refund and dispute.
- **Remove:** delete the webhook and the API key in Whop and turn the source off.

## A6.4: Paymob lookups

- **Needs:** the owner's Paymob merchant account in **test mode** (test cards only, no spending), its API key, and one test transaction with its transaction and order IDs. No public address: a lookup is an outbound read. `.env`: `TRACKING_PAYMENTS_PAYMOB_ENABLED=true` and `TRACKING_PAYMENTS_PAYMOB_READS_ENABLED=true` (the key is entered in Connect and sealed).
- **Steps:** follow [the Paymob lookups live-check guide](../../docs/engineering/live-checks/paymob-reads.md): save the read key, look up the test transaction by its ID and then by its order ID, an unknown ID, and once with a wrong key.
- **Expected:** both lookups find the test transaction and do not count it (test mode posts nothing), the unknown ID answers not found, the wrong key answers that Paymob refused it, the card's deliveries do not change, and no card or customer detail is stored. Record the facts the guide lists, without any key, token or card value.
- **Remove:** regenerate the API key in the Paymob dashboard, or turn the source off in Connect.

