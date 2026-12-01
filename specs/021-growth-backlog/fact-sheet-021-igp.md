# Spec 021-IG-P: fact sheet for Instagram public profiles (Business Discovery)

Read on 2026-11-30 from Meta's official developer documentation, as D-120 (2) requires before any code. Graph API version in every example: `v27.0` ("The latest version is: v27.0", IG Media reference). No Meta app was changed and no call was made. Where a page is silent, this sheet says so.

Sources:
- [B1] Business Discovery guide: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/business-discovery
- [B2] Business Discovery reference: https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery
- [U] IG User reference: https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user.md
- [M] IG Media reference: https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media
- [O] Instagram Platform overview: https://developers.facebook.com/docs/instagram-platform/overview
- [L] Instagram API with Instagram Login: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login
- [F] Facebook Login get started: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/get-started
- [N] Instagram API with Unified Login: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login
- [R] Graph API rate limiting: https://developers.facebook.com/docs/graph-api/overview/rate-limiting
- [T] Meta Platform Terms (updated February 3, 2026): https://developers.facebook.com/terms/
- [P] Meta Developer Policies (updated February 3, 2026): https://developers.facebook.com/devpolicy

## 1. Account, login route, permissions and review

- **Login route.** Business Discovery is available "with both the Instagram API with Facebook Login and the Instagram API with Unified Login" [B1]. The reference says "Available for the Instagram API with Facebook Login" [B2]. The Instagram Login page lists comment moderation, content publishing, media insights, mentions and messaging, with no Business Discovery [L]; the overview's hosts are `graph.facebook.com` for Facebook and Unified Login and `graph.instagram.com` for Instagram Login [O]. **Connect's existing Instagram connection (010-C, Instagram Login) therefore cannot call Business Discovery.** This is the case D-120 anticipated; the smallest addition is proposed in the [entry review](entry-review-021-igp.md).
- **Facebook Login requirements.** The reader needs "an Instagram Business or Creator Account", "A Facebook Page connected to that account" and a developer account that can perform tasks on that Page [F]. The app finds the account through `GET /me/accounts` (Pages) and `GET /{page-id}?fields=instagram_business_account` [F].
- **Permissions.** A Facebook User access token with `instagram_basic`, `instagram_manage_insights` and `pages_read_engagement`; if the Page role came through Business Manager, also `ads_management` or `ads_read` [B2]. The get-started login requests `instagram_basic` and `pages_show_list` [F].
- **Unified Login.** Clients log in "with either Instagram or Facebook", need no Page, need a business portfolio, and the app receives a Business Integration System User token that "belongs to your client's business portfolio" [N]. It is "the recommended setup for new integrations. New Instagram API features are released only for this setup" [N]. Its permissions page was not read; the Business Discovery reference does not mention it [B2].
- **Access level.** Standard Access covers apps used only by people with roles on the app; Advanced Access, with App Review and Business Verification, is needed to serve professional accounts you do not own or manage [O]. For Business Discovery the docs do not say which applies when only the owner's own account is the reader; the owner-operated check of D-120 runs in development mode with the owner's role, and Advanced Access is part of the [access track](owner-access-track.md).

## 2. Request, fields, history and latency

- **Request.** `GET /<YOUR_APP_USERS_IG_USER_ID>?fields=business_discovery.username(<USERNAME>){...}` on `graph.facebook.com/v27.0`, performed on "the Instagram Business or Creator IG User who is making the query" with the target's username [B1, B2]. The answer nests the target under `business_discovery` with its own `id` [B1].
- **Account fields.** Fields marked Public on the IG User reference: `id`, `username`, `biography`, `followers_count`, `media_count`, `website`, `alt_text` [U]. **`follows_count` has no Public marker** [U]; D-120 asks for follows, so the adapter requests it and stores `not_returned` when Meta omits it.
- **Media fields.** Public on the IG Media reference: `caption`, `comments_count`, `id`, `media_product_type`, `media_type`, `media_url`, `permalink`, `shortcode`, `thumbnail_url`, `timestamp`, `username`, `view_count` [M]. `view_count` is "View count for Instagram Reels, which includes both paid and organic metrics", "Available for Business Discovery API only" [M]. `like_count` is "omitted if the media owner has hidden like counts" [M], and "The media owner can disable showing likes, comments, views, reposts, and shares — in these cases, the corresponding fields are not returned" [M]. `media_product_type` is `AD`, `FEED`, `STORY` or `REELS` and available with Facebook Login only [M].
- **Not readable.** The returned media objects cannot be read directly: a direct GET fails with insufficient permissions [B1]. `media_url` is omitted for licensed audio and for reels whose owner turned off downloads [M]. Insights (reach, impressions, saves) of another account are not available; Business Discovery returns counts only.
- **History and latency.** Business Discovery returns current values; it offers no history. A daily series exists only from Connect's own observations. Paging of the media edge and its maximum size are not stated on the pages read [B1]; the adapter pages with the returned cursor and stops at its own bound.

## 3. Signatures

Business Discovery is a read; there is no webhook. The reader connection is a Facebook Login authorization: the existing state, binding cookie and server-side code exchange of the 009 runtime apply. Facebook Login for Business (configuration ID) is already used by Connect's Meta advertising adapter (014-D), whose Graph version is also `v27.0`. Meta's deauthorize and data deletion callbacks for the app are the existing signed-request routes (010-A), which need a public address (020).

## 4. Ordering, retries, deletion and revoked access

- **Targets.** "Data about age-gated Instagram Business IG Users will not be returned" [B2]. Behavior for personal or private accounts is not stated on the pages read; the adapter treats an error or an absent `business_discovery` object as `unavailable`, never as zero.
- **Token.** The long-lived user token "is valid for 60 days" [O]. A revoked or expired token is `reconnect_required` through the existing runtime states.
- **Deletion.** Platform Terms 3.d: update or delete Platform Data "promptly after receiving a request from us or the User", delete it "as soon as reasonably possible" when retaining it "is no longer necessary for a legitimate business purpose", and on the user's request unless aggregated or de-identified [T]. Selling, licensing or purchasing Platform Data is prohibited (3.a.iv) and sharing is limited (3.c.ii) [T]. The Developer Policies' Instagram section requires respecting owners' requirements for User Content and forbids using the platform simply to display, import or back up content without permission [P]. No fixed retention period is stated [T, P].

## 5. Field allowlist, trust and minimum retained evidence

D-120 names the fields: followers, follows and media counts, and for each post its type, publication time, permalink, likes, comments and, for reels, views. Proposed allowlist: the target's `username`, Instagram `id`, `followers_count`, `follows_count`, `media_count`; per media `id`, `media_type`, `media_product_type`, `timestamp`, `permalink`, `like_count`, `comments_count`, `view_count`. Not kept: `caption`, `biography`, `website`, `media_url`, `thumbnail_url` (User Content and licensed media; data minimization). The data is public, labelled "Public data", and never joined to people, consent or the ledger; it is not insight of an authorized connection.

## 6. Quota, cost and bounds

Business Discovery "is subject to Platform Rate Limiting" rather than Instagram's Business Use Case limits [B1, O]. The general platform formula is "Calls within one hour = 200 * Number of Users", with `X-App-Usage` reporting `call_count`, `total_time` and `total_cputime` as percentages and errors 4 (app) and 17 (user) [R]. The exact Business Discovery limit is not stated [R]. One profile read with its recent media is one call; at the proposed bounds (50 profiles per agency, one daily read plus at most one manual read per hour per profile) a reader stays far below 200 calls per hour, and the adapter defers when `X-App-Usage` reaches 80 percent, as the Instagram adapter does (010-C). No cost is charged by Meta.

## 7. Required changes and tests

The proposed API, schema (migration `0036`), worker step, settings, policy rows, permissions and test cases are in the [entry review](entry-review-021-igp.md).

## 8. Status

| Stage | Status on 2026-11-30 |
|---|---|
| Public documentation | Read (this sheet) |
| Local fixtures | Not started (waits for the owner's decision) |
| Owner smoke check | Not started: needs the owner's Facebook Page linked to the owner's Instagram professional account, and Facebook Login for Business on the Meta app |
| Customer access | Not approved: Advanced Access and Business Verification ([access track](owner-access-track.md)) |
| Production | Not approved (020) |
