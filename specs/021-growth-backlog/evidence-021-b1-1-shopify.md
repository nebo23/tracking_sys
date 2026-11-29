# 021-B1.1 Shopify and the shared commerce contract: execution evidence

Status: implemented on `codex/spec-021b1-shopify` under D-117 and D-118, verified as recorded below, and offered in [PR 26](https://github.com/nebo23/tracking_sys/pull/26) against `main`. Claude's [merge review](merge-review-021-b1-1-shopify.md) of `01eee45` corrected R021B11-01 to R021B11-03 at `e132774` and records its own verification; the results below are those of `01eee45` and earlier, as stated. Only results actually observed are listed. Every run used synthetic stores, synthetic transports and disposable PostgreSQL; nothing contacted Shopify or Paymob, and the owner's native `tracking_sys` and `.env` were not used.

## 1. Base and commits

| Item | Value |
|---|---|
| Base | `81376cc`, the reviewed head of A1 (`codex/spec-021a1-connection-recovery`, [PR 25](https://github.com/nebo23/tracking_sys/pull/25), open and not merged). `main` is at `59b338c`, so the pull request of this unit also carries A1's commits until PR 25 merges. |
| Preparation | `72584b2` fact sheet, entry review and decision request (D-117) |
| P0 | `8de669e` the owner's approval with amendments A1-A4 recorded as D-118, Q-015 opened |
| P1 | `e06aa96` migration `0035_shopify_commerce`, models, grants, data classes, provider rules, settings |
| P2-P4 | `675f620` stand-in and live adapter, runtime extensions, mapping and gateway authority, commerce API, notifications, compliance topics and store erasure |
| P5 | `1b5de68` interface, and the widening of `requested_account` found by the browser journey |
| P6 | `3956f4c` verification fixes, the remaining matrix cases, the commerce guide and the guide updates; this evidence follows in a documents-only commit |

## 2. Environment

- Python: the repository virtual environment `C:\Code\Tracking-system\.venv` (`backend/tests/README.md`).
- Integration database: the Compose project `tracking-b11-test`, `tracking_foundation_test` on `127.0.0.1:55433`, with synthetic secrets in a scratch file outside the repository; the runner drops inherited `TRACKING_` variables. Integration runs set `TRACKING_RUN_BROWSER_TESTS=1`, with the tracker's Playwright browsers reached through a temporary junction of `packages/tracker-js/node_modules` to the `spec-005-links-tracker` worktree.
- Frontend: `frontend/node_modules` is a junction to the `connect-main` worktree's installed packages (no dependency changed). Browser journeys ran on an uncommitted copy of the stack settings with its own project and ports (`tracking-e2e-b11`, 56454, 8030, 5203), restored byte for byte after each run, because another session's stack holds the default ones.
- Workstation during P6: about 1.5 to 1.8 GB of free memory and 6.4 to 6.7 GB free on C:; long suites ran as foreground batches of at most 70 cases.

## 3. Backend checks

| Check | Command | Result |
|---|---|---|
| Lint and format | `python -m ruff check app tests migrations`; `python -m ruff format --check app tests migrations` | No finding; 378 files formatted |
| Unit suite | `python -m pytest -m "not integration" -q` | 1,074 passed (44 of them in `tests/test_shopify_contract.py`) |
| Integration suite at `3956f4c` | `pytest -m integration` in 15 batches of at most 70 cases | 887 passed, 8 skipped, 0 failed (895 collected). The skipped cases are the opt-in measurements BV19 (3), AV16 (3), the 006/007 review measurement (1) and T18 (1). |
| Store integration file | `tests/integration/test_commerce_shopify.py` | 17 passed |
| OpenAPI contract | regenerated from the application and compared by operation and schema | Only the intended changes: two commerce paths, eight new schemas, and additive fields in `ConnectInput`, `PaymentSourceInput`, `PaymentSourceUpdate`, `RevenueReportResult` and `StreamCoverage` |
| Migration | `alembic downgrade 0034_saas_billing`, then `upgrade head` on the disposable database after each in-place amendment of `0035` | Applied both ways; the downgrade refuses stored Shopify rows (tested) |

An earlier full integration run at the P5 code, before the P6 fixes, gave 884 passed and 7 skipped after one expectation (`test_connector_instagram_login.py` listed the registered stand-ins exactly and now includes `synthetic_shopify`) was corrected; its three cases then passed.

### Mutation checks

`mutations_b11.py` (scratch) removed each guard, ran its tests and restored the file byte for byte; the migration mutation downgraded to `0034` before and after. Every mutation was detected:

| Mutation | Detected by |
|---|---|
| The store binding check reports no other connection | `test_a_store_bound_elsewhere_is_refused_before_any_exchange` |
| The callback HMAC always matches | `test_callback_hmac_is_verified_before_anything_else` |
| The webhook HMAC always matches | `test_webhook_hmac_covers_the_raw_body` |
| An unassigned gateway posts instead of holding | `test_mapping_rules` |
| Store authority needs no overlap confirmation | `test_overlap_needs_confirmation_in_both_orders` |
| A limited store accepts a backfill | `test_history_is_limited_without_read_all_orders` |
| The erasure function accepts a live connection | `test_the_erasure_function_refuses_a_live_connection` |

## 4. Frontend checks (at `1b5de68`; the frontend is unchanged since)

| Check | Result |
|---|---|
| `npx vitest run` | 43 files, 766 tests passed, including `tests/unit/features/stores.test.tsx` (12) and the Paymob overlap cases |
| `npx tsc --noEmit`, `npx eslint .` | No finding |
| `node scripts/check-api-types.mjs` | The contract types match `contracts/openapi.json` |
| `npm run build`, `npm run build:check` | Built; no secret, key, token or backend setting in the bundle |
| Journey 28 (stores) | Passed in Chromium and Firefox: connect by store address, the first read holding every payment, both gateway choices with the overlap confirmation, cash on delivery declared, a Paymob source added later asking the same question, the revenue page's verified net of EGP 1,800.00 and the limited-history note, axe with no finding in English light, English dark and Arabic, and the disconnect with the erasure wording, after which the revenue page no longer shows the store's sales |
| Journeys 13, 14, 16, 19, 20 | 8 passed in Chromium and 8 in Firefox |
| Journey 10 (accessibility) | 22 passed in Chromium; 10 and 12 passed in two Firefox runs (English, then Arabic and phone), no serious or critical finding |

## 5. Verification matrix (section 12 of the entry review)

| Area | Cases | Where |
|---|---|---|
| Callback (T03, T11) | Valid and tampered HMAC, missing and extra parameters, other secrets, store mismatch, anchored names | `test_callback_hmac_is_verified_before_anything_else`, `test_store_names_follow_the_anchored_pattern`, `test_the_callback_query_and_store_are_verified`; state and binding by the existing runtime cases |
| Binding (T01, T03) | Refused before any exchange; two concurrent callbacks for one store install once (repeated five times); reconnect with the same store; names up to 114 characters | `test_a_store_bound_elsewhere_is_refused_before_any_exchange`, `test_concurrent_callbacks_for_one_store_install_it_once`, `test_refresh_rotates_and_reconnect_keeps_the_installation`, `test_a_store_with_a_long_name_connects` |
| Tokens (T02, T09) | Rotation ahead of expiry; a rejected client keeps the connection active; a refused grant requires a reconnect; revocation with a fresh token | `test_refresh_rotates_and_reconnect_keeps_the_installation`, `test_a_refused_refresh_keeps_or_stops_the_connection_by_its_reason`, `test_live_revocation_uninstalls_with_a_fresh_token` |
| Reads (T05, T09) | Pinned version, rereads of full orders, positions, the pagination cap and a window that cannot move, error mapping including 402 and 423, history limited | `test_live_adapter_reads_with_the_pinned_version_and_rereads_full_orders`, `test_positions_round_trip_and_refuse_anything_else`, `test_pages_reanchor_before_the_pagination_cap_and_replace_truncated_orders`, `test_a_window_that_cannot_move_past_the_pagination_cap_fails_instead_of_looping`, `test_graphql_errors_and_http_statuses_map_to_closed_kinds`, `test_history_is_limited_without_read_all_orders`, `test_read_all_orders_is_requested_only_when_approved` |
| Money (T05, T07, T08) | Every mapping row; partial captures; captures and a refund netting once; tests, pending, failed, authorizations and voids; gift cards; cash on delivery declared; EGP, EUR, USD and three-decimal amounts; unparseable amounts and currencies | `test_mapping_rules`, `test_postings_carry_their_evidence_terms`, `test_store_payments_post_once_through_the_ledger` |
| Overlap (T07) | A1 in both orders; a Paymob payment of an `other_source` gateway posts once; a locked authority refuses changes | `test_overlap_needs_confirmation_in_both_orders`, `test_a_payment_recorded_by_paymob_posts_once`, `test_store_payments_post_once_through_the_ledger` |
| Notifications (T03, T06) | Valid, tampered and duplicate deliveries; other topics; the three compliance topics with the operator command; `app/uninstalled` | `test_webhook_hmac_covers_the_raw_body`, `test_compliance_payloads_yield_only_the_store_orders_and_reference`, `test_notifications_trigger_reads_and_compliance_topics` |
| Erasure (T06) | Disconnect uninstalls and erases facts, gateways and evidence; the ledger rebuilds under a new generation; a late notification resurrects nothing; the guard refuses a live connection; the downgrade refuses stored rows | `test_disconnect_erases_the_store_and_rebuilds_the_ledger`, `test_the_erasure_function_refuses_a_live_connection`, `test_migration_downgrade_refuses_stored_shopify_rows` |
| Access (T01) | Another agency, another client, an analyst without financial access and a client viewer are refused the summary and the choice; an unknown gateway is not found. A service key cannot choose, because the route takes only a browser session (by construction, not a separate case) | `test_store_reads_and_choices_respect_roles_and_tenants` |
| Scale (T18) | See section 6 | `test_commerce_scale.py` (opt-in) |
| Interface (T17) | Dialog, card, panel, disconnect and revenue note in unit tests; journey 28 in both browsers, both themes, Arabic, axe | Section 4 |

## 6. Scale measurement (T18)

`TRACKING_COMMERCE_MEASURE=1`, with the size in `TRACKING_COMMERCE_MEASURE_ORDERS`: a synthetic store of one agency and a 20-order store of another, both connected, then worker passes until both first reads finish; then the store's gateway is given store authority and the worker posts the held payments.

| Orders | Code | Read (pages) | The other agency's first read | Posting |
|---|---|---|---|---|
| 1,000 | Before the release fix | 9.3 s (100) | Started when the large read finished | 137.1 s, inline under the revenue lock |
| 2,000 | Before the release fix | 12.2 s (200) | Started when the large read finished | 437.3 s, inline under the revenue lock |
| 2,000 | After the release fix | 17.5 s (200) | Started when the large read finished | 341.2 s, of which 325.5 s is the 007-B catch-up outside the lock |
| 20,000 | After the release fix, reads only | 373.1 s (2,000) | Started when the large read finished, 373.2 s after it began | Not measured |

Every order was read once and, where measured, posted once: the verified captured total equalled the store's sales.

## 7. Defects found and fixed during verification

| Defect | Found by | Fix | Regression |
|---|---|---|---|
| A store address longer than 32 characters failed the connect with `503 temporarily_unavailable`: `connector_oauth_transactions.requested_account` held 32 characters (014) | Browser journey 28 | `0035` widens it to 128 (amended in place, unmerged) | `test_a_store_with_a_long_name_connects` failed before and passes after |
| Releasing held payments after a choice projected each row inline under the client's revenue lock, in time growing with the client's evidence | T18 measurement | The page counts the released rows toward the inline bound | `test_a_large_release_is_projected_after_the_page` failed before (210 inline projections) and passes after |
| A read whose 24,000 orders shared the anchor's update time would read them again indefinitely | Review of the re-anchoring | The read fails as `permanent` with `window_too_large` | `test_a_window_that_cannot_move_past_the_pagination_cap_fails_instead_of_looping` failed before and passes after |
| The `orders` stream showed its raw name on the card | Journey 28 | The stream is named "Orders" in English and Arabic | Unit test of the declared streams |

## 8. Deviations from the entry review

Recorded in its [implementation notes](entry-review-021-b1-1-shopify.md#15-implementation-notes-2026-11-29): reads re-anchor within one window instead of reading UTC days; the gateway overlap confirmation is audited `commerce_gateway.no_overlap` (32-character action column); `requested_account` is widened in `0035`; a store is drawn with the plain tag icon; a large release defers its projection.

## 9. Open items

- **Scale follow-ups, before a large real store connects:** a run reads until it ends or its daily allocation is spent, so in one worker process another agency's run waits for it (no per-run turn in the 009 runtime); and the 007-B projection of one client's large backlog grows faster than linearly (about 325 s for 2,000 payments), during which revenue reads answer `503 ledger_projection_unavailable`. Each needs its own decision.
- **Q-015:** how cash on delivery becomes verified for Egyptian stores (D-118 A3).
- **Q-012:** the retention periods of store-derived data (395 days are development values).
- **Owner smoke check, separately gated:** the `gift_card` gateway value, a refund's parent (capture or authorization), presentment and shop currencies, partial captures and cash on delivery on a development store.
- **HE-01 to HE-08:** the hybrid connect engine decisions, to be asked before B1.2, B3 and B4 (D-117).

## 10. Gates that stay closed

The Shopify Partner organization and Dev Dashboard app, its distribution choice and Shopify's reviews (protected customer data, `read_all_orders`), live calls and the owner smoke check, public HTTPS callback and notification URLs (020), real store data, the legal texts and retention periods (Q-012), cash on delivery verification (Q-015), the native `tracking_sys` migration of `0035_shopify_commerce`, the merge of this pull request and of PR 25, and deployment.
