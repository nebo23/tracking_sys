# Spec 021-IG-P: merge review of pull request 29

Date: 2026-11-30, Africa/Cairo. Authority: D-126, the owner's instruction to review PR 29 and merge it if the review confirmed it. Reviewed head: `cfe3708` ([PR 29](https://github.com/nebo23/tracking_sys/pull/29), Instagram public profiles through Business Discovery, up to date with `main` at `39ce897`).

Status: two defects found, R029-01 and R029-02, corrected at `7c0e168` with regressions that fail at `cfe3708`. No blocking defect remains, and PR 29 merges with this record. Five observations are recorded in section 4.

## 1. Scope and method

Read against IP-1 to IP-7 of the [entry review](entry-review-021-igp.md) (D-122), the [fact sheet](fact-sheet-021-igp.md) and the data boundaries of `AGENTS.md`:
- **The reader.** `app/connectors/instagram_public.py` and its stand-in, the manifest entry, the settings and the provider rule `instagram.business_discovery`. Checked that:
  - the login is Facebook Login for Business with the configuration ID and no scope parameter;
  - the exchange keeps the long-lived token only after `debug_token` confirms the app;
  - none or several linked professional accounts end the connect with `account_unavailable`;
  - Business Discovery is asked for the allowlisted fields only;
  - every count keeps its state and is never 0;
  - a refused username is `unavailable`, while a token, permission or rate failure raises for the runtime.
- **Service, routes and worker.** Checked that:
  - every route resolves the caller's agency and client first and reads only that client's rows;
  - the reader's connection and account are named only to the client that holds it;
  - the limits are counted under the agency row lock;
  - a manual read within the hour answers 429 with `Retry-After`;
  - the worker claims due profiles with `SKIP LOCKED` and a lease, and stores the day's last read;
  - an account that changes behind a username clears the earlier account's data;
  - nothing writes to people, consent, events, the ledger or attribution.
- **Migration `0036_public_profiles`.** Checked:
  - the four tables, their composite tenant keys and cascades;
  - the count-state checks;
  - the provider and audit values;
  - the purge steps, which delete the new tables first and then those of `0035`;
  - the grants for `tracking_app` and the column grants for `tracking_lifecycle`;
  - the downgrade, which refuses stored state.
- **Retention and policy.** The three lifecycle targets (395 days) and the data policy rows.
- **Interface.** The Public profiles section, the Content panel, the reader offers of the connect dialog, the store address forms of D-124, and the English and Arabic messages. Every value passed to a message was compared with the placeholders of both languages.
- **Owner guides.** The [Instagram public profiles](../../docs/engineering/live-checks/instagram-public.md) guide was compared with the settings names and the screens.

## 2. Findings and corrections

| ID | Finding | Correction and regression |
|---|---|---|
| R029-01 | **Analyze, Content, Public profiles.** The sentence under the counts passed the time of the read as `read`, while the English and Arabic messages expect `when`. The message could not be formatted, so the panel showed its name, `analyze.public.asOf`, instead of "As of (day), read (time)." | The value is passed as `when`. The panel test now requires the sentence with its time elements and the absence of the message name. It fails at `cfe3708`. |
| R029-02 | **The live reader kept values that migration `0036` refuses.** The rejected values were:<br>- a permalink whose host only ends in `instagram.com` (`xinstagram.com`), has capital letters or user information, or has no path;<br>- an account or media ID longer than 24 digits;<br>- a count above the bigint range.<br>Storing such a read raised a database error. That error ended the connector worker's pass before its conversion deliveries. The profile also stayed leased, so it was read again (one Business Discovery call) and failed again every 10 minutes. | The adapter now keeps:<br>- a permalink only when it matches the stored check;<br>- IDs of 1 to 24 digits;<br>- counts within the bigint range (a longer digit string is not converted).<br>Any other value is not kept, as with any unusable value. Regressions: a unit case of the adapter, and an integration case that stores a live-shaped answer through the worker step. Both fail at `cfe3708`. |

## 3. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test`, with synthetic secrets;
- the frontend packages from the lockfile under Node 24.22.3.

Nothing contacted Meta, and no native database was used.

| Check | `cfe3708` | Correction head |
|---|---|---|
| Ruff check and format | Passed (400 files) | Passed |
| Backend unit suite | 1,203 passed | 1,204 passed (the new adapter case included) |
| Backend integration suite | 906 passed, 11 skipped, 1 failed (O-4), in 23 minutes | The IG-P module, 15 passed (the new case included). With the provider catalog, Instagram Login, data policy schema, agency offboarding and PostgreSQL modules: 36 passed |
| Frontend unit suite | 811 passed in one of three runs; A1-11 failed in the other two (O-4) | 810 of 811 passed in each of three runs; A1-11 failed each time (O-4) |
| Typecheck, lint, `api:check` | Passed | Passed |
| Build and bundle check | Not changed | Passed: first page 866.03 kB, no secret in the build |
| Browser journeys | Not run here: the journeys' own PostgreSQL container needs a bridge network, which this container does not have. The PR's evidence records journeys 10, 13, 14, 16, 20, 28 and 29 passing in Chromium and Firefox. | Not run, for the same reason |

The full integration suite is the run that D-125 left to this review: it includes the 295 cases of batches 11 to 15 that the workstation could not run.

## 4. Observations

| ID | Observation | Disposition |
|---|---|---|
| O-1 | **A client's own broken reader can be hidden.** Suppose another client's reader is serving this client: the state is `connected` and that reader is not named. If this client's own reader then needs reconnecting, it appears neither in the account grid nor in the Public profiles section. It can be reconnected or disconnected only after the other reader stops, or after the reconnect grace period ends it. No data is affected. | Interface follow-up. |
| O-2 | **A refusal on the reader's own account looks like unavailable accounts.** A Graph error 100 with subcode 33 on the reader's own account (for example, a Page no longer linked to it) maps to a permanent refusal. Every followed profile would then show **Not available** instead of the reader asking to be reconnected. Meta does not document its answer for that case. | Confirm during the owner's live check. Step 7 of the guide already asks the owner to report followed accounts that all fail. |
| O-3 | **A billing hold does not limit public profiles.** IP-5 bounds public profiles by fixed limits, not by the plan, so a billing hold (017-C) does not refuse adding one. The reader itself is a connection, so a held agency cannot connect a new one. | Consistent with IP-5; for a later plan revision. |
| O-4 | **Two known environment failures.**<br>- The frontend focus test A1-11 failed in five of six full runs in this container. Its file alone passed once at `cfe3708` and failed once at the correction head. Filtered to A1-11 alone, it failed three times out of three on both heads. This matches O-3 of the [L0 and H1 merge review](merge-review-021-l0-h1.md): it fails in this container on `main` too and passes on the owner's workstation, and the correction does not touch it.<br>- `test_a_real_archive_of_the_migrated_database_is_verified` failed because this container's `pg_dump` is version 16 and the server is 18.6 (O-1 of that review).<br>The intermittent `bl06`, `rv06` and `v01` passed in this run. | Known follow-ups; environment only. |
| O-5 | **Mutation sample.** The 18 mutations of D-125 (`mutations_igp.py`) are not in the repository. This review ran its own sample of 16 mutations, each restored byte for byte:<br>- 5 of the adapter;<br>- 4 of the interface;<br>- 7 of the service and the lifecycle job, each on a fresh database.<br>15 were caught. The one that survived, S4, was this: an account that takes over a username keeps the earlier account's posts. The integration case of a changed account now also counts the posts and their observations, which catches it. | The 18 mutations of D-125 stay a follow-up for when the workstation's memory is free. |

## 5. Remaining

The owner's live check follows the merge:
1. Upgrade the native `tracking_sys` to `0036_public_profiles` after a verified backup.
2. Set up the Meta app with Facebook Login for Business, following the [guide](../../docs/engineering/live-checks/instagram-public.md).

Wave A continues under D-120 and D-122.

These stay gated:
- Meta's Advanced Access, App Review and Business Verification;
- customer accounts;
- public callbacks and webhooks (020);
- deployment.
