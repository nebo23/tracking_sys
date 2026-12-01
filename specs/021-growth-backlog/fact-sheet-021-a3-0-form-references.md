# Spec 021-A3.0: one-time form references, fact sheet and contract

Read: 2026-12-01, Africa/Cairo. Authority: D-129, the owner's decision of 2026-12-01 to replace the visitor's tracking token in the hidden fields of Tally, Typeform and Cal.com with a one-time continuity reference that the tracker obtains (the A2 pattern), redeemed once by the tool's signed webhook within its window while attribution consent is still effective. The decision says to stop only if a provider fact changes it; none did. Nothing here called Tally, Typeform or Cal.com or used an account with them.

## 1. Facts

Each fact names the official page it comes from; "not stated" means the pages read do not say it.

### 1.1 Tally

1. **How a hidden field gets its value.** From the form link's query string: "The first hidden field should start with `?`. When adding multiple fields, separate them with `&`", for example `https://tally.so/r/nPA50m?name=Marie&ref=email` ([hidden fields](https://tally.so/help/hidden-fields)). The pop-up API takes `hiddenFields?: { [key: string]: any; }` in `Tally.openPopup` ([pop-ups](https://developers.tally.so/widgets/popups.md)); the page gives no `hiddenFields` example.
2. **Forwarding of the page's own parameters.** "The website's page and all query parameters will be automatically forwarded to the Tally form and could be saved using hidden fields." "This is enabled by default for popups and full page embeds. For standard embeds, this only applies if you use the HTML snippet or JavaScript." ([embed your form](https://tally.so/help/embed-your-form)). Whether parameters added to `data-tally-src` reach the form is not stated.
3. **Visibility.** A hidden field is "invisible to anyone filling out a form" ([hidden fields](https://tally.so/help/hidden-fields)). Whether a respondent can change the value through the address is not stated; anyone who opens the link can edit its query string.
4. **Webhook shape.** A hidden field appears in `data.fields` with `"type": "HIDDEN_FIELDS"`, its name in `label` and the passed value in `value` ([webhooks](https://tally.so/help/webhooks)), as unit A3.1 already reads.
5. **Names and limits.** Character rules and value lengths are not stated.

### 1.2 Typeform (consumed by unit A3.2)

1. **How a hidden field gets its value.** The Embed SDK's `hidden` option, for example `hidden: { full_name: 'John Doe', email: 'john@example.com' }` in `createWidget`, or `data-tf-hidden="full_name=John Doe,email=john@example.com"`; or `transitiveSearchParams` to pass named parameters of the host page. "It will take care of passing the values correctly in typeform URL." "Values for Hidden Fields come from the parameters you add to your typeform's URL, not from information respondents enter in the Typeform." ([embed hidden fields](https://www.typeform.com/developers/embed/hidden-fields/)).
2. **Webhook shape.** "If your typeform has hidden fields, the webhook response will contain an object with the value of each hidden field": `form_response.hidden`, for example `"hidden": { "user_id": "abc123456" }` ([example payload](https://www.typeform.com/developers/webhooks/example-payload/)).
3. **Signature.** `Typeform-Signature: sha256=<base64 HMAC-SHA256 of the entire received payload>` under the webhook's `secret` ([secure your webhooks](https://www.typeform.com/developers/webhooks/secure-your-webhooks/)), as the Wave A preparation recorded.
4. **Not read.** The help article on hidden fields (`help.typeform.com`) answered 403; naming rules and whether a field must be declared first are not stated on the developer pages.

### 1.3 Cal.com

1. **Prefilling a booking question.** "You can pre-fill all the fields/questions on the booking form by using their corresponding **identifiers** that you can see under Advanced -> Booking Questions." "You can prefill any field added by you as well." ([prefill fields](https://cal.com/docs/core-features/bookings/prefill-fields)).
2. **Identifiers.** "Identifiers can contain letters, numbers, dashes and underscores." ([booking questions](https://cal.com/docs/core-features/event-types/booking-questions)). `ts_ref` qualifies.
3. **Not stated** on the pages read: whether a question can be hidden from the booker while prefilled, how an embed's configuration passes a custom identifier, and the documented shape of `responses` in `BOOKING_CREATED`. Unit 015-D already reads `responses.<identifier>` as either a value or an object with `value` (W-4 of the [second-round entry review](../015-business-integrations/entry-review-round2.md)), so the parser accepts both.
4. **A later option, not built.** Cal.com's embed emits `bookingSuccessfulV2` with the booking `uid` to the page ([embed events](https://cal.com/help/embedding/embed-events)). That would allow the A2 Calendly pattern (the page reports the tool's own booking ID) instead of a hidden field; D-129 chose the hidden-field reference for all three tools.

### 1.4 What the facts mean for D-129

- All three tools put the hidden value in an address (the link, the embed's iframe address or the host page's forwarded query). A subject token there is a bearer value that could reach browser history, the tool's records and other sites (R031-01). A reference that is single-use, short-lived and bound to one client and tool limits that exposure to one lead association.
- No fact changes D-129. Tally's automatic forwarding of the host page's query parameters means a site must never put a token, or a reference meant for a different tool, in its own address; the guides say so.

## 2. Contract as built

| Part | Contract |
|---|---|
| Issue | `POST /collect/v1/{public_key}/continuity-references` with `{subject_token, destination}`, `destination` one of `tally`, `typeform`, `cal_com`. The public route's exact-Origin check, CORS grant and per-source and per-subject rate limits apply (`consent_state_per_minute`). 201 `{status: "issued", reference, expires_at}` with `Cache-Control: no-store`; every refusal (unknown, erased or server-issued subject, no effective attribution grant, another destination, a malformed body) answers 200 `{status: "unavailable"}`. |
| Reference | `tsr_` and 43 base64url characters (256 random bits), returned once. Only its SHA-256 digest is stored, in `continuity_handoffs` with the destination, the source, the subject and the attribution grant record in force. |
| Window | 60 minutes from issue to the webhook's receipt. The 5-minute Calendly handoff of A2 is unchanged. |
| Open references | At most 10 open references per subject and destination; issuing one more deletes the oldest open one, so a visitor who opens many pages keeps the newest usable. |
| Hidden field | `ts_ref` in Tally (`HIDDEN_FIELDS` with that label), Typeform (`form_response.hidden.ts_ref`, unit A3.2) and Cal.com (`responses.ts_ref`). A subject token in any field of these tools is never read. The signed webhook contract of 015-D keeps its `subject_token` in the server-to-server body, which never travels in an address. |
| Redemption | After the tool's signature is verified and, for Tally, after the form check: the open reference of the same client and destination is consumed once, in the same transaction as the lead (Tally) or the booking link (Cal.com), while its browser source is live and the subject's attribution grant still holds. A refused grant leaves the reference open; a used, expired, withdrawn, erased or unknown reference links nothing. The lead still passes the 004 admission (consent, tombstones, replay). |
| Outcomes | Recorded on the delivery: `linked`; `reference_missing` (Tally only: no well-formed `ts_ref`); `reference_unknown`; `reference_used`; `reference_expired`; `consent_missing`. A Cal.com booking without a reference keeps its existing outcome (no reason). Every outcome answers 200, so the tool does not retry it. |
| Lifecycle | Withdrawing or denying attribution and erasing the subject delete its references in the same transaction; `tracking_lifecycle` deletes ended rows one hour after their end; deleting a source or subject cascades; the agency purge already covers the table. |
| Tracker | 0.8.0 adds `continuityReference(destination)`: attribution must be effective before the request and again before the answer is returned; the token travels only in the body; the reference is never stored, logged or retried by the tracker. |
| Interface | The Forms (Tally) and Bookings (Cal.com) setup dialogs name the hidden field `ts_ref` and the tracker call, in English and Arabic, and say never to put a visitor's tracking token in the form, the booking link or their addresses. |
| Schema | Migration `0039_form_references`: the destination check of `continuity_handoffs` and the reason check of `integration_deliveries` only; no table, column, grant or purge step. The downgrade refuses stored form references and deliveries with the new reasons. |

## 3. Verification list

| ID | Case | Where |
|---|---|---|
| R0-01 | Issued only to a browser subject with effective attribution; unavailable otherwise; exact origin, preflight and no credentials; stored as a digest with a 60-minute window; a page cannot choose a form reference | `test_form_references.py` |
| R0-02 | The newest 10 open references per subject and destination | same |
| R0-03 | One redemption, bound to its client and destination | same |
| R0-04 | An expired reference and a lapsed grant never redeem; the lapsed one stays open | same |
| R0-05 | Withdrawal and erasure delete references; a later grant restores nothing | same |
| R0-06 | A Cal.com booking links through its reference, never a token; a reschedule does not reuse it | same |
| R0-07 | Two concurrent redemptions associate once | same |
| R0-08 | A disabled browser source stops issue and redemption | same |
| R0-09 | The lifecycle job deletes ended references; the lead stays | same |
| R0-10 | The 0039 downgrade refuses stored references | same |
| R0-11 | Tally and Cal.com parsers read only `ts_ref` and never a token | `test_tally_contract.py`, `test_integrations_contract.py` |
| R0-12 | The tracker sends the token in the body only, with attribution checked twice, and stores nothing | `packages/tracker-js/test/unit/form-references.test.js` |

## 4. Limits

- A reference in an address can be copied. Whoever submits it first within its window creates the one lead association for that visitor at that client and tool; nothing else is reachable with it.
- A delivery that reaches Connect more than 60 minutes after the reference was issued (for example a Tally retry after Connect was unreachable for an hour) records `reference_expired` and no lead.
- Whether Cal.com hides a prefilled question from the booker, whether Tally's standard embed passes `data-tally-src` parameters, and whether Typeform accepts `ts_ref` as a hidden field name are confirmed in the owner's live checks.
