# Owner live check: WooCommerce (021-B1.2)

Status: written on 2026-12-08 under D-141 for the WooCommerce adapter of unit B1.2 (D-127 WB-1, WB-2, WB-10; D-141 (3)). It extends the [local live guide](../local-live.md), whose one-time steps and `.env` keys it assumes. The WooCommerce facts come from the [B1.2 fact sheet](../../../specs/021-growth-backlog/fact-sheet-021-b1-2-woocommerce.md), read on 2026-12-06 and again on 2026-12-08.

**This check cannot run on the workstation yet.** It waits for an owner decision, described in [section 1](#1-what-this-check-needs-and-the-decision-it-waits-for). The remaining sections are ready for when that decision is made.

This check is **owner-operated and read-only**:
- Use **your own test site only**, never a customer's or a real store.
- Use **synthetic orders only**. WooCommerce has no test mode, so every order you create on the test site is treated as real by WooCommerce; never take a real payment.
- Connect writes nothing to the store. WooCommerce asks you to approve a **read** key, and Connect then only reads orders and refunds.
- Any spending (hosting, a domain, a tunnel account) is your decision at the step that asks for it (D-120).

Run this check only after the B1.2 pull request is merged on `main` and `tracking_sys` is upgraded to `0049_woocommerce_commerce` (step 4 of the local live guide).

## 1. What this check needs, and the decision it waits for

WooCommerce has no app, partner account or client secret. Instead, the store and Connect contact each other directly:

| Direction | What happens | Requirement |
|---|---|---|
| Connect to the store | Connect reads the orders and refunds | The store has a **public HTTPS address** on port 443. Connect refuses `http`, other ports, and any address that resolves to a loopback, private or reserved range (WB-2) |
| The store to Connect | After you approve, the store's server posts the read key to `<origin>/connectors/woocommerce/keys`, where `<origin>` is the origin of `TRACKING_CONNECTOR_REDIRECT_URI` | WooCommerce requires that address to be HTTPS ("The callback_url needs to be over SSL"). WordPress sends it as a "safe" request, which refuses loopback and private addresses and every port but 80, 443 and 8080 |
| Your browser to Connect | The browser returns to `TRACKING_CONNECTOR_REDIRECT_URI` with `success` and `user_id`, and Connect checks the browser binding | The browser must reach the API at `http://127.0.0.1:8000`, where its session and binding cookies are, as the relay arranges today |
| The store to Connect (optional) | Order webhooks go to `<origin>/connectors/webhooks/woocommerce/<connection ID>` | The same public HTTPS requirement as the key |

On the workstation today:
- `TRACKING_CONNECTOR_REDIRECT_URI` is `https://localhost/connectors/oauth/callback`, which a store on the internet cannot reach.
- The [relay](../local-live.md#the-relay) answers only `/connectors/oauth/callback`, and every other path with 404. A store's key post to `/connectors/woocommerce/keys` therefore fails, and WooCommerce deletes the key and shows an error.

So the check needs one of these. Both are separate owner decisions; nothing is installed or changed until you choose.

- **Option A (recommended): wait for public hosting (020).** Connect then has its own public HTTPS address, and the store's key, return and webhooks all reach it without a tunnel or a relay change. The synthetic checks of B1.2 cover the flow until then.
- **Option B: a check on the workstation before 020.** It needs two things:
  1. A public HTTPS tunnel to the workstation, so that the store can reach Connect. This is a new tool (for example a tunnel client), possibly with an account; choosing one is a decision about a new tool and its terms.
  2. A small follow-up change to `app.callback_relay`: behind the tunnel, it would pass `POST /connectors/woocommerce/keys` and the webhook path through to the API, while it keeps sending the browser's return to `http://127.0.0.1:8000`. It is not part of B1.2 and needs its own pull request.

  `TRACKING_CONNECTOR_REDIRECT_URI` would then name the tunnel's address during the check. Instagram and YouTube must not be connected or reconnected while it does, because their registered redirect addresses would no longer match; set it back afterwards.

**The test site.** Either option needs a WordPress site with WooCommerce at a public HTTPS address that you own and that holds no customer data: a hosting plan you already have, or a local WordPress (for example LocalWP) published through the same tunnel. A local site that is not published is refused by WB-2. Never use a customer's site.

## 2. The test site

1. Install WordPress and the WooCommerce plugin, and finish WooCommerce's setup with a test store name. Do not connect a real payment provider.
2. Open **Settings > Permalinks** and choose any setting other than **Plain**. The REST API needs pretty permalinks.
3. Open **WooCommerce > Settings > Payments** and enable only the offline methods:
   - **Cash on delivery** (`cod`);
   - **Direct bank transfer** (`bacs`), optional;
   - **Check payments** (`cheque`), optional.
4. Open **WooCommerce > Settings > General** and set the currency, for example Egyptian pound (EGP).
5. Check that the site answers over HTTPS with a valid certificate: open `https://<your site>/wp-json/wc/v3/` in a browser. A JSON answer that asks for authentication (`401`) is expected.

Keep the WordPress administrator that approves Connect's key as a dedicated test administrator. The key belongs to that user, and it stops working if the user is deleted.

## 3. `.env`

| Key | Value |
|---|---|
| `TRACKING_CONNECTOR_WOOCOMMERCE_ENABLED` | `true` |
| `TRACKING_CONNECTOR_REDIRECT_URI` | Under option B only, the tunnel's callback address during the check (section 1). Otherwise unchanged |

There is no client ID or secret: the store gives Connect a key when you approve. The token keyrings of the local live guide seal it.

Then run `python -m app.local_live --check`. Its **Providers** line must list `woocommerce`, and nothing starts. The WooCommerce provider rules (`woocommerce.rest_api`, `woocommerce.webhooks`) stay current until their review on 2027-06-06.

## 4. Connect the test store

1. Start Connect with `python -m app.local_live`.
2. Open a client's **Connections**, then **Connect account**, and choose **WooCommerce**.
3. Enter the store's address, starting with `https://`: the WordPress site address, with its folder if WordPress is installed in one (for example `https://shop.example.com` or `https://example.com/shop`). The field takes capitals, the default port `:443` and a final slash; it refuses `http`, other ports, a query, a user name and an IP address.
4. Select **Continue to the provider**. WordPress asks you to log in, then shows WooCommerce's approval page for **Connect** with **Read** access (viewing coupons, customers, orders and sales reports, and products: WooCommerce has no narrower scope, and Connect reads only orders and refunds). Select **Approve**.
5. The store posts the key to Connect, and the browser returns. Connect says **The account is connected**, and the card names the store by its address (Connect does not read the site's title).
6. In WordPress, **WooCommerce > Settings > Advanced > REST API** now lists a key named for Connect with **Read** permission.

If WooCommerce shows an error instead of returning to Connect, the key post did not reach Connect or was refused (section 1). WooCommerce has then already deleted the key; nothing needs revoking.

## 5. What to check (read only)

Create the orders in the WordPress admin under **WooCommerce > Orders > Add order**, with synthetic names, or through the shop's checkout with an offline method. Then use **Sync** on the store card, or wait for the hourly read, and look at the store card's **Payments** panel and at **Revenue**. Choose who records each payment method first (GP-04); the store records them unless another connected source does.

| Check | Expected in Connect | Report to Claude |
|---|---|---|
| A cash-on-delivery order in **Processing** | Kept as **Pending**; nothing counts (D-141 (3)) | Whether WooCommerce shows a **Date paid** on it |
| The same order set to **Completed** | Counted once as a sale, under **Counted sales**; the `cod` line says when it counts | Whether **Date paid** appeared at completion |
| A cash-on-delivery order set to **Cancelled** before completion | Nothing counts, now or later | The status shown |
| A **Direct bank transfer** order set to **Processing** (WooCommerce gives it a payment date then) | Counted as **Declared sales**, named as a manual method | The payment method name shown on the card |
| A refund of a completed order (order page, **Refund**, then the manual refund button) | Counted under **Counted refunds and voids** against its sale | The refund's amount as Connect shows it |
| That refund deleted from the order page | The refund stays counted, and the card says how many orders or refunds were deleted in the store | Whether the count changed |
| An order moved to the trash | As above; its sale stays counted | Whether the count changed |
| An order in another currency (optional) | Kept in its own currency, never added to EGP | The currency shown |

Then report the WooCommerce and WordPress versions (**WooCommerce > Status**) and the order data storage (**WooCommerce > Settings > Advanced > Features**: High-performance order storage or WordPress posts storage), so that the controller facts of the fact sheet are confirmed against a real store.

### The optional order webhook

Only if the store can reach Connect (section 1):
1. On the store card, select **Set up the webhook**. Copy the **Secret** and the **Delivery URL**; the secret is shown only once.
2. In WordPress, open **WooCommerce > Settings > Advanced > Webhooks** and add one webhook for each topic the dialog lists (**Order created**, **Order updated**, **Order deleted**, **Order restored**): set **Status** to **Active**, choose the topic, paste the delivery URL and the secret, keep the API version the form offers, and **Save**.
3. Change an order. Its change should appear without **Sync**, within a few minutes.
4. On the store card, **Turn off the webhook**, then delete the four webhooks in WordPress. WooCommerce disables a webhook by itself after five failed deliveries in a row.

## 6. Removing everything

1. In Connect, **Disconnect** the store first. The confirmation says that Connect erases the store's sales and refunds and recalculates attribution (D-118 A4), and that the store keeps the read key.
2. In WordPress, open **WooCommerce > Settings > Advanced > REST API**, find Connect's key and select **Revoke**. Connect cannot delete it itself.
3. Delete Connect's webhooks under **WooCommerce > Settings > Advanced > Webhooks**, if you added them.
4. Under option B, set `TRACKING_CONNECTOR_REDIRECT_URI` back to `https://localhost/connectors/oauth/callback` and stop the tunnel.

## Sources

The WooCommerce facts and their sources (read on 2026-12-06 and 2026-12-08) are in sections 1 to 4 of the [fact sheet](../../../specs/021-growth-backlog/fact-sheet-021-b1-2-woocommerce.md):
- REST API authentication and the key callback: <https://developer.woocommerce.com/docs/apis/rest-api/authentication/>
- REST API reference: <https://woocommerce.github.io/woocommerce-rest-api-docs/>
- Webhooks: <https://developer.woocommerce.com/docs/best-practices/urls-and-routing/webhooks/>
- WordPress safe requests: `wp-includes/http.php` on <https://github.com/WordPress/wordpress-develop>
