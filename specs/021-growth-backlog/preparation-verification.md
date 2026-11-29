# Spec 021: preparation verification

Date: 2026-11-29, Africa/Cairo. Scope: D-114 documentation and AI-agent handoff, not new application implementation. Branch: `codex/post-frontend-growth-plan`.

## Baseline and source inspection

- Starting selected-program preparation: `992e12c`.
- Fetched main containing completed frontend PR 24: `59b338c24744d343fc67a5557f98c2fb126d739a`.
- Integrated main into the preparation branch at `1b5297f`, resolving only decision-record conflicts and preserving D-112/D-113. The local-account worktree and its D-110 collision were not modified.
- Inspected existing connection API, `SyncInput`, `ConnectorAdmin.request_sync`, frontend API calls, coverage and connection UI. Confirmed per-stream/backfill support in the backend and the frontend's existing null-body incremental request. A1 is an addition to that existing behavior.
- Read the predecessor frontend merge review; its application test results are attributed to their recorded heads, not presented as new tests.
- Consulted primary provider documentation linked in the provider register. No credentials, account configuration, live provider API, customer event or payment was used.

## Document checks

| Check | Result |
|---|---|
| Capability inventory versus verification rows | 22 selected G IDs, 22 matrix G IDs, no missing or extra IDs |
| Functional coverage | G01-G22 mapped to A1-A7, B1-B5, C1-C4, D1-D6 and E1; provider-specific units recorded in the tracker |
| Relative links | Final pass: 304 local links across 22 changed Markdown files, zero missing; 18 Markdown files in the Spec 021 packet |
| Literal source paths and fenced examples | No missing literal repository file references; code fences balanced |
| Whitespace/errors | `git diff --check` passes; final staged check required before commit |
| Stale frontend dependency | Current program/roadmap/index updated to PR 24 completion; historical milestones kept explicitly historical |
| Authority consistency | D-112 selected scope, D-113 frontend merge and D-114 preparation remain distinct from pending GP decisions |
| API/schema/dependency/application changes | No diff against integrated main in `backend`, `frontend` or `contracts`; new work consists only of project documentation |
| Conflict markers and placeholder scan | No merge markers or unresolved TODO/TBD/FIXME placeholders in the new packet |
| Secrets/data | No credential values, real event payloads, personal data or signed download URLs introduced |

## What was not run or claimed

No new application test suite was run for this documentation-only change. A1 and all later expansion slices remain unimplemented. No provider App Review, customer account access, native migration, live payment, deployment, PR creation or merge was performed for the new program. Future tests are explicitly labelled planned in the verification matrix.

## Publication and review

Publish the verified preparation commit to its existing branch under D-051. Git records the exact packet revision; compare local HEAD with the remote branch after push. Owner review starts at the entry packet and GP-01. The master prompt can immediately perform Phase 0; A1 application changes require the concrete GP-01 decision, and later slices need only their own unresolved prerequisites.

## A2 and hybrid preparation verification

Date: 2026-11-29, Africa/Cairo. The preceding sections are the historical D-114 preparation record; their implementation and approval status is not the current A2 status. This section records the documentation-only D-116 preparation on `codex/spec-021a2-hybrid-attribution`. Its results belong to the new A2 preparation commit containing this section, not the copied original preparation or A1 implementation commits.

| Check | Observed result |
|---|---|
| Main baseline | New branch created from merged `59b338c24744d343fc67a5557f98c2fb126d739a` |
| Reviewed documentation carry | Only `AGENTS.md`, `docs/planning/decisions.md` and `specs/021-growth-backlog/` were carried from `81376cc`; A1 application code was not carried or merged |
| New handoff | Six `*021-a2-hybrid.md` documents: entry review, design, decisions, verification matrix, implementation prompt and sourced research |
| Report artifact | `C:/Code/Tracking-system/reports/Hybrid attribution and account connection.md`; byte-identical to `research-021-a2-hybrid.md` |
| Relative document links | 228 relative links checked across Spec 021 Markdown and the two decision records; zero missing |
| Formatting | `git diff --check` passes; D-116 remains within the existing decision table |
| Authority and provenance | A2.0 is authorized for the next implementing agent; new H protocols/schema/suppliers remain proposed. Historical A1 evidence is explicitly pinned to `81376cc` |
| Application/schema/dependencies | No application, SDK, contract, migration, schema or dependency change was made in this preparation |
| Test claims | No application test suite was run; A20/A21/A22/HYB cases are planned verification, not results |

No supplier was selected or purchased, no provider account or native database was changed, and no live provider call, customer intake, deployment, PR creation or merge was performed. Verify the staged scope and published branch head as part of the separately executed D-051 publication step.
