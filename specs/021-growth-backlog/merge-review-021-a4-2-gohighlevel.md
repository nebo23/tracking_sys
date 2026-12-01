# Spec 021-A4.2: merge review of pull request 37

Date: 2026-12-01, Africa/Cairo. Authority: D-131, under which Claude reviews and merges every Spec 021 pull request as soon as the review confirms it; the two-hourly check of 2026-12-01 found the pull request open. Reviewed head: `34821c8`, [PR 37](https://github.com/nebo23/tracking_sys/pull/37), A4.2, HighLevel CRM connections and location sources (D-122 WA-5, D-133 (1)), which already holds `main` at `a59626a`.

Status: no defect. PR 37 merges with this record. The observations are in section 3.

## 1. Scope and method

A4.2 was read against WA-5 (D-122), the owner's answers of D-133 (1) and its [fact sheet](fact-sheet-021-a4-2-gohighlevel.md). The files read:
- migration `0043_gohighlevel_crm` and the models;
- the live adapter `app/connectors/gohighlevel.py` and its stand-in;
- `app/services/gohighlevel_crm.py`: the signature, the routing, the read-through, the deal and booking mapping and `UNINSTALL`;
- the app-level callback route and adding a source;
- the HighLevel card of the Bookings tab and the ClickFunnels setup step, in English and Arabic.

Checked that:
- `X-GHL-Signature` must be a 64-byte base64 value that verifies under the Ed25519 key pinned in the code, over the raw body first and then the re-serialization of HighLevel's example; the legacy RSA header is not accepted, and an unreadable body answers 401;
- the stand-in's key is accepted only while the synthetic state is configured, and an event reaches a source only when that source's connection is of the provider whose key verified it, so a delivery signed with the stand-in's key never reaches a live HighLevel source;
- one app-level URL receives every location's events, routed by `locationId` to that location's one active source of an active client and agency (a partial unique index across the platform); a location without one is answered and nothing is stored;
- each opportunity or appointment event is a signal: Connect reads the current object with the location's token, records that state, refuses an object of another location, and answers 503 on a temporary read failure so that HighLevel sends the event again (D-133 (1));
- an opportunity's `won`, `lost` or `abandoned` status is recorded in the place of its stage, so the existing won-stage rules apply; a deal is never revenue and links to a sale only with a matching verified payment (D-068);
- no contact, name, note, address, assigned user or `monetaryValue` is read into Connect;
- `UNINSTALL` turns the location's source off;
- the source has no secret of its own: replacing one answers 409, and the source's `provider_ref` is its connection's location, never an input;
- the downgrade refuses stored HighLevel state.

Two follow-ups of earlier reviews are built here:
- **A4.1 O-1.** A trigger refuses a change of `provider_ref` on every source kind except Calendly, for every role. That restores the database guard on each source's form, workspace or location.
- **A3.3 O-1.** The ClickFunnels setup step names Replace the webhook secret.

Every value passed to a message in the changed screens was compared with the English and Arabic placeholders, braces matched so that values holding components are read: 172 messages, no mismatch. The parser's two reports were example header text inside a value, not values.

## 2. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test`, with synthetic secrets;
- the frontend packages from their lockfile under Node 24.22.3.

Nothing contacted HighLevel, and no native database was used.

| Check | Result at `34821c8` |
|---|---|
| Ruff check and format | Passed (435 files) |
| Backend unit suite | 1,304 passed |
| Backend integration suite | 975 passed, 11 skipped, 1 failed (O-1), in 38 minutes |
| Frontend unit suite | 852 of 853 passed; A1-11 failed (O-1) |
| Typecheck, lint, `api:check` | Passed |
| Build and bundle check | Passed; no secret in the build |

Not run here:
- The browser journeys: this container's Chromium build does not match the project's Playwright and Firefox is not installed. The implementing model ran the affected journeys ([evidence](evidence-021-a4-2-gohighlevel.md)).
- The mutation check, which is recorded in the evidence.

## 3. Observations

- **O-1, environment-only failures.** `test_a_real_archive_of_the_migrated_database_is_verified` fails because this container's `pg_dump` is 16.15 and the server is 18.6. The frontend focus test A1-11 fails only in this container (D-123).
- **O-2, live facts.** The owner's live check, deferred without spending (D-133 (3)), confirms two facts that HighLevel does not state:
  - whether HighLevel signs the raw body or its re-serialization;
  - the shape of the delivered events.

  The fact sheet records which documented facts the read-through relies on.

## 4. After the merge

Migration `0043_gohighlevel_crm` is on `main`. The owner upgrades the native `tracking_sys` personally, after a verified backup, with the merged migrations up to `0043`. HighLevel stays off; its live check is deferred without spending (D-133 (3)).
