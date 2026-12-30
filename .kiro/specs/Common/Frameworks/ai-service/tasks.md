# Implementation Plan — AI Service (Phase A: unify)

**Status:** Ready for Implementation — tasks not started.

**Planes (steering 40 "all-planes"):** Flask `backend/src/**` ✅ · SAM `sam/shared/ai/**` ✅ ·
docs/steering ✅ · frontend `frontend/src/**` — **no change** (no UI in Phase A) · data/migrations —
**no change** · CI/CD — existing pipelines only, no new workflow.

## Phase 1 — Manifest and loaders (✅ done — `a47f5ff1` + D14 `9e382bb4`)

- [x] T1.1 Canonical manifest `backend/src/services/ai_models.json` (5 FIN profiles in their current
      order + `template_improve`, overrides, `allowed_models`, `max_cost_tier`, `policy`,
      `price_per_mtok`) **with the D14 refresh applied** — 10 live models, no `retired: true` entry,
      header `catalogue_verified_at: "2026-12-30"` + `catalogue_source` — design §4/§2.1.
  - [x] Mirrored byte-identically to `sam/shared/ai/ai_models.json` (parity test asserts it).
  - [x] Every id confirmed against `GET https://openrouter.ai/api/v1/models` (2026-12-30).
- [x] T1.7 **D14 as its own reviewable commit** (`9e382bb4`) — the retired → live refresh kept apart
      from the refactor (`a47f5ff1`); message lists the replacements + the revived `recommendation`.
- [x] T1.2 Flask loader `backend/src/services/ai/manifest.py` — load + eager validation (unknown
      model, duplicate key, override outside chain, chain ⊄ `allowed_models`, cost_tier >
      max_cost_tier, `free` without `:free`/router evidence, `policy ∈ {quality, cost}`), exposes
      `MODELS`, `PROFILES`, `MANIFEST_META`, `resolver`, `load_manifest`.
- [x] T1.3 `backend/src/services/ai_model_registry.py` is a thin re-export of `ai.manifest` (same
      public names/dataclasses/exceptions/`resolver`). Callers unchanged; the two registry count
      assertions were updated (11 models in the intermediate commit → 10 after D14; 6 profiles).
- [x] T1.4 SAM loader `sam/shared/ai/registry.py` — independent implementation, same vocabulary +
      validation (`AIRegistry`, `registry` singleton, `load_registry(path)`).
- [x] T1.5 Tests: `backend/tests/unit/test_ai_manifest_parity.py` (parity, free-evidence rule,
      retired-no-price, 12 fail-fast loader cases) + `sam/tests/test_ai_registry.py` (loader,
      `template_improve` free-only, manifest-ships check).
- [x] T1.6 Artifact check: Flask — `backend/Dockerfile` `COPY . .` (Railway root = `backend`,
      `dockerfilePath = Dockerfile`) ships `src/services/ai_models.json`; SAM —
      `sam/members/layer/Makefile` rsyncs `sam/shared/` wholesale, so `sam/shared/ai/ai_models.json`
      rides in `MembersLayer` (asserted by the SAM manifest-ships test). Loaded once at import
      (`services.ai.manifest` / `sam.shared.ai.registry` singletons).

## Phase 2 — Flask adapter and consumer migration (✅ done — `1c23c16e`, `56a79dd3`, `16e6f4d5`, + T2.5/T2.6 commit)

- [x] T2.1 `backend/src/services/ai/adapter.py` — `AIRequest` / `AIResult` / `AIAdapter` (`complete`,
  `validate_chain`, `list_models`), injected transport + resolver, fail-closed chain validation before
  the key read, chain fall-through, typed errors (`AIConfigError`, `AIServiceError`, `DisallowedModelError`,
  `RegistryError` propagates). `test_ai_adapter.py`: 10 tests, fake transport.
- [x] T2.2 `backend/src/services/ai/sanitizer.py` re-exports `AISanitizer`/`SanitizeResult` +
  `sanitize_text()`; the adapter applies it to `request.text` (rejected → `ok=False, rejected=True`,
  no call).
- [x] T2.3 All Flask completion consumers migrated to `complete(profile, ...)`:
  `ai_extractor`, `image_ai_processor`, `budget_ai_service`, `ai_template_assistant`,
  `hybrid_pricing_optimizer`, `invoice_test_ai_rerun` (and `invoice_test_service` keeps its upfront
  `resolver.resolve_profile` guard — its AI call goes through `AIExtractor`); `pdf_ai_extraction`
  dropped a hard-coded model-id default.
- [x] T2.4 Test outcomes: **all FIN/AI suites green** (372 passed / 2 skipped for the AI files; 494
  passed on the wider AI+invoice+pdf run). Test edits needed (documented deviation from "unmodified"):
  mocked chains that injected non-manifest model ids (`model-a`, `fail-model/v1`,
  `google/gemini-2.0-flash-exp:free`, `gpt-3.5-turbo` …) were changed to manifest-allowed ids — the
  fail-closed allow-list (R1.7) rejects anything else by design; assertions/behaviour unchanged.
- [x] T2.5 `test_no_model_id_outside_the_manifest_in_backend_src()` in `test_ai_manifest_parity.py`
  — found and fixed the last offenders (`ai_usage_tracker.MODEL_PRICING` → derived from the manifest,
  T4.2; `pdf_ai_extraction` default model id).
- [x] T2.6 Sysadmin OpenRouter health probe kept as a **direct `GET /api/v1/models`** probe
  (documented exception, design §6); `test_ai_health_probe.py` asserts it sends no completion payload
  and never references a manifest model id.

## Phase 3 — SAM adapter (extract from Members) (✅ done — `27d355e5`, `37d0a227`)

- [x] T3.1 `sam/shared/ai/adapter.py` — `AIAdapter.complete(profile, request, chain=None)` with the
  same contract shape as Flask (`AIRequest`/`AIResult`, fail-closed `allowed_models` validation
  before the key read, text guard, usage envelope); SAM-native transport protocol
  `post_completion(*, api_key, payload)`; `RequestsOpenRouterTransport` (OPENROUTER_TIMEOUT tuple,
  `_timeout` kept) + `require_env` (AIConfigError, no default). The free-only allow-list is the
  `template_improve` profile (`allowed_models = ["openrouter/free"]`, `max_cost_tier = "free"`).
  - [x] `MembersLayer` packaging: `sam/members/layer/Makefile` rsyncs `sam/shared/` wholesale →
    `sam/shared/ai/` ships; smoke test `test_members_layer_ships_the_shared_ai_package`.
- [x] T3.2 `sam/members/domain/ai_improve.py` is a thin Members wrapper over the shared adapter
  (route `routes_table_analytics.py:427-438`, dispatch `_dispatch_analytics.py:306-330`,
  `error_mapping.py:33` unchanged). `FREE_MODEL_ALLOW_LIST` / `DEFAULT_FREE_MODEL` are derived
  from the shared manifest — no hard-coded model id left in SAM code.
- [x] T3.3 `sam/tests/test_ai_improve_adapter.py`, `test_ai_improve_upstream_502.py` and
  `test_members_parity_harness.py` pass **unmodified** (the harness patches
  `ai_improve.RequestsOpenRouterTransport`, which the wrapper still resolves at call time).
  New: `sam/tests/test_ai_adapter.py` (7 tests).
- [x] T3.4 `sam/shared/ai/sanitizer.py` — the minimal port (5 patterns, `MAX_TEXT_LENGTH` 10 000,
  `REJECTION_THRESHOLD` 0.50); `sam/tests/test_ai_sanitizer.py` runs the same fixture cases through
  the SAM and the Flask sanitiser and asserts identical outcomes. (The "image payload validation on
  the vision path" half is a Flask-path item — done in Phase 2 by the adapter's image request and
  covered by `test_ai_adapter.py`; the SAM seam has no vision profile yet.)
- [x] T3.5 No template / samconfig / env-var change: `sam/members/template.yaml`,
  `samconfig.toml` and workflows untouched (`git diff` empty); `OPENROUTER_API_KEY` /
  `MEMBERS_AI_MODEL` wiring unchanged.

## Phase 4 — One usage envelope

- [x] T4.1 `AIResult` carries `prompt_tokens`, `completion_tokens`, `total_tokens`, `cost_estimate`
      on every call — asserted on success and failure in `backend/tests/unit/test_ai_adapter.py`
      and `sam/tests/test_ai_adapter.py`.
- [x] T4.2 **Done early (in the T2.5 commit, `16e6f4d5`)**: `ai_usage_tracker.MODEL_PRICING` is now
      derived from the manifest (`price_per_mtok` + `default` 0.5); hand-maintained dict removed;
      "logging never fails the caller" kept. Tests updated to the refreshed prices (deepseek 0.643).
- [x] T4.3 SAM emits a structured `ai_usage` log record (`logger.info("ai_usage %s", json, extra={"ai_usage": envelope})`)
      with the same envelope on every `complete()` call (success, failure, rejected) — **no** MySQL
      write (D10 — Phase B picks the persistence path: SQS → Flask ledger writer (preferred) or a
      module-table usage row). `AIRequest.tenant` / `.module` carry the attribution; the Members
      wrapper passes `module="MEMBERS"` + the verified `tenant_id` from the dispatch. Tests:
      `caplog` assertions in `sam/tests/test_ai_adapter.py`.

## Phase 5 — Drift fixes, docs and registration

- [x] T5.1 Corrected `.kiro/specs/FIN/fin-budget/design.md` (the "free first, then cheap, then paid"
      bullet) to the real per-profile order (`text_generation` leads cheap: deepseek-chat →
      gemini-2.5-flash-lite → gpt-5-nano), cross-referencing this spec (D9/D14).
- [ ] T5.2 Fix `ai_usage_tracker.py:34` (it prices the retired `google/gemini-flash-1.5` as 0.0
      "FREE"): `MODEL_PRICING` is derived from the manifest — the refreshed `google/gemini-2.5-flash-lite`
      is `cheap` at 0.10/0.40 per 1M tokens (D14, design §2.1).
- [x] T5.3 Documented: design §8 "Residual gap — image inputs (vision path + poster path)" — the
      text gap is closed; image payloads are not text-sanitised and the public poster endpoint is
      owned by Events D14; recorded as **F8** in the Events `inventory.md` §9 (PR #411 branch).
- [x] T5.4 `37-shared-building-blocks.md` row is **Stable** with the shipped reference impls (Flask
      `backend/src/services/ai/`, SAM `sam/shared/ai/`); `Common/README.md` row updated to
      "Phase A complete".
- [x] T5.5 "Extended by ai-service (Phase A)" note added to `Common/ai-model-registry/
      requirements.md` + `design.md` (manifest + facade; its tests stay authoritative).

## Phase 6 — Verification and CI/CD (steering 43)

- [x] T6.1 Full suites run (2026-12-30): **backend `tests/unit` — 8297 passed, 12 skipped** (12m04s);
  **SAM `sam/tests` — 4348 tests, 0 failures, 0 errors, 41 skipped** (xdist, 20s). Registry / parity /
  `ai_improve` / FIN-extractor tests all green (the `ai_improve` + upstream-502 + parity-harness files
  unmodified; registry + extractor files changed only for the D14 ids, per T1.7/T2.4 notes).
- [x] T6.2 CI/CD surface confirmed: **no** change to `.github/**`, `sam/members/template.yaml`,
  `sam/members/samconfig.toml`, `sam/pretokengen` or IAM (`git diff` on those paths is empty).
  `deploy-sam-members.yml` already triggers on `sam/shared/**`, so the new `sam/shared/ai/**` ships
  with the unchanged workflow; `backend-code-quality.yml` triggers on `backend/**`. Spec PR #412
  (base `test`): all gates pass (CodeQL, Analyze ×3, Backend Gate, GitGuardian). PR #413 is stacked
  on the spec branch → only GitGuardian runs until it is retargeted to `test` after #412 merges.
- [ ] T6.3 Promote `test`→`main` — **pending release** (per owner preference: one combined
  `test`→`main` promote for the batch, not per PR). No migration, no cutover, no notice
  (behaviour-preserving refactor).

## Decisions settled (design §9) — do not re-open without a note

- **D9** (was OD1) chain order: keep as-is, record via the informational `policy` field, fix the FIN doc;
  re-evaluate free-first per profile in Phase B with ledger data.
- **D10** (was OD2) SAM usage: structured log only in Phase A; Phase B picks SQS → Flask ledger
  (preferred) or a module-table usage row.
- **D11** (was OD3) `poster_analysis`: Events-owned, free-only h-dcn parity (vision, `json_out`,
  timeout 30, temperature 0.2); widening is a Phase-B tenant/system decision; input to Events D14.
- **D12** (was OD4) minimal SAM sanitiser port in Phase A (5 patterns, 10 000 cap, 0.50 rejection +
  image validation) with a shared case fixture list.
- **D13** env model override stays in Phase A (validated fail-closed against `allowed_models`),
  replaced by the Phase-B tenant/system parameter.
- **D14** (was Q1, option (c)) the 8 retired model ids are refreshed to live equivalents — mapping
  in design §2.1; the one accepted behaviour change (revives `recommendation`); own commit (T1.7).

Not in this spec (owner: Events): the `poster_analysis` manifest entry itself and the public-endpoint
throttle (D11).

Phase B (explicitly **not** Phase A — Phase A makes no schema change, R7.4): pick the SAM usage sink
(D10) and add the additive `ai_usage_log` columns `model_used`, `profile`, `module` (today's INSERT
omits `model_used`).

