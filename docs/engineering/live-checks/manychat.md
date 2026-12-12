# Live check: ManyChat referrals (unit 021-A5)

Owner-operated and read-only (D-120 (4)): the owner's own ManyChat account and a test flow on this workstation, no customer data and no message to anyone but the owner's own test contact. ManyChat sends to Connect; Connect never calls ManyChat.

## Before the check: three open points

1. **The provider rule.** The `manychat.external_request` rule is `stale` on main because ManyChat's help pages could not be read ([fact sheet](../../../specs/021-growth-backlog/fact-sheet-021-a5-manychat.md), section 2). The check needs a reviewed change that marks the rule current after the owner reads, in a real browser, the [External request](https://help.manychat.com/hc/en-us/articles/14281285374364-Dev-Tools-External-request) article and the article that lists the system fields, and confirms the facts of section 2. Without it the source cannot be created, whatever `.env` says.
2. **The header.** The contract puts the key in the header `X-Connect-Key`. If the External Request cannot carry a custom header, the contract changes, and that goes back to the owner before anything live runs.
3. **Spending.** External Request is reported to be part of ManyChat's paid plans. A paid plan or a trial that asks for a card is spending, which the owner decides separately (D-120 (3)).

## `.env` (ignored file, main checkout)

```
TRACKING_INTEGRATIONS_MANYCHAT_ENABLED=true
```

The key is issued by Connect, shown once and sealed; nothing about ManyChat goes in `.env`. The native `tracking_sys` must be at `0051_manychat_referrals` or later, upgraded by the owner only after the merge and a verified backup.

## Public address

ManyChat calls Connect from the internet, so the local API needs a public HTTPS address that forwards to it (the owner's own tunnel), as for Tally and ClickFunnels. Production callbacks wait for 020.

## Steps

1. In Connect (`python -m app.local_live`): a client, Collect, Integrations, ManyChat, Add a ManyChat source. Copy the key, the address and the body template from the dialog; the key is not shown again.
2. In a test flow of the owner's ManyChat account, add an External Request action: method POST, the tunnel's origin plus the source's path as the address, the header `X-Connect-Key` with the key, and a JSON body with `event_key` built from a value that changes for each run of the flow and the optional labels `flow`, `campaign`, `content` and `ad_id`.
3. Trigger the flow once from the owner's own test contact.
4. Use the action's test button, or trigger the same run again, to send the same `event_key` a second time.
5. Optional, only once the fact sheet confirms how a flow receives a value from a link: on the client's tracked test page (tracker 0.10.0 or later), agree to attribution as a test visitor, run `await tracker.continuityReference("manychat")`, bring the reference into the flow through that confirmed route, and send it as `ts_ref` within 60 minutes.

## Expected result

- The flow's request receives 200 `{"status": "received"}` well within ManyChat's 10-second timeout.
- The first request adds one referral to the ManyChat tab's summary; the repeat with the same `event_key` adds nothing (`duplicate`).
- A request with a wrong key answers 401; turning the source off makes every request answer 401.
- With step 5, the referral becomes one lead of the client and the delivery counts show it counted; without a reference it is counted with `reference_missing` and no lead.
- No subscriber ID, name, phone number, message or contact field is stored in Connect.
- Record in the evidence: whether the header was accepted, which per-run variable built `event_key`, which system fields could fill `ad_id` and the labels, and whether ManyChat retried after a slow or failed answer.

## Removing access

Remove the External Request action from the flow, then turn the source off in Connect. Referrals are deleted 395 days after receipt; leads follow the 004 event retention and erasure.

## Limits

- Never put a visitor's tracking token, a name, an email address or a phone number in the body; only the one-time reference goes in `ts_ref`.
- Connect never sends anything to ManyChat and never reads its API, subscribers or contacts in A5.
