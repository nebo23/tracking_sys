# Spec 021-A3.3: merge review of pull request 34

Date: 2026-12-01, Africa/Cairo. Authority: D-131, under which Claude reviews and merges every Spec 021 pull request as soon as the review confirms it; the two-hourly check of 2026-12-01 found the pull request open. Reviewed head: `23e3281`, [PR 34](https://github.com/nebo23/tracking_sys/pull/34), A3.3, ClickFunnels opt-in sources and trusted leads (D-122 WA-3), from `main` at `fb50e13`.

Status: no product defect. The live-check guide gives the setup steps in an order that works (section 2), and PR 34 merges with this record. The observations are in section 4.

## 1. Scope and method

A3.3 was read against GP-02, WA-3 and WA-12 (D-122), D-129 and its [fact sheet](fact-sheet-021-a3-3-clickfunnels.md). The files read:
- migration `0041_clickfunnels_forms` and the models;
- `verify_clickfunnels`, `_clickfunnels_submission` and `receive_clickfunnels`, with the shared `_form_lead` step;
- the source creation with its workspace and funnel binding;
- the callback route and its body limit;
- the reference destination `clickfunnels` and tracker 0.9.0;
- the `clickfunnels.webhooks` rule, the switch, the data policy and the export columns;
- the ClickFunnels card of the Forms tab in English and Arabic, and the [live-check guide](../../docs/engineering/live-checks/clickfunnels.md).

Checked that:
- only an Owner or Admin creates a source, with a workspace ID and an optional funnel ID of 1 to 19 digits; the funnel is refused for every other kind by the API, the service and a database check;
- the endpoint's secret has 16 to 256 printable characters and is sealed under the token keyring, with the 24-hour overlap on replacement;
- the callback verifies the hex HMAC-SHA256 of `timestamp.raw body` within the 600-second window before reading the body, tries every live secret in constant time, and answers 401 for a missing, malformed, stale or wrong signature and for a signed body that is not a JSON object;
- only the event type, the submission ID, the workspace, the funnel, the time and the hidden `ts_ref` are read; the contact and the other inputs are never stored;
- a repeated submission is a no-op keyed by the workspace and the submission ID, whatever its event ID;
- a submission of another workspace, or of another or no funnel when the source names one, is recorded as `form_mismatch`, creates no event and leaves the reference open;
- the reference is redeemed once, through the A3.0 path, while the source is live and attribution consent holds; the lead is a trusted `lead_signal` of the source, never revenue;
- the kind is off unless `TRACKING_INTEGRATIONS_CLICKFUNNELS_ENABLED` is set and the rule is current;
- the downgrade refuses stored ClickFunnels sources and references;
- no request leaves Connect for ClickFunnels.

Every value passed to a message in the changed screens was compared with the English and Arabic placeholders, braces matched so that values holding components are read: 131 messages, no mismatch.

## 2. Correction (documentation only)

ClickFunnels shows an endpoint's secret once, after the endpoint exists. The endpoint needs Connect's address, and that address exists only when the source is created. The path always contains the source's new key. The guide said to correct the endpoint's address in ClickFunnels "if the path differs", but it always differs. The guide's steps now:
1. create the endpoint with the tunnel's origin for now, and copy its secret;
2. add the source with that secret;
3. set the endpoint's address to the one Connect shows.

If ClickFunnels does not allow the address to change, a new endpoint is created and its secret replaces the old one in Connect. No code changed.

## 3. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test`, with synthetic secrets, on a second database in its own network namespace;
- the frontend and tracker packages from their lockfiles under Node 24.22.3.

Nothing contacted ClickFunnels, and no native database was used.

| Check | Result at `23e3281` |
|---|---|
| Ruff check and format | Passed (421 files) |
| Backend unit suite | 1,269 passed |
| Backend integration suite | 949 passed, 11 skipped, 1 failed (O-2), in 36 minutes |
| The same suite on the merge of `23e3281` with the YouTube correction of [PR 35](https://github.com/nebo23/tracking_sys/pull/35) (D-132), the tree `main` holds once both merge | 949 passed, 11 skipped, 1 failed (O-2), in 38 minutes |
| Tracker unit tests | 79 passed |
| Frontend unit suite | 837 of 838 passed; A1-11 failed (O-2) |
| Typecheck, lint, `api:check` | Passed |
| Build and bundle check | Passed; no secret in the build |

Not run here:
- The browser journeys: this container's Chromium build does not match the project's Playwright and Firefox is not installed. The implementing model ran journeys 19 and 10 in Chromium and Firefox ([evidence](evidence-021-a3-3-clickfunnels.md)).
- The mutation check: its nine mutants are recorded in the evidence, with one surviving by design.

## 4. Observations

- **O-1, the setup card.** The Forms tab's setup card shows the address after the source is created and says to enter the secret ClickFunnels shows. That works through Replace the webhook secret, whichever order a person follows. Naming that action in the card is a follow-up for the next unit that changes the Forms tab.
- **O-2, environment-only failures.** `test_a_real_archive_of_the_migrated_database_is_verified` fails because this container's `pg_dump` is 16.15 and the server is 18.6. The frontend focus test A1-11 fails only in this container (D-123). Both failed as in the earlier reviews.
- **O-3, the delivery shape.** ClickFunnels publishes no example of a `form_submission.created` delivery. The parser reads the submission's fields first and the envelope's second. Before a real funnel is linked, the owner's live check records the real shape (`data.id`, `workspace_id`, `funnel_id`) and how the page fills `ts_ref`. That check needs a paid ClickFunnels account, which is spending and is asked separately (D-120 (3)).

## 5. After the merge

Migration `0041_clickfunnels_forms` is on `main`. The owner upgrades the native `tracking_sys` personally, after a verified backup, with the merged migrations from `0038_tally_forms` to `0041` (`0039_form_references`, `0040_typeform_forms`, `0041_clickfunnels_forms`). ClickFunnels stays off until the owner switches it on for a live check.
