# Spec 021-A3.0 and 021-A3.2: merge review of pull requests 32 and 33

Date: 2026-12-01, Africa/Cairo. Authority: D-131, under which Claude reviews and merges every Spec 021 pull request as soon as the review confirms it; the two-hourly check of 2026-12-01 found both pull requests open. Reviewed heads:
- `768d146`: [PR 32](https://github.com/nebo23/tracking_sys/pull/32), A3.0, one-time form references for Tally, Typeform and Cal.com (D-129), with the Wave B and Wave C preparation (D-127, D-130) and the D-129 to D-131 records.
- `77270f1`: [PR 33](https://github.com/nebo23/tracking_sys/pull/33), A3.2, Typeform forms connections and form sources (D-122, WA-2), stacked on A3.0.

Status: no product defect in either unit. PR 32 merged at `7481efa`. In PR 33, one stale test expectation is corrected at `7c49ad5` (section 2), and PR 33 merges with this record. The observations are in section 4.

## 1. Scope and method

**A3.0** was read against D-129 and its [fact sheet](fact-sheet-021-a3-0-form-references.md). The files read:
- migration `0039_form_references`;
- `issue_reference` and `redeem` in `app/services/continuity.py`;
- the `continuity-references` route;
- the admission of a resolved subject in `admit`;
- the Tally and Cal.com redemption paths;
- tracker 0.8.0 `continuityReference`;
- the setup texts of the Forms and Bookings tabs, in English and Arabic.

Checked that:
- a reference is issued only to a browser subject with effective attribution consent, stored as a digest only and kept for 60 minutes, with at most ten open per subject and destination;
- a reference is redeemed once, only at its client and destination, while its source is live and the grant still holds;
- withdrawal and erasure delete it;
- `admit` takes either a token or a resolved subject of the same client, never both;
- a subject token in a Tally field or a Cal.com booking question is no longer read;
- the tracker sends the token only in the request body and checks consent again before returning the reference;
- the in-product texts tell people never to put a visitor's token in a form or its address.

This also closes O-1 and O-2 of the [A2 and A3.1 merge review](merge-review-021-a2-a3-1.md).

**A3.2** was read against GP-02, WA-2 and WA-12 (D-122), D-129 and its [fact sheet](fact-sheet-021-a3-2-typeform.md). The files read:
- migration `0040_typeform_forms`;
- the `typeform` adapter and its stand-in;
- `app/services/typeform_forms.py`;
- the forms-list, source and callback routes;
- the disconnect hook;
- the settings;
- the Typeform card of the Forms tab and the form-tool offers of the connect dialog.

Checked that:
- the forms list and source creation are Owner and Admin, and are scoped to a forms connection of the same agency and client (a composite foreign key);
- the access token is refreshed under the connection row lock, with a lock mode that does not wait for the source insert's key lock, and the rotated refresh token is stored in the same transaction;
- the webhook is registered last, on `api.typeform.com` only, with a validated form ID, a generated sealed secret and the configured public HTTPS origin;
- the callback verifies `sha256=` and the base64 HMAC of the raw body before parsing, reads only the form ID, the response token, the time and `ts_ref`, and answers 410 for a turned-off source;
- a disconnect disables the connection's sources;
- the agency purge deletes integration sources before connector connections.

Every value passed to a message in the changed screens of both units was compared with the English and Arabic placeholders: no mismatch.

## 2. Correction (A3.2, test only)

The fixture of `test_connector_instagram_login.py` asserts the exact set of registered providers. A3.2 registers the stand-in `synthetic_typeform` beside the other stand-ins, so the module's three cases errored at their fixture in the full integration suite at `77270f1`. The workstation could not run that suite (D-125). The expected set now names `synthetic_typeform`, corrected at `7c49ad5`. The product code is unchanged.

## 3. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test`, with synthetic secrets (the PR 33 suite on a second database in its own network namespace);
- the frontend and tracker packages from their lockfiles under Node 24.22.3.

Nothing contacted a provider, and no native database was used.

| Check | PR 32 at `768d146` | PR 33 at `77270f1` |
|---|---|---|
| Ruff check and format | Passed (411 files) | Passed (418 files) |
| Backend unit suite | 1,246 passed | 1,262 passed |
| Backend integration suite | 934 passed, 11 skipped, 1 failed (O-3), in 34 minutes | 939 passed, 11 skipped, 1 failed (O-3) and 3 errors: the stale provider list of section 2. After the correction, the Instagram Login and provider catalog modules: 8 passed |
| Tracker unit tests | 79 passed | Not changed |
| Frontend unit suite | 831 of 832 passed; A1-11 failed (O-3) | 835 of 836 passed; A1-11 failed (O-3) |
| Typecheck, lint, `api:check` | Passed | Passed |
| Build and bundle check | Passed: first page 886.74 kB, no secret in the build | Passed: first page 894.54 kB, no secret in the build |
| Browser journeys | Not run here (no bridge network for the journeys' own database); the evidence records them | Same |

## 4. Observations

| ID | Observation | Disposition |
|---|---|---|
| O-1 | **Typeform connections also appear on the Connections page** as ordinary account cards with no stream, while they are connected and used from the Forms tab. The readers of IG-P are kept out of the account grid; forms connections are not. | Interface follow-up. |
| O-2 | **The agency purge is not tested with a Typeform source.** The offboarding fixture holds no Typeform source, so its foreign key to `connector_connections` is not exercised by the purge test. The purge order is correct by inspection: integration sources at step 53, connections at step 71. | Add a Typeform source to the offboarding fixture in a later unit. |
| O-3 | **Two known environment failures.**<br>- The frontend focus test A1-11.<br>- `test_a_real_archive_of_the_migrated_database_is_verified`, because this container's `pg_dump` is version 16. | Known; environment only. |
| O-4 | **The Typeform live check needs a paid Typeform plan,** because webhooks and hidden fields require one, and a public HTTPS origin. The plan is spending, asked separately under D-120 (3). Registering the webhook is a configuration change in the owner's own account, which the owner performs in the check. | Owner decision before the Typeform live check. |

## 5. Remaining

The owner upgrades the native `tracking_sys` to `0040_typeform_forms` after a verified backup. The Wave A live checks follow the [checklist](live-tests-wave-a.md). Wave A continues with A3.3.

These stay gated:
- provider reviews;
- customer accounts;
- public callbacks (020);
- deployment.
