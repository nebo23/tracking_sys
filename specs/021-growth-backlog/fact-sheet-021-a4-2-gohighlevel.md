# Spec 021-A4.2: GoHighLevel fact sheet and contract

Read: 2026-12-01, Africa/Cairo. The first reading was for the Wave A request ([wave-a-preparation.md](wave-a-preparation.md), section 6); this is the second reading, made before any code.

Approved: GP-02 and WA-5 (D-122):
- a Private Marketplace app with Location OAuth;
- the pinned Ed25519 `X-GHL-Signature`;
- opportunities as CRM deals and appointments as bookings;
- workflow webhooks are not accepted.

Status: prepared while two unit pull requests are open (PR 34 and PR 36, the D-120 limit), then approved by D-133 (1) and built after both merged (section 4, [evidence](evidence-021-a4-2-gohighlevel.md)). Nothing here called HighLevel or used a HighLevel account; the live check is deferred without spending (D-133 (3)).

## 1. Facts

1. **OAuth** ([OAuth 2.0](https://marketplace.gohighlevel.com/docs/Authorization/OAuth2.0/index.html), [FAQ](https://marketplace.gohighlevel.com/docs/oauth/Faqs)).
   - **Install link.** The app's install link is shown on its Auth page and opens `/oauth/chooselocation` (or `/v2/oauth/chooselocation`), which supports `state`. The callback carries `code`, and `state` "is returned unchanged in the `state` query parameter". The other query parameters of the link are not stated on the page; the live check records them.
   - **Token exchange.** `POST https://services.leadconnectorhq.com/oauth/token` takes `client_id`, `client_secret`, `grant_type`, `code` or `refresh_token`, `user_type` and `redirect_uri`.
   - **Token answer.** `access_token`, `expires_in`, `refresh_token`, `scope`, `userType`, `companyId` and `userId`; a Location token adds `locationId`.
   - **Lifetimes.** "Access Tokens expire after ~24 hours"; a refresh token is "valid for 1 year or until used", after which "the original Refresh Token becomes invalid". A code expires "after five minutes and can be used only once".
   - **PKCE.** "PKCE/S256 is not currently supported for the Marketplace app installation authorization flow."
   - **Revocation.** No revoke endpoint is stated. Access ends when the location uninstalls the app.
   - **Agency tokens.** An agency token can mint a Location token with `POST /oauth/locationToken`.
2. **Apps.** A Private app is "For personal/internal use, not listed in the Marketplace". Its "Who can install" setting allows agencies, sub-accounts or both. Scopes can be changed only while the app is a draft; webhook events can change at any time.
3. **Webhooks are per app.** The webhook URL is entered once in the app's Advanced Settings, Webhooks, with a toggle per event. The FAQ says: "You would start receiving the webhook event for the location." One URL therefore receives the events of every location that installed the app. Registering webhooks with a location token is not stated.
4. **Signature** ([webhook guide](https://marketplace.gohighlevel.com/docs/webhook/WebhookIntegrationGuide/index.html)).
   - `X-GHL-Signature` is Ed25519, marked "Current". The public key is published:

     ```
     -----BEGIN PUBLIC KEY-----
     MCowBQYDK2VwAyEAi2HR1srL4o18O8BRa7gVJY7G7bupbN3H9AwJrHCDiOg=
     -----END PUBLIC KEY-----
     ```
   - `X-WH-Signature` (RSA-SHA256) is "Legacy" and "will be deprecated on September 1, 2026", a date that has passed.
   - "We sign the webhook body with our private key". The guide does not say whether the raw body or a re-serialization is signed; its example verifies `JSON.stringify(req.body)`.
5. **Events** ([event pages](https://marketplace.gohighlevel.com/docs/webhook/OpportunityStatusUpdate)).
   - **Opportunity events.** `OpportunityCreate`, `OpportunityStageUpdate` and `OpportunityStatusUpdate` share one flat shape: `type`, `locationId`, `id`, `assignedTo`, `contactId`, `monetaryValue`, `name`, `pipelineId`, `pipelineStageId`, `source`, `status` and `dateAdded`. They carry no currency and no change time.
   - **Appointment events.** `AppointmentCreate`, `AppointmentUpdate` and `AppointmentDelete` carry `type`, `locationId` and `appointment`. The appointment has `id`, `calendarId`, `contactId`, `appointmentStatus`, `startTime`, `endTime`, `dateAdded`, `dateUpdated` and personal fields (address, title, notes, users). The published Update and Delete examples still say `"type": "AppointmentCreate"`.
   - **Install events.** `INSTALL` and `UNINSTALL` carry `appId`, `companyId` and `locationId`. Only the install samples show `webhookId` and `timestamp`; the opportunity and appointment events have neither.
6. **Delivery.**
   - Any non-2xx answer is retried "up to 12 times" with exponential backoff and jitter.
   - "Store webhook IDs to prevent duplicate processing" is a best practice, but these events carry no ID.
   - An endpoint that receives more than 10,000 webhooks in 3 days at under 90 percent success is paused.
7. **Limits** ([rate limits](https://marketplace.gohighlevel.com/docs/other/rate-limits)).
   - 100 requests per 10 seconds and 200,000 per day, per app and location.
   - A 429 answer has no `Retry-After` header.
   - `GET /locations/{locationId}` needs `locations.readonly` and a `Version` header.
   - The scopes of the event subscriptions are not named on the event pages; "Each endpoint's API reference page lists the scopes it requires". The live check records the scopes the app needs.
8. **Status.**
   - Feasibility is established on paper. No new dependency is needed: Ed25519 verification uses `cryptography`, which is already pinned (50.0.2).
   - The owner's live check needs a HighLevel account with a sub-account. If the owner has none, that is spending, which is asked separately.

## 2. Contract proposed for implementation

| Part | Contract |
|---|---|
| Connection | `gohighlevel` (live) and `synthetic_gohighlevel` (the stand-in), in the `crm` family of the 009 runtime: `authorized` lane, `intake`, no stream.<br><br>OAuth uses `state` without PKCE. Refresh tokens rotate, and each new one is stored first. Revocation is `unsupported`, so Connect destroys its own copy of the tokens.<br><br>Only a Location token is accepted, from an install by the sub-account itself. A Company token is refused (`location_required`). The account is the `locationId`, and its label is the location's name from `GET /locations/{id}`.<br><br>Off unless `TRACKING_CONNECTOR_GOHIGHLEVEL_ENABLED` with the app's client ID and secret, and while the `gohighlevel.oauth_api` and `gohighlevel.webhooks` rules are current. |
| Source | The `integration_sources` kind `gohighlevel`, bound to the connection, with the location in `provider_ref`.<br><br>A location has one active source in all of Connect, as a Shopify store has one connection (B1.1), because one app-level URL receives every location's events.<br><br>The source has no secret, since HighLevel signs with its own key. Its setup steps state the app's webhook URL and the events to switch on. |
| Callback | One app-level `POST /integrations/gohighlevel/webhook`, up to 256 KiB.<br><br>`X-GHL-Signature` must verify under the pinned Ed25519 key, over the raw body first and then the re-serialization of HighLevel's example; otherwise the answer is 401. The legacy RSA header is not accepted.<br><br>The event is routed by its `locationId` to that location's active source. A location without one is answered 200 and nothing is stored, so HighLevel stops retrying. |
| Read-through | The opportunity and appointment events carry no change time and no ID, so a retried or replayed old delivery could otherwise move a deal backwards.<br><br>Recommended: each signed opportunity or appointment event is treated as a signal. Connect reads the current object with the location's token (`GET /opportunities/{id}`, `GET /calendars/events/appointments/{id}`) and records that state, at its receipt time. A provider failure answers 503, so HighLevel retries.<br><br>Alternative: trust the payload in receipt order and deduplicate by the body's digest. A replay after the 30-day delivery retention would be applied again. |
| Deals | An opportunity is a `crm_deals` row: `deal_ref` = `id`, `pipeline` = `pipelineId`.<br><br>`stage` is the opportunity's status when it is `won`, `lost` or `abandoned`, and its `pipelineStageId` otherwise. An Owner's or Admin's stage rule therefore makes a pipeline's `won` status a won deal (D-068 E6), and won links to a sale only with a matching verified payment.<br><br>`monetaryValue` is not stored, because the event names no currency. A deal is never revenue. |
| Bookings | An appointment is a `bookings` row (provider `gohighlevel`): `ref` = the appointment ID, with its start and end times.<br><br>`appointmentStatus` maps as follows:<br>• `new` and `confirmed` mean scheduled;<br>• `cancelled` and `invalid` mean cancelled;<br>• `showed` means completed;<br>• `noshow` keeps the booking with its status.<br><br>A delete cancels the booking. There is no visitor link, because HighLevel offers no handoff; the contact is never read. |
| Uninstall | `UNINSTALL` of a location turns its source off and marks the connection as needing a reconnect. |
| Schema | Migration `0043_gohighlevel_crm` (the number is allocated after `0042_calendly_bookings`) adds:<br>• the providers on the checked connector tables;<br>• the kind `gohighlevel` with its `locationId` check;<br>• a partial unique index of active sources per location;<br>• `bookings` and `booking_events` provider `gohighlevel`;<br>• `crm_deals` accepting sources of that kind.<br><br>The downgrade refuses stored state. |
| Interface | A HighLevel card in the Bookings and CRM tab: connect a sub-account, add its source, and setup steps (the app's webhook URL and the six events). English and Arabic. |
| Not read or kept | Contacts, names, notes, addresses, assigned users, `monetaryValue`, workflow webhooks, conversations and every other event. |

## 3. Points that do not change WA-5

- **Webhook URL.** The proposal's per-source binding becomes routing by `locationId` on one app-level URL, because HighLevel configures one webhook URL per app. The location is still bound to one source, and another location's event still reaches no other client.
- **Won status.** HighLevel states won as a status, not a stage. Recording the status as the stage keeps the approved stage-rule mechanism of 015-D, so no new rule kind is needed.
- **Read-through.** The read-through calls are read-only, use the connection's own token, and fit HighLevel's limits.

## 4. As built

Built on `codex/spec-021a42-gohighlevel` after PR 36 merged, as D-133 (1) approves. No provider fact changed WA-5 or D-133.

| Part | As built |
|---|---|
| Family | A new connector family `crm` (catalog, manifest, conformance kit `check_crm`, frontend offering). The capability is an intake one: no stream, no PKCE, refresh, `revocation_scope` `unsupported`, all three scopes required (`locations.readonly`, `opportunities.readonly`, `calendars/events.readonly`). |
| Install link | `https://marketplace.gohighlevel.com/oauth/chooselocation` with `response_type`, `redirect_uri`, `client_id`, the space-separated `scope` and `state`. The live check records the parameters HighLevel's own link carries. |
| Token | The code is exchanged with `user_type=Location`. An answer whose `userType` is not `Location` or that has no usable `locationId` is refused with `location_required` (the connect ends with `account_unavailable`). The label is the location's name from `GET /locations/{id}`, its spaces collapsed. |
| Keys | `X-GHL-Signature` (base64, 64 bytes) is verified with the pinned key while the live connector may receive, and with the stand-in's key while the synthetic providers are configured. The stand-in's key comes from a public seed (`app.connectors.synthetic_gohighlevel`). A delivery reaches only a source whose connection belongs to the provider of the key that verified it, so a stand-in signature never reaches a live connection. |
| Answers | 401 for a missing or invalid signature (the legacy `X-WH-Signature` alone is invalid); 503 while the kind is off, and for a throttled or unavailable read; 413 above 256 KiB; 200 otherwise, including an event of a location without an active source, which stores nothing. |
| Delivery rows | One row per delivery: the digest covers the moment the read started and the body, so the same body sent again reads the current state again instead of being dropped. Reasons added in 0043: `object_missing`, `location_mismatch`, `read_failed` and `uninstalled`. |
| Ordering | A deal's `stage_at` is the moment its read started (a database clock reading before the call); a read that started earlier never replaces the state of one that started later. `previous_stage` is the stage before the latest change. |
| Outcomes | • Another event type, `INSTALL` included: `ignored`/`unsupported_event`.<br>• An event without a readable object ID: `invalid`/`invalid_deal` or `invalid_booking`.<br>• A read refused, or a connection that needs a reconnect: `ignored`/`read_failed`.<br>• An object of another location: `invalid`/`location_mismatch`.<br>• An opportunity that no longer exists, or a deleted appointment never seen before: `ignored`/`object_missing`.<br>• A deleted appointment that Connect had seen: its booking is cancelled.<br>• `noshow` keeps the booking scheduled, since the 015-D store has no no-show status.<br>• `UNINSTALL`: the source is turned off and the connection is marked `reconnect_required` with the reason `provider_revoked`; the row's reason is `uninstalled`. |
| Source | `kind` `gohighlevel` with the connection; `provider_ref` is the connection's location, never an input; no secret row, and Replace secret answers 409 `secret_managed`; creating or turning on a source of a taken location answers 409 `source_exists` without naming its holder; turning on a source whose connection is no longer active answers 409 `connection_inactive`. |
| Schema | `0043_gohighlevel_crm` as section 2 states, plus the A4.1 review's O-1: a trigger that refuses a change of `provider_ref` for every kind but `calendly`, for every role. |
| Not done | The `appId` of an `UNINSTALL` is not compared with the app (the app-level URL is the app's own); pipeline and stage names are not read, so a stage rule names the pipeline ID; agency tokens and `POST /oauth/locationToken` are not used. |
