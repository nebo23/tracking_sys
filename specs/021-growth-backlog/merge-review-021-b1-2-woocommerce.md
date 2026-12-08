# Spec 021-B1.2: merge review of pull request 53

Date: 2026-12-08, Africa/Cairo. Authority: D-131, under which Claude reviews and merges every Spec 021 pull request as soon as the review confirms it; the two-hourly check of 14:41 UTC found the pull request open. Reviewed head: `0bf8e05`, [PR 53](https://github.com/nebo23/tracking_sys/pull/53), B1.2, WooCommerce stores (D-127 GP-04, WB-1 as amended, WB-2 and WB-10; D-141 (3)), which already holds `main` at `4da7f05`. During the review the implementing model pushed `5d1ea2e`, which changes only the evidence. It records that the two failing Firefox runs of the affected journeys served an application this branch does not build, likely another server on port 5183. A stricter readiness check is a follow-up for the test support. No code changed, so the checks at `0bf8e05` hold for `5d1ea2e`, and the corrections are on top of it.

Status: two defects found, R053-01 and R053-02, corrected at `0a6503e` with regressions that fail at `0bf8e05`. Correcting R053-02 makes each answer of 100 orders cost one request, so the run's bound rises from 10 to 15 requests, which keeps the capacity the fact sheet states (section 2). No blocking defect remains, and PR 53 merges with this record. The observations are in section 5.

## 1. Scope and method

B1.2 was read against GP-04, WB-1 as amended, WB-2 and WB-10 (D-127), D-141 (3), its [fact sheet](fact-sheet-021-b1-2-woocommerce.md) and [evidence](evidence-021-b1-2-woocommerce.md), and the data boundaries of `AGENTS.md`. The files read:
- migration `0049_woocommerce_commerce` and the model changes;
- the shared contract `app/commerce/woocommerce_api.py`, the live adapter `app/connectors/woocommerce.py` and its synthetic twin;
- the key route, the webhook secret and the webhook receipt (`app/services/woocommerce.py`, `app/api/connectors.py`), and the changes to `app/services/connectors.py`;
- the store intake, mapping, profiles and erasure under `app/commerce/`, and the changes to `app/services/commerce.py` and `app/services/revenue.py`;
- the store card (`StorePayments.tsx`), the disconnect confirmation (`DisconnectDialog.tsx`) and the connect dialog's entry, in English and Arabic.

Checked that:
- **The store address.** A connect names the store by its address, normalized to `https://host[/path]`. It is refused with `invalid_account` for:
  - `http` or a port other than 443;
  - user information, a query, a fragment, percent-encoding or dot segments;
  - an address literal.

  The backend and the connect dialog apply the same rules from the shared vectors.
- **Every request to a store (WB-2).** It resolves the store's name first and refuses unless every A and AAAA answer is public. It connects to the checked address with the store's name for SNI and the certificate check. It follows no redirect and counts the 4 MiB answer limit as the bytes arrive.
- **The key route.** It accepts a key only when all of these hold:
  - the body is one well-formed key: a `ck_` and a `cs_` value, the `read` permission, and Connect's state as `user_id`;
  - the request is unexpired, unused, of a registered key-delivery provider, and holds no key yet.

  It takes the request under a row lock, accepts the key once and seals it to that request. Anything else answers 400, so WooCommerce deletes the key.
- **The browser's return.** A key request completes only with the same browser binding and `success=1`. Any other return of a key request consumes it and destroys the held key. A key-shaped return never completes a code request, and the worker destroys the key of an expired request.
- **The webhook secret.** It is Connect's own: 40 letters and digits of kind `webhook_signing`, shown once. Only an Owner or Admin of an active connection issues or removes it, and both actions are audited. A new secret replaces the old one at once.
- **Webhook deliveries.** Each is verified in constant time: the base64 HMAC-SHA256 of the raw body under that connection's live secret. Its body is never read or stored, and a verified order topic only brings the next incremental read forward (WB-1 as amended).
- **The order mapping** follows the fact sheet's table:
  - a cash-on-delivery order posts nothing until it is completed with a payment time, then posts once as verified (D-141 (3));
  - bank transfers and cheques post as declared (SH-5);
  - a posted sale is never posted again, and a refund adjusts only its own order's sale.
- **Kept fields.** Only the allow-listed fields become facts: no customer, address, line item, `payment_method_title`, `transaction_id`, refund reason or metadata.
- **Deleted at the source.** A trashed order or a deleted refund marks its facts `source_deleted_at` without changing the ledger (D-138 4.3). A restored order is unmarked when it is read again.
- **Erasure and downgrade.** The disconnect erasure runs through the guarded function for both store kinds, with the evidence of the connection's own intake. The downgrade refuses every stored WooCommerce row and restores the `0035` erasure function.
- **Off by default.** The live adapter registers only while `TRACKING_CONNECTOR_WOOCOMMERCE_ENABLED` is set and its provider rules are current.

Every value passed to a message in the changed screens was compared with the English and Arabic placeholders, braces matched so that values holding components are read: 38 messages, no mismatch. The parser's one report, `connections.disconnect.title` in both languages, was the shorthand `values={{ name }}` in unchanged code, not a mismatch.

WooCommerce's sort order was read from the source of WordPress (`class-wp-query.php`) and WooCommerce (`OrdersTableQuery.php` and the REST controllers) on 2026-12-08; the fact sheet now cites both ([wp-query], [hpos-query]).

## 2. Findings and corrections

| ID | Finding at `0bf8e05` | Correction and regression |
|---|---|---|
| R053-01 | **The 30-second limit bounded each socket wait, not the request.**<br>- Connecting and the TLS handshake each had the whole limit.<br>- The status line and headers were read with a 30-second wait per read.<br>- Within one read of a chunked answer, its framing and trailer, every socket read waited for the full time left again.<br>A store that sends a byte just before each wait ends could therefore hold a request, and the connector worker's pass with it, far beyond 30 seconds. | One deadline bounds every step. Connecting, the handshake and each read of the status line, headers, chunks and trailer wait only for what is left of it, through a reader that sets the socket's timeout before each read. Regressions:<br>- two unit cases of a store that sends its headers, or a chunked answer's trailer, one byte at a time;<br>- one case of a handshake after a slow connect.<br>At `0bf8e05` they took 3.5, 4.1 and 2.8 seconds against limits of 0.5, 0.5 and 1.5 seconds. After the correction each ends at its limit. |
| R053-02 | **A store on WordPress's post storage, in a zone whose clocks go back, stopped being read or lost an order.** The reader required each page to be in UTC order and anchored the next request on the last order read. But WordPress's post storage sorts `orderby=modified` by `post_modified`, the site's local time, while the filters use `post_modified_gmt` ([wp-query]). When the clocks go back, an hour of local times repeats (Cairo: 2026-10-29 at 21:00 UTC), so a page that holds orders from both passes of that hour is not in UTC order. Two results followed:<br>- A page out of UTC order ended the read with the permanent `unsupported_store`. A failed run never moves the watermark, and every later run reads the same hour again, so the store was never read again.<br>- A page that happened to be in UTC order could end before an order whose UTC time is earlier but whose local time sorts later. The anchor then moved past that order, which was never read. | The reader no longer relies on the order of an answer:<br>- Each request reads a window of whole seconds, and an answer is kept only when it holds the whole window (fewer than 100 orders).<br>- A full answer keeps nothing, and a shorter window from the same start is read next.<br>- A second that holds 100 orders or more is read alone, by offset; both storages sort the orders of one second by ID.<br>- The check refuses only an order outside the window read.<br>- The cursor version becomes `w2`, which adds the window's length.<br>Regressions: three unit cases of a store that sorts by Cairo's local time across the repeated hour:<br>- orders of both passes in one answer;<br>- an answer that hides an earlier order;<br>- 120 interleaved orders, read by halving windows.<br>At `0bf8e05` the first and third end with `unsupported_store`, and the second loses order 101. |

**The run's bound.** After the R053-02 correction an answer of 100 orders costs a request and keeps nothing. With the reviewed bound of 10 requests, a run would read about 650 changed orders instead of the 1,000 of 10 full pages. Over 40 synthetic stores too busy for one run, the corrected reader read a mean of 646 orders per run with 10 requests and 1,048 with 15; the reviewed reader read 1,000. That would lower the capacity the fact sheet states: an hourly run keeps up with a store whose orders change fewer than about 1,000 times a day, across the one-day overlap. The bound therefore rises to 15 requests, which restores that capacity.

The table counts, for each rate, how many of 40 synthetic stores one hourly run kept up with. Each store's changes fall at random times over the 25 hours that an hourly run reads (the day before its watermark and the hour since), and a run keeps up when its `complete_through` passes the watermark.

| Changes a day | `0bf8e05` (10 pages of 100) | Corrected, 10 requests | Corrected, 15 requests |
|---|---|---|---|
| 600 | 40 | 34 | 40 |
| 700 | 40 | 17 | 40 |
| 800 | 40 | 0 | 40 |
| 900 | 40 | 0 | 40 |
| 950 | 40 | 0 | 38 |
| 1,000 | 20 | 0 | 31 |
| 1,100 | 0 | 0 | 11 |

The unit case `test_an_hourly_run_keeps_up_with_nine_hundred_changed_orders_a_day` holds that capacity with 900 evenly spread changes a day. It passes at `0bf8e05`. With the corrected reader at 10 requests it fails, because the run stops 9 orders short of the watermark.

No other defect was confirmed in the reviewed scope. This is not a system-wide security audit or proof of live WooCommerce behavior.

## 3. Corrections

| File | Change |
|---|---|
| `backend/app/connectors/woocommerce.py` | R053-01:<br>- the connection takes a function that returns the time left, instead of a fixed timeout;<br>- connecting and the handshake wait only for that time;<br>- the response reads through `_DeadlineReader`, which sets the socket's timeout to the time left before each read. |
| `backend/app/commerce/woocommerce_api.py` | R053-02:<br>- `window_end`, the window check and the window that follows a full answer;<br>- answers read in UTC then ID order;<br>- the `w2` cursor with the window's length;<br>- `RUN_PAGES` 15. |
| `backend/tests/test_woocommerce_contract.py` | The six regressions, the capacity case and a case of a second read on by offset. The cases of the cursor, the queries, the window check, the read sequences and the run's bound now state the window design; seven of them fail at `0bf8e05` for that reason. The case of `advance` is removed with that function; the refund-bound case checks how a cut second is counted. |
| `docs/engineering/commerce.md`, `docs/engineering/connectors.md` | The reads by windows, the `w2` cursor, the 15 requests, and the deadline of each request. |
| `docs/engineering/live-checks/woocommerce.md` | The owner also reports the store's order data storage, which confirms the sort-order facts. |
| [Fact sheet](fact-sheet-021-b1-2-woocommerce.md) | The sort order by storage (section 2), the reads (section 4), the bounds and the capacity (section 6), the verification list (section 7), and the sources [wp-query] and [hpos-query]. |

No migration, contract, dependency or interface change.

## 4. Independent verification

The checks ran in a cloud container with:
- Python 3.12 and the hashed requirements;
- the pinned `postgres:18.6-bookworm` image as the disposable `tracking_foundation_test`, with synthetic secrets;
- the frontend packages from their lockfile under Node 24.22.3.

Nothing contacted a store, and no native database was used.

| Check | `0bf8e05` | `0a6503e` |
|---|---|---|
| Ruff check and format | Passed (468 files) | Passed (468 files) |
| Backend unit suite | 1,559 passed | 1,566 passed. Eight cases were added: the six regressions, the capacity case, and a second read on by offset. One was removed: the case of `advance`, which the windows replace. The refund-bound case still checks how a cut second is counted. |
| Backend integration suite | 1,069 passed, 13 skipped, 1 failed (O-1), in 41 minutes | 1,069 passed, 13 skipped, 1 failed (O-1), in 38 minutes |
| The final contract file against the `0bf8e05` application | 13 of 100 failed: the six regressions, and the seven cases that state the window design. The capacity case passed. | 100 passed |
| Frontend unit suite | 947 passed | Not changed |
| Typecheck, lint, `api:check` | Passed | Not changed |
| Build and bundle check | Passed; no secret in the build | Not changed |

Not run here:
- The browser journeys. This container's Chromium build does not match the project's Playwright, and Firefox is not installed. The implementing model ran the affected journeys ([evidence](evidence-021-b1-2-woocommerce.md)).
- The mutation check, which is recorded in the evidence.

## 5. Observations

- **O-1, an environment-only failure.** `test_a_real_archive_of_the_migrated_database_is_verified` fails because this container's `pg_dump` is 16.15 and the server is 18.6. The frontend focus test A1-11 passed in this run.
- **O-2, a store busier than one run.** The one-day overlap reads the last day again, so an hourly run keeps up only with a store whose orders change fewer times a day than one run reads: about 1,000, before and after the correction (section 2). Above that, the store is not read more slowly; its watermark never passes the overlap. Each hourly run reads the same day again, and orders changed after the watermark are not read while the store stays that busy. The fact sheet states the limit, and now its consequence. A follow-up, beside the B1.1 scale follow-ups (B1.F), could keep a cut run's position for the next run, or let a run continue until it reaches its previous watermark.
- **O-3, the trash read's bound.** The trash read has the same 15 requests. A run whose trash read is cut still reports its whole window as complete, so trashed orders beyond the cut are not marked in that run, and later runs read the trash from the same start again. Only the deleted-at-source marks are affected, not the ledger (D-138 4.3), and it needs more than about 1,000 orders trashed within one run's window.
- **O-4, a second read by offset.** A second read alone by offset can skip one of its orders in that run when an order of that second that was already read changes between the two requests. The next run reads it again when that second lies within the last day before the new watermark. The reviewed design had the same race at every page boundary. The correction narrows it to the seconds read by offset: a second that holds 100 orders or more, or a page cut short by its refund reads.
- **O-5, the owner's live check.** WooCommerce posts the key to Connect's origin, and order webhooks need it too, over public HTTPS. The local relay answers only the OAuth return. The [live-check guide](../../docs/engineering/live-checks/woocommerce.md) offers two routes, and choosing one is the owner's decision:
  - a tunnel, with a small relay follow-up;
  - public HTTPS (020).

## 6. After the merge

Migration `0049_woocommerce_commerce` is on `main`. The owner upgrades the native `tracking_sys` personally, after a verified backup, with the merged migrations up to `0049`. WooCommerce stays off. Its live check follows the [guide](../../docs/engineering/live-checks/woocommerce.md) with a development store and synthetic orders only, once the owner chooses the route of O-5.

Wave B continues with B2.1 Salla (D-141 (2)).

These stay gated:
- real stores and customer accounts;
- live provider calls beyond the owner's check (D-120 (4));
- public callbacks and webhooks (020);
- deployment.
