# Spec 021-IG-P: entry review for Instagram public profiles

Prepared: 2026-11-30, Africa/Cairo. Authority: D-120 (2) amends HE-07 to build the Instagram public-profile lane now: an Owner or Admin adds an Instagram Business or Creator account to a client by its username, and Connect reads its public profile and media through Meta's official Business Discovery API with the owner's own connected Instagram professional account. Never scraping, never an unofficial or third-party scraping service, never personal or private accounts; the data is labelled public and kept apart from the insights of authorized connections.

Base: `codex/spec-021h1-provider-catalog` (H1, [PR 28](https://github.com/nebo23/tracking_sys/pull/28)), stacked on L0 ([PR 27](https://github.com/nebo23/tracking_sys/pull/27)). Facts: [fact sheet](fact-sheet-021-igp.md). Nothing here is implemented; IP-1 to IP-7 wait for the owner's answer.

## 1. What the fact sheet changes

**Business Discovery is not available through Instagram Login**, the route of Connect's existing Instagram connection (010-C). It needs Facebook Login (an Instagram professional account linked to a Facebook Page) or Meta's newer Unified Login. D-120 asks for the smallest addition in that case, so IP-1 is a new decision, not a confirmation. Two other facts narrow the owner's field list: `follows_count` is not marked public, and likes, comments and views are omitted when the account hides them.

## 2. Proposed design (the smallest addition)

### 2.1 The reader connection

A new provider in the H1 manifest, `instagram_public`, with its stand-in `synthetic_instagram_public`:
- family `public` (a new catalog family, so Analyze never treats it as a social insights account) and lane `authorized`;
- Facebook Login for Business on the owner's Meta app, with a configuration that grants `instagram_basic`, `pages_show_list`, `pages_read_engagement` and `instagram_manage_insights`;
- the exchange finds the Page's `instagram_business_account` and keeps the reader's Instagram account ID; the token is sealed as every connection's is; no stream of its own, so nothing of the reader's own account is stored;
- settings off by default: `TRACKING_CONNECTOR_INSTAGRAM_PUBLIC_ENABLED`, `TRACKING_INSTAGRAM_PUBLIC_APP_ID`, `TRACKING_INSTAGRAM_PUBLIC_APP_SECRET`, `TRACKING_INSTAGRAM_PUBLIC_CONFIG_ID`;
- a provider rule `instagram.business_discovery` beside `meta.platform_data`, registered only while both are current;
- the conformance kit (HE-04) and a constraint migration (HE-03).

### 2.2 Tracked public profiles

An Owner or Admin adds a username to a client. The agency's reader reads it: the agency's active `instagram_public` connection (IP-2). One read is one Business Discovery call that returns the counts and the most recent media. A bounded worker step of `app.connector_worker` reads each profile once a day, and an Owner or Admin may ask for one more read per profile per hour. Reads defer when `X-App-Usage` reaches 80 percent and stop when the reader needs reconnecting.

### 2.3 API (additive)

| Route | Who | Answer |
|---|---|---|
| `GET /agencies/{a}/clients/{c}/public-profiles` | `client:read` | The client's tracked profiles: username, state (`pending`, `active`, `unavailable`, `reader_missing`, `reader_reconnect_required`), the latest observation with each metric's state (`observed`, `hidden`, `not_returned`) and its time, and the reader's state |
| `POST /agencies/{a}/clients/{c}/public-profiles` | Owner, Admin | `{"platform": "instagram", "username": "..."}`, a username of 1 to 30 characters `[A-Za-z0-9._]`, kept in lower case; refuses a duplicate and a client at its limit |
| `DELETE /agencies/{a}/clients/{c}/public-profiles/{id}` | Owner, Admin | Removes the profile and deletes all its observations and media at once; audited |
| `POST /agencies/{a}/clients/{c}/public-profiles/{id}/read` | Owner, Admin | Queues one read, at most one per hour per profile |
| `GET /agencies/{a}/clients/{c}/public-profiles/{id}` | `client:read` | Daily counts for a bounded range and the recent media with their latest counts, each value with its state |

### 2.4 Schema (migration `0036_public_profiles`, additive)

| Table | Purpose and key fields | Tenancy, uniqueness and lifecycle |
|---|---|---|
| `public_profiles` | One tracked account: `platform` (`instagram`), `username`, the Instagram account `external_id` once read, `state`, `added_by_membership_id`, `added_at`, `last_read_at`, `last_outcome`, `next_read_at` | `agency_id`, `client_id` with the composite foreign key of the other client tables; unique (`client_id`, `platform`, `username`); deleted by removal, client erasure and the agency purge (017-B) |
| `public_profile_observations` | One day's counts: `observed_on`, `observed_at`, `followers_count`, `follows_count`, `media_count`, each with its state | Unique (`profile_id`, `observed_on`); the day's last read wins; deleted with the profile and after the retention period (IP-4) |
| `public_media` | One post: Instagram `media_id`, `media_type`, `media_product_type`, `published_at`, `permalink` | Unique (`profile_id`, `media_id`); deleted with the profile |
| `public_media_observations` | One day's counts of a post: `like_count`, `comments_count`, `view_count`, each with its state | Unique (`media_row_id`, `observed_on`); deleted with the post and after the retention period |

The provider names `instagram_public` and `synthetic_instagram_public` join the connection constraints in the same migration. `tracking_app` reads and writes these tables; `tracking_lifecycle` deletes expired observations. No people, consent, ledger, attribution or event table is touched.

### 2.5 Interface

- **Connections:** a "Public profiles" section to add, read and remove usernames, with each profile's state and last read. It says plainly: "public data from Instagram, not insights of a connected account".
- **Analyze, Content:** a "Public profiles" panel with the counts and recent posts. A hidden or missing value is named, never drawn as zero.
- English and Arabic, both themes, phone layout.

## 3. Decisions requested

| ID | Recommendation | Alternative |
|---|---|---|
| IP-1 | **Login route:** Facebook Login for Business on the owner's Meta app (a configuration granting `instagram_basic`, `pages_show_list`, `pages_read_engagement`, `instagram_manage_insights`), as the separate reader provider `instagram_public`. It is the route the Business Discovery reference names and the one Connect already uses for Meta advertising. The owner links the Instagram professional account to a Facebook Page. | Unified Login: no Page needed, but it uses business-portfolio system-user tokens and the Business Discovery reference does not list it, so it is the riskier route. Or defer IG-P. |
| IP-2 | **Reader model:** each agency reads its tracked profiles with its own `instagram_public` connection. The owner's agency connects the owner's account; a customer agency connects its own when it needs the lane. | One platform-wide reader (the owner's account) for every agency: simpler for the owner's test, but every agency's reads would run on one person's token and rate limit. |
| IP-3 | **Data:** the allowlist of the fact sheet, in the four tables above, labelled public and never joined to people, consent or revenue. No caption, biography, website or media file. | Keep only the latest values, with no daily history. |
| IP-4 | **Retention:** observations kept 13 months (395 days, as the provisional classes of D-027), then deleted. Removing a profile deletes everything at once; a deletion request from the account's owner is handled by removing it (Platform Terms 3.d). | 90 days. |
| IP-5 | **Bounds:** 10 profiles per client and 50 per agency in development; one daily read plus one manual read per hour per profile; the 25 most recent media per read; deferral at 80 percent of `X-App-Usage`. | Larger bounds after the owner's live check. |
| IP-6 | **Interface:** a "Public profiles" section on Connections and a panel on Analyze Content, labelled public, beside but apart from the insights of connected accounts. | The Connections section only, with no Analyze panel. |
| IP-7 | **Contract and schema:** the catalog family `public`, the five routes above and migration `0036_public_profiles` (four tables and the constraint), with no new dependency. | Defer the Analyze route and add only the profile list. |

## 4. Verification plan

- **Adapter (stand-in and fixtures):** the conformance kit, plus:
  - a reader without a linked Page is refused;
  - an age-gated, missing or personal account is `unavailable`;
  - hidden likes or views are `hidden`, never 0;
  - `follows_count` absent is `not_returned`;
  - `X-App-Usage` at 80 percent defers;
  - an expired token moves the reader to `reconnect_required`.
- **Integration:**
  - tenancy and roles (T01);
  - duplicate usernames and the per-client and per-agency limits;
  - removal deletes every row;
  - the retention cleanup;
  - the agency purge;
  - the manual read limit;
  - no write to people, consent, events, ledger or attribution.
- **Frontend:** unit cases for each state in English and Arabic, and a journey that adds, reads and removes a profile with the stand-in in Chromium and Firefox.
- **Owner live check after synthetic verification:**
  1. The owner links the Instagram professional account to a Facebook Page and adds Facebook Login for Business to the Meta app.
  2. The owner sets the four settings in `.env`, connects the reader and adds one public Business or Creator username.
  3. A read-only check confirms the counts and the recent posts.
