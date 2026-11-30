# Spec 021 Wave A: live-test checklist

The owner tests the whole of Wave A in one session after its pull requests merge (D-120 (4)): owner-operated, read-only checks with the owner's own accounts on this workstation. No customer data, no real payments (payment providers in test or sandbox mode only), no spending and no write to a provider unless the owner approves that specific check. Before the session, the owner backs up and upgrades the native `tracking_sys` to the merged migration head with the steps of the [local live guide](../../docs/engineering/local-live.md) (`app.native_backup`, then `alembic upgrade head`), then runs `python -m app.local_live --check`.

Each unit adds its entry when its pull request opens. An entry lists what to create, the `.env` keys, the steps, the expected result and how to remove access.

## A2: installation checks and source continuity

- **Needs:** a website the owner controls, already registered as a browser source of a client with the tracker files at `/assets/tracker-0.7.0/` (tracker 0.7.0). No account, app or `.env` key.
- **Steps:**
  1. Under Collect, Website tracking, open the source's Install code.
  2. Compare the site's address with the registered sites; try once with a page path to see the refusal.
  3. Start a check, copy the command and run it in the browser console of a page on the chosen site.
  4. Copy the support summary.
- **Expected:** the check reads "Received by Connect" within a few seconds, the console answers `received`, and the summary holds only steps, states and reason codes (no address, key or capability). Running the command again answers `used`.
- **Remove:** nothing to remove; ended probes are deleted by the lifecycle job.
- **Not yet:** the Calendly booking association (`continuity: { calendly: true }`) is tested with unit A4.1.

## A3.1: Tally forms

- **Needs:** a free Tally account with a test form that has a hidden field `ts_subject`; a public HTTPS address (the owner's own tunnel) that forwards to the local API, because Tally calls Connect from the internet. `.env`: `TRACKING_INTEGRATIONS_TALLY_ENABLED=true`.
- **Steps:** follow [the Tally live-check guide](../../docs/engineering/live-checks/tally.md): add the form under Integrations, Forms; add the webhook in Tally with the same signing secret; submit once without a token and once with a synthetic test subject's token.
- **Expected:** Tally's webhook log shows 200 twice; only the second submission becomes a lead; a wrong secret answers 401; no answer is stored.
- **Remove:** delete the webhook in Tally and turn the source off.
