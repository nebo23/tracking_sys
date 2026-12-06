# Spec 021 Wave A completion, W4: refused CRM and booking deliveries and keyed deal IDs, contract

Prepared: 2026-12-06, Africa/Cairo, on `codex/spec-021a4-crm-refusals` (unit W4 of the [implementation prompt](implementation-prompt-021-wave-a-completion.md)).

**Base.** The branch is stacked on W1 (`codex/spec-021a6-delivery-counts`, PR 48, head `dd818d3`), which is `main` at `82890a5` plus W1. W1 gives the shared counts block that the booking and CRM cards reuse. W1 adds no migration, so the head is `0046_kashier_payments`, and this unit allocates `0047`. When PR 48 merges, the branch takes `main`; its pull request states the stacking until then.

**Authority.** D-138 approves item 4.9 of the [Wave A completion request](wave-a-completion.md) as recommended: "show refused deliveries on the Bookings and CRM tab, as 4.4 does for payments; keep the deal ID, which the interface never displays, as a keyed digest, so that the card-number rule no longer applies to it. That is a contract change, and possibly a migration."

## 1. What the base gives

| Finding on the base | Consequence |
|---|---|
| Every verified delivery of an integration source adds one `integration_deliveries` row: the source, a delivery digest, `received_at`, `outcome` and `reason` (`app/services/integrations.py`, `_record`). Cal.com, signed webhook, Calendly, HighLevel, Tally, Typeform and ClickFunnels deliveries all write it | **The diagnostics store exists.** The prompt's W4 section assumes none does. No table is added: the counts read this one. This is a smaller change than the prompt foresaw, not a larger one, so it is not a stop point |
| `outcome` is one of `applied`, `duplicate`, `ignored`, `invalid`; `reason` is null or one of `DELIVERY_REASONS` (checks `valid_outcome`, `valid_reason`) | The answer is bounded by these closed sets |
| A repeated delivery returns `duplicate` before anything is written (`_delivered`), and the unique digest refuses a second row | No row ever carries `duplicate`: the answer has no repeats count |
| `tracking_lifecycle` deletes the rows 30 days after receipt, and the 017-B purge removes them with the agency | The window is the table's retention; the store already has its retention and its purge |
| Deliveries whose signature fails, whose key is unknown, or whose HighLevel location has no source write nothing | They are not counted, as W1 counts only verified payment deliveries. Counting unverified requests would let anyone change an agency's counts |
| The rows' indexes are `received_at` and the unique `(source_id, delivery_digest)` | A read can find one source's rows through the unique index; section 5 measures it |
| The deal ID is `crm_deals.deal_ref`, plain text of at most 128 characters, unique per source (`uq_crm_deals_deal`). The signed webhook refuses an ID that matches the card-number rule as `invalid`/`invalid_deal` (`app/integrations/deals.py`, `_text`). HighLevel opportunity IDs are not checked by that rule | A CRM that numbers its deals with 13 to 19 digits cannot use the signed webhook (N-3) |
| `DealView.deal_ref` is in the API's deals report; the frontend never reads it. The report's pages use `first_received_at` and `id` | Dropping the field changes the contract but no screen and no cursor |
| The 017-B agency export lists `crm_deals.deal_ref` | Section 4 states what it holds after the change |
| Each client has one random matching key (`identity_key_secrets`), sealed under the D-025 token keyring, created once under the client's privacy lock. A rewrap keeps its bytes, and only the agency purge deletes it. `keyed_identifier` (HMAC-SHA256 over a length-prefixed domain, client, kind and value) is the project's keyed-digest pattern | The deal key uses this key with its own domain: no new keyring, setting or secret kind. A keyring rotation cannot split a deal |
| Both deal paths hold the client's privacy lock when they write a deal (`receive_deal`, `receive_gohighlevel`). The signed webhook already opens the token keyring to verify its source's secret, and the HighLevel path has the settings | The matching key is opened (and created on first use) under the lock the path already holds |

## 2. The delivery counts

`GET /agencies/{agency_id}/clients/{client_id}/integration-sources/{source_id}/delivery-counts`

- **Who.** A signed-in Owner or Admin of the agency, with access to the client: the read path of the source list, then `get_client`.
- **Refusals.** An Analyst, a client viewer, another agency's manager, an unknown source and a source of another client all get the same `403 access_denied`. A malformed UUID gets `422`.
- **Which sources.** Any integration source of the client, active or disabled. The interface asks only for the sources of the Bookings and CRM tab: Cal.com, signed webhook, Calendly and HighLevel.
- **Reading is not writing.** A plain select, no lock, no audit, no provider call. On hold (017-C) the counts stay readable; a closing, closed or suspended agency is refused, like every route of the agency.

### Response `IntegrationDeliveryCounts`

```text
days: 30
outcomes: { applied, ignored, invalid }
reasons: [ IntegrationDeliveryReason { outcome: "ignored" | "invalid", reason: <REFUSAL_REASONS>, count } ]
```

- **The window.** The database clock is read once (`clock_timestamp()` as a scalar) and the cutoff, that time minus 30 days, is bound: a row counts when `received_at >= cutoff`.
- **`outcomes`.** Each of the three, with 0 when the window holds none. `applied` covers every delivery that changed or stored something, whether or not a booking was linked to a visitor.
- **`reasons`.** One entry per pair of a refusal outcome and a reason of `REFUSAL_REASONS`, with `count` of at least 1, sorted by outcome, then reason. The reasons of `applied` rows (`linked`, `subject_unknown`, `consent_missing`, `merged`, `reference_*`, `uninstalled`) describe what was stored, not a refusal, so they are not listed.
- **`REFUSAL_REASONS`**, a new closed tuple in `app/models/integrations.py`: the codes that the current paths record with `ignored` or `invalid`. It adds no database value:

| Code | Outcome | Given by | Sentence (meaning) |
|---|---|---|---|
| `unsupported_event` | `ignored` | All | An event Connect does not read |
| `invalid_booking` | `invalid` | Cal.com, signed webhook, HighLevel | A booking Connect could not read |
| `invalid_deal` | `invalid` | Signed webhook, HighLevel | A deal change Connect could not read: check the fields of the contract |
| `invalid_submission` | `invalid` | Tally, Typeform, ClickFunnels | A submission Connect could not read |
| `form_mismatch` | `invalid` | Tally, Typeform, ClickFunnels, Calendly | It belongs to another form, funnel or user than the source's |
| `read_failed` | `ignored` | HighLevel | HighLevel did not let Connect read the object: reconnect the account if this repeats |
| `object_missing` | `ignored` | HighLevel | The object no longer exists at HighLevel |
| `location_mismatch` | `invalid` | HighLevel | The object belongs to another location than the source's |

  A refusal whose reason is outside this set or empty still counts in `outcomes`, and the card adds a line for deliveries whose reason was not recorded, as W1 does. A rule test keeps every code of the set with a sentence in English and Arabic.
- **Never in the answer:** a booking, deal, form, opportunity or location ID, a digest, the time of a single delivery, a payload or an amount.

### Interface

- Each source row of the Calendly, HighLevel, and booking and CRM sources cards on the Bookings and CRM tab shows "Deliveries in the last 30 days" with W1's shared block: Counted (`applied`), and Not counted by reason (`ignored`, `invalid`), with the sentence of each code. An answer of all zeros draws nothing, and a failed read draws W1's quiet line.
- These cards are shown to Owners and Admins only, so no other role makes the request. The deals card, which every member sees, does not change.
- English and Arabic, and both themes.

## 3. The deal key

- **The key.** `deal_key = keyed_identifier(matching_key, "crm_deal:v1", client_id, "deal", <the deal ID as received>)`, stored as 64 lowercase hexadecimal characters. The client's matching key is opened with `matching_key(..., create=True)` while the path holds the client's privacy lock; the token keyring comes from `require_token_keys(settings)`, so a missing keyring answers `503 collection_not_configured` and the provider retries, as the signed webhook's secret already requires.
- **Domain separation.** The domain `crm_deal:v1` keeps deal keys apart from identity keys of the same client: neither can be matched with the other, and the matching key never leaves the server.
- **One deal stays one deal.** The key depends only on the client's matching key, the client and the ID. A rewrap of the keyring keeps the matching key's bytes, and only the agency purge deletes it, so a deal's key is stable for its whole retention (395 days after its last update, E9). The new unique constraint `(source_id, deal_key)` keeps one row per deal of a source.
- **Where.** The signed webhook (`receive_deal`) and HighLevel (`_apply_deal`) look up and write the deal by `deal_key`. The plain ID stays in memory for the request only.
- **The card-number rule.** It no longer applies to the deal ID. It still applies to the pipeline, the stage, the previous stage and the payment reference. The deal ID keeps its other checks: 1 to 128 printable characters without surrounding spaces, and no email address or international phone number.
- **The API.** `DealView` drops `deal_ref`. The OpenAPI snapshot and the client types are generated again.

## 4. Existing rows and the migration `0047_crm_deal_keys`

- **The migration** (additive, on disposable PostgreSQL only):
  - adds `crm_deals.deal_key`, text, nullable, checked against `^[0-9a-f]{64}$`;
  - makes `deal_ref` nullable, with `valid_text` allowing a null `deal_ref`;
  - adds the check `one_deal_ref`: `num_nonnulls(deal_ref, deal_key) = 1`;
  - adds the unique constraint `uq_crm_deals_deal_key` on `(source_id, deal_key)`, and keeps `uq_crm_deals_deal` for the rows that still hold a plain ID;
  - grants the runtime role `UPDATE (deal_key, deal_ref)`, which 0024 withheld so that a deal's identity stayed fixed. The trigger `crm_deals_ref_guard` keeps it fixed for every role: it refuses any change of `deal_key` once set, and any change of `deal_ref` other than clearing it. The only update left is the conversion below. INSERT and SELECT are table-wide already, and `tracking_lifecycle` keeps `SELECT (id, updated_at)` and `DELETE`.
  
  It needs no key: no row is rewritten.
- **Existing rows convert on their next delivery.** When a deal change finds no row by its key, it looks for a row of the same source whose plain `deal_ref` equals the received ID. If one exists, the change sets that row's `deal_key` and clears its `deal_ref` in the same transaction, under the client lock and the row lock, then applies as usual. So the same deal stays one deal across the upgrade.
- **Rows that receive nothing more** keep their plain ID until `tracking_lifecycle` deletes them, 395 days after their last update, as today. No retention or linking rule changes, so this needs no policy choice.
- **The downgrade** refuses while any row holds a `deal_key`, because the plain IDs cannot be restored. Otherwise it drops the column and the constraints and makes `deal_ref` required again.
- **The 017-B export** keeps the column `deal_ref`, which is empty for a keyed deal. It does not export `deal_key`, because a keyed digest is useless outside Connect. The data policy registry lists `deal_key` under `crm.deal`.
- **The native `tracking_sys`** is upgraded by the owner only, after the merge and a verified backup.

## 5. Bounds and the measurement

- **The answer.** At most 3 outcomes and 8 reasons.
- **The read.** One aggregate over the source's rows of the window. The unique index on `(source_id, delivery_digest)` can find them by source; rows older than 30 days are deleted daily.
- **The measurement, written before it runs.** An opt-in case (`TRACKING_REPORT_MEASURE=1`) seeds 1,000,000 rows inside the window, over 2 agencies and 100 sources, then times five reads of one source through the route's query as the runtime role.
- **The stop point.** The route ships without an index if the median of the five reads is at most 0.5 s and no read exceeds 1.0 s. Otherwise an index on `(source_id, received_at)` is a migration that 4.9 did not foresee, so the owner decides it first, and the unit stops before its pull request.

## 6. Verification

Backend integration (`test_crm_refusals.py`, disposable PostgreSQL):
- **The long numeric deal.** A signed deal change whose ID has 16 digits (and passes the Luhn check) is stored and counted as `applied`; a card-like pipeline, stage, previous stage or payment reference is still refused as `invalid`/`invalid_deal` and counted.
- **One deal.** Two deliveries of the same ID update one row; the stored row holds the key and no plain ID; the plain ID appears in no column of `crm_deals`.
- **Stable key.** The key of a deal equals the key computed again after the token keyring is rewrapped.
- **The legacy row.** A row inserted with a plain `deal_ref` (as before the migration) converts on its next delivery and stays one deal; a legacy row without a delivery keeps its plain ID.
- **HighLevel.** An opportunity is stored by its key, and a later read updates the same deal.
- **Isolation.** The same deal ID in two clients gives two different keys; another client's or agency's source gets `403` on the counts.
- **Roles and standing.** An Analyst and a client viewer get `403`; on hold the counts stay readable; a suspended agency gets `403`.
- **The counts.** Each refusal reason through the real paths, the 30-day window (a minute inside and a minute outside), the sums, an empty window, and no identifiers in the answer.
- **The purge.** The offboarding purge removes the keyed deals and the delivery rows; the export of a keyed deal has an empty `deal_ref` and no `deal_key`.
- **The migration** up from `0046` and down to it, with the downgrade refused while a keyed row exists; the runtime role's privileges; the trigger refusing a changed key and a new plain ID, while allowing the conversion.
- **The measurement** of section 5, opt in.

Frontend: unit cases of the block on the Calendly, HighLevel and sources cards; nothing for an all-zero answer; the quiet line; no request for non-managers; the rule test that reads `REFUSAL_REASONS`; journey 19 in Chromium and Firefox, with a step in which a signed deal change that Connect cannot read appears under Not counted on its source.

Mutation check: the key's inputs (domain, client, ID), the legacy conversion, the card rule's scope, the window, the role check, the scope of the read and the refusal filter, each with its detector declared before the run.

Full suites as section 7 of the prompt requires: `ruff`, the backend unit suite, the full integration suite in batches, and the frontend checks.
