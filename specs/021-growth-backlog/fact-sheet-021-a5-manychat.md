# Spec 021-A5: ManyChat fact sheet and contract

Read: 2026-12-11, Africa/Cairo. The official help article that carries this unit's facts still could not be read. The help center refused automated reading on 2026-11-30 and 2026-12-06 (HTTP 403), and the fetch tool's own policy declined `support.manychat.com` on 2026-12-11. Neither was retried or routed around. The API reference was read in part on 2026-12-06 ([wave-a-preparation.md](wave-a-preparation.md), section 7).

Approved: the A5 contract of section 7 of the Wave A preparation, approved in advance by D-138 (3) with WA-12 (13-month retention); resumed by D-143 (1) after its deferral by D-139. D-068 (no person linked to a referral) and D-129 (the one-time form reference) apply unchanged.

Status: built on `codex/spec-021a-wave-a-resumed` (D-143) against synthetic requests. ManyChat was not called and no ManyChat account was used. **The gate stays closed** until the facts of section 2 are read (section 3, Gate).

## 1. Facts

1. **External Request, indications only.** A web search on 2026-12-11 returned excerpts that it attributes to the official articles [Dev Tools: External request](https://help.manychat.com/hc/en-us/articles/14281285374364-Dev-Tools-External-request) and [Dev Tools: Basics](https://help.manychat.com/hc/en-us/articles/14281252007580-Dev-Tools-Basics). The pages themselves were not read, so these are recorded as indications, not facts:
   - after the request type, "enter the request URL and fill in the headers if necessary";
   - for POST or PUT, "fill in the request body in JSON format";
   - the timeout "is limited to 10 seconds" and cannot be changed;
   - the feature is available on certain paid plans.
2. **API reference** (read 2026-12-06, section 7 of the preparation). Bearer authentication; `GET /fb/subscriber/getInfo` at 10 queries per second. The `Subscriber` schema has personal fields and no ad, referral or entry-point field. This unit never calls the API.
3. **Not found.** No official page that lists the system fields about ads and entry points, or that documents retries, was found or read.

## 2. Unread facts and their consequences

| Fact | Consequence in this unit | Owner action |
|---|---|---|
| Whether an External Request can carry a custom header. | The intake requires the per-source key in `X-Connect-Key`. If a header is impossible, the key would have to move into the address or the body, which changes the approved contract: that goes back to the owner, and nothing live runs meanwhile. | Read the article in a real browser and send it, or confirm it in the live check. |
| Which variables a flow can insert into the body, among them a per-run value. | The flow builds `event_key`. Without a per-run variable it can be the contact ID, the flow and the date: a second referral of the same contact in the same flow on the same day then counts once. | The same article. |
| The system fields about ads and entry points (an ad ID, a reference parameter, a growth tool or trigger). | Without them a flow sends only what its builder types (flow, campaign, content), and `ad_id` stays empty. | The help page that lists them. |
| How a `ts_ref` reaches a flow (for example a reference parameter of an `m.me` or `ig.me` link). | Until it is confirmed, a referral is stored without a person, and linking a lead is unused. Nothing guesses a person. | The same page, then the live check. |
| Retries after a timeout or an error. | Undocumented. Every repeat of an `event_key` is a duplicate, so retries are safe whatever ManyChat does. | None. |
| The plan that includes External Request. | A live check needs that plan: spending, asked separately (D-120 (3)). | A decision when the live check is reached. |
| Whether ManyChat signs requests or uses fixed addresses. | Nothing suggests either. The key proves only that the sender holds the key: the source is labelled "custom sender", never proof that Meta originated the event. | None. |

## 3. Contract of the unit (as built)

- **Gate.** The new setting `TRACKING_INTEGRATIONS_MANYCHAT_ENABLED` (off by default) and the new provider rule `manychat.external_request`, recorded with the status `stale` because its pages are unread. While the rule is stale, ManyChat sources cannot be created or turned on, and the intake answers 503 `integration_unavailable`, even with the setting on. A reviewed change marks the rule current after the reading.
- **Source.** The kind `manychat` in `integration_sources`, for Owners and Admins, named and labelled "custom sender".
  - Connect issues the source's key (`mck_` and 43 characters), shows it once and seals it (`integration_signing`). Replace key issues a new one, and the previous key stays valid for 24 hours. Disabling the source stops the intake.
  - No form, connection or provider reference.
- **Intake.** `POST /integrations/manychat/{public_key}` with the header `X-Connect-Key: <key>` and a JSON object of at most 16 KiB.
  - The key is compared in constant time with every live key of the source. A missing or wrong key, or an unknown, disabled or malformed source, gets the same 401, and nothing is stored.
  - A verified request is answered 200 `{"status": "received"}` at once. Connect never calls out, so ManyChat's 10-second timeout is not reached.
- **The body.** Only these fields are read; every other field is ignored and never stored:
  - `event_key` (required): 1 to 128 printable characters without spaces, the stable reference of one referral that the flow builds;
  - `flow`, `campaign`, `content` (optional): 1 to 100 printable characters, without an email address, a phone number or a card number;
  - `ad_id` (optional): 1 to 32 digits without a leading zero. It is never checked against the card rule, so a 16-digit ad ID is accepted;
  - `ts_ref` (optional): a one-time form reference (D-129).

  A field of another type or shape makes the delivery `invalid` with the reason `invalid_submission`, and no referral is stored.
- **Deduplication.**
  - The event digest is a keyed HMAC-SHA256 of the source ID and `event_key` under the application secret (purpose `manychat-event`). It is never reversible to a subscriber ID, and the key itself is never stored.
  - The delivery row (30 days) and the referral row (13 months) are unique per source and digest. A repeat with the same key is a `duplicate` and stores nothing new: with another body, after the delivery row has gone, or concurrently.
  - The lead's event ID is derived from the digest, and the reference redeems once, so a retry never makes a second lead.
- **Referral rows.** `manychat_referrals`: the source, the digest, the receipt time, `flow`, `campaign`, `content` and `ad_id`.
  - No subscriber ID, name, phone, message, contact field or token.
  - Deleted 395 days after receipt (WA-12), and covered by the agency export without the digest, the agency purge and the data policy.
  - A referral is never linked to a person (D-068).
- **Linking.** Only through the one-time form reference (D-129). The destination `manychat` joins the form destinations: backend, database check and the tracker's `continuityReference("manychat")` (tracker 0.10.0).
  - A redeemed reference of a subject with attribution consent becomes one trusted `lead_signal` from the source, as for Tally and ClickFunnels. Admission rules, consent, tombstones and erasure stay with 004.
  - Without a reference the delivery is applied with the reason `reference_missing`.
- **Report.** `GET /agencies/{agency_id}/clients/{client_id}/manychat/referrals?since&until` (UTC days, 1 to 92, `client:read`): the total and the referrals grouped by flow, campaign, content and ad ID (at most 500 groups).
- **Diagnostics.** The delivery counts of integration sources, unchanged.
- **Interface.** A ManyChat card in the Integrations section: add a source (the key shown once with the request to configure: address, header and body template), replace the key, turn the source off or on, the delivery counts and the referral summary. In English and Arabic.
- **Catalog.** Intake sources without a provider connection (Tally, ClickFunnels, the signed webhook) are not in the H1 connector catalog, and ManyChat follows them: no catalog entry and no conformance kit, which apply to connections.
- **Migration.** `0051_manychat_referrals`. It brings:
  - the kind `manychat`;
  - the table `manychat_referrals`;
  - the destination `manychat` in the continuity check;
  - the purge step.

  The downgrade refuses while a ManyChat source, a referral or a ManyChat handoff exists. The unmerged B2.2 Zid preparation also planned the number 0051; whichever merges second takes the next number.
- **Not in this unit.** Sending anything to ManyChat, reading its API, its subscribers or contacts, and any message.
