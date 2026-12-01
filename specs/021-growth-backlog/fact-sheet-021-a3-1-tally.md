# Spec 021-A3.1: Tally fact sheet and contract

Read: 2026-11-30, Africa/Cairo (the first reading for the Wave A request in [wave-a-preparation.md](wave-a-preparation.md) section 2, and a second reading before code). Approved: GP-02, WA-1 and WA-12 (D-122). Nothing here called Tally or used a Tally account.

## 1. Facts

1. **Account and access.** "Webhooks are available for free to all Tally users"; webhooks are set per form ("You can connect unlimited webhook URLs"). The API uses Bearer keys tied to a user and limits requests to 100 per minute ([webhooks](https://tally.so/help/webhooks), [API introduction](https://developers.tally.so/api-reference/introduction.md)).
2. **Events and fields.** Only `FORM_RESPONSE`. Top level: `eventId`, `eventType`, `createdAt`, `data`; in `data`: `responseId`, `submissionId`, `respondentId`, `formId`, `formName`, `createdAt`, `submissionPdfUrl`, `submissionPreviewUrl` and `fields[]` (`key`, `label`, `type`, `value`). A hidden field has `"type": "HIDDEN_FIELDS"` and its name as `label`. The page does not state that `formId` is always present; the example has it.
3. **Signature.** "When this option is enabled, the webhook requests will contain a `Tally-Signature` header." The official example computes `createHmac('sha256', yourSigningSecret).update(JSON.stringify(webhookPayload)).digest('base64')` on the body parsed by `express.json()`, so it signs JavaScript's re-serialization, not the raw bytes. The creation API takes `signingSecret` as an optional caller-supplied value ([create a webhook](https://developers.tally.so/api-reference/endpoint/webhooks/post.md)); the help page does not say whether the form editor generates it or lets the owner type it. No signed timestamp.
4. **Delivery.** Success is a 2XX "within 10 seconds"; retries after 5 minutes, 30 minutes, 1 hour, 6 hours and 1 day, then a one-time email to the form owner.
5. **Backfill (not used).** `GET /forms/{formId}/submissions` with `page`, `limit` (at most 500), `filter`, `startDate`, `endDate` and `afterId` ([list submissions](https://developers.tally.so/api-reference/endpoint/forms/submissions/list.md)). A3.1 makes no call to Tally, so no backfill.

## 2. Contract as built

- **Source.** The `integration_sources` kind `tally`, created by an Owner or Admin with a name, the form ID (`provider_ref`, 3 to 32 letters and digits) and the signing secret the owner set in Tally (16 to 256 printable characters, sealed under the token keyring, replaceable with a 24-hour overlap). Off unless `TRACKING_INTEGRATIONS_TALLY_ENABLED` is on and the `tally.webhooks` provider rule is current (until 2027-11-30).
- **Callback.** `POST /integrations/tally/{isk_...}`. `Tally-Signature` must be a base64 HMAC-SHA256 under a live secret, over the raw body first and then over the compact JavaScript-style re-serialization (key order kept, no spaces, non-ASCII unescaped, numbers in JavaScript's form). The basis that matched is stored on the delivery (`signature_basis`). A wrong or missing signature answers 401 and stores nothing.
- **What is read.** Only `formId`, `submissionId`, `createdAt` and a hidden field labelled `ts_subject` whose value has the 004 token format. Answers, files, PDF links, the form name and every other field are ignored and never stored; the token is never stored.
- **Outcomes** (each recorded once per submission in `integration_deliveries`, kept 30 days): another form, `invalid`/`form_mismatch`; no token or an unknown or erased subject, `applied`/`subject_unknown`; no attribution consent, `applied`/`consent_missing`; an unreadable or too old submission, `invalid`/`invalid_submission`; another event type, `ignored`/`unsupported_event`; otherwise `applied`/`linked`. Every one answers 200 so Tally does not retry it. A retry of the same submission is a no-op.
- **The lead.** A linked submission becomes one trusted `lead_signal` event (`{"action": "form_submitted"}`, trust rank 2, channel `webhook`) whose `integration_source_id` names the Tally source; its event ID is derived from the source and the submission, so a retry is the same event. It goes through the 004 admission (consent, tombstones, replay) and then counts in the 008 attribution like any trusted lead. A form submission is never revenue.
- **Schema (`0038_tally_forms`).** `integration_sources.provider_ref` with its check; `integration_deliveries.signature_basis` and the reasons `form_mismatch` and `invalid_submission`; `collected_events.integration_source_id` with its foreign key and a partial index, and a channel check that lets a webhook event come from either a 004 webhook source or an integration source, never both. The agency purge now deletes events before the integration-source steps.
- **Not kept.** The `utm_*` hidden fields of the proposal are not stored: attribution comes from the visitor's consented touches, not from values a form declares.

## 3. Status

Limit: Tally fills hidden fields from the form's or the embed's address, so a real visitor's `ts_subject` would travel in an address; the [live-check guide](../../docs/engineering/live-checks/tally.md) uses a synthetic subject, and a token-free route (Tally as a continuity destination) is a later proposal, not part of D-122.

Update (2026-12-01, D-129): the token-free route is built in unit A3.0 ([fact sheet](fact-sheet-021-a3-0-form-references.md)). The hidden field is now `ts_ref`, which carries only a one-time form reference issued by the tracker; a `ts_subject` token is no longer read.

Official pages read; the owner check needs a free Tally account (the [live-check guide](../../docs/engineering/live-checks/tally.md)). Whether Tally's form editor lets the owner type the signing secret is confirmed in that check.
