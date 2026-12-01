# Spec 021-A4.1: merge review of pull request 36

Date: 2026-12-01, Africa/Cairo. Authority: D-131, under which Claude reviews and merges every Spec 021 pull request as soon as the review confirms it. The pull request opened while the review of PR 34 under the two-hourly check of 2026-12-01 was finishing. Reviewed head: `0b6fb69`, [PR 36](https://github.com/nebo23/tracking_sys/pull/36), A4.1, Calendly bookings and the Cal.com reconciliation (D-122 WA-4), stacked on A3.3 (`23e3281`, [PR 34](https://github.com/nebo23/tracking_sys/pull/34)).

Status: no product defect. After PR 34 and [PR 35](https://github.com/nebo23/tracking_sys/pull/35) merged, the branch took `main` in `bef4228` (section 2); the checks ran on that commit, the tree `main` holds once PR 36 merges. PR 36 merges with this record. The observations are in section 4.

## 1. Scope and method

A4.1 was read against GP-02, GP-03 with H-01 and WA-4 (D-122) and its [fact sheet](fact-sheet-021-a4-1-calendly.md). The files read:
- migration `0042_calendly_bookings`;
- the live adapter `app/connectors/calendly.py` and its stand-in;
- `app/services/calendly_bookings.py`, `verify_calendly`, `receive_calendly` and `parse_calendly`, with the shared `connection_token` and `retired_source`;
- adding a source, turning it off and on, and the callback route;
- the Calendly card of the Bookings tab and the booking tools of the connect dialog, in English and Arabic.

Checked that:
- the authorization uses PKCE S256 and the client credentials by HTTP Basic, against `auth.calendly.com` and `api.calendly.com` only, and the connection keeps the user's UUID and name, never the email;
- a refreshed token's rotated refresh token is stored in a transaction of its own before the subscription call;
- only an Owner or Admin adds a source, with a bookings connection of the same agency and client; another family's connection, another client's connection, a manual secret and a form ID are refused, and without the public origin nothing is created at Calendly and no source is stored;
- Connect generates the subscription's signing key, seals it and never shows it, and only one Calendly source of a connection is active (a service check and a partial unique index);
- the callback verifies `t=<seconds>,v1=<hex>` over `t.body` (the raw body, then the re-serialization of Calendly's Node example) under the subscription's key or the configured app key, within 180 seconds, and an unreadable body answers 401, never 500 (R031-02);
- a delivery whose `created_by` is not the connected user is recorded as `form_mismatch`, and a source turned off or whose connection ended answers 410;
- only the event, the invitee and old invitee URIs, `rescheduled`, the scheduled event's times and type and the creation time are read; the paired cancellation of a reschedule is ignored;
- a booking links a visitor only by redeeming the embed's continuity handoff (A2.2), once;
- Calendly and Cal.com bookings of one client stay apart;
- the downgrade refuses stored Calendly state.

Every value passed to a message in the changed screens was compared with the English and Arabic placeholders, braces matched so that values holding components are read: 85 messages, no mismatch. The parser's two reports were example text inside a value, not values.

## 2. Bringing the branch up to date

PR 34 merged at `c216008` with its merge record, which changed the tracker's A3.3 row to the merge. This unit had changed the same row to "PR 34, under review". PR 35, the YouTube correction of D-132, then merged at `f02116c`. In `bef4228` the branch took `main` at `f02116c`, keeping `main`'s A3.3 row and this unit's A4.1 row. No code of this unit changed, and no history was rewritten.

## 3. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test`, with synthetic secrets;
- the frontend packages from their lockfile under Node 24.22.3.

Nothing contacted Calendly, and no native database was used.

| Check | Result at `bef4228` |
|---|---|
| Ruff check and format | Passed (428 files) |
| Backend unit suite | 1,282 passed |
| Backend integration suite | 957 passed, 11 skipped, 2 failed, in 35 minutes. The two failures are the `pg_dump` case and `test_v01_foreign_scopes_reveal_nothing` (O-3). The reports module then passed three times on fresh databases, 25 cases each |
| Frontend unit suite | 847 of 848 passed; A1-11 failed (O-3) |
| Typecheck, lint, `api:check` | Passed |
| Build and bundle check | Passed; no secret in the build |

Not run here:
- The browser journeys: this container's Chromium build does not match the project's Playwright and Firefox is not installed. The implementing model ran journeys 19 and 10 in Chromium and Firefox ([evidence](evidence-021-a4-1-calendly.md)).
- The mutation check: its 13 mutants are recorded in the evidence.

## 4. Observations

- **O-1, the `provider_ref` grant.** `GRANT UPDATE (provider_ref)` lets the runtime role change that column for every kind, while only a Calendly source needs it, for a subscription created again. The checks still bind each kind's format, and the application never changes another kind's value. The binding of a Tally, Typeform or ClickFunnels source to its form or workspace is now kept by the application alone, no longer also by the grants. A trigger that refuses a change of `provider_ref` except on a Calendly source would restore that guard. It is a schema change, so it is proposed as a follow-up.
- **O-2, the subscription before the commit.** The subscription is created at Calendly inside the request, before the source's row commits. If that commit then fails, Calendly keeps a subscription whose deliveries answer 401 until Calendly disables it after 24 hours of retries. A commit can fail when two simultaneous additions for one connection meet the unique index. This is the Typeform pattern of A3.2, and nothing is received from such a subscription.
- **O-3, environment-only and intermittent failures.** `test_a_real_archive_of_the_migrated_database_is_verified` fails because this container's `pg_dump` is 16.15 and the server is 18.6. The frontend focus test A1-11 fails only in this container (D-123). `test_v01_foreign_scopes_reveal_nothing` asserts that the text `777` appears nowhere in a report's answer, which also holds random identifiers and digests. It is the intermittent test that D-125 lists for a follow-up, and it passed on every rerun.
- **O-4, live facts.** The owner's live check confirms two facts that Calendly does not state:
  - which key signs the deliveries, the subscription's or the app's;
  - whether Calendly signs the raw body or its re-serialization.

  The live check needs only a free Calendly account and an OAuth app in Calendly's developer portal, which costs nothing ([live-check guide](../../docs/engineering/live-checks/calendly.md)).

## 5. After the merge

Migration `0042_calendly_bookings` is on `main`. The owner upgrades the native `tracking_sys` personally, after a verified backup, with the merged migrations up to `0042`. Calendly stays off until the owner switches it on for a live check. D-133 allows that check on the owner's own free Calendly account, where Connect creates a webhook subscription that is deleted when the source is turned off; the [live-check guide](../../docs/engineering/live-checks/calendly.md) gives the steps.
