# Spec 021 Wave A: fact sheets, contracts and the decision request

Prepared: 2026-11-30, Africa/Cairo, under D-120 (3): before Wave A's application code, the fact sheets and contracts of all its units, and one decision request with every GP row and provider choice the wave needs. Wave A is A2, A3.1 Tally, A3.2 Typeform, A3.3 ClickFunnels, A4.1 Calendly with the Cal.com reconciliation, A4.2 GoHighLevel, A5 ManyChat, A6.1 Stripe, A6.2 Whop, A6.3 Kashier, A6.4 Paymob reads and A7. Nothing here is implemented, no provider account was opened and no provider was called. Facts were read on 2026-11-30 from each provider's official documentation; a fact the pages do not state is marked as such.

Every adapter goes through the H1 catalog, manifest and conformance kit (HE-04), reuses the 015 source, secret and delivery tables, the 004 event store for leads, the 007 ledger, the 008 attribution and the 016 reports, and needs no new dependency: HMAC, Ed25519 (`cryptography`, already installed) and Standard Webhooks are covered by what the backend has. Migration numbers follow merge order after IG-P's `0036`; the numbers below are provisional until each unit's base is fixed.

## 1. A2: installation checks and source continuity

**Existing preparation.** The local branch `codex/spec-021a2-hybrid-attribution` (`3979092`, now pushed) holds D-116 and its packet: [entry review](https://github.com/nebo23/tracking_sys/blob/codex/spec-021a2-hybrid-attribution/specs/021-growth-backlog/entry-review-021-a2-hybrid.md), [design](https://github.com/nebo23/tracking_sys/blob/codex/spec-021a2-hybrid-attribution/specs/021-growth-backlog/design-021-a2-hybrid.md) and [decisions H-01 to H-05](https://github.com/nebo23/tracking_sys/blob/codex/spec-021a2-hybrid-attribution/specs/021-growth-backlog/decisions-021-a2-hybrid.md). It is consistent with D-120 except in two places:
- **H-05 (public username monitoring through a supplier)** is replaced by IG-P, which uses Meta's official Business Discovery only (D-120 (2)).
- **H-04 (Zernio managed analytics)** is a paid supplier, so it is asked separately as spending (D-120 (3)). It is not part of this request.

**Contract.**
- **A2.0 (D-116):** existing APIs only. It adds:
  - exact-origin configuration checks of a browser source in the page;
  - bounded `self_reported` observations entered by the operator;
  - a redacted support summary;
  - installation guides for Framer, Webflow and WordPress;
  - the declared content reference as the no-social-auth route.

  No endpoint, table or SDK change.
- **A2.1 (H-01, the probe):** three routes, a manager-only create and read and an exact-origin probe intake, and the table `installation_probes`. A probe capability lasts five minutes and is used once, with at most five open probes per source; ended rows are deleted within 24 hours. The probe writes nothing to collection, consent, identity, ledger or attribution.
- **A2.2 (H-02 = GP-03, the continuity handoff):**
  - A cooperating destination backend redeems once a reference that the source-side SDK obtains for a consented subject. The reference is bound to that destination and lasts five minutes.
  - It goes in the body, never a query parameter, and the destination's authenticated outcome is required.
  - The table is `continuity_handoffs`; rows are removed on withdrawal or erasure, and ended rows within 24 hours.
  - The first destination adapter is the Calendly embed (WA-4), since its `postMessage` gives the page an opaque invitee URI.
- **Migration:** `0037_installation_continuity` (two tables) if A2.1 and A2.2 are approved; A2.0 needs none.

**Rows:** GP-03 (H-02) and H-01, in section 13.

## 2. A3.1 Tally

1. **Account and access.** "Webhooks are available **for free** to all Tally users" ([webhooks](https://tally.so/help/webhooks)). API keys (Bearer) are tied to a user and inherit that user's permissions ([API keys](https://developers.tally.so/api-reference/api-keys.md)).
2. **Events and fields.** Only `FORM_RESPONSE` is shown. The payload has:
   - at the top: `eventId`, `eventType`, `createdAt`;
   - in `data`: `responseId`, `submissionId`, `respondentId`, `formId`, `formName`, `createdAt`;
   - `fields[]` with `key`, `label`, `type` and `value`.

   Hidden fields have `"type": "HIDDEN_FIELDS"` with the name as `label`, for example `utm_campaign`. No workspace or account identifier is in the payload ([webhooks](https://tally.so/help/webhooks)).
3. **Signature.**
   - Header and digest: the `Tally-Signature` header carries base64 HMAC-SHA256 with the signing secret, with no prefix.
   - Signing is optional ("When this option is enabled").
   - Exact bytes: the official example signs `JSON.stringify(req.body)` after parsing, not the raw bytes.
   - Freshness: no signed timestamp is supplied.
4. **Delivery.** A 2XX within 10 seconds counts as delivered. Otherwise there are five retries, after 5 minutes, 30 minutes, 1 hour, 6 hours and 1 day, then a one-time email to the form owner. Webhook deliveries can be listed and retried through the API ([webhooks](https://tally.so/help/webhooks), [API index](https://developers.tally.so/llms.txt)).
5. **Fields kept.** `submissionId` as the business key; `formId`; `createdAt`; the allowlisted hidden fields (`ts_subject` and the `utm_*` fields). No answer, file or PDF link.
6. **Quota.** The API allows 100 requests per minute. The submissions list is paginated; its parameters were not read and are verified at implementation.
7. **Proposal.**
   - The `integration_sources` kind `tally` with its sealed signing secret.
   - A submission is verified over the raw body first, then over the canonical compact JSON re-serialization that Tally's example signs (WA-1).
   - Deduplication is by (`source`, `submissionId`) in `integration_deliveries`.
   - A trusted `lead_signal` event is written for the client, linked to a subject only through `ts_subject` with attribution consent, as Cal.com bookings are (015-D).
   - A form is bound to a source by `formId`; any other form is refused.
   - Migration: `0038` extends the kind constraint.
8. **Status.** Public documentation read. Fixtures, the owner check (a free Tally account), customer access and production are not started.

## 3. A3.2 Typeform

1. **Account and access.** OAuth apps with the scopes `webhooks:write`, `webhooks:read`, `forms:read`, `responses:read` and `offline` ([scopes](https://www.typeform.com/developers/get-started/scopes/)). Access tokens last one week by default, and refresh rotates the refresh token ([applications](https://www.typeform.com/developers/get-started/applications/)). The plan requirement for webhooks is not stated.
2. **Events and fields.**
   - The payload has `event_id`, `event_type` (`form_response`) and `form_response`, which contains `form_id`, `token`, `submitted_at`, `landed_at`, `hidden`, `answers[]` and others.
   - "`token`: Unique ID for the typeform submission. This is identical to response id in the Responses API."
   - `answers[]` holds answered questions only ([example payload](https://www.typeform.com/developers/webhooks/example-payload/)).
3. **Signature.** The `Typeform-Signature` header carries `sha256=` followed by base64 HMAC-SHA256 "of the entire received payload as binary", with the secret set on the webhook through the API ([secure your webhooks](https://www.typeform.com/developers/webhooks/secure-your-webhooks/)). No signed timestamp is supplied.
4. **Delivery.**
   - A 2XX within 30 seconds counts as delivered.
   - On 404 or 410 the webhook is disabled at once. On 429, 408, 503 and 423 Typeform retries every 2 to 3 minutes for 10 hours; on other codes it backs off up to 4 hours.
   - The webhook is disabled after persistent failure.
   - Deliveries are kept 30 days ([webhooks](https://www.typeform.com/developers/webhooks/)).
5. **Fields kept.** `token` as the business key; `form_id`; `submitted_at`; the allowlisted `hidden` keys (`ts_subject`, `utm_*`). No answer.
6. **Quota and backfill.**
   - Backfill reads `GET /forms/{form_id}/responses` with `since`, `until`, `before` and `after`; more than 1000 responses need narrowing.
   - "Very recent responses (say within the last 30 minutes) may not be returned."
   - The rate limit is not stated on the pages read.
   - Deleting responses takes up to 1000 tokens per call and is asynchronous ([responses](https://www.typeform.com/developers/responses/reference/retrieve-responses/)).
7. **Proposal.** The kind `typeform`, connected by OAuth through the 009 runtime: Connect registers the form's webhook with a fresh per-source secret (WA-2). Otherwise as Tally: raw-body verification, deduplication on `token`, a trusted `lead_signal` event and binding by `form_id`. Migration: `0039` (kind and provider constraints). As built (unit A3.2, 2026-12-01): migration `0040_typeform_forms`, because `0039` became the A3.0 form references (D-129), and the hidden field carries the one-time reference `ts_ref`, not a token ([fact sheet](fact-sheet-021-a3-2-typeform.md)).
8. **Status.** Public documentation read. Fixtures, the owner check (a free Typeform account and an OAuth app), customer access and production are not started.

## 4. A3.3 ClickFunnels (feasibility first)

1. **Account and access.** A public API v2:
   - The base URL is the workspace subdomain, `https://{workspace}.myclickfunnels.com/api/v2/...`.
   - Tokens are Bearer and per team, through a platform application under Team settings and Developer Portal. OAuth is also offered for platforms.
   - A `User-Agent` header is required ([authentication](https://cf2.readme.io/docs/authentication.md)).
   - The plan requirement is not stated, and ClickFunnels has no free plan: a live check needs the owner's existing account or a trial, which is spending.
2. **Events and fields.**
   - V2 events include `form_submission.created`, `contact.identified`, `one-time-order.completed`, `one_time_order.refunded`, the `orders/invoice.*` family and the `subscription.*` family.
   - The envelope has `event_id` (a UUID), `event_type`, `subject_id`, `subject_type`, `workspace_id`, `funnel_id`, `page_id` and `data`.
   - V1 webhooks are deprecated ([webhooks](https://cf2.readme.io/docs/webhooks.md), [event types](https://cf2.readme.io/docs/webhook-event-types.md)).
3. **Signature.**
   - Headers: `X-Webhook-ClickFunnels-Signature` and `X-Webhook-ClickFunnels-Timestamp`.
   - Digest: hex HMAC-SHA256 of `"{timestamp}.{payload}"`, with a tolerance of 600 seconds.
   - Secret: the `webhook_secret` "only displays ... once after it is created" ([signature verification](https://cf2.readme.io/docs/signature-verification.md)).
4. **Delivery.** Success codes are 200 to 207 and 226. Retries come after 1 s, 15 s, 1 min, 5 min, 15 min, 1 h, 12 h and 24 h. "webhook events can arrive out of order." Events can be replayed from `Webhooks::Outgoing::Event`.
5. **Fields kept (A3.3).** Opt-ins as leads only: `event_id` and `subject_id` as keys, `workspace_id` and `funnel_id` as the binding, and the allowlisted hidden or URL parameters ClickFunnels passes, to be verified with a fixture. Orders are payment evidence with `payment_processor` values `stripe`, `payments_ai` and `external`; they would need the GP-04 authority rules. Proposed: leads in A3.3, orders later.
6. **Quota.** "dynamic rate limiting with a generous quota", with no numbers.
7. **Proposal.** The kind `clickfunnels` bound to (`workspace_id`, funnels), with the sealed webhook secret and timestamped HMAC, deduplicated on `event_id`, producing a trusted `lead_signal` (WA-3). Migration: `0040` (kind constraint). As built (unit A3.3, 2026-12-01): migration `0041_clickfunnels_forms`; one workspace and optionally one funnel per source; deduplicated on the workspace and the submission ID, because a replay may carry a new event ID; the hidden input `ts_ref` carries the one-time reference of D-129 ([fact sheet](fact-sheet-021-a3-3-clickfunnels.md)).
8. **Status.** Public documentation read; feasibility is established on paper. The owner check needs a ClickFunnels account; customer access and production are not started.

## 5. A4.1 Calendly, with the Cal.com reconciliation

1. **Account and access.**
   - Personal access tokens or OAuth 2.1; refresh tokens are single use with rotation.
   - "All other events are available on all Calendly plans, including Free." Only routing forms and meeting recaps need a paid plan.
   - The scopes are `webhooks:write` and `scheduled_events:read` ([create webhook subscription](https://developer.calendly.com/api-docs/calendly-api/webhooks/create-webhook-subscription.md), [scopes](https://developer.calendly.com/docs/authentication/scopes.md)).
2. **Events and fields.**
   - The events are `invitee.created`, `invitee.canceled`, `invitee_no_show.created` and `invitee_no_show.deleted`.
   - A reschedule triggers both `invitee.created` and `invitee.canceled`; the cancellation carries `"rescheduled": true`, and the invitee has `old_invitee` and `new_invitee` URIs.
   - The payload has the invitee `uri`, `email`, `name`, `status`, `questions_and_answers`, `tracking` (`utm_*`, `salesforce_uuid`) and `scheduled_event` (`uri`, `start_time`, `end_time`, `status`).
   - Sources: [reschedule guide](https://developer.calendly.com/docs/api-guides/see-how-webhook-payloads-change-when-invitees-reschedule-events.md), [sample data](https://developer.calendly.com/api-docs/calendly-api/webhooks/get-sample-webhook-data.md).
3. **Signature.**
   - Header: `Calendly-Webhook-Signature: t=...,v1=...`.
   - Digest: hex HMAC-SHA256 of `t + "." + body` with the subscription's `signing_key`. It is set on creation for a personal token and generated for OAuth apps.
   - The example tolerance is 3 minutes ([webhook signatures](https://developer.calendly.com/api-docs/overview/webhooks/webhook-signatures)).
4. **Delivery.** Calendly retries "for 24 hours with an exponential back-off", then disables the subscription ([webhook errors](https://developer.calendly.com/api-docs/overview/webhooks/webhook-errors.md)). Requests are limited to 500 per user per minute on paid plans and 50 on Free ([rate limits](https://developer.calendly.com/api-docs/overview/rate-limits.md)).
5. **Fields kept.** The invitee URI as the booking key; `old_invitee` and `new_invitee` for moves; `scheduled_event.start_time`, `end_time` and `status`; the cancellation and no-show states. No name, email, answers or location.
6. **Association.** Calendly carries only `utm_*` tracking. A subject token in a URL is not allowed (design section 4). Two ways remain:
   - The website's Calendly embed posts `calendly.event_scheduled` with the invitee URI to the page. The tracker can then send that opaque URI as a consented booking reference, and the signed webhook matches it. This is GP-03's destination adapter (WA-4) and an SDK addition.
   - Otherwise the booking is recorded without an association.
7. **Proposal.**
   - The kind `calendly` in the existing `bookings` and `booking_events`: a reschedule moves the same booking and a cancellation cancels it, as 015-D does.
   - Calendly connects by OAuth through the 009 runtime, and Connect creates the organization or user subscription with its own signing key.
   - The Cal.com reconciliation re-verifies the 015-D booking identity, reschedule, cancellation and consent cases against current `main`, without duplicating the adapter.
   - Migration: `0041` (kind and provider constraints).
   - As built (unit A4.1, 2026-12-01; see the [fact sheet](fact-sheet-021-a4-1-calendly.md)):
     - The migration is `0042_calendly_bookings`, with a `bookings` connector family.
     - A user-scope subscription of `invitee.created` and `invitee.canceled` is created per source. A Calendly user has one active source at a time.
     - Calendly's PKCE is required, so S256 is used.
     - The paired cancellation of a reschedule is ignored.
     - Both the subscription's key and the app's key are accepted, because Calendly does not state which one signs.
     - No-show events are not read.
8. **Status.** Public documentation read. Fixtures, the owner check (a free Calendly account), customer access and production are not started.

## 6. A4.2 GoHighLevel

1. **Account and access.**
   - Marketplace OAuth with a Location token (`userType` `Location`, with `locationId`) or an Agency token, which can mint Location tokens.
   - Access tokens last about 24 hours. A refresh token is valid "for up to one year, or until it is used" and rotates.
   - Codes expire after five minutes; PKCE is not supported; `state` is recommended.
   - Scopes include `opportunities.readonly` and `calendars/events.readonly`.
   - A Private app is "for personal/internal use" ([OAuth](https://marketplace.gohighlevel.com/docs/Authorization/OAuth2.0/index.html), [FAQ](https://marketplace.gohighlevel.com/docs/oauth/Faqs)).
   - A live check needs the owner's HighLevel account, which is spending if none exists.
2. **Events and fields.**
   - `OpportunityStatusUpdate` and `OpportunityStageUpdate` carry `type`, `locationId`, `id`, `contactId`, `monetaryValue`, `pipelineId`, `pipelineStageId` and `status`. Won is the value `won` of `status`.
   - `AppointmentCreate` and `AppointmentUpdate` nest `appointment` with `id`, `calendarId`, `appointmentStatus`, `startTime` and `endTime`.
   - Sources: the [event pages](https://marketplace.gohighlevel.com/docs/webhook/OpportunityStatusUpdate).
3. **Signature.**
   - `X-GHL-Signature` is Ed25519 ("Current"), with HighLevel's public key published on the [webhook guide](https://marketplace.gohighlevel.com/docs/webhook/WebhookIntegrationGuide/index.html).
   - `X-WH-Signature`, RSA-SHA256, is the legacy header that "will be deprecated on September 1, 2026".
   - The example verifies a re-serialized body.
   - Workflow "Webhook" actions are not documented as signed: they are custom senders, outside native verification.
4. **Delivery.**
   - Up to 12 retries with exponential backoff and jitter. "Store webhook IDs to prevent duplicate processing", although the event schemas do not list `webhookId`.
   - Delivery pauses for a URL with more than 10,000 webhooks in 3 days at under 90 percent success.
   - Requests are limited to 100 per 10 seconds and 200,000 a day per app and location ([rate limits](https://marketplace.gohighlevel.com/docs/other/rate-limits)).
5. **Fields kept.** Opportunity `id`, `pipelineId`, `pipelineStageId`, `status`, the change time and `monetaryValue` as the CRM's claimed value (never revenue); appointment `id`, status and times.
6. **Trust.** A won opportunity is a won deal; it links to a sale only with a matching verified payment (015-D, E5).
7. **Proposal.**
   - The kind `gohighlevel` in `crm_deals`, with stage rules per pipeline by Owner and Admin.
   - A Private Marketplace app connects by OAuth; the source is bound to the token's `locationId`, and an event of another location is refused.
   - `X-GHL-Signature` is verified with the pinned Ed25519 key, over the raw body first and then the canonical re-serialization (WA-5).
   - Events are deduplicated by `webhookId` when present, otherwise by a digest of (`type`, `id`, `status`, `pipelineStageId`).
   - Appointments go into `bookings`.
   - Migration: `0042`.
8. **Status.** Public documentation read. Fixtures, the owner check, customer access and production are not started.

## 7. A5 ManyChat (documentation pending)

The official help article on External Requests ([help.manychat.com](https://help.manychat.com/hc/en-us/articles/14281285374364-Dev-Tools-External-request)) and the API documentation refused automated reading on 2026-11-30 (HTTP 403). A safety check also stopped a second attempt, which was not repeated. None of the eight facts is verified.

The slice's contract stays as specified:
- a configured workflow request to a Connect intake with a per-source secret header, labelled "custom sender", which is not proof that Meta originated the event;
- a stable event key;
- only the referral fields (flow, campaign, content and ad reference);
- no message body, contact list or sending.

WA-6 asks how to read the documentation. Migration: a number allocated when the facts are confirmed and the base is fixed.

**Re-check of 2026-12-06 (D-136).** Each page was requested once.
- The External Request article at both help-center addresses, and the help center's front page, answered HTTP 403 again.
- `api.manychat.com/swagger` answers with a JavaScript shell (only the title "Manychat API"), so a browser is needed to read it. The second reading below rendered it.
- `manychat.github.io/dynamic_block_docs/` is readable but documents Dynamic Block replies, a different feature. It mentions no signature, secret or fixed address, so it settles nothing about the custom sender.

None of the eight facts is verified. The owner is asked for these pages, read in a real browser or saved as copies:
1. **The help article "Dev Tools: External request".** It should state:
   - the plans that can use it;
   - how a request is configured: method, headers, body, and the variables it can insert;
   - whether ManyChat signs requests or offers a secret or fixed addresses;
   - its timeouts, retries and answer mapping.
2. **The API reference at `api.manychat.com/swagger`.** It should state the base address, the key header, the subscriber read and the rate limits.
3. **The help page that lists the system fields about ads and entry points.** For example an ad ID, a reference address or parameter, and growth tool or trigger names. It shows the referral data a flow can pass.

Until then nothing is built and no API is assumed.

**Second reading of 2026-12-06 (D-137).** A headless Chromium with a new, empty profile loaded each page once.
- `api.manychat.com/swagger` rendered. Its Page API definition, `https://api.manychat.com/swagger/compileJson?type=Page_API` (OpenAPI 3.0.0, version `beta`), states:
  - authentication by the security scheme `Bearer`, an HTTP bearer token in `Authorization`;
  - paths that start with `/fb/`. The definition's `servers` entry is empty, so the base address `https://api.manychat.com` is inferred from the host that serves it; it is not stated;
  - `GET /fb/subscriber/getInfo`, with `subscriber_id` (an integer), and "Limit: 10 queries per second". The other paths state 10 to 100 queries per second; `POST /fb/sending/sendFlow` states 20 per second and 100 per subscriber per hour;
  - a `Subscriber` schema with no ad, referral or entry-point field. It holds names, gender, profile picture, locale, language, time zone, phone, email, WhatsApp and Instagram identifiers, the last input text, the last interaction and seen times, custom fields and tags;
  - a link to the help article "API Manychat".
- The help center answered with a Cloudflare verification page ("Performing security verification"). It was not pursued.

So the API reference (the second page of the list above) is read in part: the key header, the subscriber read and its limit, with the base address inferred. The help article and the system fields stay unread, and they carry the A5 contract: whether a flow's External Request can send a per-source secret header, its timeouts and retries, and which referral values a flow can insert. The API is no substitute: its subscriber carries personal fields that A5 must not keep, and no ad reference. A web search on 2026-12-06 named these official pages; their text was not read:
- "Dev Tools: External request", `https://help.manychat.com/hc/en-us/articles/14281285374364-Dev-Tools-External-request`;
- "Dev Tools: Basics", `https://help.manychat.com/hc/en-us/articles/14281252007580-Dev-Tools-Basics`;
- "API Manychat", `https://help.manychat.com/hc/en-us/articles/14959510331420-API-Manychat`.

The search did not find the page that lists the system fields about ads and entry points. A5 is not built in the Wave A completion branch; the owner's choice is item 4.1 of the [completion request](wave-a-completion.md).

## 8. A6.1 Stripe

1. **Account and access.**
   - "OAuth isn't recommended for new Connect platforms"; Connect Onboarding is recommended instead ([OAuth for Standard accounts](https://docs.stripe.com/connect/oauth-standard-accounts)).
   - Restricted API keys are recommended for most uses ([keys](https://docs.stripe.com/keys)).
   - A merchant can create the webhook endpoint in the Dashboard, or a program with `webhook_write` can create one through `POST /v2/core/event_destinations`, which returns its `whsec_` signing secret.
2. **Events and units.**
   - Money events: `charge.succeeded`, `charge.captured`, `charge.refunded` (partial refunds included), `refund.created`, `refund.updated` and `refund.failed`, and `charge.dispute.created` and `charge.dispute.closed` (`won`, `lost`, `warning_closed`). Subscriptions use `invoice.paid`.
   - Amounts are "A positive integer representing how much to charge in the smallest currency unit", and the currency is lowercase ISO ([event types](https://docs.stripe.com/api/events/types), [charges](https://docs.stripe.com/api/charges/object)).
   - The current API version is `2026-11-18.endive`, and events use the version of their endpoint ([versioning](https://docs.stripe.com/api/versioning)).
3. **Signature.**
   - Header: `Stripe-Signature: t=...,v1=...`.
   - Digest: HMAC-SHA256 of `t + "." + raw body` with the `whsec_` secret, with a 5-minute default tolerance.
   - While a secret rolls, each active secret gets its own `v1` ([webhooks](https://docs.stripe.com/webhooks)).
4. **Delivery.**
   - Stripe retries "for up to three days with an exponential back off".
   - Delivery is not ordered and can be duplicated: deduplicate on the event ID, and for the rare double event on `data.object.id` and `type`.
   - "Don't use `created` to determine event order."
   - Events are listable for 30 days, and charges are listed with `starting_after` ([webhooks](https://docs.stripe.com/webhooks), [pagination](https://docs.stripe.com/api/pagination)).
5. **Money mapping.**
   - A charge with `captured: true`, `paid: true` and `status: succeeded` is one sale, keyed by the charge `ch_` ID: `charge.succeeded` when it is captured, otherwise `charge.captured`.
   - A succeeded refund adjusts only its own parent charge.
   - A dispute is held, and posts nothing, until it closes.
   - `livemode: false` posts nothing and is counted as test mode, as A1 of D-067 does for Paymob.
   - Zero-decimal currencies follow the currency exponent.
6. **Quota.** 100 requests per second live and 25 per second in the sandbox; reads must not exceed an average of 500 per transaction ([rate limits](https://docs.stripe.com/rate-limits)).
7. **Proposal.**
   - The `payment_sources` kind `stripe`, with the merchant's endpoint secret sealed.
   - For bounded backfill and reconciliation reads, a merchant restricted key (read-only charges, refunds and disputes), sealed (WA-7).
   - The webhook endpoint is pinned to `2026-11-18.endive`.
   - A store-and-processor overlap needs the B1.1 confirmation (GP-04).
   - Migration: `0044`.
8. **Status.** Public documentation read. Fixtures are not started; the owner check runs with test-mode keys only (D-120 (4)); customer access and production are not started.

## 9. A6.2 Whop

1. **Account and access.**
   - An Account API key covers one's own account and subaccounts; an App API key reaches installing accounts.
   - Bearer tokens are used from the server only.
   - The sandbox (`sandbox-api.whop.com`) shares "no accounts, keys, products, or webhooks" with production ([auth](https://docs.whop.com/developer/guides/auth-scoping.md), [sandbox](https://docs.whop.com/developer/guides/sandbox.md)).
2. **Events and units.**
   - Events: `payment.succeeded`, `payment.failed`, `payment.pending`, `refund.created` and `refund.updated`, `dispute.created` and `dispute.updated`, and the `membership.*` family.
   - A payment's amount is "in major units, as an exact decimal string". `status` reaches `paid` "once the money moved", and `refunded_amount` and `account_id` (the receiving business) are on the payment.
   - A dispute's amount is a JSON number "in whole units" ([payment](https://docs.whop.com/api-reference/payments/payment.md), [dispute](https://docs.whop.com/api-reference/disputes/dispute.md)).
3. **Signature.** Standard Webhooks: the headers `webhook-id`, `webhook-timestamp` and `webhook-signature` (`v1,<base64>`) carry HMAC-SHA256 of `{id}.{timestamp}.{raw body}` with the `ws_` secret, which is shown once, with a 5-minute tolerance ([webhooks](https://docs.whop.com/developer/guides/webhooks)).
4. **Delivery.**
   - At least once, with 12 retries over about 3 days, and no ordering.
   - A 2xx is required "in less than 5 seconds".
   - The webhook is disabled after 72 hours with 10 or more failures; events during that time are not sent.
5. **Money mapping.**
   - `payment.succeeded` with `status` `paid` is one sale, keyed by `pay_` ID. Its amount is converted exactly from the decimal string to minor units by the currency's exponent, with no floating point.
   - A succeeded refund adjusts its `payment_id`.
   - A dispute is held.
   - `membership.*` events never post money: free and trial memberships exist.
   - The webhook envelope's `account_id` or `company_id` binds the source.
6. **Quota.** Rate limits are not stated on the pages read.
7. **Proposal.** The kind `whop` with the sealed `ws_` secret and an optional read key for reconciliation. A sandbox source is flagged test and posts nothing (WA-8). Migration: `0045`.
8. **Status.** Public documentation read. Fixtures are not started; the owner check uses the Whop sandbox only; customer access and production are not started.

## 10. A6.3 Kashier

1. **Account and access.**
   - Each mode (test and live) has its own Payment API Key and Secret Key ("Payment and Secret Keys differ for each mode").
   - Merchant APIs take the Secret Key (`ksk_test_` or `ksk_live_`) raw in `Authorization`, not as Bearer ([API keys](https://developers.kashier.io/docs/get-started/api-keys)).
2. **Events and fields.**
   - The `event` values are `pay`, `authorize`, `capture`, `refund`, `partial_refund`, `void`, `reject` and `reversal`. "`event` is not a success signal": branch on `data.status` (`SUCCESS`, `FAILURE`, `PENDING`).
   - `partial_refund` does not match a `refund` subscription.
   - `data` has `merchantOrderId`, `kashierOrderId`, `transactionId`, `amount`, `currency`, `method` and `signatureKeys` ([payloads](https://developers.kashier.io/docs/webhooks/payloads), [manage](https://developers.kashier.io/docs/webhooks/manage)).
   - **The amount's unit is not stated**: the example is `11334` with EGP, which could be minor or major units.
3. **Signature.**
   - The `x-kashier-signature` header carries hex HMAC-SHA256 with the Payment API Key of the webhook's mode.
   - The signed string is the alphabetically sorted `signatureKeys`, written as `key=value` pairs joined by `&` with the values URL-encoded. "Treat any field outside `signatureKeys` as informational" ([webhooks](https://developers.kashier.io/docs/webhooks)).
4. **Delivery.**
   - Kashier expects HTTP 200, or 409 for an event already processed, and retries "for a limited time" with an unstated schedule.
   - Duplicates are possible: key on `transactionId` and `status`.
   - Records can be read back and resent through `/v2/webhooks`.
5. **Money mapping.**
   - A `pay` or `capture` with `SUCCESS` is a sale, keyed by `transactionId` and bound to `merchantOrderId`.
   - A `refund` or `partial_refund` with `SUCCESS` adjusts only a sale of its own `kashierOrderId`; the payload names no parent transaction, which is the Paymob order rule of D-070.
   - `PENDING` and `FAILURE` post nothing; a test-mode source posts nothing.
   - A field outside `signatureKeys` is never trusted.
   - **Until the owner's test-mode check confirms the amount's unit, no Kashier amount posts.**
6. **Quota.** Rate limits exist but have no numbers. Listing uses `page` and `limit` ([dashboard API](https://developers.kashier.io/docs/dashboard-api)).
7. **Proposal.** The kind `kashier`, bound to one merchant: the MID of the source's secret key. The Payment API Key is sealed for verification and the Secret Key for reads (WA-9). Migration: `0046`.
8. **Status.** Public documentation read, with the amount unit open. Fixtures are not started; the owner check runs in Kashier's test mode; customer access and production are not started.

## 11. A6.4 Paymob reads (documentation pending)

Paymob's developer portal (`developers.paymob.com`) answers only through JavaScript, and its second host failed TLS on 2026-11-30, so the transaction-inquiry endpoints, their authentication (legacy token or the secret key), fields, limits and test separation are unverified. The contract stays as specified: bounded reads of the merchant's own transactions by order or transaction ID to reconcile held or missing callbacks, under the existing D-070 trust rules (declared live integration IDs; refunds only against their own order), with no second interpretation of the callback. WA-10 asks how to read the documentation. Migration: a number allocated when the facts are confirmed and the base is fixed, if a read table is needed.

**Re-check of 2026-12-06 (D-136).** Each page was requested once.
- `developers.paymob.com` still answers with a JavaScript shell ("Loading...").
- Its `/egypt` and `/egypt/api-reference` paths return the portal's "Page not found".
- `docs.paymob.com` presents a certificate for `*.paymob.ae` and `paymob.ae` only, so the connection fails verification. It is not bypassed.

**Second reading of 2026-12-06 (D-137).** A headless Chromium with a new, empty profile received `403 Forbidden` from `developers.paymob.com`. It was not retried. A web search on 2026-12-06 named these official pages; their text was not read:
- the Checkout API guide, whose sections include "Retrieve Transaction With Order ID" and the retrieval by transaction ID and by merchant order ID, `https://developers.paymob.com/guides/checkout-api`;
- the FAQs, which point to a "Transaction Inquiry API" section, `https://developers.paymob.com/paymob-docs/need-help/faqs`;
- the transaction callbacks, `https://developers.paymob.com/paymob-docs/manage-callback/transaction-callbacks`;
- the HMAC of the transaction callback, `https://developers.paymob.com/paymob-docs/developers/webhook-callbacks-and-hmac/hmac/hmac-transaction-callback`.

The owner is asked for these pages, saved from a real browser or pasted, covering:
- the transaction inquiry by order ID or merchant order ID;
- the retrieval of a transaction;
- the authentication (a token or the secret key);
- the test and live modes.

Nothing is built before then. A6.4 is not built in the Wave A completion branch; the owner's choice is item 4.2 of the [completion request](wave-a-completion.md).

**A case that A6.4 must pass.** A transaction never counts twice when its signed callback and a read both find it, as `test_a61_09` and `test_a62_03` prove for Stripe and Whop. A6.4 adds an integration case with:
- a sale delivered by its callback and then read: the read stores nothing new;
- a sale read first and then delivered: the callback stores nothing new;
- a refund delivered and read, in either order: it adjusts its own order once (D-070).

The case is not written: no reader exists yet.

## 12. A7 content revenue and tracking health

**Contract (GP-05).** `GET /agencies/{a}/clients/{c}/reports/content-funnel`, under the 016 rules: authorization, source-native days, revision-bound pages, explicit `missing`, `unsupported`, `partial`, `stale` and `provisional`, and bounded CSV.

Each content row has:
- the content's identity: its managed-link content reference (005), or its connected social media ID where a reference names it;
- its native social measures from the 016-A social facts;
- eligible visits, leads (trusted `lead_signal`), bookings and verified sales;
- refunds and attributed net credit by model and window, which needs `finance:read`.

Unassigned revenue and the last successful update of each stream and of the ledger are reported apart. One `as_of` and one attribution revision cover the whole answer; incompatible periods are marked, not joined. A tracking-health block lists sources without recent events, links with clicks but no consented visits, forms with rejected deliveries and connections whose coverage is stale.

**Schema.** None in the first slice: a read model over existing tables. Manual content-to-ad mappings with author, version and interval are a later proposal.

**Rows.** GP-05 and WA-11 in section 13.

## 13. The decision request

GP rows of the [decision packet](decision-packet.md) and provider choices, each with a recommendation and an alternative:

| ID | Recommendation | Alternative |
|---|---|---|
| GP-02 | Forms, bookings, CRM and DM adapters one provider at a time, each authenticated by its own verified protocol and bound to the client's configured form, account or location. Only allowlisted fields are kept and raw bodies are discarded after verification. A submission becomes a trusted `lead_signal`; a booking or CRM stage is never revenue. | A generic customer-signed webhook only, labelled custom ingestion |
| GP-03 (H-02) | Destination-bound continuity: a five-minute, one-use reference that the destination backend redeems with its authenticated outcome, never in a URL, with Calendly's embed as the first destination adapter (A2.2). H-01: the isolated installation probe (A2.1) | Same-site evidence only, with the cross-domain boundary shown as unsupported |
| GP-04 | One financial authority per payment rail or store binding, with the B1.1 overlap confirmation in both orders, extended to Stripe, Whop and Kashier. Disputes are held, not counted as refunds; test or sandbox sources post nothing | Separate, uncombined totals per payment source |
| GP-05 | The content-funnel and tracking-health read of section 12, with one `as_of` and revision, gated by finance, without a schema | Link to the existing separate reports, with no combined view |
| WA-1 | Tally: require signing on every source and verify the raw body, then the canonical compact JSON re-serialization that Tally's example signs, recording which matched | Raw-body verification only, which may reject valid Tally deliveries |
| WA-2 | Typeform: OAuth through the 009 runtime, with Connect registering each form's webhook with a fresh per-source secret | The customer pastes a secret set on a webhook they create themselves |
| WA-3 | ClickFunnels: opt-in leads in A3.3 with workspace and funnel binding; orders later under GP-04 | Leads and orders together in A3.3 |
| WA-4 | Calendly: OAuth with Connect-created subscriptions and signing keys. Bookings are associated through a tracker listener for Calendly's embed `postMessage` (exact origin `https://calendly.com`), sending the opaque invitee URI as a consented booking reference. This adds a tracker SDK method (GP-03's first adapter) | Personal access tokens, and bookings recorded without any journey association |
| WA-5 | GoHighLevel: a Private Marketplace app with Location OAuth, the pinned Ed25519 `X-GHL-Signature`, opportunities as CRM deals and appointments as bookings. Workflow webhooks are not accepted | Accept workflow webhooks through the existing provider-neutral signed webhook, labelled custom |
| WA-6 | ManyChat: complete the fact sheet by reading the documentation in the owner's Chrome through the Claude in Chrome extension, once the owner connects it; then the configured-sender contract | The owner sends the pages' text, or A5 is deferred |
| WA-7 | Stripe: the merchant creates the webhook endpoint in the Dashboard pinned to `2026-11-18.endive` and pastes its `whsec_` secret and a read-only restricted key, both sealed. Test mode only for the owner's check | Connect creates endpoints through `/v2/core/event_destinations` with a `webhook_write` key |
| WA-8 | Whop: an Account API key and a Standard Webhooks secret per source; a sandbox source is flagged test and posts nothing | An App API key through a Whop app |
| WA-9 | Kashier: verify `signatureKeys` with the mode's Payment API Key; post no amount until the owner's test-mode check confirms its unit; refunds only against their own `kashierOrderId` | Defer A6.3 until Kashier documents the unit |
| WA-10 | Paymob reads: as WA-6, read the documentation in the owner's Chrome, then propose the bounded reconciliation read | Defer A6.4 |
| WA-11 | A7 without new tables; manual content-to-ad mappings later | Add the mapping table now |
| WA-12 | Retention of the new delivery and booking rows: 13 months (395 days), like the 015 classes; raw bodies never kept | 90 days |

Asked separately, not in this request (D-120 (3)): H-04, a managed analytics supplier (Zernio), which is spending; any paid ClickFunnels or HighLevel account for a live check. No new dependency is needed for Wave A.

## 14. The owner's answer (D-122, 2026-11-30)

- Approved as recommended: GP-02, GP-03 with H-01, GP-04, GP-05, WA-1 to WA-5, WA-7, WA-8, WA-9, WA-11 and WA-12.
- Deferred to the end of Wave A: WA-6 (ManyChat, A5) and WA-10 (Paymob reads, A6.4). The owner pastes their documentation text then, or decides again.
- Not approved now: Zernio (H-04). It is a later option for providers whose own app review is slow, decided only after its cost, data processing terms and privacy text are reviewed.
- Follow-up: Meta's Unified Login, which Meta recommends for new integrations, is evaluated later (IG-P).
- The owner upgrades the native `tracking_sys` personally and only to migrations merged on `main`.
