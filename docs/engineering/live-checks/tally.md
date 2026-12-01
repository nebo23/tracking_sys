# Live check: Tally forms (units 021-A3.1 and 021-A3.0)

Owner-operated and read-only (D-120 (4)): the owner's own free Tally account and a test form on this workstation, no customer data. Tally sends to Connect; Connect never calls Tally.

## What the owner creates

1. A free account at tally.so and a test form with one question (for example an email field).
2. In the form, a **hidden field** named exactly `ts_ref` (Tally: insert block, Hidden fields). It carries only the one-time form reference that the Connect tracker issues (D-129), never a visitor's tracking token.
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
4. Submit the form once without a `ts_ref` value.
5. To see a lead, on the client's tracked test page (a registered site with tracker 0.8.0 or later), agree to attribution as a test visitor, then run in the browser console:

   ```js
   const issued = await tracker.continuityReference("tally");
   issued; // {status: "issued", reference: "tsr_...", expires_at: ...}
   ```

   Open the form with that reference, either through Tally's pop-up (`Tally.openPopup("FORM_ID", { hiddenFields: { ts_ref: issued.reference } })`) or the form link `https://tally.so/r/FORM_ID?ts_ref=<reference>`, and submit within 60 minutes.
6. Submit the same form again with the same reference.

## Expected result

- Tally's webhook log shows 200 for every submission.
- The first submission (step 4) is recorded without a lead (`reference_missing`). The submission of step 5 becomes one lead of the client (it appears in attribution as a lead once the attribution worker runs). The repeat of step 6 is recorded without a lead (`reference_used`). No answer, email, token or reference is stored in Connect.
- A test delivery from Tally with a wrong secret answers 401.
- To confirm (record in the evidence): whether a standard embed passes `?ts_ref=` added to `data-tally-src` (not stated in Tally's pages); the pop-up option and the form link are documented.

## Removing access

Delete the webhook in Tally, then turn the source off in Connect. Leads already recorded follow the 004 event retention and erasure.

## Limits

- Never put a visitor's tracking token in a hidden field or in the page's address: Tally forwards the host page's query parameters to pop-ups and full-page embeds, and a token there could reach browser history, other sites and Tally's records. Connect no longer reads a token from Tally fields.
- The reference is single-use and expires 60 minutes after issue. A delivery that reaches Connect later (for example a Tally retry after Connect was unreachable) records `reference_expired` and no lead.
