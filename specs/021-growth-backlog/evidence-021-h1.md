# Spec 021-H1: evidence for the provider catalog, manifest and conformance kit

Date: 2026-11-29 and 2026-11-30, Africa/Cairo. Authority: D-120 (2), which approves HE-01 to HE-06 and HE-08 of the [hybrid connect engine](hybrid-connect-engine.md) as recommended. Branch: `codex/spec-021h1-provider-catalog`, stacked on the head of unit L0 (`b48f2bb`, [PR 27](https://github.com/nebo23/tracking_sys/pull/27)), which waits for review. No provider was called, no migration was added and nothing ran against the native `tracking_sys`.

## 1. What changed

| Change | Files |
|---|---|
| **Manifest (HE-02, HE-04).** Each provider is declared once: identifier, family, lane, synthetic twin, operator switch, provider rules, adapter and capability builders, account types and the purge flag. `build_providers` iterates it in manifest order with the same results as before; `LIVE_RULES` and the purge's `PURGEABLE` are derived from it, and the run command takes the live switches from it | `backend/app/connectors/manifest.py`, `backend/app/services/connectors.py`, `backend/app/connector_purge.py`, `backend/app/local_live.py` |
| **Catalog read (HE-02).** `GET /agencies/{agency_id}/clients/{client_id}/connection-providers` for readers with `client:read`: family, lane, availability (`available`, `test_accounts_only`, `not_enabled` with its reason, `plan_limit_reached`), requirements and the stand-in flag, without any secret or setting value. The contract is in section 6.3 of the [proposal](hybrid-connect-engine.md) | `backend/app/api/connectors.py`, `backend/app/services/connectors.py`, `contracts/openapi.json` |
| **Operator setting.** `TRACKING_CONNECTOR_CUSTOMER_ACCESS` names the live providers whose review lets any customer account connect; it accepts live provider names only | `backend/app/config.py`, `.env.example` |
| **Connect input.** `ConnectInput.provider` is a provider name checked against the registered adapters instead of a closed list, so a new provider needs no contract change; an unregistered one answers `404 provider_unavailable` | `backend/app/api/connectors.py` |
| **Conformance kit (HE-04).** Declaration checks for every manifest entry and behavior checks for every adapter and its twin, through the existing in-memory stand-ins | `backend/tests/connector_kit.py`, `backend/tests/test_connector_conformance.py` |
| **Interface.** The connect dialog renders the catalog: a provider that cannot be connected is disabled with its reason before the click, a provider open only to test accounts says so, Instagram's Business or Creator requirement is stated before the person leaves, and the agent approval version comes from the API. The reconnect dialog takes the same version, the conversions page offers the catalog's datasets, and Analyze finds social and advertising accounts by the catalog's family. English and Arabic | `frontend/src/api/connections.ts`, `frontend/src/features/connections/{providers.ts, ConnectDialog.tsx, ConnectionCard.tsx, ReconnectDialog.tsx}`, `frontend/src/features/integrations/ConversionsTab.tsx`, `frontend/src/features/analyze/shared.tsx`, `frontend/src/i18n/{en,ar}.json`, `frontend/src/api/schema.d.ts` |
| **Documents.** The proposal brought to `main` and marked approved, the manifest, catalog and kit in the connector guide with the checklist "Adding a provider", and the owner's [access track](owner-access-track.md) (HE-08) | `specs/021-growth-backlog/hybrid-connect-engine.md`, `docs/engineering/connectors.md`, `specs/021-growth-backlog/owner-access-track.md` |

The contract diff against `main`: one added path, two added schemas (`ConnectionProviderItem`, `ProviderRequirements`) and `ConnectInput.provider` changed from an enumeration to a pattern; no other schema changed. No migration, dependency or schema change.

## 2. Checks

| Check | Command and environment | Result |
|---|---|---|
| Backend lint and format | `ruff check .`, `ruff format --check .` in `backend`, project venv | All checks passed; every file formatted |
| Backend unit suite | `python -m pytest -m "not integration" -q` through the scratch runner | 1,170 passed (1,137 of L0, 25 conformance cases and 8 catalog cases) |
| Conformance kit | `tests/test_connector_conformance.py` | 25 passed: the declaration checks of all 11 manifest entries, the behavior checks of all 11 adapters (Instagram, YouTube, Meta Ads, Meta CAPI and Shopify, live and stand-in, and the 009 stand-in), the subject coverage, and a case that shows the kit fails an adapter reporting an undeclared metric |
| Backend integration suite | `python -m pytest -m integration -q -rs` in 15 batches on the disposable database (`tracking-021-test`, 55433), with `TRACKING_RUN_BROWSER_TESTS=1` | 895 passed, 8 skipped (the opt-in measurements, as in L0), 1 failed: `test_billing_webhook.py::test_bl06_webhook_signature_bound_and_rate` received 200 for one of its refused Paddle deliveries in a batch that took 173 s. H1 does not change billing; the module passed alone twice (8 and 8). The likely cause is its `ts=now + 301` delivery reaching the 300-second window when the batch runs slowly; it is recorded as an observation, not changed |
| New integration cases | `tests/integration/test_connection_providers.py` | 5 passed: the catalog for Owner, Admin, Analyst and client viewer; tenant and grant refusals equal to the connections list; unregistered, unknown and malformed providers refused; the plan limit stated before the click; no stand-in without its state file |
| Mutation check | Eight mutations, each restored byte for byte with its SHA-256 checked | 8 of 8 caught: every registered provider open to customers, unregistered stand-ins listed, the plan limit not stated, lapsed rules still registering, customer access accepting any name, a twin of another family, a provider name of any shape, an unavailable offer that can be chosen |
| Frontend unit suite | `npx vitest run` (packages linked from the `connect-main` worktree), Node 24.17.0 | 43 files, 774 passed, A1-11 included; 8 new cases: a provider that cannot be connected is explained and never sent, account types and the test-account limit are stated, the API's approval version is sent at connect and reconnect, nothing connectable, an unreadable catalog, Arabic, and Analyze reading a provider unknown to the build |
| Frontend static checks and build | `npm run typecheck`, `lint`, `api:check`, `build`, `build:check` | All passed; the first page loads 849.58 kB (L0: 847.49 kB); no secret in the build |
| Browser journeys | `npx playwright test` on this session's own stack (`tracking-e2e-h1`, 56464/8040/5213, `stack.ts` restored by SHA-256 after each run), Playwright 1.64.1 browsers | Chromium: 10 (22), 13 (3), 14 (2), 19 (1), 20 (1), 28 (1), all passed, with 0 axe findings in journey 10. Firefox: 10 in two runs (10 and 12), 13 (3), 14 (2), 19 (1) and 20 (1) passed; 28 failed once when the Disconnect click did not open its dialog (the same Firefox flake the frontend notes record for journey 14) and passed on rerun. After journey 14 gained its catalog step (the switched-off live adapters are disabled with their reason), it passed in both browsers |

## 3. Limits

- The catalog states availability from the registry built when the API started, as `build_providers` always has: a rule that lapses later takes effect at the next start.
- `test_accounts_only` is the operator's statement, not a provider answer: the server cannot see a provider's review state.
- The connect dialog hides stand-ins in an ordinary build even when a misconfigured server registers them.
- The public-profile lane is declared in the vocabulary but has no provider yet; IG-P adds the first.

## 4. Publication

Pushed under D-051 and opened against `main` as [PR 28](https://github.com/nebo23/tracking_sys/pull/28) at `561c319`, stacked on PR 27 as its description states (D-120 (a)); it is not merged. With PR 27 and PR 28 open, the stacking limit of D-120 (two unmerged unit pull requests) is reached: the next unit is prepared but opens its pull request only after one of them merges.

## 5. Gates that stay closed

The merges of PR 27 and this pull request (after Claude's review), every provider account, app and review submission of the [access track](owner-access-track.md), customer accounts, the native migration, production and deployment.
