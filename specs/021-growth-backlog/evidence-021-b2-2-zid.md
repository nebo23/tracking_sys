# 021-B2.2 Zid: execution evidence

Date: 2026-12-12, Africa/Cairo.

**Authority:**
- D-127: GP-04, WB-4, WB-9 and WB-10 ([Wave B preparation](wave-b-preparation.md), section 3).
- D-145 (2) and (5): build the parts of the [fact sheet](fact-sheet-021-b2-2-zid.md) that approved decisions settle, with the first free migration number; posting stays closed until the owner's store check.
- D-146 (3): the connection starts in Connect only, and the fallback entry page of ZD-1 is not built unless that check proves it is needed.
- D-131: one unit per pull request, never merged by the implementing model.

Every run used the synthetic Zid store, synthetic transports and disposable PostgreSQL. Nothing contacted Zid. No Zid partner account, app or store was used, and the owner's `tracking_sys`, `.env`, `local-data` and local run were not used.

## 1. Base and commits

**Pull request:** [PR 57](https://github.com/nebo23/tracking_sys/pull/57) against `main`.

**Branch:** `codex/spec-021b22-zid`, with `main` at `3196b67` (PR 56) merged in. Migration `0052_zid_commerce`, after `0051_manychat_referrals`.

| Commit | Content |
|---|---|
| `5d9201a`, `ded21f8` | The fact sheet and contract, before any code |
| `ba248b1`, `d696639` | `main` at `550ec1d` taken in; the contract settled under D-145 and `0052` allocated |
| `8f5a592` | The shared contract `app.commerce.zid_api`, the live adapter `app.connectors.zid` (off by default), the synthetic twin, the gated mapping and the migration |
| `bbfb4bc` | Unit and integration cases, provider lists and migration head pins |
| `2ec535f` | The connect dialog, the gated store panel, English and Arabic strings and journey 28's Zid case |
| `6958c93` | The commerce and connector guides and the [live-check guide](../../docs/engineering/live-checks/zid.md) |
| `41250e4` | Two integration cases corrected (section 4) |
| `0fa5bcd`, `354653d` | The read-back lock correction (PR 56), first from its branch and then from `main` |
| The commits after it | Journey 21 corrected (section 4), D-146 and this evidence |

## 2. What was built

- **Connect.** The owner approves the app in Zid, and Connect's one-time state binds that approval to the client and browser that started it. The exchange proves both read scopes with one store read and one order read; a missing one answers `scopes_missing`. The live provider accepts test accounts only.
- **Tokens.** The bearer authorization and the store's manager token are sealed as one secret. They are refreshed 30 days before the authorization ends, or when the refresh token is 300 days old.
- **Reads.** Every hour Connect reads the orders updated since its watermark, with a 30-minute overlap, in time windows that are split until each holds less than a page. A backfill reads downwards by creation time and stays one unbroken span. Zid's dates carry no zone, so each is judged by every instant it can name, and an order outside its window fails the run.
- **Money.** Nothing posts. Every order is recorded as unconfirmed or unsupported, with no amount, and no evidence row or ledger entry exists.
- **Not built.** Webhooks (ZD-3), the fallback entry page (ZD-1) and the mapping that opens the gate (ZD-2).

## 3. Checks

The integration and browser runs used the tree of `0fa5bcd`. The commits after it change one browser test and documents only.

| Check | Result |
|---|---|
| Full integration suite, 18 sequential batches on disposable PostgreSQL 18 | 1,167 passed, 13 skipped, 0 failed |
| `test_commerce_zid.py` (17 cases, 34 with parameters) | Passed, within the suite |
| Backend unit suite, including the OpenAPI snapshot and the conformance kit with both Zid providers | 1,881 passed |
| `test_zid_contract.py` | 124 passed, within the unit suite |
| Alembic | One head, `0052_zid_commerce`. Every integration fixture upgrades to it, and the migration case covers the upgrade from `0051_manychat_referrals` and the guarded downgrade |
| `ruff check`, `ruff format --check` | Passed |
| Frontend unit (`vitest run`) | 45 files, 972 passed |
| `typecheck`, `lint`, `api:check`, `build`, `build:check` | Passed; passed; match; passed; no secret found |
| Journeys 10 (accessibility), 14 (connections) and 28 (stores) | 28 of 28 in Chromium, 28 of 28 in Firefox |
| Journey 21 (attribution), corrected | Passed in Chromium and in Firefox |

**Skipped (13).** Ten cases record measurements and run only with their flags. The other three are the tracker's browser cases, which had no browsers in this worktree during the suite; they then ran on the same tree: 3 passed.

**Isolation, permissions and no double counting.** `b22_11` checks that each role, agency and client sees only its own store. `b22_01` and `b22_08` check that no evidence row exists after hourly passes and backfills. `b22_10` checks that a disconnect erases the store's facts.

**Not run:** the journeys other than 10, 14, 21 and 28, because this unit changes no screen they open. The repository has no CI workflow.

## 4. Corrections made while testing

- **Two integration cases were wrong, not the code.** `b22_05` aged the wrong column, and `b22_09` expected a throttled run to resume before Zid's `Retry-After` had passed. It now checks the wait, then the resume.
- **Journey 21 failed on `main`.** It failed in both browsers on the merged tree of PR 55. The stand-in ad account's clock stops on 2026-11-10, and the journey read its spend in "the last 30 days", so it fails on every date from 2026-12-09 on. The journey now reads the spend on the stand-in's own days. The application was right.

## 5. Mutation checks

A scratch script replaced one exact text at a time, ran the named cases and restored the file byte for byte. All 17 changes were caught.

| Area | Changes caught |
|---|---|
| Reader | Another store's order accepted; listed orders not checked against their window; one instant of a repeated hour dropped; bounds not widened; a full page taken as complete; one reading of a crowded second trusted; the overlap dropped; a run stopping inside its overlap |
| Mapping and gate | An unsupported method recorded as unconfirmed; the gate opened for Zid |
| Access | A consent refusal or a refused token retried; an unproved scope granted; a connection without both scopes; the 300-day refresh check removed; customer access allowed |
| Pacing | Reads sent without the 1.2-second spacing |

## 6. Open

- **The owner's store check** ([guide](../../docs/engineering/live-checks/zid.md)). It needs a Zid Partners account, an app with two read scopes and a development store. It shows whether the connection can start from Connect and how Zid reports paid, refunded and cash-on-delivery orders.
- **Counting** opens only through one reviewed pull request, after the owner approves a mapping from that check.
- **Customer stores** need the Zid-started activation, public HTTPS hosting (Spec 020) and Zid's review of the app.
