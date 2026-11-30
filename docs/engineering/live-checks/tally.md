# Live check: Tally forms (unit 021-A3.1)

Owner-operated and read-only (D-120 (4)): the owner's own free Tally account and a test form on this workstation, no customer data. Tally sends to Connect; Connect never calls Tally.

## What the owner creates

1. A free account at tally.so and a test form with one question (for example an email field).
2. In the form, a **hidden field** named exactly `ts_subject` (Tally: insert block, Hidden fields).
3. The form ID: the letters and digits after `/r/` or `/forms/` in the form's address.

## `.env` (ignored file, main checkout)

```
TRACKING_INTEGRATIONS_TALLY_ENABLED=true
```

The token keyring is already set for the local live runner. No Tally key goes in `.env`: the signing secret is entered in Connect's dialog and sealed.

## Public address

Tally calls Connect from the internet, so the local API needs a public HTTPS address that forwards to it (for example the owner's own tunnel). Production callbacks wait for 020; for this check the owner chooses the tunnel. The webhook address is the tunnel's origin plus the path Connect shows (`/integrations/tally/isk_...`).

## Steps

1. Start Connect (`python -m app.local_live`), sign in, open a client, then Collect, Integrations, Forms.
2. Add a Tally form: a name, the form ID and a signing secret of at least 16 characters that you will also give Tally.
3. In Tally: the form, Integrations, Webhooks, add the webhook with the address from the setup dialog, turn on the signing secret and enter the same secret. Note whether Tally lets you type the secret or generates one; if it generates one, paste that one into Connect with Replace secret.
4. Submit the form once without a `ts_subject` value.
5. To see a lead, with a synthetic test subject only: take the token of a test visitor that agreed to attribution on the client's tracked test page, open the form with the hidden field filled (Tally fills hidden fields from the form address's query, `?ts_subject=<token>`), then submit again. This is acceptable for a synthetic test subject; for real visitors see the limit below.

## Expected result

- Tally's webhook log shows 200 for both submissions.
- The first submission is recorded without a lead; the second becomes one lead of the client (it appears in attribution as a lead once the attribution worker runs). No answer or email is stored in Connect.
- A test delivery from Tally with a wrong secret answers 401.

## Removing access

Delete the webhook in Tally, then turn the source off in Connect. Leads already recorded follow the 004 event retention and erasure.

## Limit

Tally fills hidden fields from the address of the form or of its embed, so a real visitor's token would appear in an address and in Tally's records, which the design does not allow (A2 design section 5). Until a token-free route exists (a continuity handoff with Tally as a destination, not approved), a client uses the hidden field only with tokens its own backend issues for submissions it controls, or records Tally submissions without leads.
