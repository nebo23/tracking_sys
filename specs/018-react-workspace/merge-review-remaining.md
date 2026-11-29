# Spec 018: merge review of the remaining screens (PR 24)

Reviewed on 2026-11-29, at the owner's request to review [PR 24](https://github.com/nebo23/tracking_sys/pull/24) and then merge it: `codex/spec-018-remaining-screens` at `8b5605b`, against `main` at `b368874`. The pull request carries D-109 (the sign-in brief) and D-110 and D-111 (the remaining screens, phases P1 to P6). See the [entry review](entry-review-remaining.md) and the [evidence](evidence-018-remaining.md).

## 1. Method
- The source diff was read line by line: 39 files, covering the backend field, the API layer, the shell and navigation, and the billing, closing, people, privacy and brand pages. For each changed function, its call sites and the behavior it replaced were checked against D-109 and D1 to D12 of the entry review.
- Each finding was corrected with a regression where behavior changed. The regressions were run on the reviewed head in a scratch worktree, removed afterwards.
- The checks of section 4 ran again after the corrections.

## 2. Findings and corrections
| ID | Severity | Finding | Correction |
|---|---|---|---|
| R024-01 | Important | On Privacy and data, a paused erasure listed under it the people of every contested identifier of the client. Whether the sentence about a merged person showed depended on contested identifiers anywhere in the client, because the review read does not name a request's identifier. An Owner could resolve the request with a person it does not concern, and that erasure cannot be undone. | A person is offered for a paused erasure only when one erasure waits and one identifier is shared, so the two can only belong together. Otherwise the page says that Connect cannot tell which person the request names, and lists the people as links to their own pages, where an Owner erases the one who asked. If the API returned the candidates of each request, this restriction could be lifted; that is an API change for a later decision. |
| R024-02 | Minor | A member who may see people but not financial data was told "No one is at this stage." for Customer, even when customers exist, because the API lists customers only to readers with financial access. | An empty Customer list says that people who bought appear only to members with financial access. Journey 25 checks the new sentence. |
| R024-03 | Minor | An erasure revokes the client's saved exports, but Reports kept showing them as available until the cache expired. | After an erasure, the saved exports are read again. |
| R024-04 | Minor | If Paddle.js threw while starting, for example on a refused client token, the Billing buttons stayed disabled and no sentence was shown. | A failed start ends the wait with the sentence of a Paddle failure, and the next attempt loads the script again. |
| R024-05 | Minor | When a download answered that the copy was gone, the closing page kept offering "Download the copy". | A refused download that answers 404 or 410 reads the copy's state again. |
| R024-06 | Minor | `clientGroups` had two doc comments, and the first was orphaned. | One comment. |

## 3. Found sound
- **Tenant isolation.**
  - Every new read is keyed under its agency and client, so it is removed when the person leaves that client.
  - The new routes open only where the API would answer: Billing for Owners and Admins while the build has billing on; Privacy and data for Owners and Admins; a person's page for a reader who may see that person. Anyone else gets "Page not found".
- **Identifiers.** No screen shows an email address, phone number or customer reference. An identifier typed for an erasure is sent once, in the body of the request, and never in an address.
- **Paddle.**
  - Paddle.js is loaded only on the Billing page, after the API names the environment and the client token. No package is added.
  - The unit tests and the journeys stand in for Paddle, so nothing reaches it.
- **The API change.** `membership_id` in `GET /agencies` is read-only and additive, covered by an integration test for every role and by the regenerated contract.
- **Decision numbers.** `codex/local-live-accounts` also records a D-110. The register and `AGENTS.md` say that the branch that merges second renumbers its decisions; once this pull request merges, that branch does.

## 4. Verification after the corrections
| Check | Result |
|---|---|
| Regressions | The five new tests (R024-01 to R024-05) fail at `8b5605b` and pass after the corrections. |
| `npm run typecheck`, `npm run lint` | No error, no finding. |
| `npm test` | 41 files, 671 tests passed. |
| `npm run build`, then `npm run build:check` | Built; no secret found. The first page loads seven script files, 823.94 kB. |
| Journeys 21, 22, 24, 25 and 26 | Passed in Chromium and Firefox, after midnight UTC. Journey 25 first failed on the old sentence of R024-02, as expected, and passed once it read the new one. |
| The rest | The backend, journey 10 and the other journeys ran at `d46244c` (P6 of the [evidence](evidence-018-remaining.md)). The corrections change none of what those checks cover. |

## 5. Conclusion
No finding remains open. The pull request may merge; the owner asked for it to merge after this review.
