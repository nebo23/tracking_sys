# Owner live check: Shopify (021-B1.1)

Status: written on 2026-11-30 under D-124 for the Shopify adapter merged in PR 26 (D-118, D-119). It extends the [local live guide](../local-live.md), whose one-time steps and `.env` keys it assumes. Every Shopify fact below was read on **2026-11-30** from Shopify's official pages (listed at the end); the [B1.1 fact sheet](../../../specs/021-growth-backlog/fact-sheet-021-b1-1-shopify.md) holds the earlier reading of 2026-11-29.

This check is **owner-operated and read-only**:
- Use a **development store only**, never a real store.
- Use **no real payment**: a development store refuses real transactions, and its test orders post nothing in Connect.
- Connect writes nothing to the store. It installs through Shopify's own approval screen and then only reads orders.
- Any spending is the owner's decision at the step that asks for it.

Your `tracking_sys` is at `0035_shopify_commerce`, so it already holds the Shopify tables; this check needs no database upgrade.

## What you need

- A Shopify Partner account, with multi-factor authentication turned on.
- The Connect workstation set up as in the [local live guide](../local-live.md): the token keyrings, the callback relay on `https://localhost`, and `TRACKING_CONNECTOR_REDIRECT_URI=https://localhost/connectors/oauth/callback`.
- The public address of the workstation's internet connection. Your router's status page shows it as its public or WAN address.

## 1. Partner account and organization

1. Sign up at <https://app.shopify.com/services/partners/signup>.
2. Turn on multi-factor authentication. Shopify now requires it on every Partner account and recommends passkeys.
3. Recommended: in the Dev Dashboard (<https://dev.shopify.com/dashboard/>), open **Organization settings > Organization > Emergency contact information**. Enter an emergency developer email and phone, then **Save**. Shopify sends its warnings about the app there.

The app must belong to this Partner organization. Only an app of a Partner organization shows the **Distribution** card. An app created from a store's own admin (**Settings > Apps > Develop apps**) belongs to that store's organization and can never be distributed publicly.

## 2. Development store

1. In the Dev Dashboard, select **Stores**, then **Create store**, and choose **Dev** as the store type.
2. Enter a name. It becomes the store's `<name>.myshopify.com` address and cannot be changed later. Use a test name, not your brand's.
3. Choose a plan (Basic is enough), select **Create store**, then log in to the store.
4. Turn on test payments in the store admin:
   1. Open **Settings > Payments**.
   2. If a credit card provider is active, deactivate it. For Shopify Payments: **Manage > Manage payment methods > Switch to a third-party provider**.
   3. Open **See all other providers** (or **Choose a provider**), search for `Bogus` and select **Test payment gateway**. It is listed only once you search for it.
   4. Select **Activate**, then **Save**.
   - While the Test payment gateway is active, every order is a test order.
   - At checkout, card number `1` is approved, `2` is declined and `3` is a gateway failure. Any three-digit security code and any future expiry date work.
   - An order must be worth more than the equivalent of USD 1.
5. Optional, for the cash on delivery check: under **Settings > Payments > Manual payment methods**, add **Cash on Delivery (COD)**.

A development store is always password protected, has no real transactions, store credit or gift cards, and cannot become a production store. Shopify allows 250 per organization.

## 3. The app in the Dev Dashboard

1. Select **Apps**, then **Create app**, then **Start from Dev Dashboard**. Name it as you want the one public Connect app to be named (SH-2), then select **Create**.
2. Open **Versions > Create a version** and fill in:
   - **URLs**: clear **Embed app in Shopify admin**, because Connect is a standalone application. As the App URL of a non-embedded app, Shopify's documentation offers `https://shopify.dev/apps/default-app-home`.
   - **Redirect URLs**: `https://localhost/connectors/oauth/callback`, exactly, without a trailing slash. Shopify requires an exact match. Its pages do not say whether a `localhost` address is accepted for app OAuth. **If the form refuses it, stop and tell Claude**: a tunnel or a public address (020) would be a separate decision.
   - **Scopes**: `read_orders` only. Do not add `read_all_orders`: an app of a Partner organization needs Shopify's approval before it may declare that scope. Without it, Connect reads the last 60 days and says so (D-118 A2). Keep `TRACKING_SHOPIFY_ALL_ORDERS_APPROVED=false`.
   - **Webhooks API version**: `2026-10`, the version the adapter uses.
3. Select **Release**, optionally name the version, and confirm with **Release**. Stores can take several minutes to move to a new version.

### Webhooks: not for the workstation check

Shopify delivers notifications only to an address it can reach over HTTPS with a valid certificate, and Shopify notes that `localhost` cannot receive webhooks. Shopify also documents app-specific subscriptions only through the app's configuration file, released with `shopify app deploy`. That is the Shopify CLI, a new tool that is not installed here and needs its own decision.

So the workstation check runs **without notifications**. Connect reads a store at connect and then every 6 hours, which is the reconciliation read B1.1 always performs. A new test order therefore shows up after the next scheduled read, or after **Sync** on the store card.

For the later public setup (020), the configuration B1.1 expects has this shape. Each topic's identifier-only `include_fields` list is confirmed when the CLI and the public address are decided.

```toml
[webhooks]
api_version = "2026-10"

[[webhooks.subscriptions]]
topics = ["orders/create", "orders/updated", "order_transactions/create", "refunds/create"]
uri = "https://<API host>/connectors/webhooks/shopify"
include_fields = ["id", "updated_at"]  # identifiers only; never customer fields

[[webhooks.subscriptions]]
topics = ["app/uninstalled"]
compliance_topics = ["customers/data_request", "customers/redact", "shop/redact"]
uri = "https://<API host>/connectors/webhooks/shopify"
```

If the Dev Dashboard refuses to release a version, or to install the app, without webhook or compliance addresses, stop and tell Claude.

## 4. IP allowlist for the workstation

Shopify checks the source address of every Admin API request made with the app's tokens. Since 2026-11-20, a public app without an allowlist is blocked from new installs, and Shopify states no exception for development stores. So set the allowlist **before the first install**:

1. Open the app's **Settings**, then **Manage** next to **IP allowlist**.
2. Under **IP addresses or CIDR ranges**, enter the workstation's public IPv4 address, one per line.
   - If the workstation reaches the internet over IPv6, add its IPv6 address or its `/64` range too.
   - Only public addresses are accepted. Ranges may be at most `/16` for IPv4 and `/32` for IPv6, and each range must start at its network address. Up to 250 entries are allowed.
3. Turn on **Enforce IP allowlist** and select **Save**.
4. After the first connection works, **Run test** under **Test against recent traffic** confirms that your requests are covered. Results can take a few minutes to include recent requests.

A home connection's public address can change. If the store's reads start failing after a while (Shopify answers `403` to an address outside the list), update the entry.

## 5. Distribution (SH-2): read this before the irreversible step

> **Warning: this choice cannot be undone.** Shopify: "You can't change the method after you select it."
> - SH-2 chose **public distribution** for one Connect app: one client ID and secret for every store, and Shopify's review before any real merchant can install it. The other choice, custom distribution, allows one store, or one Plus organization, per app.
> - Before you select it, check that the app is the one you want as the public Connect app (its name and organization), that its redirect URL is saved (Shopify requires one before public distribution) and that the IP allowlist of step 4 is enforced.
> - Shopify documents a one-time App Store registration fee for public distribution: USD 19 per Partner account (**Organization settings > Organization > App Store registration**). It does not say whether the registration is needed to select the method or only to list the app. If the Dashboard asks you to pay before you can select public distribution, that is spending: it is your decision at that point (D-120). Stop and tell Claude if you would rather not pay now.

1. Open the app's home in the Dev Dashboard.
2. On the **Distribution** card, select **Select distribution method**, choose **Public distribution** and confirm. The card then offers **Manage Shopify App Store listing**. You do not need a listing for this check.

## 6. Protected customer data, Level 1

Order data is protected customer data under Shopify's definition. Connect needs Level 1 only, which excludes name, address, phone and email. A distribution method must be selected first, even for development stores.

1. Open the app's **Settings > Access requests**, find **Protected customer data** and select **Manage**.
2. Select **Customer data**, enter your reasons and select **Apply reasons**. For example: "Connect reads order transactions to record an agency client's payments and refunds for revenue reporting and attribution; it stores no customer fields."
3. Leave the protected fields (name, email, phone, address) unselected. They are Level 2, and Connect never requests them.
4. Complete **Data protection details** and select **Save**.

Do **not** submit the request for review. Shopify needs no review for an app installed only on development stores.

## 7. Credentials and `.env`

1. Open the app's **Settings > Credentials** and copy the **client ID** and the **client secret**.
2. Put them in the ignored `.env` yourself. Never paste them into a conversation.

| Key | Value |
|---|---|
| `TRACKING_CONNECTOR_SHOPIFY_ENABLED` | `true` |
| `TRACKING_SHOPIFY_CLIENT_ID` | The client ID |
| `TRACKING_SHOPIFY_CLIENT_SECRET` | The client secret, which also verifies callbacks and notifications |
| `TRACKING_SHOPIFY_ALL_ORDERS_APPROVED` | `false` (A2) |

The redirect URI, the token keyrings and the relay are the ones of the local live guide.

Then run `python -m app.local_live --check`. Its **Providers** line must list `shopify`, and nothing starts. The Shopify provider rules were verified on 2026-11-29 and stay current until their review on 2027-09-30.

If a secret was ever pasted anywhere, rotate it:
1. Under **Credentials**, select **Rotate** next to the client secret, then **Generate new secret**. The old secret stays active until you revoke it.
2. Put the new value in `.env` and reconnect the store.
3. Then revoke the old secret.

## 8. Connect the development store

1. Start Connect with `python -m app.local_live`.
2. Open a client's **Connections**, then **Connect account**, and choose **Shopify**.
3. Enter the store address. The field takes any of these (D-124):
   - `<name>.myshopify.com`, shown in the store admin under **Settings > Domains**;
   - the full address, for example `https://<name>.myshopify.com/`;
   - the admin address `admin.shopify.com/store/<name>`, whose `<name>` is the store's myshopify name.

   A custom domain is refused and never looked up.
4. Select **Continue to the provider**. Shopify shows the store's approval screen for the app. Approve the install.
5. The browser returns through the relay, and Connect says **The account is connected**. The store card shows the store's name and says that history is limited to 60 days (A2).

## 9. What to check (read only)

Place a few orders in the development store's checkout with the Test payment gateway. Then wait for the next read, or use **Sync** on the store card, and look at the store card's **Payments** panel and at **Revenue**.

| Check | Expected in Connect | Report to Claude |
|---|---|---|
| Test orders (Test payment gateway) | Counted under **Test payments**; nothing reaches verified revenue | The gateway name the panel shows |
| A refund of a test order (order page, **Refund**) | Listed with its order; a refund whose parent cannot be resolved stays visibly unresolved | Whether Shopify names the capture or the authorization as the refund's parent |
| A cash on delivery order (optional) | The manual method appears with "Manual method, such as cash on delivery" and posts as declared revenue only after you choose who records it (SH-5, Q-015) | The gateway value Shopify gives it |
| Manual capture (optional: **Settings > Payments > Payment capture method > Manually**), then a partial capture | Each capture is one sale | Whether partial captures arrive as separate transactions |
| Presentment and shop currency | Amounts in the store's currency | Whether any transaction shows another currency |

A development store cannot sell gift cards, so the `gift_card` gateway value stays unconfirmed. Choosing who records a method (GP-04) and the overlap confirmation (A1) are Connect-side choices and write nothing to Shopify.

## 10. Removing everything

1. In Connect, **Disconnect** the store first. The confirmation says that Connect erases the store's sales and refunds and recalculates attribution (A4).
   - Without notifications, Connect does not learn of an uninstall made in Shopify.
   - Its token refresh would simply start failing.
2. In the store admin, open **Settings > Apps**, select **…** next to the app, then **Uninstall**. Shopify sends `shop/redact` 48 hours later, which cannot reach the workstation.
3. Development stores and the app can stay for later checks. Turn **Enforce IP allowlist** off only if you will not test again soon.

## Sources (read on 2026-11-30)

- Partner program: <https://help.shopify.com/en/partners/partner-program/getting-started>
- Multi-factor authentication requirement: <https://shopify.dev/changelog/blog/app-security-updates-ip-allowlist-due-tomorrow>
- Dev Dashboard: <https://shopify.dev/docs/apps/build/dev-dashboard>, <https://shopify.dev/docs/apps/build/dev-dashboard/migrate-from-partners>, <https://shopify.dev/docs/apps/build/dev-dashboard/create-apps-using-dev-dashboard>
- Development stores: <https://shopify.dev/docs/apps/build/stores/development-stores>; test payments: <https://help.shopify.com/en/manual/checkout-settings/test-orders/payments-test-mode>
- Versions and release: <https://shopify.dev/docs/apps/launch/deployment/deploy-app-versions>; app configuration: <https://shopify.dev/docs/apps/build/cli-for-apps/app-configuration>; networking and `localhost`: <https://shopify.dev/docs/apps/build/cli-for-apps/networking-options>
- Authorization code grant and expiring offline tokens: <https://shopify.dev/docs/apps/build/authentication-authorization/access-tokens/authorization-code-grant>, <https://shopify.dev/docs/apps/build/authentication-authorization/access-tokens>
- Scopes and `read_all_orders`: <https://shopify.dev/docs/api/usage/access-scopes>
- Distribution and the registration fee: <https://shopify.dev/docs/apps/launch/distribution>, <https://shopify.dev/docs/apps/launch/distribution/select-distribution-method>, <https://shopify.dev/docs/apps/launch/distribution/revenue-share>
- Webhooks: <https://shopify.dev/docs/apps/build/webhooks/subscribe>, <https://shopify.dev/docs/apps/build/webhooks/delivery-structure>, <https://shopify.dev/docs/apps/build/webhooks/verify-deliveries>, <https://shopify.dev/docs/apps/build/compliance/privacy-law-compliance>
- IP allowlist: <https://shopify.dev/docs/apps/build/dev-dashboard/ip-allowlist>, <https://shopify.dev/changelog/posts/ip-allowlists-are-now-required-for-public-apps>
- Protected customer data: <https://shopify.dev/docs/apps/launch/protected-customer-data>
- Credentials and rotation: <https://shopify.dev/docs/apps/build/authentication-authorization/manage-credentials>
- Uninstalling: <https://help.shopify.com/en/manual/apps/uninstalling-apps>; the myshopify address and the admin URL: <https://help.shopify.com/en/manual/intro-to-shopify/initial-setup/setup-business-settings>
