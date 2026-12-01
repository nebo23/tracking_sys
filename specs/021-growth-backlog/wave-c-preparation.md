# Spec 021 Wave C: fact sheets, contracts and the decision request

Prepared: 2026-11-30, Africa/Cairo, under D-120 (3), while unit pull requests 30 and 31 wait for review. Wave C is C1 aggregate audience, C2 intent and declared offer fit, C3 observed customer value and cohorts, and C4 content tags and equal-age comparison ([slice plan](slices/021-c-audience-intelligence.md)). Only C1 reads providers; C2 to C4 are rules over data Connect already holds. Nothing here is implemented and no provider was called. Provider facts were read on 2026-11-30 from official documentation; a fact the pages do not state is marked **unverified**.

Status: approved on 2026-12-01 as recommended (D-130): GP-07, GP-08 and WC-1 to WC-8. Wave C follows Wave B in the tracker's order; any AI suggestion (D1) and any spending are asked separately when reached.

The audience boundary of D-112 holds throughout: aggregate audience reports stay apart from known-person intent, voluntarily declared budget and observed purchases, and nothing infers a person's income or ability to pay from views, demographics or devices. No new dependency and no machine-learning model is needed.

## 1. C1 aggregate audience

### 1.1 Instagram (the 010 connection, Instagram Login)

1. **Access.** Account insights need `instagram_business_basic` and `instagram_business_manage_insights` with Instagram Login (`instagram_basic`, `instagram_manage_insights` and `pages_read_engagement` with Facebook Login), the scopes 010 already holds; "Advanced Access if your app serves Instagram professional accounts you don't own or manage" ([insights](https://developers.facebook.com/docs/instagram-platform/insights)).
2. **Metrics.** `follower_demographics` and `engaged_audience_demographics`, period `lifetime`, `metric_type` `total_value`, breakdowns `age`, `city`, `country`, `gender`, with a required `timeframe` (`this_week` is the last 7 days, `this_month` the last 30); "Does not support `since` or `until`" ([account insights](https://developers.facebook.com/docs/instagram-platform/api-reference/instagram-user/insights)). The same page says the `last_14_days`, `last_30_days`, `last_90_days` and `prev_month` timeframes "will no longer be supported beginning with v20.0" while still listing them: only `this_week` and `this_month` are used.
3. **Limits.** "Demographic metrics only return the top 45 performers"; "Only viewers for whom we have demographic data are used"; "Summing demographic metric values may result in a value less than the follower count". Follower demographics are "Not returned if the IG User has less than 100 followers", engaged-audience demographics below 100 engagements in the timeframe; an unavailable metric returns an empty set, not 0.
4. **Scope.** Account level only: media insights have no demographic metric ([media insights](https://developers.facebook.com/docs/instagram-platform/reference/instagram-media/insights)). Data "may be delayed up to 48 hours"; account metrics are "stored for up to 90 days".

### 1.2 YouTube (the 011 connection)

1. **Access.** `yt-analytics.readonly`, which 011 holds; the query page also says requests "now require access to the https://www.googleapis.com/auth/youtube.readonly scope", which 011 also holds ([authentication](https://developers.google.com/youtube/analytics/authentication), [query](https://developers.google.com/youtube/analytics/reference/reports/query)).
2. **Reports.** Viewer demographics: dimensions `ageGroup` (`age13-17` to `age65-`) and `gender` (`female`, `male`, `user_specified`), metric `viewerPercentage`, "The percentage of viewers who were logged in when watching", filterable by one country and one video ([dimensions](https://developers.google.com/youtube/analytics/dimensions), [metrics](https://developers.google.com/youtube/analytics/metrics)). Geography (`country`; `province` only with `country==US`; `city` at most 250 rows and only from 2022-01-01), device (`deviceType`, `operatingSystem`) and traffic source (`insightTrafficSourceType`) with `views` and watch time, each filterable to one video ([channel reports](https://developers.google.com/youtube/analytics/channel_reports)).
3. **Days.** Pacific time; recent days are missing until every requested metric is available. A privacy threshold for small audiences is **unverified** (no page states one).

### 1.3 Contract

- **Streams.** Instagram `audience` (follower and engaged-audience demographics by age, gender and country, `this_month`, read weekly); YouTube `audience` (demographics by age and gender, views by country, device type and traffic source, per channel and per video for the client's 20 most viewed videos of the period, read weekly over the last complete 28 days). City is not read in the first slice.
- **Storage.** One table, `audience_observations`: connection, scope (`account` or `content` with the provider's content ID), report, period start and end in the provider's days, dimension, category, measure, value, unit (`count` or `percentage`), state (`observed`, `not_returned`, `below_threshold`), observed time and definition version. Provider values only: a percentage is never turned into a count, and a missing category is never zero (GP-07).
- **Report.** `GET /agencies/{a}/clients/{c}/reports/audience` (client:read) under the 016 rules: account and content scopes in separate sections, the percentage base named (followers, engaged accounts, logged-in viewers), the top-45 and threshold limits stated, no sum across platforms and no join to people.
- **Lifecycle.** Disconnect, erasure of the connection's data and agency purge remove the rows; retention below.

## 2. C2 intent and declared offer fit

**Contract (GP-08), deterministic, no score.**

- **Intent `intent-v1`**, computed at read time for a known person (006) from consent-qualified evidence in the trailing 30 days: `unknown`, `observed_interest` (an eligible visit or content-origin lead), `considering` (a voluntarily submitted offer inquiry, or visits in two distinct sessions to a pricing page the Owner or Admin configures as an exact origin and path prefix of a registered site), `action_taken` (an active booking or a server-confirmed checkout start). The strongest currently valid result wins; cancelled bookings and bot-labelled or retried events give nothing; each result lists its evidence references, window, as-of time and rule version.
- **Declared offer fit**, from a voluntary declaration: an offer (name, price range and currency, use cases, versioned, configured by Owners and Admins), and per person the selected offer, a budget band and currency, a use case and an optional timing. Results `unknown` (absent, withdrawn, expired or another currency), `declared_match`, `declared_mismatch`, `needs_clarification`. Always shown as self-reported; no currency conversion; no default for a missing answer.
- **Declarations intake.** A trusted server route with a client-granted ingest key (`events:write`), for a subject with `identity_link` consent, like the 006 assertions; never from a browser alone. A declaration expires after 90 days, and is deleted at withdrawal, erasure and expiry.
- **Schema.** `offers` (versioned configuration) and `offer_declarations` (person, offer version, band, currency, use case, timing, received and expiry times); intent needs no table.
- **Access.** Person-level intent and fit need `identity:read`; the offer configuration is Owner and Admin; nothing joins C1 aggregates.

## 3. C3 observed value and cohorts

**Contract (GP-08), read model only, no schema.** Per person (`identity:read` and `finance:read`): net verified purchases to date by currency, order count, average order value, repeat purchase, refunds and the observation period, from the 007-C sale associations and the published ledger. Cohorts: customers grouped by the month of their first verified purchase and by the source of their first attributed touch (content, campaign, ad) under the client's default model, compared at equal maturity (30 and 90 days after the first purchase); a cohort younger than the window is marked incomplete; a customer counts once per cohort; currencies never sum. Late refunds revise the views at the next ledger revision. No predicted lifetime value, no creditworthiness and no profit.

## 4. C4 content tags and equal-age comparison

**Contract.**

- **Tags.** Client-owned tags of three kinds (campaign, topic, format), assigned to a content item (a connected post or video, or a managed-link content reference) by Owners, Admins and Analysts with a valid-from and valid-to history and an audit row; a tag never rewrites stored attribution.
- **Equal-age comparison.** Views and engagement at 7, 30 and 90 days after publication, from Connect's daily observations (YouTube's per-video days; Instagram's daily lifetime snapshots, so an Instagram value is the first snapshot at or after the age, labelled as such); an item younger than the age is excluded and counted as too young. Groups by tag show the median, the number of items and the outcome measures of A7 (leads, sales) where available.
- **Rule-based notes** (no AI): a group with strong visits but no downstream evidence, a format whose 30-day median beats the client's median, each naming the metric, scope, baseline, period and caveat, shown only when the group has at least 5 items of the age (WC-7).
- **Schema.** `content_tags` and `content_tag_assignments`.

## 5. The decision request

GP rows of the [decision packet](decision-packet.md) and choices, each with a recommendation and an alternative:

| ID | Recommendation | Alternative |
|---|---|---|
| GP-07 | Aggregate audience reports only for supported scopes and dimension combinations, provider values only, with thresholds and missing categories explicit; never joined to people | Query on demand with a short cache and no stored history |
| GP-08 | Deterministic `intent-v1`, voluntary declared offer fit and recorded value as three separate fields, no combined score, no demographic or device proxy | Show only the raw eligible events and declarations |
| WC-1 | C1 first release: Instagram follower and engaged-audience demographics (age, gender, country) and YouTube demographics, country, device and traffic source, per channel and for the 20 most viewed videos, read weekly | Instagram and YouTube demographics only, no device or traffic source |
| WC-2 | Retention of audience observations: 13 months (395 days), capped by provider rules | 90 days, matching Instagram's own storage |
| WC-3 | `intent-v1` with a 30-day window, a pricing page configured as an exact origin and path prefix, and two distinct sessions for `considering` | A 14-day window and one pricing visit |
| WC-4 | Declarations only through the trusted server route with an ingest key, for subjects with `identity_link` consent, expiring after 90 days | Declarations also from the browser tracker after consent |
| WC-5 | Offers and the pricing page configured by Owners and Admins; person-level intent and fit with `identity:read`, value with `finance:read` too | Person-level results for Owners and Admins only |
| WC-6 | Cohorts by first verified purchase month and first attributed source, compared at 30 and 90 days, incomplete cohorts marked | Cohorts by first purchase month only |
| WC-7 | Tags with history; equal-age windows 7, 30 and 90 days; notes only for groups of at least 5 items | Tags and equal-age tables only, no notes |
| WC-8 | Retention: declarations 90 days at most; tags and assignments for the life of the client, removed at agency purge | Tags 13 months after their last change |

Asked separately (D-120 (3)): any AI suggestion of tags or notes (D1), and any spending. No new dependency is needed for Wave C.
