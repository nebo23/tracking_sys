# Live check: ClickFunnels opt-ins (unit 021-A3.3)

Owner-operated and read-only (D-120 (4)): the owner's own ClickFunnels account and a test funnel on this workstation, no customer data. ClickFunnels sends to Connect; Connect never calls ClickFunnels.

## Before the check: spending

ClickFunnels has no free plan. A ClickFunnels account (or a trial that asks for a card) is spending, which the owner decides separately (D-120 (3)).

## What the owner creates

1. A test funnel with an opt-in page whose form has an email field and a hidden input named exactly `ts_ref`.
2. The workspace ID (and, to bind one funnel, the funnel ID): the numbers in the workspace's and the funnel's addresses in ClickFunnels.

## `.env` (ignored file, main checkout)

```
TRACKING_INTEGRATIONS_CLICKFUNNELS_ENABLED=true
```

The token keyring is already set for the local live runner. The webhook secret is entered in Connect's dialog and sealed; nothing about ClickFunnels goes in `.env`.

## Public address

ClickFunnels calls Connect from the internet, so the local API needs a public HTTPS address that forwards to it (the owner's own tunnel), as for Tally. Production callbacks wait for 020.

## Steps

ClickFunnels shows an endpoint's secret once, after the endpoint exists, and Connect shows a source's address only after the source exists; the address always carries the source's new key. Set them up in this order:

1. In ClickFunnels: Workspace Settings, Webhooks, add a webhook endpoint with the event `form_submission.created` and, for now, the tunnel's origin as its address. Copy the secret ClickFunnels shows once.
2. In Connect (`python -m app.local_live`): a client, Collect, Integrations, Forms, Add a ClickFunnels source, with the workspace ID, optionally the funnel ID, and that secret. Connect then shows the source's address.
3. In ClickFunnels, set the endpoint's address to the tunnel's origin plus that path. If ClickFunnels does not let the address change, create a new endpoint with that address instead, and in Connect use Replace the webhook secret with the new endpoint's secret.
4. Submit the opt-in form once without a reference.
5. On the client's tracked test page (tracker 0.9.0 or later), agree to attribution as a test visitor; run `await tracker.continuityReference("clickfunnels")` and bring the reference to the opt-in page so that the hidden input `ts_ref` holds it (for example through a URL parameter that the page copies into the input); submit within 60 minutes.

## Expected result

- ClickFunnels' delivery log shows a 2XX for both submissions.
- The first submission is recorded without a lead (`reference_missing`); the second becomes one lead of the client. No contact or input value is stored in Connect.
- A delivery signed with a wrong secret, or replayed more than 600 seconds later, answers 401.
- Record in the evidence: the delivered envelope's fields (`workspace_id`, `funnel_id`, `data.id`, `data.data`), and how the page filled `ts_ref`. These are not stated in ClickFunnels' documentation.

## Removing access

Delete the webhook endpoint in ClickFunnels, then turn the source off in Connect. Leads already recorded follow the 004 event retention and erasure.

## Limits

- Never put a visitor's tracking token in the opt-in form or its address; only the one-time reference goes there.
- Orders, contacts and other events are not read in A3.3 (orders wait for GP-04).
