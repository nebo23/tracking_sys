# Live check: Typeform forms (unit 021-A3.2)

Owner-operated (D-120 (4)) with the owner's own Typeform account on this workstation, no customer data. Unlike Tally, Connect calls Typeform here: it lists the owner's forms and registers a webhook on the form the owner chooses, which is a configuration change in the owner's own Typeform account. Run this check only after the owner approves that specific write (D-120 (4)) and the spending below.

## Before the check: spending

Typeform sends webhooks and fills hidden fields only on a paid plan ("Some features require a PRO or PRO+ account, like Hidden Fields, enabling webhooks", Typeform's developer pages). A free account can connect and list its forms, but its responses never reach Connect. A paid plan is spending, which the owner decides separately (D-120 (3)).

## What the owner creates

1. In Typeform: Developer apps (Settings, Developer apps), Register a new app, with the redirect URI `https://localhost/connectors/oauth/callback` (the local relay of D-121). Note the client ID and the client secret.
2. A test form with one question and a hidden field named exactly `ts_ref` (Typeform: Logic, Personal information or the hidden fields panel of the form).

## `.env` (ignored file, main checkout)

```
TRACKING_CONNECTOR_TYPEFORM_ENABLED=true
TRACKING_TYPEFORM_CLIENT_ID=<client ID>
TRACKING_TYPEFORM_CLIENT_SECRET=<client secret>
TRACKING_INTEGRATIONS_PUBLIC_ORIGIN=https://<the owner's tunnel host>
```

The tunnel forwards to the local API, because Typeform delivers from the internet and requires HTTPS. Production callbacks wait for 020.

## Steps

1. Start Connect (`python -m app.local_live`), open a client, then Collect, Integrations, Forms, Typeform forms, Connect Typeform; approve in Typeform.
2. Back on the Forms tab: Add a Typeform form, choose the test form, Add source. The setup dialog warns if the form has no `ts_ref`.
3. In Typeform, check the form's Connect, Webhooks panel: a webhook to the tunnel address with a secret is listed. Record in the evidence the tag Typeform shows (`connect-<id>`) and, from the API log of the connect, whether `GET /me` answered `user_id` or `account_id`.
4. Submit the form once without a reference.
5. On the client's tracked test page (tracker 0.8.0 or later), agree to attribution as a test visitor and embed the form with the Embed SDK's `hidden` option set to the result of `await tracker.continuityReference("typeform")`; submit within 60 minutes.
6. Turn the source off in Connect; check that the webhook is gone in Typeform.

## Expected result

- Step 4 is recorded without a lead (`reference_missing`); step 5 becomes one lead of the client.
- No answer, email, token or reference is stored in Connect.
- After step 6, Typeform lists no Connect webhook on the form; a delivery that was already queued answers 410, and Typeform turns that webhook off.

## Removing access

Disconnect Typeform in Connect (its sources are turned off), then remove the app's access in Typeform's settings: Typeform states no revocation endpoint, so Connect only destroys its own copy of the tokens.

## Limits

- Forms in Typeform's EU Responses Data Center (Enterprise) are refused.
- A response that reaches Connect more than 60 minutes after its reference was issued records `reference_expired` and no lead.
