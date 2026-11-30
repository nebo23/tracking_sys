# Spec 021-A2 and 021-A3.1: merge review of pull requests 30 and 31

Date: 2026-11-30, Africa/Cairo. Authority: D-128, the owner's instruction to review PR 30 and PR 31 and merge them if the review confirmed them. Reviewed heads:
- `bbced34`: [PR 30](https://github.com/nebo23/tracking_sys/pull/30), A2, installation checks, probes and Calendly continuity handoffs, on `main` at `ef16cf9`.
- `c503239`: [PR 31](https://github.com/nebo23/tracking_sys/pull/31), A3.1, Tally form sources and trusted leads, stacked on A2.

Status:
- **A2:** no defect found. PR 30 merged at 59b47a2.
- **A3.1:** two defects found, R031-01 and R031-02, corrected at 929a58c with regressions that fail at `c503239`. PR 31 merges with this record.

The observations are in section 4.

## 1. Scope and method

**A2** was read against GP-03 (H-02) and H-01 (D-122), and against its [design](design-021-a2-hybrid.md) section 7. The files read:
- migration `0037_installation_continuity`;
- `app/services/continuity.py` and `app/api/continuity.py`;
- the withdrawal and erasure hooks in `app/services/collection.py`;
- the lifecycle targets, the public CORS routes and tracker 0.7.0;
- the installation dialog and its rules.

Checked that:
- a probe is one-use, five minutes long and bound to one registered origin of an active browser source, and receiving it writes only its own row;
- a handoff is issued only to a browser subject with effective attribution consent, answers every refusal with the same `unavailable`, and is redeemable once while its source and the grant still hold;
- withdrawal, denial and erasure delete a subject's handoffs;
- the tracker sends a handoff only from the exact Calendly origin with a well-formed invitee URI, and never puts a reference in an address;
- the support summary carries step states only, with no address or key.

**A3.1** was read against GP-02 and WA-1 (D-122). The files read:
- migration `0038_tally_forms`;
- the Tally parts of `app/services/integrations.py` and `app/api/integrations.py`;
- the integration-source channel of `admit`;
- the Forms tab and its English and Arabic texts;
- the [live-check guide](../../docs/engineering/live-checks/tally.md).

Checked that:
- a wrong or missing signature stores nothing;
- a retry of a submission is a no-op, and its event ID is fixed by the source and the submission;
- no answer, file or token is stored;
- an event comes either from a 004 webhook source or from an integration source, never both;
- the agency purge deletes events before integration sources.

Every value passed to a message in the changed screens was compared with the English and Arabic placeholders: no mismatch.

## 2. Findings and corrections (A3.1)

| ID | Finding | Correction and regression |
|---|---|---|
| R031-01 | **The Tally setup step told people to fill the hidden `ts_subject` field "from your site with the visitor's tracking token".** Tally fills hidden fields from the form's or the embed's address. Following the step would put the visitor's token in an address, where it can reach browser history, other sites and Tally's records. The PR's own fact sheet and live-check guide name that limit, and the A2 design forbids placing the token in an address. The token is a bearer value of the visitor's collection subject. | The step now says not to put a visitor's token in a hidden field. Until a token-free route is approved, real submissions are recorded without leads, and `ts_subject` is only for a test with a synthetic test visitor (English and Arabic). The Forms test now requires that sentence. It fails at `c503239`. |
| R031-02 | **Two kinds of unauthenticated body reached the Tally callback as a server error (500) instead of a refusal (401):** a JSON string with a lone surrogate, which UTF-8 cannot encode, and nesting deep enough that the JavaScript-style re-serializer exceeded Python's recursion limit. The re-serialization was computed for every request before the signature was compared, outside the error handling of the body parser. No row was written. | The re-serialization runs only when the raw body did not match, and a body it cannot re-serialize is refused as unreadable. Regressions: unit cases for both bodies and for a raw-signed body that needs no re-serialization; an integration case that posts both bodies and expects 401 with nothing stored. They fail at `c503239`. |

## 3. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test`, with synthetic secrets;
- the frontend and tracker packages from their lockfiles under Node 24.22.3.

Nothing contacted a provider, and no native database was used.

| Check | PR 30 at `bbced34` | PR 31 with the corrections |
|---|---|---|
| Ruff check and format | Passed (406 files) | Passed (409 files) |
| Backend unit suite | 1,220 passed | 1,245 passed (1,242 and the three new cases) |
| Backend integration suite | 916 passed, 11 skipped, 1 failed (O-4), in 24 minutes | 924 passed, 11 skipped, 1 failed (O-4), in 24 minutes; the new callback case fails with the service of `c503239` |
| Tracker unit tests | 76 passed | 76 passed |
| Frontend unit suite | 829 of 830 passed; A1-11 failed (O-4) | 831 of 832 passed; A1-11 failed (O-4) |
| Typecheck, lint, `api:check` | Passed | Passed |
| Build and bundle check | Passed: first page 880.48 kB, no secret in the build | Passed: first page 885.80 kB, no secret in the build |
| Browser journeys and tracker browser tests | Not run here: the journeys' own PostgreSQL container needs a bridge network that this container lacks. The A2 and A3.1 evidence records them passing in Chromium and Firefox. | Same |

## 4. Observations

| ID | Observation | Disposition |
|---|---|---|
| O-1 | **Tally needs a token-free route to link real visitors.** Without one, Tally submissions from real visitors become no leads. A one-time continuity reference with Tally as a destination (the A2 pattern) is the proposal named in the fact sheet. | A decision for the owner, before Tally is used with real visitors. |
| O-2 | **The Cal.com booking setup (015-D, already on `main`) has the same limit.** Its step says that "the booking page passes their token in a hidden field". Cal.com also takes prefilled fields from the booking address. | Follow-up with O-1: the same token-free route. |
| O-3 | **The probe command creates a second tracker instance on the checked page.** It reads no consent and sends only the probe, and the operator runs it in their own browser. | No change. |
| O-4 | **Two known environment failures.**<br>- The frontend focus test A1-11 fails in this container, as on `main` (O-4 of the [IG-P merge review](merge-review-021-igp.md)).<br>- `test_a_real_archive_of_the_migrated_database_is_verified` fails because this container's `pg_dump` is version 16 and the server is 18.6. | Known; environment only. |

## 5. Remaining

The owner upgrades the native `tracking_sys` to `0038_tally_forms` after both merges and a verified backup. The live checks of A2 and A3.1 follow the [wave A checklist](live-tests-wave-a.md). The Tally check needs a public HTTPS tunnel and a synthetic test visitor only.

The Wave B answer is D-127. Wave A continues with A3.2 and the T.F tests.

These stay gated:
- provider reviews;
- customer accounts;
- public callbacks (020);
- deployment.
