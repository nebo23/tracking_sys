# A2 and hybrid attribution: entry review

Prepared: 2026-11-29, Africa/Cairo. Authority: D-116 records the owner's request to start A2, add hybrid attribution and simplify account connection. This deliverable is research, design and an executable agent handoff; it contains no A2 application implementation.

## Outcome and starting point

Connect must measure an eligible content-link-to-website-to-business-outcome journey without requiring social OAuth first. A creator can identify their content using an existing declared reference, install the tracker and understand where source evidence stops. Optional authorized social analytics enriches that journey. A username does not authorize private insights or identify viewers.

The preparation branch is `codex/spec-021a2-hybrid-attribution`, created from merged main `59b338c`. Only the reviewed Spec 021 documents and decision records were carried from `81376cc`; A1 application code was not carried. A1 is reviewed and published at `81376cc` on its own branch, not merged. A2.0 touches tracking/setup areas and can proceed independently; do not overwrite A1's connection changes when integrating later.

## Delivery boundaries

| Unit | Concrete result | Current authority |
|---|---|---|
| A2.0 | Existing-source installation guidance, exact-origin configuration checks, ephemeral redacted observations, no-social-auth attribution setup | Start implementation under the owner's D-116 instruction using current APIs, SDK, components and dependencies. No additional whole-program approval is required. |
| A2.1 | An isolated browser-to-collector probe that cannot affect normal metrics | Proposed H-01 protocol, fields and retention require the concrete decision in the [packet](decisions-021-a2-hybrid.md). |
| A2.2 | Destination-bound continuity for a cooperating verified outcome | Proposed H-02 contract; the existing identity handoff is not a cross-domain session transfer. |
| H1 | Evidence-labelled reporting around the existing attribution engine | Define the exact response and data classes first; H-03 prevents implicit new attribution rules or storage. |
| H2 | Optional managed authorized analytics, with Zernio as first evaluation candidate | H-04 supplier/metrics/data/cost selection; no supplier has been purchased, integrated or live-tested. |
| H3 | Optional public username monitoring | H-05 supplier/access/metric approval; a declared reference alone does not fetch public or private statistics. |

A2.0 is useful partial delivery. It must not be called verified collection, successful cross-domain continuity or the completed hybrid engine. Ordinary first-party tracking and the current ledger remain usable while an optional social provider is unavailable.

## Product decisions already made

Keep the combined multi-agency content and advertising product, the completed Connect design, English/Arabic, both themes and existing role restrictions. Keep First/Last/Linear, ledger-backed revenue and explicit missing evidence. LinkedIn and X remain deferred. Continue the planned forms, bookings, payments, commerce, advertising and audience work after the relevant prerequisites; this handoff does not replace that program.

The customer must not create a Meta application or Google Cloud project. Direct OAuth places setup with Connect; managed OAuth can place that work with a supplier. Customers still authorize eligible accounts on provider-hosted screens. The no-social-auth path must remain a usable first option, rather than forcing the owner to configure a direct Meta app before any value is available.

## Read next

Use the [implementation prompt](implementation-prompt-021-a2-hybrid.md), [design](design-021-a2-hybrid.md), [verification matrix](verification-021-a2-hybrid.md) and [provider research](research-021-a2-hybrid.md). Resolve only the concrete H decision needed by the next dependent slice. The research and planning publication are covered by D-051; PR creation, merge, native rollout, live providers, spending and deployment retain their separate authority.
