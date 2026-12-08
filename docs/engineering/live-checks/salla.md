# Owner live check: Salla (021-B2.1)

Status: written on 2026-12-08 under D-141 for the Salla adapter of unit B2.1 (D-127 WB-3, WB-9, WB-10; D-141 (4)). It extends the [local live guide](../local-live.md), whose one-time steps and `.env` keys it assumes. The Salla facts come from the [B2.1 fact sheet](../../../specs/021-growth-backlog/fact-sheet-021-b2-1-salla.md), read on 2026-12-06 and again on 2026-12-08 from Salla's developer documentation (listed at the end). No Salla account, app, store or live call was used to write it.

This check is **owner-operated and read-only**:
- Use **your own demo store only**, never a customer's or a live store. Salla's documentation advises a demo store "so no sensitive data is compromised".
- Use **no real payment**. Every order of a demo store is a test order in Connect.
- Connect writes nothing to the store. It asks for read access to orders and then only reads orders and the store's information.
- **Nothing is counted.** Posting is gated (SA-2): every order is recorded as test or unconfirmed and nothing reaches revenue. This check does not open the gate. The gate opens only through one reviewed pull request, after the owner approves a mapping from a separate demo-store experiment.
- Any spending (a paid Salla plan, a domain) is your decision at the step that asks for it (D-120).

Run this check only after the B2.1 pull request is merged on `main` and `tracking_sys` is upgraded to `0050_salla_commerce` (step 4 of the local live guide). B2.1 is stacked on B1.2, so `0049_woocommerce_commerce` comes first.

## 1. What you need

- A Salla Partners account.
- The Connect workstation set up as in the [local live guide](../local-live.md): the token keyrings, the callback relay on `https://localhost`, and `TRACKING_CONNECTOR_REDIRECT_URI=https://localhost/connectors/oauth/callback`.
- Salla reaches Connect only through your browser in this check. Its webhooks need a public HTTPS address (020), so they are not part of it; Connect reads the store every hour instead.

## 2. The app and the demo store

1. In the Salla Partners portal, create an app for your own use.
2. Choose **Custom Mode** for its authorization. Custom Mode returns the browser to Connect with a `code`, the granted `scope` and Connect's one-time `state`; Salla presents it for testing. Easy Mode, which every published app must use, is not used here (SA-1).
3. Set the app's callback (redirect) address to `https://localhost/connectors/oauth/callback`. Whether the portal accepts a `localhost` address is not stated in the documentation read. If it refuses it, stop and tell Claude: the check then waits for a public address (020) or another owner decision.
4. In the app's scopes ("App Scopes Setup"), give **Orders: read only** (`orders.read`). Connect refuses an app set up to write orders (`orders.read_write`) with `scopes_missing`. Connect does not need transactions or any other scope while posting is gated.
5. Create a **demo store** from the portal. The steps are on salla.dev, outside the documentation site, and were not read for this guide.
6. Copy the app's **client ID**, **client secret** and **webhook secret** from the portal. Connect requires all three, even though webhooks are not used in this check.

## 3. `.env`

Put the values in the ignored `.env` yourself. Never paste them into a conversation.

| Key | Value |
|---|---|
| `TRACKING_CONNECTOR_SALLA_ENABLED` | `true` |
| `TRACKING_SALLA_CLIENT_ID` | The client ID |
| `TRACKING_SALLA_CLIENT_SECRET` | The client secret (8 to 256 printable characters) |
| `TRACKING_SALLA_WEBHOOK_SECRET` | The webhook secret (8 to 256 printable characters) |

**Never add `salla` to `TRACKING_CONNECTOR_CUSTOMER_ACCESS`.** Custom Mode is for your own store only, and Connect refuses to start with that setting ("connects the owner's own accounts only").

Then run `python -m app.local_live --check`. Its **Providers** line must list `salla`, and nothing starts. The Salla provider rules were read on 2026-12-08 and stay current until their review on 2027-06-06.

## 4. Connect the demo store

1. Start Connect with `python -m app.local_live`.
2. Open a client's **Connections**, then **Connect account**, and choose **Salla**. It is marked **Test accounts only** and asks for no address.
3. Select **Continue to the provider**. Salla shows the authorization of your app for your store. Approve it.
4. The browser returns through the relay, and Connect says **The account is connected**. The store card shows the store's name.

If Connect answers instead:
- **scopes_missing**: the app's scopes lack `orders.read`, or Salla's answer did not list the granted scopes. Report which.
- **connection_cancelled**: the authorization was refused in Salla.
- **account_already_connected**: the store is already connected to another client in Connect.

## 5. What to check (read only)

Place a few orders in the demo store, with the methods the demo store offers. Then wait for the next read, or use **Sync** on the store card, and look at the store card's **Payments** panel.

| Check | Expected in Connect | Report to Claude |
|---|---|---|
| The store card's Payments panel | "This store's orders are not counted yet", the store's ID, and the store type **Demo store** with the note that its orders are test orders | The type shown. If it says **Not stated**, Salla's `/store/info` answer named no type |
| The demo orders | Counted under **Test payments** in **Kept without counting**; nothing in revenue | The number shown against the number of orders you placed |
| An order with a custom status or an installment method (optional) | Counted under **Not supported yet** | Nothing else |
| **Disconnect**, then connect the same store again | Connected again, with the same store ID | Whether the Partners portal then shows the app installed on the store once or twice |

Also report, without any token or secret:
- whether the connect succeeded at the first try, which confirms that Salla's token answer carries the granted `scope` and accepts the form fields Connect sends;
- whether a read ever failed with **pagination_expired** or **unsupported_order** on the store card, which would mean that Salla's list behaves differently from its documentation (a cached copy or another order);
- **the store's time zone**: the time zone that the demo store's settings in Salla's dashboard show, if they show one. Salla's dates are local times with a named zone. Saudi Arabia's clocks never change, but Egypt's go back one hour each autumn, and that hour's local times then happen twice. Connect reads such a time as both instants it can name (D-142), so a list sorted either by local time or by the true instant passes through that hour;
- **the list's sort**: Connect checks it at every read. Since D-142, **unsupported_order** means that an order listed below another is certainly newer than it, which no reading of a repeated hour explains. Report it with the date and time of the read.

The separate demo-store experiment that SA-2 needs (paid and cash-on-delivery orders, a bank transfer, a cancellation after payment and refunds, with their amounts) is not part of this check. Its read-back will also record the `timezone` that the order dates name, which confirms the zone. It needs reads that Connect does not make while the gate holds, and it is prepared and reviewed before the gate can open.

## 6. Removing everything

1. In Connect, **Disconnect** the store first. The confirmation says that Connect erases the store's orders and that Connect's app stays installed until you remove it in Salla.
2. Remove the app's access in Salla. The documentation describes revoking access "by disconnecting the App from the dashboard on Salla Partners".
3. Set `TRACKING_CONNECTOR_SALLA_ENABLED=false` in `.env` if you will not test again soon. The demo store and the app can stay for later checks.

A connection that is not read for a month loses its refresh token, because Salla's refresh tokens last one month and are single-use; reconnect the store if that happens.

## Sources (read on 2026-12-06 and again on 2026-12-08)

- Authorization (Custom Mode, Easy Mode, scopes, tokens, demo stores): <https://docs.salla.dev/authorization.md>
- Webhooks: <https://docs.salla.dev/webhooks.md>; order events: <https://docs.salla.dev/webhook-events/orders.md>; app events: <https://docs.salla.dev/doc-421413.md>
- Store information: <https://docs.salla.dev/merchants/store-info.md>
- List orders: <https://docs.salla.dev/api-5394146.md>; order details: <https://docs.salla.dev/api-5394147.md>; order statuses: <https://docs.salla.dev/api-5394150.md>
- Rate limiting: <https://docs.salla.dev/rate-limiting.md>
