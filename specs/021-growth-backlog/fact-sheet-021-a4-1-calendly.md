# Spec 021-A4.1: Calendly fact sheet and contract

Read: 2026-12-01, Africa/Cairo. The first reading was for the Wave A request ([wave-a-preparation.md](wave-a-preparation.md), section 5); a second reading was made before any code.

Approved: GP-02, GP-03 with H-01, and WA-4 (D-122):
- Calendly connects by OAuth through the 009 runtime.
- Connect creates the user's webhook subscription with its own signing key.
- Bookings go into the 015-D booking store and are never revenue.
- A booking is linked to a visitor only through the destination-bound continuity handoff of A2.2.
- The Cal.com reconciliation re-verifies 015-D on current `main` without a second adapter.

Nothing here called Calendly or used a Calendly account.

## 1. Facts

1. **OAuth.**
   - Authorization is at `https://auth.calendly.com/oauth/authorize`, with `client_id`, `response_type=code`, `redirect_uri`, `code_challenge_method=S256` and `code_challenge`.
   - PKCE is required: "Every OAuth app must use PKCE conforming to RFC 7636, with the S256 method. If the request does not include a code_challenge, it fails."
   - The token endpoint is `POST https://auth.calendly.com/oauth/token`, form-encoded. A server app sends its client ID and secret by HTTP Basic.
   - The token answer has `access_token`, `refresh_token`, `expires_in`, `owner`, `organization` and an optional `scope`. "Access Tokens expire after 2 hours."
   - "Refresh Tokens don't expire until they are used", and a refresh token "is revoked immediately after a successful POST /oauth/token call". Reusing one answers 400 or 401 `invalid_grant`.
   - `POST https://auth.calendly.com/oauth/revoke` takes `client_id`, `client_secret` and `token`, and answers 200.
   - At most 8 tokens per user may be requested in one minute.

   Sources: [creating an OAuth app](https://developer.calendly.com/docs/authentication/creating-an-oauth-app.md), [authorize](https://developer.calendly.com/api-docs/calendly-o-auth/o-auth/get-oauth-authorize.md), [refresh](https://developer.calendly.com/api-docs/calendly-o-auth/o-auth/post-oauth-refresh-token.md), [revoke](https://developer.calendly.com/api-docs/calendly-o-auth/o-auth/post-oauth-revoke.md), [rotation guide](https://developer.calendly.com/docs/authentication/refresh-token-rotation-guide.md).
2. **Scopes** ([scopes](https://developer.calendly.com/docs/authentication/scopes.md)):

   | Scope | What it allows |
   |---|---|
   | `users:read` | `GET /users/me` |
   | `webhooks:write` | "Create or delete webhook subscriptions" |
   | `webhooks:read` | List and read subscriptions |
   | `scheduled_events:read` | Needed for the `invitee.created` and `invitee.canceled` events |

3. **The user.** `GET https://api.calendly.com/users/me` answers a `resource` ([get current user](https://developer.calendly.com/api-docs/calendly-api/users/get-current-user.md)):
   - `uri`, the "Canonical reference (unique identifier) for the user", of the form `https://api.calendly.com/users/{uuid}`;
   - `current_organization`, the URI of the user's organization;
   - the user's name and email. Connect keeps the UUID and the name, never the email.
4. **Subscriptions** ([create](https://developer.calendly.com/api-docs/calendly-api/webhooks/create-webhook-subscription.md), [delete](https://developer.calendly.com/api-docs/calendly-api/webhooks/delete-webhook-subscription.md)):
   - Create with `POST /webhook_subscriptions` and `url`, `events`, `organization`, `scope` (`organization`, `user` or `group`), an optional `user` and an optional `signing_key`. `signing_key` is an "Optional secret key shared between your application and Calendly".
   - The answer 201 holds `resource.uri` (`https://api.calendly.com/webhook_subscriptions/{uuid}`), `callback_url`, `state` and `creator`.
   - A second subscription with the same URL answers 409, "Hook with this url already exists".
   - `DELETE /webhook_subscriptions/{uuid}` answers 204.
   - The invitee events are "available on all Calendly plans, including Free".
5. **Signature** ([webhook signatures](https://developer.calendly.com/api-docs/overview/webhooks/webhook-signatures.md)):
   - The header looks like `Calendly-Webhook-Signature: t=1492774577,v1=5257a869...`. It is the hex HMAC-SHA256 of `t + "." + body`.
   - The Ruby example signs the raw body; the Node example signs `JSON.stringify` of the parsed body.
   - The examples use a three-minute tolerance.
   - For OAuth apps, "a webhook signing key will automatically be generated for all webhooks related to your application", shown once.
   - The documentation does not say which key signs a subscription that an OAuth app created with its own `signing_key`. Connect therefore accepts both (section 2), and the owner's check records which one Calendly uses.
6. **Deliveries** ([sample webhook data](https://developer.calendly.com/api-docs/calendly-api/webhooks/get-sample-webhook-data.md), [reschedules](https://developer.calendly.com/docs/api-guides/see-how-webhook-payloads-change-when-invitees-reschedule-events.md)):
   - The body has `event`, `created_at`, `created_by` ("The user who created the webhook", a user URI) and `payload`.
   - The invitee `payload` has:
     - `uri` (`https://api.calendly.com/scheduled_events/{event}/invitees/{invitee}`);
     - the name and email, `questions_and_answers` and `tracking`;
     - `status`, `rescheduled`, `old_invitee` and `new_invitee`;
     - `cancellation` (on `invitee.canceled` only);
     - `scheduled_event`, with its `uri`, `start_time`, `end_time`, `event_type` (`https://api.calendly.com/event_types/{uuid}`), `location` and members.
   - A reschedule sends both events. The old invitee is cancelled with `rescheduled: true`, and the new invitee carries `old_invitee`.
7. **Limits** ([rate limits](https://developer.calendly.com/api-docs/overview/rate-limits.md)):
   - 50 requests per user per minute on the Free plan and 500 on paid plans.
   - A 429 answer reports the limit in the `X-RateLimit-*` headers.
   - A4.1 makes four calls per source at most: the user, a stale subscription's deletion, the creation, and the deletion when the source is turned off.
8. **Status.**
   - Feasibility is established on paper.
   - The owner's live check needs a free Calendly account and an OAuth app in Calendly's developer portal. That app is an account the owner creates; it costs nothing.
   - The A2.2 embed listener is already in tracker 0.7.0 and later.

## 2. Contract as built

| Part | Contract |
|---|---|
| Connection | The connector providers `calendly` (live) and `synthetic_calendly` (the stand-in) form the family `bookings` (lane `authorized`, `intake`). There is no stream.<br><br>OAuth uses PKCE S256 and the client credentials by HTTP Basic. Refresh tokens rotate: the runtime stores each new one before any other step. Revocation is by token.<br><br>The account is the user's UUID with its name; the email is never stored.<br><br>Off unless `TRACKING_CONNECTOR_CALENDLY_ENABLED`, the app's ID and secret, and current `calendly.oauth_api` and `calendly.webhooks` rules (until 2027-12-01). |
| Source | The `integration_sources` kind `calendly`, created by an Owner or Admin with a name and the bookings connection (`connection_id`). Only one Calendly source of a connection is active at a time (409 `source_exists`).<br><br>When the source is created, Connect creates the user-scope subscription of `invitee.created` and `invitee.canceled` with the source's callback and a signing key it generated, which is sealed and never shown. The subscription's UUID is kept in `provider_ref` and is not shown as a form.<br><br>Turning the source off deletes the subscription, as far as Calendly answers. Turning it on again first deletes the old subscription, then creates a new one with a new key. A disconnect turns the connection's sources off without deleting the subscription: its deliveries answer 410 until Calendly disables it after 24 hours of retries.<br><br>The key is managed by Connect: replacing it by hand answers 409 `secret_managed`. |
| Callback | `POST /integrations/calendly/{isk_...}`, up to 256 KiB.<br><br>`Calendly-Webhook-Signature` must be `t=<seconds>,v1=<hex>`, with the HMAC-SHA256 of `t.body` under:<br>• one of the source's live keys, or<br>• the OAuth app's key when `TRACKING_CALENDLY_WEBHOOK_SIGNING_KEY` is set.<br><br>The raw body is tried first, then its re-serialization. The time must be within 180 seconds. Otherwise the answer is 401 and nothing is stored.<br><br>A source that was turned off, or whose connection ended, answers 410. |
| What is read | The event, `created_at`, `created_by` and, from the invitee: its UUID, `old_invitee` and `rescheduled`, and the scheduled event's start, end and event type.<br><br>The name, email, answers, tracking values, location, members and every other field are never read or stored. |
| Outcomes | • `created_by` other than the connected user: `invalid`/`form_mismatch`.<br>• Another event: `ignored`/`unsupported_event`.<br>• The cancellation that pairs with a reschedule (`rescheduled: true`): ignored, whichever delivery arrives first.<br>• An unreadable invitee: `invalid`/`invalid_booking`.<br>• Otherwise the 015-D booking store applies the event:<br>&nbsp;&nbsp;– `invitee.created` books;<br>&nbsp;&nbsp;– with `old_invitee` it reschedules the same booking;<br>&nbsp;&nbsp;– `invitee.canceled` cancels it.<br>• A new booking redeems the Calendly handoff of its invitee URI once (A2.2): `linked`, or the reference's reason.<br><br>A repeated delivery is a no-op. Every outcome answers 200. |
| Schema | Migration `0042_calendly_bookings` adds:<br>• the providers on the checked connector tables;<br>• the kind `calendly`, its `provider_ref` and connection checks, and the partial unique index of active Calendly sources per connection;<br>• `bookings` and `booking_events` provider `calendly`;<br>• `GRANT UPDATE (provider_ref)` to the runtime role, so a source turned on again keeps its new subscription.<br><br>The downgrade refuses stored Calendly state. |
| Interface | A Calendly card in the Bookings tab:<br>• connect a Calendly user (the connect dialog offers only booking tools);<br>• receive its bookings;<br>• the setup steps: the subscription, the embed with `continuity: { calendly: true }`, what is linked, and the free plan;<br>• rename, turn off or on.<br><br>The connection returns to the Bookings tab. English and Arabic. |
| Cal.com | Unchanged. Its 015-D booking identity, reschedule, cancellation and consent cases, and the A3.0 reference cases, ran again on this base (evidence section 2). |
| Not read or kept | Routing forms, no-shows, meeting recaps, the user's events and invitees outside the subscription, and the organization's other users. |
