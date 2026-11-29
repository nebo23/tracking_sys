# 021-E: optional privacy-bounded session replay

Status: design-first slice under D-114, pending GP-11/12, recorder selection and concrete data/security review. Covers G21 and G22. No recorder, package, recording or production intake is authorized by this specification draft.

## User outcome

An authorized agency analyst can inspect a sampled, consented website session to understand a broken form or checkout journey. Replay explains observed website interactions; it does not reveal social viewers, prove income or measure causal conversion lift.

## Scope and prerequisites

E1 must consume 003/004/005/006 consent, identity, origin and lifecycle contracts. It follows cost validation and the useful reporting/diagnostic foundation. Compare a maintained recorder with a restricted in-house implementation, including exact version, licensing, maintenance, masking before transport, cross-origin behavior, CSP and storage/egress. No vendor is selected by this packet.

Proposed initial defaults, all pending review: off by default, explicit analytics/replay purpose as required by the reviewed consent contract, 10% sampling, seven-day retention and a measured hard session/byte cap. Sampling does not replace consent. The final quota must prevent unbounded recording or charges; exceeding it stops capture gracefully.

## Functional and data requirements

1. Mask all text and input values before events leave the browser. Use an explicit reviewed allowlist only for content that is safe and necessary. Never capture passwords, payment information, private messages, form values, authentication screens or sensitive routes.
2. Exclude third-party frames, canvas/media content, browser storage, network request/response bodies and console logs in the initial slice. Strip query values and identifiers from URLs and DOM attributes. Masking must handle dynamic DOM changes and custom components.
3. No recorder starts before consent. Withdrawal stops capture immediately, clears buffered events and applies the approved deletion/lifecycle policy. Global Privacy Control and existing restrictions remain effective.
4. Use a client-scoped session reference. Link to a known journey only with eligible existing identity/consent evidence; an anonymous session is not automatically identified by a later email elsewhere.
5. Transport/store bounded chunks with stable sequence IDs and deduplication, size limits, compression limits, expiry and encrypted storage. Do not accept arbitrary full HTML or executable scripts for direct rendering.
6. Play back in an isolated, non-executing environment: no original scripts, live network calls, navigation, downloads or active forms. Replayed third-party text is untrusted data. The exact sandbox/CSP is part of the recorder review.
7. Show recording scope, time, duration, sampling/incomplete state and related permitted journey evidence. Redact or refuse playback if the user's role or client access changes. Record access in the existing audit system.
8. Erasure, source/client closure and retention remove chunks, indexes, cached previews and export/share references. Replay export and public sharing are excluded from the first slice.

## Acceptance matrix

| ID | Required result |
|---|---|
| E1-01 | With no consent, rejected consent or applicable restrictive signal: no recorder request, cookie, event buffer or upload. |
| E1-02 | Canary passwords, card-like values, email/phone, free text and secret query values never occur in serialized outgoing bytes, including dynamically added fields. |
| E1-03 | Withdrawal mid-session stops capture and clears pending transmission; retries cannot resurrect erased content. |
| E1-04 | A malicious DOM/script/link/network payload has no execution or live network effect during playback. |
| E1-05 | Foreign tenant/session IDs, revoked role and copied storage references cannot access a recording. |
| E1-06 | Repeated/out-of-order chunks, oversized/decompression-bomb inputs, offline recovery and byte cap remain bounded and correctly labelled. |
| E1-07 | Seven-day candidate expiry, manual erasure and agency closure remove every reviewed storage/index/cache artifact under the final approved policy. |
| E1-08 | CPU, upload and storage measurements stay within the subsequently approved budgets on slow/mobile environments; capture never blocks a form submission. |

## Delivery phases

- E1-P0: recorder comparison, data-flow map, byte-level masking prototype using synthetic pages, threat/cost report and exact dependency/policy/schema proposal.
- E1-P1: after approval, consent-gated bounded capture and ingestion with tenant isolation and lifecycle tests.
- E1-P2: isolated playback, permitted journey link and accessibility/RTL states.
- E1-P3: adversarial masking/replay tests, storage/latency evidence, operational kill switch and review.

Do not declare replay complete from a screenshot of a player. The decisive evidence is what leaves the browser, what can execute during playback, who can read it and whether it is deleted. A fixture implementation is not production recording approval.
