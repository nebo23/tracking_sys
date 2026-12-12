# Owner live check: Zid (021-B2.2)

Status: written on 2026-12-12 under D-145 for the Zid adapter of unit B2.2 (D-127 WB-4, WB-9, WB-10). It extends the [local live guide](../local-live.md), whose one-time steps and `.env` keys it assumes. The Zid facts come from the [B2.2 fact sheet](../../../specs/021-growth-backlog/fact-sheet-021-b2-2-zid.md), read on 2026-12-09 and partly again on 2026-12-12 from Zid's developer documentation (listed at the end). No Zid account, app, store or live call was used to write it.

This check is **owner-operated and read-only**:
- Use **your app's own development store only**, never a customer's or a live store.
- Use **no real payment**.
- Connect writes nothing to the store. It reads the store's information and its orders, and nothing else.
- **Nothing is counted.** Posting is gated (ZD-2): every order is recorded as unconfirmed and nothing reaches revenue. This check does not open the gate. The gate opens only through one reviewed pull request, after the owner approves a mapping from the experiment of section 6.
- Whether a development store costs anything is not stated in the pages read. Any spending is your decision at the step that asks for it (D-120).

Run this check only after the B2.2 pull request is merged on `main` and `tracking_sys` is upgraded to `0052_zid_commerce` (step 4 of the local live guide).

## 1. What you need

- A Zid partner account at partner.zid.sa.
- The Connect workstation set up as in the [local live guide](../local-live.md): the token keyrings, the callback relay on `https://localhost`, and `TRACKING_CONNECTOR_REDIRECT_URI=https://localhost/connectors/oauth/callback`.
- Zid reaches Connect only through your browser in this check. Connect registers no webhook (ZD-3); it reads the store every hour instead.

## 2. The app and its development store

1. In the Partner Dashboard, create an app for your own use.
2. In its scopes, choose only the two that Connect needs, both read-only: **Orders Read** (`orders.read`) and **Read the store's core details** (`third_store_details_read`). Zid asks for a reason for each scope. A text you can use:
   - Orders Read: "Records each order's ID, payment status, payment method, currency and dates, to compare marketing results with the store's orders. Customer details are not stored."
   - Store details: "Reads the store's ID, name and time zone, to bind the store to its workspace and read the orders' dates correctly."
3. Add the allowed redirection URL `https://localhost/connectors/oauth/callback`, exactly. Whether Zid accepts a `localhost` address is not stated. If it refuses it, stop and tell Claude: the check then waits for a public address (020) or another owner decision.
4. Open the app, its **App details** tab, then **Development store**, and note the store.
5. Copy the app's **client ID** and **client secret** from its General settings.

## 3. `.env`

Put the values in the ignored `.env` yourself. Never paste them into a conversation.

| Key | Value |
|---|---|
| `TRACKING_CONNECTOR_ZID_ENABLED` | `true` |
| `TRACKING_ZID_CLIENT_ID` | The client ID (at most 128 characters) |
| `TRACKING_ZID_CLIENT_SECRET` | The client secret (8 to 256 printable characters) |

**Never add `zid` to `TRACKING_CONNECTOR_CUSTOMER_ACCESS`.** This unit connects your own development store only, and Connect refuses to start with that setting ("connects the owner's own accounts only").

Then run `python -m app.local_live --check`. Its **Providers** line must list `zid`, and nothing starts. The Zid provider rule was read on 2026-12-12 and stays current until its review on 2027-06-09.

## 4. Connect the development store

1. Start Connect with `python -m app.local_live`.
2. Open a client's **Connections**, then **Connect account**, and choose **Zid**. It is marked **Test accounts only** and asks for no address.
3. Select **Continue to the provider**. Zid shows the authorization of your app. Approve it for the development store.
4. The browser returns through the relay, and Connect says **The account is connected**. The store card shows the store's name.

If something else happens:
- **scopes_missing** in Connect: one of the two scopes is not set on the app, or Zid is still reviewing its permissions.
- The browser stays on the **Zid dashboard** with an `error_code` such as `EC3`: Zid refused the installation and does not return to Connect. `EC3` also covers an unpublished app on a store that has no private grant for it. Report the code.
- Zid only lets the installation start from its own **Activate** button, so that **Continue to the provider** never reaches an approval page: stop and report it. Connect has no page for an installation that starts in Zid; building one is a separate decision (ZD-1).
- **account_already_connected**: the store is already connected to another client in Connect.

## 5. What to check (read only)

Place a few orders in the development store. Then wait for the next read, or use **Sync** on the store card, and look at the card's **Payments** panel.

| Check | Expected in Connect | Report to Claude |
|---|---|---|
| The store card's Payments panel | "This store's orders are not counted yet", the store's ID, and the store type **Not stated**, because Zid states none | Whether the ID is the development store's |
| The orders you placed | Counted under **Orders recorded while counting is on hold**; nothing in revenue | The number shown against the number of orders you placed |
| An order whose payment method Connect does not know | Counted under **Not supported yet** | The payment method's name in Zid |
| An order whose payment status you change in Zid | The same number of orders after the next read | Whether the next read saw the change (this says whether the status change moves `updated_at`) |
| **Disconnect**, then connect the same store again | Connected again, with the same store ID | Anything Zid asked the second time |

Also report, without any token or secret:
- whether the connect succeeded at the first try, which confirms the form that Connect sends to the token endpoint;
- whether a read ever failed with **unsupported_filter** on the store card, which would mean that Zid's date filter honours only the day, or that its dates are in a zone other than UTC and the store's own;
- whether a read failed with **invalid_answer** or **store_mismatch**.

## 6. The experiment that can open the gate (ZD-2)

This part is separate, and it is prepared and reviewed with Claude before it runs. It places orders in the development store: one paid online in test mode, one cash on delivery moved to paid, one in a second currency if the store offers one, a full refund and a partial refund. It then reads them back with read-only calls and records, with synthetic values only, the seven facts Zid's pages do not state:
1. the time zone of the order dates;
2. which amount is the sale, and in which currency;
3. whether a payment status change moves `updated_at`;
4. the amount, date and key of a refund, full and partial;
5. how collected cash of `zid_cod` is recorded;
6. how cash on pickup and the POS methods should count;
7. how a development store differs from a live one.

Until the owner approves the mapping that these answers give, every Zid order stays **unconfirmed** and nothing posts.

## 7. Removing everything

1. In Connect, **Disconnect** the store first. The confirmation says that Connect erases the store's orders and that Connect's app stays installed until you remove it in Zid.
2. Uninstall the app from the development store in Zid. Zid then ends the app's tokens.
3. Set `TRACKING_CONNECTOR_ZID_ENABLED=false` in `.env` if you will not test again soon.

## Sources (read on 2026-12-09; those marked * also on 2026-12-12)

The fact sheet's source list names each page and what it was used for: the authorization guide*, the OAuth requirements, the OAuth troubleshooting page*, the test-app guide, the list of orders*, the order details and the store information*, all under <https://docs.zid.sa/>.
