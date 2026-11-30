# Owner live check: Instagram public profiles (021-IG-P)

Status: written on 2026-11-30 under D-122 for unit IG-P. It extends the [local live guide](../local-live.md), whose one-time steps and `.env` keys it assumes. Every Meta fact below was read on **2026-11-30** from Meta's official pages (listed at the end); the [IG-P fact sheet](../../../specs/021-growth-backlog/fact-sheet-021-igp.md) holds the reading done before the code.

This check is **owner-operated and read-only**:
- Connect reads public Business and Creator accounts with your own Instagram professional account, through Meta's Business Discovery.
- It writes nothing to Instagram or Facebook: no post, comment, like, message or setting.
- It reads no private or personal account, and never scrapes.

## Before you start

- **IG-P is merged on `main`.** You upgrade `tracking_sys` only to merged migrations. After the merge, back up and upgrade to `0036_public_profiles` with step 4 (**Back up and upgrade `tracking_sys`**) of the [local live guide](../local-live.md).
- The workstation is set up as in that guide: the token keyrings, the callback relay on `https://localhost`, and `TRACKING_CONNECTOR_REDIRECT_URI=https://localhost/connectors/oauth/callback`.
- Your Instagram account is a professional account (Business or Creator). The account you connected for the Instagram connector (D-121) is fine.

## 1. Link your Instagram professional account to a Facebook Page

Business Discovery is read through Facebook Login, which reaches your Instagram account through a Facebook Page linked to it. Prefer a Page that you manage yourself rather than through a business portfolio (see the warning of step 6).

**From Facebook on a computer.** You need Facebook access, or task access, to the Page.
1. Log in, click your profile photo at the top right, click **See all profiles** and select the Page.
2. Click the Page's profile picture, then **Settings and privacy**, then **Settings**.
3. Under **Permissions**, click **Linked accounts**, then **Instagram**.
4. Click **Connect account** and follow the steps.

**Or from the Instagram app.** You need **Full control** of the Page. If the Page is in a business portfolio, the Instagram account must be in the same portfolio, and an Instagram account can belong to only one portfolio at a time.
1. Open your profile and tap **Edit profile**.
2. Under **Public business information** (business account) or **Profile information** (creator account), tap **Page**, then **Connect or create**, then **Continue**.
3. Tap **Login to Facebook**, then **Continue**, choose the Page and tap **Connect**.

Once they are linked, anyone with access to either the Page or the account can manage both.

## 2. The Meta app for the reader

> **Use a Meta app other than the one that holds your Instagram connection.**
> - Your Instagram connector's app (010-B, D-121) has the **API setup with Instagram login**.
> - Meta's documentation allows one Instagram setup per app in the use-case flow ("If you want to implement both setups, create an app for each setup"), and it does not say whether a Business app may hold both.
> - Changing that app could disturb your live Instagram connection.
> - The reader therefore uses a Business app with **Facebook Login for Business**. If you already have one for Meta advertising (014), you may use it. Otherwise, creating one is free and your decision.

1. In the Meta App Dashboard, create an app of type **Business** with the use case **Other**, as in the [010-B checklist](../../../specs/010-instagram/feasibility-checklist.md). App types cannot be changed later.
2. In the left menu, select **Add Products**.
   - Add **Facebook Login for Business** (**Set Up**).
   - Add **Instagram**, and choose **API setup with Facebook login**.
3. You are the app's administrator, which is enough.
   - Meta needs no App Review for an app used only with professional accounts you own or manage: Standard Access.
   - Apps in development mode grant permissions only to people with a role on the app.

## 3. Redirect address

Open **Facebook Login for Business > Settings > Client OAuth Settings**:

| Setting | Value |
|---|---|
| Client OAuth login | Yes |
| Web OAuth login | Yes |
| Enforce HTTPS | Yes |
| Use Strict Mode for redirect URIs | Yes (Meta requires it for all apps) |
| Embedded Browser OAuth Login | No |
| Login with the JavaScript SDK | No (Connect does not use the SDK) |
| Valid OAuth Redirect URIs | `https://localhost/connectors/oauth/callback`, exactly, without a trailing slash |

Select **Save changes**. Meta compares the full address exactly. Its current pages do not say whether a `localhost` host is accepted here. **If the field refuses it, stop and tell Claude.**

## 4. The reader's configuration

1. Open **Facebook Login for Business > Configurations** and select **+ Create configuration**.
2. Name it, for example `Connect public profiles reader`.
3. As the access token type, choose **User access token**, not System-user access token. Keep the expiration Meta offers: Connect exchanges the token for the long-lived one, which lasts about 60 days.
4. For assets, keep what Meta offers. A user token follows your own account's access.
5. Select exactly these permissions:
   - `instagram_basic`
   - `pages_show_list`
   - `pages_read_engagement`
   - `instagram_manage_insights`

   If Meta adds a dependency itself (its reference lists `pages_read_user_content` for `instagram_basic`), leave it. Connect asks for nothing else and uses none of it.
6. Select **Create**, then copy the **Configuration ID** (digits) that Meta shows for it.

Meta grants all or nothing. If any of these permissions is left unticked at login, the app receives none, and Connect answers that permissions are missing.

## 5. `.env`

Put these in the ignored `.env` yourself. Never paste them into a conversation.

| Key | Value |
|---|---|
| `TRACKING_CONNECTOR_INSTAGRAM_PUBLIC_ENABLED` | `true` |
| `TRACKING_INSTAGRAM_PUBLIC_APP_ID` | The app's ID (**App settings > Basic**) |
| `TRACKING_INSTAGRAM_PUBLIC_APP_SECRET` | The app's secret (**App settings > Basic**, **Show**) |
| `TRACKING_INSTAGRAM_PUBLIC_CONFIG_ID` | The Configuration ID of step 4 |

Then run `python -m app.local_live --check`. Its **Providers** line must list `instagram_public`, and nothing starts. The provider rules `meta.platform_data` and `instagram.business_discovery` stay current until their reviews (2027-11-17 and 2027-11-30).

## 6. Connect the reader

1. Start Connect with `python -m app.local_live`.
2. Open a client's **Connections**. Under **Public profiles**, select **Connect a reader**, choose **Instagram public profiles** and select **Continue to the provider**.
3. In Facebook's dialog, log in and grant **only the Page linked to your Instagram account**. Connect needs exactly one linked professional account.
4. The browser returns through the relay. The section says **Read with the agency's reader @your-account, connected for this client**.

If Connect says it needs exactly one Instagram professional account linked to a Facebook Page, check step 1 and grant a single Page.

> **Warning: business portfolios.** If your access to the Page comes through a business portfolio (Business Manager), Meta's Business Discovery reference also requires `ads_read` or `ads_management`. That is outside the approved permissions of IP-1. **Stop and tell Claude before adding it.**

## 7. Follow one public account and check (read only)

1. Under **Public profiles**, select **Add a profile** and enter the username of a public Business or Creator account, with or without the @. Any well-known brand's public account works.
2. The local connector worker runs every 60 seconds and reads the profile within a minute or two. Reload the page.
3. **Read now** asks for one more read, at most once per hour per profile.

| Check | Expected in Connect |
|---|---|
| Followers and posts | Match the profile in Instagram, apart from changes since the read |
| Following | A number, or **Not returned by Instagram** (Meta does not mark `follows_count` public), never 0 |
| A post whose owner hides its likes | **Hidden by the account**, never 0 |
| Reels and other posts | Reels show views; a photo's views are **Not returned by Instagram** |
| A personal, private or age-restricted username | **Not available** |
| **Analyze > Content > Public profiles** | The same counts, and the 25 most recent posts with their links |

Report to Claude anything that differs. In particular, report this case: your reader connects, but every followed account fails while your own account works. Business Discovery may then need Advanced Access to read other accounts, with App Review and Business Verification, which belong to the [owner access track](../../../specs/021-growth-backlog/owner-access-track.md).

## 8. Ending the check

1. Remove the followed profile in Connect. Everything read for it is deleted at once.
2. **Disconnect** the reader in the Public profiles section.
3. In Facebook, click your profile picture, then **Settings and privacy**, then **Settings**. Open **Business integrations** on the left, select the app, then **Remove** and **Remove** again.
4. Without these steps the long-lived token still ends after about 60 days. Meta's data access for `instagram_basic` and `instagram_manage_insights` also ends 90 days after your last activity. In both cases the reader shows that it needs reconnecting.

## Follow-up: Unified Login

Meta calls Unified Login "the recommended setup for new integrations" and releases new Instagram API features only for it.
- It needs a business portfolio but no Page.
- Its tokens are system-user tokens that belong to the client's portfolio.
- The Business Discovery guide names both setups, while its reference names only Facebook Login.

D-122 records it as a follow-up to evaluate later. Nothing in this check uses it.

## Sources (read on 2026-11-30)

- Facebook Login for Business: <https://developers.facebook.com/documentation/facebook-login/facebook-login-for-business.md>; manual flow: <https://developers.facebook.com/documentation/facebook-login/guides/advanced/manual-flow.md>; login security: <https://developers.facebook.com/docs/facebook-login/security/>
- Instagram API with Facebook Login: <https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/get-started.md>, <https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/business-login-for-instagram.md>; overview and tasks: <https://developers.facebook.com/documentation/instagram-platform/overview.md>
- App use case and app types: <https://developers.facebook.com/documentation/development/create-an-app/instagram-use-case.md>, <https://developers.facebook.com/documentation/development/create-an-app/app-dashboard/app-types.md>; modes, roles and access levels: <https://developers.facebook.com/documentation/development/build-and-test/app-modes.md>, <https://developers.facebook.com/documentation/development/build-and-test/app-roles.md>, <https://developers.facebook.com/documentation/development/graph-api/overview/access-levels.md>; Instagram App Review: <https://developers.facebook.com/documentation/instagram-platform/app-review.md>
- Business Discovery: <https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/business-discovery.md>, <https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery.md>; permissions: <https://developers.facebook.com/docs/permissions/>
- Tokens: <https://developers.facebook.com/documentation/facebook-login/guides/access-tokens.md>, <https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived/>, <https://developers.facebook.com/docs/facebook-login/access-tokens/debugging-and-error-handling>; data access expiration: <https://developers.facebook.com/docs/facebook-login/auth-vs-data/>
- Linking a Page from Facebook: <https://www.facebook.com/help/1148909221857370>; from Instagram: <https://www.facebook.com/business/help/898752960195806>; Business integrations: <https://www.facebook.com/help/405094243235242>
- Unified Login: <https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login.md>
